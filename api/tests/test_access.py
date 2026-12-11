"""Role-based access: data/docs/<group>/ needs the role <group>, admins see everything."""
import pytest

from app.users import GUEST, User, load_users


@pytest.fixture
def docs_dir(tmp_path):
    (tmp_path / "handbook.md").write_text("Our canteen opens at 11:30 every weekday.")
    (tmp_path / "hr").mkdir()
    (tmp_path / "hr" / "salaries.md").write_text("Salary band E3 for engineers ranges from 58,000 to 66,000 euros.")
    (tmp_path / "qa").mkdir()
    (tmp_path / "qa" / "complaints.md").write_text("Supplier Optikwerk had 7 complaints about coating defects in May.")
    return tmp_path


def sources(client, user):
    return [d["source"] for d in client.get("/documents", headers={"X-User": user}).json()]


def test_each_role_sees_public_plus_its_own_folder(client):
    client.post("/ingest")

    assert sources(client, "guest") == ["handbook.md"]
    assert sources(client, "anna") == ["handbook.md", "salaries.md"]
    assert sources(client, "max") == ["complaints.md", "handbook.md"]
    assert sources(client, "lena") == ["complaints.md", "handbook.md", "salaries.md"]


def test_documents_report_their_access_group(client):
    client.post("/ingest")

    docs = {d["source"]: d["access"] for d in client.get("/documents").json()}
    assert docs == {"handbook.md": "public", "salaries.md": "hr", "complaints.md": "qa"}


def test_answers_never_use_documents_the_user_may_not_read(client, service):
    client.post("/ingest")

    response = client.post("/ask", json={"question": "What is the salary band E3 for engineers?"}, headers={"X-User": "max"})

    assert all(s["source"] != "salaries.md" for s in response.json()["sources"])
    assert "58,000" not in service.client.last_messages[1]["content"]


def test_hr_user_gets_the_salary_document(client):
    client.post("/ingest")

    response = client.post("/ask", json={"question": "What is the salary band E3 for engineers?"}, headers={"X-User": "anna"})

    top = response.json()["sources"][0]
    assert top["source"] == "salaries.md"
    assert top["access"] == "hr"


def test_stats_are_filtered_too(client):
    client.post("/ingest")
    assert client.get("/stats", headers={"X-User": "guest"}).json() == {"documents": 1, "chunks": 1}


def test_only_admins_can_reindex(client):
    response = client.post("/ingest", headers={"X-User": "anna"})

    assert response.status_code == 403
    assert "administrators" in response.json()["detail"]


def test_no_header_means_guest(client):
    client.post("/ingest")
    response = client.get("/documents", headers={"X-User": ""})
    assert [d["source"] for d in response.json()] == ["handbook.md"]


def test_unknown_user_is_rejected(client):
    assert client.get("/documents", headers={"X-User": "mallory"}).status_code == 401


def test_users_endpoint_lists_demo_users(client):
    ids = [u["id"] for u in client.get("/users").json()]
    assert ids == ["anna", "max", "lena", "guest"]


def test_load_users_from_file(tmp_path):
    file = tmp_path / "users.json"
    file.write_text('{"users": [{"id": "anna", "name": "Anna", "roles": ["hr"]}]}')

    users = load_users(file)

    assert users["anna"] == User("anna", "Anna", "", ("hr",))
    assert users["guest"] == GUEST
    assert users["anna"].allowed_groups() == ["public", "hr"]


def test_missing_users_file_gives_guest_only(tmp_path):
    assert load_users(tmp_path / "nope.json") == {"guest": GUEST}


def test_admin_has_no_restriction():
    assert User("x", "X", roles=("admin",)).allowed_groups() is None
