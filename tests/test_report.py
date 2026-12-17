"""Unit & integration test modul Report (Orang D)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from disktriage.protect import hash_file, verify_chain
from disktriage.report import classify_recovered, load_nsrl, run_report

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "examples" / "handoff_sample"
# MD5 deleted_secret.txt (baris source_method=icat di examples/handoff_sample/hashes.csv)
SECRET_MD5 = "bd28ba1138bb2c49e391b12f7bb3edbe"


def _make_case(tmp_path: Path) -> dict[str, Path]:
    """Salin handoff_sample ke tmp_path agar file contoh di repo tidak ikut berubah."""
    case = tmp_path / "case"
    (case / "out").mkdir(parents=True)
    (case / "custody").mkdir()
    shutil.copy(SAMPLE_DIR / "manifest.json", case / "out" / "manifest.json")
    shutil.copy(SAMPLE_DIR / "hashes.csv", case / "out" / "hashes.csv")
    shutil.copy(SAMPLE_DIR / "custody.jsonl", case / "custody" / "custody.jsonl")
    return {
        "manifest_path": case / "out" / "manifest.json",
        "custody_path": case / "custody" / "custody.jsonl",
        "hashes_csv_path": case / "out" / "hashes.csv",
        "out_dir": case / "out",
    }


def _run(paths: dict[str, Path], **kwargs):
    """Panggil run_report dengan argumen yang sama seperti run_all.py tahap [6/6]."""
    return run_report(
        manifest_path=paths["manifest_path"],
        custody_path=paths["custody_path"],
        hashes_csv_path=paths["hashes_csv_path"],
        timeline_csv_path=None,
        out_dir=paths["out_dir"],
        integrity_ok=True,
        chain_ok=True,
        **kwargs,
    )


def test_report_pdf_created_and_logged_in_custody(tmp_path: Path) -> None:
    """report.pdf terbentuk, hash-nya tercatat di custody, dan rantai tetap utuh."""
    paths = _make_case(tmp_path)
    res = _run(paths)

    pdf = res["report_pdf"]
    assert res["status"] == "ok"
    assert pdf == paths["out_dir"] / "report.pdf"
    assert pdf.read_bytes().startswith(b"%PDF")

    # SHA-256 yang dikembalikan = SHA-256 file PDF sebenarnya
    assert res["sha256"] == hash_file(pdf)["sha256"]

    # Entri terakhir custody = report_generated, dan rantai hash tidak putus
    last = json.loads(paths["custody_path"].read_text(encoding="utf-8").splitlines()[-1])
    assert last["action"] == "report_generated"
    assert last["sha256"] == res["sha256"]
    assert verify_chain(paths["custody_path"]).valid


def test_nsrl_filter_is_case_insensitive(tmp_path: Path, monkeypatch) -> None:
    """Hash NSRL huruf besar tetap cocok dengan hashes.csv huruf kecil."""
    monkeypatch.delenv("DISKTRIAGE_NSRL", raising=False)
    paths = _make_case(tmp_path)

    # Tanpa NSRL: tidak ada yang dibuang
    assert _run(paths)["counts"]["evidence"] == 1

    # Dengan NSRL tiruan (UPPERCASE, seperti format NSRL asli)
    nsrl = tmp_path / "known_good.txt"
    nsrl.write_text("# NSRL tiruan\n" + SECRET_MD5.upper() + "\n", encoding="utf-8")
    counts = _run(paths, nsrl_path=nsrl)["counts"]
    assert counts["known_good"] == 1
    assert counts["evidence"] == 0

    # NSRL juga bisa diberikan lewat environment variable (cara dipakai bersama run_all.py)
    monkeypatch.setenv("DISKTRIAGE_NSRL", str(nsrl))
    assert _run(paths)["counts"]["known_good"] == 1


def test_missing_optional_inputs_do_not_crash(tmp_path: Path) -> None:
    """Tanpa timeline, detect_summary, extract_summary, bahkan hashes.csv -> report tetap dibuat."""
    paths = _make_case(tmp_path)
    paths["hashes_csv_path"].unlink()
    assert not (paths["out_dir"] / "detect_summary.json").exists()

    res = _run(paths)
    assert res["status"] == "ok"
    assert res["report_pdf"].exists()
    assert res["counts"]["total_recovered"] == 0


def test_recovery_pdf_distinguishes_uncertain_origin_from_format(tmp_path):
    import subprocess

    import pytest

    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext unavailable")
    paths = _make_case(tmp_path)
    summary = {
        "counts": {"ambiguous": 1},
        "carving_scans": [{"partition": "p0", "carving_scope": "whole_partition_fallback",
                           "reason": "Filesystem tidak dikenali"}],
        "recovered_files": [{
            "path": "sample.pdf", "partition": "p0", "sha256": "0"*64, "source_method": "photorec",
            "recovery_confidence": "ambiguous", "recovery_reason": "Alokasi tidak diketahui.",
            "health": {"status": "intact", "detail": "Lolos pemeriksaan.", "checks": ["XRef"]},
        }],
    }
    (paths["out_dir"] / "detect_summary.json").write_text(json.dumps(summary))
    pdf = _run(paths)["report_pdf"]
    text = " ".join(subprocess.check_output(["pdftotext", pdf, "-"], text=True).split())
    assert "seluruh partisi" in text and "Alokasi tidak diketahui" in text
    assert "Lolos pemeriksaan" in text and "XRef" in text


def test_classify_dedups_by_sha256_and_ignores_non_recovery_rows() -> None:
    """File sama dari icat + photorec digabung; baris intake tidak ikut dihitung."""
    sha = "a" * 64
    rows = [
        {"path": "evidence/disk.img", "size": "100", "md5": "1" * 32, "sha1": "2" * 40,
         "sha256": "f" * 64, "source_method": "intake", "source_inode": ""},
        {"path": "out/recovered/icat/p0/doc.pdf", "size": "329", "md5": "ab" * 16, "sha1": "cd" * 20,
         "sha256": sha, "source_method": "icat", "source_inode": "15"},
        {"path": "out/recovered/photorec/f0002059.pdf", "size": "329", "md5": "ab" * 16, "sha1": "cd" * 20,
         "sha256": sha, "source_method": "photorec", "source_inode": "unallocated"},
    ]
    detect_summary = {"recovered_files": [{"sha256": sha, "health": {"status": "intact"}}]}

    result = classify_recovered(rows, detect_summary, nsrl=set())
    assert result["total_recovered"] == 2
    assert result["unique_sha256"] == 1
    group = result["evidence"][0]
    assert group["name"] == "doc.pdf"
    assert group["methods"] == ["icat", "photorec"]
    assert group["inodes"] == ["15", "unallocated"]
    assert group["health"] == "intact"


def test_load_nsrl_from_rds_sqlite(tmp_path: Path) -> None:
    """Format NSRL RDS v3 (SQLite, tabel FILE) terbaca dan dinormalisasi ke huruf kecil."""
    db = tmp_path / "RDS_mini.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE FILE (sha256 TEXT, sha1 TEXT, md5 TEXT, file_name TEXT)")
    con.execute("INSERT INTO FILE VALUES (?, ?, ?, ?)", ("0" * 64, "AA" * 20, SECRET_MD5.upper(), "secret.txt"))
    con.commit()
    con.close()

    hashes = load_nsrl(db)
    assert SECRET_MD5 in hashes
    assert "aa" * 20 in hashes
