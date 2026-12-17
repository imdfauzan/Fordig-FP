"""Detect module (Person C): deleted file recovery (fls -d / icat) and carving (PhotoRec).

Pipeline (Project 8, Module 4 "Deleted recovery" + "Carver"):

    EvidenceContext (read-only)
        |-- Layer 1: fls -r -d -p -o <start_sector>  --> deleted entries & inodes
        |       '-- icat -r -o <start_sector> <inode> --> out/recovered/icat/<part>/...
        |       (fallback: pytsk3 unallocated walk if fls/icat unavailable)
        |-- Layer 2: PhotoRec /cmd (non-interactive)  --> work/photorec_raw/
        |       '-- filter active/duplicate hashes    --> out/recovered/photorec/...
        |       (fallback: pure-Python signature carver if photorec unavailable)
        |-- Layer 3: Read-only file health check      --> out/detect_summary.json
        '-- Register EVERY recovered file via custody.hash_and_log(...)

Contract for Person C:
- Never modify the evidence disk image or recovered file bytes (read-only evidence & pure recovery).
- Use `part["start_sector"]` for Sleuth Kit CLI (`fls -o`, `icat -o`) and `part["offset_bytes"]` for `pytsk3`.
- Save recovered and carved files under `out_dir / "recovered"`.
- Register every recovered file with `action="recover_file"`, `source_method`, and `source_inode`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from disktriage.collect import EvidenceContext
from disktriage.protect import CustodyLog, hash_file

try:
    import pytsk3  # type: ignore
except ImportError:  # pragma: no cover
    pytsk3 = None

MAX_RECOVER_BYTES = 256 * 1024 * 1024  # 256 MiB safety cap per file
MAX_CARVE_FILE_BYTES = 32 * 1024 * 1024  # 32 MiB cap for fallback signature carver
TOOL_TIMEOUT_SEC = 300

# Matches Sleuth Kit `fls -r -d -p` lines, e.g.:
#   r/r * 5:	_eleted_secret.txt
#   r/r * 42-128-1(realloc):	old/report.pdf
FLS_LINE_RE = re.compile(
    r"^(?P<ftype>[a-zA-Z\-]+/[a-zA-Z\-]+)\s+"
    r"(?:\*\s+)?"
    r"(?P<inode>\d+(?:-\d+-\d+)?)"
    r"\s*(?P<realloc>\(realloc\))?:\t"
    r"(?P<path>.+)$"
)

VIRTUAL_SKIP_RE = re.compile(
    r"(^|/)(\$OrphanFiles|\$FAT\d+|\$MBR|\$MFT|\$MFTMirr|\$LogFile|\$Volume|"
    r"\$AttrDef|\$Bitmap|\$Boot|\$BadClus|\$Secure|\$UpCase|\$Extend|"
    r"System Volume Information)(/|$)",
    re.I,
)


# --------------------------------------------------------------------------- #
# Helper umum (path safety, CLI runner, hashing)
# --------------------------------------------------------------------------- #
def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _part_label(part: dict[str, Any]) -> str:
    return f"p{part.get('index', 0)}"


def _safe_rel_path(raw_path: str, fallback_name: str = "recovered_file") -> Path:
    """Sanitasi path dari disk image agar aman dari path traversal ('..') dan karakter ilegal."""
    cleaned = raw_path.replace("\\", "/").replace("\x00", "")
    parts: list[str] = []
    for seg in cleaned.split("/"):
        seg = seg.strip()
        if not seg or seg in (".", ".."):
            continue
        safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", seg).strip(" .")
        if not safe:
            safe = "_"
        parts.append(safe[:120])
    if not parts:
        return Path(fallback_name)
    return Path(*parts)


def _unique_dest(base_dir: Path, rel_path: Path, tag: str) -> Path:
    """Hindari tabrakan nama file di folder tujuan tanpa menimpa file yang sudah pulih."""
    candidate = base_dir / rel_path
    if not candidate.exists():
        return candidate
    safe_tag = re.sub(r"[^A-Za-z0-9_-]+", "_", tag)
    stem, suffix = candidate.stem, candidate.suffix
    tagged = candidate.with_name(f"{stem}__inode_{safe_tag}{suffix}")
    counter = 1
    while tagged.exists():
        tagged = candidate.with_name(f"{stem}__inode_{safe_tag}_{counter}{suffix}")
        counter += 1
    return tagged


def _run_tool(
    cmd: list[str],
    custody: CustodyLog,
    target: str,
    stdout_path: Path | None = None,
    binary_stdout: bool = False,
    cwd: Path | None = None,
) -> tuple[bool, str]:
    """Jalankan CLI forensik (TZ=UTC, non-interaktif) dan catat perintahnya ke custody.jsonl."""
    env = {**os.environ, "TZ": "UTC"}
    run_cwd = str(cwd) if cwd is not None else None
    try:
        if stdout_path is not None:
            stdout_path.parent.mkdir(parents=True, exist_ok=True)
            mode = "wb" if binary_stdout else "w"
            kwargs = {} if binary_stdout else {"encoding": "utf-8", "newline": "\n"}
            with open(stdout_path, mode, **kwargs) as out:
                proc = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=subprocess.PIPE,
                    env=env,
                    cwd=run_cwd,
                    timeout=TOOL_TIMEOUT_SEC,
                    check=False,
                )
            stderr = proc.stderr.decode("utf-8", errors="replace") if isinstance(proc.stderr, bytes) else (proc.stderr or "")
            stdout_text = ""
        else:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                cwd=run_cwd,
                text=True,
                timeout=TOOL_TIMEOUT_SEC,
                check=False,
            )
            stderr = proc.stderr or ""
            stdout_text = proc.stdout or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        custody.append("detect_cmd", target, cmd=" ".join(cmd), returncode=-1, error=str(exc))
        return False, ""

    custody.append(
        "detect_cmd",
        target,
        cmd=" ".join(cmd),
        returncode=proc.returncode,
        stderr=stderr[-500:],
    )
    return proc.returncode == 0, stdout_text


# --------------------------------------------------------------------------- #
# Layer 3 helper: Pemeriksa keutuhan file secara read-only (tanpa ubah byte!)
# --------------------------------------------------------------------------- #
def inspect_file_health(path: Path) -> dict[str, str]:
    """Periksa keutuhan struktur header/footer file hasil pulihan secara read-only.

    PENTING: Fungsi ini HANYA membaca file dan tidak pernah mengubah isi byte-nya
    agar nilai hash SHA-256 bukti tetap autentik terhadap kunci jawaban.
    """
    size = path.stat().st_size
    if size == 0:
        return {"status": "empty", "detected_type": "empty", "detail": "0-byte file"}

    with open(path, "rb") as f:
        head = f.read(min(size, 65536))
        if size > 65536:
            f.seek(max(0, size - 4096))
            tail = f.read(4096)
        else:
            tail = head

    ext = path.suffix.lower()

    # JPEG: SOI (FF D8 FF) ... EOI (FF D9)
    if head.startswith(b"\xff\xd8\xff") or ext in (".jpg", ".jpeg"):
        if not head.startswith(b"\xff\xd8\xff"):
            return {"status": "header_mismatch_or_corrupted", "detected_type": "jpeg",
                    "detail": "ekstensi JPEG tetapi header bukan FF D8 FF"}
        if tail.rstrip(b"\x00").endswith(b"\xff\xd9"):
            return {"status": "intact", "detected_type": "jpeg", "detail": "SOI dan EOI lengkap"}
        return {"status": "truncated_or_corrupted", "detected_type": "jpeg",
                "detail": "header JPEG valid tetapi footer EOI (FF D9) tidak ditemukan"}

    # PNG: signature 8 byte ... chunk IEND + CRC
    if head.startswith(b"\x89PNG\r\n\x1a\n") or ext == ".png":
        if not head.startswith(b"\x89PNG\r\n\x1a\n"):
            return {"status": "header_mismatch_or_corrupted", "detected_type": "png",
                    "detail": "ekstensi PNG tetapi signature awal tidak cocok"}
        if b"IEND\xaeB`\x82" in tail:
            return {"status": "intact", "detected_type": "png", "detail": "signature PNG dan IEND lengkap"}
        return {"status": "truncated_or_corrupted", "detected_type": "png",
                "detail": "header PNG valid tetapi chunk penutup IEND hilang"}

    # PDF: %PDF- ... %%EOF
    if head.startswith(b"%PDF-") or ext == ".pdf":
        if not head.startswith(b"%PDF-"):
            return {"status": "header_mismatch_or_corrupted", "detected_type": "pdf",
                    "detail": "ekstensi PDF tetapi header bukan %PDF-"}
        if b"%%EOF" in tail:
            return {"status": "intact", "detected_type": "pdf", "detail": "header %PDF- dan %%EOF lengkap"}
        return {"status": "truncated_or_corrupted", "detected_type": "pdf",
                "detail": "header PDF valid tetapi penanda akhir %%EOF tidak ditemukan"}

    # GIF: GIF87a/GIF89a ... 0x3B
    if head.startswith((b"GIF87a", b"GIF89a")) or ext == ".gif":
        if not head.startswith((b"GIF87a", b"GIF89a")):
            return {"status": "header_mismatch_or_corrupted", "detected_type": "gif",
                    "detail": "ekstensi GIF tetapi header tidak cocok"}
        if tail.rstrip(b"\x00").endswith(b"\x3b"):
            return {"status": "intact", "detected_type": "gif", "detail": "header GIF dan trailer 0x3B lengkap"}
        return {"status": "truncated_or_corrupted", "detected_type": "gif",
                "detail": "header GIF valid tetapi byte penutup 0x3B hilang"}

    # ZIP & dokumen Office modern (DOCX/XLSX/PPTX)
    if head.startswith(b"PK\x03\x04") or ext in (".zip", ".docx", ".xlsx", ".pptx"):
        if not head.startswith(b"PK\x03\x04"):
            return {"status": "header_mismatch_or_corrupted", "detected_type": "zip",
                    "detail": "ekstensi ZIP/Office tetapi header bukan PK\\x03\\x04"}
        if b"PK\x05\x06" in tail:
            return {"status": "intact", "detected_type": "zip", "detail": "header ZIP dan EOCD lengkap"}
        return {"status": "truncated_or_corrupted", "detected_type": "zip",
                "detail": "header ZIP valid tetapi End of Central Directory (PK\\x05\\x06) hilang"}

    # Teks polos (TXT, CSV, JSON, XML, MD, LOG)
    if ext in (".txt", ".csv", ".json", ".xml", ".md", ".log"):
        try:
            decoded = head.decode("utf-8")
            bad_ctrl = sum(1 for ch in decoded if ord(ch) < 32 and ch not in "\t\n\r")
            if bad_ctrl == 0:
                return {"status": "intact", "detected_type": "text", "detail": "UTF-8 valid tanpa karakter rusak"}
            return {"status": "truncated_or_corrupted", "detected_type": "text",
                    "detail": f"terdapat {bad_ctrl} byte kontrol tidak wajar pada file teks"}
        except UnicodeDecodeError:
            return {"status": "truncated_or_corrupted", "detected_type": "text",
                    "detail": "gagal didekode sebagai UTF-8 (kemungkinan tertimpa data biner)"}

    return {"status": "unverified_binary", "detected_type": ext.lstrip(".") or "binary",
            "detail": "format biner di luar daftar validator bawaan (byte asli tetap dipertahankan)"}


# --------------------------------------------------------------------------- #
# Parser fls -d & Walker pytsk3 (read-only)
# --------------------------------------------------------------------------- #
def parse_fls_deleted(fls_output: str) -> dict[str, Any]:
    """Parse output `fls -r -d -p` menjadi daftar kandidat file terhapus yang aman dipulihkan."""
    entries: list[dict[str, str]] = []
    seen_inodes: set[str] = set()
    skipped_reallocated = 0
    skipped_virtual = 0

    for raw_line in fls_output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = FLS_LINE_RE.match(line)
        if not match:
            continue

        ftype = match.group("ftype")
        inode = match.group("inode")
        realloc = match.group("realloc")
        rel_path = match.group("path").strip()

        # Lewati direktori (d/d), entri virtual (v/v), atau bukan file reguler
        if not (ftype.startswith("r/") or ftype.endswith("/r")):
            continue
        if VIRTUAL_SKIP_RE.search(rel_path):
            skipped_virtual += 1
            continue
        # Lewati inode 0 (entri rusak tanpa alamat metadata valid)
        if inode == "0" or inode.startswith("0-"):
            continue
        # Lewati inode yang sudah dipakai ulang file aktif baru agar tidak false positive
        if realloc:
            skipped_reallocated += 1
            continue
        if inode in seen_inodes:
            continue

        seen_inodes.add(inode)
        entries.append({"inode": inode, "path": rel_path, "ftype": ftype})

    return {
        "entries": entries,
        "skipped_reallocated": skipped_reallocated,
        "skipped_virtual": skipped_virtual,
    }


def _walk_fs_entries(fs, path: str = "/", seen: set[int] | None = None, depth: int = 0) -> Iterator[tuple[str, Any]]:
    """Telusuri filesystem secara rekursif read-only lewat pytsk3."""
    if seen is None:
        seen = set()
    if depth > 64:
        return
    try:
        directory = fs.open_dir(path=path)
    except (IOError, OSError):
        return
    for entry in directory:
        try:
            raw_name = entry.info.name.name
            name = raw_name.decode("utf-8", errors="replace") if isinstance(raw_name, bytes) else str(raw_name)
        except AttributeError:
            continue
        if name in (".", ".."):
            continue
        full = path.rstrip("/") + "/" + name
        yield full, entry
        meta = entry.info.meta
        if meta is None or meta.type != pytsk3.TSK_FS_META_TYPE_DIR:
            continue
        addr = int(meta.addr)
        if addr in seen:
            continue
        seen.add(addr)
        yield from _walk_fs_entries(fs, full, seen, depth + 1)


def _read_tsk_entry_bytes(entry, limit: int = MAX_RECOVER_BYTES) -> bytes:
    meta = entry.info.meta
    if meta is None or int(meta.size) <= 0:
        return b""
    size = min(int(meta.size), limit)
    chunks: list[bytes] = []
    offset = 0
    while offset < size:
        n = min(1 << 20, size - offset)
        try:
            data = entry.read_random(offset, n)
        except (IOError, OSError):
            break
        if not data:
            break
        chunks.append(data)
        offset += len(data)
    return b"".join(chunks)


def _collect_active_hashes(ctx: EvidenceContext, partitions: list[dict[str, Any]]) -> set[str]:
    """Hitung SHA-256 semua file aktif (tidak terhapus) agar tahap carving tidak menduplikasinya."""
    active_hashes: set[str] = set()
    if pytsk3 is None:
        return active_hashes

    for part in partitions:
        try:
            fs = ctx.open_fs(part)
        except (IOError, OSError):
            continue
        for full, entry in _walk_fs_entries(fs):
            meta = entry.info.meta
            if meta is None or meta.type != pytsk3.TSK_FS_META_TYPE_REG:
                continue
            if VIRTUAL_SKIP_RE.search(full):
                continue
            # Hanya file aktif (allocated name & allocated metadata)
            name_flags = int(getattr(entry.info.name, "flags", 0) or 0)
            if name_flags & int(pytsk3.TSK_FS_NAME_FLAG_UNALLOC):
                continue
            size = int(meta.size)
            if size <= 0 or size > MAX_RECOVER_BYTES:
                continue
            h = hashlib.sha256()
            offset = 0
            read_ok = True
            while offset < size:
                n = min(1 << 20, size - offset)
                try:
                    chunk = entry.read_random(offset, n)
                except (IOError, OSError):
                    read_ok = False
                    break
                if not chunk:
                    break
                h.update(chunk)
                offset += len(chunk)
            if read_ok and offset > 0:
                active_hashes.add(h.hexdigest())
    return active_hashes


# --------------------------------------------------------------------------- #
# Layer 1: Metadata Deleted File Recovery (fls -d + icat, fallback pytsk3)
# --------------------------------------------------------------------------- #
def _unknown_sector(display: str, sector_size: int = 512, source: str = "unavailable") -> dict:
    return {
        "byte_offset": None, "start_sector": None, "end_sector": None,
        "sector_count": None, "sector_size": sector_size, "source": source, "display": display,
    }


def _sector_info(runs: list[tuple[int, int]], source: str, sector_size: int = 512) -> dict:
    """Convert absolute (byte offset, length) pairs in file order to inclusive sectors."""
    ranges = [(offset // sector_size, (offset + length - 1) // sector_size)
              for offset, length in runs]
    offset = runs[0][0]
    start, end = ranges[0]
    display = f"Sector {start}-{end} (offset {offset:,})"
    if len(ranges) > 1:
        # A single interval would also highlight unrelated sectors between extents.
        start = end = None
        display = f"{len(ranges)} extents: " + ", ".join(f"{a}-{b}" for a, b in ranges)
    return {
        "byte_offset": offset, "start_sector": start, "end_sector": end,
        "sector_count": sum(b - a + 1 for a, b in ranges),
        "sector_size": sector_size, "source": source, "display": display,
    }


def _metadata_sector_info(fs, part: dict, inode: str, size: int) -> dict:
    sector_size = part.get("sector_size") or 512
    block_size = part.get("block_size") or sector_size
    unknown = _unknown_sector(f"Metadata inode {inode} (sector unavailable)", sector_size)
    if fs is None or pytsk3 is None:
        return unknown
    try:
        addr, *stream = map(int, inode.split("-"))
        for attr in fs.open_meta(inode=addr):
            info = attr.info
            if info.type not in (pytsk3.TSK_FS_ATTR_TYPE_DEFAULT, pytsk3.TSK_FS_ATTR_TYPE_NTFS_DATA):
                continue
            if stream and stream != [info.type, info.id]:
                continue
            if not stream and info.name:
                continue
            if info.flags & pytsk3.TSK_FS_ATTR_RES:
                if info.type == pytsk3.TSK_FS_ATTR_TYPE_NTFS_DATA:
                    return _unknown_sector(f"NTFS $MFT Resident (inode {inode})", sector_size,
                                           "ntfs_mft_resident")
                return unknown
            base = part["start_sector"] * sector_size
            remaining = size
            runs = []
            for run in attr:
                if run.addr <= 0 or run.len <= 0 or run.flags & (
                    pytsk3.TSK_FS_ATTR_RUN_FLAG_SPARSE | pytsk3.TSK_FS_ATTR_RUN_FLAG_FILLER
                ):
                    return unknown
                length = min(remaining, run.len * block_size)
                runs.append((base + run.addr * block_size, length))
                remaining -= length
                if remaining == 0:
                    return _sector_info(runs, "pytsk3_data_run", sector_size)
    except (OSError, RuntimeError, ValueError, OverflowError):
        return unknown
    return unknown


def _photorec_sectors(carve_work: Path) -> dict[Path, dict]:
    sectors = {}
    for report in carve_work.glob("recup.*/report.xml"):
        try:
            tree = ET.parse(report)
        except (ET.ParseError, OSError):
            continue
        for obj in tree.iterfind(".//{*}fileobject"):
            name = obj.findtext("{*}filename")
            if not name:
                continue
            try:
                runs = [(int(run.attrib["img_offset"]), int(run.attrib["len"]))
                        for run in obj.iterfind(".//{*}byte_run")]
            except (KeyError, ValueError):
                continue
            if runs and all(offset >= 0 and length > 0 for offset, length in runs):
                sectors[report.parent / Path(name).name] = _sector_info(runs, "photorec_report_xml")
    return sectors


def _recover_deleted_metadata(
    ctx: EvidenceContext,
    custody: CustodyLog,
    partitions: list[dict[str, Any]],
    recovered_dir: Path,
    work_dir: Path,
) -> dict[str, Any]:
    """Pulihkan file terhapus yang metadatanya masih tercatat oleh filesystem."""
    fls_bin = shutil.which("fls")
    icat_bin = shutil.which("icat")
    use_tsk_cli = bool(fls_bin and icat_bin)

    items: list[dict[str, Any]] = []
    zero_byte_entries: list[dict[str, str]] = []
    skipped_reallocated = 0
    skipped_virtual = 0

    if not partitions:
        custody.append("detect_metadata_skip", ctx.image_path, reason="no recognized filesystem")
        return {
            "engine": "none",
            "items": items,
            "zero_byte_entries": zero_byte_entries,
            "skipped_reallocated": 0,
            "skipped_virtual": 0,
        }

    icat_base = recovered_dir / "icat"
    tmp_dir = work_dir / "icat_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    if use_tsk_cli:
        engine = "fls_icat"
        for part in partitions:
            part_label = _part_label(part)
            start_sector = str(part["start_sector"])
            ok, stdout_text = _run_tool(
                [fls_bin, "-r", "-d", "-p", "-o", start_sector, ctx.image_path],
                custody,
                ctx.image_path,
            )
            if not ok:
                continue
            parsed = parse_fls_deleted(stdout_text)
            try:
                fs = ctx.open_fs(part)
            except OSError:
                fs = None
            skipped_reallocated += parsed["skipped_reallocated"]
            skipped_virtual += parsed["skipped_virtual"]

            for cand in parsed["entries"]:
                inode = cand["inode"]
                rel_path = cand["path"]
                tmp_file = tmp_dir / f"{part_label}_{inode.replace('-', '_')}.bin"
                # Coba `icat -r` (mode recovery), fallback tanpa `-r` jika returncode gagal
                ok_cat, _ = _run_tool(
                    [icat_bin, "-r", "-o", start_sector, ctx.image_path, inode],
                    custody,
                    ctx.image_path,
                    stdout_path=tmp_file,
                    binary_stdout=True,
                )
                if not ok_cat or not tmp_file.exists() or tmp_file.stat().st_size == 0:
                    ok_cat, _ = _run_tool(
                        [icat_bin, "-o", start_sector, ctx.image_path, inode],
                        custody,
                        ctx.image_path,
                        stdout_path=tmp_file,
                        binary_stdout=True,
                    )
                if not tmp_file.exists() or tmp_file.stat().st_size == 0:
                    tmp_file.unlink(missing_ok=True)
                    zero_byte_entries.append({"partition": part_label, "inode": inode, "path": rel_path})
                    continue

                part_dest_dir = icat_base / part_label
                safe_rel = _safe_rel_path(rel_path, fallback_name=f"inode_{inode}")
                dest = _unique_dest(part_dest_dir, safe_rel, inode)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_file), str(dest))

                health = inspect_file_health(dest)
                hashes = custody.hash_and_log(
                    str(dest),
                    action="recover_file",
                    source_method="icat",
                    source_inode=inode,
                    source_path=rel_path,
                    partition=part_label,
                    file_health=health["status"],
                )
                items.append(
                    {
                        "path": str(dest),
                        "source_path": rel_path,
                        "partition": part_label,
                        "source_method": "icat",
                        "sector_info": _metadata_sector_info(fs, part, inode, hashes["size"]),
                        "source_inode": inode,
                        "size": hashes["size"],
                        "md5": hashes["md5"],
                        "sha1": hashes["sha1"],
                        "sha256": hashes["sha256"],
                        "health": health,
                    }
                )
    else:
        # Fallback read-only via pytsk3 bila binary fls/icat tidak tersedia di PATH
        engine = "pytsk3_fallback"
        custody.append(
            "detect_fallback",
            ctx.image_path,
            stage="metadata_recovery",
            reason="fls/icat not found in PATH; using pytsk3 read-only fallback",
        )
        if pytsk3 is not None:
            for part in partitions:
                part_label = _part_label(part)
                try:
                    fs = ctx.open_fs(part)
                except (IOError, OSError):
                    continue
                seen_inodes: set[str] = set()
                for full, entry in _walk_fs_entries(fs):
                    meta = entry.info.meta
                    if meta is None or meta.type != pytsk3.TSK_FS_META_TYPE_REG:
                        continue
                    name_flags = int(getattr(entry.info.name, "flags", 0) or 0)
                    if not (name_flags & int(pytsk3.TSK_FS_NAME_FLAG_UNALLOC)):
                        continue
                    if VIRTUAL_SKIP_RE.search(full):
                        skipped_virtual += 1
                        continue
                    meta_flags = int(getattr(meta, "flags", 0) or 0)
                    if meta_flags & int(pytsk3.TSK_FS_META_FLAG_ALLOC):
                        skipped_reallocated += 1
                        continue
                    inode = str(int(meta.addr))
                    if inode in seen_inodes:
                        continue
                    seen_inodes.add(inode)

                    data = _read_tsk_entry_bytes(entry)
                    if not data:
                        zero_byte_entries.append({"partition": part_label, "inode": inode, "path": full})
                        continue

                    part_dest_dir = icat_base / part_label
                    safe_rel = _safe_rel_path(full, fallback_name=f"inode_{inode}")
                    dest = _unique_dest(part_dest_dir, safe_rel, inode)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)

                    health = inspect_file_health(dest)
                    hashes = custody.hash_and_log(
                        str(dest),
                        action="recover_file",
                        source_method="pytsk3_deleted",
                        source_inode=inode,
                        source_path=full,
                        partition=part_label,
                        file_health=health["status"],
                    )
                    items.append(
                        {
                            "path": str(dest),
                            "source_path": full,
                            "partition": part_label,
                            "source_method": "pytsk3_deleted",
                            "sector_info": _metadata_sector_info(fs, part, inode, hashes["size"]),
                            "source_inode": inode,
                            "size": hashes["size"],
                            "md5": hashes["md5"],
                            "sha1": hashes["sha1"],
                            "sha256": hashes["sha256"],
                            "health": health,
                        }
                    )

    shutil.rmtree(tmp_dir, ignore_errors=True)
    return {
        "engine": engine,
        "items": items,
        "zero_byte_entries": zero_byte_entries,
        "skipped_reallocated": skipped_reallocated,
        "skipped_virtual": skipped_virtual,
    }


# --------------------------------------------------------------------------- #
# Layer 2: Unallocated File Carving (PhotoRec /cmd + fallback signature carver)
# --------------------------------------------------------------------------- #
def _find_jpeg_end(buf: mmap.mmap | bytes, start: int, max_end: int) -> int | None:
    """Temukan akhir JPEG (EOI FF D9) sambil melewati panjang segmen header/EXIF."""
    pos = start + 2  # lewati SOI (FF D8)
    limit = min(len(buf), max_end)
    while pos + 2 <= limit:
        if buf[pos] != 0xFF:
            return None
        while pos < limit and buf[pos] == 0xFF:
            pos += 1
        if pos >= limit:
            return None
        marker = buf[pos]
        pos += 1
        if marker == 0xD9:  # EOI
            return pos
        if marker == 0xDA:  # Start of Scan: cari EOI setelah data terkompresi
            eoi = buf.find(b"\xff\xd9", pos, limit)
            return (eoi + 2) if eoi != -1 else None
        if marker in (0x01,) or 0xD0 <= marker <= 0xD7:  # marker tanpa panjang
            continue
        if pos + 2 > limit:
            return None
        seg_len = struct.unpack_from(">H", buf, pos)[0]
        if seg_len < 2:
            return None
        pos += seg_len
    return None


def _python_signature_carve(
    image_path: str, carve_dir: Path, sectors: dict[Path, dict] | None = None,
) -> list[Path]:
    """Fallback read-only signature carver (JPEG, PNG, PDF, GIF, ZIP) jika PhotoRec belum terpasang."""
    carve_dir.mkdir(parents=True, exist_ok=True)
    carved: list[Path] = []
    file_size = os.path.getsize(image_path)
    if file_size == 0:
        return carved

    with open(image_path, "rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            def _save(ext: str, offset: int, end: int) -> None:
                length = end - offset
                if length <= 0 or length > MAX_CARVE_FILE_BYTES:
                    return
                out = carve_dir / f"carved_{offset:010d}.{ext}"
                out.write_bytes(mm[offset:end])
                carved.append(out)
                if sectors is not None:
                    sectors[out] = _sector_info([(offset, length)], "python_carver_offset")

            # 1) JPEG
            pos = 0
            while True:
                idx = mm.find(b"\xff\xd8\xff", pos)
                if idx == -1:
                    break
                if idx + 3 < file_size and mm[idx + 3] in (
                    0xE0, 0xE1, 0xE2, 0xDB, 0xC0, 0xC2, 0xEE, 0xFE
                ):
                    end = _find_jpeg_end(mm, idx, idx + MAX_CARVE_FILE_BYTES)
                    if end is not None:
                        _save("jpg", idx, end)
                        pos = end
                        continue
                pos = idx + 3

            # 2) PDF
            pos = 0
            while True:
                idx = mm.find(b"%PDF-", pos)
                if idx == -1:
                    break
                if idx + 7 < file_size and 0x31 <= mm[idx + 5] <= 0x32 and mm[idx + 6] == ord("."):
                    eof = mm.find(b"%%EOF", idx + 5, min(file_size, idx + MAX_CARVE_FILE_BYTES))
                    if eof != -1:
                        end = eof + 5
                        if end < file_size and mm[end:end + 2] == b"\r\n":
                            end += 2
                        elif end < file_size and mm[end:end + 1] in (b"\n", b"\r"):
                            end += 1
                        _save("pdf", idx, end)
                        pos = end
                        continue
                pos = idx + 5

            # 3) PNG
            pos = 0
            while True:
                idx = mm.find(b"\x89PNG\r\n\x1a\n", pos)
                if idx == -1:
                    break
                iend = mm.find(b"IEND\xaeB`\x82", idx + 8, min(file_size, idx + MAX_CARVE_FILE_BYTES))
                if iend != -1:
                    end = iend + 8
                    _save("png", idx, end)
                    pos = end
                    continue
                pos = idx + 8

            # 4) GIF
            for hdr in (b"GIF89a", b"GIF87a"):
                pos = 0
                while True:
                    idx = mm.find(hdr, pos)
                    if idx == -1:
                        break
                    trl = mm.find(b"\x00\x3b", idx + 6, min(file_size, idx + MAX_CARVE_FILE_BYTES))
                    if trl != -1:
                        end = trl + 2
                        _save("gif", idx, end)
                        pos = end
                        continue
                    pos = idx + 6

            # 5) ZIP / Office OOXML
            pos = 0
            while True:
                idx = mm.find(b"PK\x03\x04", pos)
                if idx == -1:
                    break
                eocd = mm.find(b"PK\x05\x06", idx + 4, min(file_size, idx + MAX_CARVE_FILE_BYTES))
                if eocd != -1 and eocd + 22 <= file_size:
                    comment_len = struct.unpack_from("<H", mm, eocd + 20)[0]
                    end = eocd + 22 + comment_len
                    if end <= file_size:
                        _save("zip", idx, end)
                        pos = end
                        continue
                pos = idx + 4

    return carved


def _carve_unallocated(
    ctx: EvidenceContext,
    custody: CustodyLog,
    partitions: list[dict[str, Any]],
    recovered_dir: Path,
    work_dir: Path,
    active_hashes: set[str],
) -> dict[str, Any]:
    """Jalankan PhotoRec (atau fallback signature carver) lalu saring file aktif & duplikat."""
    photorec_bin = shutil.which("photorec")
    carve_work = work_dir / "photorec_raw"
    shutil.rmtree(carve_work, ignore_errors=True)
    carve_work.mkdir(parents=True, exist_ok=True)

    raw_candidates: list[Path] = []

    if photorec_bin:
        engine = "photorec"
        source_method = "photorec"
        has_ext = any((p.get("fstype") or "").upper().startswith("EXT") for p in partitions)
        cmd_parts = ["partition_none"]
        if has_ext:
            cmd_parts.extend(["options", "mode_ext2"])
        cmd_parts.extend(["fileopt", "everything", "enable", "search"])
        cmd_seq = ",".join(cmd_parts)
        prefix_dir = (carve_work / "recup").resolve()
        abs_image = os.path.abspath(ctx.image_path)
        _run_tool(
            [photorec_bin, "/d", str(prefix_dir), "/cmd", abs_image, cmd_seq],
            custody,
            ctx.image_path,
            cwd=carve_work,
        )
        sectors = _photorec_sectors(carve_work)
        for p in sorted(carve_work.rglob("*")):
            if not p.is_file():
                continue
            if p.name == "report.xml" or p.stat().st_size == 0:
                continue
            raw_candidates.append(p)
    else:
        engine = "python_carver_fallback"
        source_method = "python_carver"
        custody.append(
            "detect_fallback",
            ctx.image_path,
            stage="carving",
            reason="photorec not found in PATH; using read-only Python signature carver",
        )
        sectors = {}
        raw_candidates = _python_signature_carve(ctx.image_path, carve_work, sectors)

    out_carve_dir = recovered_dir / "photorec"
    items: list[dict[str, Any]] = []
    seen_carved_hashes: set[str] = set()
    skipped_active = 0
    skipped_duplicate = 0

    for cand in raw_candidates:
        h = hash_file(cand)
        sha = str(h["sha256"])
        if sha in active_hashes:
            skipped_active += 1
            continue
        if sha in seen_carved_hashes:
            skipped_duplicate += 1
            continue
        seen_carved_hashes.add(sha)

        dest = _unique_dest(out_carve_dir, _safe_rel_path(cand.name), sha[:8])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cand, dest)

        health = inspect_file_health(dest)
        hashes = custody.hash_and_log(
            str(dest),
            action="recover_file",
            source_method=source_method,
            source_inode="unallocated",
            source_path=cand.name,
            partition="unallocated",
            file_health=health["status"],
        )
        items.append(
            {
                "path": str(dest),
                "source_path": cand.name,
                "partition": "unallocated",
                "source_method": source_method,
                "sector_info": sectors.get(cand) or _unknown_sector("Unallocated space (sector unavailable)"),
                "source_inode": "unallocated",
                "size": hashes["size"],
                "md5": hashes["md5"],
                "sha1": hashes["sha1"],
                "sha256": hashes["sha256"],
                "health": health,
            }
        )

    shutil.rmtree(carve_work, ignore_errors=True)
    return {
        "engine": engine,
        "items": items,
        "skipped_active": skipped_active,
        "skipped_duplicate": skipped_duplicate,
    }


# --------------------------------------------------------------------------- #
# Entry point modul (kontrak dengan run_all.py)
# --------------------------------------------------------------------------- #
def run_detect(
    ctx: EvidenceContext,
    custody: CustodyLog,
    out_dir: Path,
    work_dir: Path,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Jalankan Modul 4 Detect: recovery file terhapus (fls -d / icat) + carving (PhotoRec).

    Return payload:
        {
            "status": "ok",
            "recovered_dir": Path,
            "recovered_count": int,
            "unique_sha256_count": int,
            "counts": dict,
            "summary_json": Path,
        }
    """
    out_dir = Path(out_dir)
    work_dir = Path(work_dir)
    recovered_dir = out_dir / "recovered"
    recovered_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    partitions = ctx.get_allocated_partitions()
    custody.append(
        "detect_start",
        ctx.image_path,
        partitions=[_part_label(p) for p in partitions],
    )

    # 1) Kumpulkan hash file aktif (read-only) untuk menyaring false positive dari carving
    active_hashes = _collect_active_hashes(ctx, partitions)

    # 2) Layer 1: Metadata deleted file recovery (fls -d + icat / fallback pytsk3)
    meta_res = _recover_deleted_metadata(ctx, custody, partitions, recovered_dir, work_dir)

    # 3) Layer 2: Unallocated space carving (PhotoRec / fallback signature carver)
    # Tetap berjalan meskipun tidak ada partisi valid (mis. boot sector/filesystem rusak!)
    carve_res = _carve_unallocated(ctx, custody, partitions, recovered_dir, work_dir, active_hashes)

    all_items = meta_res["items"] + carve_res["items"]
    unique_hashes = {item["sha256"] for item in all_items}
    health_counts: dict[str, int] = {}
    for item in all_items:
        st = item["health"]["status"]
        health_counts[st] = health_counts.get(st, 0) + 1

    counts = {
        "recovered_total": len(all_items),
        "recovered_metadata": len(meta_res["items"]),
        "recovered_carved": len(carve_res["items"]),
        "unique_sha256": len(unique_hashes),
        "zero_byte_metadata_skipped": len(meta_res["zero_byte_entries"]),
        "reallocated_skipped": meta_res["skipped_reallocated"],
        "virtual_skipped": meta_res["skipped_virtual"],
        "carved_active_skipped": carve_res["skipped_active"],
        "carved_duplicate_skipped": carve_res["skipped_duplicate"],
        "health_breakdown": health_counts,
    }

    summary = {
        "generated_at_utc": _utc_now(),
        "image_path": ctx.image_path,
        "partitions": [_part_label(p) for p in partitions],
        "metadata_engine": meta_res["engine"],
        "carving_engine": carve_res["engine"],
        "counts": counts,
        "zero_byte_metadata_entries": meta_res["zero_byte_entries"],
        "recovered_files": all_items,
    }

    summary_path = out_dir / "detect_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    custody.hash_and_log(
        str(summary_path),
        action="detect_summary",
        source_method="detect_summary",
        source_inode="",
    )
    custody.append(
        "detect_done",
        ctx.image_path,
        recovered_total=counts["recovered_total"],
        recovered_metadata=counts["recovered_metadata"],
        recovered_carved=counts["recovered_carved"],
        unique_sha256=counts["unique_sha256"],
        metadata_engine=meta_res["engine"],
        carving_engine=carve_res["engine"],
    )

    return {
        "status": "ok",
        "recovered_dir": recovered_dir,
        "recovered_count": len(all_items),
        "unique_sha256_count": len(unique_hashes),
        "counts": counts,
        "summary_json": summary_path,
    }


def _cli() -> int:
    """Jalankan modul Detect secara mandiri untuk latihan/uji cepat tanpa run_all.py."""
    from disktriage.collect import setup_case_dirs

    parser = argparse.ArgumentParser(description="Detect: deleted file recovery (fls/icat) & carving (PhotoRec)")
    parser.add_argument("image", help="Path disk image (read-only)")
    parser.add_argument("--case-id", default="detect_test")
    parser.add_argument("--cases-root", default="cases")
    args = parser.parse_args()

    dirs = setup_case_dirs(Path(args.cases_root) / args.case_id)
    custody = CustodyLog(dirs["custody"] / "custody.jsonl", args.case_id)
    ctx = EvidenceContext(args.image)
    res = run_detect(ctx, custody, dirs["out"], dirs["work"])
    print(json.dumps({k: str(v) if isinstance(v, Path) else v for k, v in res.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
