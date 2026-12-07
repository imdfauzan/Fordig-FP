"""Extract module (Person B): filesystem timeline, browser history, and recent files.

Contract for Person B:
- Use `ctx` (`EvidenceContext`) read-only; do NOT modify the evidence image.
- Note offsets: `part["offset_bytes"]` for pytsk3, `part["start_sector"]` for Sleuth Kit CLI (`fls -o`).
- All timestamps MUST be normalized to UTC (ISO-8601).
- Register every output artifact (e.g., `timeline.csv`) using:
    `custody.hash_and_log(output_path, action="extract_artifact", source_method="fls_mactime")`
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from disktriage.collect import EvidenceContext
from disktriage.protect import CustodyLog


def run_extract(
    ctx: EvidenceContext,
    custody: CustodyLog,
    out_dir: Path,
    work_dir: Path,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stub for Person B's Extract module.

    Expected return payload:
        {"status": "ok" | "stub", "timeline_csv": Path | None, "artifacts": list[str]}
    """
    custody.append(
        "extract_stub",
        ctx.image_path,
        message="Extract module not yet implemented (Person B)",
    )
    return {
        "status": "stub",
        "timeline_csv": None,
        "artifacts": [],
    }
