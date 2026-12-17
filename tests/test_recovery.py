"""Regression tests for provenance, allocation boundaries and structural checks."""

import csv
import json
import shutil
import struct
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from disktriage import detect
from disktriage.allocation import ScanRegion, _fat, scan_regions
from disktriage.collect import EvidenceContext
from disktriage.file_health import inspect_file_health
from disktriage.protect import CustodyLog, hash_file, verify_chain
from scripts.generate_recovery_demo import FAT, KEY, RAW, docx, generate, pdf, picture


def image_reader(data):
    return SimpleNamespace(read=lambda pos, size: data[pos:pos + size], get_size=lambda: len(data))


@pytest.mark.parametrize("bits", [12, 16, 32])
def test_fat_bounds_and_allocated_clusters(bits):
    # A small table with two free runs separated by allocated cluster 3.
    offset = 2048 * 512
    disk = bytearray(offset + 8 * 512)
    struct.pack_into("<HBHBHHB", disk, offset + 11, 512, 1, 1, 1, 0, 8, 248)
    struct.pack_into("<H", disk, offset + (36 if bits == 32 else 22), 1)
    table = offset + 512
    disk[table:table + 2] = b"\xf8\xff"
    if bits == 12:
        disk[table + 4] = 0xf0
    else:
        disk[table + 3 * bits // 8] = 0xff
    start = offset + 1024
    runs, stride = _fat(image_reader(disk), offset, len(disk), bits)
    assert stride == 512
    assert runs == [(start, start + 512), (start + 1024, len(disk))]
    with pytest.raises(ValueError):
        _fat(image_reader(disk), offset, len(disk) - 512, bits)


def test_mask_preserves_offsets_and_rejects_crossing_runs(tmp_path):
    data = b"secretABxxCDE"
    img = image_reader(data)
    region = ScanRegion({}, 6, len(data), [(6, 8), (10, 13)], "fat")
    view = tmp_path / "view.dd"
    region.write_view(img, view)
    assert view.read_bytes() == bytes(6) + b"AB\0\0CDE"
    candidate = tmp_path / "file"
    candidate.write_bytes(b"ABCDE")
    assert detect._matches_source(img, candidate, region, [(6, 2), (10, 3)])
    assert not detect._matches_source(img, candidate, region, [(6, 5)])
    assert not detect._matches_source(img, candidate, region, [(6, 2), (9, 3)])
    assert not detect._matches_source(img, candidate, region, [])
    candidate.write_bytes(b"ABCDF")
    assert not detect._matches_source(img, candidate, region, [(6, 2), (10, 3)])


def test_signature_crosses_window_but_not_allocated_gap(tmp_path, monkeypatch):
    monkeypatch.setattr(detect, "MAX_CARVE_FILE_BYTES", 32)
    image = tmp_path / "window.dd"
    payload = b"%PDF-1.4\ntext\n%%EOF\n"
    image.write_bytes(bytes(39) + payload + bytes(8) + payload)
    end = image.stat().st_size
    gap = end - 8
    sectors = {}
    paths = detect._python_signature_carve(
        str(image), tmp_path / "out", sectors, [(9, gap), (gap + 1, end)]
    )
    assert len(paths) == 1 and paths[0].read_bytes() == payload
    assert sectors[paths[0]]["byte_offset"] == 39


def test_linearized_pdf_uses_declared_length_and_final_eof(tmp_path):
    sample = (b"%PDF-1.6\n1 0 obj <</Linearized 1/L 00000/O 2>>\nendobj\n"
              b"startxref\n0\n%%EOF\nmore pages\nstartxref\n42\n%%EOF\r\n")
    payload = sample.replace(b"00000", b"%05d" % len(sample))
    image = tmp_path / "linear.dd"
    image.write_bytes(bytes(17) + payload + b"unrelated")
    path, = detect._python_signature_carve(str(image), tmp_path / "files")
    assert path.read_bytes() == payload


def test_partition_local_fallback_and_blkls(tmp_path, monkeypatch):
    ctx = SimpleNamespace(img=image_reader(bytes(16384)), image_path="input.dd", partitions=[
        dict(index=1, fstype="EXT4", block_size=1024, start_sector=2, sector_size=512,
             offset_bytes=1024, length_bytes=8192),
        dict(index=2, fstype=None, offset_bytes=9216, length_bytes=7168),
    ])
    monkeypatch.setattr(shutil, "which", lambda name: name)

    def run(cmd, *args, stdout_path, **kwargs):
        assert cmd == ["blkls", "-A", "-l", "-b", "512", "-o", "2", "input.dd"]
        stdout_path.write_bytes(b"header\naddr|alloc\n1|f\n2|f\n4|f\n")
        return True, ""

    first, second = scan_regions(ctx, run, None, tmp_path)
    assert first.ranges == [(2048, 4096), (5120, 6144)] and first.verified
    assert second.ranges == [(9216, 16384)] and not second.verified
    assert not first.contains(4095, 2) and not second.contains(9215, 2)


def test_format_checks_preserve_bytes(tmp_path):
    valid_png = picture("Control", "PNG")
    broken = bytearray(valid_png)
    broken[valid_png.index(b"IDAT") + 5] ^= 1
    assert valid_png[-12:] == broken[-12:]
    damaged_doc = bytearray(docx("Control"))
    damaged_doc[damaged_doc.index(b"Control")] ^= 1
    good_pdf = pdf("Control")
    bad_pdf = good_pdf.split(b"startxref")[0] + b"startxref\n0\n%%EOF\n"
    for name, payload, expected in [
        ("ok.png", valid_png, "intact"),
        ("corrupted.png", broken, "truncated_or_corrupted"),
        ("false.jpg", b"\xff\xd8\xff\x00junk\xff\xd9", "truncated_or_corrupted"),
        ("ok.docx", docx("Control"), "intact"),
        ("bad.docx", damaged_doc, "truncated_or_corrupted"),
        ("ok.pdf", good_pdf, "intact"),
        ("bad.pdf", bad_pdf, "truncated_or_corrupted"),
        ("cross.txt", b"x"*65535 + "€".encode(), "intact"),
        ("binary.txt", b"x"*65536 + b"\x00", "truncated_or_corrupted"),
        ("unknown.dat", b"unknown", "unverified_binary"),
    ]:
        path = tmp_path / name
        path.write_bytes(payload)
        check = inspect_file_health(path)
        assert check["status"] == expected, (name, check)
        assert check["detail"] and isinstance(check["checks"], list)
        assert path.read_bytes() == payload


def test_missing_docx_parts_and_zip_limits(tmp_path, monkeypatch):
    path = tmp_path / "bad.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("../../escape", "never extract")
    assert "Content_Types" in inspect_file_health(path)["detail"]
    monkeypatch.setattr("disktriage.file_health.MAX_ENTRIES", 1)
    assert inspect_file_health(path)["status"] == "unverified_binary"
    assert not (tmp_path.parent / "escape").exists()


def recover(img, work):
    before = hash_file(img)
    log = CustodyLog(work / "custody.jsonl", img.stem)
    result = detect.run_detect(EvidenceContext(img), log, work / "out", work / "scratch")
    assert hash_file(img) == before
    chain = verify_chain(log.path)
    assert chain.valid and chain.entries > 0
    summary = json.loads(result["summary_json"].read_text())
    for item in summary["recovered_files"]:
        assert hash_file(item["path"])["sha256"] == item["sha256"]
    return summary


@pytest.fixture(scope="module")
def demo_data(tmp_path_factory):
    if not all(shutil.which(tool) for tool in ("mkfs.fat", "mcopy", "mdel")):
        pytest.skip("requires dosfstools and mtools")
    with TemporaryDirectory(dir=tmp_path_factory.getbasetemp()) as work:
        data = Path(work)
        generate(data)
        with pytest.raises(FileExistsError):
            generate(data)
        with (data / KEY).open() as f:
            yield data, list(csv.DictReader(f))


def test_mixed_mbr_partitions(tmp_path, demo_data):
    data, key = demo_data
    with TemporaryDirectory(dir=tmp_path) as work:
        img = Path(work) / "mixed.dd"
        mbr = bytearray(512)
        mbr[510:] = b"\x55\xaa"
        offsets = {}
        sector = 2048
        with img.open("xb") as out:
            for i, name in enumerate((FAT, RAW)):
                source = data / name
                size = source.stat().st_size // 512
                struct.pack_into("<B3sB3sII", mbr, 446 + i * 16, 0, bytes(3), 12, bytes(3), sector, size)
                offsets[name] = sector * 512
                out.seek(offsets[name])
                with source.open("rb") as src:
                    shutil.copyfileobj(src, out)
                sector += size
            out.seek(0)
            out.write(mbr)
        result = recover(img, tmp_path)
    assert [s["carving_scope"] for s in result["carving_scans"]] == ["unallocated", "whole_partition_fallback"]
    expected = {r["sha256"]: int(r["offset_bytes"]) + offsets[r["image"]] for r in key
                if r["deleted"] == "1" and r["condition"] == "intact"}
    files = result["recovered_files"]
    assert set(expected) <= {f["sha256"] for f in files}
    for item in files:
        if item["sha256"] in expected:
            assert item["sector_info"]["byte_offset"] == expected[item["sha256"]]


def test_demo_controls_and_fallback(tmp_path, monkeypatch, demo_data):
    data, key = demo_data
    monkeypatch.setattr(shutil, "which", lambda name: None)
    for name in (FAT, RAW):
        img = data / name
        summary = recover(img, tmp_path / img.stem)
        files = summary["recovered_files"]
        assert summary["carving_scans"][0]["carving_scope"] == (
            "unallocated" if name == FAT else "whole_partition_fallback")
        rows = [row for row in key if row["image"] == name]
        expected = {r["sha256"] for r in rows if r["deleted"] == "1" and r["condition"] == "intact"}
        assert {f["sha256"] for f in files} == expected
        for item in files:
            row = next(r for r in rows if r["sha256"] == item["sha256"])
            assert item["sector_info"]["byte_offset"] == int(row["offset_bytes"])
            assert item["health"]["status"] == "intact"
            if name == RAW:
                assert not item["allocation_verified"]
                assert item["recovery_confidence"] == "ambiguous"
                assert item["source_inode"] == "unknown"
            else:
                assert item["allocation_verified"]
        assert summary["counts"]["recovered_metadata"] == (6 if name == FAT else 0)


# Public answer lists are only consulted after recovery. https://dftt.sourceforge.net/test7/
@pytest.mark.parametrize("pure", [False, True])
def test_public_ntfs_orphan_and_ads(tmp_path, monkeypatch, pure):
    img = Path("test_data/dftt_7_undel_ntfs.dd")
    if not img.exists():
        pytest.skip("Optional DFTT #7 image")
    if pure:
        monkeypatch.setattr(shutil, "which", lambda name: None)
    result = recover(img, tmp_path)
    files = {Path(f["source_path"]).name: f["md5"] for f in result["recovered_files"]
             if f["source_method"] in ("icat", "pytsk3_deleted")}
    assert files == {
        "res1.dat": "9036637712b491904cd0bfbdbe648453", "sing1.dat": "59b20779f69ff9f0ac5fcd2c38835a79",
        "mult1.dat": "ffd27bd782bdce67750b6b9ee069d2ef", "mult1.dat:ADS": "ba1b9eedb1c091ddca253d35dde8f616",
        "frag1.dat": "7a3bc5b763bef201202108f4ba128149", "frag2.dat": "0e80ab84ef0087e60dfc67b88a1cf13e",
        "mult2.dat": "59cf0e9cd107bc1e75afb7374f6e05bb", "frag3.dat": "21121699487f3fbbdb9a4b3391b6d3e0",
        "sing2.dat": "c229626f6a71b167ad7e50c4f2fccdb1",
    }


def test_public_fat_ambiguous_fragments(tmp_path):
    img = Path("test_data/dftt_6_undel_fat.dd")
    if not img.exists():
        pytest.skip("Optional DFTT #6 image")
    result = recover(img, tmp_path)
    # Incorrect contiguous reconstructions published at https://dftt.sourceforge.net/test6/
    bad = {"c4f3b9a0f17d464f4fc61b94ecf6cc21", "965370acfa85aa7e26ab04bbd45cdcae",
           "a7a14ac62f79fdea4056ed5e8bcf97ef"}
    assert result["counts"]["recovered_metadata"] == 6
    good = {"59b20779f69ff9f0ac5fcd2c38835a79", "ffd27bd782bdce67750b6b9ee069d2ef",
            "59cf0e9cd107bc1e75afb7374f6e05bb"}
    metadata = {item["md5"] for item in result["recovered_files"]
                if item["source_method"] in ("icat", "pytsk3_deleted")}
    assert good <= metadata
    for item in result["recovered_files"]:
        if item["md5"] in bad:
            assert item["recovery_confidence"] == "ambiguous"


def test_public_damaged_fat_carving(tmp_path):
    img = Path("test_data/dftt_11_carve_fat.dd")
    if not img.exists() or not shutil.which("photorec"):
        pytest.skip("Optional DFTT #11 image and PhotoRec")
    result = recover(img, tmp_path)
    assert result["carving_scans"][0]["carving_scope"] == "whole_partition_fallback"
    files = result["recovered_files"]
    assert all(f["recovery_confidence"] == "ambiguous" for f in files)
    # DOC and XLS can be missed when zero-filled sectors trigger the Dovecot parser.
    assert {"e72f388b36f9370f19696b164c308482", "7917baf0219645afef8b381570c41211",
            "e026ec863410725ba1f5765a1874800d"} <= {f["md5"] for f in files}
