#!/usr/bin/env python3
"""Benchmark & skrip latihan Modul 4 Detect (Person C).

Empat mode latihan:
  1. `--suite teammate`    : Uji 4 image rekan di `test_data/` vs `test_data/answer_key.csv`.
  2. `--suite unseen-hard` : Buat & uji 3 disk image unseen baru TANPA root:
                             (a) FAT32 subfolder dalam + nama berspasi + JPEG terpotong,
                             (b) FAT32 dengan boot sector dirusak (murni carving),
                             (c) Disk image berpartisi MBR (start_sector=2048, offset=1MiB).
  3. `--suite dftt11`      : Unduh (opsional, butuh internet) & uji dataset publik
                             DFTT #11 (Basic Data Carving FAT32 - Brian Carrier)
                             terhadap kunci jawaban MD5 resminya.
  4. `--suite demo`        : Cocokkan hasil dengan kunci eksternal kedua image demo.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from disktriage.collect import EvidenceContext
from disktriage.detect import run_detect
from disktriage.protect import CustodyLog, verify_chain
from scripts.generate_recovery_demo import FAT, KEY, RAW, pdf, picture

DFTT11_URL = "https://downloads.sourceforge.net/project/dftt/11-carve-fat/11-carve-fat.zip"
DFTT11_ANSWER_KEY = {
    "2003_document.doc": ("e72f388b36f9370f19696b164c308482", True),
    "enterprise.wav": ("7629b89adade055f6783dc1773274215", True),
    "holly.xls": ("7917baf0219645afef8b381570c41211", True),
    "lin_1.2.pdf": ("e026ec863410725ba1f5765a1874800d", True),
    # Di DFTT #11, haxor2.jpg memang sengaja dirusak 1 byte header-nya di offset 19
    "haxor2.jpg (corrupted header)": ("84e1dceac2eb127fef5bfdcb0eae324b", False),
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _eval_image(image_path: Path, expected: list[dict[str, str]], hash_field: str = "sha256") -> dict:
    before_sha = hashlib.sha256(image_path.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="detect_bench_") as tmp:
        tmp_dir = Path(tmp)
        custody = CustodyLog(tmp_dir / "custody.jsonl", f"bench_{image_path.stem}")
        ctx = EvidenceContext(str(image_path))
        res = run_detect(ctx, custody, tmp_dir / "out", tmp_dir / "work")
        summary = json.loads(Path(res["summary_json"]).read_text(encoding="utf-8"))
        chain = verify_chain(custody.path)
        chain_ok = chain.valid and chain.entries > 0

    after_sha = hashlib.sha256(image_path.read_bytes()).hexdigest()
    integrity_ok = before_sha == after_sha

    found_by_hash: dict[str, list[dict]] = {}
    for item in summary["recovered_files"]:
        found_by_hash.setdefault(item[hash_field], []).append(item)

    matched = 0
    details = []
    for exp in expected:
        hits = found_by_hash.get(exp["hash"], [])
        ok = len(hits) > 0
        if ok:
            matched += 1
        methods = sorted({h["source_method"] for h in hits})
        healths = sorted({h["health"]["status"] for h in hits})
        details.append(
            {
                "name": exp["name"],
                "expected_hash": exp["hash"],
                "found": ok,
                "methods": methods,
                "health": healths,
            }
        )

    total = len(expected)
    pct = (matched / total * 100.0) if total else 100.0
    print(f"\n=== [{image_path.name}] ===")
    print(
        f"  Engines   : metadata={summary['metadata_engine']} | carving={summary['carving_engine']}"
    )
    print(
        f"  Integrity : {'OK' if integrity_ok else 'FAIL'} | Custody chain: {'OK' if chain_ok else 'FAIL'}"
    )
    print(f"  Accuracy  : {matched}/{total} ({pct:.1f}%)")
    for d in details:
        mark = "PASS" if d["found"] else "MISS"
        extra = f"via {d['methods']} health={d['health']}" if d["found"] else "not recovered"
        print(f"    [{mark}] {d['name']:<35} {extra}")
    return {"matched": matched, "total": total, "integrity_ok": integrity_ok, "chain_ok": chain_ok,
            "files": summary["recovered_files"]}


def run_demo_suite(folder: Path) -> int:
    with (folder / KEY).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    passed = True
    for image in (FAT, RAW):
        targets = [r for r in rows if r["image"] == image]
        expected = [{"name": r["name"], "hash": r["sha256"]} for r in targets
                    if r["deleted"] == "1" and r["condition"] == "intact"]
        result = _eval_image(folder / image, expected)
        passed &= result["integrity_ok"] and result["chain_ok"]
        passed &= result["matched"] == len(expected) == (6 if image == FAT else 4)
        for row in targets:
            start = int(row["offset_bytes"])
            hits = [f for f in result["files"] if f["sha256"] == row["sha256"]]
            if row["deleted"] == "0":
                end = start + int(row["size"])
                overlaps = any(start <= (f["sector_info"]["byte_offset"] or 0) < end for f in result["files"])
                print(f'  Kontrol aktif {row["name"]}: {"GAGAL" if hits or overlaps else "OK"}')
                passed &= not (hits or overlaps)
            elif row["condition"] == "truncated":
                print(f'  Sampel terpotong {row["name"]}: {"hash cocok" if hits else "tidak pulih persis"}')
            else:
                passed &= all(f["sector_info"]["byte_offset"] == start for f in hits)
                if image == FAT:
                    passed &= any(f["source_method"] in ("icat", "pytsk3_deleted") for f in hits)
    return 0 if passed else 1


def run_teammate_suite(test_data_dir: Path) -> int:
    key_csv = test_data_dir / "answer_key.csv"
    if not key_csv.exists():
        print(f"[!] {key_csv} tidak ditemukan. Jalankan dulu: sudo bash scripts/create_test_images.sh")
        return 1

    by_img: dict[str, list[dict[str, str]]] = {}
    with open(key_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["deleted"].strip().lower() == "true":
                by_img.setdefault(row["image"], []).append(
                    {"name": row["path"], "hash": row["sha256"].strip()}
                )

    total_m = total_n = 0
    all_safe = True
    for img_name, expected in by_img.items():
        img_path = test_data_dir / img_name
        if not img_path.exists():
            print(f"[SKIP] {img_path} tidak ada")
            continue
        r = _eval_image(img_path, expected, hash_field="sha256")
        total_m += r["matched"]
        total_n += r["total"]
        all_safe = all_safe and r["integrity_ok"] and r["chain_ok"]

    print(f"\n>>> TOTAL TEAMMATE SUITE: {total_m}/{total_n} ({(total_m / total_n * 100) if total_n else 0:.1f}%)")
    return 0 if (all_safe and total_m == total_n) else 1


def _write_mbr_with_single_fat32(img_path: Path, total_mib: int = 40, start_sector: int = 2048) -> None:
    """Buat disk image MBR + partisi FAT32 mulai sektor 2048 (1 MiB) TANPA sudo."""
    total_bytes = total_mib * 1024 * 1024
    part_offset = start_sector * 512
    part_sectors = (total_bytes - part_offset) // 512

    # 1. Buat filesystem FAT32 murni seukuran partisi lalu masukkan di offset 1 MiB
    with tempfile.TemporaryDirectory() as tmp:
        part_img = Path(tmp) / "part.fat32"
        subprocess.run(
            ["dd", "if=/dev/zero", f"of={part_img}", "bs=512", f"count={part_sectors}", "status=none"],
            check=True,
        )
        subprocess.run(["mkfs.vfat", "-F", "32", "-n", "UNSEENMBR", str(part_img)], check=True, capture_output=True)

        mbr = bytearray(512)
        # Entry partisi #1 di offset 446 (0x1BE): status=0x00, type=0x0C (FAT32 LBA)
        struct.pack_into("<B3sB3sII", mbr, 446, 0x00, b"\x00\x00\x00", 0x0C, b"\x00\x00\x00", start_sector, part_sectors)
        mbr[510:512] = b"\x55\xaa"

        with open(img_path, "wb") as out:
            out.write(mbr)
            out.write(b"\x00" * (part_offset - 512))
            with open(part_img, "rb") as src:
                shutil.copyfileobj(src, out)


def run_unseen_hard_suite() -> int:
    """Buat dan uji 3 skenario unseen yang lebih menantang daripada image standar rekan."""
    needed = ("mkfs.vfat", "mcopy", "mmd", "mdel")
    missing = [t for t in needed if not shutil.which(t)]
    if missing:
        print(f"[!] Tool mtools/dosfstools belum ada: {missing}")
        return 1

    with tempfile.TemporaryDirectory(prefix="unseen_suite_") as tmp:
        root = Path(tmp)
        src = root / "src"
        src.mkdir()

        f_txt = b"Laporan rahasia keuangan Q4 2026 - akun 8810-4421.\n"
        f_jpg = picture("UNSEEN_HOLIDAY_BEACH", "JPEG")
        f_pdf = pdf("UNSEEN_Q4_FINANCE_REPORT")
        f_png = picture("Latihan MBR", "PNG")
        f_cut_jpg = picture("TRUNCATED_EVIDENCE", "JPEG")[:-15]
        f_active = b"File aktif biasa - tidak boleh dianggap file terhapus.\n"

        (src / "memo alpha.txt").write_bytes(f_txt)
        (src / "beach.jpg").write_bytes(f_jpg)
        (src / "q4 report.pdf").write_bytes(f_pdf)
        (src / "diagram.png").write_bytes(f_png)
        (src / "broken.jpg").write_bytes(f_cut_jpg)
        (src / "readme_active.txt").write_bytes(f_active)

        def m(*args: str) -> None:
            subprocess.run(list(args), check=True, capture_output=True)

        # --- Skenario 1: Nested folders + spasi di nama + file truncated ---
        img1 = root / "unseen_nested_fat32.img"
        subprocess.run(["dd", "if=/dev/zero", f"of={img1}", "bs=1M", "count=40", "status=none"], check=True)
        subprocess.run(["mkfs.vfat", "-F", "32", "-n", "NESTED", str(img1)], check=True, capture_output=True)
        i1 = str(img1)
        m("mmd", "-i", i1, "::/work")
        m("mmd", "-i", i1, "::/work/2026")
        m("mmd", "-i", i1, "::/work/2026/finance")
        m("mmd", "-i", i1, "::/photos")
        m("mcopy", "-i", i1, str(src / "readme_active.txt"), "::/readme_active.txt")
        m("mcopy", "-i", i1, str(src / "memo alpha.txt"), "::/work/2026/memo alpha.txt")
        m("mcopy", "-i", i1, str(src / "q4 report.pdf"), "::/work/2026/finance/q4 report.pdf")
        m("mcopy", "-i", i1, str(src / "beach.jpg"), "::/photos/beach.jpg")
        m("mcopy", "-i", i1, str(src / "broken.jpg"), "::/photos/broken.jpg")
        m("mdel", "-i", i1, "::/work/2026/memo alpha.txt")
        m("mdel", "-i", i1, "::/work/2026/finance/q4 report.pdf")
        m("mdel", "-i", i1, "::/photos/beach.jpg")
        m("mdel", "-i", i1, "::/photos/broken.jpg")
        img1.chmod(0o444)

        r1 = _eval_image(
            img1,
            [
                {"name": "/work/2026/memo alpha.txt", "hash": _sha256(f_txt)},
                {"name": "/work/2026/finance/q4 report.pdf", "hash": _sha256(f_pdf)},
                {"name": "/photos/beach.jpg", "hash": _sha256(f_jpg)},
                {"name": "/photos/broken.jpg (truncated)", "hash": _sha256(f_cut_jpg)},
            ],
        )

        # --- Skenario 2: Boot sector & backup boot sector dirusak (murni file carving seperti DFTT #11) ---
        img2 = root / "unseen_corrupted_boot.img"
        shutil.copyfile(img1, img2)
        with open(img2, "r+b") as f:
            f.seek(0)
            f.write(b"\x00" * 8192)  # rusak primary & backup FAT32 boot sector (sektor 0-15)!
        img2.chmod(0o444)

        r2 = _eval_image(
            img2,
            [
                {"name": "carved beach.jpg", "hash": _sha256(f_jpg)},
                {"name": "carved q4 report.pdf", "hash": _sha256(f_pdf)},
            ],
        )

        # --- Skenario 3: Partisi MBR mulai sektor 2048 (offset 1 MiB) ---
        img3 = root / "unseen_mbr_offset2048.img"
        _write_mbr_with_single_fat32(img3, total_mib=40, start_sector=2048)
        i3 = f"{img3}@@1048576"
        m("mmd", "-i", i3, "::/evidence")
        m("mcopy", "-i", i3, str(src / "readme_active.txt"), "::/readme_active.txt")
        m("mcopy", "-i", i3, str(src / "memo alpha.txt"), "::/evidence/memo alpha.txt")
        m("mcopy", "-i", i3, str(src / "diagram.png"), "::/evidence/diagram.png")
        m("mcopy", "-i", i3, str(src / "q4 report.pdf"), "::/evidence/q4 report.pdf")
        m("mdel", "-i", i3, "::/evidence/memo alpha.txt")
        m("mdel", "-i", i3, "::/evidence/diagram.png")
        m("mdel", "-i", i3, "::/evidence/q4 report.pdf")
        img3.chmod(0o444)

        r3 = _eval_image(
            img3,
            [
                {"name": "MBR /evidence/memo alpha.txt", "hash": _sha256(f_txt)},
                {"name": "MBR /evidence/diagram.png", "hash": _sha256(f_png)},
                {"name": "MBR /evidence/q4 report.pdf", "hash": _sha256(f_pdf)},
            ],
        )

    tot_m = r1["matched"] + r2["matched"] + r3["matched"]
    tot_n = r1["total"] + r2["total"] + r3["total"]
    all_ok = all(r["integrity_ok"] and r["chain_ok"] for r in (r1, r2, r3))
    print(f"\n>>> TOTAL UNSEEN-HARD SUITE: {tot_m}/{tot_n} ({tot_m / tot_n * 100:.1f}%)")
    return 0 if (all_ok and tot_m == tot_n) else 1


def run_dftt11_suite(cache_dir: Path) -> int:
    """Unduh & uji dataset forensik publik DFTT #11 (Basic Data Carving FAT32)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_path = cache_dir / "11-carve-fat.zip"
    if not zip_path.exists():
        print(f"[*] Mengunduh DFTT #11 dari {DFTT11_URL} ...")
        urllib.request.urlretrieve(DFTT11_URL, zip_path)

    img_candidates = list(cache_dir.glob("*.dd")) + list(cache_dir.glob("*.img"))
    if not img_candidates:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(cache_dir)
        img_candidates = list(cache_dir.rglob("*.dd")) + list(cache_dir.rglob("*.img"))
    if not img_candidates:
        print("[!] Tidak menemukan file .dd/.img di dalam arsip DFTT #11")
        return 1

    img_path = img_candidates[0]
    expected = [{"name": name, "hash": md5} for name, (md5, _) in DFTT11_ANSWER_KEY.items()]
    _eval_image(img_path, expected, hash_field="md5")
    print("  Catatan: 'haxor2.jpg' pada DFTT #11 memang sengaja dirusak header-nya oleh pembuat uji.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark & latihan akurasi Modul Detect")
    parser.add_argument(
        "--suite",
        choices=("teammate", "unseen-hard", "dftt11", "demo"),
        default="unseen-hard",
        help="Pilih suite pengujian",
    )
    parser.add_argument("--test-data", default="test_data", help="Folder test_data rekan")
    args = parser.parse_args()

    if args.suite == "demo":
        return run_demo_suite(ROOT / args.test_data)
    if args.suite == "teammate":
        return run_teammate_suite(ROOT / args.test_data)
    if args.suite == "unseen-hard":
        return run_unseen_hard_suite()
    return run_dftt11_suite(ROOT / args.test_data / "dftt")


if __name__ == "__main__":
    raise SystemExit(main())
