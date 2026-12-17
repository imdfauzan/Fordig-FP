# Product Requirements Document (PRD): `disktriage` Animated Forensic Web App & Sector Reporting

Dokumen spesifikasi teknis lengkap untuk membangun antarmuka web modern beranimasi di atas pipeline forensik Python **`Fordig-FP` (`disktriage`)** — dirancang berjalan lokal 1 perintah di **WSL 2 (Ubuntu)** dan siap di-deploy dalam arsitektur **Frontend Vercel + Backend PC Lab WSL 2 (Cloudflare Tunnel HTTPS)**.

> **Dokumen Pendamping Desain:** Semua keputusan visual, palet warna, tipografi, dan koreografi animasi 5 babak mengikuti [docs/WEB_GSM.md](./WEB_GSM.md).

---

## 1. Problem Statement

Seluruh 5 modul inti proyek **Topik 8: Disk Image Triage and Recovery** (`Collect`, `Protect`, `Extract`, `Detect`, `Report`) telah selesai diimplementasikan sebagai pipeline CLI Python (`run_all.py`). Namun, saat diuji atau didemokan melalui terminal CLI:
1. Pengguna awam, penguji, maupun audiens sulit memvisualisasikan secara intuitif apa yang sedang terjadi di dalam sebuah *disk image* pada tiap tahap (`Collect + Protect -> Extract -> Detect -> Report`).
2. Output hasil investigasi tersebar di beberapa file berbeda (`manifest.json`, `timeline.csv`, `browser_history.csv`, `recent_files.csv`, `detect_summary.json`, `hashes.csv`, `custody.jsonl`, `recovered/`, `report.pdf`), sehingga sulit meninjau isi file yang berhasil dipulihkan dan mencocokkannya dengan lokasi sektornya secara langsung.
3. Terdapat 2 *bug* pengujian pada `tests/test_detect.py` di lingkungan WSL Ubuntu (path direktori berspasi pada shebang stub & sampel JPEG dummy tanpa tabel DHT saat `PhotoRec` asli terpasang) yang perlu dibereskan sebelum perluasan fitur web.

---

## 2. Solution

Membangun **lapisan Web App tipis dan modern (Dual-Mode)** di atas pipeline Python yang sudah ada **tanpa mengubah kontrak CLI `run_all.py` dan tanpa mengubah 1 byte pun file bukti**:
1. **Perbaikan Inti & Pelacakan Nomor Sektor *Read-Only* (Fase 1):** Membereskan 2 test gagal di `tests/test_detect.py`, lalu menambahkan objek `sector_info` (`byte_offset`, `start_sector`, `end_sector`, `sector_count`, `source`, `display`) secara *non-breaking* pada setiap item di `out/detect_summary.json` (serta menampilkannya pada tabel hasil di `report.pdf` dan Web UI).
2. **Backend REST + SSE FastAPI (`web_app.py`, Fase 2):** Membungkus `run_pipeline()` dengan API lokal/CORS yang melaporkan progres 6 tahap secara *real-time* (Server-Sent Events), menyediakan daftar *disk image* lokal maupun unggahan file kecil (<= 100 MB), menyajikan *preview* aman file pulihan, dan melayani `report.pdf`.
3. **Frontend 1 Halaman Beranimasi (`web/`, Fase 3):** HTML5 + CSS3 + ES6 murni (tanpa *build step* Node.js) mengikuti `docs/WEB_GSM.md`, menampilkan animasi membuka harddisk -> pemindaian sektor pada piringan -> terbukanya Folder Investigasi Kraft -> *Evidence Dossier Sheet* dengan pratinjau isi file & nomor sektor -> timeline UTC, custody chain, filter NSRL, dan pratinjau `report.pdf`.
4. **Deployment Dual-Mode WSL 2 + Vercel (Fase 4):** Satu folder `web/` berjalan langsung lewat `python web_app.py` (`http://localhost:8000`) **dan** siap di-deploy apa adanya ke **Vercel** yang terhubung aman via **HTTPS Cloudflare Tunnel (`cloudflared`)** ke PC Lab WSL 2.

---

## 3. User Stories

1. As a student presenting at Demo Week 16, I want to run a single web application on my WSL 2 PC server that executes the exact `run_pipeline()` code, so that the lecturer sees both real forensic execution and a clear visual narrative of all 5 modules.
2. As a first-time user testing `disktriage`, I want an interactive animation of opening a hard disk drive and scanning tracks across `Collect + Protect`, `Extract`, `Detect`, and `Report`, so that I immediately understand what each forensic phase does without reading raw terminal logs.
3. As a forensic examiner, I want to see which deleted files were detected and recovered inside an opening investigation folder, so that recovered evidence stands out clearly from system metadata.
4. As a forensic examiner, I want to click any recovered file (text, image, or PDF) to open an Evidence Dossier Sheet showing its live preview, SHA-256 hash, inode, recovery method (`icat` or `photorec`), file health stamp (`INTACT` or `TRUNCATED`), and **exact disk sector range** (when available), so that I can verify recovered evidence on the spot.
5. As a forensic examiner, I want recovered file sector ranges to highlight visually on the HDD platter diagram (and clicking a highlighted sector arc selects the corresponding recovered file), so that the relationship between disk sectors and recovered files is immediately clear.
6. As a forensic examiner, I want the Reporting panel to clearly separate recovered evidence vs NSRL known-good filtered files, display initial vs final SHA-256 hashes, show `INTEGRITY OK/FAIL` and `Custody Chain Verified`, and let me preview/download `report.pdf` directly in the browser.
7. As a forensic examiner, I want to search and filter the UTC super-timeline (`timeline.csv`) by deleted entries, browser history, and recent files, so that I can reconstruct user activity chronologically.
8. As a forensic examiner, I want to inspect the append-only `custody.jsonl` audit log in the web UI, so that every CLI command and hash entry is transparent and auditable.
9. As a user running locally on WSL 2, I want to select an existing disk image directly from `test_data/` (or enter a local path) without uploading huge files through HTTP, so that large disk images run fast and safely without hitting RAM or upload limits.
10. As a remote tester accessing the Vercel frontend, I want to upload small test disk images (up to 100 MB) over HTTPS to the lab WSL backend via Cloudflare Tunnel, so that anyone can try `disktriage` from their browser.
11. As a user inspecting a previously processed case in `cases/`, I want to reload past cases and replay the 5-act visual explanation without re-running the forensic tools, so that demonstrations remain fast and repeatable.
12. As a team member relying on CLI automation, I want `python run_all.py ...` and all existing unit tests (`test_collect`, `test_protect`, `test_extract`, `test_detect`, `test_report`) to remain 100% intact and passing, so that adding the web app never breaks team deliverables.
13. As a security-conscious developer, I want strict path-traversal validation on every API file-serving route and strict read-only handling of evidence images, so that hostile filenames or query parameters cannot escape `cases/` or modify evidence bytes.
14. As a user on a mobile phone or keyboard-only setup (or with reduced motion enabled), I want responsive layouts, visible keyboard focus, `Escape`-closable dossier sheets, and a reduced-motion toggle, so that the interface stays usable everywhere.

---

## 4. Kontrak Integrasi dengan Repository Saat Ini

Aplikasi web **wajib** membaca dan memakai kontrak yang sudah ada di repository berikut (jangan menduplikasi logika bisnis):

| Path Repository | Peran & Kontrak Eksak |
| :--- | :--- |
| `run_all.py` | `run_pipeline(case_id, image_path, cases_root, expected_hash, copy_image, skip_extract, skip_detect, skip_report)` -> menghasilkan semua file di `cases/<case_id>/`. |
| `disktriage/collect.py` | `EvidenceContext`, `intake_evidence`, `write_manifest` -> `out/manifest.json` (`case_id`, `image_path`, `image_size`, `initial_hashes`, `partitions[]` berisi `index`, `desc`, `start_sector`, `offset_bytes`, `length_sectors`, `fstype`, `block_size`). |
| `disktriage/protect.py` | `CustodyLog`, `hash_file`, `verify_chain`, `export_hashes_csv` -> `custody/custody.jsonl` & `out/hashes.csv` (`path, size, md5, sha1, sha256, source_method, source_inode, ts_utc`). |
| `disktriage/extract.py` | `run_extract(...)` -> `out/timeline.csv`, `out/timeline_mactime.csv`, `out/browser_history.csv`, `out/recent_files.csv`, `out/extract_summary.json`. |
| `disktriage/detect.py` | `run_detect(...)` -> `out/recovered/icat/...`, `out/recovered/photorec/...`, `out/detect_summary.json`. |
| `disktriage/report.py` | `run_report(..., nsrl_path=None)`, `load_inputs(...)`, `load_nsrl(...)`, `classify_recovered(...)` -> `out/report.pdf` + `counts` NSRL. |

---

## 5. Spesifikasi Teknis Per Fase

### Fase 1: Hardening Test & Pelacakan Sektor *Read-Only*

#### 1.1 Perbaikan 2 Bug di `tests/test_detect.py` (Temuan Rafika di WSL Ubuntu)
1. **`test_cli_branches_fls_icat_and_photorec`:** Ganti shebang `#!{sys.executable}` pada stub `fls`, `icat`, dan `photorec` menjadi POSIX shell wrapper yang aman terhadap path berspasi:
   ```sh
   #!/bin/sh
   exec "<quoted sys.executable>" -c '<script>' "$@"
   ```
2. **`test_run_detect_corrupted_filesystem_carving`:** Ganti `_make_sample_jpeg()` menjadi byte **JPEG valid sungguhan** (mis. 1x1 JPEG standar yang memiliki tabel DHT `FF C4` dan bitstream Huffman valid) agar `PhotoRec` asli memvalidasi dan meng-carve-nya tanpa membuang/memotongnya secara berbeda. Untuk verifikasi lintas engine (`PhotoRec` asli vs `python_carver`), pastikan assertion memeriksa pemulihan file valid dengan integritas header/konten yang akurat dan `before == after` pada disk image.

#### 1.2 Penambahan Field Non-Breaking `sector_info` di `disktriage/detect.py`
Setiap entri dalam `detect_summary.json["recovered_files"]` diperkaya dengan objek opsional `sector_info` (diambil 100% *read-only*, **tanpa mengubah 1 byte pun file pulihan**):

```json
"sector_info": {
  "byte_offset": 1051136,
  "start_sector": 2053,
  "end_sector": 2058,
  "sector_count": 6,
  "sector_size": 512,
  "source": "photorec_report_xml",
  "display": "Sector 2053-2058 (offset 1,051,136)"
}
```

Sumber nilai `sector_info` berdasarkan metode pemulihan:
- **`PhotoRec` (Layer 2):** Parse file DFXML `report.xml` yang otomatis ditulis `PhotoRec` di dalam `work_dir/photorec_raw/recup.*/report.xml` memakai `xml.etree.ElementTree` (stdlib). Ambil `<byte_run img_offset="..." len="..."/>` yang cocok dengan nama file hasil carving -> `start_sector = img_offset // 512`, `end_sector = (img_offset + len - 1) // 512`, `source = "photorec_report_xml"`. Jika `report.xml` tidak memuat file tersebut, isi `byte_offset: null`, `display: "Unallocated space (sector unavailable)"`.
- **`python_carver` (Fallback Layer 2):** Gunakan `offset` dan `end` langsung saat carving -> `start_sector = offset // 512`, `end_sector = (end - 1) // 512`, `source = "python_carver_offset"`.
- **`fls -d` + `icat` / `pytsk3` (Layer 1):** Buka metadata inode secara *read-only* lewat `pytsk3` (`fs.open_meta(addr)`):
  - Iterasi atribut data default (`TSK_FS_ATTR_TYPE_DEFAULT` / `TSK_FS_ATTR_TYPE_NTFS_DATA`); jika atribut bertipe *non-resident* dan memiliki *run* pertama (`run.addr > 0`):
    - `sector_size = part.get("sector_size", 512)`
    - `sectors_per_block = max(1, (part.get("block_size") or 512) // sector_size)`
    - `start_sector = int(part["start_sector"]) + int(run.addr) * sectors_per_block`
    - `byte_offset = start_sector * sector_size`
    - `sector_count = max(1, (size + sector_size - 1) // sector_size)`
    - `end_sector = start_sector + sector_count - 1`
    - `source = "pytsk3_data_run"`
  - Jika atribut bertipe *resident* (khas file kecil di NTFS `$MFT`): `byte_offset: null`, `start_sector: null`, `source = "ntfs_mft_resident"`, `display = "NTFS $MFT Resident (inode <inode>)"`.
  - Jika tidak tersedia: `source = "unavailable"`, `display = "Metadata inode <inode> (sector unavailable)"`.
- **Opsional di `disktriage/report.py`:** Tampilkan informasi `sector_info.display` pada tabel Bab 2 `report.pdf` (di kolom `Inode / Sektor`) dengan fallback aman `-` jika `sector_info` tidak ada agar seluruh test lama di `tests/test_report.py` tetap lulus 100%.

---

### Fase 2: Backend FastAPI (`web_app.py`)

#### Dependensi Tambahan (`requirements.txt` atau `requirements-web.txt`)
- `fastapi>=0.115.0`
- `uvicorn[standard]>=0.30.0`
- `python-multipart>=0.0.9` *(wajib untuk file upload `.img` / NSRL di FastAPI)*
- `httpx>=0.27.0` *(untuk `TestClient` pada `tests/test_web_app.py`)*

*(Catatan: Letakkan dependensi web di `requirements-web.txt` agar `requirements.txt` inti tim tetap minimal dan tidak memaksa instalasi paket web jika anggota tim hanya menjalankan CLI.)*

#### Daftar Endpoint REST & SSE
| Method & Path | Fungsi | Detail Kontrak |
| :--- | :--- | :--- |
| `GET /` | Sajikan Frontend Statis (Mode Lokal) | Mengembalikan `web/index.html` beserta aset `web/styles.css`, `web/app.js`, `web/config.js` di `/static/*`. |
| `GET /api/health` | Status Backend & Tool | Mengembalikan `{"status": "ok", "tools": {"pytsk3": bool, "fls": bool, "icat": bool, "mactime": bool, "photorec": bool}, "max_upload_mb": int}`. |
| `GET /api/local-images` | Daftar Disk Image Siap Uji di Server Lab | Memindai `test_data/` (hanya file `.img`, `.dd`, `.raw`, `.E01`) mengembalikan nama, ukuran byte, dan path relatif aman. |
| `GET /api/cases` | Daftar Kasus yang Pernah Diproses | Memindai `cases/` yang memiliki `out/manifest.json` dan mengembalikan ringkasan (`case_id`, `generated_at_utc`, `integrity_ok`, `recovered_count`, `has_report_pdf`). |
| `POST /api/triage/run` | Mulai Job Triage Baru | Mendukung `multipart/form-data`: `case_id` (disanitasi `[A-Za-z0-9_-]+`), salah satu dari `local_image` (path tervalidasi) **atau** `image_file` (upload <= `DISKTRIAGE_MAX_UPLOAD_MB`, default `100` MB), opsional `expected_hash`, opsional `nsrl_file` atau `nsrl_path`. Mengembalikan `202 Accepted` dengan `{"job_id": "...", "case_id": "..."}`. |
| `GET /api/jobs/{job_id}` | Polling Status Job | Mengembalikan status (`queued`, `running`, `completed`, `failed`), tahap aktif (`1..6`), daftar event log tahap, dan `error` jika gagal. |
| `GET /api/jobs/{job_id}/events` | Stream Progres Real-Time (SSE) | Mengirim event `text/event-stream` setiap perpindahan tahap (`collect`, `extract`, `detect`, `protect`, `verify`, `report`, `done`, `error`) untuk menggerakkan animasi 5 babak HDD di frontend secara *real-time*. |
| `GET /api/cases/{case_id}/result` | Payload Lengkap Hasil Kasus | Menggabungkan `manifest.json`, status `verify_chain()` + `integrity_check`, `detect_summary.json` (dengan `sector_info`), klasifikasi NSRL (`evidence` vs `known_good`), `timeline.csv` (dengan filter query opsional `deleted_only`, `search`, `limit`), `browser_history.csv`, `recent_files.csv`, dan ringkasan `custody.jsonl`. |
| `GET /api/cases/{case_id}/recovered/{file_index}/preview` | Preview Aman File Pulihan | Mengembalikan konten file pulihan berdasarkan indeks terverifikasi dari `detect_summary.json` (bukan path mentah dari URL -> nol celah *path traversal*!). Untuk teks: kembalikan UTF-8 terbatas (maks 64 KB); untuk gambar/PDF: kembalikan `FileResponse` dengan `Content-Disposition: inline` dan MIME terbatas (`image/jpeg`, `image/png`, `image/gif`, `application/pdf`, `text/plain`). |
| `GET /api/cases/{case_id}/report.pdf` | Preview / Unduh Laporan PDF | Mengembalikan `cases/<case_id>/out/report.pdf` (`application/pdf`). |

#### Keamanan & Invarian Forensik Backend
1. **CORS Terkendali:** Baca env `DISKTRIAGE_CORS_ORIGINS` (default mengizinkan `http://localhost:8000,http://127.0.0.1:8000`; saat dipakai bersama Vercel tambahkan `https://<nama-app>.vercel.app`).
2. **Proteksi Path Traversal:** Setiap `case_id` wajib lolos regex `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`. Setiap akses file wajib dicek `target.resolve().is_relative_to(allowed_root.resolve())`.
3. **Read-Only Evidence:** File upload disimpan terlebih dahulu ke folder staging sementara dengan permission `0444`, lalu diproses normal lewat `intake_evidence()` dan `run_pipeline()`. Tidak ada endpoint yang boleh memodifikasi file di `evidence/` atau `recovered/`.
4. **Tidak Memecah `run_all.py`:** `web_app.py` memanggil fungsi dari `disktriage.collect`, `protect`, `extract`, `detect`, `report` dengan urutan identik `run_all.py` sambil memancarkan *callback* progres antar tahap (atau menambahkan parameter opsional `progress_callback=None` pada `run_pipeline()` di `run_all.py` yang 100% *backward-compatible*!).

---

### Fase 3: Frontend Modern 1 Halaman Beranimasi (`web/`)

Struktur file statis murni tanpa *build step*:
- `web/config.js` — Satu baris konfigurasi `window.DISKTRIAGE_CONFIG = { API_BASE_URL: "" };` (kosong `""` = *same-origin* saat jalan lokal di FastAPI; ubah ke `"https://<url-cloudflare-tunnel>"` saat di-deploy ke Vercel).
- `web/index.html` — Semantik HTML5 lengkap (`<header>`, `<main>`, `<section>`, `<dialog>` / drawer dossier, ARIA labels, skip-to-content).
- `web/styles.css` — Implementasi penuh token warna, tipografi, grid, *tactical brackets*, material *kraft manila*, *dossier paper*, stempel tinta, animasi CSS, responsif `375px–1440px`, dan `@media (prefers-reduced-motion: reduce)`.
- `web/app.js` — ES6 modular bersih:
  - **HDD Platter & Actuator Renderer (SVG/Canvas):** Menggambar piringan konsentris, *actuator arm*, busur partisi, dan **busur sektor file pulihan nyata** yang dapat di-hover/diklik.
  - **5-Act Animation Controller:** Disinkronkan ke SSE `/api/jobs/{id}/events`, ditambah tombol **Putar Ulang Animasi** pada kasus yang sudah selesai agar dosen dapat melihat ulang urutan `Collect+Protect -> Extract -> Detect -> Dossier -> Report` kapan saja.
  - **Kraft Evidence Folder & Dossier Sheet:** Animasi buka folder kraft, daftar file terhapus (terpisah *Barang Bukti* vs *Known-Good NSRL*), klik 1 file membuka *Evidence Sheet* (preview live teks/gambar/PDF + SHA-256 + inode + **Sector Range** + stempel `INTACT`/`TRUNCATED`).
  - **Workbench Tabs:** Tab `Ringkasan & Partisi`, `File Pulihan & Sektor`, `Timeline UTC & Artefak`, dan `Custody & Report PDF`.

---

### Fase 4: Hosting PC Lab WSL 2 + Cloudflare Tunnel + Vercel

#### 1. Mode Lokal di PC Lab WSL 2 (1 Perintah — Paling Aman untuk Demo di Kampus)
```bash
cd ~/Fordig-FP
source .venv/bin/activate
pip install -r requirements-web.txt
python web_app.py
# Akses dari browser Windows/laptop: http://localhost:8000
```

#### 2. Mode Hosting Publik (Frontend Vercel + Backend PC Lab WSL 2)
- **Di PC Lab WSL 2 (Terminal 1 — Backend FastAPI):**
  ```bash
  DISKTRIAGE_CORS_ORIGINS="https://<app-anda>.vercel.app,http://localhost:8000" \
    uvicorn web_app:app --host 127.0.0.1 --port 8000
  ```
- **Di PC Lab WSL 2 (Terminal 2 — Cloudflare Tunnel HTTPS, Gratis & Tembus Firewall Kampus):**
  ```bash
  # Quick tunnel (langsung dapat URL https://xxxx.trycloudflare.com tanpa domain):
  cloudflared tunnel --url http://127.0.0.1:8000
  # Atau Named Tunnel (jika punya domain tetap agar URL tidak berubah tiap restart)
  ```
- **Di Vercel (Frontend Static Site):**
  - Root Directory: `web`
  - Framework Preset: `Other` (Static HTML/CSS/JS, nol build command)
  - File `web/vercel.json` mengatur header keamanan dasar & routing clean.
  - Update `API_BASE_URL` di `web/config.js` ke URL `https://...` dari `cloudflared` (atau sediakan input pengganti URL API opsional di UI pengaturan lokal agar tidak perlu redeploy jika URL *quick tunnel* berganti!).
- **Catatan WSL 2 (`losetup -P`):** Keterbatasan `losetup -P` di WSL 2 hanya berpengaruh saat *membuat* image MBR dengan `scripts/create_test_images.sh` (bisa diperbaiki dengan `losetup -f --show -o $((2048*512))` seperti catatan Rafika di `README.md`), dan **tidak mengganggu sama sekali** proses pembacaan/analisis image oleh `web_app.py` maupun `run_all.py`.

---

## 6. Testing & Verification Plan

### Automated Verification
1. **Existing Core Suite (`pytest -v`):** Seluruh **25/25 test** (`test_collect`, `test_protect`, `test_extract`, `test_detect`, `test_report`) lulus 100%, termasuk 2 test `test_detect.py` yang diperbaiki pada path berspasi dan `PhotoRec` asli.
2. **Sector Metadata Unit Tests (`tests/test_detect.py`):** Verifikasi `sector_info` terisi akurat dari `python_carver`, `pytsk3` data runs, dan mock `PhotoRec report.xml` (`<byte_run>`), serta tetap aman (`source="unavailable"`) bila tidak ada.
3. **FastAPI API Suite (`tests/test_web_app.py`):** Uji `/api/health`, `/api/local-images`, `/api/triage/run` (local & upload), rejection file > limit, rejection path traversal (`../`), SSE stream selesai sampai `done`, `/api/cases/{id}/result`, preview aman, dan `/api/cases/{id}/report.pdf` (`%PDF`).
4. **CLI Non-Regression:** Pastikan `python run_all.py --case-id verify --image ...` tetap bekerja 100% identik (`INTEGRITY OK`, `Newly hashed recovered files: 0`, `Custody chain verified`).

### Manual UI & Anti-Slop Click-Through Verification
1. Jalankan `python web_app.py`, buka `http://localhost:8000`, cek browser console = `0` error.
2. Uji seluruh alur interaktif: pilih image -> jalankan triage -> amati animasi 5 babak (HDD terbuka -> platter scan -> sektor menyala -> folder kraft terbuka -> klik file membuka dossier & preview -> `report.pdf` terunduh) -> klik **Putar Ulang Animasi** -> uji tab Timeline & filter `deleted=True` -> uji keyboard (`Tab`, `Enter`, `Escape`) -> uji viewport mobile `375px` & desktop `1440px` -> uji `prefers-reduced-motion`.

---

## 7. Out of Scope

- Mengubah atau memperbaiki byte internal file bukti yang rusak di `out/recovered/` (dilarang secara forensik karena merusak hash SHA-256).
- Sistem autentikasi multi-user publik, database SQL eksternal, atau migrasi ke Next.js/Go/Rust.
- Mengunggah atau menyimpan file disk image permanen di cloud Vercel (Vercel hanya melayani file statis `web/`).
- Melakukan `git commit` atau `git push` ke GitHub tanpa persetujuan eksplisit pemilik repo.
