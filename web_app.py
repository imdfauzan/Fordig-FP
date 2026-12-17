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
import shlex
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field, replace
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
from disktriage.protect import ChainVerificationResult, CustodyLog, hash_file, verify_chain
from run_all import run_pipeline

BASE = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)
CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
EXPECTED_HASH = re.compile(r"(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{40}|[a-fA-F0-9]{64})")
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


def case_manifest(case: Path) -> dict:
    try:
        manifest = report._load_json(inside(case, "out/manifest.json"))
    except (OSError, ValueError):
        raise HTTPException(409, "Invalid case manifest")
    if not isinstance(manifest, dict):
        raise HTTPException(409, "Invalid case manifest")
    parts = manifest.get("partitions", [])
    if not isinstance(parts, list) or not all(isinstance(part, dict) for part in parts):
        raise HTTPException(409, "Invalid partition metadata")
    check = manifest.get("expected_hash_check")
    if check is not None:
        expected = check.get("expected") if isinstance(check, dict) else None
        if not isinstance(expected, str) or not EXPECTED_HASH.fullmatch(expected):
            raise HTTPException(409, "Invalid expected hash metadata")
    return manifest


def image_name(manifest: dict) -> str:
    value = manifest.get("image_path")
    name = Path(value).name if isinstance(value, str) else ""
    if not name or name == ".." or not name.isprintable():
        raise HTTPException(404, "Evidence name unavailable")
    return name


def staged_evidence(case: Path, *, manifest: dict | None = None) -> Path:
    name = image_name(case_manifest(case) if manifest is None else manifest)
    evidence = inside(case, "evidence")
    path = inside(evidence, name)
    if evidence != case / "evidence" or path != evidence / name or not path.is_file():
        raise HTTPException(404, "Staged evidence unavailable")
    return path


def sector_size(manifest: dict) -> int:
    for part in manifest.get("partitions", []):
        size = part.get("sector_size")
        if type(size) is int and size > 0:
            return size
    return 512


def case_chain(log: Path) -> ChainVerificationResult:
    chain = verify_chain(log)
    if chain.valid and chain.entries == 0:
        return replace(chain, valid=False, message="Custody log is empty")
    if not log.exists():
        return replace(chain, message="Custody log not found")
    return chain


def custody_summary(log: Path) -> dict:
    try:
        return report._load_custody(log)
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(409, "Invalid custody log")


def verification_text(case: Path, manifest: dict, log: Path) -> str:
    name = image_name(manifest)
    size = manifest.get("image_size")
    initial = manifest.get("initial_hashes")
    if type(size) is not int or size < 0 or not isinstance(initial, dict):
        raise HTTPException(409, "Invalid evidence metadata")
    sector = sector_size(manifest)
    raw = Path(name).suffix.lower() in PRIMARY
    chain = case_chain(log)
    integrity = custody_summary(log)["integrity_check"] or {}
    final = integrity.get("final_sha256")
    ok = integrity.get("ok") is True and bool(final) and final == initial.get("sha256")
    check = manifest.get("expected_hash_check")
    expected = "Not provided"
    if check:
        outcome = "MATCH" if check.get("match") is True else "MISMATCH"
        expected = f"{check.get('algorithm')} {check.get('expected')} ({outcome})"
    elif raw:
        expected += " — raw image containers (.dd/.img/.raw) do not embed acquisition hashes"
        if ok:
            expected += "; initial-to-final SHA-256 integrity verification passed."

    lines = [
        "Generated by disktriage — Disk Image Triage and Recovery",
        f"Report generated (UTC): {datetime.now(timezone.utc).isoformat()}",
        "",
        "Case Information:",
        f"Case ID: {case.name}",
        f"Created (UTC): {manifest.get('created_at_utc', '-')}",
        f"Image file: {name}",
        f"Media size (bytes): {size}" if raw else f"Container size (bytes): {size}",
        f"Sector size: {sector}",
        f"Sector count: {(size + sector - 1) // sector if raw else 'Unavailable for container'}",
        "",
        "Partitions:",
        "Index | Filesystem | Start LBA | Offset Hex | Length Sectors | Description",
    ]
    for part in manifest.get("partitions", []):
        offset = part.get("offset_bytes")
        fields = (
            part.get("index"), part.get("fstype"), part.get("start_sector"),
            f"0x{offset:08X}" if isinstance(offset, int) else None,
            part.get("length_sectors"), part.get("desc"),
        )
        lines.append(" | ".join("-" if value is None else str(value) for value in fields))
    lines.extend([
        "",
        "Image Verification Results:",
        f"Initial MD5: {initial.get('md5', '-')}",
        f"Initial SHA-1: {initial.get('sha1', '-')}",
        f"Initial SHA-256: {initial.get('sha256', '-')}",
        f"Final SHA-256: {final or 'Unavailable'}",
        f"Expected Hash Check: {expected}",
        f"Integrity Status: {'INTEGRITY OK' if ok else 'INTEGRITY FAIL'}",
        f"custody.jsonl: CUSTODY CHAIN {'VERIFIED' if chain.valid else 'FAILED'} ({chain.entries} entries)",
        chain.message,
    ])
    return "\n".join(" ".join(line.splitlines()) for line in lines) + "\n"


def cli_commands(case: Path, manifest: dict, reference: Path | None, log: Path) -> dict:
    relative = Path("cases") / case.name
    image = relative / "evidence" / image_name(manifest)
    # Replaying into the original case would append to its custody log.
    args = [
        "python", "run_all.py", "--case-id", case.name, "--image", str(image),
        "--cases-root", "replay-cases",
    ]
    expected = (manifest.get("expected_hash_check") or {}).get("expected")
    if expected:
        args.extend(["--expected-hash", expected])
    command = shlex.join(args)
    if reference:
        if reference.parent == case / "inputs":
            source = shlex.quote(str(relative / "inputs" / reference.name))
        else:
            source = '"${DISKTRIAGE_NSRL:?Set DISKTRIAGE_NSRL to the original reference}"'
        command = f"DISKTRIAGE_NSRL={source} {command}"

    tools = []
    if log.is_file():
        with log.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                entry = json.loads(line)
                if entry.get("action") in ("extract_cmd", "detect_cmd"):
                    tool = {k: entry.get(k) for k in ("ts_utc", "action", "cmd", "returncode")}
                    tool["cmd"] = str(tool["cmd"]).replace(str(case) + "/", str(relative) + "/")
                    tools.append(tool)
    return {"equivalent_run_all": command, "executed_tools": tools}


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
        origin = request.headers.get("origin")
        if token and not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
        ):
            response = JSONResponse({"detail": "Unauthorized"}, 401, headers={"WWW-Authenticate": "Bearer"})
        elif request.method == "POST" and origin and origin not in origins:
            response = JSONResponse({"detail": "Origin not allowed"}, 403)
        else:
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
        if expected_hash and not EXPECTED_HASH.fullmatch(expected_hash):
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

    @app.post("/api/cases/{case_id}/reverify")
    def reverify(case_id: str):
        case = ready(case_id)
        manifest = case_manifest(case)
        path = staged_evidence(case, manifest=manifest)
        initial = manifest.get("initial_hashes")
        if not isinstance(initial, dict) or not all(initial.get(k) for k in ("md5", "sha1", "sha256")):
            raise HTTPException(409, "Initial hashes unavailable")
        current = hash_file(path)
        size = current.pop("size")
        matches = size == manifest.get("image_size") and all(initial.get(k) == v for k, v in current.items())
        chain = case_chain(inside(case, "custody/custody.jsonl"))
        return {
            "case_id": case_id,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "image_name": path.name,
            "image_size": size,
            "initial_hashes": initial,
            "reverified_hashes": current,
            "matches_initial": matches,
            "expected_hash_check": manifest.get("expected_hash_check"),
            "chain_ok": chain.valid,
            "chain_entries": chain.entries,
            "chain_message": chain.message,
            "status": "INTEGRITY OK" if matches else "INTEGRITY FAIL",
        }

    @app.get("/api/cases/{case_id}/verify-report.txt")
    def verify_report(case_id: str):
        case = ready(case_id)
        text = verification_text(case, case_manifest(case), inside(case, "custody/custody.jsonl"))
        return PlainTextResponse(
            text, headers={"Content-Disposition": f'attachment; filename="{case_id}-verify-report.txt"'}
        )

    @app.get("/api/cases/{case_id}/hex")
    def hex_page(case_id: str, offset: int = Query(0, ge=0), length: int = Query(512, ge=1, le=4096)):
        case = ready(case_id)
        manifest = case_manifest(case)
        path = staged_evidence(case, manifest=manifest)
        if path.suffix.lower() == ".e01":
            raise HTTPException(415, "E01 container offsets do not represent logical disk sectors")
        sector = sector_size(manifest)
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            if offset >= size:
                raise HTTPException(416, "Offset outside evidence")
            stream.seek(offset)
            data = stream.read(length)
        return {
            "case_id": case_id,
            "image_name": path.name,
            "image_size": size,
            "sector_size": sector,
            "offset": offset,
            "offset_hex": f"0x{offset:08X}",
            "sector": offset // sector,
            "length": len(data),
            "hex": data.hex(),
            "ascii": "".join(chr(b) if 32 <= b <= 126 else "." for b in data),
        }

    @app.get("/api/cases/{case_id}/export/{artifact}")
    def export_csv(case_id: str, artifact: str):
        if artifact not in ("timeline", "hashes"):
            raise HTTPException(404, "Unknown artifact")
        case = ready(case_id)
        path = inside(case, f"out/{artifact}.csv")
        if path != case / "out" / f"{artifact}.csv" or not path.is_file():
            raise HTTPException(404, "CSV unavailable")
        return FileResponse(
            path, media_type="text/csv; charset=utf-8", filename=f"{case_id}-{artifact}.csv",
            content_disposition_type="attachment",
        )

    @app.get("/api/cases/{case_id}/result")
    def result(
        case_id: str, deleted_only: bool = False, search: str = "", limit: int | None = Query(None, ge=1)
    ):
        case = ready(case_id)
        log = inside(case, "custody/custody.jsonl")
        chain = case_chain(log)
        custody = custody_summary(log)
        manifest = case_manifest(case)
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
            "manifest": manifest,
            "cli_commands": cli_commands(case, manifest, reference, log),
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
