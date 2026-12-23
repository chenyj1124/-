from datetime import datetime, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import get_login_limiter
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    new_id,
    verify_password,
)
from app.db.session import get_db
from app.models import Conversation, RefreshToken, User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.schemas.conversation import ConversationOut

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_NAME = "refresh_token"


@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    user = User(
        username=body.username.strip(),
        email=body.email.lower(),
        password_hash=hash_password(body.password),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await db.execute(
            select(User).where(User.email == body.email.lower())
        )
        if existing.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=409,
                detail={"code": "EMAIL_ALREADY_EXISTS", "message": "邮箱已被注册"},
            )
        raise HTTPException(
            status_code=409,
            detail={"code": "USERNAME_ALREADY_EXISTS", "message": "用户名已被使用"},
        )
    await db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    limiter_key = f"{client_ip}:{body.email.lower()}"
    limiter = get_login_limiter()
    retry_after = await limiter.retry_after(
        limiter_key,
        settings.login_max_attempts,
        settings.login_window_seconds,
    )
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "TOO_MANY_ATTEMPTS",
                "message": f"登录失败次数过多，请 {retry_after} 秒后重试",
            },
            headers={"Retry-After": str(retry_after)},
        )

    result = await db.execute(
        select(User).where(User.email == body.email.lower())
    )
    user = result.scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        await limiter.record_failure(limiter_key, settings.login_window_seconds)
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
    await limiter.reset(limiter_key)

    # 仅在密码校验成功后，与本次登录的 refresh token 在同一事务内创建空白会话；
    # 登录失败不会走到这里，因此不会产生任何会话。
    raw, token_hash, expires_at = generate_refresh_token()
    conversation = Conversation(
        user_id=user.id,
        title="新会话",
        model_id="flash",
    )
    db.add(conversation)
    await db.flush()  # 生成 conversation.id，供 refresh token 绑定
    db.add(
        RefreshToken(
            id=new_id(),
            user_id=user.id,
            token_hash=token_hash,
            conversation_id=conversation.id,
            expires_at=expires_at,
        )
    )
    await db.commit()
    await db.refresh(conversation)

    response.set_cookie(
        key=COOKIE_NAME,
        value=raw,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
        max_age=60 * 60 * 24 * 7,
        path="/api/auth",
    )

    access_token = create_access_token(user.id)
    return TokenResponse(
        access_token=access_token,
        user=UserOut.model_validate(user),
        conversation=ConversationOut.model_validate(conversation),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    db: AsyncSession = Depends(get_db),
    refresh_token: str | None = Cookie(default=None, alias=COOKIE_NAME),
):
    if refresh_token is None:
        raise HTTPException(status_code=401, detail="未认证")

    token_hash = hash_refresh_token(refresh_token)
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    stored = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if stored is None:
        raise HTTPException(status_code=401, detail="未认证")
    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if stored.revoked_at is not None or expires_at <= now:
        raise HTTPException(status_code=401, detail="未认证")

    stored.revoked_at = now
    user_result = await db.execute(select(User).where(User.id == stored.user_id))
    user = user_result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=401, detail="未认证")

    # 刷新仅恢复本次登录的会话，不新建会话；若该会话已被用户删除则返回 None。
    conversation = None
    if stored.conversation_id:
        conversation_result = await db.execute(
            select(Conversation).where(
                Conversation.id == stored.conversation_id,
                Conversation.user_id == user.id,
            )
        )
        conversation = conversation_result.scalar_one_or_none()

    raw, new_token_hash, expires_at = generate_refresh_token()
    db.add(
        RefreshToken(
            id=new_id(),
            user_id=user.id,
            token_hash=new_token_hash,
            conversation_id=stored.conversation_id,
            expires_at=expires_at,
        )
    )
    await db.commit()

    response.set_cookie(
        key=COOKIE_NAME,
        value=raw,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
        max_age=60 * 60 * 24 * 7,
        path="/api/auth",
    )

    access_token = create_access_token(user.id)
    return TokenResponse(
        access_token=access_token,
        user=UserOut.model_validate(user),
        conversation=(
            ConversationOut.model_validate(conversation)
            if conversation is not None
            else None
        ),
    )


@router.post("/logout", status_code=204)
async def logout(
    response: Response,
    db: AsyncSession = Depends(get_db),
    refresh_token: str | None = Cookie(default=None, alias=COOKIE_NAME),
):
    if refresh_token is not None:
        token_hash = hash_refresh_token(refresh_token)
        result = await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        stored = result.scalar_one_or_none()
        if stored is not None:
            stored.revoked_at = datetime.now(timezone.utc)
            await db.commit()

    response.delete_cookie(COOKIE_NAME, path="/api/auth")
    return Response(status_code=204)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user
