<div align="center">

<img width="1644" height="228" alt="Lambang Wordmark ITS-Putih (3)" src="https://github.com/user-attachments/assets/aa70210e-0db5-4961-8613-b1ea99535f36" />

# disktriage - Disk Image Triage and Recovery

**Final Project Digital Forensics (ET234712) - Topik 8, Full Project**

Departemen Teknologi Informasi · Fakultas Teknologi Elektro dan Informatika Cerdas
Institut Teknologi Sepuluh Nopember · Semester Ganjil 2026/2027

</div>

---

## Daftar Isi
1. [Anggota Kelompok 4](#anggota-kelompok-4)
2. [Inspiration](#inspiration)
3. [What It Does](#what-it-does)
4. [Arsitektur Sistem](#arsitektur-sistem)
5. [How We Built It](#how-we-built-it)
6. [Struktur Direktori](#struktur-direktori)
7. [Cara Menjalankan](#cara-menjalankan)
8. [Hasil Pengujian](#hasil-pengujian)
9. [Challenges We Ran Into](#challenges-we-ran-into)
10. [Accomplishments We're Proud Of](#accomplishments-were-proud-of)
11. [What We Learned](#what-we-learned)
12. [Referensi](#referensi)

---

## Anggota Kelompok 4

| Nama | NRP | Modul | File Utama |
| :--- | :--- | :--- | :--- |
| Imam Mahmud Dalil Fauzan | 5027241100 | Collect + Protect | `collect.py`, `protect.py`, `run_all.py` |
| Ivan Syarifuddin | 5027241045 | Extract | `extract.py` |
| M. Hikari Reiziq Rakhmadinta | 5027241079 | Detect | `detect.py` |
| Rafika Az Zahra Kusumastuti | 5027231050 | Report | `report.py` |

**Dosen Pengampu:** Dr. Ir. Henning Titi Ciptaningtyas, S.Kom, M.Kom. dan Deka Julian Arrizki, S.Kom., M.Kom.

---

## Inspiration

Saat seseorang menghapus file, isinya sebenarnya belum hilang. Sistem file hanya menandai entri dan ruangnya sebagai "bebas". Selama belum ditimpa data baru, file itu masih bisa dipulihkan, dan sering kali justru file yang sengaja dihapus inilah yang menjadi bukti terpenting dalam sebuah kasus.

Masalahnya, memulihkan file saja tidak cukup. Di dunia forensik, bukti harus bisa dipertanggungjawabkan: image tidak boleh berubah walau satu byte, setiap langkah harus tercatat, dan setiap file hasil pemulihan harus bisa dibuktikan keasliannya. Melakukan semua itu secara manual dengan `mmls`, `fls`, `icat`, `photorec`, lalu menyalin hash satu per satu ke laporan, lambat dan rawan salah.

Dari situ kami ingin membuat satu tool yang menjalankan seluruh proses triage, dari menerima bukti sampai laporan PDF, **dalam satu perintah**, tanpa mengorbankan prinsip forensik yang kami pelajari di kelas: *"If you touch it, log it"*.

---

## What It Does

`disktriage` menerima sebuah *disk image* (`.img`/`.dd`) lalu secara otomatis:

1. **Collect:** menyalin image ke folder kasus dengan permission *read-only* (`0444`), menghitung hash awal, dan membaca tabel partisi lewat `pytsk3`.
2. **Protect:** menghitung MD5, SHA-1, dan SHA-256 untuk image dan setiap file output, lalu mencatat setiap aksi ke `custody.jsonl` yang saling terkait lewat hash (*hash-chained*).
3. **Extract:** membangun *timeline* sistem file dalam UTC (`fls` + `mactime`), mengekstrak riwayat browser (Chrome, Edge, Brave, Firefox, Safari), serta *recent files* (`.lnk` dan `.xbel`).
4. **Detect:** memulihkan file terhapus lewat metadata (`fls -d` + `icat`) dan *file carving* dengan PhotoRec di *unallocated space*, lalu memeriksa keutuhan setiap file tanpa mengubah byte-nya.
5. **Report:** menyaring file yang dikenal aman (*known-good*) dengan database **NSRL**, lalu menulis `report.pdf` yang mencantumkan sumber setiap temuan (metode, inode, hash, dan status keutuhan).

Di akhir pipeline, hash image dihitung ulang dan dibandingkan dengan hash awal (`INTEGRITY OK` / `INTEGRITY FAIL`), dan rantai custody diverifikasi dari awal sampai akhir.

---

## Arsitektur Sistem

### Alur Modul

```mermaid
flowchart TB
    A[("Disk Image (.img / .dd)")]

    M1["1. Collect<br/>salin read-only 0444, buka via pytsk3<br/>→ manifest.json"]

    M3["3. Extract<br/>fls + mactime, browser, .lnk, .xbel"]
    M4A["4. Detect: Recovery<br/>fls -d + icat"]
    M4B["4. Detect: Carving<br/>PhotoRec"]

    T[("timeline.csv<br/>browser_history.csv<br/>recent_files.csv")]
    R[("recovered/<br/>detect_summary.json")]

    M2["2. Protect<br/>MD5 / SHA-1 / SHA-256 setiap file<br/>hash awal & akhir image → INTEGRITY OK"]
    H[("hashes.csv<br/>custody.jsonl")]

    N[("NSRL RDS")]
    M5["5. Report<br/>filter known-good"]
    P[("report.pdf")]

    A -->|read-only| M1
    M1 -->|file system| M3
    M1 -->|entri terhapus| M4A
    M1 -->|unallocated| M4B
    M3 --> T
    M4A --> R
    M4B --> R
    R -->|setiap file| M2
    M2 --> H
    T --> M5
    H --> M5
    N -.->|opsional| M5
    M5 --> P
```

Selain `timeline.csv` dan `hashes.csv`, Report juga membaca `manifest.json` (hash awal dan partisi), `detect_summary.json` (status keutuhan file), dan `custody.jsonl` (status integritas dan rantai). Setelah `report.pdf` dibuat, hash-nya ikut dicatat ke custody sebagai `report_generated`.

### Urutan Eksekusi `run_all.py`

```mermaid
sequenceDiagram
    autonumber
    participant U as Investigator
    participant R as run_all.py
    participant C as Collect
    participant E as Extract
    participant D as Detect
    participant P as Protect
    participant Rp as Report
    participant L as custody.jsonl

    U->>R: python run_all.py --case-id case01 --image bukti.img
    R->>C: [1/6] intake_evidence + write_manifest
    C->>L: evidence_intake (hash awal)
    R->>E: [2/6] run_extract
    E->>L: extract_cmd, extract_artifact
    R->>D: [3/6] run_detect
    D->>L: detect_cmd, recover_file
    R->>P: [4/6] hash file pulihan + export hashes.csv
    R->>P: [5/6] finalize_integrity + verify_chain
    P->>L: evidence_final, integrity_check
    R->>Rp: [6/6] run_report
    Rp->>L: report_generated (hash report.pdf)
    R-->>U: INTEGRITY OK, Chain verified, report.pdf
```

### Chain of Custody

Setiap baris `custody.jsonl` menyimpan field `prev`, yaitu SHA-256 dari baris sebelumnya. Jika satu baris diubah, rantai putus dan `verify_chain()` langsung mendeteksinya. Contoh di bawah diambil dari `custody.jsonl` case01 (26 entri).

```mermaid
flowchart LR
    E1["Entri 1: evidence_intake<br/>prev = 000...000 (genesis)"] --> E2["Entri 2: extract_start<br/>prev = sha256 entri 1"]
    E2 --> E3["..."]
    E3 --> E4["Entri 25: integrity_check<br/>prev = sha256 entri 24"]
    E4 --> E5["Entri 26: report_generated<br/>prev = sha256 entri 25"]
```

---

## How We Built It

### Tech Stack

| Komponen | Kegunaan | Dipakai di |
| :--- | :--- | :--- |
| Python 3.12 | Bahasa utama seluruh tool | Semua modul |
| `pytsk3` | Membuka image, membaca tabel partisi, dan menelusuri sistem file secara *read-only*; fallback jika CLI Sleuth Kit tidak ada | Collect, Extract, Detect |
| `hashlib` | Hash MD5, SHA-1, SHA-256 | Protect, Detect, Report |
| The Sleuth Kit: `fls`, `mactime` | Bodyfile dan timeline sistem file (UTC) | Extract |
| The Sleuth Kit: `fls -d`, `icat` | Daftar entri terhapus dan salin isi file per inode | Detect |
| PhotoRec (TestDisk) | *File carving* berbasis signature di *unallocated space* | Detect |
| `sqlite3` | Membaca riwayat browser (Chrome, Firefox, Safari) dan NSRL RDS v3 | Extract, Report |
| `xml.etree`, `struct` | Parsing `recently-used.xbel` dan `.lnk`; parsing signature saat carving | Extract, Detect |
| `reportlab` | Membuat `report.pdf` | Report |
| `pytest` | Unit test dan integration test | Semua modul |
| `dosfstools`, `ntfs-3g`, `e2fsprogs`, `mtools` | Membuat disk image uji (FAT32, NTFS, ext4) | `create_test_images.sh`, `test_extract.py` |
| WSL2 Ubuntu / Fedora | Lingkungan pengembangan dan pengujian | Semua anggota |

### Aturan Bersama Antar Modul
1. **Bukti read-only.** Tidak ada modul yang me-*mount* image dalam mode *read-write* atau mengubah byte file di `out/recovered/`.
2. **Semua waktu UTC** dalam format ISO-8601.
3. **Setiap output wajib di-hash dan dicatat** lewat `custody.hash_and_log(path, action=..., source_method=..., source_inode=...)`.
4. **Offset sektor vs byte.** `pytsk3.FS_Info` memakai `offset_bytes`, sedangkan CLI Sleuth Kit (`fls -o`, `icat -o`) memakai `start_sector`. Keduanya disimpan di setiap entri partisi pada `manifest.json`.

### Modul 1: Collect — `disktriage/collect.py` (Imam)
- `intake_evidence(source_image, case_dir, custody, expected_hash=None)` menyalin image ke `cases/<id>/evidence/`, mengubah permission ke `0444`, dan mencatat hash awal.
- `EvidenceContext(image_path)` membuka image via `pytsk3.Img_Info` dan menyediakan `partitions` (berisi `index`, `start_sector`, `offset_bytes`, `fstype`, `block_size`) serta `open_fs(part)`.
- `write_manifest(...)` menulis `manifest.json`.
- `finalize_integrity(...)` menghitung hash akhir dan membandingkannya dengan hash awal.

### Modul 2: Protect — `disktriage/protect.py` (Imam)
- `hash_file(path)` menghitung MD5, SHA-1, dan SHA-256 dalam satu kali baca.
- `CustodyLog(path, case_id)` menyediakan `append(action, target, **extra)` dan `hash_and_log(path, action, **extra)`.
- `verify_chain(custody_path)` memverifikasi seluruh rantai `prev`.
- `export_hashes_csv(custody_path, csv_path)` menulis kolom `path, size, md5, sha1, sha256, source_method, source_inode, ts_utc`.

### Modul 3: Extract — `disktriage/extract.py` (Ivan)
`run_extract(ctx, custody, out_dir, work_dir, manifest=None)`:
1. `fls -r -m <prefix> -z UTC -o <start_sector>` per partisi menghasilkan `work/bodyfile.txt` (fallback walker `pytsk3`).
2. `mactime -b bodyfile -d -y -z UTC` menghasilkan `out/timeline_mactime.csv`.
3. Artefak browser (`History`, `places.sqlite`, `History.db`, beserta `-wal`/`-journal`), `*.lnk`, dan `recently-used.xbel` disalin ke `out/artifacts/`.
4. Hasil parsing ditulis ke `browser_history.csv` dan `recent_files.csv`.
5. Semua event digabung menjadi super-timeline `timeline.csv` (`timestamp_utc, macb, source, partition, inode, path, deleted, size, mode, description`).

> Timestamp FAT tidak menyimpan zona waktu, jadi diasumsikan UTC. Pada FAT, huruf pertama nama file terhapus diganti `_` (perilaku normal FAT).

### Modul 4: Detect — `disktriage/detect.py` (Hikari)
1. `fls -r -d -p` dan `icat -r` atau pytsk3 memulihkan file terhapus ke `out/recovered/icat/p<index>/`. File reguler di `$OrphanFiles` ikut diperiksa bila metadatanya menunjukkan status terhapus. Inode yang dipakai ulang dilewati.
2. `allocation.py` membaca tabel FAT, bitmap NTFS atau daftar blok bebas dari `blkls`. PhotoRec atau pemindai Python mencari file per partisi. Kandidat dicocokkan dengan rentang dan byte bukti. Jika peta alokasi tidak terbaca, seluruh partisi dipindai dengan peringatan bahwa temuan bisa mencakup file aktif.
3. `file_health.py` memeriksa struktur hasil tanpa mengubah byte. `out/detect_summary.json`, web dan PDF membedakan keutuhan format dari kepastian pemulihan. Urutan beberapa cluster FAT yang hilang dilaporkan ambigu.

Lihat [panduan Detect](walktrough/Job%20Orang%20C.md) untuk membuat dua image latihan dengan `python scripts/generate_recovery_demo.py` dan mencocokkan hasil melalui `python scripts/benchmark_detect.py --suite demo`.

### Modul 5: Report — `disktriage/report.py` (Rafika)
```python
run_report(manifest_path, custody_path, hashes_csv_path, timeline_csv_path,
           out_dir, integrity_ok, chain_ok, nsrl_path=None) -> dict
# {"status": "ok", "report_pdf", "integrity_ok", "chain_ok", "sha256",
#  "counts": {"total_recovered", "unique_sha256", "known_good", "evidence", "nsrl_hashes_loaded"}}
```
1. Membaca seluruh output modul 1–4. File opsional yang tidak ada tidak membuat program gagal.
2. Memuat NSRL dari `--nsrl` atau env `DISKTRIAGE_NSRL`: RDS v3 SQLite (dibuka `mode=ro`), CSV legacy `NSRLFile.txt`, atau `.txt` satu hash per baris. Hash dinormalisasi ke huruf kecil.
3. Hanya baris dengan `source_method` hasil recovery (`icat`, `pytsk3_deleted`, `photorec`, `python_carver`, `unregistered_recovery`) yang diproses. File dikelompokkan per SHA-256, jadi file yang ditemukan `icat` dan PhotoRec sekaligus hanya muncul sekali.
4. Menyusun `report.pdf` berisi: ringkasan kasus dan integritas, hasil pemulihan dan filter NSRL, timeline UTC dan artefak, serta lampiran audit custody.
5. Mendaftarkan `report.pdf` ke custody (`action="report_generated"`, `source_method="report"`).

> Tanpa NSRL, tidak ada file yang dibuang. Lebih aman menampilkan semua temuan daripada menyembunyikan file yang belum terbukti aman.

---

## Struktur Direktori

```text
Fordig-FP/
├── disktriage/
│   ├── collect.py                  # Collect: intake read-only, EvidenceContext, manifest, integrity
│   ├── protect.py                  # Protect: hashing, CustodyLog, verify_chain, hashes.csv
│   ├── extract.py                  # Extract: timeline, riwayat browser, recent files
│   ├── detect.py                   # Detect, pemulihan metadata dan carving
│   ├── allocation.py               # Peta ruang bebas per partisi
│   ├── file_health.py              # Pemeriksaan format file pulihan
│   └── report.py                   # Report: filter NSRL, report.pdf
├── scripts/
│   ├── create_test_images.sh       # 4 test image (FAT32, NTFS, ext4, MBR+FAT32) + answer_key.csv
│   ├── generate_handoff_samples.py # Contoh manifest/custody/hashes untuk tim
│   ├── setup_fedora.sh             # Setup alternatif untuk Fedora
│   ├── generate_recovery_demo.py   # Image latihan FAT32 dan metadata rusak
│   └── benchmark_detect.py         # Benchmark akurasi Detect
├── tests/                          # test_protect, test_collect, test_extract, test_detect, test_report
├── docs/                           # PRD.md, MEMORY.md, HISTORY.md
├── examples/handoff_sample/        # Contoh output Collect/Protect
├── walktrough/                     # Job & Walkthrough tiap anggota + panduan menjalankan repo
├── cases/<case_id>/                # Dibuat otomatis saat pipeline jalan
│   ├── evidence/                   #   image bukti (0444)
│   ├── custody/custody.jsonl       #   log append-only berantai SHA-256
│   ├── work/                       #   file sementara
│   └── out/                        #   manifest, timeline, recovered/, hashes.csv, report.pdf
├── run_all.py                      # Pipeline runner 6 tahap
├── setup.sh                        # Setup WSL / Ubuntu
├── requirements.txt
└── Final-Project-Brief.md
```

---

## Cara Menjalankan

Panduan lengkap ada di [walktrough/Panduan Menjalankan Repo.md](walktrough/Panduan%20Menjalankan%20Repo.md).

```bash
# 1. Setup environment (cukup sekali)
chmod +x setup.sh scripts/create_test_images.sh
./setup.sh && sudo apt install -y mtools      # WSL / Ubuntu
# bash scripts/setup_fedora.sh                # atau Fedora

source .venv/bin/activate
pip install -r requirements.txt               # termasuk reportlab untuk modul Report

# 2. Buat 4 disk image latihan + answer_key.csv
sudo bash scripts/create_test_images.sh

# 3. Jalankan semua test
pytest -v

# 4. Jalankan pipeline lengkap dalam satu perintah
python run_all.py --case-id case01 --image test_data/test_fat32.img

# 5. (Opsional) Dengan filter NSRL
DISKTRIAGE_NSRL=/path/ke/NSRL.db python run_all.py --case-id case02 --image <image>

# 6. (Opsional) Buat ulang report.pdf tanpa mengulang pipeline
python -m disktriage.report --case-dir cases/case01 --nsrl /path/ke/NSRL.db
```

Opsi lain `run_all.py`: `--cases-root`, `--skip-extract`, `--skip-detect`, `--skip-report`. Setiap modul juga bisa dijalankan sendiri, misalnya `python -m disktriage.extract <image> --case-id <id>` atau `python -m disktriage.detect <image> --case-id <id>`.

Hasil akhir tersimpan di `cases/<case_id>/out/report.pdf`. Di WSL, buka foldernya dengan `explorer.exe "cases\\case01\\out"`.

> Folder `cases/*/out/` sengaja tidak di-push ke Git karena berisi bukti dan hasil olahan bukti. `report.pdf` selalu dibuat ulang dari image yang diuji.

---

## Hasil Pengujian

### Pipeline pada `test_fat32.img` (WSL2 Ubuntu, `fls`/`icat`/`photorec` asli)

| Pemeriksaan | Hasil |
| :--- | :--- |
| SHA-256 awal vs akhir | `89bae317…4fcb021e9c` = `89bae317…4fcb021e9c` → **INTEGRITY OK** |
| Chain of custody | **Chain verified**, 26 entri (termasuk `report_generated`) |
| Timeline | 9 entri bodyfile, 3 entri terhapus, 10 event, 5 recent files |
| File pulihan | 4 file (3 via `icat`, 1 via PhotoRec), 3 SHA-256 unik, semua `intact` |

| File terhapus | Inode | Metode | Cocok dengan `answer_key.csv` |
| :--- | :---: | :--- | :---: |
| `deleted_secret.txt` | 9 | icat | Cocok |
| `deleted_photo.jpg` | 12 | icat | Cocok |
| `deleted_doc.pdf` | 15 | icat + photorec | Cocok |
| `active_note.txt` (file aktif) | 6 | - | Cocok, tapi tidak ikut terpulihkan |

### Filter NSRL

| Kasus | NSRL | File pulihan | SHA-256 unik | Known-good | Barang bukti |
| :--- | :--- | :---: | :---: | :---: | :---: |
| case01 | Ya (1 hash uji) | 4 | 3 | 1 | 2 |
| case02 | Tidak | 4 | 3 | 0 | 3 |

### Unit & Integration Test

Hasil `pytest -v` di WSL2 Ubuntu dengan tool asli dan `test_data/`: **22 passed, 3 failed** (`test_report.py` 5/5 lulus). Ketiga kegagalan disebabkan environment dan dibahas di bagian [Challenges](#challenges-we-ran-into). Hasil ini dijalankan sebelum commit `d374060`, yang membungkus stub CLI di `test_detect.py` dengan wrapper.

Benchmark Detect `--suite unseen-hard` di Fedora (mode fallback Python): **9/9 file** terpulihkan, termasuk image dengan boot sector rusak dan MBR offset 2048 (lihat [docs/HISTORY.md](docs/HISTORY.md)).

---

## Challenges We Ran Into

| Tantangan | Yang Terjadi | Solusi / Status |
| :--- | :--- | :--- |
| **Tool dan OS anggota berbeda** | Sebagian anggota memakai WSL Ubuntu, sebagian Fedora tanpa `sudo`. Tidak semua orang punya `fls`, `icat`, atau `photorec`. | Setiap modul punya fallback Python (`pytsk3`, carver signature), plus `scripts/setup_fedora.sh` terpisah. |
| **ext4 menolkan pointer blok saat `rm`** | `icat` menghasilkan file 0 byte untuk file terhapus di ext4. | Entri tetap dicatat, isi file dipulihkan lewat carving. |
| **File sama ditemukan dua metode** | `deleted_doc.pdf` ditemukan `icat` dan PhotoRec sekaligus. | Report mengelompokkan per SHA-256 dan menampilkan kedua metodenya. |
| **Distro WSL default `docker-desktop`** | `./setup.sh` gagal dengan *can't execute 'bash'*. | Jalankan `wsl -d Ubuntu` atau `wsl --set-default Ubuntu`. |
| **`losetup -P` di WSL** | Device `loopXp1` tidak dibuat, jadi partisi di `test_mbr_fat32.img` tidak ter-format (`fsstat -o 2048` → *Cannot determine file system type*). | Usulan: loop device ber-offset `losetup -f --show -o $((2048*512)) --sizelimit $((129024*512))` di `create_test_images.sh`. |
| **Path repo mengandung spasi** | Shebang stub `fls`/`icat` di `test_detect.py` tidak bisa dieksekusi. | Stub dibungkus wrapper (commit `d374060`), perlu verifikasi ulang. |
| **PhotoRec asli vs carver Python** | Dengan PhotoRec asli, JPEG hasil carving di `test_run_detect_corrupted_filesystem_carving` beda SHA-256 dari sumbernya. | Periksa offset, panjang dan hash terhadap kunci untuk setiap engine. Generator latihan baru memakai JPEG dari Pillow. |
| **CRLF vs LF Windows–WSL** | File yang tidak diubah tampak `modified` di `git status`. | Cek dengan `git diff --ignore-cr-at-eol --stat`, dan add file satu per satu (hindari `git add .`). |

---

## Accomplishments We're Proud Of

- **Satu perintah, dari bukti sampai laporan.** `run_all.py` menjalankan seluruh 6 tahap dan menghasilkan `report.pdf` secara otomatis.
- **Bukti tidak berubah satu byte pun.** Hash awal dan akhir image identik (`INTEGRITY OK`) di semua pipeline yang kami jalankan.
- **100% file terhapus terpulihkan** pada `test_fat32.img` dengan hash yang cocok persis dengan kunci jawaban, tanpa file aktif yang salah terdeteksi.
- **Chain of custody yang tidak bisa dimanipulasi diam-diam.** Setiap aksi, termasuk pembuatan laporan, terkait lewat hash dan bisa diverifikasi.
- **Tetap jalan di kondisi sulit.** Carving tetap berhasil walaupun boot sector rusak, dan fallback Python membuat tool tetap berfungsi tanpa binary Sleuth Kit.
- **Laporan yang bisa dipertanggungjawabkan.** Setiap temuan di `report.pdf` mencantumkan metode, inode, MD5/SHA-1/SHA-256, dan status keutuhannya.
- **Kolaborasi yang terlacak.** Setiap modul dikerjakan oleh pemiliknya sendiri dan terlihat jelas di Git history serta folder `walktrough/`.

---

## What We Learned

- **Menghapus file ≠ menghilangkan data.** Perilaku tiap sistem file berbeda: FAT32 mengganti huruf pertama nama dengan `_`, NTFS menandai entri `$MFT`, dan ext4 menolkan pointer blok sehingga harus di-carving.
- **Metadata recovery dan carving saling melengkapi.** `icat` menjaga nama dan inode asli, sedangkan PhotoRec bisa menemukan file walaupun metadatanya sudah hilang.
- **Integritas bukti harus dibuktikan, bukan diasumsikan.** Hashing sebelum dan sesudah, permission read-only, serta log berantai hash membuat setiap langkah bisa diaudit.
- **Waktu harus diseragamkan ke UTC** sebelum timeline digabung, terutama untuk sistem file seperti FAT yang tidak menyimpan zona waktu.
- **NSRL mempercepat triage.** Menyaring file yang sudah dikenal aman membuat investigator fokus pada file yang benar-benar relevan.
- **Detail teknis kecil bisa berakibat besar:** offset sektor vs byte, spasi di path, CRLF vs LF, dan perbedaan perilaku WSL dengan Linux native.
- **Kerja tim butuh kontrak yang jelas.** Format `manifest.json`, `hashes.csv`, dan `custody.jsonl` yang disepakati sejak awal membuat empat modul bisa dikerjakan paralel lalu disatukan tanpa konflik.

