"""Users, passwords and role-based access.

Access rule: a document in docs/<group>/... needs the role <group>. Documents directly in docs/
are public (every signed-in user). The role "admin" sees everything and may re-index.

Users live in the dataset's users.json with PBKDF2-hashed passwords. Create a hash with:
    python -m app.users "my password"
After login the API issues a signed token (JWT); the roles are read from users.json on every
request, so a changed role applies immediately. In a company this login would be replaced by
SSO (e.g. Microsoft Entra ID via OIDC); the access filter stays the same.
"""
import base64
import hashlib
import hmac
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt

PUBLIC = "public"
ADMIN = "admin"
ITERATIONS = 200_000


@dataclass(frozen=True)
class User:
    id: str
    name: str
    department: str = ""
    roles: tuple[str, ...] = field(default_factory=tuple)
    password_hash: str = field(default="", repr=False, compare=False)

    @property
    def is_admin(self) -> bool:
        return ADMIN in self.roles

    def allowed_groups(self) -> list[str] | None:
        """Document groups this user may read; None means no restriction."""
        if self.is_admin:
            return None
        return [PUBLIC, *self.roles]


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored.split("$")
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iterations))
    return hmac.compare_digest(base64.b64encode(digest).decode(), expected)


def load_users(path: str | Path) -> dict[str, User]:
    file = Path(path)
    if not file.exists():
        return {}
    data = json.loads(file.read_text(encoding="utf-8"))
    return {
        u["id"]: User(
            id=u["id"],
            name=u["name"],
            department=u.get("department", ""),
            roles=tuple(u.get("roles", [])),
            password_hash=u.get("password_hash", ""),
        )
        for u in data.get("users", [])
    }


def authenticate(users: dict[str, User], user_id: str, password: str) -> User | None:
    user = users.get(user_id.strip().lower())
    if user is None or not user.password_hash:
        # same work as a real check, so response time does not reveal which user ids exist
        verify_password(password, hash_password("x", b"0" * 16))
        return None
    return user if verify_password(password, user.password_hash) else None


def create_token(user: User, secret: str, hours: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode({"sub": user.id, "iat": now, "exp": now + timedelta(hours=hours)}, secret, algorithm="HS256")


def user_from_token(token: str, secret: str, users: dict[str, User]) -> User | None:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return users.get(claims.get("sub", ""))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('usage: python -m app.users "password"')
    print(hash_password(sys.argv[1]))
