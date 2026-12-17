"""Tests untuk disktriage.detect (Person C).

Menguji:
1. Parser `fls -r -d -p` (melewati direktori, entri virtual, dan inode `(realloc)`).
2. Sanitasi path agar aman dari path traversal (`..`).
3. Pemeriksa keutuhan file read-only (`intact` vs `truncated_or_corrupted`) tanpa mengubah byte.
4. End-to-end recovery pada FAT32 (root & subfolder) dibuat tanpa root lewat `mtools`.
5. Carving pada disk image dengan filesystem/boot sector rusak (metadata tidak terbaca).
6. Integrasi penuh dengan `run_pipeline()` (`run_all.py`): INTEGRITY OK + custody chain valid.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from disktriage.collect import EvidenceContext
from disktriage.detect import (
    _metadata_sector_info,
    _photorec_sectors,
    _python_signature_carve,
    _safe_rel_path,
    inspect_file_health,
    parse_fls_deleted,
    run_detect,
)
from disktriage.protect import CustodyLog, hash_directory, verify_chain
from run_all import run_pipeline
from scripts.generate_recovery_demo import pdf

try:
    import pytsk3
    HAS_PYTSK3 = True
except ImportError:
    HAS_PYTSK3 = False

HAS_MTOOLS = all(shutil.which(t) for t in ("mkfs.vfat", "mcopy", "mmd", "mdel"))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_sample_jpeg(tag: bytes = b"TEST_JPEG_DATA") -> bytes:
    # JPEG abu-abu 1x1. Simpan tag di segmen COM agar bitstream Huffman tetap valid.
    comment = tag * 64
    return (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xdb\x00C\x00" + b"\x10" * 64 +
        b"\xff\xfe" + (len(comment) + 2).to_bytes(2, "big") + comment +
        b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00"
        b"\xff\xc4\x00\x14\x00\x01" + b"\x00" * 16 +
        b"\xff\xc4\x00\x14\x10\x01" + b"\x00" * 16 +
        b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\x3f\xff\xd9"
    )


def _make_sample_pdf(marker: str = "FORENSIC_TEST") -> bytes:
    return pdf(marker)


def _make_sample_png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01\xf6\x178U"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def _make_sample_zip(tmp_path: Path, name: str = "archive.zip") -> bytes:
    zp = tmp_path / name
    with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("evidence.txt", "Hidden inside zip archive\n")
    return zp.read_bytes()


# --------------------------------------------------------------------------- #
# Unit tests murni (tanpa disk image)
# --------------------------------------------------------------------------- #
def test_parse_fls_deleted_filters_dirs_virtual_and_realloc() -> None:
    sample = (
        "r/r * 5:\t_eleted_secret.txt\n"
        "r/r * 42-128-1:\tdocs/deleted_report.pdf\n"
        "r/r * 7(realloc):\toverwritten_old.txt\n"
        "r/r * 0:\tzero_inode_corrupt.bin\n"
        "d/d * 10:\tdeleted_folder\n"
        "v/v * 99:\t$OrphanFiles\n"
        "r/r * 101:\t$MFT\n"
        "r/r * 100:\t$OrphanFiles/orphan.bin\n"
        "r/r * 5:\tduplicate_inode_entry.txt\n"
    )
    parsed = parse_fls_deleted(sample)
    inodes = [e["inode"] for e in parsed["entries"]]
    assert inodes == ["5", "42-128-1", "100"]
    assert parsed["entries"][1]["path"] == "docs/deleted_report.pdf"
    assert parsed["skipped_reallocated"] == 1
    assert parsed["skipped_virtual"] == 1


def test_safe_rel_path_prevents_traversal() -> None:
    p = _safe_rel_path("../../etc/passwd\x00.txt")
    assert ".." not in p.parts
    assert not p.is_absolute()
    assert p.parts == ("etc", "passwd.txt")


def test_inspect_file_health_read_only(tmp_path: Path) -> None:
    good_jpg = tmp_path / "good.jpg"
    good_jpg.write_bytes(_make_sample_jpeg())
    before = good_jpg.read_bytes()
    res_good = inspect_file_health(good_jpg)
    assert res_good["status"] == "intact"
    assert good_jpg.read_bytes() == before  # wajib read-only!

    cut_jpg = tmp_path / "truncated.jpg"
    cut_jpg.write_bytes(_make_sample_jpeg()[:-10])
    res_cut = inspect_file_health(cut_jpg)
    assert res_cut["status"] == "truncated_or_corrupted"

    bad_hdr_jpg = tmp_path / "bad_hdr.jpg"
    bad_hdr_jpg.write_bytes(b"NOT_A_JPEG_HEADER_AT_ALL")
    assert inspect_file_health(bad_hdr_jpg)["status"] == "header_mismatch_or_corrupted"

    good_pdf = tmp_path / "good.pdf"
    good_pdf.write_bytes(_make_sample_pdf())
    assert inspect_file_health(good_pdf)["status"] == "intact"

    cut_pdf = tmp_path / "cut.pdf"
    cut_pdf.write_bytes(_make_sample_pdf()[:-12])
    assert inspect_file_health(cut_pdf)["status"] == "truncated_or_corrupted"

    good_txt = tmp_path / "note.txt"
    good_txt.write_text("Bukti teks sahih\n", encoding="utf-8")
    assert inspect_file_health(good_txt)["status"] == "intact"


# --------------------------------------------------------------------------- #
# End-to-end tests pada synthetic disk image (tanpa root)
# --------------------------------------------------------------------------- #
@pytest.fixture()
def fat32_deleted_image(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    if not (HAS_PYTSK3 and HAS_MTOOLS):
        pytest.skip("butuh pytsk3 + dosfstools + mtools")

    img = tmp_path / "detect_fat32.img"
    subprocess.run(["dd", "if=/dev/zero", f"of={img}", "bs=1M", "count=40", "status=none"], check=True)
    subprocess.run(["mkfs.vfat", "-F", "32", "-n", "DETECT32", str(img)], check=True, capture_output=True)

    src = tmp_path / "src"
    src.mkdir()
    active_bytes = b"Active note - should NOT appear in carved deleted output.\n"
    del_txt = b"CONFIDENTIAL: Deleted text inside nested subfolder.\n"
    del_jpg = _make_sample_jpeg(b"DELETED_PHOTO_PAYLOAD_")
    del_pdf = _make_sample_pdf("DELETED_PDF_EVIDENCE")

    (src / "active.txt").write_bytes(active_bytes)
    (src / "secret.txt").write_bytes(del_txt)
    (src / "photo.jpg").write_bytes(del_jpg)
    (src / "report.pdf").write_bytes(del_pdf)

    def m(*args: str) -> None:
        subprocess.run(list(args), check=True, capture_output=True)

    i = str(img)
    m("mmd", "-i", i, "::/docs")
    m("mmd", "-i", i, "::/docs/private")
    m("mcopy", "-i", i, str(src / "active.txt"), "::/active.txt")
    m("mcopy", "-i", i, str(src / "secret.txt"), "::/docs/private/secret.txt")
    m("mcopy", "-i", i, str(src / "photo.jpg"), "::/photo.jpg")
    m("mcopy", "-i", i, str(src / "report.pdf"), "::/report.pdf")

    m("mdel", "-i", i, "::/docs/private/secret.txt")
    m("mdel", "-i", i, "::/photo.jpg")
    m("mdel", "-i", i, "::/report.pdf")
    img.chmod(0o444)

    expected = {
        "active": _sha256(active_bytes),
        "secret.txt": _sha256(del_txt),
        "photo.jpg": _sha256(del_jpg),
        "report.pdf": _sha256(del_pdf),
    }
    return img, expected


def test_run_detect_fat32_end_to_end(fat32_deleted_image: tuple[Path, dict[str, str]], tmp_path: Path) -> None:
    img, expected = fat32_deleted_image
    before = img.read_bytes()

    custody = CustodyLog(tmp_path / "custody.jsonl", "case_detect_fat32")
    ctx = EvidenceContext(str(img))
    res = run_detect(ctx, custody, tmp_path / "out", tmp_path / "work")

    assert res["status"] == "ok"
    assert res["recovered_count"] >= 3

    summary = json.loads(Path(res["summary_json"]).read_text(encoding="utf-8"))
    recovered_shas = {item["sha256"] for item in summary["recovered_files"]}

    # Ketiga file terhapus wajib pulih dengan SHA-256 persis sama
    assert expected["secret.txt"] in recovered_shas
    assert expected["photo.jpg"] in recovered_shas
    assert expected["report.pdf"] in recovered_shas
    # File aktif tidak boleh ikut ter-carve sebagai bukti terhapus
    assert expected["active"] not in recovered_shas
    for item in summary["recovered_files"]:
        if item["source_method"] in ("icat", "pytsk3_deleted"):
            info = item["sector_info"]
            assert info["source"] == "pytsk3_data_run"
            offset = info["byte_offset"]
            assert _sha256(before[offset:offset + item["size"]]) == item["sha256"]

    # Semua file di recovered/ sudah tercatat di custody (0 file belum terdaftar)
    unregistered = hash_directory(custody, res["recovered_dir"])
    assert unregistered == 0

    # Integritas evidence & rantai custody wajib utuh 100%
    assert img.read_bytes() == before
    assert verify_chain(custody.path).valid


def test_photorec_sector_info(tmp_path: Path) -> None:
    folder = tmp_path / "recup.1"
    folder.mkdir()
    report = folder / "report.xml"
    report.write_text("""
        <dfxml xmlns="urn:dfxml">
          <fileobject><filename>f0002053.jpg</filename><byte_runs>
            <byte_run img_offset="1051136" len="3072"/>
          </byte_runs></fileobject>
          <fileobject><filename>bad.pdf</filename><byte_run len="12"/></fileobject>
        </dfxml>
    """, encoding="utf-8")
    assert _photorec_sectors(tmp_path) == {folder / "f0002053.jpg": {
        "byte_offset": 1051136, "start_sector": 2053, "end_sector": 2058,
        "sector_count": 6, "sector_size": 512, "source": "photorec_report_xml",
        "display": "Sector 2053-2058 (offset 1,051,136)",
    }}
    report.write_text("<dfxml>", encoding="utf-8")
    assert _photorec_sectors(tmp_path) == {}


def test_python_carver_sector_info(tmp_path: Path) -> None:
    jpg = _make_sample_jpeg()
    img = tmp_path / "unaligned.img"
    before = bytes(511) + jpg + bytes(512)
    img.write_bytes(before)
    sectors = {}
    (path,) = _python_signature_carve(str(img), tmp_path / "carved", sectors)
    assert path.read_bytes() == jpg
    assert img.read_bytes() == before
    assert sectors[path] == {
        "byte_offset": 511, "start_sector": 0, "end_sector": 3,
        "sector_count": 4, "sector_size": 512, "source": "python_carver_offset",
        "display": "Sector 0-3 (offset 511)",
    }


@pytest.mark.skipif(not HAS_PYTSK3, reason="butuh pytsk3")
def test_metadata_sector_info() -> None:
    class Attribute(list):
        info = SimpleNamespace(type=pytsk3.TSK_FS_ATTR_TYPE_NTFS_DATA, id=3, flags=0, name=None)

    attr = Attribute([SimpleNamespace(addr=5, len=1, flags=0)])
    fs = SimpleNamespace(open_meta=lambda inode: [attr] if inode == 42 else [])
    part = {"start_sector": 2048, "sector_size": 512, "block_size": 4096}
    assert _metadata_sector_info(fs, part, "42-128-3", 513) == {
        "byte_offset": 1069056, "start_sector": 2088, "end_sector": 2089,
        "sector_count": 2, "sector_size": 512, "source": "pytsk3_data_run",
        "display": "Sector 2088-2089 (offset 1,069,056)",
    }
    attr.append(SimpleNamespace(addr=10, len=1, flags=0))
    fragmented = _metadata_sector_info(fs, part, "42", 4097)
    assert fragmented["start_sector"] is fragmented["end_sector"] is None
    assert fragmented["sector_count"] == 9
    assert fragmented["display"] == "2 extents: 2088-2095, 2128-2128"
    attr.clear()
    assert _metadata_sector_info(fs, part, "42", 1)["source"] == "unavailable"
    attr.info.flags = pytsk3.TSK_FS_ATTR_RES
    resident = _metadata_sector_info(fs, part, "42", 1)
    assert resident["source"] == "ntfs_mft_resident"
    assert resident["display"] == "NTFS $MFT Resident (inode 42)"
    assert resident["byte_offset"] is None


def test_run_detect_corrupted_filesystem_carving(tmp_path: Path) -> None:
    """Uji Kondisi 2: filesystem/boot sector rusak total, hanya carving yang menyelamatkan file."""
    if not HAS_PYTSK3:
        pytest.skip("butuh pytsk3")

    jpg = _make_sample_jpeg(b"CORRUPTED_DISK_JPEG_")
    pdf = _make_sample_pdf("CORRUPTED_DISK_PDF")
    png = _make_sample_png()
    zdata = _make_sample_zip(tmp_path)

    # Susun raw disk image tanpa tabel partisi / tanpa header filesystem valid
    raw = bytearray(2 * 1024 * 1024)  # 2 MiB nol
    raw[4096:4096 + len(jpg)] = jpg
    raw[65536:65536 + len(pdf)] = pdf
    raw[131072:131072 + len(png)] = png
    raw[196608:196608 + len(zdata)] = zdata

    img = tmp_path / "corrupted_fs.img"
    img.write_bytes(bytes(raw))
    img.chmod(0o444)
    before = img.read_bytes()

    custody = CustodyLog(tmp_path / "custody.jsonl", "case_corrupted_fs")
    ctx = EvidenceContext(str(img))
    assert ctx.get_allocated_partitions() == []

    res = run_detect(ctx, custody, tmp_path / "out", tmp_path / "work")
    assert res["status"] == "ok"

    summary = json.loads(Path(res["summary_json"]).read_text(encoding="utf-8"))
    recovered_shas = {item["sha256"] for item in summary["recovered_files"]}
    assert _sha256(jpg) in recovered_shas
    jpeg_item = next(i for i in summary["recovered_files"] if i["sha256"] == _sha256(jpg))
    assert jpeg_item["sector_info"]["byte_offset"] == 4096
    assert _sha256(pdf) in recovered_shas
    assert _sha256(png) in recovered_shas
    assert _sha256(zdata) in recovered_shas

    assert img.read_bytes() == before
    assert verify_chain(custody.path).valid


def test_run_pipeline_integration_end_to_end(fat32_deleted_image: tuple[Path, dict[str, str]], tmp_path: Path) -> None:
    """Pastikan modul Detect menyatu sempurna dengan run_all.py (Collect -> Extract -> Detect -> Protect)."""
    img, expected = fat32_deleted_image
    result = run_pipeline(
        case_id="pipe_detect_test",
        image_path=img,
        cases_root=tmp_path / "cases",
        copy_image=True,
        skip_report=True,
    )
    assert result["integrity"]["ok"] is True
    assert result["chain"].valid is True

    with open(result["hashes_csv_path"], newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    csv_shas = {r["sha256"] for r in rows}
    assert expected["secret.txt"] in csv_shas
    assert expected["photo.jpg"] in csv_shas
    assert expected["report.pdf"] in csv_shas


def test_cli_branches_fls_icat_and_photorec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifikasi jalur CLI utama (fls -d, icat, photorec /cmd) menggunakan stub executable lokal."""
    if not HAS_PYTSK3:
        pytest.skip("butuh pytsk3")

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()

    # Buat stub CLI lokal untuk fls, icat, dan photorec guna memverifikasi argumen & perilaku parsing
    # Gunakan wrapper #!/bin/sh + shlex.quote agar tetap jalan meski path sys.executable mengandung spasi
    import shlex

    def _make_py_cli_stub(name: str, body: str) -> None:
        py_file = fake_bin / f"_{name}.py"
        py_file.write_text(body, encoding="utf-8")
        wrapper = fake_bin / name
        wrapper.write_text(
            f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(py_file))} \"$@\"\n",
            encoding="utf-8",
            newline="\n",
        )
        wrapper.chmod(0o755)

    _make_py_cli_stub(
        "fls",
        "import sys\n"
        "assert '-r' in sys.argv and '-d' in sys.argv and '-p' in sys.argv and '-o' in sys.argv\n"
        "print('r/r * 42:\\tnotes/deleted_secret.txt')\n"
        "print('r/r * 99(realloc):\\treused_active.txt')\n"
        "print('r/r * 43:\\tempty_ext4_deleted.bin')\n",
    )
    _make_py_cli_stub(
        "icat",
        "import sys\n"
        "inode = sys.argv[-1]\n"
        "if inode == '42':\n"
        "    sys.stdout.buffer.write(b'Recovered via real icat branch!\\n')\n",
    )
    _make_py_cli_stub(
        "photorec",
        "import pathlib, sys\n"
        "d_idx = sys.argv.index('/d')\n"
        "prefix = pathlib.Path(sys.argv[d_idx + 1])\n"
        "out_dir = pathlib.Path(str(prefix) + '.1')\n"
        "out_dir.mkdir(parents=True, exist_ok=True)\n"
        "(out_dir / 'report.xml').write_text('<dfxml><fileobject><filename>f0000100.pdf</filename>'"
        "'<byte_run img_offset=\"1048576\" len=\"512\"/></fileobject></dfxml>')\n"
        "(out_dir / 'f0000100.pdf').write_bytes(b'%PDF-1.4\\n% carved\\n%%EOF\\n')\n",
    )

    # Buat fake EvidenceContext dengan 1 partisi EXT4 (menguji mode_ext2 + start_sector=2048)
    dummy_img = tmp_path / "dummy.img"
    dummy_img.write_bytes(bytes(1048576) + b"%PDF-1.4\n% carved\n%%EOF\n" + bytes(4096))
    monkeypatch.setattr(shutil, "which", lambda tool: str(fake_bin / tool) if (fake_bin / tool).exists() else None)
    dummy_img.chmod(0o444)

    class FakeCtx:
        img = pytsk3.Img_Info(str(dummy_img))
        image_path = str(dummy_img)
        partitions = [{"index": 2, "desc": "Linux", "start_sector": 2048, "offset_bytes": 1048576, "fstype": "EXT4"}]

        def get_allocated_partitions(self):
            return self.partitions

        def open_fs(self, part):
            raise IOError("not needed in CLI mock")

    monkeypatch.setenv("PATH", f"{fake_bin}:{os.environ.get('PATH', '')}")
    custody = CustodyLog(tmp_path / "custody.jsonl", "case_cli_mock")
    res = run_detect(FakeCtx(), custody, tmp_path / "out", tmp_path / "work")  # type: ignore[arg-type]

    summary = json.loads(Path(res["summary_json"]).read_text(encoding="utf-8"))
    assert summary["metadata_engine"] == "fls_icat"
    assert summary["carving_engine"] == "photorec"
    assert summary["counts"]["recovered_metadata"] == 1
    assert summary["counts"]["recovered_carved"] == 1
    assert summary["counts"]["reallocated_skipped"] == 1
    assert summary["counts"]["zero_byte_metadata_skipped"] == 1
    assert summary["recovered_files"][0]["sector_info"]["source"] == "unavailable"
    carved = summary["recovered_files"][1]
    assert carved["sector_info"]["byte_offset"] == 1048576
    assert carved["carving_scope"] == "whole_partition_fallback"
    assert not carved["allocation_verified"]
    assert verify_chain(custody.path).valid
    custody_text = (tmp_path / "custody.jsonl").read_text(encoding="utf-8")
    assert '"source_method": "icat"' in custody_text
    assert '"source_method": "photorec"' in custody_text
    assert '"source_inode": "42"' in custody_text
    assert '"source_inode": "unknown"' in custody_text
    assert "mode_ext2" in custody_text

