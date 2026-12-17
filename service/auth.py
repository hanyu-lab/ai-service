"""token 签名与验签。只防篡改，不加密内容。"""
import base64
import hashlib
import hmac
import json

from fastapi import Header,Depends
from fastapi.security import APIKeyHeader


from config.settings import settings


class AuthError(Exception):
    """认证失败。code 供异常处理器区分「没带 token」和「token 无效」。"""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)

class ForbiddenError(Exception):
    """已认证但权限不足；交给 403 handler，不要混进 401。"""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)
    

def _b64e(raw: bytes) -> str:
    """bytes -> base64url 字符串。urlsafe 版本把 +/ 换成 -_，可安全放进 header。"""
    text = base64.urlsafe_b64encode(raw)
    return text.decode("ascii")


def _b64d(text: str) -> bytes:
    """base64url 字符串 -> 原始 bytes，是 _b64e 的逆操作。"""
    raw = base64.urlsafe_b64decode(text.encode("ascii"))
    return raw


def sign_token(user: dict) -> str:
    """把用户 dict 签成 token：payload 是明文 base64，signature 防篡改。

    token 结构：base64url(payload).hex(HMAC-SHA256(secret, payload))
    """
    payload = json.dumps(
        user,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")

    # 对原始 payload bytes 做 HMAC；密钥只存在服务端。
    signature = hmac.new(
        settings.auth_secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()

    return f"{_b64e(payload)}.{signature}"


def verify_token(token: str) -> dict:
    """验签并还原用户 dict。

    顺序：拆两段 -> base64 解码 -> 用同一密钥重算签名
    -> compare_digest -> 通过后才解析 JSON。
    """
    try:
        payload_b64, signature = token.split(".", 1)
        payload=_b64d(payload_b64)
    except Exception:
        raise AuthError("AUTH_INVALID", "token 格式不正确")
    # 用同一密钥、同一 payload 重算签名；签名段是 hex，不要再 base64。
    expected = hmac.new(
        settings.auth_secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()

    # 固定时间比较，避免按响应时间逐字节猜签名。
    if not hmac.compare_digest(expected, signature):
        raise AuthError("AUTH_INVALID", "token 签名不正确")
    try:
        return json.loads(payload.decode("utf-8"))
    except Exception:
        raise AuthError("AUTH_INVALID", "token 内容不是合法 JSON")
   
from typing import Protocol


class TokenVerifier(Protocol):
    """验 token 的接口。换实现（JWT / SSO）只换这个对象，调用方不动。"""

    def verify(self, token: str) -> dict: ...


class HmacTokenVerifier:
    """当前实现：HMAC-SHA256 签验（sign_token / verify_token）。"""

    def verify(self, token: str) -> dict:
        return verify_token(token)

_VERIFIER: TokenVerifier = HmacTokenVerifier()
_x_user_token = APIKeyHeader(name="X-User-Token", auto_error=False)


def get_current_user(x_token: str | None = Depends(_x_user_token)) -> dict:
    if not x_token:
        raise AuthError("AUTH_MISSING", "没有 token")
    return _VERIFIER.verify(x_token)
