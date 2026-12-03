"""Phase 2 integration tests: upload, background jobs, retries, duplicates, and provenance API."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select

from app.models.content import TextChunk
from app.services.ingestion.exceptions import TransientIngestionError
from app.services.ingestion.extractors import ExtractedSegment, ExtractionResult


def _create_course_and_lecture(client: FlaskClient) -> tuple[int, int]:
    course = client.post("/api/courses", json={"title": "CS301 OS"}).get_json()["data"]
    lecture = client.post(
        f"/api/courses/{course['id']}/lectures",
        json={"title": "Week 1: Memory"},
    ).get_json()["data"]
    return course["id"], lecture["id"]


def test_upload_ingest_provenance_and_delete_lifecycle(app: Flask, client: FlaskClient) -> None:
    _, lecture_id = _create_course_and_lecture(client)

    srt_content = (
        "1\n00:00:00,000 --> 00:00:05,000\nPaging maps virtual pages to physical frames.\n\n"
        "2\n00:00:05,500 --> 00:00:10,000\nA page fault triggers OS page replacement.\n"
    ).encode("utf-8")

    upload_res = client.post(
        f"/api/lectures/{lecture_id}/materials",
        data={"file": (io.BytesIO(srt_content), "lecture1.srt")},
        content_type="multipart/form-data",
    )
    assert upload_res.status_code == 202
    payload = upload_res.get_json()["data"]
    material_id = payload["material"]["id"]
    job_id = payload["job"]["id"]

    # Wait for background worker completion
    app.extensions["job_runner"].wait_for_job(job_id)

    job_res = client.get(f"/api/jobs/{job_id}")
    assert job_res.status_code == 200
    job_data = job_res.get_json()["data"]
    assert job_data["status"] == "completed"
    assert job_data["progress_pct"] == 100
    completed_event = next(
        event
        for event in job_data["log"]["events"]
        if event["stage"] == "completed"
    )
    assert completed_event["chunk_count"] == 2

    mat_res = client.get(f"/api/materials/{material_id}")
    assert mat_res.status_code == 200
    material_data = mat_res.get_json()["data"]
    assert material_data["status"] == "ready"
    assert material_data["metadata"]["chunk_count"] == 2

    session_factory = app.extensions["session_factory"]
    with session_factory() as session:
        chunks = session.scalars(
            select(TextChunk)
            .where(TextChunk.material_id == material_id)
            .order_by(TextChunk.chunk_index)
        ).all()
    assert len(chunks) == 2
    assert [chunk.text for chunk in chunks] == [
        "Paging maps virtual pages to physical frames.",
        "A page fault triggers OS page replacement.",
    ]

    seg_res = client.get(f"/api/materials/{material_id}/segments")
    assert seg_res.status_code == 200
    segments = seg_res.get_json()["data"]
    assert len(segments) == 2
    assert segments[0]["start_time_sec"] == 0.0
    assert segments[0]["end_time_sec"] == 5.0
    assert segments[1]["extraction_method"] == "subtitle_parser"

    # Duplicate upload (same SHA-256) in same lecture is rejected with 409
    dup_res = client.post(
        f"/api/lectures/{lecture_id}/materials",
        data={"file": (io.BytesIO(srt_content), "lecture1_copy.srt")},
        content_type="multipart/form-data",
    )
    assert dup_res.status_code == 409
    assert dup_res.get_json()["error"]["code"] == "DUPLICATE_MATERIAL"

    # Verify stored file exists before delete and is removed after delete
    upload_dir: Path = app.extensions["lecturelens_config"].upload_dir
    stored_files_before = list(upload_dir.rglob("*lecture1.srt"))
    assert len(stored_files_before) == 1

    del_res = client.delete(f"/api/materials/{material_id}")
    assert del_res.status_code == 200
    assert client.get(f"/api/materials/{material_id}").status_code == 404
    assert list(upload_dir.rglob("*lecture1.srt")) == []


def test_pdf_and_docx_real_upload_provenance(app: Flask, client: FlaskClient, tmp_path: Path) -> None:
    import docx
    import fitz

    _, lecture_id = _create_course_and_lecture(client)

    pdf_buf = io.BytesIO()
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Deadlock requires mutual exclusion, hold and wait, no preemption, and circular wait.")
    pdf_buf.write(doc.tobytes())
    doc.close()
    pdf_buf.seek(0)

    res_pdf = client.post(
        f"/api/lectures/{lecture_id}/materials",
        data={"file": (pdf_buf, "slides.pdf")},
        content_type="multipart/form-data",
    )
    assert res_pdf.status_code == 202
    pdf_job_id = res_pdf.get_json()["data"]["job"]["id"]
    pdf_mat_id = res_pdf.get_json()["data"]["material"]["id"]
    app.extensions["job_runner"].wait_for_job(pdf_job_id)

    pdf_segs = client.get(f"/api/materials/{pdf_mat_id}/segments").get_json()["data"]
    assert len(pdf_segs) == 1
    assert pdf_segs[0]["page_number"] == 1
    assert "Deadlock requires mutual exclusion" in pdf_segs[0]["raw_text"]

    docx_buf = io.BytesIO()
    wdoc = docx.Document()
    wdoc.add_heading("Concurrency", level=1)
    wdoc.add_paragraph("Mutex locks protect critical sections.")
    wdoc.save(docx_buf)
    docx_buf.seek(0)

    res_docx = client.post(
        f"/api/lectures/{lecture_id}/materials",
        data={"file": (docx_buf, "notes.docx")},
        content_type="multipart/form-data",
    )
    assert res_docx.status_code == 202
    docx_job_id = res_docx.get_json()["data"]["job"]["id"]
    docx_mat_id = res_docx.get_json()["data"]["material"]["id"]
    app.extensions["job_runner"].wait_for_job(docx_job_id)

    docx_segs = client.get(f"/api/materials/{docx_mat_id}/segments").get_json()["data"]
    assert len(docx_segs) == 2
    assert docx_segs[1]["section_path"] == "Concurrency"
    assert docx_segs[1]["paragraph_index"] == 1


def test_corrupted_extraction_and_transient_retry_behavior(
    app: Flask, client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, lecture_id = _create_course_and_lecture(client)

    # Corrupted SRT (no valid cues) passes UTF-8 text check, fails cleanly in worker
    bad_srt = client.post(
        f"/api/lectures/{lecture_id}/materials",
        data={"file": (io.BytesIO(b"this is not valid srt cues"), "broken.srt")},
        content_type="multipart/form-data",
    )
    assert bad_srt.status_code == 202
    bad_job_id = bad_srt.get_json()["data"]["job"]["id"]
    bad_mat_id = bad_srt.get_json()["data"]["material"]["id"]
    app.extensions["job_runner"].wait_for_job(bad_job_id)

    failed_job = client.get(f"/api/jobs/{bad_job_id}").get_json()["data"]
    assert failed_job["status"] == "failed"
    assert failed_job["retry_count"] == 0
    assert "no valid timestamped cues" in failed_job["error_message"].lower()

    failed_mat = client.get(f"/api/materials/{bad_mat_id}").get_json()["data"]
    assert failed_mat["status"] == "failed"

    # Transient failure triggers automatic retry and recovers on attempt 2
    attempts = {"count": 0}

    class _FlakyExtractor:
        def extract(self, _path, _config):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise TransientIngestionError("temporary model lock")
            return ExtractionResult(
                segments=[
                    ExtractedSegment(
                        segment_index=0,
                        paragraph_index=0,
                        extraction_method="plain_text",
                        raw_text="Recovered text on retry.",
                    )
                ]
            )

    monkeypatch.setattr(
        "app.workers.job_runner.get_extractor_for_modality",
        lambda _modality, _reg: _FlakyExtractor(),
    )

    ok_txt = client.post(
        f"/api/lectures/{lecture_id}/materials",
        data={"file": (io.BytesIO(b"Initial content."), "retry_test.txt")},
        content_type="multipart/form-data",
    )
    assert ok_txt.status_code == 202
    retry_job_id = ok_txt.get_json()["data"]["job"]["id"]
    app.extensions["job_runner"].wait_for_job(retry_job_id)

    recovered_job = client.get(f"/api/jobs/{retry_job_id}").get_json()["data"]
    assert recovered_job["status"] == "completed"
    assert recovered_job["retry_count"] == 1
    assert attempts["count"] == 2

    # Manual retry endpoint re-runs completed/failed job cleanly
    manual_retry = client.post(f"/api/jobs/{retry_job_id}/retry")
    assert manual_retry.status_code == 202
    app.extensions["job_runner"].wait_for_job(retry_job_id)
    assert client.get(f"/api/jobs/{retry_job_id}").get_json()["data"]["status"] == "completed"
