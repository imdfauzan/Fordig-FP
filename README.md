# Final Projett - Forensik Digital
## Topik
> **8. Disk Image Triage and Recovery**

**Tujuan Utama:** Menemukan dan memulihkan barang bukti dari sebuah *disk image*, termasuk file-file yang telah dihapus oleh pengguna.

## Anggota Kelompok 4

|Nama | NRP | Job |
|-|-|-|
|Imam Mahmud Dalil Fauzan | 5027241100 | Collect + Protect |
|M. Hikari Reiziq Rakhmadinta | 5027241079 | Detect |
|Ivan Syarifuddin | 5027241045 | Extract |
|Rafika Az Zahra Kusumastuti | 5027231050 | Reporting |


## Struktur Direktori

```text
Fordig-FP/
├── disktriage/
│   ├── __init__.py
│   ├── protect.py      # [A] Hashing (MD5/SHA-1/SHA-256), CustodyLog (hash-chained), export hashes.csv
│   ├── collect.py      # [A] Evidence intake (read-only), EvidenceContext (pytsk3), manifest.json, integrity check
│   ├── extract.py      # [B] Bodyfile (fls) + mactime, super-timeline, riwayat browser, recent files (.lnk/.xbel)
│   ├── detect.py       # [C] Recovery deleted files (fls -d / icat) & carving (PhotoRec)
│   └── report.py       # [D] Filter NSRL & pembuatan report.pdf
├── scripts/
│   ├── create_test_images.sh       # Pembuat test image sintetik (FAT32, NTFS, ext4, MBR+FAT32) + answer_key.csv
│   └── generate_handoff_samples.py # Generator contoh manifest.json, custody.jsonl, hashes.csv untuk tim
├── examples/
│   └── handoff_sample/             # Contoh output A untuk acuan B, C, D
├── tests/
│   ├── test_protect.py
│   ├── test_collect.py
│   └── test_extract.py         # Image FAT32 sintetik via mtools (tanpa root)
├── cases/
│   └── <case_id>/
│       ├── evidence/               # Disk image asli 
│       ├── custody/
│       │   └── custody.jsonl       # Log append-only berantai hash SHA-256
│       ├── work/                   # File sementara (bodyfile, carve temp, dll.)
│       └── out/                    # timeline.csv, timeline_mactime.csv, browser_history.csv, recent_files.csv,
│                                   # artifacts/, recovered/, hashes.csv, manifest.json, report.pdf
└── walkthrough                     # Walkthrough 
    ├── Job Orang A.md              # Detail item yang dikerjakan Orang A
    ├── Walktrough Orang A.md       # Walkthrough pengerjaan dan Log terminal 
    ├── Job Orang B.md              # Detail item yang dikerjakan Orang B (Extract)
    ├── Walktrough Orang B.md       # Walkthrough & log terminal Orang B
├── run_all.py                      # Pipeline runner utama
├── setup.sh                        # Setup environment di PC Server (WSL Ubuntu)
├── requirements.txt                # Dependensi Python
└── Final-Project-Brief.md          # Brief Project
└── README.md
```

## Aturan Antar Modul (Untuk A, B, C, D)

### Aturan Umum
1. **Read-Only Evidence**: Tidak ada modul yang boleh membuka atau me-*mount* image bukti dalam mode *read-write*. 
2. **Standar Waktu UTC**: Semua timestamp wajib dalam zona waktu **UTC** (ISO-8601).
3. **Wajib Hashing & Custody Logging**: Setiap file output yang dihasilkan modul mana pun (mis. `timeline.csv`, file hasil recovery/carving, laporan) **wajib** didaftarkan melalui:
   ```python
   custody.hash_and_log(file_path, action="...", source_method="...", source_inode="...")
   ```
4. **Offset Sektor vs Byte**:
   - `pytsk3.FS_Info(img, offset=...)` menggunakan **byte** (`part["offset_bytes"]`).
   - Sleuth Kit CLI (`fls -o <sektor>`, `fsstat -o <sektor>`, `icat -o <sektor>`, `mmls -o <sektor>`) menggunakan **sektor** (`part["start_sector"]`).
   - Keduanya sudah disimpan di setiap entri partisi pada `ctx.partitions` dan `manifest.json`.
5. Buat 2 file yang menjelaskan pengerjaan kalian, seperti di folder `walkthrough`

### Antarmuka Tiap Modul

#### Modul 1: Collect (`disktriage/collect.py`)
- `EvidenceContext(image_path)`:
  - `ctx.image_path`: path string ke image bukti.
  - `ctx.img`: objek `pytsk3.Img_Info` (*read-only*).
  - `ctx.partitions`: list dict berisi `index`, `desc`, `start_sector`, `offset_bytes`, `length_sectors`, `fstype`, `block_size`.
  - `ctx.open_fs(part)`: mengembalikan `pytsk3.FS_Info` untuk partisi tersebut.
  - `ctx.get_allocated_partitions()`: partisi yang memiliki `fstype` valid.
- `intake_evidence(source_image, case_dir, custody, expected_hash=None, copy_image=True)`: menyalin image bukti ke `cases/<id>/evidence/`, mengatur permission *read-only* (`0444`), dan mencatat hash awal.
- `write_manifest(ctx, initial_hashes, manifest_path, case_id, expected_check=None)`: menulis `manifest.json`.
- `finalize_integrity(evidence_path, initial_hashes, custody)`: menghitung hash akhir setelah pipeline selesai dan membandingkan dengan hash awal (`INTEGRITY OK` / `INTEGRITY FAIL`).

#### Modul 2: Protect (`disktriage/protect.py`)
- `hash_file(path, chunk=1 << 20)`: menghitung MD5, SHA-1, SHA-256, dan ukuran byte dalam 1 kali baca.
- `CustodyLog(path, case_id, actor=None)`:
  - `custody.append(action, target, **extra)`
  - `custody.hash_and_log(path, action="hash", **extra)` -> menghitung MD5, SHA-1, SHA-256 sekaligus dalam 1 kali baca, mencatat ke `custody.jsonl` dengan rantai `prev`, lalu mengembalikan `{"md5", "sha1", "sha256", "size"}`.
- `verify_chain(custody_path)`: memverifikasi seluruh rantai hash `prev` di `custody.jsonl`.
- `export_hashes_csv(custody_path, csv_path)`: mengekspor kolom `path, size, md5, sha1, sha256, source_method, source_inode, ts_utc`.

#### Modul 3: Extract (`disktriage/extract.py`)

- Signature: `run_extract(ctx, custody, out_dir, work_dir, manifest=None) -> dict`
- Return: `{"status": "ok" | "empty", "timeline_csv", "browser_history_csv", "recent_files_csv", "artifacts", "counts"}`
- Alur:
  1. `fls -r -m <prefix> -z UTC -o <start_sector>` per partisi → `work/bodyfile.txt` (fallback walker `pytsk3` jika `fls` tidak ada).
  2. `mactime -b bodyfile -d -y -z UTC` → `out/timeline_mactime.csv` (output mentah TSK).
  3. Telusuri FS via pytsk3 (termasuk entri terhapus), salin artefak ke `out/artifacts/`: `History` (Chrome/Edge/Brave), `places.sqlite` (Firefox), `History.db` (Safari), `*.lnk` di folder `Recent`, `recently-used.xbel`, beserta file `-wal`/`-journal`.
  4. Parse riwayat browser (visit + download) pada salinan kerja → `out/browser_history.csv`.
  5. Parse `.lnk` / `.xbel` + 50 file terbaru dari metadata FS → `out/recent_files.csv`.
  6. Gabungkan semua event → `out/timeline.csv` (super-timeline, urut waktu, UTC).
- Kolom `timeline.csv` (dipakai Report): `timestamp_utc, macb, source, partition, inode, path, deleted, size, mode, description`.
  * `source`: `filesystem`, `browser:<nama>`, `windows_lnk`, `xbel_added` / `xbel_modified` / `xbel_visited`.
  * `partition`: `p<index>` sesuai `manifest.json`.
  * `deleted=True` untuk entri yang ditandai `(deleted)` oleh fls.
- Setiap output, salinan artefak, dan bodyfile dicatat lewat `custody.hash_and_log(...)` (`action="extract_artifact"` / `"extract_intermediate"`); setiap perintah CLI dicatat sebagai `extract_cmd`.
- Catatan: waktu FAT tidak punya zona waktu sehingga diasumsikan UTC. Pada FAT, huruf pertama nama file terhapus diganti `_` (perilaku normal FAT).
- Menjalankan modul ini saja: `python -m disktriage.extract <image> --case-id <id>`

#### Modul 4: Detect (`disktriage/detect.py`)
- Signature: `run_detect(ctx, custody, out_dir, work_dir, manifest=None) -> dict`
- Output yang diharapkan: file hasil recovery (`fls -d` + `icat`) dan carving (`photorec`) disimpan di `out_dir/recovered/`.
- Setiap file pulihan wajib memanggil:
  ```python
  custody.hash_and_log(
      recovered_file_path,
      action="recover_file",
      source_method="icat",      # atau "photorec"
      source_inode="123-128-1",  # atau "unallocated" untuk carving
  )
  ```

#### Modul 5: Report (`disktriage/report.py`)
- Signature: `run_report(manifest_path, custody_path, hashes_csv_path, timeline_csv_path, out_dir, integrity_ok, chain_ok) -> dict`
- Membaca `hashes.csv` (kolom `md5`/`sha1`/`sha256` sudah siap pakai), mencocokkan dengan database NSRL (*known good filtering*), membaca `timeline.csv`, `manifest.json`, status `integrity_ok` & `chain_ok`, dan menghasilkan `out_dir/report.pdf`.

## Cara Melanjutkan Pengerjaan

```bash
cd Fordig-FP

# Install dependencies & .venv (cukup 1x)
chmod +x setup.sh scripts/create_test_images.sh
./setup.sh
source .venv/bin/activate

# Generate test image 
sudo bash scripts/create_test_images.sh

# Pastikan semua test lulus (test_extract.py butuh mtools: sudo apt install -y mtools)
pytest -v
```
**Catatan**:
Jika B, C, D pakai PC Server Lab yang sama, maka tidak perlu mengulang `./setup.sh` dan `create_test_images.sh`. Cukup aktifkan `.venv`:
```bash
source .venv/bin/activate
```