"""Detect module (Person C): deleted file recovery (fls/icat) and carving (PhotoRec).

Contract for Person C:
- Use `ctx` (`EvidenceContext`) and `part["start_sector"]` / `part["offset_bytes"]` read-only.
- Save recovered and carved files under `out_dir / "recovered"`.
- Register EVERY recovered file using:
    `custody.hash_and_log(file_path, action="recover_file", source_method="icat", source_inode=inode)`
  or for PhotoRec carving:
    `custody.hash_and_log(file_path, action="recover_file", source_method="photorec", source_inode="unallocated")`
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from disktriage.collect import EvidenceContext
from disktriage.protect import CustodyLog


def run_detect(
    ctx: EvidenceContext,
    custody: CustodyLog,
    out_dir: Path,
    work_dir: Path,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stub for Person C's Detect module.

    Expected return payload:
        {"status": "ok" | "stub", "recovered_dir": Path, "recovered_count": int}
    """
    recovered_dir = Path(out_dir) / "recovered"
    recovered_dir.mkdir(parents=True, exist_ok=True)
    custody.append(
        "detect_stub",
        ctx.image_path,
        message="Detect module not yet implemented (Person C)",
    )
    return {
        "status": "stub",
        "recovered_dir": recovered_dir,
        "recovered_count": 0,
    }
