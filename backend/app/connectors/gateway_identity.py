"""Verify single-use signed UniConnect identities for managed adapters."""

import time
from threading import Lock

import jwt

HEADER = "x-forwarded-user-claims-signature"
ISSUER = "mcpgateway-identity-propagation"


class IdentityVerifier:
    def __init__(self, secret: str):
        if len(secret.encode()) < 32:
            raise ValueError("Identity signing key too short")
        self.secret = secret
        self.used = {}
        self.lock = Lock()

    def verify(self, token, audience):
        if not audience or not token:
            raise PermissionError
        try:
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=["HS256"],
                issuer=ISSUER,
                audience=audience,
                options={"strict_aud": True, "require": ["iat", "exp", "jti", "id"]},
            )
        except (jwt.InvalidTokenError, TypeError, ValueError) as exc:
            raise PermissionError from exc
        if (
            not isinstance(claims["id"], str)
            or not claims["id"]
            or type(claims["exp"]) is not int
            or type(claims["iat"]) is not int
            or claims["exp"] - claims["iat"] > 60
            or claims.get("service_account")
        ):
            raise PermissionError
        with self.lock:
            now = time.time()
            self.used = {k: v for k, v in self.used.items() if v > now}
            if claims["jti"] in self.used or claims["exp"] <= now:
                raise PermissionError
            self.used[claims["jti"]] = claims["exp"]
        return claims["id"]
