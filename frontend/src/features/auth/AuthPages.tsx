import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { BrandMark } from "../../components/BrandMark";
import { login, register } from "../../api/auth";

interface AuthPagesProps {
  mode: "login" | "register";
}

export default function AuthPages({ mode }: AuthPagesProps) {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);

    if (mode === "register" && password !== confirmPassword) {
      setError("两次输入的密码不一致");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "register") {
        await register(username, email, password);
        await login(email, password);
        navigate("/chat");
      } else {
        await login(email, password);
        navigate("/chat");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败，请重试");
    } finally {
      setSubmitting(false);
    }
  }

  const isRegister = mode === "register";
  const title = isRegister ? "注册 DeepSeek" : "登录 DeepSeek";

  return (
    <div className="auth-page">
      <form className="auth-form" onSubmit={onSubmit}>
        <div className="auth-brand">
          <BrandMark className="welcome-mark" />
          <span>探索未至之境</span>
          <span className="preview-badge">预览版</span>
        </div>
        <h1>{title}</h1>

        {isRegister && (
          <label>
            用户名
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              minLength={1}
              maxLength={50}
            />
          </label>
        )}

        <label>
          邮箱
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </label>

        <label>
          密码
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            minLength={isRegister ? 10 : undefined}
          />
        </label>

        {isRegister && (
          <label>
            确认密码
            <input
              type="password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
          </label>
        )}

        {error && <p className="auth-error">{error}</p>}

        <button type="submit" disabled={submitting}>
          {isRegister ? "注册" : "登录"}
        </button>

        <p className="auth-switch">
          {isRegister ? (
            <>
              已有账号？<Link to="/login">去登录</Link>
            </>
          ) : (
            <>
              没有账号？<Link to="/register">去注册</Link>
            </>
          )}
        </p>
      </form>
    </div>
  );
}
