import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base  # noqa: E402
from seed_data import seed_if_empty  # noqa: E402
import main  # noqa: E402
from algorithms import (  # noqa: E402
    insertion_sort_by_field,
    binary_search_by_name,
    format_roster_report,
    count_students_meeting_min_age,
)
from ai_service import cosine_similarity, mock_embed, summarize_notes, search_notes  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    """Create an isolated SQLite DB per test and override get_db."""
    test_db = tmp_path / "test_studytrack.db"
    engine = create_engine(
        f"sqlite:///{test_db}", connect_args={"check_same_thread": False}
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    seed_if_empty(db)
    db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[main.get_db] = override_get_db
    with TestClient(main.app) as c:
        yield c
    main.app.dependency_overrides.clear()


def test_student_crud_all_routes_and_409_404(client):
    # Root static UI & Swagger docs
    assert client.get("/").status_code == 200
    assert client.get("/docs").status_code == 200

    # Create
    res = client.post(
        "/students/",
        json={"name": "Test Student", "email": "test@example.com", "age": 22},
    )
    assert res.status_code == 201
    sid = res.json()["id"]

    # Duplicate email on POST -> 409 Conflict
    dup = client.post(
        "/students/",
        json={"name": "Other", "email": "test@example.com", "age": 23},
    )
    assert dup.status_code == 409

    # Get single student & 404
    assert client.get(f"/students/{sid}").status_code == 200
    assert client.get("/students/999999").status_code == 404

    # Filter min_age & pagination
    filtered = client.get("/students/?min_age=22")
    assert filtered.status_code == 200
    assert all(s["age"] >= 22 for s in filtered.json())

    paged = client.get("/students/?limit=2&offset=1")
    assert paged.status_code == 200
    assert len(paged.json()) == 2

    # Full PATCH update & duplicate email 409 on PATCH & missing 404
    upd = client.patch(
        f"/students/{sid}",
        json={"name": "Updated Student", "email": "updated@example.com", "age": 25},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Updated Student"
    assert upd.json()["age"] == 25

    dup_patch = client.patch(
        f"/students/{sid}",
        json={"email": "aditi.rao@example.com"},
    )
    assert dup_patch.status_code == 409
    assert client.patch("/students/999999", json={"age": 30}).status_code == 404

    # Delete -> 204, then 404
    assert client.delete(f"/students/{sid}").status_code == 204
    assert client.delete(f"/students/{sid}").status_code == 404
    assert client.get(f"/students/{sid}").status_code == 404


def test_course_crud_all_routes_and_cascade_delete(client):
    s = client.post(
        "/students/",
        json={"name": "Course Owner", "email": "owner@example.com", "age": 21},
    ).json()
    sid = s["id"]

    # Create course (valid & missing student 404)
    assert client.post(
        "/courses/",
        json={"course_name": "Ghost Course", "credits": 3, "student_id": 999999},
    ).status_code == 404

    c = client.post(
        "/courses/",
        json={"course_name": "Distributed Systems", "credits": 4, "student_id": sid},
    )
    assert c.status_code == 201
    cid = c.json()["id"]

    # List courses with student_id filter, pagination, get single, 404
    assert len(client.get(f"/courses/?student_id={sid}").json()) == 1
    assert len(client.get("/courses/?limit=2&offset=0").json()) == 2
    assert client.get(f"/courses/{cid}").status_code == 200
    assert client.get("/courses/999999").status_code == 404

    # Full course PATCH & invalid student_id 404 & missing course 404
    upd = client.patch(
        f"/courses/{cid}",
        json={"course_name": "Advanced Systems", "credits": 5},
    )
    assert upd.status_code == 200
    assert upd.json()["course_name"] == "Advanced Systems"
    assert client.patch(f"/courses/{cid}", json={"student_id": 999999}).status_code == 404
    assert client.patch("/courses/999999", json={"credits": 3}).status_code == 404

    # Course count endpoint & 404
    cnt = client.get(f"/students/{sid}/course-count")
    assert cnt.status_code == 200
    assert cnt.json()["course_count"] == 1
    assert client.get("/students/999999/course-count").status_code == 404

    # Delete course directly + 404
    c2 = client.post(
        "/courses/",
        json={"course_name": "Temp Course", "credits": 2, "student_id": sid},
    ).json()
    assert client.delete(f"/courses/{c2['id']}").status_code == 204
    assert client.delete(f"/courses/{c2['id']}").status_code == 404

    # Cascade delete: deleting student deletes their remaining course
    assert client.delete(f"/students/{sid}").status_code == 204
    assert client.get(f"/courses/{cid}").status_code == 404


def test_validation_errors_422(client):
    assert client.post(
        "/students/",
        json={"name": "Bad Age", "email": "bad@example.com", "age": 0},
    ).status_code == 422

    assert client.post(
        "/students/",
        json={"name": "Bad Email", "email": "invalid-email", "age": 20},
    ).status_code == 422

    assert client.patch(
        "/students/1",
        json={"email": "no-at-symbol"},
    ).status_code == 422

    assert client.post(
        "/courses/",
        json={"course_name": "Too Heavy", "credits": 9, "student_id": 1},
    ).status_code == 422


def test_algorithms_unit_and_routes(client):
    items = [{"name": "Zed", "email": "z@e.com", "age": 30}, {"name": "Amy", "email": "a@e.com", "age": 19}, {"name": "Bob", "email": "b@e.com", "age": 25}]
    insertion_sort_by_field(items, "age")
    assert [x["age"] for x in items] == [19, 25, 30]

    insertion_sort_by_field(items, "name")
    assert binary_search_by_name(items, "Bob")["age"] == 25
    assert binary_search_by_name(items, "Amy")["age"] == 19
    assert binary_search_by_name(items, "Zed")["age"] == 30
    assert binary_search_by_name(items, "Missing") == -1

    assert count_students_meeting_min_age(items, 25) == 2
    assert "[Age 19] Amy <a@e.com>" in format_roster_report(items)

    assert client.get("/students/sorted?by=age").status_code == 200
    assert client.get("/students/sorted?by=name").status_code == 200
    assert client.get("/students/search?name=Aditi%20Rao").status_code == 200
    assert client.get("/students/search?name=Nobody").status_code == 404
    assert client.get("/students/report?min_age=21").status_code == 200


def test_query_latency_under_50ms(client):
    start = time.perf_counter()
    res = client.get("/students/")
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert res.status_code == 200
    assert elapsed_ms < 50.0


def test_ai_summarize_save_search_and_fallback(client, monkeypatch):
    monkeypatch.setenv("AI_MODE", "mock")

    # Summarize & persist note on a new topic ("Docker")
    res = client.post(
        "/assistant/summarize",
        json={"text": "Docker Containers\nDocker packages apps into portable containers. Containers share the host kernel."},
    )
    assert res.status_code == 200
    data = res.json()
    assert "id" in data
    assert data["topic"] == "Docker Containers"
    note_id = data["id"]

    # Difficulty tiers: medium (40-100 words) and hard (>100 words)
    med = summarize_notes("word " * 50)
    hard = summarize_notes("word " * 110)
    assert med["difficulty"] == "medium"
    assert hard["difficulty"] == "hard"

    # Saved notes list includes the new note
    notes = client.get("/assistant/notes").json()
    assert any(n["id"] == note_id for n in notes)

    # Dynamic semantic search finds the new Docker note at rank #1; zero-query sorts by id
    search = client.get("/assistant/search?query=docker%20containers").json()
    assert search[0]["id"] == note_id
    assert search[0]["score"] > 0

    zero_search = search_notes("zzzz_unknown_term")
    assert [n["id"] for n in zero_search] == sorted(n["id"] for n in zero_search)

    # Real mode fallback when Groq raises an error
    monkeypatch.setenv("AI_MODE", "real")
    monkeypatch.setenv("GROQ_API_KEY", "invalid-test-key")
    import groq

    def failing_groq(*args, **kwargs):
        raise RuntimeError("Simulated API outage")

    monkeypatch.setattr(groq, "Groq", failing_groq)
    fallback_res = summarize_notes("Fallback Test\nThis should fall back cleanly.")
    assert fallback_res["topic"] == "Fallback Test"

    # Real mode success with mocked Groq client
    class FakeCompletions:
        def create(self, **kwargs):
            msg = SimpleNamespace(content='{"topic":"Mocked Groq","key_points":["Point 1"],"difficulty":"easy"}')
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    class FakeGroqClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr(groq, "Groq", FakeGroqClient)
    real_res = summarize_notes("Some real notes.")
    assert real_res["topic"] == "Mocked Groq"

    # Delete note
    assert client.delete(f"/assistant/notes/{note_id}").status_code == 204
    assert client.delete(f"/assistant/notes/{note_id}").status_code == 404


def test_cosine_similarity_zero_vector_guard():
    assert cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    v = mock_embed("binary search")
    assert cosine_similarity(v, v) == pytest.approx(1.0)
    empty = summarize_notes("   ")
    assert empty["topic"] == "untitled"
