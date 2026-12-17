#!/usr/bin/env python3
"""Build two rootless demo images and an independent, byte-level answer key."""

import argparse
import csv
import hashlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.pdfgen.canvas import Canvas

FAT = "demo_recovery_fat32.img"
RAW = "demo_carving_damaged.dd"
KEY = "demo_answer_key.csv"
SUMS = "demo_checksums.sha256"
HELPER = (b"SYSTEM_HELPER_KNOWN_GOOD_DEMO_V1\n"
          b"File ini sengaja didaftarkan ke test_data/demo_nsrl.csv untuk menguji filter Known-Good NSRL.\n")


def picture(label, fmt):
    buf = BytesIO()
    img = Image.new("RGB", (640, 360), "#10161f")
    pen = ImageDraw.Draw(img)
    pen.text((32, 30), "DISKTRIAGE   /   KELOMPOK 4", fill="#f8a736", font_size=20)
    pen.text((32, 92), label, fill="white", font_size=30)
    for i, h in enumerate(hashlib.sha256(label.encode()).digest()):
        x = 32 + 18 * i
        pen.rectangle((x, 314 - h // 2, x + 11, 320), fill="#f8a736" if i % 4 == 0 else "#43d6ac")
    img.save(buf, format=fmt)
    return buf.getvalue()


def pdf(label):
    buf = BytesIO()
    canvas = Canvas(buf, invariant=1)
    canvas.setTitle(label)
    canvas.setFont("Helvetica-Bold", 24)
    canvas.drawString(54, 760, label)
    canvas.setFont("Helvetica", 13)
    canvas.drawString(54, 719, "Kelompok 4 / ET234712 / Latihan pemulihan dokumen")
    canvas.drawString(54, 689, "Bandingkan SHA-256 hasil pulihan dengan demo_answer_key.csv.")
    canvas.save()
    return buf.getvalue()


def docx(label):
    buf = BytesIO()
    files = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>'),
        "_rels/.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>'),
        "word/document.xml": (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body><w:p><w:r><w:t>Kelompok 4 - {label}</w:t></w:r></w:p></w:body></w:document>'),
    }
    with zipfile.ZipFile(buf, "w") as archive:
        for name, xml in files.items():
            archive.writestr(zipfile.ZipInfo(name), xml)
    return buf.getvalue()


def history():
    con = sqlite3.connect(":memory:")
    try:
        con.executescript("""
            CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT);
            CREATE TABLE visits (id INTEGER PRIMARY KEY, url INT, visit_time INT, transition INT);
            INSERT INTO urls VALUES (1, 'https://example.org/latihan/laporan_rahasia.pdf', 'Latihan kelompok 4');
            INSERT INTO visits VALUES (1,1,(strftime('%s','2026-12-17T03:00:00Z')+11644473600)*1000000,0);
        """)
        return con.serialize()
    finally:
        con.close()


def samples(damaged):
    tag = "Carving" if damaged else "Recovery"
    deleted = {
        "foto_bukti.jpg": picture(f"{tag} / Foto bukti", "JPEG"),
        "diagram_bukti.png": picture(f"{tag} / Diagram bukti", "PNG"),
        "laporan_rahasia.pdf": pdf(f"{tag} / Laporan rahasia"),
        "dokumen_internal.docx": docx(f"{tag} / Dokumen internal"),
    }
    if damaged:
        deleted["foto_terpotong.jpg"] = picture("Terpotong / JPEG", "JPEG")[:-1024]
        deleted["laporan_terpotong.pdf"] = pdf("Terpotong / PDF").split(b"startxref")[0]
        return {}, deleted
    deleted["catatan_rahasia.txt"] = b"Simulasi Kelompok 4. Periksa waktu kunjungan dan akses laporan.\n"
    deleted["known_good_helper.txt"] = HELPER
    active = {
        "foto_aktif.jpg": picture("Kontrol / Foto aktif", "JPEG"),
        "dokumen_aktif.pdf": pdf("Kontrol / Dokumen aktif"),
        "arsip_aktif.bin": bytes(512) + picture("Kontrol / Gambar tertanam", "PNG") + bytes(512),
        "History": history(),
        "recently-used.xbel": (b'<xbel version="1.0"><bookmark href="file:///laporan_rahasia.pdf" '
                               b'visited="2026-12-17T03:05:00Z"/></xbel>'),
    }
    return active, deleted


def build(img, damaged):
    env = dict(os.environ, TZ="UTC")
    subprocess.run(["mkfs.fat", "-F", "32", "-n", "TRIAGE4", "-C", img, "40960"], check=True, env=env)
    active, deleted = samples(damaged)
    sources = {**active, **deleted}
    for name, data in sources.items():
        src = img.parent / name
        src.write_bytes(data)
        subprocess.run(["mcopy", "-i", img, src, "::/"], check=True, env=env)
    original = img.read_bytes()
    rows = []
    for name, data in sources.items():
        offset = original.find(data)
        if offset < 0 or original.find(data, offset + 1) >= 0:
            raise ValueError(f"Posisi file tidak unik atau data terfragmentasi: {name}")
        rows.append(dict(image=img.name, name=name, size=len(data), offset_bytes=offset,
                         deleted=int(name in deleted), condition="truncated" if "terpotong" in name else "intact",
                         sha256=hashlib.sha256(data).hexdigest()))
    for name in deleted:
        subprocess.run(["mdel", "-i", img, "::/" + name], check=True, env=env)
    if damaged:
        # Only the newly generated image is opened for writing.
        backup = int.from_bytes(original[50:52], "little")
        bps = int.from_bytes(original[11:13], "little")
        with img.open("r+b") as stream:
            for sector in (0, backup):
                stream.seek(sector * bps)
                stream.write(bytes(bps))
    with img.open("rb") as stream:
        for row in rows:
            stream.seek(row["offset_bytes"])
            if stream.read(row["size"]) != sources[row["name"]]:
                raise ValueError("Byte target berubah selama pembuatan image")
    return rows


def generate(out):
    names = [FAT, RAW, KEY, SUMS]
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (out / name).exists() or (out / name).is_symlink():
            raise FileExistsError(out / name)
    with tempfile.TemporaryDirectory(dir=out, prefix=".triage-demo-") as temp:
        work = Path(temp)
        rows = build(work / FAT, False) + build(work / RAW, True)
        with (work / KEY).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
        with (work / SUMS).open("w", encoding="ascii") as stream:
            for name in (FAT, RAW):
                digest = hashlib.sha256((work / name).read_bytes()).hexdigest()
                print(f"{digest}  {name}", file=stream)
        if not (out / "demo_nsrl.csv").exists():
            with (work / "demo_nsrl.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(["SHA-1", "MD5", "FileName", "FileSize"])
                writer.writerow([hashlib.sha1(HELPER).hexdigest(), hashlib.md5(HELPER).hexdigest(),
                                 "known_good_helper.txt", len(HELPER)])
            names.append("demo_nsrl.csv")
        for name in names:
            with (work / name).open("rb") as src, (out / name).open("xb") as dest:
                shutil.copyfileobj(src, dest)
            (out / name).chmod(0o444)
            print(out / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("test_data"))
    generate(parser.parse_args().out)
