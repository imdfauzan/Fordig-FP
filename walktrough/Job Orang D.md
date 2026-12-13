# Job Orang D — Report (`disktriage/report.py`)

**Penanggung Jawab:** Rafika Az Zahra Kusumastuti (`5027231050`)

Peran D adalah modul **5. Report** pada diagram arsitektur Project 8: membaca seluruh output modul A, B, dan C di `cases/<case_id>/`, menyaring file hasil pemulihan yang termasuk *known-good* menggunakan **NSRL RDS**, menggabungkan file duplikat berdasarkan SHA-256, lalu menyusun `out/report.pdf` yang setiap temuannya disertai bukti (hash, inode, metode, waktu UTC). `report.pdf` sendiri di-hash dan dicatat ke `custody.jsonl`.

---

## Kontrak Modul

```python
run_report(manifest_path, custody_path, hashes_csv_path, timeline_csv_path,
           out_dir, integrity_ok, chain_ok, nsrl_path=None) -> dict
# return: {
#     "status": "ok",
#     "report_pdf": Path,            # out_dir / "report.pdf"
#     "integrity_ok": bool,
#     "chain_ok": bool,
#     "sha256": str,                 # SHA-256 report.pdf (juga tercatat di custody)
#     "counts": {"total_recovered", "unique_sha256", "known_good", "evidence", "nsrl_hashes_loaded"},
# }
```

7 parameter pertama sama persis dengan pemanggilan `run_all.py` tahap `[6/6]`. `nsrl_path` adalah parameter opsional tambahan (default `None`), sehingga `run_all.py` tidak perlu diubah.

---

## Alur Kerja 4 Langkah

| Langkah | Fungsi | Cara Kerja | Output |
| :--- | :--- | :--- | :--- |
| **1. Load Input** | `_load_json`, `_load_csv`, `_load_custody`, `load_inputs` | Membaca `manifest.json`, `custody.jsonl`, `hashes.csv`, `timeline.csv`, `browser_history.csv`, `recent_files.csv`, `extract_summary.json`, `detect_summary.json`. File opsional yang tidak ada → `{}` / `[]` (tidak crash saat `--skip-extract` / `--skip-detect`). `custody.jsonl` dibaca biner agar SHA-256 baris terakhir sama dengan cara `CustodyLog._last_hash()`. | dict `data` di memori |
| **2. Filter NSRL + Dedup** | `load_nsrl`, `classify_recovered` | Hanya baris `hashes.csv` dengan `source_method` ∈ `{icat, pytsk3_deleted, photorec, python_carver, unregistered_recovery}` yang diproses. Baris dikelompokkan per **SHA-256** (file sama dari `icat` + `photorec` jadi 1 temuan). MD5/SHA-1 dicocokkan dengan NSRL setelah dinormalisasi `.lower()`. | `evidence` vs `known_good` |
| **3. Susun PDF** | `build_report_pdf` + `_section_*` | `reportlab` menyusun 4 bagian (lihat di bawah). Semua teks dari data bukti di-`escape()` agar karakter `&`/`<` tidak merusak PDF. | `out/report.pdf` |
| **4. Custody** | `CustodyLog.hash_and_log` | Setelah PDF selesai, hash MD5/SHA-1/SHA-256 dicatat dengan `action="report_generated"`, `source_method="report"`. | entri baru di `custody.jsonl` |

### Isi `report.pdf`
1. **Ringkasan Kasus & Integritas** — `case_id`, path & ukuran bukti, MD5/SHA-1/SHA-256 awal, SHA-256 akhir (dari entri `integrity_check`), status **INTEGRITY OK/FAIL** dan **Custody chain verified/BROKEN** (hijau/merah), tabel partisi.
2. **Hasil Pemulihan & Filter NSRL** — engine Detect, total file pulihan, SHA-256 unik, jumlah *known-good* dibuang, tabel barang bukti (nama, metode, inode, ukuran, SHA-256, status keutuhan), tabel *known-good*.
3. **Timeline (UTC) & Artefak** — statistik Extract, event `deleted=True` dari `timeline.csv` (maks. 50), riwayat browser & recent files (maks. 25).
4. **Lampiran Audit Custody** — total entri, waktu pertama/terakhir, SHA-256 baris terakhir (ujung rantai), jumlah entri per `action`.

---

## NSRL

| Format | Contoh | Cara Dibaca |
| :--- | :--- | :--- |
| RDS v3 SQLite (`.db` / `.sqlite`) | `RDS_2024.12.1_modern_minimal.db` | `SELECT md5, sha1 FROM FILE`, dibuka **read-only** (`mode=ro`) |
| CSV ber-header | `NSRLFile.txt` (legacy) | kolom `MD5` / `SHA-1` |
| Teks 1 hash per baris | `known_good.txt` | baris `#` diabaikan |

Sumber path NSRL: argumen `nsrl_path` / `--nsrl`, atau environment variable `DISKTRIAGE_NSRL`. Jika tidak ada, laporan menulis **"NSRL tidak dimuat"** dan tidak ada file yang dibuang (lebih aman daripada salah membuang bukti).

---

## Keputusan Desain

- **Hanya baris recovery yang disaring NSRL** — baris `intake`, `fls`, `mactime`, `*_summary` adalah bukti asli / output tool, bukan file pengguna.
- **Normalisasi `.lower()`** — NSRL menyimpan hash UPPERCASE, `hashes.csv` lowercase.
- **Dedup SHA-256** — `deleted_doc.pdf` ditemukan oleh `icat` (inode 15) **dan** `photorec`; ditampilkan sekali dengan metode `icat, photorec`. Dua metode independen menemukan file identik memperkuat temuan.
- **Hash `report.pdf` tidak dicetak di dalam PDF** — menulis hash ke dalam file akan mengubah isi file sehingga hash-nya berubah. Hash disimpan di `custody.jsonl` dan dicetak ke terminal.
- **Custody dicatat setelah `verify_chain` di tahap [5/6]** — `CustodyLog` menyambung `prev` dari baris terakhir, sehingga rantai tetap valid (dibuktikan oleh test).

---

## Cara Menjalankan

```bash
# Bagian dari pipeline penuh (tahap [6/6])
python run_all.py --case-id case01 --image test_data/test_fat32.img
DISKTRIAGE_NSRL=/path/ke/RDS.db python run_all.py --case-id case01 --image <image>

# Buat ulang report untuk case yang sudah ada (tanpa mengulang pipeline)
python -m disktriage.report --case-dir cases/case01
python -m disktriage.report --case-dir cases/case01 --nsrl /path/ke/known_good.txt
```

## Pengujian (`tests/test_report.py`)

| Test | Yang Dibuktikan |
| :--- | :--- |
| `test_report_pdf_created_and_logged_in_custody` | PDF valid (`%PDF`), SHA-256 tercatat di custody, `verify_chain` tetap valid |
| `test_nsrl_filter_is_case_insensitive` | NSRL UPPERCASE cocok dengan hash lowercase; via parameter & env var |
| `test_missing_optional_inputs_do_not_crash` | Report tetap dibuat tanpa timeline/detect/extract/hashes |
| `test_classify_dedups_by_sha256_and_ignores_non_recovery_rows` | Dedup `icat` + `photorec`; baris `intake` diabaikan |
| `test_load_nsrl_from_rds_sqlite` | Format NSRL RDS v3 SQLite terbaca |