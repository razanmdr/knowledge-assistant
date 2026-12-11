"""Login with hashed passwords and signed tokens."""
import time

import jwt
import pytest

from app.users import authenticate, create_token, hash_password, user_from_token, verify_password
from tests.conftest import SECRET, USERS


def test_password_hash_round_trip():
    stored = hash_password("geheim")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("geheim", stored)
    assert not verify_password("falsch", stored)


def test_same_password_gets_different_hashes():
    assert hash_password("demo") != hash_password("demo")


@pytest.mark.parametrize("stored", ["", "plain-text", "md5$1$abc$def"])
def test_malformed_hashes_never_match(stored):
    assert not verify_password("demo", stored)


def test_authenticate_is_case_insensitive_for_the_username():
    assert authenticate(USERS, " LENA ", "demo").id == "lena"
    assert authenticate(USERS, "lena", "wrong") is None
    assert authenticate(USERS, "nobody", "demo") is None


def test_token_round_trip_and_tampering():
    token = create_token(USERS["anna"], SECRET, 1)
    assert user_from_token(token, SECRET, USERS).id == "anna"
    assert user_from_token(token, "other-secret", USERS) is None
    assert user_from_token(token + "x", SECRET, USERS) is None


def test_expired_token_is_rejected():
    token = jwt.encode({"sub": "anna", "exp": int(time.time()) - 10}, SECRET, algorithm="HS256")
    assert user_from_token(token, SECRET, USERS) is None


def test_token_for_deleted_user_is_rejected():
    token = create_token(USERS["anna"], SECRET, 1)
    assert user_from_token(token, SECRET, {"lena": USERS["lena"]}) is None


def test_login_endpoint(client):
    response = client.post("/login", json={"username": "anna", "password": "demo"}, headers={"Authorization": ""})

    body = response.json()
    assert response.status_code == 200
    assert body["user"] == {"id": "anna", "name": "Anna Becker", "department": "Personal", "roles": ["hr"]}
    me = client.get("/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.json()["id"] == "anna"


def test_login_with_wrong_password(client):
    response = client.post("/login", json={"username": "anna", "password": "nope"}, headers={"Authorization": ""})
    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong username or password"


def test_password_hash_is_never_returned(client):
    body = client.post("/login", json={"username": "lena", "password": "demo"}).text
    assert "pbkdf2" not in body


@pytest.mark.parametrize("path", ["/me", "/documents", "/stats"])
def test_protected_endpoints_need_a_token(client, path):
    assert client.get(path, headers={"Authorization": ""}).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_health_and_config_are_public(client, docs_dir):
    (docs_dir.parent / "app.json").write_text('{"name": "Testfirma", "examples": {"de": ["Frage?"]}}')

    assert client.get("/health", headers={"Authorization": ""}).status_code == 200
    config = client.get("/config", headers={"Authorization": ""}).json()
    assert config == {"name": "Testfirma", "examples": {"de": ["Frage?"]}, "login_hint": {}}


def test_config_without_app_file_has_defaults(client):
    assert client.get("/config").json()["name"] == "Knowledge Assistant"
