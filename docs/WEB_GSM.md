# Graphic Standard Manual (GSM) & Motion System: `disktriage` Web Workbench

Dokumen ini adalah panduan desain visual, tipografi, komponen, dan koreografi animasi resmi untuk aplikasi web **`disktriage` (Disk Image Triage and Recovery)** — Kelompok 4 Digital Forensics (`ET234712`).

---

## 1. Design Direction Summary

- **Aesthetic Name:** *Tactical Platter Workbench + Forensic Dossier*
- **Dominant Tones (Maksimal 2, menyatu secara naratif):**
  1. **Tactical Dark Forensic Hardware Workbench** (cangkang aplikasi utama: terinspirasi dari `HardDisk.png`, `wreckit.id`, dan `diskimageparser.com/en`).
  2. **Tactile Investigation Dossier** (momen pembukaan hasil recovery: terinspirasi dari 4 referensi folder investigasi *kraft manila* & lembar arsip `TOP SECRET` di `Prompt_Pendukung/Inspirasi/`).
- **Differentiation Anchor:** Jika logo dan nama `disktriage` dihapus, antarmuka ini tetap langsung dikenali lewat **Piringan Harddisk (HDD Platter) & Read/Write Actuator Arm interaktif** yang memindai busur sektor nyata sesuai tahap pipeline, lalu secara visual membuka **Folder Arsip Kraft** berisi dokumen hasil pemulihan lengkap dengan nomor sektor dan stempel keutuhan.
- **Target Experience (3 Detik Pertama):** Terlihat seperti instrumen laboratorium forensik yang presisi, tenang, dapat dipercaya, dan langsung memperlihatkan alur kerja sistem (`Collect + Protect -> Extract -> Detect -> Report`) tanpa jargon yang membingungkan.
- **Antislop Design Dials:**
  - `ENERGY: 2` (Tegas, teknis, profesional, tidak berisik)
  - `RHYTHM: 3` (Komposisi antar-seksi bervariasi: hero interaktif -> panggung animasi HDD & dossier -> workbench tab hasil)
  - `MOTION: 3` (Koreografi animasi 5 babak berbasis progres nyata; **dilarang** animasi *pulse/float* tak berujung tanpa pemicu)
- **DFII Evaluation:** Aesthetic Impact `5` + Context Fit `5` + Feasibility `4` + Performance Safety `4` - Consistency Risk `2` = **`16/19` (Excellent)**

### Referensi Visual Sumber (`Prompt_Pendukung/Inspirasi/` & Web)
| Referensi | Elemen yang Diadaptasi (Konseptual, Bukan Plagiat) |
| :--- | :--- |
| `Prompt_Pendukung/Inspirasi/HardDisk.png` | Geometris piringan HDD brushed metal, poros (*spindle*), lengan baca (*actuator arm*), nuansa baja-obsidian. |
| `https://www.diskimageparser.com/en` | Busur radial skala sektor di latar hero, headline serif elegan, dropzone `.IMG / .DD / .RAW / .E01` terpusat, kartu langkah bernomor amber. |
| `https://wreckit.id/` | Kanvas obsidian matte gelap, aksen taktis amber-oranye, sudut *bracket* teknis presisi (`2px`), label metadata monospace terstruktur. |
| `Paper Kraft Secret Folder Mockup PSD.png`, `Top Secret File Mockup Design.png`, `Top Secret Investigation File Folder Mockup.png`, `open file.png` | Folder arsip *kraft manila*, kertas dokumen arsip, klip kertas/penanda file, *health meter* bergaya cetak, dan stempel tinta merah/hijau untuk status forensik. |

---

## 2. Color System & Contrast Tokens (WCAG AA Terverifikasi)

Semua warna wajib didefinisikan lewat CSS Custom Properties di `:root`. Palet dibatasi secara disiplin (basis netral gelap + 1 aksen utama amber + pasangan material kraft/kertas khusus area dossier + 2 warna status semantik).

```css
:root {
  /* === Tactical Workbench Shell (Dark Matte) === */
  --bg-canvas: #0f1114;        /* Latar utama halaman */
  --bg-surface: #171a1f;       /* Panel, tabel, dropzone */
  --bg-elevated: #1f242c;      /* Baris hover, header tabel, modal shell */
  --border-hairline: #2a303b;  /* Garis batas presisi 1px */
  --border-strong: #3e4756;    /* Garis aktif / bracket taktis */

  --text-primary: #eae6df;     /* Teks utama (warm off-white, ~15.8:1 di atas canvas) */
  --text-secondary: #adb5c2;   /* Teks sekunder / keterangan (~8.4:1 di atas surface) */
  --text-muted: #8a93a2;       /* Label metadata (~5.5:1 di atas surface, lolos AA) */

  /* === Primary Tactical Accent (Dipakai HANYA di titik fokus!) === */
  --accent-amber: #e68a2e;     /* Primary CTA, kepala baca HDD, tahap aktif */
  --accent-amber-hover: #f09a42;
  --accent-amber-soft: rgba(230, 138, 46, 0.14);
  --accent-ink: #0f1114;       /* WAJIB teks gelap di atas tombol amber (~7.8:1 AAA!) */

  /* === Tactile Investigation Dossier (Area Reveal & Evidence Sheet) === */
  --kraft-folder: #c9a97e;     /* Kulit folder investigasi manila */
  --kraft-folder-dark: #a88659;/* Lipatan belakang & tab folder */
  --dossier-paper: #efe6d5;    /* Lembar dokumen bukti arsip */
  --dossier-rule: #cfc2aa;     /* Garis cetak pada lembar arsip */
  --dossier-ink: #1a1714;      /* Teks utama di atas kertas dossier (~14.7:1 AAA!) */
  --dossier-ink-muted: #524a3f;/* Sub-label pada kertas dossier (~7.1:1 AA!) */

  /* === Forensic Semantic Status === */
  --status-ok-dark: #34c77b;   /* INTEGRITY OK / INTACT di atas panel gelap (~8.5:1) */
  --status-ok-paper: #166534;  /* Stempel INTACT di atas kertas dossier (~6.1:1) */
  --status-warn-dark: #f2b441; /* WARNING / SKIPPED / NSRL UNLOADED di panel gelap */
  --status-err-dark: #f26b63;  /* INTEGRITY FAIL / DELETED / CORRUPTED di panel gelap (~5.8:1) */
  --status-err-paper: #a62620; /* Stempel CORRUPTED / DELETED di atas kertas dossier (~5.6:1) */
}
```

### Aturan Penggunaan Warna (Purpose-Gate)
1. **Dilarang** menaruh teks putih (`#ffffff`) di atas tombol `--accent-amber` (`#e68a2e`) karena rasio kontrasnya di bawah 4.5:1; selalu gunakan `--accent-ink` (`#0f1114`).
2. **Dilarang** menggunakan gradien biru-ungu, *neon cyan*, *mesh rainbow*, atau *glow* di banyak kartu sekaligus. Efek cahaya lembut (*amber radial highlight*) hanya diizinkan pada **1 titik**: busur sektor aktif di piringan HDD.
3. Material **Kraft Manila (`#c9a97e`)** dan **Dossier Paper (`#efe6d5`)** hanya digunakan pada **Folder Bukti Pulihan** dan **Lembar Detail Dokumen Pulihan** agar kontras naratif antara "mesin pemindai" dan "berkas bukti" terasa kuat.

---

## 3. Typography System

Pemilihan huruf didasarkan pada karakter forensik editorial dan taktis (bukan default AI Inter/Space Grotesk/JetBrains Mono):

| Peran | Font Family | Weight & Ukuran | Alasan Karakter |
| :--- | :--- | :--- | :--- |
| **Display Hero** | `'Instrument Serif', Georgia, serif` | 400 (Regular & Italic), `clamp(2.25rem, 4.5vw, 3.75rem)`, `line-height: 1.08` | Memberi wibawa investigatif & editorial ala `diskimageparser.com/en` yang langsung membedakan dari template developer biasa. |
| **Tactical Labels & Stamps** | `'Barlow Condensed', sans-serif` | 600–700, `0.85rem`–`1.25rem`, uppercase, `letter-spacing: 0.08em` | Tegas dan padat untuk judul babak, tab folder, dan stempel `INTACT` / `DELETED` / `INTEGRITY OK` ala `wreckit.id`. |
| **Body & Controls** | `'IBM Plex Sans', system-ui, sans-serif` | 400–600, `0.9375rem` (15px), `line-height: 1.55` | Keterbacaan tinggi untuk tabel, penjelasan prosedur Bahasa Indonesia, dan form kontrol. |
| **Forensic Data** | `'IBM Plex Mono', ui-monospace, monospace` | 400–500, `0.8125rem` (13px) | Khusus data teknis sejati: hash MD5/SHA-1/SHA-256, `start_sector` - `end_sector`, `inode`, offset byte, dan timestamp UTC. **Bukan** untuk judul hero. |

---

## 4. Layout, Spacing, Radii & Elevation

- **Max Container Width:** `1280px` dengan padding horizontal responsif `clamp(16px, 3vw, 36px)`.
- **Border Radius (Tegas & Konsisten, R-11):**
  - Shell panel, tombol, input, tabel: `2px` hingga `4px` (presisi instrumen forensik; **dilarang** menjadikan semua komponen berbentuk pil `9999px`).
  - Folder kraft & sudut tab berkas: `4px` pada ujung luar.
  - Badge status ringkas: `2px` kotak taktis (bukan kapsul AI dengan titik berkedip).
- **Tactical Corner Brackets:** Aksen garis siku tipis `8px x 8px` (`--border-strong`) digunakan selektif pada panggung utama HDD Platter dan kotak status integritas utama saja (maksimal 2 area fokus).
- **Shadow (R-12):** Sebagian besar panel duduk datar (*flat*) dengan border `1px solid var(--border-hairline)`. Bayangan hanya dipakai pada **2 lapisan elevasi nyata**: (1) Folder Kraft & Lembar Dossier yang melayang saat dibuka, dan (2) Modal/Drawer *Evidence Sheet*.
- **Spacing Scale:** `4, 8, 12, 16, 24, 32, 48, 64px`. Variasikan ruang napas antar seksi (hero lega -> panggung animasi terfokus -> workbench tabel rapat dan terstruktur).

---

## 5. Koreografi Animasi 5 Babak (Harddisk -> Folder -> Recovery -> Report)

Setiap animasi **wajib memiliki tujuan edukatif & UX yang jelas (R-19)**: menjelaskan secara visual apa yang sedang dikerjakan modul A, B, C, dan D pada disk image secara *real-time* (disinkronkan dengan event SSE backend, plus mode **Putar Ulang / Simulasi Langkah** setelah proses selesai).

```mermaid
stateDiagram-v2
    [*] --> Idle: Disk Image Belum Dipilih
    Idle --> Act1_CollectProtect: Klik "Jalankan Triage"
    Act1_CollectProtect --> Act2_Extract: Manifest & SHA-256 Awal Siap
    Act2_Extract --> Act3_Detect: Timeline UTC & Artefak Selesai
    Act3_Detect --> Act4_DossierReveal: File Terhapus & Sektor Ditemukan
    Act4_DossierReveal --> Act5_ReportVerify: INTEGRITY OK & report.pdf Terbit
    Act5_ReportVerify --> InspectFile: User Klik File di Folder Kraft
    InspectFile --> Act5_ReportVerify: Tutup Lembar Dossier (Esc / Klik Tutup)
```

| Babak | Modul Terkait | Visual & Gerakan Spesifik | Durasi & Pemicu |
| :--- | :--- | :--- | :--- |
| **Idle (Siaga)** | — | Ilustrasi vektor SVG/Canvas **Harddisk tertutup rapi** dengan sudut *bracket* taktis & skala radial sektor redup di belakangnya. Tidak ada *loop* melayang/berkedip. | Statis hingga pengguna memilih image/sample. |
| **Babak 1: Collect + Protect** | Orang A (`collect.py`, `protect.py`) | **Tutup logam HDD bergeser terbuka** (`650ms cubic-bezier(0.22, 1, 0.36, 1)`), memperlihatkan piringan (*platter*) dan poros (*spindle*) yang mulai berputar lembut. *Actuator arm* bergerak ke **sektor terluar (MBR/GPT)** lalu menampilkan cincin partisi (`FAT32`/`NTFS`/`EXT4`) dan kunci stempel **`READ-ONLY // SHA-256 LOCKED`**. | Aktif saat event SSE `stage=collect`. |
| **Babak 2: Extract** | Orang B (`extract.py`) | *Actuator arm* menyapu *track* sistem file; muncul **node struktur folder** (`/`, `/docs/`, browser/recent) dan aliran baris *timeline* UTC di panel samping yang menghitung jumlah event terdeteksi. | Aktif saat event SSE `stage=extract`. |
| **Babak 3: Detect (Recovery + Carving)** | Orang C (`detect.py`) | **Sapuan 2 fase pada piringan HDD:**<br/>(a) Sapuan amber untuk `fls -d / icat` (metadata terhapus).<br/>(b) Sapuan terputus (*unallocated scan*) untuk `PhotoRec` (*carving*).<br/>Setiap kali file terhapus ditemukan, **busur sektor nyata (`start_sector` - `end_sector`) menyala di piringan HDD** dan label sektor muncul (mis. `SEC 2053-2058`). | Aktif saat event SSE `stage=detect`. |
| **Babak 4: Recovery Dossier Reveal** | Orang C + D | Setelah pemindaian selesai, piringan berhenti di posisi parkir, lalu **Folder Investigasi Kraft Manila** bergeser masuk dan **flap depannya terbuka** (`500ms`), memunculkan daftar berkas hasil pulihan yang keluar sedikit dari lipatan folder. Saat pengguna **mengklik salah satu file**, muncul **Lembar Dossier Bukti** bertekstur kertas arsip berisi preview asli (gambar/teks/PDF), `SHA-256`, `inode`, **nomor sektor & offset byte**, metode (`icat`/`photorec`), serta animasi **stempel tinta** (`INTACT` hijau atau `TRUNCATED / CORRUPTED` merah). | Aktif saat `stage=detect_done` & interaktif kapan saja saat klik file. |
| **Babak 5: Protect Final + Report** | Orang A + D (`report.py`) | Lencana verifikasi akhir **`INTEGRITY OK`** (SHA-256 awal = akhir) & **`CUSTODY CHAIN VERIFIED`** terpasang; filter **NSRL** memisahkan baris *Known-Good* vs *Barang Bukti*; tombol **Preview & Unduh `report.pdf`** menyala aktif. | Aktif saat event SSE `stage=report` selesai. |

### Aturan Aksesibilitas Gerakan (`prefers-reduced-motion`)
- Ketika `@media (prefers-reduced-motion: reduce)` aktif (atau pengguna menekan tombol toggle **"Matikan Animasi"**), seluruh transisi diganti perubahan *opacity* instan (`<= 120ms`) dan diagram HDD tetap menampilkan peta sektor statis yang dapat diklik tanpa rotasi piringan.

---

## 6. Komponen Utama & Required UI States (R-27)

1. **Top Navigation Bar (R-24):** Hanya berisi tautan ke bagian yang **benar-benar ada** (`Triage`, `Panggung Proses`, `Hasil & Dossier`, `Riwayat Kasus`) + indikator status koneksi Backend API nyata (hijau `API Online` / merah `API Offline` saat terputus). Tanpa tombol palsu.
2. **Input Panel Dual-Mode:**
   - Tab **Image Lokal Server** (dropdown dari `GET /api/local-images`, mis. `test_data/*.img` + input path manual).
   - Tab **Upload Disk Image** (drag-and-drop `.img/.dd/.raw`, tampilkan batas ukuran jujur `Maks. 100 MB untuk mode tunnel`).
   - Field opsional `Case ID`, `Expected Hash`, dan pilihan file/path **NSRL**.
3. **Interactive HDD Platter + Sector Inspector:**
   - Hover/klik busur sektor menyala pada piringan HDD menyorot baris file pulihan yang bersangkutan di Folder Dossier, dan sebaliknya (hover baris file menyorot sektornya di piringan!).
4. **4 State Wajib di Setiap Area Data:**
   - **Empty State:** Menjelaskan kondisi kosong dan aksi berikutnya (contoh: *"Belum ada kasus dipilih. Pilih image uji dari server lab atau unggah file `.img` untuk memulai triage."*).
   - **Loading / Running State:** Menampilkan tahap aktif real-time (`[1/6] Collect` .. `[6/6] Report`) beserta log langkah singkat.
   - **Error State:** Menjelaskan penyebab kegagalan secara manusiawi (mis. backend WSL belum dijalankan, file >100 MB, atau path tidak ditemukan) + tombol coba ulang.
   - **Populated State:** Data nyata dari `manifest.json`, `detect_summary.json`, `timeline.csv`, `hashes.csv`, `custody.jsonl`, dan `report.pdf`.

---

## 7. Anti-Slop Delivery Gate (Wajib Lolos Sebelum Selesai)

- [ ] Tidak ada *em dash* (`—`) pada seluruh teks UI yang ditulis di HTML/JS (R-02).
- [ ] Tidak ada emoji dekoratif di judul, tombol, atau badge (R-04).
- [ ] Semua kontras teks lolos WCAG AA (>= 4.5:1 teks normal, >= 3:1 teks besar), termasuk teks gelap `#0f1114` di atas tombol amber `#e68a2e` (R-25).
- [ ] Tidak ada angka/statistik palsu, testimoni palsu, atau *fake terminal* dekoratif (R-17, R-18, R-36, R-38).
- [ ] Setiap tombol, tab, modal dossier, dan tautan navigasi berfungsi penuh dan dapat diakses dengan keyboard (`Tab`, `Enter`, `Escape`) serta memiliki indikator `:focus-visible` yang jelas (R-24, R-26, R-32).
- [ ] Layout responsif di viewport mobile `375px`, tablet `768px`, dan desktop `1440px` tanpa *horizontal overflow* (R-03).
- [ ] Mendukung `@media (prefers-reduced-motion: reduce)` dan tidak ada animasi *pulse/float* tak berujung saat idle (R-19).
