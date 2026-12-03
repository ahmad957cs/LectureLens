"""Phase 1 integration tests: System, Courses, Lectures, and Learners REST APIs."""

from __future__ import annotations

from flask.testing import FlaskClient


def test_health_and_capabilities_endpoints(client: FlaskClient) -> None:
    health_res = client.get("/api/health")
    assert health_res.status_code == 200
    health_data = health_res.get_json()["data"]
    assert health_data["status"] == "ok"
    assert health_data["phase"] == 2
    assert isinstance(health_data["fts5_supported"], bool)

    caps_res = client.get("/api/capabilities")
    assert caps_res.status_code == 200
    caps = caps_res.get_json()["data"]
    assert caps["runtime"]["device_mode"] in {"cpu", "cuda"}
    assert caps["database"]["journal_mode"].lower() == "wal"
    assert caps["database"]["foreign_keys"] is True
    assert "python_packages" in caps
    assert "system_binaries" in caps


def test_default_learner_seeded_and_create_learner(client: FlaskClient) -> None:
    list_res = client.get("/api/learners")
    assert list_res.status_code == 200
    learners = list_res.get_json()["data"]
    assert len(learners) == 1
    assert learners[0]["name"] == "Default Learner"

    create_res = client.post(
        "/api/learners",
        json={"name": "Alice", "email": "alice@example.edu"},
    )
    assert create_res.status_code == 201
    created = create_res.get_json()["data"]
    assert created["name"] == "Alice"


def test_course_and_lecture_crud_lifecycle(client: FlaskClient) -> None:
    # Empty list initially
    res = client.get("/api/courses")
    assert res.status_code == 200
    assert res.get_json()["data"] == []

    # Validation check
    bad_res = client.post("/api/courses", json={"title": "   "})
    assert bad_res.status_code == 422

    # Create course
    create_course = client.post(
        "/api/courses",
        json={
            "title": "Introduction to Machine Learning",
            "code": "CS410",
            "description": "Supervised and unsupervised learning foundations",
        },
    )
    assert create_course.status_code == 201
    course = create_course.get_json()["data"]
    course_id = course["id"]
    assert course["title"] == "Introduction to Machine Learning"
    assert course["code"] == "CS410"

    # Update course
    patch_course = client.patch(
        f"/api/courses/{course_id}",
        json={"title": "Machine Learning Foundations"},
    )
    assert patch_course.status_code == 200
    assert patch_course.get_json()["data"]["title"] == "Machine Learning Foundations"

    # Create two lectures (auto-incrementing order_index)
    lec1_res = client.post(
        f"/api/courses/{course_id}/lectures",
        json={"title": "Linear Regression & Gradient Descent"},
    )
    assert lec1_res.status_code == 201
    lec1 = lec1_res.get_json()["data"]
    assert lec1["order_index"] == 1

    lec2_res = client.post(
        f"/api/courses/{course_id}/lectures",
        json={"title": "Logistic Regression & Bias-Variance"},
    )
    assert lec2_res.status_code == 201
    lec2 = lec2_res.get_json()["data"]
    assert lec2["order_index"] == 2

    # List lectures in order
    list_lecs = client.get(f"/api/courses/{course_id}/lectures")
    assert list_lecs.status_code == 200
    assert [l["title"] for l in list_lecs.get_json()["data"]] == [
        "Linear Regression & Gradient Descent",
        "Logistic Regression & Bias-Variance",
    ]

    # Update lecture
    patch_lec = client.patch(
        f"/api/lectures/{lec2['id']}",
        json={"description": "Classification fundamentals"},
    )
    assert patch_lec.status_code == 200
    assert patch_lec.get_json()["data"]["description"] == "Classification fundamentals"

    # Delete lecture
    del_lec = client.delete(f"/api/lectures/{lec1['id']}")
    assert del_lec.status_code == 200
    assert client.get(f"/api/lectures/{lec1['id']}").status_code == 404

    # Delete course cascades cleanly
    del_course = client.delete(f"/api/courses/{course_id}")
    assert del_course.status_code == 200
    assert client.get(f"/api/courses/{course_id}").status_code == 404
    assert client.get(f"/api/lectures/{lec2['id']}").status_code == 404
