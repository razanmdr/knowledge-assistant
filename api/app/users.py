"""Demo users and role-based access.

Access rule: a document in data/docs/<group>/... needs the role <group>.
Documents directly in data/docs/ are public. The role "admin" sees everything and may re-index.

In a real deployment the user would come from SSO (e.g. Microsoft Entra ID) and the roles from
its groups. Here the web app sends the selected demo user in the X-User header.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

PUBLIC = "public"
ADMIN = "admin"


@dataclass(frozen=True)
class User:
    id: str
    name: str
    department: str = ""
    roles: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_admin(self) -> bool:
        return ADMIN in self.roles

    def allowed_groups(self) -> list[str] | None:
        """Document groups this user may read; None means no restriction."""
        if self.is_admin:
            return None
        return [PUBLIC, *self.roles]


GUEST = User(id="guest", name="Gast", department="Ohne Anmeldung")


def load_users(path: str | Path) -> dict[str, User]:
    file = Path(path)
    if not file.exists():
        return {GUEST.id: GUEST}
    data = json.loads(file.read_text(encoding="utf-8"))
    users = {
        u["id"]: User(id=u["id"], name=u["name"], department=u.get("department", ""), roles=tuple(u.get("roles", [])))
        for u in data.get("users", [])
    }
    users.setdefault(GUEST.id, GUEST)
    return users
