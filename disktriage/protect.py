"""Protect module: forensic hashing, hash-chained custody log, and hash export."""

from __future__ import annotations

import csv
import getpass
import hashlib
import json
import os
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

GENESIS_HASH = "0" * 64
HASH_CSV_COLUMNS = [
    "path",
    "size",
    "md5",
    "sha1",
    "sha256",
    "source_method",
    "source_inode",
    "ts_utc",
]


@dataclass(frozen=True)
class ChainVerificationResult:
    """Result of verifying a custody.jsonl hash chain."""

    valid: bool
    entries: int
    broken_at: int | None
    message: str

    def __bool__(self) -> bool:
        return self.valid


def hash_file(path: str | os.PathLike[str], chunk: int = 1 << 20) -> dict[str, str | int]:
    """Compute MD5, SHA-1, SHA-256, and byte size in a single read pass."""
    md5 = hashlib.md5()
    sha1 = hashlib.sha1()
    sha256 = hashlib.sha256()
    size = 0

    with open(path, "rb") as f:
        while data := f.read(chunk):
            md5.update(data)
            sha1.update(data)
            sha256.update(data)
            size += len(data)

    return {
        "md5": md5.hexdigest(),
        "sha1": sha1.hexdigest(),
        "sha256": sha256.hexdigest(),
        "size": size,
    }


class CustodyLog:
    """Append-only JSONL chain-of-custody log linked by SHA-256 of each prior line."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        case_id: str,
        actor: str | None = None,
    ) -> None:
        self.path = str(path)
        self.case_id = case_id
        self.actor = actor or getpass.getuser()
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        self.prev = self._last_hash()

    def _last_hash(self) -> str:
        last: bytes | None = None
        if os.path.exists(self.path):
            with open(self.path, "rb") as f:
                for raw_line in f:
                    stripped = raw_line.rstrip(b"\r\n")
                    if stripped:
                        last = stripped
        return hashlib.sha256(last).hexdigest() if last else GENESIS_HASH

    def append(self, action: str, target: str | os.PathLike[str], **extra) -> dict:
        """Append one event to custody.jsonl and advance the hash chain."""
        entry = {
            **extra,
            "ts_utc": datetime.now(timezone.utc).isoformat(),
            "case_id": self.case_id,
            "actor": self.actor,
            "host": socket.gethostname(),
            "action": action,
            "target": str(target),
            "prev": self.prev,
        }
        line = json.dumps(entry, sort_keys=True, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.prev = hashlib.sha256(line.encode("utf-8")).hexdigest()
        return entry

    def hash_and_log(
        self,
        path: str | os.PathLike[str],
        action: str = "hash",
        **extra,
    ) -> dict[str, str | int]:
        """Hash a file (MD5, SHA-1, SHA-256) and record it in the custody log."""
        hashes = hash_file(path)
        self.append(action, path, **hashes, **extra)
        return hashes


def verify_chain(path: str | os.PathLike[str]) -> ChainVerificationResult:
    """Verify every line's `prev` field against the SHA-256 of the preceding line."""
    custody_path = Path(path)
    if not custody_path.exists():
        return ChainVerificationResult(
            valid=False,
            entries=0,
            broken_at=None,
            message=f"Custody log not found: {custody_path}",
        )

    expected_prev = GENESIS_HASH
    entries = 0

    with open(custody_path, "rb") as f:
        for line_no, raw_line in enumerate(f, start=1):
            stripped = raw_line.rstrip(b"\r\n")
            if not stripped:
                continue

            try:
                entry = json.loads(stripped.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                return ChainVerificationResult(
                    valid=False,
                    entries=entries,
                    broken_at=line_no,
                    message=f"Corrupt JSON at line {line_no}: {exc}",
                )

            if not isinstance(entry, dict) or entry.get("prev") != expected_prev:
                actual_prev = entry.get("prev") if isinstance(entry, dict) else None
                return ChainVerificationResult(
                    valid=False,
                    entries=entries,
                    broken_at=line_no,
                    message=(
                        f"Hash chain broken at line {line_no}: "
                        f"expected prev={expected_prev}, got {actual_prev}"
                    ),
                )

            expected_prev = hashlib.sha256(stripped).hexdigest()
            entries += 1

    return ChainVerificationResult(
        valid=True,
        entries=entries,
        broken_at=None,
        message=f"Chain verified ({entries} entries)",
    )


def get_logged_targets(
    custody_path: str | os.PathLike[str],
    actions: Iterable[str] | None = None,
) -> set[str]:
    """Return resolved target paths that already have a hash entry in custody.jsonl."""
    path = Path(custody_path)
    if not path.exists():
        return set()

    action_filter = set(actions) if actions is not None else None
    targets: set[str] = set()

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            if "sha256" not in entry:
                continue
            if action_filter is not None and entry.get("action") not in action_filter:
                continue
            target = entry.get("target")
            if target:
                targets.add(os.path.abspath(target))
    return targets


def export_hashes_csv(
    custody_path: str | os.PathLike[str],
    csv_path: str | os.PathLike[str],
    actions: Iterable[str] | None = None,
    exclude_actions: Iterable[str] | None = None,
) -> int:
    """Export hashed custody entries to CSV for reporting and NSRL filtering."""
    src = Path(custody_path)
    dst = Path(csv_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    include_set = set(actions) if actions is not None else None
    exclude_set = set(exclude_actions) if exclude_actions is not None else None

    rows: list[dict[str, object]] = []
    if src.exists():
        with open(src, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                entry = json.loads(line)
                if "sha256" not in entry:
                    continue
                action = entry.get("action", "")
                if include_set is not None and action not in include_set:
                    continue
                if exclude_set is not None and action in exclude_set:
                    continue
                rows.append(
                    {
                        "path": entry.get("target", ""),
                        "size": entry.get("size", ""),
                        "md5": entry.get("md5", ""),
                        "sha1": entry.get("sha1", ""),
                        "sha256": entry.get("sha256", ""),
                        "source_method": entry.get("source_method") or action,
                        "source_inode": entry.get("source_inode", ""),
                        "ts_utc": entry.get("ts_utc", ""),
                    }
                )

    with open(dst, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HASH_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    return len(rows)


def hash_directory(
    custody: CustodyLog,
    directory: str | os.PathLike[str],
    action: str = "recover_file",
    source_method: str = "unknown",
) -> int:
    """Hash any files in a directory that are not yet logged in custody.jsonl."""
    root = Path(directory)
    if not root.exists():
        return 0

    already_logged = get_logged_targets(custody.path)
    newly_hashed = 0
    for file_path in sorted(root.rglob("*")):
        if not file_path.is_file():
            continue
        abs_path = os.path.abspath(file_path)
        if abs_path in already_logged:
            continue
        custody.hash_and_log(
            str(file_path),
            action=action,
            source_method=source_method,
            source_inode="",
        )
        already_logged.add(abs_path)
        newly_hashed += 1
    return newly_hashed
