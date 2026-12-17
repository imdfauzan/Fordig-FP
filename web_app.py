"""Local HTTP interface to disktriage. Run one process for the in-memory job registry."""

from __future__ import annotations

import asyncio
import codecs
import csv
import json
import logging
import os
import re
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles

from disktriage import collect, report
from disktriage.protect import CustodyLog, verify_chain
from run_all import run_pipeline

BASE = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)
CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
PRIMARY = (".img", ".dd", ".raw")
IMAGES = (*PRIMARY, ".e01")
NSRL = (".txt", ".csv", ".db", ".sqlite")
MIB = 1024 * 1024
INLINE_LIMIT = 10 * MIB
DEFAULT_ORIGINS = "http://localhost:8000,http://127.0.0.1:8000"


def inside(root: Path, name: str | Path) -> Path:
    path = root / name
    try:
        resolved = path.resolve()
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(400, "Invalid path")
    if ".." in path.parts or not resolved.is_relative_to(root.resolve()):
        raise HTTPException(400, "Path outside allowed directory")
    return resolved


def local_file(root: Path, value: str, formats: tuple[str, ...]) -> Path:
    name = value.removeprefix("test_data/")
    path = inside(root, name)
    if path.suffix.lower() not in formats or not path.is_file():
        raise HTTPException(400, "Invalid local file")
    return path


def stage(upload: UploadFile, dest: Path, formats: tuple[str, ...], maximum: int) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in formats or not upload.size:
        raise HTTPException(400, "Empty or unsupported upload")
    if upload.size > maximum:
        raise HTTPException(413, "Upload too large")
    path = dest.with_suffix(suffix)
    with path.open("xb") as target:
        shutil.copyfileobj(upload.file, target)
    path.chmod(0o444)
    return path


@dataclass
class Job:
    case_id: str
    job_id: str = field(default_factory=lambda: uuid4().hex)
    events: list[dict] = field(default_factory=list)

    def emit(self, event: dict) -> None:
        self.events.append({**event, "ts_utc": datetime.now(timezone.utc).isoformat()})

    def snapshot(self, history: bool = False) -> dict:
        events = self.events.copy()
        last = events[-1] if events else {"stage": "queued", "step": 0}
        status = {"queued": "queued", "done": "completed", "error": "failed"}.get(last["stage"], "running")
        data = {"job_id": self.job_id, "case_id": self.case_id, "status": status, **last}
        if history:
            data["events"] = events
        return data

    def execute(
        self, case: Path, image: Path, expected: str | None, nsrl: Path | None, staging: TemporaryDirectory
    ) -> None:
        try:
            if nsrl:
                # Retain the reference used for this PDF when the case is reopened.
                inputs = case / "inputs"
                inputs.mkdir()
                nsrl = Path(shutil.copyfile(nsrl, inputs / ("nsrl" + nsrl.suffix.lower())))
                nsrl.chmod(0o444)
                custody = CustodyLog(case / "custody/custody.jsonl", self.case_id)
                custody.hash_and_log(nsrl, action="nsrl_input", source_method="nsrl")
            run_pipeline(
                self.case_id,
                image,
                cases_root=case.parent,
                expected_hash=expected,
                progress_callback=self.emit,
                nsrl_path=nsrl,
            )
        except Exception as exc:
            logger.exception("Triage failed for %s", self.case_id)
            message = "Expected hash mismatch" if str(exc).startswith("Expected ") else "Triage failed"
            self.emit({"stage": "error", "step": self.snapshot()["step"], "error": message})
        finally:
            staging.cleanup()


def preview_response(path: Path):
    with path.open("rb") as stream:
        head = stream.read(16)
        if path.suffix.lower() in (".txt", ".log", ".csv", ".json", ".md", ".xml", ".ini"):
            stream.seek(0)
            data = stream.read(65537)
            try:
                text, _ = codecs.utf_8_decode(data[:65536], "strict", len(data) <= 65536)
            except UnicodeDecodeError:
                pass
            else:
                if "\x00" not in text:
                    return PlainTextResponse(text)
    signatures = {
        b"\xff\xd8\xff": "image/jpeg",
        b"\x89PNG\r\n\x1a\n": "image/png",
        b"GIF87a": "image/gif",
        b"GIF89a": "image/gif",
        b"%PDF-": "application/pdf",
    }
    if path.stat().st_size <= INLINE_LIMIT:
        for signature, mime in signatures.items():
            if head.startswith(signature):
                return FileResponse(
                    path, media_type=mime, filename=path.name, content_disposition_type="inline"
                )
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


class UploadLimit:
    """Bound multipart spooling even when a proxy sends chunked data."""

    def __init__(self, app, maximum: int):
        self.app = app
        self.maximum = maximum

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        remaining = self.maximum

        async def limited():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Upload too large")
            return message

        await self.app(scope, limited, send)


def create_app(root: Path = BASE) -> FastAPI:
    root = root.resolve()
    cases = root / "cases"
    images = root / "test_data"
    web = root / "web"
    maximum = int(os.getenv("DISKTRIAGE_MAX_UPLOAD_MB", "100"))
    token = os.getenv("DISKTRIAGE_API_TOKEN", "")
    origins = [
        s.strip() for s in os.getenv("DISKTRIAGE_CORS_ORIGINS", DEFAULT_ORIGINS).split(",") if s.strip()
    ]
    jobs: dict[str, Job] = {}
    by_case: dict[str, Job] = {}
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="triage")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await asyncio.to_thread(executor.shutdown)

    app = FastAPI(title="disktriage", lifespan=lifespan)
    app.add_middleware(UploadLimit, maximum=2 * maximum * MIB + 65536)

    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        if not request.scope["path"].startswith("/api/"):
            return await call_next(request)
        if token and not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
        ):
            return JSONResponse({"detail": "Unauthorized"}, 401, headers={"WWW-Authenticate": "Bearer"})
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin not in origins:
                return JSONResponse({"detail": "Origin not allowed"}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
    )

    @app.get("/")
    def index():
        page = inside(web, "index.html")
        return FileResponse(page) if page.is_file() else {"status": "ok", "health": "/api/health"}

    if web.is_dir():
        app.mount("/static", StaticFiles(directory=web), name="static")

    @app.get("/api/health")
    def health():
        tools = {name: bool(shutil.which(name)) for name in ("fls", "icat", "mactime", "photorec")}
        return {
            "status": "ok",
            "tools": {"pytsk3": collect.pytsk3 is not None, **tools},
            "max_upload_mb": maximum,
            "primary_formats": PRIMARY,
        }

    @app.get("/api/local-images")
    def local_images():
        return [
            {
                "name": p.name,
                "path": f"test_data/{p.name}",
                "size": p.stat().st_size,
                "primary": p.suffix.lower() in PRIMARY,
            }
            for p in sorted(images.glob("*"))
            if p.suffix.lower() in IMAGES and not p.is_symlink() and p.is_file()
        ]

    def case_path(case_id: str) -> Path:
        if not CASE_ID.fullmatch(case_id):
            raise HTTPException(400, "Invalid case ID")
        case = cases / case_id
        if case.is_symlink():
            raise HTTPException(400, "Invalid case directory")
        return inside(cases, case_id)

    def ready(case_id: str) -> Path:
        case = case_path(case_id)
        if case_id in by_case and by_case[case_id].snapshot()["status"] != "completed":
            raise HTTPException(409, "Case not complete")
        if not inside(case, "out/manifest.json").is_file():
            raise HTTPException(404, "Case not found")
        return case

    @app.post("/api/triage/run", status_code=202)
    def start(
        case_id: Annotated[str, Form()],
        local_image: Annotated[str | None, Form()] = None,
        image_file: Annotated[UploadFile | None, File()] = None,
        expected_hash: Annotated[str | None, Form()] = None,
        nsrl_file: Annotated[UploadFile | None, File()] = None,
        nsrl_path: Annotated[str | None, Form()] = None,
    ):
        case = case_path(case_id)
        if bool(local_image) == bool(image_file) or (nsrl_file and nsrl_path):
            raise HTTPException(400, "Choose one image and at most one NSRL source")
        if expected_hash and (
            len(expected_hash) not in (32, 40, 64) or not re.fullmatch("[a-fA-F0-9]+", expected_hash)
        ):
            raise HTTPException(400, "Invalid expected hash")
        staging = TemporaryDirectory(prefix="disktriage-")
        try:
            temp = Path(staging.name)
            image = (
                stage(image_file, temp / "image", IMAGES, maximum * MIB)
                if image_file
                else local_file(images, local_image, IMAGES)
            )
            nsrl = None
            if nsrl_file:
                nsrl = stage(nsrl_file, temp / "nsrl", NSRL, maximum * MIB)
            elif nsrl_path:
                nsrl = local_file(images, nsrl_path, NSRL)
            elif os.getenv("DISKTRIAGE_NSRL"):
                nsrl = Path(os.environ["DISKTRIAGE_NSRL"])
            try:
                case.mkdir(parents=True, mode=0o700, exist_ok=False)
            except FileExistsError:
                raise HTTPException(409, "Case ID already exists")
            job = Job(case_id)
            jobs[job.job_id] = by_case[case_id] = job
            executor.submit(job.execute, case, image, expected_hash, nsrl, staging)
        except Exception:
            staging.cleanup()
            raise
        return {"job_id": job.job_id, "case_id": case_id}

    def get_job(job_id: str) -> Job:
        if job_id not in jobs:
            raise HTTPException(404, "Job not found")
        return jobs[job_id]

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str):
        return get_job(job_id).snapshot(history=True)

    @app.get("/api/cases/{case_id}/status")
    def case_status(case_id: str):
        if case_id in by_case:
            return by_case[case_id].snapshot()
        case = ready(case_id)
        complete = inside(case, "out/report.pdf").is_file()
        return {
            "case_id": case_id,
            "status": "completed" if complete else "incomplete",
            "stage": "done" if complete else None,
            "step": 6 if complete else None,
        }

    @app.get("/api/jobs/{job_id}/events")
    async def events(job_id: str, request: Request):
        job = get_job(job_id)

        async def stream():
            cursor = request.headers.get("last-event-id", "0")
            index = int(cursor) if cursor.isdecimal() and len(cursor) < 10 else 0
            idle = 0
            while True:
                snapshot = job.snapshot(history=True)
                for event in snapshot["events"][index:]:
                    index += 1
                    yield f"id: {index}\ndata: {json.dumps(event)}\n\n"
                    idle = 0
                if snapshot["status"] in ("completed", "failed"):
                    return
                await asyncio.sleep(0.2)
                idle += 1
                if idle == 75:
                    yield ": keepalive\n\n"
                    idle = 0

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.get("/api/cases")
    def list_cases():
        summaries = []
        for directory in sorted(cases.glob("*")):
            if not directory.is_dir() or directory.is_symlink() or not CASE_ID.fullmatch(directory.name):
                continue
            try:
                case = ready(directory.name)
                manifest = report._load_json(inside(case, "out/manifest.json"))
                detect = report._load_json(inside(case, "out/detect_summary.json"))
                custody = report._load_custody(inside(case, "custody/custody.jsonl"))
                summaries.append(
                    {
                        "case_id": case.name,
                        "generated_at_utc": detect.get("generated_at_utc") or manifest.get("created_at_utc"),
                        "integrity_ok": (custody["integrity_check"] or {}).get("ok"),
                        "recovered_count": len(detect.get("recovered_files", [])),
                        "has_report_pdf": inside(case, "out/report.pdf").is_file(),
                    }
                )
            except (HTTPException, OSError, ValueError):
                continue
        return summaries

    @app.get("/api/cases/{case_id}/result")
    def result(
        case_id: str, deleted_only: bool = False, search: str = "", limit: int | None = Query(None, ge=1)
    ):
        case = ready(case_id)
        log = inside(case, "custody/custody.jsonl")
        chain = verify_chain(log)
        custody = report._load_custody(log)
        detect = report._load_json(inside(case, "out/detect_summary.json"))
        hashes = report._load_csv(inside(case, "out/hashes.csv"))
        refs = (inside(case, "inputs/nsrl" + ext) for ext in NSRL)
        reference = next((p for p in refs if p.is_file()), None)
        if not reference and os.getenv("DISKTRIAGE_NSRL"):
            reference = Path(os.environ["DISKTRIAGE_NSRL"])
        findings = report.classify_recovered(hashes, detect, report.load_nsrl(reference))
        timeline = []
        csv_path = inside(case, "out/timeline.csv")
        if csv_path.is_file():
            with csv_path.open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    if deleted_only and row["deleted"].lower() not in ("true", "1"):
                        continue
                    if search and search.casefold() not in " ".join(row.values()).casefold():
                        continue
                    timeline.append(row)
                    if limit and len(timeline) >= limit:
                        break
        return {
            "manifest": report._load_json(inside(case, "out/manifest.json")),
            "integrity": custody["integrity_check"],
            "custody": {**custody, "chain": asdict(chain), "chain_ok": chain.valid},
            "detect_summary": detect,
            "nsrl": findings,
            "timeline": timeline,
            "browser_history": report._load_csv(inside(case, "out/browser_history.csv")),
            "recent_files": report._load_csv(inside(case, "out/recent_files.csv")),
        }

    @app.get("/api/cases/{case_id}/custody")
    def custody_entries(
        case_id: str, offset: int = Query(0, ge=0, le=2**31 - 1), limit: int = Query(50, ge=1, le=100)
    ):
        case = ready(case_id)
        log = inside(case, "custody/custody.jsonl")
        if log != case / "custody/custody.jsonl" or not log.is_file():
            raise HTTPException(404, "Custody log unavailable")
        with log.open(encoding="utf-8") as stream:
            records = (line for line in stream if line.strip())
            try:
                return [json.loads(line) for line in islice(records, offset, offset + limit)]
            except ValueError:
                raise HTTPException(409, "Invalid custody log")

    @app.get("/api/cases/{case_id}/recovered/{file_index}/preview")
    def preview(case_id: str, file_index: int):
        case = ready(case_id)
        files = report._load_json(inside(case, "out/detect_summary.json")).get("recovered_files", [])
        if not 0 <= file_index < len(files):
            raise HTTPException(404, "Unknown file index")
        recovered = inside(case, "out/recovered")
        if recovered != case / "out/recovered":
            raise HTTPException(400, "Invalid recovery directory")
        path = inside(recovered, root / files[file_index]["path"])
        if not path.is_file():
            raise HTTPException(404, "Recovered file missing")
        return preview_response(path)

    @app.get("/api/cases/{case_id}/report.pdf")
    def pdf(case_id: str):
        path = inside(ready(case_id), "out/report.pdf")
        if not path.is_file():
            raise HTTPException(404, "Report missing")
        return FileResponse(
            path, media_type="application/pdf", filename="report.pdf", content_disposition_type="inline"
        )

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
