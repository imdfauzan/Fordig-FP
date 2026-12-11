"""Extract module (Person B): filesystem timeline, browser history, and recent files.

Pipeline (sesuai diagram Project 8, modul 3 "Timeline builder"):

    EvidenceContext (read-only)
        |-- fls -r -m  (per partisi)  --> work/bodyfile.txt
        |       '-- mactime -d -y -z UTC --> out/timeline_mactime.csv   (output mentah TSK)
        |-- pytsk3 walk --> salin artefak (History, places.sqlite, *.lnk, recently-used.xbel)
        |       |-- browser parser --> out/browser_history.csv
        |       '-- recent parser  --> out/recent_files.csv
        '-- gabungan semua event  --> out/timeline.csv  (super-timeline, UTC)

Aturan kontrak tim:
- Evidence hanya dibaca lewat `ctx` (pytsk3) atau Sleuth Kit CLI (read-only).
- Offset: `part["offset_bytes"]` untuk pytsk3, `part["start_sector"]` untuk `fls -o`.
- Semua timestamp UTC ISO-8601.
- Setiap file output didaftarkan via `custody.hash_and_log(...)`.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from disktriage.collect import EvidenceContext
from disktriage.protect import CustodyLog

try:
    import pytsk3  # type: ignore
except ImportError:  # pragma: no cover
    pytsk3 = None

TIMELINE_COLUMNS = [
    "timestamp_utc",
    "macb",
    "source",
    "partition",
    "inode",
    "path",
    "deleted",
    "size",
    "mode",
    "description",
]
BROWSER_COLUMNS = [
    "timestamp_utc",
    "browser",
    "event",
    "url",
    "title",
    "detail",
    "db_path",
    "partition",
    "inode",
    "deleted",
]
RECENT_COLUMNS = [
    "timestamp_utc",
    "source",
    "target_path",
    "artifact_path",
    "detail",
    "partition",
    "inode",
    "deleted",
]

EPOCH_UNIX = datetime(1970, 1, 1, tzinfo=timezone.utc)
EPOCH_WEBKIT = datetime(1601, 1, 1, tzinfo=timezone.utc)  # Chrome/Edge (microseconds)
EPOCH_COCOA = datetime(2001, 1, 1, tzinfo=timezone.utc)  # Safari (seconds)
FILETIME_UNIX_DIFF = 116444736000000000  # 100ns ticks antara 1601 dan 1970

DELETED_SUFFIX_RE = re.compile(r" \((deleted|deleted-realloc)\)$")
SQLITE_MAGIC = b"SQLite format 3\x00"
MAX_ARTIFACT_BYTES = 256 * 1024 * 1024  # batas aman salinan artefak
CHROMIUM_HINTS = {
    "google/chrome": "Chrome",
    "microsoft/edge": "Edge",
    "bravesoftware": "Brave",
    "chromium": "Chromium",
    "opera software": "Opera",
    "vivaldi": "Vivaldi",
    "google-chrome": "Chrome",
}


# --------------------------------------------------------------------------- #
# Helper waktu (semua dikonversi ke UTC ISO-8601)
# --------------------------------------------------------------------------- #
def iso_utc(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def from_unix(ts: int | float | None) -> str:
    try:
        ts = float(ts or 0)
    except (TypeError, ValueError):
        return ""
    if ts <= 0:
        return ""
    try:
        return iso_utc(EPOCH_UNIX + timedelta(seconds=ts))
    except OverflowError:
        return ""


def from_webkit(us: int | None) -> str:
    if not us or us <= 0:
        return ""
    try:
        return iso_utc(EPOCH_WEBKIT + timedelta(microseconds=int(us)))
    except OverflowError:
        return ""


def from_prtime(us: int | None) -> str:
    """Firefox PRTime: mikrodetik sejak 1970."""
    if not us or us <= 0:
        return ""
    return from_unix(int(us) / 1_000_000)


def from_cocoa(sec: float | None) -> str:
    if not sec or sec <= 0:
        return ""
    try:
        return iso_utc(EPOCH_COCOA + timedelta(seconds=float(sec)))
    except OverflowError:
        return ""


def from_filetime(ft: int) -> str:
    if not ft or ft < FILETIME_UNIX_DIFF:
        return ""
    return from_unix((ft - FILETIME_UNIX_DIFF) / 10_000_000)


def _parse_iso_any(text: str | None) -> str:
    """Normalisasi string ISO (mis. dari .xbel) ke UTC."""
    if not text:
        return ""
    try:
        dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return text
    return iso_utc(dt)


# --------------------------------------------------------------------------- #
# Utilitas umum
# --------------------------------------------------------------------------- #
def _part_label(part: dict[str, Any]) -> str:
    return f"p{part.get('index', 0)}"


def _safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")[:120] or "file"


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _run_tool(
    cmd: list[str],
    custody: CustodyLog,
    target: str,
    stdout_path: Path | None = None,
) -> bool:
    """Jalankan tool CLI dengan TZ=UTC dan catat perintahnya ke custody log."""
    env = {**os.environ, "TZ": "UTC"}
    try:
        if stdout_path is not None:
            with open(stdout_path, "w", encoding="utf-8", newline="\n") as out:
                proc = subprocess.run(
                    cmd, stdout=out, stderr=subprocess.PIPE, env=env, text=True, check=False
                )
        else:
            proc = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True, check=False
            )
    except OSError as exc:
        custody.append("extract_cmd", target, cmd=" ".join(cmd), returncode=-1, error=str(exc))
        return False
    custody.append(
        "extract_cmd",
        target,
        cmd=" ".join(cmd),
        returncode=proc.returncode,
        stderr=(proc.stderr or "")[-500:],
    )
    return proc.returncode == 0


# --------------------------------------------------------------------------- #
# 1. Bodyfile (fls -m) + fallback pytsk3
# --------------------------------------------------------------------------- #
def _walk_fs(fs, path: str = "/", seen: set | None = None, depth: int = 0) -> Iterator[tuple[str, Any]]:
    """Telusuri filesystem secara rekursif (termasuk nama file terhapus)."""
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
            raw = entry.info.name.name
            name = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        except AttributeError:
            continue
        if name in (".", ".."):
            continue
        full = path.rstrip("/") + "/" + name
        yield full, entry
        meta = entry.info.meta
        if meta is None or meta.type != pytsk3.TSK_FS_META_TYPE_DIR:
            continue
        key = int(meta.addr)
        if key in seen:
            continue
        seen.add(key)
        yield from _walk_fs(fs, full, seen, depth + 1)


def _is_deleted(entry) -> bool:
    try:
        return bool(int(entry.info.name.flags) & int(pytsk3.TSK_FS_NAME_FLAG_UNALLOC))
    except (AttributeError, TypeError):
        return False


def _bodyfile_pytsk3(ctx: EvidenceContext, part: dict[str, Any], prefix: str) -> list[str]:
    """Fallback jika `fls` tidak tersedia: buat baris bodyfile TSK 3.x via pytsk3."""
    fs = ctx.open_fs(part)
    lines: list[str] = []
    for full, entry in _walk_fs(fs):
        meta = entry.info.meta
        if meta is None:
            continue
        is_dir = meta.type == pytsk3.TSK_FS_META_TYPE_DIR
        name = prefix.rstrip("/") + full
        if _is_deleted(entry):
            name += " (deleted)"
        mode = ("d/d" if is_dir else "r/r") + "---------"
        crtime = getattr(meta, "crtime", 0) or 0
        lines.append(
            "|".join(
                str(x)
                for x in (
                    0, name, int(meta.addr), mode, int(meta.uid), int(meta.gid),
                    int(meta.size), int(meta.atime), int(meta.mtime), int(meta.ctime), int(crtime),
                )
            )
        )
    return lines


def build_bodyfile(
    ctx: EvidenceContext,
    custody: CustodyLog,
    work_dir: Path,
    partitions: list[dict[str, Any]],
) -> tuple[Path, str]:
    """Jalankan `fls -r -m` per partisi lalu gabungkan ke satu bodyfile."""
    bodyfile = work_dir / "bodyfile.txt"
    fls = shutil.which("fls")
    multi = len(partitions) > 1
    method = "fls" if fls else "pytsk3"
    with open(bodyfile, "w", encoding="utf-8", newline="\n") as merged:
        for part in partitions:
            prefix = f"/{_part_label(part)}/" if multi else "/"
            if fls:
                tmp = work_dir / f"bodyfile_{_part_label(part)}.txt"
                ok = _run_tool(
                    [fls, "-r", "-m", prefix, "-z", "UTC", "-o", str(part["start_sector"]), ctx.image_path],
                    custody,
                    ctx.image_path,
                    stdout_path=tmp,
                )
                if ok and tmp.stat().st_size > 0:
                    merged.write(tmp.read_text(encoding="utf-8", errors="replace"))
                    continue
                method = "fls+pytsk3"
            for line in _bodyfile_pytsk3(ctx, part, prefix):
                merged.write(line + "\n")
    return bodyfile, method


def parse_bodyfile(bodyfile: Path, partitions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Parse bodyfile TSK 3.x: MD5|name|inode|mode|UID|GID|size|atime|mtime|ctime|crtime."""
    multi = len(partitions) > 1
    default_part = _part_label(partitions[0]) if partitions else "p0"
    records: list[dict[str, Any]] = []
    with open(bodyfile, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.count("|") < 10:
                continue
            fields = line.split("|")
            head, tail = fields[0], fields[-9:]
            name = "|".join(fields[1:-9])  # nama file bisa mengandung '|'
            inode, mode, uid, gid, size, atime, mtime, ctime, crtime = tail
            deleted = bool(DELETED_SUFFIX_RE.search(name))
            name = DELETED_SUFFIX_RE.sub("", name)
            part = default_part
            if multi:
                m = re.match(r"^/(p\d+)(/.*)?$", name)
                if m:
                    part, name = m.group(1), m.group(2) or "/"

            def _int(v: str) -> int:
                try:
                    return int(v)
                except ValueError:
                    return 0

            records.append(
                {
                    "md5": head,
                    "path": name,
                    "inode": inode,
                    "mode": mode,
                    "uid": uid,
                    "gid": gid,
                    "size": _int(size),
                    "times": {"m": _int(mtime), "a": _int(atime), "c": _int(ctime), "b": _int(crtime)},
                    "deleted": deleted,
                    "partition": part,
                }
            )
    return records


def bodyfile_to_events(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ubah record bodyfile jadi event MACB (satu baris per timestamp unik, gaya mactime)."""
    events: list[dict[str, Any]] = []
    for rec in records:
        by_time: dict[int, set[str]] = {}
        for flag, ts in rec["times"].items():
            if ts > 0:
                by_time.setdefault(ts, set()).add(flag)
        for ts, flags in by_time.items():
            macb = "".join(c if c in flags else "." for c in "macb")
            events.append(
                {
                    "timestamp_utc": from_unix(ts),
                    "macb": macb,
                    "source": "filesystem",
                    "partition": rec["partition"],
                    "inode": rec["inode"],
                    "path": rec["path"],
                    "deleted": rec["deleted"],
                    "size": rec["size"],
                    "mode": rec["mode"],
                    "description": "deleted entry" if rec["deleted"] else "",
                }
            )
    return events


def run_mactime(bodyfile: Path, out_path: Path, custody: CustodyLog) -> bool:
    """Output mentah mactime (CSV, ISO-8601, UTC) sebagai pembanding/bukti tool standar."""
    mactime = shutil.which("mactime")
    if not mactime:
        custody.append("extract_skip", str(bodyfile), reason="mactime not found in PATH")
        return False
    ok = _run_tool([mactime, "-b", str(bodyfile), "-d", "-y", "-z", "UTC"], custody, str(bodyfile), out_path)
    return ok and out_path.exists() and out_path.stat().st_size > 0


# --------------------------------------------------------------------------- #
# 2. Salin artefak dari image (read-only via pytsk3)
# --------------------------------------------------------------------------- #
def _read_entry(entry, limit: int = MAX_ARTIFACT_BYTES) -> bytes:
    size = int(entry.info.meta.size) if entry.info.meta is not None else 0
    size = min(size, limit)
    chunks, offset = [], 0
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


def _classify(path: str) -> str | None:
    low = path.lower()
    base = low.rsplit("/", 1)[-1]
    if base == "history":
        return "chromium"
    if base == "places.sqlite":
        return "firefox"
    if base == "history.db" and "safari" in low:
        return "safari"
    if base.endswith(".lnk") and "/recent" in low:
        return "lnk"
    if base == "recently-used.xbel":
        return "xbel"
    return None


def collect_artifacts(
    ctx: EvidenceContext,
    custody: CustodyLog,
    partitions: list[dict[str, Any]],
    artifact_dir: Path,
) -> list[dict[str, Any]]:
    """Temukan & salin artefak browser/recent dari setiap partisi (allocated + deleted)."""
    found: list[dict[str, Any]] = []
    artifact_dir.mkdir(parents=True, exist_ok=True)
    for part in partitions:
        try:
            fs = ctx.open_fs(part)
        except (IOError, OSError):
            continue
        entries: dict[str, Any] = {}
        wanted: list[tuple[str, str]] = []
        for full, entry in _walk_fs(fs):
            meta = entry.info.meta
            if meta is None or meta.type != pytsk3.TSK_FS_META_TYPE_REG:
                continue
            entries[full.lower()] = (full, entry)
            kind = _classify(full)
            if kind:
                wanted.append((full, kind))

        for full, kind in wanted:
            _, entry = entries[full.lower()]
            inode = str(int(entry.info.meta.addr))
            stem = f"{_part_label(part)}_{inode}_{_safe_name(full)}"
            dest = artifact_dir / stem
            data = _read_entry(entry)
            dest.write_bytes(data)
            deleted = _is_deleted(entry)
            custody.hash_and_log(
                str(dest),
                action="extract_artifact",
                source_method="pytsk3_read",
                source_inode=inode,
                source_path=full,
                partition=_part_label(part),
                deleted=deleted,
            )
            sidecars: list[Path] = []
            if kind in ("chromium", "firefox", "safari"):
                for suffix in ("-wal", "-journal", "-shm"):
                    hit = entries.get((full + suffix).lower())
                    if hit:
                        side = artifact_dir / (stem + suffix)
                        side.write_bytes(_read_entry(hit[1]))
                        custody.hash_and_log(
                            str(side),
                            action="extract_artifact",
                            source_method="pytsk3_read",
                            source_inode=str(int(hit[1].info.meta.addr)),
                            source_path=hit[0],
                            partition=_part_label(part),
                        )
                        sidecars.append(side)
            found.append(
                {
                    "kind": kind,
                    "image_path": full,
                    "local_path": dest,
                    "sidecars": sidecars,
                    "partition": _part_label(part),
                    "inode": inode,
                    "deleted": deleted,
                    "mtime": int(entry.info.meta.mtime),
                    "atime": int(entry.info.meta.atime),
                    "crtime": int(getattr(entry.info.meta, "crtime", 0) or 0),
                }
            )
    return found


# --------------------------------------------------------------------------- #
# 3. Browser history
# --------------------------------------------------------------------------- #
def _chromium_name(path: str) -> str:
    low = path.lower()
    for hint, name in CHROMIUM_HINTS.items():
        if hint in low:
            return name
    return "Chromium-based"


def _open_scratch_db(art: dict[str, Any], scratch_dir: Path) -> sqlite3.Connection | None:
    """Buka SALINAN kerja (bukan salinan bukti) agar checkpoint WAL tidak mengubah artefak."""
    src: Path = art["local_path"]
    if src.read_bytes()[:16] != SQLITE_MAGIC:
        return None
    scratch_dir.mkdir(parents=True, exist_ok=True)
    work = scratch_dir / src.name
    shutil.copy2(src, work)
    for side in art["sidecars"]:
        suffix = side.name[len(src.name):]
        shutil.copy2(side, scratch_dir / (src.name + suffix))
    try:
        con = sqlite3.connect(str(work))
        con.execute("SELECT name FROM sqlite_master LIMIT 1")
        return con
    except sqlite3.DatabaseError:
        return None


def _tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def parse_chromium(con: sqlite3.Connection, browser: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    tables = _tables(con)
    if {"visits", "urls"} <= tables:
        for url, title, vtime, trans in con.execute(
            "SELECT u.url, u.title, v.visit_time, v.transition "
            "FROM visits v JOIN urls u ON u.id = v.url ORDER BY v.visit_time"
        ):
            rows.append(
                {"timestamp_utc": from_webkit(vtime), "browser": browser, "event": "visit",
                 "url": url, "title": title or "", "detail": f"transition={int(trans or 0) & 0xFF}"}
            )
    elif "urls" in tables:
        for url, title, last, count in con.execute(
            "SELECT url, title, last_visit_time, visit_count FROM urls"
        ):
            rows.append(
                {"timestamp_utc": from_webkit(last), "browser": browser, "event": "last_visit",
                 "url": url, "title": title or "", "detail": f"visit_count={count}"}
            )
    if "downloads" in tables:
        try:
            query = (
                "SELECT d.target_path, d.start_time, d.total_bytes, c.url FROM downloads d "
                "LEFT JOIN downloads_url_chains c ON c.id = d.id AND c.chain_index = 0"
            )
            dl = con.execute(query).fetchall()
        except sqlite3.DatabaseError:
            dl = [(t, s, b, "") for t, s, b in con.execute(
                "SELECT target_path, start_time, total_bytes FROM downloads")]
        for target, start, total, url in dl:
            rows.append(
                {"timestamp_utc": from_webkit(start), "browser": browser, "event": "download",
                 "url": url or "", "title": "", "detail": f"target={target}; bytes={total}"}
            )
    return rows


def parse_firefox(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if {"moz_historyvisits", "moz_places"} <= _tables(con):
        for url, title, vdate, vtype in con.execute(
            "SELECT p.url, p.title, v.visit_date, v.visit_type FROM moz_historyvisits v "
            "JOIN moz_places p ON p.id = v.place_id ORDER BY v.visit_date"
        ):
            rows.append(
                {"timestamp_utc": from_prtime(vdate), "browser": "Firefox", "event": "visit",
                 "url": url, "title": title or "", "detail": f"visit_type={vtype}"}
            )
    return rows


def parse_safari(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if {"history_visits", "history_items"} <= _tables(con):
        for url, title, vtime in con.execute(
            "SELECT i.url, v.title, v.visit_time FROM history_visits v "
            "JOIN history_items i ON i.id = v.history_item ORDER BY v.visit_time"
        ):
            rows.append(
                {"timestamp_utc": from_cocoa(vtime), "browser": "Safari", "event": "visit",
                 "url": url, "title": title or "", "detail": ""}
            )
    return rows


def extract_browser_history(artifacts: list[dict[str, Any]], work_dir: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    scratch = work_dir / "sqlite_scratch"
    for art in artifacts:
        if art["kind"] not in ("chromium", "firefox", "safari"):
            continue
        con = _open_scratch_db(art, scratch)
        if con is None:
            continue
        try:
            if art["kind"] == "chromium":
                rows = parse_chromium(con, _chromium_name(art["image_path"]))
            elif art["kind"] == "firefox":
                rows = parse_firefox(con)
            else:
                rows = parse_safari(con)
        except sqlite3.DatabaseError:
            rows = []
        finally:
            con.close()
        for r in rows:
            r.update(db_path=art["image_path"], partition=art["partition"],
                     inode=art["inode"], deleted=art["deleted"])
        out.extend(rows)
    shutil.rmtree(scratch, ignore_errors=True)
    return out


# --------------------------------------------------------------------------- #
# 4. Recent files (.lnk Windows, recently-used.xbel Linux, file terbaru di FS)
# --------------------------------------------------------------------------- #
def parse_lnk(data: bytes) -> dict[str, Any] | None:
    """Parser minimal Shell Link (.lnk) sesuai MS-SHLLINK."""
    if len(data) < 0x4C or struct.unpack_from("<I", data, 0)[0] != 0x4C:
        return None
    flags = struct.unpack_from("<I", data, 0x14)[0]
    ctime, atime, wtime = struct.unpack_from("<QQQ", data, 0x1C)
    size = struct.unpack_from("<I", data, 0x34)[0]
    off = 0x4C
    target = ""
    try:
        if flags & 0x01:  # HasLinkTargetIDList
            off += 2 + struct.unpack_from("<H", data, off)[0]
        if flags & 0x02:  # HasLinkInfo
            li_size, li_hdr, li_flags, _vol, base_off, _net, suf_off = struct.unpack_from("<7I", data, off)
            if li_flags & 0x01:
                base = data[off + base_off:].split(b"\x00", 1)[0].decode("cp1252", "replace")
                suffix = data[off + suf_off:].split(b"\x00", 1)[0].decode("cp1252", "replace")
                target = base + suffix
            off += li_size
        unicode = bool(flags & 0x80)
        strings = {}
        for bit, key in ((0x04, "name"), (0x08, "relative_path"), (0x10, "working_dir"),
                         (0x20, "arguments"), (0x40, "icon")):
            if flags & bit:
                count = struct.unpack_from("<H", data, off)[0]
                off += 2
                width = 2 if unicode else 1
                raw = data[off:off + count * width]
                strings[key] = raw.decode("utf-16-le" if unicode else "cp1252", "replace")
                off += count * width
    except struct.error:
        strings = {}
    if not target:
        target = strings.get("relative_path", "")
    return {
        "target_path": target,
        "target_created_utc": from_filetime(ctime),
        "target_accessed_utc": from_filetime(atime),
        "target_modified_utc": from_filetime(wtime),
        "target_size": size,
        "working_dir": strings.get("working_dir", ""),
        "arguments": strings.get("arguments", ""),
    }


def parse_xbel(data: bytes) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return rows
    for bm in root.iter("bookmark"):
        href = bm.get("href", "")
        apps = [a.get("name", "") for a in bm.iter() if a.tag.endswith("application")]
        for event, attr in (("added", "added"), ("modified", "modified"), ("visited", "visited")):
            ts = _parse_iso_any(bm.get(attr))
            if ts:
                rows.append({"timestamp_utc": ts, "target_path": href, "event": event,
                             "detail": f"apps={','.join(filter(None, apps))}"})
    return rows


def extract_recent_files(
    artifacts: list[dict[str, Any]],
    records: list[dict[str, Any]],
    top_n: int = 50,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for art in artifacts:
        base = {"artifact_path": art["image_path"], "partition": art["partition"],
                "inode": art["inode"], "deleted": art["deleted"]}
        data = Path(art["local_path"]).read_bytes()
        if art["kind"] == "lnk":
            info = parse_lnk(data)
            if info is None:
                continue
            detail = (f"lnk_mtime={from_unix(art['mtime'])}; target_created={info['target_created_utc']}; "
                      f"target_modified={info['target_modified_utc']}; target_accessed={info['target_accessed_utc']}; "
                      f"size={info['target_size']}")
            # mtime file .lnk ~ terakhir kali target dibuka
            out.append({**base, "timestamp_utc": from_unix(art["mtime"]) or info["target_accessed_utc"],
                        "source": "windows_lnk", "target_path": info["target_path"], "detail": detail})
        elif art["kind"] == "xbel":
            for row in parse_xbel(data):
                out.append({**base, "timestamp_utc": row["timestamp_utc"], "source": f"xbel_{row['event']}",
                            "target_path": row["target_path"], "detail": row["detail"]})

    # File yang paling akhir dimodifikasi/diakses/dibuat menurut metadata filesystem
    skip = re.compile(r"(^|/)(\$[^/]*|\$OrphanFiles.*|System Volume Information)(/|$)", re.I)
    candidates = []
    for rec in records:
        if rec["mode"].startswith("d") or skip.search(rec["path"]):
            continue
        latest_flag, latest = max(rec["times"].items(), key=lambda kv: kv[1])
        if latest > 0:
            candidates.append((latest, latest_flag, rec))
    candidates.sort(key=lambda x: x[0], reverse=True)
    names = {"m": "modified", "a": "accessed", "c": "changed", "b": "created"}
    for latest, flag, rec in candidates[:top_n]:
        out.append({"timestamp_utc": from_unix(latest), "source": "fs_recent",
                    "target_path": rec["path"], "artifact_path": rec["path"],
                    "detail": f"last_event={names[flag]}; size={rec['size']}",
                    "partition": rec["partition"], "inode": rec["inode"], "deleted": rec["deleted"]})
    out.sort(key=lambda r: r["timestamp_utc"] or "", reverse=True)
    return out


# --------------------------------------------------------------------------- #
# Entry point modul
# --------------------------------------------------------------------------- #
def run_extract(
    ctx: EvidenceContext,
    custody: CustodyLog,
    out_dir: Path,
    work_dir: Path,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bangun timeline.csv (UTC) + browser_history.csv + recent_files.csv.

    Return:
        {"status": "ok" | "empty", "timeline_csv": Path | None, "artifacts": [...], "counts": {...}}
    """
    out_dir, work_dir = Path(out_dir), Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    partitions = ctx.get_allocated_partitions()
    custody.append("extract_start", ctx.image_path,
                   partitions=[_part_label(p) for p in partitions])
    if not partitions:
        custody.append("extract_skip", ctx.image_path, reason="no recognized filesystem")
        return {"status": "empty", "timeline_csv": None, "artifacts": [], "counts": {}}

    produced: list[str] = []

    def _register(path: Path, method: str, action: str = "extract_artifact") -> None:
        custody.hash_and_log(str(path), action=action, source_method=method, source_inode="")
        produced.append(str(path))

    # 1) bodyfile + mactime
    bodyfile, body_method = build_bodyfile(ctx, custody, work_dir, partitions)
    _register(bodyfile, body_method, action="extract_intermediate")
    records = parse_bodyfile(bodyfile, partitions)
    fs_events = bodyfile_to_events(records)

    mactime_csv = out_dir / "timeline_mactime.csv"
    if run_mactime(bodyfile, mactime_csv, custody):
        _register(mactime_csv, "mactime")

    # 2) artefak browser & recent
    artifacts = collect_artifacts(ctx, custody, partitions, out_dir / "artifacts")
    produced.extend(str(a["local_path"]) for a in artifacts)

    browser_rows = extract_browser_history(artifacts, work_dir)
    browser_csv = out_dir / "browser_history.csv"
    _write_csv(browser_csv, BROWSER_COLUMNS, browser_rows)
    _register(browser_csv, "browser_parser")

    recent_rows = extract_recent_files(artifacts, records)
    recent_csv = out_dir / "recent_files.csv"
    _write_csv(recent_csv, RECENT_COLUMNS, recent_rows)
    _register(recent_csv, "recent_parser")

    # 3) super-timeline gabungan
    timeline = list(fs_events)
    for r in browser_rows:
        if r["timestamp_utc"]:
            timeline.append({
                "timestamp_utc": r["timestamp_utc"], "macb": "", "source": f"browser:{r['browser']}",
                "partition": r["partition"], "inode": r["inode"], "path": r["db_path"],
                "deleted": r["deleted"], "size": "", "mode": "",
                "description": f"{r['event']} {r['url']} {r['title']}".strip(),
            })
    for r in recent_rows:
        if r["timestamp_utc"] and r["source"] != "fs_recent":  # fs_recent sudah ada di event filesystem
            timeline.append({
                "timestamp_utc": r["timestamp_utc"], "macb": "", "source": r["source"],
                "partition": r["partition"], "inode": r["inode"], "path": r["artifact_path"],
                "deleted": r["deleted"], "size": "", "mode": "",
                "description": f"recent -> {r['target_path']}",
            })
    timeline.sort(key=lambda e: (e["timestamp_utc"], e["path"]))
    timeline_csv = out_dir / "timeline.csv"
    _write_csv(timeline_csv, TIMELINE_COLUMNS, timeline)
    _register(timeline_csv, "fls_mactime")

    counts = {
        "bodyfile_entries": len(records),
        "deleted_entries": sum(1 for r in records if r["deleted"]),
        "timeline_events": len(timeline),
        "browser_events": len(browser_rows),
        "recent_entries": len(recent_rows),
        "artifacts_copied": len(artifacts),
    }
    summary = {
        "generated_at_utc": iso_utc(datetime.now(timezone.utc)),
        "image_path": ctx.image_path,
        "bodyfile_method": body_method,
        "mactime_used": mactime_csv.exists(),
        "partitions": [_part_label(p) for p in partitions],
        "counts": counts,
        "outputs": produced,
    }
    summary_path = out_dir / "extract_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    _register(summary_path, "extract_summary")
    custody.append("extract_done", ctx.image_path, **counts)

    return {
        "status": "ok",
        "timeline_csv": timeline_csv,
        "browser_history_csv": browser_csv,
        "recent_files_csv": recent_csv,
        "artifacts": produced,
        "counts": counts,
    }


def _cli() -> int:
    """Jalankan Extract saja (untuk uji cepat tanpa run_all.py)."""
    from disktriage.collect import setup_case_dirs

    parser = argparse.ArgumentParser(description="Extract: timeline, browser history, recent files")
    parser.add_argument("image", help="Path disk image (read-only)")
    parser.add_argument("--case-id", default="extract_test")
    parser.add_argument("--cases-root", default="cases")
    args = parser.parse_args()

    dirs = setup_case_dirs(Path(args.cases_root) / args.case_id)
    custody = CustodyLog(dirs["custody"] / "custody.jsonl", args.case_id)
    ctx = EvidenceContext(args.image)
    res = run_extract(ctx, custody, dirs["out"], dirs["work"])
    print(json.dumps({k: str(v) if isinstance(v, Path) else v for k, v in res.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
