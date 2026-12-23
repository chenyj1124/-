from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.conversation import ConversationOut


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    # 本次登录自动创建的空白会话；刷新令牌会沿用该会话，不重复创建。
    conversation: Optional[ConversationOut] = None
