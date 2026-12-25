from secrets import token_bytes
from time import time
from uuid import uuid4

import jwt
import pytest

from sentinel.domain.access import Unauthenticated
from sentinel.security.tokens import issue, verify


@pytest.mark.parametrize(
    "case",
    [
        "signature",
        "algorithm",
        "issuer",
        "audience",
        "expired",
        "future",
        "extended",
        "missing",
        "bad_uuid",
        "numeric_string",
        "role",
        "malformed",
        "array_aud",
    ],
)
def test_invalid_tokens(case):
    key = token_bytes(64)
    now = int(time())
    actor, sid = uuid4(), uuid4()
    valid = issue(key, actor, sid, now)
    assert verify(key, valid) == (actor, sid)
    claims = jwt.decode(valid, key, algorithms=["HS256"], audience="sentinel-api")
    changes = {
        "issuer": {"iss": "other"},
        "audience": {"aud": "other"},
        "expired": {"iat": now - 901, "exp": now - 1},
        "future": {"iat": now + 60, "exp": now + 960},
        "extended": {"exp": now + 901},
        "bad_uuid": {"sub": "bad"},
        "numeric_string": {"iat": str(now)},
        "role": {"role": "admin"},
        "array_aud": {"aud": ["sentinel-api"]},
    }
    claims.update(changes.get(case, {}))
    if case == "missing":
        del claims["jti"]
    token = jwt.encode(claims, token_bytes(32) if case == "signature" else key, algorithm="HS256")
    if case == "algorithm":
        token = jwt.encode(claims, key, algorithm="HS512")
    with pytest.raises(Unauthenticated):
        verify(key, "broken" if case == "malformed" else token)
