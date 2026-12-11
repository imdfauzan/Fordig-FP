"""Tests untuk disktriage.extract (Person B).

Image uji FAT32 dibuat TANPA root/mount memakai mtools (mformat/mcopy/mdel),
berisi: History Chrome (SQLite), places.sqlite Firefox, .lnk di folder Recent,
recently-used.xbel, dan satu file yang dihapus.
"""

from __future__ import annotations

import csv
import shutil
import sqlite3
import struct
import subprocess
from pathlib import Path

import pytest

from disktriage.extract import (
    from_filetime,
    from_webkit,
    parse_bodyfile,
    parse_lnk,
    run_extract,
)
from disktriage.protect import CustodyLog, verify_chain

try:
    import pytsk3  # noqa: F401
    HAS_PYTSK3 = True
except ImportError:
    HAS_PYTSK3 = False

HAS_MTOOLS = all(shutil.which(t) for t in ("mkfs.vfat", "mcopy", "mmd", "mdel"))

# 2026-12-01T10:00:00Z dalam berbagai epoch
UNIX_TS = 1796119200
WEBKIT_TS = (UNIX_TS + 11644473600) * 1_000_000
FILETIME_TS = UNIX_TS * 10_000_000 + 116444736000000000


def make_lnk(target: str) -> bytes:
    """Buat .lnk minimal: header + LinkInfo (LocalBasePath)."""
    flags = 0x02  # HasLinkInfo
    header = struct.pack("<I16sIIQQQI", 0x4C, b"\x01\x14\x02\x00" + b"\x00" * 4 + b"\xc0" + b"\x00" * 6 + b"\x46",
                         flags, 0x20, FILETIME_TS, FILETIME_TS, FILETIME_TS, 1234)
    header += b"\x00" * (0x4C - len(header))
    base = target.encode("cp1252") + b"\x00"
    li_hdr = 0x1C
    li = struct.pack("<7I", li_hdr + len(base) + 1, li_hdr, 0x01, 0, li_hdr, 0, li_hdr + len(base))
    return header + li + base + b"\x00"


def make_chrome_history(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE urls(id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INT, last_visit_time INT);"
        "CREATE TABLE visits(id INTEGER PRIMARY KEY, url INT, visit_time INT, transition INT);"
        "CREATE TABLE downloads(id INTEGER PRIMARY KEY, target_path TEXT, start_time INT, total_bytes INT);"
        "CREATE TABLE downloads_url_chains(id INT, chain_index INT, url TEXT);"
    )
    con.execute("INSERT INTO urls VALUES (1,'https://evil.example/upload','Upload',1,?)", (WEBKIT_TS,))
    con.execute("INSERT INTO visits VALUES (1,1,?,805306368)", (WEBKIT_TS,))
    con.execute("INSERT INTO downloads VALUES (1,'C:\\Users\\bob\\Downloads\\tool.zip',?,999)", (WEBKIT_TS,))
    con.execute("INSERT INTO downloads_url_chains VALUES (1,0,'https://evil.example/tool.zip')")
    con.commit()
    con.close()


def make_firefox_places(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE moz_places(id INTEGER PRIMARY KEY, url TEXT, title TEXT);"
        "CREATE TABLE moz_historyvisits(id INTEGER PRIMARY KEY, place_id INT, visit_date INT, visit_type INT);"
    )
    con.execute("INSERT INTO moz_places VALUES (1,'https://mozilla.org/','Mozilla')")
    con.execute("INSERT INTO moz_historyvisits VALUES (1,1,?,1)", (UNIX_TS * 1_000_000,))
    con.commit()
    con.close()


@pytest.fixture()
def fat_image(tmp_path: Path) -> Path:
    if not (HAS_PYTSK3 and HAS_MTOOLS):
        pytest.skip("butuh pytsk3 + dosfstools + mtools")
    img = tmp_path / "extract_test.img"
    subprocess.run(["dd", "if=/dev/zero", f"of={img}", "bs=1M", "count=40", "status=none"], check=True)
    subprocess.run(["mkfs.vfat", "-F", "32", "-n", "EXTRACT", str(img)], check=True, capture_output=True)

    src = tmp_path / "src"
    src.mkdir()
    make_chrome_history(src / "History")
    make_firefox_places(src / "places.sqlite")
    (src / "report.docx.lnk").write_bytes(make_lnk("C:\\Users\\bob\\Documents\\report.docx"))
    (src / "recently-used.xbel").write_text(
        '<?xml version="1.0"?><xbel version="1.0">'
        '<bookmark href="file:///home/bob/secret.pdf" added="2026-12-01T10:00:00Z" '
        'modified="2026-12-01T10:00:00Z" visited="2026-12-01T10:05:00Z"/></xbel>'
    )
    (src / "note.txt").write_text("active\n")
    (src / "secret.txt").write_text("to be deleted\n")

    def m(*args: str) -> None:
        subprocess.run(list(args), check=True, capture_output=True)

    i = f"{img}"
    for d in ("::/Users", "::/Users/bob", "::/Users/bob/AppData", "::/Users/bob/AppData/Local",
              "::/Users/bob/AppData/Local/Google", "::/Users/bob/AppData/Local/Google/Chrome",
              "::/Users/bob/AppData/Local/Google/Chrome/User Data",
              "::/Users/bob/AppData/Local/Google/Chrome/User Data/Default",
              "::/Users/bob/AppData/Roaming", "::/Users/bob/AppData/Roaming/Mozilla",
              "::/Users/bob/AppData/Roaming/Microsoft", "::/Users/bob/AppData/Roaming/Microsoft/Windows",
              "::/Users/bob/AppData/Roaming/Microsoft/Windows/Recent", "::/home", "::/home/bob",
              "::/home/bob/.local", "::/home/bob/.local/share"):
        m("mmd", "-i", i, d)
    m("mcopy", "-i", i, str(src / "History"), "::/Users/bob/AppData/Local/Google/Chrome/User Data/Default/History")
    m("mcopy", "-i", i, str(src / "places.sqlite"), "::/Users/bob/AppData/Roaming/Mozilla/places.sqlite")
    m("mcopy", "-i", i, str(src / "report.docx.lnk"),
      "::/Users/bob/AppData/Roaming/Microsoft/Windows/Recent/report.docx.lnk")
    m("mcopy", "-i", i, str(src / "recently-used.xbel"), "::/home/bob/.local/share/recently-used.xbel")
    m("mcopy", "-i", i, str(src / "note.txt"), "::/note.txt")
    m("mcopy", "-i", i, str(src / "secret.txt"), "::/secret.txt")
    m("mdel", "-i", i, "::/secret.txt")
    img.chmod(0o444)
    return img


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_time_converters() -> None:
    assert from_webkit(WEBKIT_TS).startswith("2026-12-01T10:00:00")
    assert from_filetime(FILETIME_TS).startswith("2026-12-01T10:00:00")
    assert from_webkit(0) == ""


def test_parse_lnk() -> None:
    info = parse_lnk(make_lnk("C:\\x\\y.txt"))
    assert info is not None
    assert info["target_path"] == "C:\\x\\y.txt"
    assert info["target_size"] == 1234
    assert info["target_modified_utc"].startswith("2026-12-01T10:00:00")


def test_parse_bodyfile_deleted_and_pipe(tmp_path: Path) -> None:
    body = tmp_path / "b.txt"
    body.write_text(
        "0|/a|b.txt (deleted)|5|r/rrwxrwxrwx|0|0|10|100|200|300|0\n"
        "0|/ok.txt|6|r/rrwxrwxrwx|0|0|1|100|100|100|100\n"
    )
    recs = parse_bodyfile(body, [{"index": 0}])
    assert recs[0]["path"] == "/a|b.txt" and recs[0]["deleted"] is True
    assert recs[1]["deleted"] is False


def test_run_extract_end_to_end(fat_image: Path, tmp_path: Path) -> None:
    from disktriage.collect import EvidenceContext

    custody = CustodyLog(tmp_path / "custody.jsonl", "case_extract")
    ctx = EvidenceContext(str(fat_image))
    before = fat_image.read_bytes()

    res = run_extract(ctx, custody, tmp_path / "out", tmp_path / "work")
    assert res["status"] == "ok"

    timeline = _rows(res["timeline_csv"])
    paths = {r["path"] for r in timeline}
    assert "/note.txt" in paths
    deleted = [r for r in timeline if r["path"].lower().endswith("ecret.txt")]  # FAT mengganti huruf pertama nama file terhapus
    assert deleted and all(r["deleted"] == "True" for r in deleted)
    assert all(r["timestamp_utc"].endswith("+00:00") for r in timeline)
    assert [r["timestamp_utc"] for r in timeline] == sorted(r["timestamp_utc"] for r in timeline)

    browser = _rows(res["browser_history_csv"])
    urls = {(r["browser"], r["event"], r["url"]) for r in browser}
    assert ("Chrome", "visit", "https://evil.example/upload") in urls
    assert ("Chrome", "download", "https://evil.example/tool.zip") in urls
    assert ("Firefox", "visit", "https://mozilla.org/") in urls

    recent = _rows(res["recent_files_csv"])
    sources = {r["source"] for r in recent}
    assert {"windows_lnk", "xbel_visited", "fs_recent"} <= sources
    lnk = next(r for r in recent if r["source"] == "windows_lnk")
    assert lnk["target_path"] == "C:\\Users\\bob\\Documents\\report.docx"

    # evidence tidak berubah & semua output tercatat di custody dengan chain valid
    assert fat_image.read_bytes() == before
    assert verify_chain(custody.path).valid
    logged = (tmp_path / "custody.jsonl").read_text()
    for name in ("timeline.csv", "browser_history.csv", "recent_files.csv", "extract_summary.json"):
        assert name in logged
