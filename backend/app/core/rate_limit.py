"""登录失败限流：进程内滑动窗口，按来源 IP + 邮箱计数。"""

import time


class LoginRateLimiter:
    def __init__(self):
        self._failures: dict[str, list[float]] = {}

    def retry_after(self, key: str, max_attempts: int, window_seconds: int) -> int:
        """返回需要等待的秒数；0 表示尚未触发限流。"""
        now = time.monotonic()
        attempts = [
            t for t in self._failures.get(key, []) if now - t < window_seconds
        ]
        if attempts:
            self._failures[key] = attempts
        else:
            self._failures.pop(key, None)
        if len(attempts) >= max_attempts:
            return max(1, int(window_seconds - (now - attempts[0])) + 1)
        return 0

    def record_failure(self, key: str, window_seconds: int) -> None:
        now = time.monotonic()
        attempts = [
            t for t in self._failures.get(key, []) if now - t < window_seconds
        ]
        attempts.append(now)
        self._failures[key] = attempts

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


login_limiter = LoginRateLimiter()
