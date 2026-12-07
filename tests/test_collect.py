"""Unit & integration tests for disktriage.collect and run_all."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from disktriage.collect import (
    EvidenceContext,
    finalize_integrity,
    intake_evidence,
    verify_expected_hash,
    write_manifest,
)
from disktriage.protect import CustodyLog, hash_file, verify_chain
from run_all import run_pipeline

try:
    import pytsk3  # noqa: F401
    HAS_PYTSK3 = True
except ImportError:
    HAS_PYTSK3 = False

TEST_DATA_DIR = Path(__file__).resolve().parent.parent / "test_data"


def test_verify_expected_hash(tmp_path: Path) -> None:
    sample = tmp_path / "sample.dd"
    sample.write_bytes(b"hello-forensics")
    hashes = hash_file(sample)

    assert verify_expected_hash(hashes, str(hashes["sha256"]))["match"] is True
    assert verify_expected_hash(hashes, str(hashes["md5"]).upper())["match"] is True
    assert verify_expected_hash(hashes, "0" * 64)["match"] is False


def test_intake_and_integrity_ok_and_fail(tmp_path: Path) -> None:
    src = tmp_path / "source.dd"
    src.write_bytes(b"DISK_CONTENT_BLOCK_" * 100)
    expected_sha256 = hash_file(src)["sha256"]

    case_dir = tmp_path / "cases" / "case01"
    custody = CustodyLog(case_dir / "custody" / "custody.jsonl", "case01")

    staged, initial_hashes, check = intake_evidence(
        src, case_dir, custody, expected_hash=str(expected_sha256)
    )
    assert staged.exists()
    assert check is not None and check["match"] is True

    ok_res = finalize_integrity(staged, initial_hashes, custody)
    assert ok_res["ok"] is True
    assert ok_res["status"] == "INTEGRITY OK"

    # Simulate evidence tampering (1-byte modification)
    staged.chmod(0o644)
    raw = bytearray(staged.read_bytes())
    raw[-1] ^= 0xFF
    staged.write_bytes(bytes(raw))

    fail_res = finalize_integrity(staged, initial_hashes, custody)
    assert fail_res["ok"] is False
    assert fail_res["status"] == "INTEGRITY FAIL"
    assert verify_chain(custody.path).valid is True


@pytest.mark.skipif(not HAS_PYTSK3, reason="pytsk3 is required (run on PC server)")
@pytest.mark.parametrize(
    "image_name,expected_fs,has_part_table",
    [
        ("test_fat32.img", "FAT32", False),
        ("test_ntfs.img", "NTFS", False),
        ("test_ext4.img", "EXT4", False),
        ("test_mbr_fat32.img", "FAT32", True),
    ],
)
def test_real_images_with_pytsk3(
    tmp_path: Path,
    image_name: str,
    expected_fs: str,
    has_part_table: bool,
) -> None:
    img_path = TEST_DATA_DIR / image_name
    if not img_path.exists():
        pytest.skip(f"{img_path} not found; run sudo bash scripts/create_test_images.sh")

    ctx = EvidenceContext(str(img_path))
    parts = ctx.get_allocated_partitions()
    assert len(parts) >= 1
    assert any(p["fstype"] == expected_fs for p in parts)

    if not has_part_table:
        assert parts[0]["offset_bytes"] == 0
        assert parts[0]["start_sector"] == 0
    else:
        assert parts[0]["start_sector"] > 0
        assert parts[0]["offset_bytes"] == parts[0]["start_sector"] * parts[0]["sector_size"]

    # Verify we can open filesystem read-only and list root entries
    fs = ctx.open_fs(parts[0])
    root_names = [e.info.name.name.decode(errors="replace") for e in fs.open_dir("/")]
    assert "active_note.txt" in root_names

    # Run full pipeline end-to-end on this image
    result = run_pipeline(
        case_id=f"test_{expected_fs.lower()}",
        image_path=img_path,
        cases_root=tmp_path / "cases",
    )
    assert result["integrity"]["ok"] is True
    assert result["chain"].valid is True

    manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["initial_hashes"]["sha256"] == result["integrity"]["final_sha256"]
