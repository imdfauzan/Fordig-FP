"""HTTP tests against isolated cases and a rootless FAT32 image."""

import hashlib
import json
import shlex
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event

import pytest
import test_detect
from fastapi.testclient import TestClient

import web_app
from disktriage.protect import CustodyLog, hash_file, verify_chain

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
        command = result["cli_commands"]["equivalent_run_all"]
        name = "image.img" if upload else "disk.img"
        assert command.startswith("DISKTRIAGE_NSRL=cases/demo/inputs/nsrl.txt python run_all.py ")
        assert f"--image cases/demo/evidence/{name}" in command
        assert f"--expected-hash {before['sha256']}" in command
        assert str(tmp_path) not in command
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
        scans = result["detect_summary"]["carving_scans"]
        assert scans[0]["carving_scope"] == "unallocated"
        assert scans[0]["allocation_method"] == "fat"
        assert result["detect_summary"]["counts"]["ambiguous"] == sum(
            f["recovery_confidence"] == "ambiguous" for f in items
        )
        for item in items:
            assert item["recovery_reason"] and isinstance(item["health"]["checks"], list)
            assert item["allocation_verified"]
            if item["source_method"] in ("photorec", "python_carver"):
                assert item["carving_scope"] == "unallocated"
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
            if name == "photo.jpg":
                offset = items[index]["sector_info"]["byte_offset"]
                page = client.get(url + "/hex", params={"offset": offset, "length": 16}).json()
                assert page["hex"].startswith("ffd8ff")
                assert bytes.fromhex(page["hex"]) == preview.content[:16]

        case = tmp_path / "cases/demo"
        log = case / "custody/custody.jsonl"
        manifest = case / "out/manifest.json"
        evidence = Path(result["manifest"]["image_path"])
        saved = log.read_bytes(), manifest.read_bytes()
        for _ in range(2):
            check = client.post(url + "/reverify").json()
            assert check["initial_hashes"] == check["reverified_hashes"] == result["manifest"]["initial_hashes"]
            assert check["matches_initial"] and check["status"] == "INTEGRITY OK"
            assert check["chain_ok"] and check["chain_entries"] == chain.entries
            assert check["chain_message"] == chain.message
            assert check["expected_hash_check"] == result["manifest"]["expected_hash_check"]
            assert check["case_id"] == "demo" and check["image_name"] == evidence.name
            assert check["image_size"] == before["size"]
            assert datetime.fromisoformat(check["checked_at_utc"]).utcoffset() == timedelta(0)
        txt = client.get(url + "/verify-report.txt")
        assert txt.headers["content-type"] == "text/plain; charset=utf-8"
        assert txt.headers["content-disposition"] == 'attachment; filename="demo-verify-report.txt"'
        for key, label in (("md5", "MD5"), ("sha1", "SHA-1"), ("sha256", "SHA-256")):
            assert f"Initial {label}: {before[key]}" in txt.text
        assert f"Final SHA-256: {before['sha256']}" in txt.text
        assert f"Expected Hash Check: sha256 {before['sha256']} (MATCH)" in txt.text
        assert "INTEGRITY OK" in txt.text and chain.message in txt.text
        assert "FAT32 | 0 | 0x00000000" in txt.text
        for artifact in ("timeline", "hashes"):
            csv = client.get(f"{url}/export/{artifact}")
            assert csv.headers["content-type"] == "text/csv; charset=utf-8"
            assert csv.headers["content-disposition"] == f'attachment; filename="demo-{artifact}.csv"'
            assert csv.content == (case / "out" / f"{artifact}.csv").read_bytes()
        assert (log.read_bytes(), manifest.read_bytes()) == saved
        assert hash_file(evidence) == hash_file(image) == before
        assert verify_chain(log) == chain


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


@pytest.fixture
def saved_case(tmp_path):
    case = tmp_path / "cases/lab"
    out = case / "out"
    out.mkdir(parents=True)
    image = case / "evidence/lab disk.dd"
    image.parent.mkdir()
    image.write_bytes(bytes(4096) + b"\xff\xd8\xff\x00 ~\x7fABC" + bytes(4086))
    image.chmod(0o444)
    initial = hash_file(image)
    size = initial.pop("size")
    manifest = {
        "case_id": "lab", "image_path": str(image), "image_size": size, "initial_hashes": initial,
        "created_at_utc": "2026-12-17T00:00:00+00:00",
        "partitions": [{
            "index": 2, "sector_size": 4096, "start_sector": 1, "offset_bytes": 4096,
            "length_sectors": 1, "desc": "Data", "fstype": "NTFS",
        }],
    }
    (out / "manifest.json").write_text(json.dumps(manifest))
    (out / "timeline.csv").write_text("timestamp_utc,deleted\n")
    (out / "hashes.csv").write_text("path,sha256\n")
    custody = CustodyLog(case / "custody/custody.jsonl", "lab")
    custody.append("integrity_check", image, ok=True, final_sha256=initial["sha256"])
    return case


def test_hex_bounds_and_raw_report(tmp_path, saved_case):
    url = "/api/cases/lab"
    with TestClient(web_app.create_app(tmp_path)) as client:
        default = client.get(url + "/hex").json()
        assert default["offset"] == 0 and default["length"] == 512
        page = client.get(url + "/hex?offset=4096&length=10").json()
        assert page == {
            "case_id": "lab", "image_name": "lab disk.dd", "image_size": 8192, "sector_size": 4096,
            "offset": 4096, "offset_hex": "0x00001000", "sector": 1, "length": 10,
            "hex": "ffd8ff00207e7f414243", "ascii": ".... ~.ABC",
        }
        assert client.get(url + "/hex?length=4096").json()["length"] == 4096
        assert client.get(url + "/hex?offset=8191").json()["length"] == 1
        for query in ("length=4097", "length=0", "offset=-1"):
            assert client.get(url + "/hex?" + query).status_code == 422
        for offset in (8192, 8193, 2**64):
            assert client.get(f"{url}/hex?offset={offset}").status_code == 416
        text = client.get(url + "/verify-report.txt").text
        assert "Sector count: 2" in text and "2 | NTFS | 1 | 0x00001000 | 1 | Data" in text
        assert "raw image containers (.dd/.img/.raw) do not embed acquisition hashes" in text
        assert "CUSTODY CHAIN VERIFIED" in text and str(tmp_path) not in text
        assert client.post(url + "/reverify").json()["expected_hash_check"] is None


def test_only_staged_evidence_and_allowed_exports(tmp_path, saved_case):
    url = "/api/cases/lab"
    outside = tmp_path / "secret.dd"
    outside.write_bytes(b"private")
    out = saved_case / "out"
    manifest = out / "manifest.json"
    metadata = json.loads(manifest.read_text())
    metadata["image_path"] = str(outside)
    manifest.write_text(json.dumps(metadata))
    with TestClient(web_app.create_app(tmp_path)) as client:
        for method, endpoint in (("GET", "/hex"), ("POST", "/reverify")):
            assert client.request(method, url + endpoint).status_code == 404
        (saved_case / "evidence/secret.dd").symlink_to(outside)
        for method, endpoint in (("GET", "/hex"), ("POST", "/reverify")):
            assert client.request(method, url + endpoint).status_code in (400, 404)
        for artifact in ("manifest", "timeline.csv", "%2e%2e%2fmanifest.json", "hashes%2F..%2Fmanifest"):
            assert client.get(url + "/export/" + artifact).status_code in (400, 404)
        (out / "timeline.csv").unlink()
        assert client.get(url + "/export/timeline").status_code == 404
        (out / "timeline.csv").symlink_to(manifest)
        assert client.get(url + "/export/timeline").status_code == 404
        (saved_case / "evidence").rename(saved_case / "original")
        (saved_case / "evidence").symlink_to(out)
        manifest.write_text('{"image_path": "manifest.json"}')
        assert client.get(url + "/hex").status_code == 404
        manifest.write_text("{")
        assert client.get(url + "/hex").status_code == 409


def test_e01_is_not_raw(tmp_path, saved_case):
    manifest = saved_case / "out/manifest.json"
    metadata = json.loads(manifest.read_text())
    image = saved_case / "evidence/disk.E01"
    image.write_bytes(b"EVF")
    metadata["image_path"] = str(image)
    manifest.write_text(json.dumps(metadata))
    with TestClient(web_app.create_app(tmp_path)) as client:
        response = client.get("/api/cases/lab/hex")
        assert response.status_code == 415 and "E01" in response.json()["detail"]
        assert "raw image containers" not in client.get("/api/cases/lab/verify-report.txt").text


def test_invalid_manifest_fields_are_rejected(tmp_path, saved_case):
    manifest = saved_case / "out/manifest.json"
    metadata = json.loads(manifest.read_text())
    with TestClient(web_app.create_app(tmp_path)) as client:
        for invalid in ({"partitions": [None]}, {"expected_hash_check": {"expected": [1]}}):
            manifest.write_text(json.dumps({**metadata, **invalid}))
            for path in ("hex", "verify-report.txt", "result"):
                assert client.get("/api/cases/lab/" + path).status_code == 409
            assert client.post("/api/cases/lab/reverify").status_code == 409


def test_hash_mismatch_and_empty_custody(tmp_path, saved_case):
    url = "/api/cases/lab"
    log = saved_case / "custody/custody.jsonl"
    manifest = saved_case / "out/manifest.json"
    metadata = json.loads(manifest.read_text())
    other = bytearray(Path(metadata["image_path"]).read_bytes())
    other[0] ^= 1
    metadata["initial_hashes"]["sha256"] = hashlib.sha256(other).hexdigest()
    manifest.write_text(json.dumps(metadata))
    with TestClient(web_app.create_app(tmp_path)) as client:
        check = client.post(url + "/reverify").json()
        assert not check["matches_initial"] and check["status"] == "INTEGRITY FAIL"
        assert check["chain_ok"]
        txt = client.get(url + "/verify-report.txt").text
        assert "INTEGRITY FAIL" in txt and "verification passed" not in txt
        log.write_bytes(b"")
        check = client.post(url + "/reverify").json()
        assert not check["chain_ok"] and check["chain_entries"] == 0
        custody = client.get(url + "/result").json()["custody"]
        assert not custody["chain_ok"] and not custody["chain"]["valid"]
        assert "CUSTODY CHAIN FAILED" in client.get(url + "/verify-report.txt").text


def test_cli_commands_from_custody(tmp_path, saved_case, monkeypatch):
    log = saved_case / "custody/custody.jsonl"
    with TestClient(web_app.create_app(tmp_path)) as client:
        url = "/api/cases/lab/result"
        cli = client.get(url).json()["cli_commands"]
        assert not cli["executed_tools"]
        assert shlex.split(cli["equivalent_run_all"]) == [
            "python", "run_all.py", "--case-id", "lab", "--image", "cases/lab/evidence/lab disk.dd",
            "--cases-root", "replay-cases",
        ]
        custody = CustodyLog(log, "lab")
        custody.append("extract_cmd", "disk", cmd="fls -r disk.dd", returncode=0)
        custody.append("detect_cmd", "disk", cmd="icat disk.dd 123", returncode=-1)
        commands = client.get(url).json()["cli_commands"]["executed_tools"]
        assert commands == [
            {k: entry[k] for k in ("ts_utc", "action", "cmd", "returncode")}
            for entry in map(json.loads, log.read_text().splitlines()[1:])
        ]
        reference = tmp_path / "external nsrl.txt"
        reference.write_text("a" * 32)
        monkeypatch.setenv("DISKTRIAGE_NSRL", str(reference))
        command = client.get(url).json()["cli_commands"]["equivalent_run_all"]
        assert command.startswith("DISKTRIAGE_NSRL=") and str(tmp_path) not in command


def test_v2_auth_and_cors(tmp_path, saved_case, monkeypatch):
    monkeypatch.setenv("DISKTRIAGE_API_TOKEN", "test-token")
    monkeypatch.setenv("DISKTRIAGE_CORS_ORIGINS", "https://lab.example")
    headers = {"Origin": "https://lab.example", "Authorization": "Bearer test-token"}
    blocked = {**headers, "Origin": "https://other.example"}
    with TestClient(web_app.create_app(tmp_path)) as client:
        for path in ("reverify", "hex", "verify-report.txt", "export/timeline", "export/hashes", "result"):
            url = "/api/cases/lab/" + path
            method = "POST" if path == "reverify" else "GET"
            assert client.request(method, url).status_code == 401
            response = client.request(method, url, headers=headers)
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == headers["Origin"]
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["cache-control"] == "no-store"
            response = client.request(method, url, headers=blocked)
            assert "access-control-allow-origin" not in response.headers
            if method == "POST":
                assert response.status_code == 403
