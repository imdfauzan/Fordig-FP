# PRD Update v2 — `disktriage` Web Workbench (Mode Presentasi, Bukti Integritas 0-Bit, Inspector & Revisi Bahasa UI)

Dokumen ini adalah spesifikasi lanjutan (v2) yang dibangun **di atas implementasi v1 (Fase 1–3) yang sudah berjalan dan lulus 34 pengujian**. Seluruh perubahan v2 bersifat **inkremental** — tidak menulis ulang kode v1 dari nol, tidak memodifikasi kontrak CLI `run_all.py`, dan **tidak mengubah file modul inti `disktriage/*.py`** (`collect.py`, `protect.py`, `extract.py`, `detect.py`, `report.py` tetap utuh).

---

## 1. Latar Belakang & Tujuan Update v2

1. **Presentasi 4 Anggota Tim di Depan Dosen (Week 16):** Keempat anggota Kelompok 4 membutuhkan **Mode Presentasi** terpandu (kotak highlight + panah penunjuk) yang menyorot elemen antarmuka aktual untuk menjelaskan peran tiap modul (`Collect + Protect`, `Extract`, `Detect`, `Report`) secara runtut.
2. **Pembuktian Integritas Tanpa Perubahan 1 Bit Pun:** Dosen menekankan pentingnya membuktikan bahwa disk image bukti tidak berubah 1 bit pun sepanjang proses. UI perlu menampilkan bukti perbandingan `Expected Hash` (opsional) vs `Hash Awal (Collect)` vs `Hash Akhir (Protect)`, tombol **Re-Verify Live** (hitung ulang hash langsung di depan dosen), unduhan `verify_report.txt`, serta **Read-Only Hex Inspector** untuk memverifikasi byte mentah di offset asli bukti.
3. **Adaptasi Terukur dari Referensi `diskimageparser.com`:** Mengambil fitur yang benar-benar selaras dengan proyek `disktriage` (Evidence Tree Partisi, Verify Report `.txt`, Read-Only Hex Inspector, Histogram Timeline UTC, Ekspor CSV, Panduan Akuisisi) dan secara tegas menolak fitur di luar skop.
4. **Perbaikan Bahasa UI & Pengaturan:** Menghapus kata hiperbola atau janggal (`Panggung Proses`, `Dossier`, `Babak`, `Tur`, `Arsip Investigasi`) agar lebih lugas dan akademis, serta merapikan form API agar sesuai *best practice* (otomatis memakai `web/config.js` bila disetel, dan menyembunyikan input remote di lipatan opsional).
5. **Transparansi CLI yang Aman:** Memenuhi kebutuhan tim menampilkan perintah CLI tanpa memasang terminal/shell interaktif berbahaya di browser, yaitu lewat **Panel Perintah CLI (Read-Only)** dengan tombol salin.

---

## 2. Pemetaan Skop (Diadopsi vs Out of Scope)

| Fitur / Referensi | Status v2 | Catatan Teknis |
| :--- | :--- | :--- |
| **Revisi Bahasa UI (Anti-Hiperbola)** | **WAJIB** | Bersihkan seluruh istilah dramatis/janggal di `web/index.html`, `web/app.js`, dan panduan. |
| **Mode Presentasi (di Pengaturan)** | **WAJIB** | Toggle di modal Pengaturan (`#prefs`), spotlight + panah penunjuk untuk 4 presenter (Modul A–D). |
| **Panel Bukti Integritas + Live `Re-Verify` + `verify_report.txt`** | **WAJIB** | Adaptasi `2_verify.png` & `contoh_isi_report_verify_fin-wks-07-report.txt` (murni *read-only*). |
| **Evidence Tree Partisi** | **WAJIB** | Adaptasi `1_overview.png` & `6_partisi_1.png` — klik image atau partisi untuk lihat LBA, offset hex, block size. |
| **Read-Only Hex Inspector** | **WAJIB** | Adaptasi `5_hex.png` (versi ringan baca-saja, maks 4 KiB/halaman) + pintasan *"Lihat di Hex"* dari detail file pulihan. |
| **Histogram Aktivitas Timeline UTC + Export CSV** | **WAJIB** | Adaptasi `7_partisi2.png` & `8_partisi3.png` khusus data aktual `timeline.csv` + unduh `timeline.csv` & `hashes.csv`. |
| **Panel Perintah CLI (Read-Only)** | **WAJIB** | Tampilkan perintah `run_all.py` setara + log perintah `fls`/`icat`/`mactime`/`photorec` dari `custody.jsonl` + tombol *Salin*. |
| **Modal Panduan Akuisisi** | **WAJIB** | Adaptasi ringkas `9_how to collect.png` (`dd` Linux/macOS, FTK Imager Windows, `sha256sum`) + tombol *Salin*. |
| **Perapihan Pengaturan API (`<details>`)** | **WAJIB** | Tetap hormati `web/config.js`; lipat form URL/Token ke *Koneksi Remote / Vercel (Opsional)* tertutup default. |
| Video carving / preview `<video>` | **OUT OF SCOPE** | Ditiadakan agar proyek tetap ringan untuk seluruh anggota tim. |
| Konversi & export `.E01` / `.VHD` (`4_export.png`) | **OUT OF SCOPE** | `disktriage` adalah alat triage & recovery, bukan image converter. |
| YARA scan, Windows Registry, EVTX, Prefetch (`7_partisi2.png`) | **OUT OF SCOPE** | Tidak ada di `disktriage/extract.py`; dilarang membuat tampilan palsu. |
| Terminal / shell CLI interaktif di browser | **OUT OF SCOPE** | Berisiko *Remote Code Execution* (RCE); eksekusi CLI tetap di terminal WSL/Linux asli. |

---

## 3. Revisi Bahasa UI (Copywriting Hygiene)

Semua istilah di kolom kiri **wajib** diganti dengan istilah lugas di kolom kanan pada `web/index.html`, `web/app.js`, serta `walktrough/Panduan Web & Hosting WSL.md`. Dilarang menggunakan kata `"panggung"`, `"babak"`, `"tur"`, `"dossier"`, `"arsip investigasi"`, emoji dekoratif, karakter *em dash*, atau bahasa promosi hiperbola.

| Istilah Lama (v1) | Istilah Baru (v2) | Lokasi |
| :--- | :--- | :--- |
| `Panggung Proses` / `PANGGUNG PROSES` | `Alur Proses` | Navbar (`#proses`), label header kartu HDD |
| `Hasil & Dossier` | `Hasil Analisis` | Navbar (`#hasil`), heading section `#hasil` |
| `Dossier` (tahap `04` di rail) | `File Pulihan` | `#rail` item `04` dan `actNames[4]` |
| `Arsip Investigasi` | `Daftar File Pulihan` | `#folder .flap` |
| `Dossier bukti / <case_id>` | `Detail File / <case_id>` | `#sheetType` saat membuka modal file |
| `Lima babak proses` | `Lima tahap proses` | `aria-label` pada `#rail` |
| `Pengaturan API` | `Pengaturan` | Judul dialog `#prefs` |
| `Read-only // SHA-256 Locked` | `Read-only · SHA-256 Terkunci` | `#seal` di visualisasi HDD |

---

## 4. Spesifikasi Ekstensi Backend (`web_app.py`)

Seluruh ekstensi backend berada di `web_app.py` (dan diuji di `tests/test_web_app.py`). **Tidak ada perubahan pada `disktriage/*.py` maupun `run_all.py`.**

### 4.1 Helper Keamanan Eviden Internal (`staged_evidence(case)`)
Untuk endpoint *read-only* yang membaca file disk image (`reverify` dan `hex`), backend **wajib** membatasi lokasi file hanya di dalam direktori bukti milik kasus itu sendiri (`cases/<case_id>/evidence/`):
1. Baca `manifest.json` untuk mendapatkan nama file bukti (`Path(manifest["image_path"]).name`).
2. Resolusi path dengan `inside(inside(case, "evidence"), image_name)` dan pastikan `path.is_file()` serta bukan symlink ke luar direktori.
3. Tolak dengan HTTP `404` jika file bukti tidak ditemukan di `cases/<case_id>/evidence/` (mencegah pembacaan file arbitrer di sistem host meski `manifest.json` dimodifikasi).

### 4.2 Endpoint Baru (Read-Only)

#### A. `POST /api/cases/{case_id}/reverify`
- **Fungsi:** Menghitung ulang MD5, SHA-1, dan SHA-256 dari disk image bukti yang tersimpan di `cases/<case_id>/evidence/` secara langsung (*read-only*, tanpa menulis atau mengubah `custody.jsonl`, `manifest.json`, maupun file bukti).
- **Respons `200 OK`:**
  ```json
  {
    "case_id": "case01",
    "checked_at_utc": "2026-12-17T06:30:00+00:00",
    "image_name": "demo_fat32_deleted.img",
    "image_size": 41943040,
    "initial_hashes": { "md5": "...", "sha1": "...", "sha256": "..." },
    "reverified_hashes": { "md5": "...", "sha1": "...", "sha256": "..." },
    "matches_initial": true,
    "expected_hash_check": null,
    "chain_ok": true,
    "chain_entries": 23,
    "chain_message": "Chain verified (23 entries)",
    "status": "INTEGRITY OK"
  }
  ```
- **Keamanan:** Mematuhi `protect_api` (Bearer token jika `DISKTRIAGE_API_TOKEN` aktif + validasi `Origin` pada `POST` + `X-Content-Type-Options: nosniff` + `Cache-Control: no-store`).

#### B. `GET /api/cases/{case_id}/verify-report.txt`
- **Fungsi:** Menghasilkan laporan verifikasi integritas berformat teks polos (mengadaptasi `Prompt_Pendukung/referensi_www.diskimageparser_com/contoh_isi_report_verify_fin-wks-07-report.txt`) dengan `Content-Type: text/plain; charset=utf-8` dan `Content-Disposition: attachment; filename="<case_id>-verify-report.txt"`.
- **Isi Wajib:**
  - Header: `Generated by disktriage — Disk Image Triage and Recovery` + timestamp UTC ISO-8601.
  - Informasi Kasus: `Case ID`, `Created (UTC)`, `Image file`, `Media size (bytes)`, `Sector size`, `Sector count`, daftar partisi (`Index`, `Filesystem`, `Start LBA`, `Offset Hex`, `Length Sectors`, `Description`).
  - Hasil Verifikasi Hash: `Initial MD5 / SHA-1 / SHA-256`, `Final SHA-256`, `Expected Hash Check` (atau keterangan eksplisit `Not provided — raw image containers (.dd/.img/.raw) do not embed acquisition hashes; initial-to-final SHA-256 integrity verification passed.`), `Integrity Status` (`INTEGRITY OK` / `INTEGRITY FAIL`), dan status rantai `custody.jsonl` (`verify_chain()`).

#### C. `GET /api/cases/{case_id}/hex`
- **Query Params:**
  - `offset: int = Query(0, ge=0)` — posisi byte awal pada file disk image bukti.
  - `length: int = Query(512, ge=1, le=4096)` — jumlah byte yang dibaca (dibatasi maksimal 4096 byte per permintaan agar aman & cepat).
- **Proses:** Membuka `staged_evidence(case)` dengan `open(path, "rb")`, mengecek `offset < image_size` (kembalikan `416` atau `400` jika `offset >= image_size`), `seek(offset)`, lalu `read(length)`.
- **Respons `200 OK`:**
  ```json
  {
    "case_id": "case01",
    "image_name": "demo_fat32_deleted.img",
    "image_size": 41943040,
    "sector_size": 512,
    "offset": 664064,
    "offset_hex": "0x000A2200",
    "sector": 1297,
    "length": 512,
    "hex": "ffd8ffe000104a464946...",
    "ascii": "....JFIF..."
  }
  ```

#### D. `GET /api/cases/{case_id}/export/{artifact}`
- **Allowlist ketat:** `artifact` hanya menerima `"timeline"` (`out/timeline.csv`) atau `"hashes"` (`out/hashes.csv`); nilai lain ditolak dengan HTTP `404`.
- **Respons:** `FileResponse` dengan `media_type="text/csv; charset=utf-8"`, `filename=f"{case_id}-{artifact}.csv"`, dan `content_disposition_type="attachment"`.

#### E. Penambahan Field `cli_commands` pada `GET /api/cases/{case_id}/result`
- Non-breaking (menambah 1 key baru pada JSON respons `/result` yang sudah ada):
  ```json
  "cli_commands": {
    "equivalent_run_all": "python run_all.py --case-id case01 --image test_data/demo_fat32_deleted.img",
    "executed_tools": [
      {
        "ts_utc": "...",
        "action": "detect_cmd",
        "cmd": "fls -r -d -p -o 0 ...",
        "returncode": 0
      }
    ]
  }
  ```
- Gunakan `shlex.quote` hanya bila diperlukan, dan hindari membocorkan path direktori home absolut pengguna untuk perintah `equivalent_run_all` (gunakan nama file atau path relatif `cases/<case_id>/evidence/<image_name>`).

---

## 5. Spesifikasi Upgrade Frontend (`web/`)

Seluruh desain **wajib mempertahankan palet 23 token warna dan 4 keluarga font lokal dari `docs/WEB_GSM.md`**, tetap menggunakan vanilla HTML + CSS + JavaScript + SVG tanpa framework/build step, tetap responsif tanpa *horizontal overflow* di `375px`, `768px`, dan `1440px`, dan tetap kompatibel penuh dengan Bearer Token (`DISKTRIAGE_API_TOKEN`) + polling fallback Cloudflare Quick Tunnel.

### 5.1 Modal Pengaturan (`#prefs`) — Mode Presentasi & Best Practice API
Struktur isi modal `#prefs` disusun ulang menjadi 3 bagian yang jernih:
1. **Mode Presentasi** *(di urutan teratas agar langsung mudah diakses saat demo)*:
   - Deskripsi 1 kalimat: *"Tampilkan panduan sorotan kotak dan panah untuk membantu penjelasan 4 modul di depan dosen."*
   - Tombol utama **`Mulai Mode Presentasi`** (atau **`Hentikan Mode Presentasi`** bila sedang aktif) + 4 tombol cepat untuk langsung melompat ke bagian masing-masing anggota: `A: Collect+Protect`, `B: Extract`, `C: Detect`, `D: Report`.
2. **Engine Server**:
   - Daftar ketersediaan `pytsk3`, `fls`, `icat`, `mactime`, `photorec` dari `/api/health` (seperti v1).
3. **Lipatan Opsional (`<details id="remoteSettings">`) — `Koneksi Server Remote / Vercel (Opsional)`** *(tertutup secara default ketika `base` kosong dan bukan di `*.vercel.app`; otomatis terbuka jika halaman dibuka dari `*.vercel.app` tanpa `API_BASE_URL` di `web/config.js`)*:
   - Catatan singkat: *"Saat web dijalankan lokal di komputer yang sama, biarkan kosong. Untuk server tetap, alamat dapat dipasang langsung di `web/config.js`. Isi di sini hanya jika menghubungkan frontend Vercel ke URL sementara Cloudflare Tunnel."*
   - Form `API Base URL`, `API Token`, dan tombol `Simpan & hubungkan`.

### 5.2 Mode Presentasi (Spotlight + Panah Penunjuk untuk 4 Presenter)
- **Mekanisme Visual:**
  - Overlay *backdrop* redup (`pointer-events: none` di luar kontrol kartu, atau 4 blok gelap mengelilingi bounding rect target) sehingga elemen target yang disorot tetap tajam, diberi bingkai highlight amber (`--accent-amber`), dan terhubung dengan **konektor garis + panah SVG** dari kartu penjelasan ke elemen target.
  - Posisi kartu & panah dihitung dinamis dari `getBoundingClientRect()`, otomatis menyesuaikan arah (atas/bawah/kiri/kanan) agar **tidak menutupi elemen target** maupun keluar viewport (termasuk mobile 375px), dan diperbarui saat `scroll` atau `resize`.
  - Mematuhi `prefers-reduced-motion` dan tombol toggle `Animasi` (`html.still`).
- **Struktur 9 Langkah Presentasi (4 Peran Modul):**
  1. **Modul 1–2: Collect & Protect (Orang A)** — Target `#triage` (`#intake` atau `#session`): menjelaskan cara membuka bukti secara *read-only*, staging `chmod 0444`, serta mengapa `Expected Hash` opsional untuk raw image (`.dd`/`.img`).
  2. **Modul 1–2: Collect & Protect (Orang A)** — Target `#summary` (Evidence Tree Partisi): menjelaskan pembacaan struktur partisi MBR/GPT melalui `pytsk3` dan perbedaan satuan `start_sector` vs `offset_bytes`.
  3. **Modul 1–2: Collect & Protect (Orang A)** — Target `#integrityProof` (Panel Bukti Integritas & tombol `Re-Verify Live`): menjelaskan pembuktian 0 bit berubah (`Hash Awal == Hash Akhir`), verifikasi langsung, dan rantai hash `custody.jsonl`.
  4. **Modul 3: Extract (Orang B)** — Target `#timeline` (Ringkasan Artefak & Histogram UTC): menjelaskan penggabungan timeline MACB filesystem, riwayat browser, dan file terbaru dalam zona waktu UTC.
  5. **Modul 3: Extract (Orang B)** — Target `#timeline` (Filter & Ekspor CSV): menjelaskan penyaringan aktivitas file terhapus, pencarian kata kunci, dan ekspor `timeline.csv`.
  6. **Modul 4: Detect (Orang C)** — Target `#proses` (Visualisasi HDD & Sektor) dan `#folder`: menjelaskan bahwa proses recovery hanya menyalin byte keluar ke `out/recovered/` tanpa menulis balik ke disk image bukti.
  7. **Modul 4: Detect (Orang C)** — Target `#files` (Daftar File Pulihan & tombol Hex): menjelaskan 2 lapis pemulihan (`fls -d`/`icat`/`pytsk3` berbasis metadata vs `PhotoRec`/signature carving di *unallocated space*), pemeriksaan keutuhan tanpa ubah byte, serta pembuktian offset di Hex Inspector.
  8. **Modul 5: Report (Orang D)** — Target `#audit` (Filter NSRL & Laporan PDF/TXT): menjelaskan pemisahan file sistem *known-good* lewat NSRL, pembuatan `report.pdf`, dan `verify_report.txt`.
  9. **Modul 5: Report (Orang D)** — Target `#cliLog` (Panel Perintah CLI Read-Only): menjelaskan bagaimana setiap proses web dapat direproduksi secara identik di terminal lewat perintah `run_all.py` dan log perintah yang tercatat di `custody.jsonl`.
- **Kontrol & Aksesibilitas:**
  - Kartu presentasi menampilkan: lencana peran (`Modul 1–2: Collect & Protect (Orang A)`), nomor langkah (`1 / 9`), judul singkat, penjelasan 2–3 kalimat lugas, baris pintasan lompat (`A | B | C | D`), tombol `Sebelumnya`, `Lanjut`, dan `Tutup (Esc)`.
  - Jika belum ada kasus yang dibuka saat melompat ke langkah 2–9, kartu tetap tampil rapi menyorot bagian `#riwayat` atau `#intake` dengan catatan *"Buka kasus dari Riwayat Kasus atau jalankan 1 disk image terlebih dahulu untuk melihat data pada langkah ini."*
  - Mendukung `ArrowRight` / `ArrowLeft` / `Escape`.

### 5.3 Upgrade Panel & Tab Hasil Analisis (`#hasil`)
1. **Tab 1 — Ringkasan & Partisi (`#summary`):**
   - **Evidence Tree Partisi (Interaktif):** daftar klik-pilih di sisi kiri (`Disk Image` + tiap partisi `p0`, `p1`, ...) dan panel detail properti di sisi kanan (`Nama File`, `Ukuran`, `Skema/Deskripsi`, `Filesystem`, `Start LBA / Sektor`, `Offset Byte + Hex 0x...`, `Jumlah Sektor`, `Block Size`, serta tombol **`Lihat di Hex`** yang membuka Hex Inspector di offset partisi tersebut).
   - **Panel Bukti Integritas (`#integrityProof`):** perbandingan jelas dalam kartu/tabel:
     - `Expected Hash (Opsional)` — menampilkan cocok/tidak cocok, atau catatan lugas *"Tidak diisi — container raw (.dd/.img/.raw) tidak menyimpan hash akuisisi di dalam file; integritas tetap dijamin oleh perbandingan SHA-256 Awal vs Akhir."*
     - `MD5 / SHA-1 / SHA-256 Awal (Collect)` + tombol **Salin**.
     - `SHA-256 Akhir (Protect)` + status **`INTEGRITY OK`** / **`INTEGRITY FAIL`** (0 bit berubah).
     - Tombol **`Re-Verify Sekarang`** (memanggil `POST /api/cases/{case_id}/reverify` dan menampilkan timestamp UTC hasil pengecekan ulang langsung di depan dosen).
     - Tombol **`Unduh verify_report.txt`** (memanggil `GET /api/cases/{case_id}/verify-report.txt` via `fetch` + `Blob` agar kompatibel token).
2. **Tab 2 — File Pulihan & Sektor (`#files`):**
   - Tampilkan kolom `Offset Hex` (`0x...`) atau sub-label offset hex bersama rentang sektor, plus tombol aksi **`Hex`** (buka Hex Inspector di `byte_offset` file tersebut bila tersedia) dan tombol **`Detail`** (buka modal Detail File `#sheet`).
   - Di dalam modal **Detail File (`#sheet`)**, tambahkan tombol **`Lihat di Hex Inspector`** (aktif bila `sector_info.byte_offset != null`).
3. **Tab 3 — Timeline UTC & Artefak (`#timeline`):**
   - **Kartu Ringkasan Artefak Aktual:** jumlah baris `Timeline UTC`, `Entri Terhapus`, `Riwayat Browser`, dan `File Terbaru`.
   - **Histogram Aktivitas UTC:** grafik batang ringan (HTML/CSS/SVG murni, maksimal 16–24 bucket waktu otomatis berdasarkan rentang timestamp `min..max` aktual di `timeline.csv`). Klik batang untuk memfilter tabel timeline ke rentang waktu bucket tersebut + tombol `Reset rentang`. Sembunyikan atau tampilkan pesan singkat bila timeline kosong / hanya memiliki 1 timestamp.
   - Tombol **`Unduh timeline.csv`** (via `/api/cases/{case_id}/export/timeline`).
4. **Tab 4 — Custody, CLI & Report (`#audit`):**
   - Tetap memuat ringkasan verifikasi rantai `custody.jsonl`, tabel jumlah aksi, daftar entri paginasi `/custody`, tombol `Preview report.pdf`, `Unduh report.pdf`, `Unduh verify_report.txt`, dan `Unduh hashes.csv`.
   - **Panel Perintah CLI (Read-Only) (`#cliLog`):**
     - Blok `Perintah Reproduksi CLI` (`equivalent_run_all`) dengan tombol **`Salin`**.
     - Daftar perintah aktual yang dieksekusi modul (`extract_cmd`, `detect_cmd` dari `cli_commands.executed_tools`, menampilkan timestamp UTC, kode keluar, dan perintah lengkap dengan tombol **`Salin`**), atau keterangan jujur bila kasus berjalan penuh lewat pustaka Python `pytsk3` tanpa memanggil biner CLI eksternal.
5. **Tab 5 — Hex Inspector (`#hex`, atau Modal/Tab Read-Only):**
   - Ditambahkan sebagai tab ke-5 (`Hex Inspector`) di `#hasil` agar mudah dijelajahi langsung maupun dilompati dari Evidence Tree / Detail File!
   - Kontrol: input `Loncat ke Offset (hex 0x... atau desimal)`, tombol `Loncat`, `Sebelumnya (-512 B)`, `Berikutnya (+512 B)`, pemilih ukuran baca (`256 B / 512 B / 1024 B`), indikator `Offset Hex`, `Nomor Sektor`, dan lencana `Read-only`.
   - Menampilkan tabel 16 byte per baris (`Offset 8-digit hex` | `16 pasangan hex` | `ASCII printable`).
   - Semua permintaan lewat `request(urlCase(current) + '/hex?...')` (mendukung Bearer Token).

### 5.4 Modal Panduan Akuisisi (`#collectGuide`)
- Tombol kecil **`Panduan Akuisisi`** diletakkan rapi di area kanan atas `#intake` (atau di sebelah status API pada top-bar).
- Isi modal ringkas dengan tab OS:
  - **Linux (`dd` + `sha256sum`)**: perintah `lsblk`, `sudo dd if=/dev/sdX of=~/triage/disk.dd bs=4M status=progress`, dan `sha256sum ~/triage/disk.dd`.
  - **Windows (FTK Imager)**: langkah singkat *Create Disk Image -> Physical Drive -> Raw (dd)* + centang *Verify images after they are created*.
  - **macOS (`dd` + `shasum`)**: perintah `diskutil list external`, `unmountDisk`, `dd`, dan `shasum -a 256`.
  - Setiap blok perintah memiliki tombol **`Salin`**, dilengkapi peringatan forensik agar tidak menyimpan hasil image ke disk target yang sedang diakuisisi.

---

## 6. Kriteria Penerimaan (Acceptance Criteria)

1. **Zero Regression:** Seluruh 34 pengujian v1 (`test_collect`, `test_detect`, `test_extract`, `test_protect`, `test_report`, `test_web_app`) + unit test baru untuk endpoint v2 (`reverify`, `verify-report.txt`, `hex`, `export`, `cli_commands`) lulus 100%, dan CLI `python run_all.py` tetap identik.
2. **Zero Bit Change:** SHA-256 file disk image bukti tetap identik sebelum triage, sesudah triage, dan sesudah pemanggilan `POST /reverify` + `GET /hex` berkali-kali; `custody.jsonl` tetap valid (`verify_chain().valid == True`).
3. **Copywriting Clean:** Grep di `web/index.html` dan `web/app.js` menghasilkan **0 kemunculan** kata `panggung`, `babak`, `dossier`, `arsip investigasi`, karakter em dash (`—`), maupun emoji dekoratif.
4. **Mode Presentasi Berfungsi Penuh:** Dapat dinyalakan dari modal **Pengaturan**, menyorot ke-9 target langkah across Modul A–D dengan kotak highlight & panah, tidak keluar viewport, dan bisa ditutup lewat `Esc`.
5. **Responsivitas & Keamanan:** 0 horizontal overflow di `375px`, `768px`, dan `1440px`; 0 error konsol Chromium; 0 `innerHTML` dengan data dinamis; seluruh endpoint v2 mematuhi `DISKTRIAGE_API_TOKEN` dan path containment ketat di dalam `cases/<case_id>/`.
6. **Terbukti pada 3 Dataset Eksternal Nyata:** Berhasil menjalankan alur lengkap pada `nist_L0_Graphic.dd`, `dftt_7_undel_ntfs.dd` (+ `nist_L0_Documents.dd`), dan `dftt_11_carve_fat.dd` dengan bukti `INTEGRITY OK` dan `CUSTODY CHAIN VERIFIED`.
