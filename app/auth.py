"""多租户鉴权：可注入 verifier。

契约（require_tenant）：
  - 请求必须带 ``Authorization: Bearer <token>``；
  - 凭证无效 / 缺失 → 401；
  - body 里带 ``tenant_id`` 且与凭证 tenant 不一致 → 403（A 租户读不到 B 租户）；
  - body 省略 / 传相同 tenant → 用凭证里的 tenant（唯一可信来源）。

可注入设计：``app.state.auth`` 挂在任何实现了
``async verify(token) -> {"tenant_id": str}`` 的对象上（无效凭证抛 ``AuthError``），
测试 / JWT 网关场景可替换实现，路由层无需改动。

默认实现：HMAC-SHA256 签名凭证（零第三方依赖，签名材料是 base64url 编码后的
payload 字符串，避免 base64 padding 歧义），密钥来自 ``AUTH_SECRET``。
"""
import base64
import hashlib
import hmac
import json

from fastapi import Request

from config import settings


class AuthError(Exception):
    """凭证无效或缺失。"""


class HmacAuthVerifier:
    """HMAC-SHA256 凭证校验器（默认实现，无额外依赖）。"""

    def __init__(self, secret: str = ""):
        self._secret = (secret or "").encode("utf-8")

    async def verify(self, token: str) -> dict:
        if not self._secret:
            raise AuthError("auth not configured")
        if not token:
            raise AuthError("missing token")
        try:
            payload_b64, sig_b64 = token.split(".", 1)
        except Exception as e:
            raise AuthError(f"malformed token: {e}") from e

        def _pad(s: str) -> str:
            return s + "=" * (-len(s) % 4)

        payload = base64.urlsafe_b64decode(_pad(payload_b64).encode("ascii"))
        sig = base64.urlsafe_b64decode(_pad(sig_b64).encode("ascii"))
        expect = hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expect):
            raise AuthError("bad signature")
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as e:
            raise AuthError("bad payload") from e
        tenant_id = str(data.get("tenant_id", "")).strip()
        if not tenant_id:
            raise AuthError("payload missing tenant_id")
        return {"tenant_id": tenant_id}


def create_auth_token(secret: str, tenant_id: str) -> str:
    """生成 HMAC 凭证（供签发方与测试使用）。"""
    payload = json.dumps({"tenant_id": tenant_id}, separators=(",", ":")).encode()
    p64 = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), p64.encode(), hashlib.sha256).digest()
    s64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
    return f"{p64}.{s64}"


async def require_tenant(request: Request, body_tenant: str | None = None) -> str:
    """FastAPI 依赖：从 Authorization 凭证取可信 tenant（契约见模块 docstring）。

    返回的 tenant 是唯一可信来源：限流 / session / audit / ticket / 向量过滤
    必须全部使用此返回值，不得使用客户端原始输入。
    """
    from fastapi import HTTPException
    verifier = getattr(request.app.state, "auth", None)
    if verifier is None:
        raise HTTPException(status_code=503, detail="auth not configured")
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    try:
        claims = await verifier.verify(token)
    except AuthError:
        raise HTTPException(status_code=401, detail="invalid credentials")
    trusted = claims["tenant_id"]
    if body_tenant and body_tenant != trusted:
        raise HTTPException(status_code=403, detail="tenant mismatch")
    return trusted
