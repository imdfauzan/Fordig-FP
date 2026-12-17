"""Read-only allocation maps. All ranges are absolute, half-open byte intervals."""

from __future__ import annotations

import shutil
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass
class ScanRegion:
    part: dict
    start: int
    end: int
    ranges: list[tuple[int, int]]
    method: str
    reason: str = ""
    cluster_size: int = 0

    @property
    def verified(self):
        return self.method != "fallback"

    @property
    def scope(self):
        return "unallocated" if self.verified else "whole_partition_fallback"

    def contains(self, offset: int, size: int) -> bool:
        index = bisect_right(self.ranges, (offset, self.end)) - 1
        return size > 0 and index >= 0 and offset + size <= self.ranges[index][1]

    def write_view(self, img, path: Path):
        # Sparse holes preserve offsets. Never concatenate non-adjacent free blocks.
        with path.open("xb") as out:
            out.truncate(self.end)
            for start, end in self.ranges:
                out.seek(start)
                while start < end:
                    size = min(1 << 20, end - start)
                    data = img.read(start, size)
                    if len(data) != size:
                        raise OSError("Pembacaan image tidak lengkap")
                    if data.count(0) == size:
                        out.seek(size, 1)
                    else:
                        out.write(data)
                    start += size


def _intervals(indices, base, stride, end):
    ranges = []
    for i in indices:
        offset = base + i * stride
        if offset < base or offset + stride > end or (ranges and offset < ranges[-1][1]):
            raise ValueError("Posisi blok di luar batas atau tidak berurutan")
        if ranges and offset == ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], offset + stride)
        else:
            ranges.append((offset, offset + stride))
    return ranges


def _fat(img, start, end, bits):
    if end - start < 512:
        raise ValueError("Sektor boot FAT terpotong")
    boot = img.read(start, 512)
    if len(boot) != 512:
        raise ValueError("Sektor boot FAT tidak lengkap")

    def num(pos, size=2):
        return int.from_bytes(boot[pos:pos + size], "little")

    bps, spc, reserved, copies = num(11), boot[13], num(14), boot[16]
    total, fat_sectors = num(19) or num(32, 4), num(22) or num(36, 4)
    if (bps not in (512, 1024, 2048, 4096) or spc not in (1, 2, 4, 8, 16, 32, 64, 128)
            or not reserved or copies not in (1, 2) or start + total * bps - end >= spc * bps):
        raise ValueError("Geometri FAT tidak valid")
    first = reserved + copies * fat_sectors + (num(17) * 32 + bps - 1) // bps
    # Some volumes omit a trailing sector outside the last full cluster.
    count = (total - first) // spc
    if start + (first + count * spc) * bps > end:
        raise ValueError("Cluster FAT terakhir tidak lengkap")
    size = (bits * (count + 2) + 7) // 8
    if count <= 0 or size > fat_sectors * bps or size > 64 << 20:
        raise ValueError("Ukuran tabel FAT tidak valid atau melebihi batas baca")

    def table(i):
        data = img.read(start + (reserved + i * fat_sectors) * bps, size)
        if len(data) != size or data[0] != boot[21] or data[1] != 255:
            raise ValueError("Tabel FAT rusak")
        return data

    active = num(40) & 15 if bits == 32 and num(40) & 128 else 0
    if active >= copies:
        raise ValueError("Indeks FAT aktif tidak valid")
    fat = table(active)
    if copies == 2 and not (bits == 32 and num(40) & 128) and fat != table(1):
        raise ValueError("Kedua salinan FAT berbeda")

    def free(cluster):
        i = cluster * bits // 8
        if bits == 12:
            return (int.from_bytes(fat[i:i+2], "little") >> (4 if cluster % 2 else 0)) & 0xfff == 0
        if bits == 16:
            return fat[i:i+2] == b"\0\0"
        return int.from_bytes(fat[i:i+4], "little") & 0x0fffffff == 0

    stride = bps * spc
    indices = (i for i in range(count) if free(i + 2))
    return _intervals(indices, start + first * bps, stride, end), stride


def _ntfs(fs, start, end):
    count, stride = int(fs.info.block_count), int(fs.info.block_size)
    size = (count + 7) // 8
    if not 0 < size <= 64 << 20 or stride <= 0 or count * stride > end - start:
        raise ValueError("Geometri NTFS tidak valid")
    bitmap = fs.open_meta(inode=6)  # NTFS $Bitmap
    if int(bitmap.info.meta.size) < size:
        raise ValueError("$Bitmap terlalu pendek")
    data = bitmap.read_random(0, size)
    if len(data) != size or not data[0] & 1:
        raise ValueError("$Bitmap tidak valid")
    indices = (i for i in range(count) if not data[i // 8] & (1 << (i % 8)))
    return _intervals(indices, start, stride, end)


def _blkls(ctx, part, end, run_tool, custody, work):
    tool = shutil.which("blkls")
    if not tool:
        raise ValueError("blkls tidak tersedia untuk filesystem ini")
    cmd = [tool, "-A", "-l", "-b", str(part["sector_size"]), "-o", str(part["start_sector"]), ctx.image_path]
    with TemporaryDirectory(dir=work, prefix="blkls_") as tmp:
        listing = Path(tmp) / "blocks.txt"
        ok, _ = run_tool(cmd, custody, ctx.image_path, stdout_path=listing, binary_stdout=True)
        if not ok:
            raise ValueError("blkls gagal membaca alokasi")
        with listing.open("rb") as rows:
            if not any(line.strip() == b"addr|alloc" for line in rows):
                raise ValueError("Format daftar blok tidak dikenali")
            def indices():
                for row in rows:
                    addr, _, flag = row.strip().partition(b"|")
                    if flag != b"f" or not addr.isdigit():
                        raise ValueError("Status blok tidak valid")
                    yield int(addr)
            return _intervals(indices(), part["offset_bytes"], part["block_size"], end)


def scan_regions(ctx, run_tool, custody, work):
    """Keep fallback partition-local even when other filesystems are readable."""
    size = ctx.img.get_size()
    parts = ctx.partitions or [{"index": 0, "offset_bytes": 0}]
    regions = []
    for part in parts:
        start = part["offset_bytes"]
        length = part.get("length_bytes")
        end = start + length if length is not None else size
        if not 0 <= start < end <= size:
            custody.append("detect_region_invalid", ctx.image_path, start=start, end=end)
            continue
        fs = part.get("fstype")
        try:
            cluster = 0
            if fs in ("FAT12", "FAT16", "FAT32"):
                method = "fat"
                ranges, cluster = _fat(ctx.img, start, end, int(fs[3:]))
            elif fs == "NTFS":
                method = "ntfs_bitmap"
                ranges = _ntfs(ctx.open_fs(part), start, end)
            elif fs:
                method = "blkls"
                ranges = _blkls(ctx, part, end, run_tool, custody, work)
            else:
                raise ValueError("Filesystem tidak dikenali")
            regions.append(ScanRegion(part, start, end, ranges, method, cluster_size=cluster))
        except (OSError, ValueError, RuntimeError, OverflowError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "Peta alokasi tidak terbaca"
            regions.append(ScanRegion(part, start, end, [(start, end)], "fallback", reason))
    return regions
