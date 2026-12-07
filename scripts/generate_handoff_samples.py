"""Generate sample handoff artifacts (manifest.json, custody.jsonl, hashes.csv) for B, C, D."""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from disktriage.protect import CustodyLog, export_hashes_csv, hash_file, verify_chain


def main() -> int:
    sample_dir = ROOT / "examples" / "handoff_sample"
    sample_dir.mkdir(parents=True, exist_ok=True)

    custody_path = sample_dir / "custody.jsonl"
    if custody_path.exists():
        custody_path.unlink()

    custody = CustodyLog(custody_path, case_id="sample_case01", actor="orang_a")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        dummy_img = tmp_path / "sample_disk.dd"
        dummy_img.write_bytes(b"SAMPLE_DISK_IMAGE_PLACEHOLDER_" * 128)

        dummy_timeline = tmp_path / "timeline.csv"
        dummy_timeline.write_text("Date,Size,Type,Mode,UID,GID,Meta,File Name\n", encoding="utf-8")

        dummy_recovered = tmp_path / "deleted_secret.txt"
        dummy_recovered.write_text("CONFIDENTIAL sample recovered content\n", encoding="utf-8")

        img_hashes = custody.hash_and_log(
            str(dummy_img),
            action="evidence_intake",
            source_method="intake",
            source_inode="",
        )
        custody.hash_and_log(
            str(dummy_timeline),
            action="extract_artifact",
            source_method="fls_mactime",
            source_inode="",
        )
        custody.hash_and_log(
            str(dummy_recovered),
            action="recover_file",
            source_method="icat",
            source_inode="42-128-1",
        )
        final_hashes = custody.hash_and_log(
            str(dummy_img),
            action="evidence_final",
            source_method="integrity_final",
            source_inode="",
        )
        custody.append(
            "integrity_check",
            str(dummy_img),
            ok=(img_hashes["sha256"] == final_hashes["sha256"]),
            status="INTEGRITY OK",
        )

    manifest = {
        "case_id": "sample_case01",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "image_path": "cases/sample_case01/evidence/sample_disk.dd",
        "image_size": img_hashes["size"],
        "initial_hashes": {
            "md5": img_hashes["md5"],
            "sha1": img_hashes["sha1"],
            "sha256": img_hashes["sha256"],
        },
        "expected_hash_check": None,
        "partitions": [
            {
                "index": 2,
                "desc": "DOS FAT32 (0x0c)",
                "start_sector": 2048,
                "length_sectors": 129024,
                "offset_bytes": 1048576,
                "length_bytes": 66060288,
                "sector_size": 512,
                "fstype": "FAT32",
                "block_size": 512,
            }
        ],
    }

    with open(sample_dir / "manifest.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    hashes_csv_path = sample_dir / "hashes.csv"
    export_hashes_csv(custody_path, hashes_csv_path)

    chain = verify_chain(custody_path)
    print(f"Generated handoff samples in {sample_dir}")
    print(f"Custody verification: {chain.message}")
    return 0 if chain.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
