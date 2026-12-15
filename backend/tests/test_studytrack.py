import sys
from pathlib import Path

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
from algorithms import insertion_sort_by_field, binary_search_by_name  # noqa: E402
from ai_service import cosine_similarity, mock_embed, summarize_notes, generate_quiz  # noqa: E402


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


def test_student_crud_and_duplicate_409(client):
    # Create
    res = client.post(
        "/students/",
        json={"name": "Test Student", "email": "test@example.com", "age": 22},
    )
    assert res.status_code == 201
    sid = res.json()["id"]

    # Duplicate email -> 409 Conflict
    dup = client.post(
        "/students/",
        json={"name": "Other", "email": "test@example.com", "age": 23},
    )
    assert dup.status_code == 409

    # Full PATCH update (name, email, age)
    upd = client.patch(
        f"/students/{sid}",
        json={"name": "Updated Student", "email": "updated@example.com", "age": 25},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Updated Student"
    assert upd.json()["age"] == 25

    # Pagination
    paged = client.get("/students/?limit=2&offset=1")
    assert paged.status_code == 200
    assert len(paged.json()) == 2

    # Delete -> 204, then 404
    assert client.delete(f"/students/{sid}").status_code == 204
    assert client.get(f"/students/{sid}").status_code == 404


def test_course_crud_and_cascade_delete(client):
    s = client.post(
        "/students/",
        json={"name": "Course Owner", "email": "owner@example.com", "age": 21},
    ).json()
    sid = s["id"]

    # Create course
    c = client.post(
        "/courses/",
        json={"course_name": "Distributed Systems", "credits": 4, "student_id": sid},
    )
    assert c.status_code == 201
    cid = c.json()["id"]

    # Full course PATCH
    upd = client.patch(
        f"/courses/{cid}",
        json={"course_name": "Advanced Systems", "credits": 5},
    )
    assert upd.status_code == 200
    assert upd.json()["course_name"] == "Advanced Systems"
    assert upd.json()["credits"] == 5

    # Course count endpoint
    cnt = client.get(f"/students/{sid}/course-count")
    assert cnt.status_code == 200
    assert cnt.json()["course_count"] == 1

    # Cascade delete: deleting student deletes their course
    assert client.delete(f"/students/{sid}").status_code == 204
    assert client.get(f"/courses/{cid}").status_code == 404


def test_validation_errors_422(client):
    bad_age = client.post(
        "/students/",
        json={"name": "Bad Age", "email": "bad@example.com", "age": 0},
    )
    assert bad_age.status_code == 422

    bad_email = client.post(
        "/students/",
        json={"name": "Bad Email", "email": "invalid-email", "age": 20},
    )
    assert bad_email.status_code == 422

    bad_credits = client.post(
        "/courses/",
        json={"course_name": "Too Heavy", "credits": 9, "student_id": 1},
    )
    assert bad_credits.status_code == 422


def test_algorithms_unit_and_routes(client):
    items = [{"name": "Zed", "age": 30}, {"name": "Amy", "age": 19}, {"name": "Bob", "age": 25}]
    insertion_sort_by_field(items, "age")
    assert [x["age"] for x in items] == [19, 25, 30]

    insertion_sort_by_field(items, "name")
    assert binary_search_by_name(items, "Bob")["age"] == 25
    assert binary_search_by_name(items, "Missing") == -1

    assert client.get("/students/sorted?by=age").status_code == 200
    assert client.get("/students/search?name=Aditi%20Rao").status_code == 200
    assert client.get("/students/search?name=Nobody").status_code == 404
    assert client.get("/students/report?min_age=21").status_code == 200


def test_ai_summarize_save_search_and_quiz(client, monkeypatch):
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

    # Saved notes list includes the new note
    notes = client.get("/assistant/notes").json()
    assert any(n["id"] == note_id for n in notes)

    # Dynamic semantic search finds the new Docker note at rank #1
    search = client.get("/assistant/search?query=docker%20containers").json()
    assert search[0]["id"] == note_id
    assert search[0]["score"] > 0

    # Quiz generation
    quiz = client.post(
        "/assistant/quiz",
        json={"text": "Docker Containers\nDocker packages apps into portable containers."},
    )
    assert quiz.status_code == 200
    assert len(quiz.json()["questions"]) == 3

    # Delete note
    assert client.delete(f"/assistant/notes/{note_id}").status_code == 204
    assert client.delete(f"/assistant/notes/{note_id}").status_code == 404


def test_cosine_similarity_zero_vector_guard():
    assert cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    v = mock_embed("binary search")
    assert cosine_similarity(v, v) == pytest.approx(1.0)
    empty = summarize_notes("   ")
    assert empty["topic"] == "untitled"
    assert generate_quiz("   ")["questions"] == []
