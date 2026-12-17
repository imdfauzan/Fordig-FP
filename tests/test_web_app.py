"""HTTP tests against isolated cases and a rootless FAT32 image."""

import hashlib
import json
import shutil
import time
from pathlib import Path
from threading import Event

import pytest
import test_detect
from fastapi.testclient import TestClient

import web_app
from disktriage.protect import hash_file, verify_chain

fat32_deleted_image = test_detect.fat32_deleted_image


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for var in ("API_TOKEN", "MAX_UPLOAD_MB", "CORS_ORIGINS", "NSRL"):
        monkeypatch.delenv("DISKTRIAGE_" + var, raising=False)
    (tmp_path / "test_data").mkdir()


def test_health_static_auth_and_cors(tmp_path, monkeypatch):
    monkeypatch.setenv("DISKTRIAGE_API_TOKEN", "test-token")
    monkeypatch.setenv("DISKTRIAGE_CORS_ORIGINS", "https://lab.example")
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<title>Test</title>")
    (web / "app.js").write_text("void 0")
    with TestClient(web_app.create_app(tmp_path)) as client:
        assert client.get("/").text == "<title>Test</title>"
        assert client.get("/static/app.js").text == "void 0"
        assert client.get("/api/health").status_code == 401
        assert client.post("/api/triage/run").status_code == 401
        assert client.get("/api/jobs/a/events", headers={"Authorization": "Bearer wrong"}).status_code == 401
        headers = {"Origin": "https://lab.example", "Authorization": "Bearer test-token"}
        res = client.get("/api/health", headers=headers)
        assert res.headers["access-control-allow-origin"] == headers["Origin"]
        assert res.json()["status"] == "ok"
        assert res.json()["max_upload_mb"] == 100
        assert set(res.json()["tools"]) == {"pytsk3", "fls", "icat", "mactime", "photorec"}
        assert res.json()["primary_formats"] == [".img", ".dd", ".raw"]
        headers["Origin"] = "https://other.example"
        assert client.post("/api/triage/run", headers=headers).status_code == 403


def test_input_boundaries(tmp_path, monkeypatch):
    monkeypatch.setenv("DISKTRIAGE_MAX_UPLOAD_MB", "1")
    data = tmp_path / "test_data"
    for name in ("a.img", "b.dd", "c.raw", "d.E01", "ignore.bin"):
        (data / name).write_bytes(b"input")
    (tmp_path / "outside.img").write_bytes(b"outside")
    (data / "link.img").symlink_to(tmp_path / "outside.img")
    with TestClient(web_app.create_app(tmp_path)) as client:
        assert [i["name"] for i in client.get("/api/local-images").json()] == [
            "a.img",
            "b.dd",
            "c.raw",
            "d.E01",
        ]
        url = "/api/triage/run"
        fields = {"case_id": "safe", "local_image": "a.img"}
        for invalid in (
            {"case_id": "../outside"},
            {"case_id": "-bad"},
            {"case_id": "a" * 65},
            {"local_image": "../outside.img"},
            {"local_image": "link.img"},
            {"nsrl_path": "../hashes.csv"},
            {"local_image": "ignore.bin"},
        ):
            assert client.post(url, data={**fields, **invalid}).status_code == 400
        assert client.post(url, data=fields, files={"image_file": ("a.img", b"x")}).status_code == 400
        for size in (1024**2 + 1, 3 * 1024**2):
            assert (
                client.post(
                    url, data={"case_id": "safe"}, files={"image_file": ("a.img", bytes(size))}
                ).status_code
                == 413
            )
        assert not (tmp_path / "cases/safe").exists()


@pytest.mark.parametrize("upload", [False, True])
def test_triage_end_to_end(tmp_path, fat32_deleted_image, upload, monkeypatch):
    src, expected = fat32_deleted_image
    data = tmp_path / "test_data"
    image = Path(shutil.copyfile(src, data / "disk.img"))
    before = hash_file(image)
    md5 = hashlib.md5((tmp_path / "src/secret.txt").read_bytes()).hexdigest()
    fields = {"case_id": "demo", "expected_hash": before["sha256"]}
    files = {}
    original = web_app.run_pipeline
    staged = []
    collecting = Event()
    resume = Event()

    def observe(case_id, path, **kwargs):
        staged.append((path, path.stat().st_mode & 0o777))
        emit = kwargs["progress_callback"]

        def progress(event):
            emit(event)
            if event["stage"] == "collect":
                collecting.set()
                assert resume.wait(10)

        kwargs["progress_callback"] = progress
        return original(case_id, path, **kwargs)

    monkeypatch.setattr(web_app, "run_pipeline", observe)
    if upload:
        files = {"image_file": ("disk.img", image.read_bytes()), "nsrl_file": ("hashes.txt", md5)}
    else:
        (data / "hashes.txt").write_text(md5)
        fields.update(local_image="test_data/disk.img", nsrl_path="hashes.txt")
    url = "/api/cases/demo"
    with TestClient(web_app.create_app(tmp_path)) as client:
        res = client.post("/api/triage/run", data=fields, files=files)
        assert res.status_code == 202
        job = "/api/jobs/" + res.json()["job_id"]
        try:
            assert collecting.wait(5)
            active = client.get(url + "/status").json()
            assert active["status"] == "running" and active["stage"] == "collect"
            assert client.get(url + "/result").status_code == 409
            duplicate = client.post("/api/triage/run", data={"case_id": "demo", "local_image": "disk.img"})
            assert duplicate.status_code == 409
        finally:
            resume.set()
        deadline = time.monotonic() + 60
        while True:
            state = client.get(url + "/status").json()
            if state["status"] not in ("queued", "running"):
                break
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert state["status"] == "completed"
        assert "events" not in state
        response = client.get(job + "/events")
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith("data: ")]
        assert events == client.get(job).json()["events"]
        assert [e["stage"] for e in events] == [
            "collect",
            "extract",
            "detect",
            "protect",
            "verify",
            "report",
            "done",
        ]
        assert [e["step"] for e in events] == [1, 2, 3, 4, 5, 6, 6]
        tail = client.get(job + "/events", headers={"Last-Event-ID": "6"}).text
        assert tail.count("data: ") == 1 and '"stage": "done"' in tail
        assert client.get(url + "/report.pdf").content.startswith(b"%PDF")
        assert client.get("/api/cases").json()[0]["has_report_pdf"] is True
    if upload:
        assert staged[0][1] == 0o444 and not staged[0][0].exists()
    assert hash_file(image) == before

    with TestClient(web_app.create_app(tmp_path)) as client:
        assert (
            client.post("/api/triage/run", data={"case_id": "demo", "local_image": "disk.img"}).status_code
            == 409
        )
        result = client.get(url + "/result").json()
        assert result["manifest"]["expected_hash_check"]["match"]
        assert result["integrity"]["status"] == "INTEGRITY OK"
        chain = verify_chain(tmp_path / "cases/demo/custody/custody.jsonl")
        assert result["custody"]["chain"]["entries"] == chain.entries
        assert result["custody"]["chain_ok"] and result["custody"]["actions"]["report_generated"] == 1
        entries = client.get(url + "/custody", params={"offset": chain.entries - 1, "limit": 1}).json()
        assert len(entries) == 1 and entries[0]["action"] == "report_generated"
        assert entries[0]["sha256"] == hash_file(tmp_path / "cases/demo/out/report.pdf")["sha256"]
        assert client.get(url + "/custody?offset=-1").status_code == 422
        assert client.get(url + "/custody?limit=101").status_code == 422
        assert result["nsrl"]["known_good"][0]["sha256"] == expected["secret.txt"]
        assert result["nsrl"]["evidence"]
        assert "browser_history" in result and "recent_files" in result
        timeline = client.get(url + "/result?deleted_only=true&search=ECRET&limit=1").json()["timeline"]
        assert len(timeline) == 1 and timeline[0]["deleted"].lower() == "true"
        items = result["detect_summary"]["recovered_files"]
        for name, mime in (
            ("secret.txt", "text/plain"),
            ("photo.jpg", "image/jpeg"),
            ("report.pdf", "application/pdf"),
        ):
            index = next(i for i, item in enumerate(items) if item["sha256"] == expected[name])
            assert items[index]["sector_info"]["start_sector"] is not None
            preview = client.get(f"{url}/recovered/{index}/preview")
            assert preview.headers["x-content-type-options"] == "nosniff"
            assert preview.headers["content-type"].startswith(mime)
            assert hashlib.sha256(preview.content).hexdigest() == expected[name]


def test_preview_restricts_paths_sizes_and_mime(tmp_path):
    out = tmp_path / "cases/test/out"
    recovered = out / "recovered"
    recovered.mkdir(parents=True)
    manifest = out / "manifest.json"
    manifest.write_text("{}")
    (recovered / "escape.txt").symlink_to(manifest)
    (recovered / "long.txt").write_bytes(b"t" * 70000)
    (recovered / "bad.png").write_bytes(b"<html>")
    (recovered / "large.pdf").write_bytes(b"%PDF-" + bytes(web_app.INLINE_LIMIT))
    paths = [
        manifest,
        recovered / "escape.txt",
        recovered / "long.txt",
        recovered / "bad.png",
        recovered / "large.pdf",
    ]
    (out / "detect_summary.json").write_text(
        json.dumps({"recovered_files": [{"path": str(p)} for p in paths]})
    )
    with TestClient(web_app.create_app(tmp_path)) as client:

        def preview(index):
            return client.get(f"/api/cases/test/recovered/{index}/preview")

        assert preview(-1).status_code == preview(5).status_code == 404
        assert preview(0).status_code == preview(1).status_code == 400
        assert len(preview(2).content) == 65536
        for index in (3, 4):
            assert preview(index).headers["content-disposition"].startswith("attachment")


def test_failed_job_closes_stream(tmp_path):
    (tmp_path / "test_data/file.dd").write_bytes(b"wrong hash")
    with TestClient(web_app.create_app(tmp_path)) as client:
        payload = {"case_id": "failed", "local_image": "file.dd", "expected_hash": "0" * 64}
        res = client.post("/api/triage/run", data=payload)
        job = "/api/jobs/" + res.json()["job_id"]
        assert '"stage": "error"' in client.get(job + "/events").text
        assert client.get(job).json()["status"] == "failed"
        assert client.get("/api/cases/failed/result").status_code == 409
