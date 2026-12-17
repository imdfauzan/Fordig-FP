"""Detect module (Person C): deleted file recovery (fls -d / icat) and carving (PhotoRec).

Pipeline (Project 8, Module 4 "Deleted recovery" + "Carver"):

    EvidenceContext (read-only)
        |-- Layer 1: fls -r -d -p -o <start_sector>  --> deleted entries & inodes
        |       '-- icat -r -o <start_sector> <inode> --> out/recovered/icat/<part>/...
        |       (fallback: pytsk3 unallocated walk if fls/icat unavailable)
        |-- Layer 2: PhotoRec /cmd on a temporary partition view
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
import os
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Iterator

from disktriage.allocation import ScanRegion, scan_regions
from disktriage.collect import EvidenceContext
from disktriage.file_health import inspect_file_health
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
    r"(^|/)(\$OrphanFiles$|\$FAT\d+|\$MBR|\$MFT|\$MFTMirr|\$LogFile|\$Volume|"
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


def _walk_fs_entries(fs, path: str = "/", seen: set[int] | None = None, depth: int = 0, inode=None) -> Iterator[tuple[str, Any]]:
    """Telusuri filesystem secara rekursif read-only lewat pytsk3."""
    if seen is None:
        seen = set()
    if depth > 64:
        return
    try:
        directory = fs.open_dir(path=path) if inode is None else fs.open_dir(inode=inode)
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
        # NTFS deleted directory entries can have only a name and a metadata address.
        meta = entry.info.meta
        deleted = bool(entry.info.name.flags & pytsk3.TSK_FS_NAME_FLAG_UNALLOC)
        if meta is None and deleted and entry.info.name.meta_addr:
            try:
                resolved = fs.open_meta(inode=entry.info.name.meta_addr)
                meta = resolved.info.meta
            except (OSError, RuntimeError):
                continue
        if meta is None or (deleted and meta.flags & pytsk3.TSK_FS_META_FLAG_ALLOC):
            continue
        yield full, entry
        if meta.type not in (pytsk3.TSK_FS_META_TYPE_DIR, pytsk3.TSK_FS_META_TYPE_VIRT_DIR):
            continue
        addr = int(meta.addr)
        if addr in seen:
            continue
        seen.add(addr)
        yield from _walk_fs_entries(fs, full, seen, depth + 1, addr)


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
            if read_ok and offset == size:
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


def _metadata_sector_info(fs, part: dict, inode: str, size: int, extents=None) -> dict:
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
                    if extents is not None:
                        extents.extend(runs)
                    return _sector_info(runs, "pytsk3_data_run", sector_size)
    except (OSError, RuntimeError, ValueError, OverflowError):
        return unknown
    return unknown


def _photorec_sectors(carve_work: Path, extents=None, sector_size=512) -> dict[Path, dict]:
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
                path = report.parent / Path(name).name
                if extents is not None:
                    if not path.is_file():
                        continue
                    # PhotoRec rounds the last byte_run up to its block boundary.
                    last_offset, last_span = runs[-1]
                    last_size = path.stat().st_size - sum(n for _, n in runs[:-1])
                    if not 0 < last_size <= last_span:
                        continue
                    runs[-1] = (last_offset, last_size)
                    extents[path] = runs
                sectors[path] = _sector_info(runs, "photorec_report_xml", sector_size)
    return sectors


def _deleted_regular(meta):
    return bool(meta and meta.type == pytsk3.TSK_FS_META_TYPE_REG
                and meta.flags & pytsk3.TSK_FS_META_FLAG_UNALLOC
                and not meta.flags & pytsk3.TSK_FS_META_FLAG_ALLOC)


def _deleted_streams(fs):
    seen = set()
    for path, entry in _walk_fs_entries(fs):
        name = entry.info.name
        if not name.flags & pytsk3.TSK_FS_NAME_FLAG_UNALLOC or VIRTUAL_SKIP_RE.search(path):
            continue
        try:
            addr = int(name.meta_addr)
            if not addr or addr in seen:
                continue
            file = fs.open_meta(inode=addr)
            meta = file.info.meta
            if not _deleted_regular(meta):
                continue
            seen.add(addr)
            streams = [a.info for a in file if a.info.type == pytsk3.TSK_FS_ATTR_TYPE_NTFS_DATA]
            if not streams:
                yield str(addr), path, file, meta.size, ()
            for attr in streams:
                stream = attr.name.decode(errors="replace") if attr.name else ""
                source = f"{path}:{stream}" if stream else path
                yield f"{addr}-{attr.type}-{attr.id}", source, file, attr.size, (attr.type, attr.id)
        except (OSError, RuntimeError, ValueError):
            continue


def _record_recovery(dest, custody, method, inode, source, partition, sectors, confidence,
                     reason, verified, scope=None):
    health = inspect_file_health(dest)
    details = dict(source_method=method, source_inode=inode, source_path=source,
                   partition=partition, recovery_confidence=confidence, recovery_reason=reason,
                   allocation_verified=verified, carving_scope=scope)
    hashes = custody.hash_and_log(dest, action="recover_file", file_health=health["status"], **details)
    return dict(path=str(dest), health=health, sector_info=sectors, **details, **hashes)


def _metadata_confidence(region, runs, sectors, size, expected):
    verified = bool(region.verified and runs and all(region.contains(*r) for r in runs))
    if expected is not None and size != expected:
        return "ambiguous", "Ukuran hasil berbeda dari metadata.", verified
    if sectors["source"] == "ntfs_mft_resident":
        return "supported", "Isi tersimpan langsung dalam entri MFT terhapus.", False
    if not verified:
        reason = ("Rentang data bertumpang tindih dengan blok yang dialokasikan."
                  if region.verified and runs else "Alokasi blok tidak dapat dikonfirmasi.")
        return "ambiguous", reason, False
    if region.method == "fat" and size > region.cluster_size:
        return "ambiguous", "Rantai FAT sudah bebas. Urutan beberapa cluster merupakan perkiraan.", True
    return "supported", "Metadata terhapus menunjuk ke ruang bebas. Isi asli belum dibandingkan.", True


def _recover_deleted_metadata(ctx, custody, regions, recovered_dir, work_dir):
    fls, icat = shutil.which("fls"), shutil.which("icat")
    engine = "fls_icat" if fls and icat else "pytsk3_fallback"
    items, empty = [], []
    reallocated = virtual = 0
    partitions = [r for r in regions if r.part.get("fstype")]
    if not partitions:
        engine = "none"
        custody.append("detect_metadata_skip", ctx.image_path, reason="no recognized filesystem")
    elif engine == "pytsk3_fallback":
        custody.append("detect_fallback", ctx.image_path, stage="metadata_recovery", reason="fls/icat unavailable")

    with TemporaryDirectory(dir=work_dir, prefix="icat_") as scratch:
        temp = Path(scratch) / "file.bin"
        for region in partitions:
            part = region.part
            label = _part_label(part)
            try:
                fs = ctx.open_fs(part)
            except OSError:
                fs = None
            tool_args = ["-b", str(part.get("sector_size", 512)), "-o", str(part["start_sector"]), ctx.image_path]
            cli = bool(fls and icat)
            if cli:
                cli, stdout = _run_tool([fls, "-r", "-d", "-p", *tool_args], custody, ctx.image_path)
            if cli:
                parsed = parse_fls_deleted(stdout)
                reallocated += parsed["skipped_reallocated"]
                virtual += parsed["skipped_virtual"]
                candidates = ((c["inode"], c["path"], None, None, ()) for c in parsed["entries"])
            elif fs:
                candidates = _deleted_streams(fs)
                engine = "pytsk3_fallback"
            else:
                continue

            for inode, source, file, expected, stream in candidates:
                if cli:
                    addr, *attr_id = map(int, inode.split("-"))
                    orphan = source.lstrip("/").lower().startswith("$orphanfiles/")
                    try:
                        entry = fs.open_meta(inode=addr) if fs else None
                        if entry:
                            meta = entry.info.meta
                            if not _deleted_regular(meta):
                                reallocated += 1
                                continue
                            expected = next((a.info.size for a in entry if [a.info.type, a.info.id] == attr_id),
                                            meta.size) if attr_id else meta.size
                        elif orphan:
                            virtual += 1
                            continue
                    except (OSError, RuntimeError, OverflowError):
                        if orphan:
                            virtual += 1
                            continue
                    for mode in (["-r"], []):
                        ok, _ = _run_tool([icat, *mode, *tool_args, inode], custody, ctx.image_path,
                                          stdout_path=temp, binary_stdout=True)
                        if ok and temp.stat().st_size:
                            break
                    if not ok:
                        temp.unlink(missing_ok=True)
                else:
                    with temp.open("wb") as out:
                        try:
                            limit = min(expected, MAX_RECOVER_BYTES)
                            while out.tell() < limit:
                                chunk = file.read_random(out.tell(), min(1 << 20, limit - out.tell()), *stream)
                                if not chunk:
                                    break
                                out.write(chunk)
                        except (OSError, RuntimeError):
                            pass
                if not temp.exists() or not temp.stat().st_size:
                    empty.append({"partition": label, "inode": inode, "path": source})
                    continue
                dest = _unique_dest(recovered_dir / "icat" / label, _safe_rel_path(source), inode)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(temp, dest)
                size = dest.stat().st_size
                runs = []
                sectors = _metadata_sector_info(fs, part, inode, size, runs)
                confidence = _metadata_confidence(region, runs, sectors, size, expected)
                items.append(_record_recovery(dest, custody, "icat" if cli else "pytsk3_deleted",
                                              inode, source, label, sectors, *confidence))
    return dict(engine=engine, items=items, zero_byte_entries=empty,
                skipped_reallocated=reallocated, skipped_virtual=virtual)


# --------------------------------------------------------------------------- #
# Layer 2: Unallocated File Carving (PhotoRec /cmd + fallback signature carver)
# --------------------------------------------------------------------------- #
def _find_jpeg_end(buf: bytes, start: int, max_end: int) -> int | None:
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


def _signature_windows(stream, ranges):
    # Look ahead one file length, never across an allocated gap.
    limit = MAX_CARVE_FILE_BYTES
    for start, end in ranges:
        for base in range(start, end, limit):
            stream.seek(base)
            length = min(end - base, 2 * limit)
            data = stream.read(length)
            if len(data) != length:
                raise OSError("Pembacaan area carving tidak lengkap")
            yield base, data


def _python_signature_carve(
    image_path: str, carve_dir: Path, sectors: dict[Path, dict] | None = None, ranges=None,
) -> list[Path]:
    """Fallback read-only signature carver for JPEG, PNG, PDF, GIF and ZIP."""
    carve_dir.mkdir(parents=True, exist_ok=True)
    carved: list[Path] = []
    if ranges is None:
        ranges = [(0, os.path.getsize(image_path))]

    with open(image_path, "rb") as f:
        for base, mm in _signature_windows(f, ranges):
            file_size = len(mm)

            def _save(ext: str, offset: int, end: int) -> None:
                length = end - offset
                if length <= 0 or length > MAX_CARVE_FILE_BYTES:
                    return
                out = carve_dir / f"carved_{base + offset:010d}.{ext}"
                out.write_bytes(mm[offset:end])
                carved.append(out)
                if sectors is not None:
                    sectors[out] = _sector_info([(base + offset, length)], "python_carver_offset")

            # 1) JPEG
            pos = 0
            while True:
                idx = mm.find(b"\xff\xd8\xff", pos)
                if idx == -1 or idx >= MAX_CARVE_FILE_BYTES:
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
                if idx == -1 or idx >= MAX_CARVE_FILE_BYTES:
                    break
                if idx + 7 < file_size and 0x31 <= mm[idx + 5] <= 0x32 and mm[idx + 6] == ord("."):
                    # Linearized PDFs have an early %%EOF before the remaining pages.
                    header = mm[idx:idx + 1024].split(b"endobj", 1)[0]
                    hint = re.search(rb"/Linearized\s+1(?:\.0+)?\b[^>]*?/L\s+(\d{1,10})\b", header)
                    if hint:
                        end = idx + int(hint[1])
                        if (idx + 8 < end <= min(file_size, idx + MAX_CARVE_FILE_BYTES)
                                and mm[max(idx, end - 32):end].rstrip().endswith(b"%%EOF")):
                            _save("pdf", idx, end)
                            pos = end
                            continue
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
                if idx == -1 or idx >= MAX_CARVE_FILE_BYTES:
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
                    if idx == -1 or idx >= MAX_CARVE_FILE_BYTES:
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
                if idx == -1 or idx >= MAX_CARVE_FILE_BYTES:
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


def _scan_view(ctx, region: ScanRegion, work, custody, photorec):
    path = work / "view.dd"
    region.write_view(ctx.img, path)
    extents = {}
    sector_size = region.part.get("sector_size", 512)
    if photorec:
        options = ["partition_none"]
        if (region.part.get("fstype") or "").startswith("EXT"):
            options += ["options", "mode_ext2"]
        # Zero-filled areas can trigger false Dovecot hits and hide nearby files.
        options += ["fileopt", "everything", "enable", "dovecot", "disable", "search"]
        ok, _ = _run_tool([photorec, "/d", str((work / "recup").resolve()), "/cmd",
                           str(path.resolve()), ",".join(options)], custody, ctx.image_path, cwd=work)
        if ok and any(work.glob("recup.*/report.xml")):
            sectors = _photorec_sectors(work, extents, sector_size)
            files = sorted(p for p in work.glob("recup.*/*")
                           if p.is_file() and not p.is_symlink() and p.name != "report.xml")
            return "photorec", files, sectors, extents
    custody.append("detect_fallback", ctx.image_path, stage="carving",
                   reason="PhotoRec failed" if photorec else "PhotoRec unavailable")
    sectors = {}
    files = _python_signature_carve(str(path), work / "python", sectors, region.ranges)
    for file in files:
        extents[file] = [(sectors[file]["byte_offset"], file.stat().st_size)]
        sectors[file] = _sector_info(extents[file], "python_carver_offset", sector_size)
    return "python_carver", files, sectors, extents


def _matches_source(img, candidate, region, runs):
    # Check every run against both the allocation map and the original bytes.
    if not runs or sum(n for _, n in runs) != candidate.stat().st_size:
        return False
    with candidate.open("rb") as stream:
        for offset, size in runs:
            if not region.contains(offset, size):
                return False
            while size:
                n = min(size, 1 << 20)
                if stream.read(n) != img.read(offset, n):
                    return False
                offset += n
                size -= n
    return True


def _carve_unallocated(ctx, custody, regions, recovered_dir, work_dir, active_hashes):
    photorec = shutil.which("photorec")
    items, scans = [], []
    seen = set()
    for region in regions:
        label = _part_label(region.part)
        scan = dict(partition=label, carving_scope=region.scope, allocation_method=region.method,
                    reason=region.reason, scanned_bytes=sum(b-a for a, b in region.ranges),
                    engine="none", skipped_active=0, skipped_duplicate=0, skipped_range=0, skipped_empty=0)
        scans.append(scan)
        if region.ranges:
            with TemporaryDirectory(prefix="carve_", dir=work_dir) as tmp:
                method, candidates, sectors, runs = _scan_view(ctx, region, Path(tmp), custody, photorec)
                scan["engine"] = method
                for cand in candidates:
                    with cand.open("rb") as stream:
                        if not any(chunk.count(0) != len(chunk) for chunk in iter(lambda: stream.read(1 << 20), b"")):
                            scan["skipped_empty"] += 1
                            continue
                    if not _matches_source(ctx.img, cand, region, runs.get(cand)):
                        scan["skipped_range"] += 1
                        continue
                    sha = hash_file(cand)["sha256"]
                    if sha in active_hashes:
                        scan["skipped_active"] += 1
                        continue
                    if sha in seen:
                        scan["skipped_duplicate"] += 1
                        continue
                    seen.add(sha)
                    dest = _unique_dest(recovered_dir / "photorec", _safe_rel_path(cand.name), sha[:8])
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(cand, dest)
                    reason = ("Signature dan byte cocok di ruang bebas. Nama dan status hapus tidak diketahui."
                              if region.verified else "Cakupan seluruh partisi. Status alokasi tidak diketahui.")
                    items.append(_record_recovery(
                        dest, custody, method, "unallocated" if region.verified else "unknown",
                        cand.name, label, sectors[cand], "candidate" if region.verified else "ambiguous",
                        reason, region.verified, region.scope))
        custody.append("detect_carving", ctx.image_path, **scan)
    engines = {s["engine"] for s in scans} - {"none"}
    if "python_carver" in engines:
        engines.remove("python_carver")
        engines.add("python_carver_fallback")
    engine = ", ".join(sorted(engines)) or "none"
    return dict(engine=engine, items=items, scans=scans)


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
            "carving_scans": list,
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
    regions = scan_regions(ctx, _run_tool, custody, work_dir)
    active_hashes = _collect_active_hashes(ctx, partitions) if any(r.ranges for r in regions) else set()

    # 2) Layer 1: Metadata deleted file recovery (fls -d + icat / fallback pytsk3)
    meta_res = _recover_deleted_metadata(ctx, custody, regions, recovered_dir, work_dir)

    # 3) Layer 2: Unallocated space carving (PhotoRec / fallback signature carver)
    # Setiap partisi memakai peta alokasi sendiri atau fallback yang dicatat.
    carve_res = _carve_unallocated(ctx, custody, regions, recovered_dir, work_dir, active_hashes)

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
        "ambiguous": sum(i["recovery_confidence"] == "ambiguous" for i in all_items),
        **{f"carved_{key}_skipped": sum(s[f"skipped_{key}"] for s in carve_res["scans"])
           for key in ("active", "duplicate", "range", "empty")},
        "health_breakdown": health_counts,
    }

    summary = {
        "generated_at_utc": _utc_now(),
        "image_path": ctx.image_path,
        "partitions": [_part_label(p) for p in partitions],
        "metadata_engine": meta_res["engine"],
        "carving_engine": carve_res["engine"],
        "carving_scans": carve_res["scans"],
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
        "carving_scans": carve_res["scans"],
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
