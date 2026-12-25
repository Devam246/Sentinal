from uuid import UUID

import jwt

from sentinel.domain.access import Unauthenticated

LIFETIME = 900
ISSUER = "sentinel"
AUDIENCE = "sentinel-api"
CLAIMS = ("iss", "aud", "iat", "exp", "sub", "jti")


def issue(key: bytes, user_id: UUID, session_id: UUID, now: int) -> str:
    return jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + LIFETIME,
            "sub": str(user_id),
            "jti": str(session_id),
        },
        key,
        algorithm="HS256",
    )


def verify(key: bytes, token: str) -> tuple[UUID, UUID]:
    if len(token) > 2048 or not token.isascii():
        raise Unauthenticated
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": list(CLAIMS), "strict_aud": True},
        )
    except jwt.InvalidTokenError:
        raise Unauthenticated from None
    if (
        set(claims) != set(CLAIMS)
        or type(claims["iat"]) is not int
        or type(claims["exp"]) is not int
        or claims["exp"] - claims["iat"] != LIFETIME
    ):
        raise Unauthenticated
    try:
        return UUID(claims["sub"]), UUID(claims["jti"])
    except ValueError:
        raise Unauthenticated from None
