# Final Project - Forensik Digital

## Topik
> **8. Disk Image Triage and Recovery**

**Tujuan Utama:** Menemukan dan memulihkan barang bukti dari sebuah *disk image*, termasuk file-file yang telah dihapus oleh pengguna, tanpa mengubah 1 byte pun barang bukti asli.

## Anggota Kelompok 4

| Nama | NRP | Job | Status Modul |
| :--- | :--- | :--- | :---: |
| Imam Mahmud Dalil Fauzan | 5027241100 | Collect + Protect (`collect.py`, `protect.py`, `run_all.py`) | Selesai |
| Ivan Syarifuddin | 5027241045 | Extract (`extract.py`) | Selesai |
| M. Hikari Reiziq Rakhmadinta | 5027241079 | Detect (`detect.py`) | Selesai (teruji rootless; siap re-test CLI asli pasca-`setup`) |
| Rafika Az Zahra Kusumastuti | 5027231050 | Reporting (`report.py`) | Selesai (NSRL filter + `report.pdf`, 5/5 test lulus) |

---

## Struktur Direktori

```text
Fordig-FP/
├── disktriage/
│   ├── __init__.py
│   ├── protect.py                  # [A] Hashing (MD5/SHA-1/SHA-256), CustodyLog (hash-chained), export hashes.csv
│   ├── collect.py                  # [A] Evidence intake (read-only), EvidenceContext (pytsk3), manifest.json, integrity check
│   ├── extract.py                  # [B] Bodyfile (fls) + mactime, super-timeline, riwayat browser, recent files (.lnk/.xbel)
│   ├── detect.py                   # [C] Recovery deleted files (fls -d / icat) & carving (PhotoRec) + validasi keutuhan read-only
│   └── report.py                   # [D] Filter NSRL & pembuatan report.pdf
├── scripts/
│   ├── create_test_images.sh       # Pembuat 4 test image sintetik (FAT32, NTFS, ext4, MBR+FAT32) + answer_key.csv
│   ├── generate_handoff_samples.py # Generator contoh manifest.json, custody.jsonl, hashes.csv untuk tim
│   ├── setup_fedora.sh             # Setup environment alternatif untuk Fedora Linux (dnf)
│   └── benchmark_detect.py         # Benchmark akurasi Detect (teammate / unseen-hard / dftt11)
├── docs/
│   ├── PRD.md                      # Product Requirements Document Modul Detect
│   ├── MEMORY.md                   # Catatan teknis perilaku filesystem (FAT32/NTFS/ext4), PhotoRec, & audit tim
│   └── HISTORY.md                  # Log perkembangan & hasil pengujian
├── examples/
│   └── handoff_sample/             # Contoh output A untuk acuan B, C, D
├── tests/
│   ├── test_protect.py
│   ├── test_collect.py
│   ├── test_extract.py             # Image FAT32 sintetik via mtools (tanpa root)
│   ├── test_detect.py              # Unit & integration test Detect (rootless FAT32, raw carving, mock CLI, run_all)
│   └── test_report.py              # Unit & integration test Report (PDF, NSRL, dedup, custody)
├── cases/
│   └── <case_id>/
│       ├── evidence/               # Disk image bukti read-only (0444)
│       ├── custody/
│       │   └── custody.jsonl       # Log append-only berantai hash SHA-256
│       ├── work/                   # File sementara (bodyfile, carve temp, dll.)
│       └── out/                    # manifest.json, timeline.csv, timeline_mactime.csv, browser_history.csv,
│                                   # recent_files.csv, extract_summary.json, detect_summary.json,
│                                   # artifacts/, recovered/icat/, recovered/photorec/, hashes.csv, report.pdf
├── walktrough/
│   ├── Job Orang A.md              # Detail pengerjaan Orang A (Collect + Protect)
│   ├── Walktrough Orang A.md       # Walkthrough & log terminal Orang A
│   ├── Job Orang B.md              # Detail pengerjaan Orang B (Extract)
│   ├── Walkthrough Orang B.md      # Walkthrough & log terminal Orang B
│   ├── Job Orang C.md              # Detail pengerjaan Orang C (Detect)
│   ├── Walkthrough Orang C.md      # Walkthrough, log terminal & screenshot Orang C
│   ├── Job Orang D.md              # Detail pengerjaan Orang D (Report)
│   ├── Walkthrough Orang D.md      # Walkthrough & log terminal Orang D
│   ├── Panduan Menjalankan Repo.md # Panduan praktis menjalankan seluruh repo (Ubuntu/WSL & Fedora)
│   └── screenshots/
│       └── detect_verification_terminal.png
├── run_all.py                      # Pipeline runner utama (6 tahap)
├── setup.sh                        # Setup environment di PC Server (WSL Ubuntu)
├── requirements.txt                # Dependensi Python
├── Final-Project-Brief.md          # Brief Project
└── README.md
```

---

## Aturan Antar Modul (Untuk A, B, C, D)

### Aturan Umum
1. **Read-Only Evidence**: Tidak ada modul yang boleh membuka atau me-*mount* image bukti dalam mode *read-write*, dan tidak ada modul yang boleh mengubah byte file hasil pemulihan di `out/recovered/`.
2. **Standar Waktu UTC**: Semua timestamp wajib dalam zona waktu **UTC** (ISO-8601).
3. **Wajib Hashing & Custody Logging**: Setiap file output yang dihasilkan modul mana pun (mis. `timeline.csv`, file hasil recovery/carving, laporan) **wajib** didaftarkan melalui:
   ```python
   custody.hash_and_log(file_path, action="...", source_method="...", source_inode="...")
   ```
4. **Offset Sektor vs Byte**:
   - `pytsk3.FS_Info(img, offset=...)` menggunakan **byte** (`part["offset_bytes"]`).
   - Sleuth Kit CLI (`fls -o <sektor>`, `fsstat -o <sektor>`, `icat -o <sektor>`, `mmls -o <sektor>`) menggunakan **sektor** (`part["start_sector"]`).
   - Keduanya sudah disimpan di setiap entri partisi pada `ctx.partitions` dan `manifest.json`.
5. Buat 2 file yang menjelaskan pengerjaan kalian di folder `walktrough/` (`Job Orang X.md` dan `Walkthrough Orang X.md`).

---

## Antarmuka Tiap Modul

### Modul 1: Collect (`disktriage/collect.py`) — Orang A
- `EvidenceContext(image_path)`:
  - `ctx.image_path`: path string ke image bukti.
  - `ctx.img`: objek `pytsk3.Img_Info` (*read-only*).
  - `ctx.partitions`: list dict berisi `index`, `desc`, `start_sector`, `offset_bytes`, `length_sectors`, `fstype`, `block_size`.
  - `ctx.open_fs(part)`: mengembalikan `pytsk3.FS_Info` untuk partisi tersebut.
  - `ctx.get_allocated_partitions()`: partisi yang memiliki `fstype` valid.
- `intake_evidence(source_image, case_dir, custody, expected_hash=None, copy_image=True)`: menyalin image bukti ke `cases/<id>/evidence/`, mengatur permission *read-only* (`0444`), dan mencatat hash awal.
- `write_manifest(ctx, initial_hashes, manifest_path, case_id, expected_check=None)`: menulis `manifest.json`.
- `finalize_integrity(evidence_path, initial_hashes, custody)`: menghitung hash akhir setelah pipeline selesai dan membandingkan dengan hash awal (`INTEGRITY OK` / `INTEGRITY FAIL`).

### Modul 2: Protect (`disktriage/protect.py`) — Orang A
- `hash_file(path, chunk=1 << 20)`: menghitung MD5, SHA-1, SHA-256, dan ukuran byte dalam 1 kali baca.
- `CustodyLog(path, case_id, actor=None)`:
  - `custody.append(action, target, **extra)`
  - `custody.hash_and_log(path, action="hash", **extra)` → menghitung MD5, SHA-1, SHA-256 sekaligus dalam 1 kali baca, mencatat ke `custody.jsonl` dengan rantai `prev`, lalu mengembalikan `{"md5", "sha1", "sha256", "size"}`.
- `verify_chain(custody_path)`: memverifikasi seluruh rantai hash `prev` di `custody.jsonl`.
- `export_hashes_csv(custody_path, csv_path)`: mengekspor kolom `path, size, md5, sha1, sha256, source_method, source_inode, ts_utc`.

### Modul 3: Extract (`disktriage/extract.py`) — Orang B
- Signature: `run_extract(ctx, custody, out_dir, work_dir, manifest=None) -> dict`
- Return: `{"status": "ok" | "empty", "timeline_csv", "browser_history_csv", "recent_files_csv", "artifacts", "counts"}`
- Alur:
  1. `fls -r -m <prefix> -z UTC -o <start_sector>` per partisi → `work/bodyfile.txt` (fallback walker `pytsk3` jika `fls` tidak ada).
  2. `mactime -b bodyfile -d -y -z UTC` → `out/timeline_mactime.csv` (output mentah TSK).
  3. Telusuri FS via `pytsk3` (termasuk entri terhapus), salin artefak ke `out/artifacts/`: `History` (Chrome/Edge/Brave), `places.sqlite` (Firefox), `History.db` (Safari), `*.lnk` di folder `Recent`, `recently-used.xbel`, beserta file `-wal`/`-journal`.
  4. Parse riwayat browser (visit + download) pada salinan kerja → `out/browser_history.csv`.
  5. Parse `.lnk` / `.xbel` + 50 file terbaru dari metadata FS → `out/recent_files.csv`.
  6. Gabungkan semua event → `out/timeline.csv` (super-timeline, urut waktu, UTC) + ringkasan `out/extract_summary.json`.
- Kolom `timeline.csv` (dipakai Report): `timestamp_utc, macb, source, partition, inode, path, deleted, size, mode, description`.
  - `source`: `filesystem`, `browser:<nama>`, `windows_lnk`, `xbel_added` / `xbel_modified` / `xbel_visited`.
  - `partition`: `p<index>` sesuai `manifest.json`.
  - `deleted=True` untuk entri yang ditandai `(deleted)` oleh `fls`.
- Catatan: waktu FAT tidak punya zona waktu sehingga diasumsikan UTC. Pada FAT, huruf pertama nama file terhapus diganti `_` (perilaku normal FAT).
- Menjalankan modul ini saja: `python -m disktriage.extract <image> --case-id <id>`

### Modul 4: Detect (`disktriage/detect.py`) — Orang C
- Signature: `run_detect(ctx, custody, out_dir, work_dir, manifest=None) -> dict`
- Return: `{"status": "ok", "recovered_dir": Path, "recovered_count": int, "unique_sha256_count": int, "counts": dict, "summary_json": Path}`
- Alur 3 Lapis:
  1. **Hash File Aktif (*Read-Only*):** Membaca file aktif (non-deleted) via `pytsk3` untuk mencegah file aktif yang tidak dihapus ikut terhitung sebagai hasil *carving*.
  2. **Layer 1 — Metadata Deleted Recovery (`out/recovered/icat/p<index>/`):**
     - Menjalankan `fls -r -d -p -o <start_sector> <image>` lalu mengekstrak isi file dengan `icat -r -o <start_sector> <image> <inode>`.
     - Otomatis melewati direktori (`d/d`), entri virtual (`$OrphanFiles`, `$FAT*`, `$MFT`, dll.), inode `0` rusak, inode `(realloc)` (yang sudah dipakai ulang file aktif baru), dan hasil 0 byte (mis. `ext4` yang pointer bloknya dinolkan saat `rm`).
     - Jika binary `fls`/`icat` tidak ada di `PATH`, otomatis menggunakan fallback *read-only* `pytsk3` (`source_method="pytsk3_deleted"`).
  3. **Layer 2 — Unallocated Space Carving (`out/recovered/photorec/`):**
     - Menjalankan `PhotoRec` non-interaktif (`/cmd`) di folder kerja sementara (`cwd=work_dir/photorec_raw` agar `photorec.ses` tidak mengotori root repo), tetap berjalan meskipun *boot sector* / sistem file rusak total (`partitions == []`).
     - Jika binary `photorec` tidak ada di `PATH`, otomatis menggunakan fallback *signature carver* Python murni (`JPEG`, `PNG`, `PDF`, `GIF`, `ZIP`, dengan `source_method="python_carver"`).
     - Menyaring file aktif & duplikat identik berdasarkan SHA-256.
  4. **Layer 3 — Validasi Keutuhan File (*Read-Only*) & Summary (`out/detect_summary.json`):**
     - Memeriksa *magic header/footer* setiap file pulihan **tanpa mengubah 1 byte pun** (`intact`, `truncated_or_corrupted`, `header_mismatch_or_corrupted`, atau `unverified_binary`) agar hash SHA-256 tetap 100% autentik terhadap kunci jawaban.
- Pencatatan Custody:
  - Setiap file pulihan dipanggilkan `custody.hash_and_log(path, action="recover_file", source_method=..., source_inode=..., source_path=..., partition=..., file_health=...)`.
  - Nilai `source_method` yang dihasilkan Detect: `"icat"` / `"pytsk3_deleted"` (Layer 1) dan `"photorec"` / `"python_carver"` (Layer 2).
  - Setiap perintah CLI (`fls`, `icat`, `photorec`) dicatat sebagai `action="detect_cmd"`.
- Menjalankan modul ini saja: `python -m disktriage.detect <image> --case-id <id>`
- Benchmark akurasi: `python scripts/benchmark_detect.py --suite teammate | unseen-hard | dftt11`

> **Catatan Kejujuran Verifikasi Modul 4 (Anti-Overclaim):**
> Di lingkungan Fedora tanpa `sudo`, seluruh 7/7 test `tests/test_detect.py` (termasuk mock cabang CLI `fls`/`icat`/`photorec`), benchmark `unseen-hard` (9/9), dan replika payload `create_test_images.sh` pada FAT32, MBR+FAT32, dan EXT4 (`debugfs rm`) sudah lulus dengan `INTEGRITY OK` dan `Newly hashed recovered files: 0`. Verifikasi dengan binary asli `fls`/`icat`/`photorec` serta `test_ntfs.img` dan `test_ext4.img` hasil *kernel mount* tetap perlu dijalankan satu kali setelah `./setup.sh` (Ubuntu) atau `bash scripts/setup_fedora.sh` (Fedora) + `sudo bash scripts/create_test_images.sh`.

---

### Modul 5: Report (`disktriage/report.py`) — Panduan Handoff untuk Orang D (Rafika)

> **Status: Selesai.** Detail implementasi di [walktrough/Job Orang D.md](walktrough/Job%20Orang%20D.md).
> - Signature: `run_report(..., integrity_ok, chain_ok, nsrl_path=None) -> {"status": "ok", "report_pdf", "sha256", "counts", ...}`
> - NSRL: `--nsrl <file>` atau env `DISKTRIAGE_NSRL` (RDS v3 `.db`, CSV, atau `.txt` 1 hash/baris). Tanpa NSRL tidak ada file yang dibuang.
> - `report.pdf` dicatat ke custody dengan `action="report_generated"`, `source_method="report"`.
> - Menjalankan modul ini saja: `python -m disktriage.report --case-dir cases/<case_id> [--nsrl <file>]`

Modul 1–4 sudah menyiapkan seluruh file output terstruktur di `cases/<case_id>/out/` sehingga Orang D tinggal membaca, menyaring NSRL, dan menyusun `out/report.pdf`.

#### Kontrak Fungsi (dipanggil otomatis oleh `run_all.py` tahap `[6/6]`)
```python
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
    # Return:
    # {"status": "ok", "report_pdf": Path, "integrity_ok": integrity_ok, "chain_ok": chain_ok,
    #  "sha256": str, "counts": {"total_recovered", "unique_sha256", "known_good", "evidence", "nsrl_hashes_loaded"}}
```

#### Peta File Input yang Sudah Tersedia untuk `report.py`
| File Input | Asal Modul | Isi Penting yang Siap Dipakai di `report.pdf` |
| :--- | :---: | :--- |
| `manifest_path` (`out/manifest.json`) | Collect (A) | `case_id`, path bukti, `initial_hashes` (`md5`/`sha1`/`sha256`/`size`), daftar partisi (`index`, `fstype`, `start_sector`, `offset_bytes`). |
| `custody_path` (`custody/custody.jsonl`) | Protect (A) | Seluruh log aksi UTC berantai hash (`evidence_intake`, `extract_cmd`, `detect_cmd`, `recover_file`, `evidence_final`, `integrity_check`). |
| `hashes_csv_path` (`out/hashes.csv`) | Protect (A) | Kolom: `path, size, md5, sha1, sha256, source_method, source_inode, ts_utc`. **Penting:** lihat tips filter di bawah! |
| `timeline_csv_path` (`out/timeline.csv`) | Extract (B) | Super-timeline UTC terurut waktu (`timestamp_utc, macb, source, partition, inode, path, deleted, size, mode, description`). |
| `out_dir / "browser_history.csv"` *(opsional, cek `.exists()`)* | Extract (B) | Daftar visit & download browser (`Chrome`, `Edge`, `Firefox`, `Safari`). |
| `out_dir / "recent_files.csv"` *(opsional, cek `.exists()`)* | Extract (B) | Daftar `.lnk`, `.xbel`, dan 50 file terbaru dari metadata FS. |
| `out_dir / "extract_summary.json"` *(opsional)* | Extract (B) | Statistik ringkas (`bodyfile_entries`, `deleted_entries`, `timeline_events`, `browser_events`, `recent_entries`). |
| `out_dir / "detect_summary.json"` *(opsional, cek `.exists()`)* | Detect (C) | Ringkasan recovery lengkap: `metadata_engine`, `carving_engine`, `counts` (`recovered_total`, `unique_sha256`, `health_breakdown`), serta array `recovered_files` berisi `source_path`, `source_method`, `source_inode`, `md5`/`sha1`/`sha256`, dan `health.status` (`intact` vs `truncated_or_corrupted`). |

#### Tips Penting Saat Menyaring `hashes.csv` & NSRL di `report.py`
1. **Filter Baris Recovery dari `hashes.csv`:** Karena `export_hashes_csv()` di `run_all.py` mengekspor *semua* file yang pernah di-hash (termasuk `intake`, `integrity_final`, `fls_mactime`, `extract_summary`, `detect_summary`), saat melakukan **NSRL known-good filtering** fokuslah pada baris dengan:
   ```python
   RECOVERED_METHODS = {"icat", "pytsk3_deleted", "photorec", "python_carver", "unregistered_recovery"}
   ```
2. **Pencocokan NSRL:** `hashes.csv` sudah menyediakan kolom **`md5`** dan **`sha1`** dalam huruf kecil (*lowercase hex*). Saat membandingkan dengan database NSRL RDS (yang biasanya berformat *UPPERCASE hex* di SQLite/CSV), cukup normalisasi keduanya dengan `.upper()` atau `.lower()`.
3. **File Pulihan yang Sama Ditemukan Dua Metode:** Karena `icat` dan `photorec` bisa sama-sama memulihkan file terhapus yang identik (mis. `deleted_photo.jpg`), Anda bisa mengelompokkan atau menandai duplikat berdasarkan **`sha256`** (jumlah unik sudah tersedia langsung di `detect_summary.json["counts"]["unique_sha256"]`).
4. **Rekomendasi Struktur `out/report.pdf` (Mengacu Rubrik Week 15 Slide 31 — 15 Poin):**
   - **Ringkasan Kasus & Integritas:** `case_id`, nama/ukuran/SHA-256 bukti awal & akhir, status `INTEGRITY OK / FAIL`, status `Custody Chain Verified`, dan tabel partisi dari `manifest.json`.
   - **Hasil Pemulihan File (Detect) + Filter NSRL:** Jumlah total file pulihan, jumlah *known-good* yang dibuang NSRL, dan tabel barang bukti tersisa (nama/path, metode `icat`/`photorec`, `inode`, `SHA-256`, dan status keutuhan `intact`/`truncated_or_corrupted` dari `detect_summary.json`).
   - **Ringkasan Timeline (UTC) & Artefak (Extract):** Cuplikan event penting dari `timeline.csv` (terutama entri `deleted=True`), ringkasan `browser_history.csv`, dan `recent_files.csv`.
   - **Lampiran Audit Custody:** Ringkasan jumlah entri di `custody.jsonl` dan hash baris terakhir sebagai bukti rantai tidak terputus.
   - Jangan lupa daftarkan `report.pdf` (bila diperlukan di luar `run_all.py`) dan pastikan file `report.pdf` tersimpan di `out_dir / "report.pdf"`.

---

## Catatan Update

### Setelah `git pull` commit Report (`918ce47`) — wajib 1x
Modul Report menambah dependensi baru **`reportlab`**. Tanpa ini, `run_all.py` langsung error saat `import disktriage.report`.
```bash
source .venv/bin/activate
pip install -r requirements.txt
```
Sejak commit ini, `run_all.py` tahap `[6/6]` otomatis membuat `cases/<case_id>/out/report.pdf`.

### Test yang Masih Gagal di WSL Ubuntu (perlu dicek pemilik modul)
Hasil `pytest -v` di WSL Ubuntu dengan `fls`/`icat`/`photorec` asli dan `test_data/` dari `create_test_images.sh`: **22 passed, 3 failed**.

| Test | Pemilik | Penyebab | Saran Perbaikan |
| :--- | :---: | :--- | :--- |
| `test_collect.py::test_real_images_with_pytsk3[test_mbr_fat32.img]` | A (Imam) | Di WSL, `losetup -P` tidak membuat device `${LOOP_DEV}p1`, sehingga partisi tidak ter-format (`mmls` menampilkan partisi FAT32, tetapi `fsstat -o 2048` → *Cannot determine file system type*). Kode Collect sendiri tidak salah. | Di `scripts/create_test_images.sh` baris 139–142, pakai loop device ber-offset: `losetup -f --show -o $((2048*512)) --sizelimit $((129024*512)) "$img_path"`, lalu `mkfs.vfat` dan `mount` langsung ke `$LOOP_DEV`. |
| `test_detect.py::test_run_detect_corrupted_filesystem_carving` | C (Hikari) | Lulus hanya dengan `python_carver` (fallback). Dengan `photorec` asli terpasang, JPEG hasil carving memiliki SHA-256 berbeda dari JPEG sumber. | Uji ulang dengan `photorec` asli (`sudo dnf install testdisk`), lalu sesuaikan assertion atau penanganan JPEG. |
| `test_detect.py::test_cli_branches_fls_icat_and_photorec` | C (Hikari) | Path repo mengandung spasi (mis. `Tahun 4/Semester 7`), sehingga shebang `#!<sys.executable>` pada stub `fls`/`icat` tidak bisa dieksekusi. | Pakai shebang `#!/usr/bin/env python3`, atau simpan repo di path tanpa spasi. |

### Catatan Git di WSL
Jika repo di-clone dari Windows lalu dibuka di WSL, beberapa file (`.gitignore`, `pytest.ini`, `examples/handoff_sample/*`) bisa tampil `modified` padahal isinya sama — hanya beda akhir baris CRLF/LF (cek: `git diff --ignore-cr-at-eol --stat` → kosong). **Jangan `git add .`**; add file milik sendiri satu per satu.

---

## Cara Menjalankan & Menguji

Panduan lengkap tersedia di [walktrough/Panduan Menjalankan Repo.md](walktrough/Panduan%20Menjalankan%20Repo.md). Ringkasannya:

```bash
cd Fordig-FP

# 1. Setup environment (cukup 1x)
#    - Di PC Server / WSL Ubuntu:
chmod +x setup.sh scripts/create_test_images.sh
./setup.sh && sudo apt install -y mtools
#    - Atau di Fedora Linux:
bash scripts/setup_fedora.sh

source .venv/bin/activate
pip install -r requirements.txt   # memastikan reportlab (modul Report) ikut terpasang

# 2. Buat 4 disk image latihan + answer_key.csv
sudo bash scripts/create_test_images.sh

# 3. Jalankan seluruh unit & integration test (25 test saat test_data/ sudah dibuat)
pytest -v

# 4. Jalankan pipeline lengkap pada 1 disk image (tahap [6/6] menghasilkan out/report.pdf)
python run_all.py --case-id case01 --image test_data/test_mbr_fat32.img

# 5. Jalankan benchmark akurasi Detect
python scripts/benchmark_detect.py --suite teammate
python scripts/benchmark_detect.py --suite unseen-hard

# 6. (Opsional) Buat ulang report.pdf dengan filter NSRL tanpa mengulang pipeline
python -m disktriage.report --case-dir cases/case01 --nsrl /path/ke/NSRL.db
#    atau sekaligus saat pipeline:
DISKTRIAGE_NSRL=/path/ke/NSRL.db python run_all.py --case-id case02 --image <image>
```

**Catatan:**
- Jika anggota tim memakai PC Server Lab Ubuntu yang sama, tidak perlu mengulang `./setup.sh` dan `create_test_images.sh` — cukup aktifkan `.venv` dengan `source .venv/bin/activate`, lalu jalankan `pip install -r requirements.txt` sekali agar `reportlab` terpasang.
- Hasil laporan tersimpan di `cases/<case_id>/out/report.pdf`. Di WSL, buka foldernya dengan `explorer.exe "cases\\case01\\out"`.