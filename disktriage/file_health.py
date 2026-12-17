"""Bounded, read-only format checks, independent of filesystem recovery confidence."""

from __future__ import annotations

import codecs
import re
import struct
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

MAX_BYTES = 64 << 20
MAX_PIXELS = 24_000_000
MAX_ENTRIES = 1024
PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"


class Limit(Exception):
    """An unsupported feature or resource limit is not evidence of corruption."""


def _text(path, checks):
    decoder = codecs.getincrementaldecoder("utf-8")()
    with path.open("rb") as stream:
        while chunk := stream.read(65536):
            text = decoder.decode(chunk)
            if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text):
                raise ValueError("Ditemukan byte kontrol yang tidak lazim dalam teks.")
        decoder.decode(b"", final=True)
    checks.extend(["UTF-8", "karakter kontrol"])


def _png(stream, checks):
    stream.seek(8)
    count = 0
    while header := stream.read(8):
        length, kind = struct.unpack(">I4s", header)
        if not count and kind != b"IHDR":
            raise ValueError("PNG tidak diawali IHDR.")
        count += 1
        if count > 65536 or length > MAX_BYTES:
            raise Limit("Jumlah atau ukuran chunk PNG melampaui batas.")
        crc = zlib.crc32(kind)
        while length:
            data = stream.read(min(length, 65536))
            if not data:
                raise ValueError("Chunk PNG terpotong.")
            crc = zlib.crc32(data, crc)
            length -= len(data)
        if stream.read(4) != struct.pack(">I", crc):
            raise ValueError("CRC chunk PNG tidak cocok.")
        if kind == b"IEND":
            if header[:4] != bytes(4):
                raise ValueError("Ukuran IEND tidak valid.")
            checks.extend(["IHDR", "CRC setiap chunk", "IEND"])
            return
    raise ValueError("Penanda akhir IEND tidak ditemukan.")


def _image(path, kind, checks):
    with path.open("rb") as stream:
        if kind == "png":
            _png(stream, checks)
        else:
            stream.seek(max(0, path.stat().st_size - 4096))
            if not stream.read().rstrip(b"\0").endswith(b"\xff\xd9"):
                raise ValueError("Penanda akhir JPEG (FF D9) tidak ditemukan.")
            checks.append("EOI")
    with Image.open(path, formats=[kind.upper()]) as image:
        if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
            raise Limit("Gambar terlalu besar atau memiliki banyak bingkai.")
        image.load()
    checks.append("marker dan dekode piksel" if kind == "jpeg" else "dekode piksel")


def _pdf(path, head, tail, checks):
    if not re.match(rb"%PDF-\d\.\d", head):
        raise ValueError("Versi PDF tidak terbaca.")
    match = re.search(rb"startxref\s+(\d{1,16})\s+%%EOF[\x00\s]*\Z", tail)
    if not match:
        raise ValueError("Penutup startxref dan %%EOF tidak lengkap.")
    checks.extend(["startxref", "%%EOF"])
    offset = int(match[1])
    with path.open("rb") as stream:
        stream.seek(offset)
        target = stream.read(4096)
    table = re.match(rb"xref\s+\d+\s+\d+", target)
    xref_stream = re.match(rb"\d+\s+\d+\s+obj\b", target) and re.search(rb"/Type\s*/XRef\b", target)
    if not (table or xref_stream):
        raise ValueError("Offset startxref tidak menunjuk tabel atau stream XRef.")
    checks.append("offset XRef")


def _archive(path, kind, tail, checks):
    # Bound the directory before ZipFile allocates one object for every member.
    pos = tail.rfind(b"PK\x05\x06")
    if pos < 0 or len(tail) - pos < 22:
        raise ValueError("Penutup arsip ZIP tidak lengkap.")
    entries, directory_size = struct.unpack_from("<HI", tail, pos + 10)
    if entries > MAX_ENTRIES or directory_size > 2 << 20 or b"PK\x06\x07" in tail[max(0, pos-20):pos]:
        raise Limit("ZIP64 atau direktori arsip melampaui batas.")
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        if len(files) > MAX_ENTRIES or sum(f.file_size for f in files) > MAX_BYTES:
            raise Limit("Arsip melebihi batas 1.024 entri atau 64 MiB setelah dekompresi.")
        if any(f.flag_bits & 1 or f.compress_type not in (0, 8) for f in files):
            raise Limit("Enkripsi atau metode kompresi tidak didukung.")
        names = set(archive.namelist())
        if len(names) != len(files):
            raise Limit("Nama entri arsip tidak unik.")
        if archive.testzip() is not None:
            raise ValueError("CRC salah satu entri ZIP tidak cocok.")
        checks.extend(["direktori ZIP", "CRC seluruh entri"])
        if kind == "docx" or "word/document.xml" in names:
            for name, tag in (("[Content_Types].xml", "Types"), ("word/document.xml", "document")):
                if name not in names:
                    raise ValueError(f"DOCX kehilangan {name}.")
                if archive.getinfo(name).file_size > 4 << 20:
                    raise Limit("XML DOCX melampaui batas 4 MiB.")
                xml = archive.read(name)
                if b"<!DOCTYPE" in xml.replace(b"\x00", b"").upper():
                    raise Limit("XML dengan DTD tidak diproses.")
                root = ET.fromstring(xml)
                if root.tag.split("}")[-1] != tag:
                    raise ValueError(f"Struktur {name} salah.")
                checks.append(name)
            return "docx"
    return kind


def inspect_file_health(path: Path) -> dict:
    size = path.stat().st_size
    checks = []
    kind = path.suffix.lower().lstrip(".") or "binary"

    def result(status, reason):
        return dict(status=status, detected_type=kind, checks=checks, detail=reason)

    if not size:
        return result("empty", "File berukuran nol byte.")
    with path.open("rb") as stream:
        head = stream.read(16)
        stream.seek(max(0, size - 65557))
        tail = stream.read()
    signatures = {"jpeg": JPEG, "png": PNG, "pdf": b"%PDF-", "gif": b"GIF8",
                  "zip": b"PK\x03\x04", "docx": b"PK\x03\x04"}
    kind = {"jpg": "jpeg", "xlsx": "zip", "pptx": "zip"}.get(kind, kind)
    if kind not in signatures:
        kind = next((k for k, magic in signatures.items() if head.startswith(magic)), kind)
    if kind in signatures:
        if not head.startswith(signatures[kind]):
            magic = signatures[kind].hex(" ").upper()
            return result("header_mismatch_or_corrupted", f"Header {kind.upper()} tidak cocok dengan {magic}.")
        checks.append("signature")
    try:
        if kind in ("jpg", "jpeg", "png", "zip", "docx") and size > MAX_BYTES:
            raise Limit("File melebihi batas pemeriksaan 64 MiB.")
        if kind in ("jpeg", "png"):
            _image(path, kind, checks)
        elif kind == "pdf":
            _pdf(path, head, tail, checks)
        elif kind in ("zip", "docx"):
            kind = _archive(path, kind, tail, checks)
        elif kind == "gif":
            if not head.startswith((b"GIF87a", b"GIF89a")) or not tail.rstrip(b"\0").endswith(b";"):
                raise ValueError("Versi atau penutup GIF tidak valid.")
            checks.append("trailer GIF")
        elif kind in ("txt", "csv", "json", "xml", "md", "log"):
            kind = "text"
            _text(path, checks)
        else:
            raise Limit("Format belum memiliki pemeriksa struktur.")
    except (Limit, Image.DecompressionBombError, NotImplementedError, LookupError) as exc:
        return result("unverified_binary", str(exc))
    except UnicodeDecodeError:
        return result("truncated_or_corrupted", "Teks tidak valid sebagai UTF-8. Periksa juga kemungkinan encoding lain.")
    except ValueError as exc:
        return result("truncated_or_corrupted", str(exc))
    except (OSError, SyntaxError, EOFError, struct.error, zipfile.BadZipFile, zlib.error, RuntimeError, OverflowError):
        return result("truncated_or_corrupted", "Struktur file terpotong atau gagal didekode.")
    return result("intact", "Lolos pemeriksaan struktur. Keaslian isi memerlukan hash pembanding.")
