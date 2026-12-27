"""Checks login tokens (JWTs).

Two kinds of token exist:
- Supabase tokens, signed with Supabase's private key. We check them with its public keys (JWKS).
- Development tokens, signed with a random key made when the API starts. They only exist when
  DEV_AUTH_ENABLED is true, and stop working when the API restarts.
"""

import secrets
from datetime import timedelta
from uuid import UUID

import jwt

from app.auth.models import CurrentUser, Role
from app.core.config import Settings
from app.core.errors import ApiError
from app.schemas.common import utc_now

DEV_ISSUER = "sentinel-dev"
DEV_ALGORITHM = "HS256"
DEV_TOKEN_LIFETIME = timedelta(hours=8)
# Supabase's asymmetric signing keys. HS256 must never be added here.
JWKS_ALGORITHMS = ["ES256", "RS256"]


def unauthorized(code: str, message: str) -> ApiError:
    return ApiError(401, code, message, headers={"WWW-Authenticate": "Bearer"})


class TokenService:
    def __init__(self, settings: Settings) -> None:
        self._audience = settings.auth_audience
        self._issuer = settings.auth_issuer
        self._jwks = (
            jwt.PyJWKClient(settings.auth_jwks_url, timeout=5) if settings.auth_jwks_url else None
        )
        self._dev_key = secrets.token_bytes(32) if settings.dev_auth_enabled else None

    def verify(self, token: str) -> CurrentUser:
        """Check signature, issuer, audience and expiry, then return the user."""
        try:
            claims = self._decode(token)
            return CurrentUser(id=UUID(claims["sub"]), role=_role_from(claims))
        except jwt.ExpiredSignatureError as exc:
            raise unauthorized(
                "AUTH_TOKEN_EXPIRED", "Your login has expired. Log in again."
            ) from exc
        except jwt.PyJWKClientConnectionError as exc:
            raise ApiError(
                503, "AUTH_UNAVAILABLE", "The login service cannot be reached", retryable=True
            ) from exc
        except (jwt.PyJWTError, ValueError) as exc:
            raise unauthorized("AUTH_TOKEN_INVALID", "This login token is not valid") from exc

    def _decode(self, token: str) -> dict:
        # The header is not trusted. It only chooses which key to try, and each key accepts
        # only its own algorithms.
        algorithm = jwt.get_unverified_header(token).get("alg")
        if algorithm == DEV_ALGORITHM and self._dev_key:
            key, algorithms, issuer = self._dev_key, [DEV_ALGORITHM], DEV_ISSUER
        elif algorithm in JWKS_ALGORITHMS and self._jwks:
            key = self._jwks.get_signing_key_from_jwt(token)
            algorithms, issuer = JWKS_ALGORITHMS, self._issuer
        else:
            raise jwt.InvalidAlgorithmError("Token type not accepted")

        return jwt.decode(
            token,
            key,
            algorithms=algorithms,
            issuer=issuer,
            audience=self._audience,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )

    def create_dev_token(self, user: CurrentUser) -> str:
        if not self._dev_key:
            raise RuntimeError("Development login is off")
        claims = {
            "sub": str(user.id),
            "iss": DEV_ISSUER,
            "aud": self._audience,
            "exp": utc_now() + DEV_TOKEN_LIFETIME,
            "app_metadata": {"role": user.role.value},
        }
        return jwt.encode(claims, self._dev_key, algorithm=DEV_ALGORITHM)


def _role_from(claims: dict) -> Role:
    """Read our role from `app_metadata`, which only a server can change.

    Never use `user_metadata`: users can edit that themselves. Anything missing or unknown
    becomes the least powerful role.
    """
    metadata = claims.get("app_metadata")
    role = metadata.get("role") if isinstance(metadata, dict) else None
    return Role(role) if role in list(Role) else Role.USER
