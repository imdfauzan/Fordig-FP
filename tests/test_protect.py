"""Unit tests for disktriage.protect (hashing, hash-chain custody log, CSV export)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from disktriage.protect import (
    GENESIS_HASH,
    HASH_CSV_COLUMNS,
    CustodyLog,
    export_hashes_csv,
    hash_directory,
    hash_file,
    verify_chain,
)


def test_hash_file_detects_single_byte_change(tmp_path: Path) -> None:
    target = tmp_path / "evidence.bin"
    target.write_bytes(b"forensic-evidence-payload-12345")
    h1 = hash_file(target)

    # Flip 1 byte
    data = bytearray(target.read_bytes())
    data[0] ^= 0x01
    target.write_bytes(bytes(data))
    h2 = hash_file(target)

    assert h1["size"] == h2["size"]
    assert h1["md5"] != h2["md5"]
    assert h1["sha1"] != h2["sha1"]
    assert h1["sha256"] != h2["sha256"]


def test_custody_chain_and_tamper_detection(tmp_path: Path) -> None:
    custody_path = tmp_path / "custody.jsonl"
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("alpha", encoding="utf-8")
    f2.write_text("beta", encoding="utf-8")

    log = CustodyLog(custody_path, case_id="case_test", actor="tester")
    e1 = log.append("start", "case_test")
    assert e1["prev"] == GENESIS_HASH
    log.hash_and_log(f1, action="recover_file", source_method="icat", source_inode="10-1")
    log.hash_and_log(f2, action="recover_file", source_method="photorec", source_inode="unallocated")

    # Re-open log and append more entries to verify resume from _last_hash
    log2 = CustodyLog(custody_path, case_id="case_test", actor="tester")
    log2.append("finish", "case_test")

    res = verify_chain(custody_path)
    assert res.valid is True
    assert res.entries == 4
    assert res.broken_at is None

    # Tamper with line 2 (change actor) -> line 3's prev will break
    lines = custody_path.read_text(encoding="utf-8").splitlines()
    tampered_entry = json.loads(lines[1])
    tampered_entry["actor"] = "attacker"
    lines[1] = json.dumps(tampered_entry, sort_keys=True)
    custody_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    tamper_res = verify_chain(custody_path)
    assert tamper_res.valid is False
    assert tamper_res.broken_at == 3


def test_export_hashes_csv_and_hash_directory(tmp_path: Path) -> None:
    custody_path = tmp_path / "custody.jsonl"
    rec_dir = tmp_path / "recovered"
    rec_dir.mkdir()
    r1 = rec_dir / "file1.txt"
    r2 = rec_dir / "file2.txt"
    r1.write_text("one", encoding="utf-8")
    r2.write_text("two", encoding="utf-8")

    log = CustodyLog(custody_path, case_id="case_csv")
    log.hash_and_log(r1, action="recover_file", source_method="icat", source_inode="7-1")
    newly = hash_directory(log, rec_dir, action="recover_file", source_method="photorec")
    assert newly == 1  # r1 was already logged, only r2 should be added

    csv_path = tmp_path / "hashes.csv"
    count = export_hashes_csv(custody_path, csv_path)
    assert count == 2

    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HASH_CSV_COLUMNS
        rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["source_method"] == "icat"
    assert rows[0]["source_inode"] == "7-1"
    assert rows[1]["source_method"] == "photorec"
