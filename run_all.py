"""Main pipeline runner for Disk Image Triage and Recovery (skeleton by Person A)."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from disktriage.collect import (
    EvidenceContext,
    finalize_integrity,
    intake_evidence,
    setup_case_dirs,
    write_manifest,
)
from disktriage.detect import run_detect
from disktriage.extract import run_extract
from disktriage.protect import (
    CustodyLog,
    export_hashes_csv,
    hash_directory,
    verify_chain,
)
from disktriage.report import run_report


def run_pipeline(
    case_id: str,
    image_path: str | Path,
    cases_root: str | Path = "cases",
    expected_hash: str | None = None,
    copy_image: bool = True,
    skip_extract: bool = False,
    skip_detect: bool = False,
    skip_report: bool = False,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    nsrl_path: Path | None = None,
) -> dict:
    """Execute the 6-stage forensic triage pipeline for a case."""
    def progress(stage: str, step: int, **details: Any) -> None:
        if progress_callback is not None:
            progress_callback({"stage": stage, "step": step, **details})

    progress("collect", 1)
    case_dir = Path(cases_root) / case_id
    dirs = setup_case_dirs(case_dir)
    custody_path = dirs["custody"] / "custody.jsonl"
    manifest_path = dirs["out"] / "manifest.json"
    hashes_csv_path = dirs["out"] / "hashes.csv"

    custody = CustodyLog(custody_path, case_id=case_id)

    # 1. Collect: intake + initial hash + open read-only + manifest
    print(f"[1/6] Collect: staging & hashing evidence for case '{case_id}'...")
    evidence_path, initial_hashes, expected_check = intake_evidence(
        source_image=image_path,
        case_dir=case_dir,
        custody=custody,
        expected_hash=expected_hash,
        copy_image=copy_image,
    )
    ctx = EvidenceContext(str(evidence_path))
    manifest = write_manifest(
        ctx=ctx,
        initial_hashes=initial_hashes,
        manifest_path=manifest_path,
        case_id=case_id,
        expected_check=expected_check,
    )
    print(f"      SHA-256 initial: {initial_hashes['sha256']}")
    print(f"      Partitions found: {len(ctx.partitions)}")

    # 2. Extract (Person B)
    progress("extract", 2, skipped=skip_extract)
    timeline_csv_path: Path | None = None
    if not skip_extract:
        print("[2/6] Extract: running timeline & artifact extraction...")
        extract_res = run_extract(
            ctx=ctx,
            custody=custody,
            out_dir=dirs["out"],
            work_dir=dirs["work"],
            manifest=manifest,
        )
        timeline_csv_path = extract_res.get("timeline_csv")
        print(f"      Extract status: {extract_res.get('status')}")
    else:
        print("[2/6] Extract: skipped (--skip-extract)")

    # 3. Detect (Person C)
    progress("detect", 3, skipped=skip_detect)
    if not skip_detect:
        print("[3/6] Detect: running deleted recovery & carving...")
        detect_res = run_detect(
            ctx=ctx,
            custody=custody,
            out_dir=dirs["out"],
            work_dir=dirs["work"],
            manifest=manifest,
        )
        print(f"      Detect status: {detect_res.get('status')}")
    else:
        print("[3/6] Detect: skipped (--skip-detect)")

    # 4. Protect: ensure all recovered files are hashed + export hashes.csv
    progress("protect", 4)
    print("[4/6] Protect: hashing recovered files & exporting hashes.csv...")
    extra_hashed = hash_directory(
        custody=custody,
        directory=dirs["recovered"],
        action="recover_file",
        source_method="unregistered_recovery",
    )
    exported_rows = export_hashes_csv(custody_path, hashes_csv_path)
    print(f"      Newly hashed recovered files: {extra_hashed}; total CSV rows: {exported_rows}")

    # 5. Protect: final hash & integrity check + custody chain verification
    progress("verify", 5)
    print("[5/6] Protect: verifying final evidence integrity & custody chain...")
    integrity = finalize_integrity(evidence_path, initial_hashes, custody)
    chain = verify_chain(custody_path)
    print(f"      Evidence status: {integrity['status']}")
    print(f"      Custody chain  : {chain.message}")

    # 6. Report (Person D)
    progress("report", 6, skipped=skip_report)
    if not skip_report:
        print("[6/6] Report: generating report...")
        report_res = run_report(
            manifest_path=manifest_path,
            custody_path=custody_path,
            hashes_csv_path=hashes_csv_path,
            timeline_csv_path=timeline_csv_path,
            out_dir=dirs["out"],
            integrity_ok=integrity["ok"],
            chain_ok=chain.valid,
            nsrl_path=nsrl_path,
        )
        chain = verify_chain(custody_path)
        print(f"      Report status: {report_res.get('status')}")
    else:
        print("[6/6] Report: skipped (--skip-report)")

    progress("done", 6, integrity_ok=integrity["ok"], chain_ok=chain.valid)
    return {
        "case_id": case_id,
        "evidence_path": str(evidence_path),
        "manifest_path": str(manifest_path),
        "custody_path": str(custody_path),
        "hashes_csv_path": str(hashes_csv_path),
        "integrity": integrity,
        "chain": chain,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Disk Image Triage and Recovery pipeline."
    )
    parser.add_argument("--case-id", required=True, help="Case identifier (e.g. case01)")
    parser.add_argument("--image", required=True, help="Path to evidence disk image")
    parser.add_argument("--cases-root", default="cases", help="Root folder for cases")
    parser.add_argument(
        "--expected-hash",
        default=None,
        help="Optional expected MD5/SHA-1/SHA-256 hash to verify at intake",
    )
    parser.add_argument(
        "--no-copy",
        action="store_true",
        help="Analyze image in-place without copying into cases/<id>/evidence/",
    )
    parser.add_argument("--skip-extract", action="store_true", help="Skip Extract stage")
    parser.add_argument("--skip-detect", action="store_true", help="Skip Detect stage")
    parser.add_argument("--skip-report", action="store_true", help="Skip Report stage")

    args = parser.parse_args(argv)
    result = run_pipeline(
        case_id=args.case_id,
        image_path=args.image,
        cases_root=args.cases_root,
        expected_hash=args.expected_hash,
        copy_image=not args.no_copy,
        skip_extract=args.skip_extract,
        skip_detect=args.skip_detect,
        skip_report=args.skip_report,
    )
    ok = result["integrity"]["ok"] and result["chain"].valid
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
