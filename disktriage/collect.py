"""Collect module: read-only disk image intake, partition/FS discovery, and integrity verification."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from disktriage.protect import CustodyLog

try:
    import pytsk3  # type: ignore
except ImportError:  # pragma: no cover - handled cleanly when pytsk3 is unavailable
    pytsk3 = None

FS_TYPE_NAMES = (
    "NTFS",
    "FAT12",
    "FAT16",
    "FAT32",
    "EXFAT",
    "EXT2",
    "EXT3",
    "EXT4",
    "HFS",
    "ISO9660",
)


def _require_pytsk3():
    if pytsk3 is None:
        raise ImportError(
            "pytsk3 is not installed. Run ./setup.sh on the PC server (WSL Ubuntu) "
            "or install pytsk3 / python3-pytsk3."
        )
    return pytsk3


def fs_name(ftype: int) -> str:
    """Convert a pytsk3 TSK_FS_TYPE_* constant into a human-readable filesystem name."""
    tsk = _require_pytsk3()
    for name in FS_TYPE_NAMES:
        if ftype == getattr(tsk, f"TSK_FS_TYPE_{name}", None):
            return name
    return f"unknown({ftype})"


class EvidenceContext:
    """Read-only pytsk3 wrapper exposing image handle and detected partitions/filesystems."""

    def __init__(self, image_path: str | os.PathLike[str]) -> None:
        tsk = _require_pytsk3()
        self.image_path = str(image_path)
        if not os.path.exists(self.image_path):
            raise FileNotFoundError(f"Evidence image not found: {self.image_path}")
        self.img = tsk.Img_Info(self.image_path)
        self.partitions: list[dict[str, Any]] = self._find_partitions()

    def _find_partitions(self) -> list[dict[str, Any]]:
        tsk = _require_pytsk3()
        parts: list[dict[str, Any]] = []
        try:
            vol = tsk.Volume_Info(self.img)
            bs = int(vol.info.block_size)
            for p in vol:
                if p.flags != tsk.TSK_VS_PART_FLAG_ALLOC:
                    continue
                desc = p.desc.decode(errors="replace") if isinstance(p.desc, bytes) else str(p.desc)
                parts.append(
                    {
                        "index": int(p.addr),
                        "desc": desc,
                        "start_sector": int(p.start),
                        "length_sectors": int(p.len),
                        "offset_bytes": int(p.start) * bs,
                        "length_bytes": int(p.len) * bs,
                        "sector_size": bs,
                    }
                )
        except IOError:
            # Image has no partition table (e.g., superfloppy/single filesystem at offset 0)
            parts.append(
                {
                    "index": 0,
                    "desc": "no partition table",
                    "start_sector": 0,
                    "length_sectors": None,
                    "offset_bytes": 0,
                    "length_bytes": None,
                    "sector_size": 512,
                }
            )

        for part in parts:
            try:
                fs = tsk.FS_Info(self.img, offset=part["offset_bytes"])
                part["fstype"] = fs_name(fs.info.ftype)
                part["block_size"] = int(fs.info.block_size)
            except IOError:
                part["fstype"] = None
                part["block_size"] = None
        return parts

    def open_fs(self, part: dict[str, Any] | int):
        """Open a read-only pytsk3.FS_Info for a partition dict or byte offset."""
        tsk = _require_pytsk3()
        offset = part["offset_bytes"] if isinstance(part, dict) else int(part)
        return tsk.FS_Info(self.img, offset=offset)

    def get_allocated_partitions(self) -> list[dict[str, Any]]:
        """Return partitions that contain a recognized filesystem."""
        return [p for p in self.partitions if p.get("fstype") is not None]

    def to_manifest_dict(self) -> dict[str, Any]:
        """Return JSON-serializable summary of image path and partitions."""
        return {
            "image_path": self.image_path,
            "partitions": self.partitions,
        }


def setup_case_dirs(case_dir: str | os.PathLike[str]) -> dict[str, Path]:
    """Create the standard directory layout for a forensic case."""
    root = Path(case_dir)
    dirs = {
        "root": root,
        "evidence": root / "evidence",
        "custody": root / "custody",
        "work": root / "work",
        "out": root / "out",
        "recovered": root / "out" / "recovered",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def verify_expected_hash(
    hashes: dict[str, str | int],
    expected_hash: str,
) -> dict[str, Any]:
    """Compare computed hashes against a user/instructor-provided hash."""
    cleaned = expected_hash.strip().lower()
    length_map = {32: "md5", 40: "sha1", 64: "sha256"}
    algo = length_map.get(len(cleaned))
    if algo is None:
        raise ValueError(
            f"Unsupported expected hash length ({len(cleaned)} chars). "
            "Provide a valid MD5 (32), SHA-1 (40), or SHA-256 (64) hex digest."
        )
    actual = str(hashes[algo]).lower()
    return {
        "algorithm": algo,
        "expected": cleaned,
        "actual": actual,
        "match": actual == cleaned,
    }


def _set_read_only(path: Path) -> None:
    """Apply read-only permissions (0444) to preserve evidence integrity."""
    try:
        os.chmod(path, 0o444)
    except OSError:
        pass


def intake_evidence(
    source_image: str | os.PathLike[str],
    case_dir: str | os.PathLike[str],
    custody: CustodyLog,
    expected_hash: str | None = None,
    copy_image: bool = True,
) -> tuple[Path, dict[str, str | int], dict[str, Any] | None]:
    """Stage an evidence image read-only into cases/<id>/evidence/ and log its initial hash."""
    src = Path(source_image).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source image not found: {src}")

    dirs = setup_case_dirs(case_dir)
    evidence_dir = dirs["evidence"].resolve()

    if copy_image and src.parent != evidence_dir:
        dest = evidence_dir / src.name
        if dest.exists():
            # Allow reusing existing staged file only if not overwriting read-only target blindly
            os.chmod(dest, 0o644)
        shutil.copy2(src, dest)
    else:
        dest = src

    _set_read_only(dest)
    initial_hashes = custody.hash_and_log(
        str(dest),
        action="evidence_intake",
        source_method="intake",
        source_inode="",
        original_source=str(src),
    )

    expected_check: dict[str, Any] | None = None
    if expected_hash:
        expected_check = verify_expected_hash(initial_hashes, expected_hash)
        custody.append(
            "expected_hash_check",
            str(dest),
            **expected_check,
        )
        if not expected_check["match"]:
            raise ValueError(
                f"Expected {expected_check['algorithm'].upper()} mismatch: "
                f"expected {expected_check['expected']}, got {expected_check['actual']}"
            )

    return dest, initial_hashes, expected_check


def write_manifest(
    ctx: EvidenceContext,
    initial_hashes: dict[str, str | int],
    manifest_path: str | os.PathLike[str],
    case_id: str,
    expected_check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write manifest.json containing image hashes and partition offsets (sectors & bytes)."""
    manifest = {
        "case_id": case_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "image_path": str(ctx.image_path),
        "image_size": initial_hashes["size"],
        "initial_hashes": {
            "md5": initial_hashes["md5"],
            "sha1": initial_hashes["sha1"],
            "sha256": initial_hashes["sha256"],
        },
        "expected_hash_check": expected_check,
        "partitions": ctx.partitions,
    }
    out = Path(manifest_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return manifest


def finalize_integrity(
    evidence_path: str | os.PathLike[str],
    initial_hashes: dict[str, str | int],
    custody: CustodyLog,
) -> dict[str, Any]:
    """Re-hash the evidence image after analysis and verify against the initial hash."""
    final_hashes = custody.hash_and_log(
        str(evidence_path),
        action="evidence_final",
        source_method="integrity_final",
        source_inode="",
    )
    ok = (
        final_hashes["sha256"] == initial_hashes["sha256"]
        and final_hashes["sha1"] == initial_hashes["sha1"]
        and final_hashes["md5"] == initial_hashes["md5"]
        and final_hashes["size"] == initial_hashes["size"]
    )
    status = "INTEGRITY OK" if ok else "INTEGRITY FAIL"
    result = {
        "ok": ok,
        "status": status,
        "initial_sha256": initial_hashes["sha256"],
        "final_sha256": final_hashes["sha256"],
        "initial_size": initial_hashes["size"],
        "final_size": final_hashes["size"],
    }
    custody.append("integrity_check", str(evidence_path), **result)
    return result


def _cli() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect a disk image read-only with pytsk3 or run intake."
    )
    parser.add_argument("image", help="Path to disk image (.dd, .img, .raw)")
    parser.add_argument("--case-id", default=None, help="Optional case ID to run intake")
    parser.add_argument("--cases-root", default="cases", help="Base cases directory")
    parser.add_argument("--expected-hash", default=None, help="Optional MD5/SHA1/SHA256")
    args = parser.parse_args()

    if args.case_id:
        case_dir = Path(args.cases_root) / args.case_id
        dirs = setup_case_dirs(case_dir)
        custody = CustodyLog(dirs["custody"] / "custody.jsonl", args.case_id)
        evidence_path, initial_hashes, expected_check = intake_evidence(
            args.image, case_dir, custody, expected_hash=args.expected_hash
        )
        ctx = EvidenceContext(str(evidence_path))
        manifest = write_manifest(
            ctx,
            initial_hashes,
            dirs["out"] / "manifest.json",
            args.case_id,
            expected_check=expected_check,
        )
        print(json.dumps(manifest, indent=2))
    else:
        ctx = EvidenceContext(args.image)
        print(json.dumps(ctx.to_manifest_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
