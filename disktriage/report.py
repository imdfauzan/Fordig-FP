"""Report module (Person D): NSRL known-good filtering and PDF forensic report generation.

Contract for Person D:
- Read `hashes_csv_path` (columns: path, size, md5, sha1, sha256, source_method, source_inode, ts_utc).
- Filter known-good system files using NSRL RDS (MD5/SHA-1 already precomputed in `hashes.csv`).
- Include `manifest.json`, `timeline.csv`, `verify_chain()` status, and `INTEGRITY OK/FAIL` in `out_dir/report.pdf`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from disktriage.protect import CustodyLog, verify_chain


def _load_json(path: Path | None) -> dict[str, Any]:
    """Baca file JSON. Kembalikan {} jika path None atau file tidak ada."""
    if path is None or not Path(path).exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_csv(path: Path | None) -> list[dict[str, str]]:
    """Baca CSV ber-header menjadi list of dict. Kembalikan [] jika tidak ada."""
    if path is None or not Path(path).exists():
        return []
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _load_custody(path: Path) -> dict[str, Any]:
    """Ringkas custody.jsonl untuk lampiran audit."""
    summary: dict[str, Any] = {
        "total": 0,
        "actions": Counter(),
        "first_ts_utc": None,
        "last_ts_utc": None,
        "last_line_sha256": None,
        "integrity_check": None,  # BARU: entri integrity_check terakhir (berisi final_sha256)
    }
    if not Path(path).exists():
        return summary

    last_line = None
    with open(path, "rb") as f:
        for raw_line in f:
            line = raw_line.rstrip(b"\r\n")
            if not line:
                continue
            entry = json.loads(line.decode("utf-8"))
            summary["total"] += 1
            summary["actions"][entry.get("action", "?")] += 1
            if summary["first_ts_utc"] is None:
                summary["first_ts_utc"] = entry.get("ts_utc")
            summary["last_ts_utc"] = entry.get("ts_utc")
            if entry.get("action") == "integrity_check":  # BARU
                summary["integrity_check"] = entry
            last_line = line

    if last_line is not None:
        summary["last_line_sha256"] = hashlib.sha256(last_line).hexdigest()
    return summary


def load_inputs(
    manifest_path: Path,
    custody_path: Path,
    hashes_csv_path: Path,
    timeline_csv_path: Path | None,
    out_dir: Path,
) -> dict[str, Any]:
    """Kumpulkan seluruh input dari modul A, B, C dalam satu dict."""
    out_dir = Path(out_dir)
    return {
        # Modul A (Collect + Protect)
        "manifest": _load_json(manifest_path),
        "custody": _load_custody(custody_path),
        "hashes": _load_csv(hashes_csv_path),
        # Modul B (Extract) - opsional
        "timeline": _load_csv(timeline_csv_path),
        "browser_history": _load_csv(out_dir / "browser_history.csv"),
        "recent_files": _load_csv(out_dir / "recent_files.csv"),
        "extract_summary": _load_json(out_dir / "extract_summary.json"),
        # Modul C (Detect) - opsional
        "detect_summary": _load_json(out_dir / "detect_summary.json"),
    }


RECOVERED_METHODS = {"icat", "pytsk3_deleted", "photorec", "python_carver", "unregistered_recovery"}


def load_nsrl(nsrl_path: Path | None) -> set[str]:
    """Muat hash known-good (MD5 & SHA-1) dari NSRL ke dalam set huruf kecil."""
    hashes: set[str] = set()
    if nsrl_path is None or not Path(nsrl_path).exists():
        return hashes
    p = Path(nsrl_path)

    if p.suffix.lower() in {".db", ".sqlite"}:
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            for md5, sha1 in con.execute("SELECT md5, sha1 FROM FILE"):
                for h in (md5, sha1):
                    if h:
                        hashes.add(h.strip().lower())
        finally:
            con.close()
        return hashes

    with open(p, "r", encoding="utf-8", errors="replace", newline="") as f:
        first = f.readline()
        f.seek(0)
        if "," in first:
            for row in csv.DictReader(f):
                for key in ("MD5", "SHA-1", "md5", "sha1"):
                    value = (row.get(key) or "").strip()
                    if value:
                        hashes.add(value.lower())
        else:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    hashes.add(line.lower())
    return hashes


def classify_recovered(
    hashes_rows: list[dict[str, str]],
    detect_summary: dict[str, Any],
    nsrl: set[str],
) -> dict[str, Any]:
    """Kelompokkan file pulihan per SHA-256 lalu pisahkan evidence vs known-good."""
    health_by_sha: dict[str, str] = {}
    sectors_by_sha: dict[str, list[str]] = {}
    for item in detect_summary.get("recovered_files", []):
        sha = item["sha256"].lower()
        health_by_sha.setdefault(sha, item.get("health", {}).get("status", "unknown"))
        display = (item.get("sector_info") or {}).get("display")
        if display and display not in sectors_by_sha.setdefault(sha, []):
            sectors_by_sha[sha].append(display)

    groups: dict[str, dict[str, Any]] = {}
    total_rows = 0
    for row in hashes_rows:
        method = row.get("source_method", "")
        if method not in RECOVERED_METHODS:
            continue
        total_rows += 1
        sha256 = row["sha256"].lower()

        group = groups.get(sha256)
        if group is None:
            group = {
                "name": Path(row["path"]).name,
                "sha256": sha256,
                "md5": row["md5"].lower(),
                "sha1": row["sha1"].lower(),
                "size": int(row.get("size") or 0),
                "paths": [],
                "methods": [],
                "inodes": [],
                "sector_display": " / ".join(sectors_by_sha.get(sha256, [])) or "-",
                "health": health_by_sha.get(sha256, "unknown"),
            }
            groups[sha256] = group

        group["paths"].append(row["path"])
        if method not in group["methods"]:
            group["methods"].append(method)
        inode = row.get("source_inode") or "-"
        if inode not in group["inodes"]:
            group["inodes"].append(inode)

    evidence, known_good = [], []
    for group in groups.values():
        if group["md5"] in nsrl or group["sha1"] in nsrl:
            known_good.append(group)
        else:
            evidence.append(group)

    return {
        "total_recovered": total_rows,
        "unique_sha256": len(groups),
        "nsrl_loaded": len(nsrl) > 0,
        "nsrl_size": len(nsrl),
        "evidence": evidence,
        "known_good": known_good,
    }


MAX_TIMELINE_ROWS = 50
MAX_ARTIFACT_ROWS = 25
PAGE_WIDTH = A4[0] - 30 * mm  # lebar area isi = lebar A4 - margin kiri & kanan (15 mm)

_SS = getSampleStyleSheet()
H1 = _SS["Title"]
H2 = _SS["Heading2"]
H4 = _SS["Heading4"]
BODY = _SS["BodyText"]
CELL = ParagraphStyle("Cell", parent=_SS["Normal"], fontSize=7, leading=9)
MONO = ParagraphStyle("Mono", parent=CELL, fontName="Courier", fontSize=6.5, leading=8)


def _p(text: Any, style: ParagraphStyle = CELL) -> Paragraph:
    """Teks -> Paragraph (bisa turun baris di sel). escape() wajib: nama file berisi & atau <
    akan dianggap markup oleh reportlab dan merusak PDF."""
    return Paragraph(escape("" if text is None else str(text)), style)


def _table(rows: list[list[Any]], col_widths: list[float]) -> Table:
    """Tabel standar: baris pertama header biru, baris isi belang."""
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f9")]),
    ]))
    return table


def _status(ok: bool, ok_text: str, fail_text: str) -> Paragraph:
    """Teks status hijau (OK) atau merah (FAIL)."""
    color = "#1b7f3b" if ok else "#b3261e"
    return Paragraph(f'<font color="{color}"><b>{ok_text if ok else fail_text}</b></font>', CELL)


def _section_case(data: dict[str, Any], integrity_ok: bool, chain_ok: bool) -> list:
    """Bagian 1: identitas kasus, hash bukti awal/akhir, status integritas, partisi."""
    m = data["manifest"]
    h = m.get("initial_hashes", {})
    final = data["custody"]["integrity_check"] or {}
    story: list = [Paragraph("1. Ringkasan Kasus &amp; Integritas Bukti", H2)]
    rows = [
        ["Item", "Nilai"],
        [_p("Case ID"), _p(m.get("case_id", "-"))],
        [_p("File bukti"), _p(m.get("image_path", "-"), MONO)],
        [_p("Ukuran"), _p(f'{int(m.get("image_size") or 0):,} byte')],
        [_p("MD5 awal"), _p(h.get("md5", "-"), MONO)],
        [_p("SHA-1 awal"), _p(h.get("sha1", "-"), MONO)],
        [_p("SHA-256 awal"), _p(h.get("sha256", "-"), MONO)],
        [_p("SHA-256 akhir"), _p(final.get("final_sha256", "-"), MONO)],
        [_p("Status integritas"), _status(integrity_ok, "INTEGRITY OK", "INTEGRITY FAIL")],
        [_p("Rantai custody"), _status(chain_ok, "Custody chain verified", "Custody chain BROKEN")],
    ]
    story.append(_table(rows, [40 * mm, PAGE_WIDTH - 40 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Partisi (manifest.json)", H4))
    prow: list = [["Index", "Deskripsi", "Filesystem", "Start sector", "Offset (byte)", "Block size"]]
    for part in m.get("partitions", []):
        prow.append([
            _p(f'p{part.get("index")}'), _p(part.get("desc")), _p(part.get("fstype") or "-"),
            _p(part.get("start_sector")), _p(part.get("offset_bytes")), _p(part.get("block_size")),
        ])
    if len(prow) == 1:
        prow.append([_p("-")] * 6)
    story.append(_table(prow, [15 * mm, 55 * mm, 25 * mm, 28 * mm, 30 * mm, PAGE_WIDTH - 153 * mm]))
    return story


def _section_recovery(data: dict[str, Any], findings: dict[str, Any]) -> list:
    """Bagian 2: hasil Detect setelah filter NSRL + dedup SHA-256."""
    ds = data["detect_summary"]
    if findings["nsrl_loaded"]:
        nsrl_text = f'NSRL dimuat ({findings["nsrl_size"]:,} hash known-good).'
    else:
        nsrl_text = "NSRL tidak dimuat - tidak ada file yang disaring sebagai known-good."
    summary = (
        f'Engine metadata: {ds.get("metadata_engine", "-")} | engine carving: {ds.get("carving_engine", "-")}. '
        f'Hasil sebelum deduplikasi: {findings["total_recovered"]} | SHA-256 unik: {findings["unique_sha256"]} | '
        f'known-good: {len(findings["known_good"])} | perlu diperiksa: {len(findings["evidence"])}. '
        f"{nsrl_text}"
    )
    story: list = [Paragraph("2. Hasil Pemulihan File &amp; Filter NSRL", H2), Paragraph(escape(summary), BODY)]
    ambiguous = ds.get("counts", {}).get("ambiguous")
    if ambiguous is not None:
        story.append(_p(f"Hasil ambigu sebelum deduplikasi: {ambiguous}. "
                        "Lolos pemeriksaan format tidak menjamin isi identik dengan file asli.", BODY))
    for scan in ds.get("carving_scans", []):
        if scan["carving_scope"] == "unallocated":
            scope = f'ruang bebas ({scan["allocation_method"]}), {scan["scanned_bytes"]:,} byte.'
        else:
            scope = f'seluruh partisi. {scan["reason"]}. Hasil dapat mencakup data aktif.'
        story.append(_p(f'Carving {scan["partition"]}: {scope}', BODY))
    story.append(Spacer(1, 2 * mm))

    rows: list = [["#", "Nama file", "Metode", "Inode / Sektor", "Ukuran", "SHA-256", "Keutuhan"]]
    for i, g in enumerate(findings["evidence"], 1):
        rows.append([
            _p(i), _p(g["name"]), _p(", ".join(g["methods"])),
            _p(", ".join(g["inodes"]) + " / " + g["sector_display"]),
            _p(f'{g["size"]:,}'), _p(g["sha256"], MONO), _p(g["health"]),
        ])
    if len(rows) == 1:
        rows.append([_p("-"), _p("Tidak ada barang bukti tersisa"), "", "", "", "", ""])
    story.append(_table(rows, [8 * mm, 30 * mm, 22 * mm, 32 * mm, 16 * mm, 46 * mm, PAGE_WIDTH - 154 * mm]))

    if findings["known_good"]:
        story.append(Paragraph("File known-good yang cocok dengan NSRL", H4))
        krows: list = [["Nama file", "Metode", "MD5", "SHA-1"]]
        for g in findings["known_good"]:
            krows.append([_p(g["name"]), _p(", ".join(g["methods"])), _p(g["md5"], MONO), _p(g["sha1"], MONO)])
        story.append(_table(krows, [40 * mm, 30 * mm, 50 * mm, PAGE_WIDTH - 120 * mm]))
    # The same SHA-256 can come from a deleted inode and an independent carve.
    details = [["File dan metode", "Kepastian pemulihan", "Pemeriksaan format"]]
    labels = {"supported": "Didukung metadata", "candidate": "Kandidat carving", "ambiguous": "Ambigu"}
    for item in ds.get("recovered_files", []):
        if not item.get("recovery_confidence"):
            continue
        health = item["health"]
        checks = ", ".join(health.get("checks", []))
        kind = health.get("detected_type", "").upper()
        details.append([
            _p(f'{Path(item["path"]).name} ({item["partition"]}, {item["source_method"]})'),
            _p(f'{labels.get(item["recovery_confidence"], "Belum dinilai")}. {item["recovery_reason"]}'),
            _p((f"{kind} · " if kind else "") + health["detail"] + (f" Lolos: {checks}." if checks else "")),
        ])
    if len(details) > 1:
        story.append(Paragraph("Dasar penilaian per hasil pemulihan", H4))
        story.append(_table(details, [42 * mm, 67 * mm, PAGE_WIDTH - 109 * mm]))
    return story


def _artifact_table(rows: list[dict[str, str]], cols: list[str], widths: list[float], empty_msg: str) -> list:
    """Tabel artefak generik (browser / recent files), maksimal MAX_ARTIFACT_ROWS baris."""
    if not rows:
        return [Paragraph(escape(empty_msg), BODY)]
    data: list = [cols] + [[_p(r.get(c)) for c in cols] for r in rows[:MAX_ARTIFACT_ROWS]]
    return [_table(data, widths)]


def _section_timeline(data: dict[str, Any]) -> list:
    """Bagian 3: event file terhapus dari timeline.csv + artefak browser & recent files."""
    story: list = [Paragraph("3. Timeline (UTC) &amp; Artefak Pengguna", H2)]
    counts = data["extract_summary"].get("counts", {})
    if counts:
        story.append(Paragraph(escape(
            f'Entri bodyfile: {counts.get("bodyfile_entries", 0)} | entri terhapus: {counts.get("deleted_entries", 0)} | '
            f'event timeline: {counts.get("timeline_events", 0)} | event browser: {counts.get("browser_events", 0)} | '
            f'recent files: {counts.get("recent_entries", 0)}'
        ), BODY))

    deleted = [r for r in data["timeline"] if str(r.get("deleted", "")).lower() == "true"]
    story.append(Paragraph(f"Event file terhapus ({len(deleted)} event, maks. {MAX_TIMELINE_ROWS} ditampilkan)", H4))
    trows: list = [["Waktu (UTC)", "MACB", "Partisi", "Inode", "Path", "Ukuran"]]
    for r in deleted[:MAX_TIMELINE_ROWS]:
        trows.append([
            _p(r.get("timestamp_utc")), _p(r.get("macb"), MONO), _p(r.get("partition")),
            _p(r.get("inode")), _p(r.get("path")), _p(r.get("size")),
        ])
    if len(trows) == 1:
        trows.append([_p("-"), "", "", "", _p("Tidak ada event file terhapus"), ""])
    story.append(_table(trows, [38 * mm, 14 * mm, 14 * mm, 14 * mm, PAGE_WIDTH - 98 * mm, 18 * mm]))

    bh = data["browser_history"]
    story.append(Paragraph(f"Riwayat browser ({len(bh)} entri)", H4))
    story += _artifact_table(
        bh, ["timestamp_utc", "browser", "event", "url", "title"],
        [38 * mm, 18 * mm, 18 * mm, PAGE_WIDTH - 114 * mm, 40 * mm],
        "Tidak ada riwayat browser ditemukan.",
    )

    rf = data["recent_files"]
    story.append(Paragraph(f"Recent files ({len(rf)} entri)", H4))
    story += _artifact_table(
        rf, ["timestamp_utc", "source", "target_path", "partition", "deleted"],
        [38 * mm, 22 * mm, PAGE_WIDTH - 92 * mm, 16 * mm, 16 * mm],
        "Tidak ada recent files ditemukan.",
    )
    return story


def _section_custody(data: dict[str, Any]) -> list:
    """Bagian 4: ringkasan audit custody.jsonl."""
    c = data["custody"]
    story: list = [
        Paragraph("4. Lampiran Audit Chain of Custody", H2),
        Paragraph(escape(
            f'Total entri: {c["total"]} | entri pertama: {c["first_ts_utc"]} | entri terakhir: {c["last_ts_utc"]}'
        ), BODY),
        Paragraph(escape(f'SHA-256 baris terakhir (ujung rantai saat laporan dibuat): {c["last_line_sha256"]}'), MONO),
        Spacer(1, 2 * mm),
    ]
    rows: list = [["Action", "Jumlah"]] + [[_p(a), _p(n)] for a, n in sorted(c["actions"].items())]
    story.append(_table(rows, [60 * mm, 25 * mm]))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        "Catatan: report.pdf dicatat ke custody.jsonl (action <b>report_generated</b>) setelah file ini "
        "selesai dibuat, sehingga hash report.pdf tidak dapat tercantum di dalam PDF ini sendiri.", BODY))
    return story


def _footer(canvas, doc) -> None:
    """Footer tiap halaman: nama tool + nomor halaman."""
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.drawString(15 * mm, 8 * mm, "disktriage - Kelompok 4 Forensik Digital")
    canvas.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Halaman {doc.page}")
    canvas.restoreState()


def build_report_pdf(
    pdf_path: Path,
    data: dict[str, Any],
    findings: dict[str, Any],
    integrity_ok: bool,
    chain_ok: bool,
    generated_at: str,
) -> Path:
    """Susun seluruh bagian laporan lalu tulis ke pdf_path."""
    case_id = data["manifest"].get("case_id", "-")
    doc = SimpleDocTemplate(
        str(pdf_path), pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"Forensic Report {case_id}", author="disktriage",
    )
    story: list = [
        Paragraph("Laporan Forensik Digital - Disk Image Triage &amp; Recovery", H1),
        Paragraph(escape(f"Case ID: {case_id} | Dibuat (UTC): {generated_at}"), BODY),
        Spacer(1, 4 * mm),
    ]
    story += _section_case(data, integrity_ok, chain_ok)
    story += _section_recovery(data, findings)
    story += _section_timeline(data)
    story += _section_custody(data)
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return pdf_path


def run_report(
    manifest_path: Path,
    custody_path: Path,
    hashes_csv_path: Path,
    timeline_csv_path: Path | None,
    out_dir: Path,
    integrity_ok: bool,
    chain_ok: bool,
    nsrl_path: Path | None = None,
) -> dict[str, Any]:
    """Generate out_dir/report.pdf dan catat hash-nya ke custody.jsonl."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = load_inputs(manifest_path, custody_path, hashes_csv_path, timeline_csv_path, out_dir)

    # Step 2: NSRL dari parameter, atau environment variable DISKTRIAGE_NSRL.
    if nsrl_path is None and os.environ.get("DISKTRIAGE_NSRL"):
        nsrl_path = Path(os.environ["DISKTRIAGE_NSRL"])
    nsrl = load_nsrl(nsrl_path)
    findings = classify_recovered(data["hashes"], data["detect_summary"], nsrl)

    # Step 3: tulis PDF (semua waktu UTC).
    generated_at = datetime.now(timezone.utc).isoformat()
    pdf_path = build_report_pdf(out_dir / "report.pdf", data, findings, integrity_ok, chain_ok, generated_at)

    # Step 4: wajib hash & custody logging untuk setiap output.
    case_id = data["manifest"].get("case_id") or out_dir.parent.name
    custody = CustodyLog(custody_path, case_id=case_id)
    pdf_hashes = custody.hash_and_log(
        pdf_path,
        action="report_generated",
        source_method="report",
        nsrl_loaded=findings["nsrl_loaded"],
        evidence_count=len(findings["evidence"]),
        known_good_count=len(findings["known_good"]),
    )

    return {
        "status": "ok",
        "report_pdf": pdf_path,
        "integrity_ok": integrity_ok,
        "chain_ok": chain_ok,
        "sha256": pdf_hashes["sha256"],
        "counts": {
            "total_recovered": findings["total_recovered"],
            "unique_sha256": findings["unique_sha256"],
            "known_good": len(findings["known_good"]),
            "evidence": len(findings["evidence"]),
            "nsrl_hashes_loaded": findings["nsrl_size"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate report.pdf untuk case yang sudah diproses run_all.py")
    parser.add_argument("--case-dir", required=True, help="Folder case, mis. cases/case01")
    parser.add_argument("--nsrl", default=None, help="NSRL RDS (.db / .csv / .txt), opsional")
    args = parser.parse_args(argv)

    case_dir = Path(args.case_dir)
    out_dir = case_dir / "out"
    custody_path = case_dir / "custody" / "custody.jsonl"

    chain = verify_chain(custody_path)
    # Status integritas diambil dari entri integrity_check terakhir yang ditulis finalize_integrity().
    integrity_entry = _load_custody(custody_path)["integrity_check"] or {}

    res = run_report(
        manifest_path=out_dir / "manifest.json",
        custody_path=custody_path,
        hashes_csv_path=out_dir / "hashes.csv",
        timeline_csv_path=out_dir / "timeline.csv",
        out_dir=out_dir,
        integrity_ok=bool(integrity_entry.get("ok", False)),
        chain_ok=chain.valid,
        nsrl_path=Path(args.nsrl) if args.nsrl else None,
    )
    print(f"Report      : {res['report_pdf']}")
    print(f"SHA-256     : {res['sha256']}")
    print(f"Counts      : {res['counts']}")
    print(f"Integrity   : {'INTEGRITY OK' if res['integrity_ok'] else 'INTEGRITY FAIL'}")
    print(f"Custody     : {chain.message}")
    return 0 if res["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
