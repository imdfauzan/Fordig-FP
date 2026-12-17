# Panduan web disktriage di WSL 2 dan Vercel

Untuk demo di kelas, jalankan semuanya di PC lab. Jika perlu akses jarak jauh, Vercel hanya menyajikan isi `web/`. Browser mengirim permintaan dan unggahan langsung ke FastAPI lewat HTTPS. Pemrosesan dan hasil tetap di PC lab. Gunakan image latihan yang boleh ditransmisikan melalui Cloudflare.

## 1. Siapkan Ubuntu di WSL 2

Buka PowerShell dan periksa kolom VERSION. Gunakan nama distro Ubuntu yang tercantum.

```powershell
wsl -l -v
wsl -d Ubuntu
```

Di Ubuntu, buka direktori proyek. Gunakan lingkungan Python Linux di dalam WSL.

```bash
cd ~/Fordig-FP
sudo apt update
sudo apt install -y python3-venv python3-pip python3-dev build-essential libtsk-dev sleuthkit testdisk dosfstools mtools
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-web.txt
python -m pip check
python web_app.py
```

Untuk sesi berikutnya cukup aktifkan `.venv` dan jalankan `python web_app.py`. Pertahankan satu proses Uvicorn karena antrean dan log progres berada di memori. Jangan hentikan server ketika ada kasus yang berjalan.

## 2. Coba di browser Windows

1. Buka [halaman lokal](http://127.0.0.1:8000/) yang disajikan oleh FastAPI. Pada localhost dan alamat loopback, web memakai API dari alamat dan port yang sama. Untuk demo lokal tanpa token, jalankan server terbatas ke loopback dan pastikan tunnel ditutup.
2. Periksa **API Online** dan daftar engine di Pengaturan. [Health](http://127.0.0.1:8000/api/health) menampilkan ketersediaan alat dan batas unggahan. Jika PhotoRec tidak ditemukan, Detect memakai Python carver. Jika fls atau icat tidak tersedia, Detect menggunakan pytsk3.
3. Pilih **Image Lokal Server** untuk image besar yang sudah ada di `test_data/`. Path manual juga dibatasi ke folder tersebut. **Upload Disk Image** mengirim satu file ke server. Format utama adalah `.img`, `.dd`, dan `.raw`. Dukungan `.E01` bergantung pada engine yang terpasang.
4. Buka **Opsi lanjutan** untuk mengisi Case ID unik, hash pembanding MD5, SHA-1 atau SHA-256, dan satu sumber NSRL. Pilih file atau path di `test_data/` berformat TXT, CSV, DB, atau SQLite. ID kosong dibuat otomatis. ID lama ditolak dengan HTTP 409, termasuk ID pekerjaan gagal.
5. Tekan **Mulai Triage**. **Alur Proses** mengikuti progres dari server. Hasil baru diminta setelah pekerjaan selesai. Klik penanda sektor pada piringan atau nama file di folder untuk membuka **Detail File**. Posisi sudut mengikuti sektor logis image. Jarak radial memisahkan penanda. Entri tanpa koordinat tetap bisa dibuka melalui daftar.
6. Di **Hasil Analisis**, periksa hash awal dan akhir, saring timeline UTC, buka entri custody, lalu lihat atau unduh PDF. Pratinjau teks terbatas 64 KiB. Gambar dan PDF hingga 10 MiB dapat ditampilkan langsung jika browser mendukungnya. File lain hanya bisa diunduh. Hindari membuka file pulihan yang tidak dipercaya di luar lingkungan terisolasi.
7. **Riwayat Kasus** membuka kembali hasil di `cases/`. **Putar Ulang Animasi** memakai data yang sudah dimuat tanpa menjalankan ulang pipeline. Ringkasan, PDF, dan entri custody tersimpan di disk. Log progres langsung berakhir saat proses server berhenti.

## 3. Mode Presentasi untuk Kelompok 4

Buka **Pengaturan** lewat ikon roda gigi. Tekan **Mulai Mode Presentasi** untuk mulai dari langkah 1 atau pilih pintasan anggota. Kartu akan membuka tab yang sesuai, menggulir halaman, dan mengarahkan panah ke bagian yang perlu dijelaskan. Jika belum ada hasil pada langkah 2–9, pilih ID di **Riwayat Kasus** atau jalankan satu image. Langkah yang dipilih akan muncul lagi setelah kasus siap.

| Pintasan | Langkah | Yang ditunjukkan penyaji |
|---|---|---|
| **A: Collect + Protect** | 1–3 | Tunjukkan salinan bukti berizin `0444`, pilihan hash pembanding, partisi, dan hasil verifikasi ulang. |
| **B: Extract** | 4–5 | Bandingkan jumlah artefak, pilih rentang histogram UTC, cari aktivitas, lalu unduh CSV. |
| **C: Detect** | 6–7 | Hubungkan sektor di piringan dengan folder pulihan. Buka detail, periksa metode dan keutuhan, lalu tunjukkan byte pada offset file. |
| **D: Report** | 8–9 | Periksa status NSRL, laporan PDF, laporan verifikasi TXT, dan perintah untuk mengulang analisis. |

Gunakan **Sebelumnya** dan **Lanjut** atau tombol panah kiri dan kanan. Pintasan **A**, **B**, **C**, dan **D** pada kartu memindahkan giliran. Tutup dengan **Esc**, **Tutup (Esc)**, **Selesai** di langkah terakhir, atau **Pengaturan → Hentikan Mode Presentasi**. Saat dialog detail terbuka, Esc pertama menutup dialog itu. Tombol **Animasi** di **Alur Proses** mengatur gerakan selama demo. Preferensi sistem untuk mengurangi gerakan selalu diutamakan.

### Siapkan contoh sebelum presentasi

Gunakan tiga kasus berbeda agar peserta dapat melihat perbedaan antara file terhapus, metadata yang rusak dan kerusakan isi. Kedua image baru berukuran 40 MiB per file. Ekstensi `.img` maupun `.dd` di sini sama-sama berisi sektor raw.

Jika paket belum ada, jalankan `python scripts/generate_recovery_demo.py` dari root proyek dengan Python 3.11 atau lebih baru. Perintah ini membuat dua image baru beserta kunci terpisah, tanpa menimpa paket lama. `demo_rusak_3.img` adalah contoh lokal terpisah. Verifikasi kedua image baru sebelum demo.

```bash
(cd test_data && sha256sum -c demo_checksums.sha256)
python scripts/benchmark_detect.py --suite demo
```

1. **File terhapus**. Pilih `demo_recovery_fat32.img`. Di **Opsi lanjutan**, isi **Expected hash** dengan SHA-256 image dari `demo_checksums.sha256` dan **Atau path NSRL di server** dengan `test_data/demo_nsrl.csv`. Setelah triage, tunjukkan 10 hasil, 6 SHA-256 unik dan 1 known-good. Beberapa file ditemukan melalui metadata sekaligus carving. Filter **Klasifikasi NSRL → Known-good** menampilkan `known_good_helper.txt`. CSV latihan hanya dipakai untuk membandingkan hash. Di timeline tunjukkan kunjungan browser pukul 03.00 UTC dan akses dokumen pukul 03.05 UTC.
2. **Metadata rusak**. Pilih `demo_carving_damaged.dd` dengan ID kasus baru. Tunjukkan peringatan bahwa pemindaian mencakup seluruh partisi. Filter **Kepastian pemulihan → Ambigu** menampilkan empat hasil dengan hash yang sesuai kunci. JPG dan PDF yang sengaja dipotong tidak pulih persis pada pengujian ini.
3. **Isi file rusak**. Buka `demo_rusak_3.img`, lalu **File Pulihan & Sektor → Keutuhan format → Indikasi kerusakan**. Tunjukkan alasan pada **Detail** untuk TXT, JPG dan PDF. Dari `foto_rusak.jpg` klik **Lihat di Hex Inspector**. Pada offset `65536` (`0x00010000`), byte awal `00 00 FF E0` memperlihatkan dua byte awal JPEG hilang. File disimpan sesuai yang terbaca.

Cocokkan SHA-256 hasil dengan baris `deleted=1` di `demo_answer_key.csv`. Baris `deleted=0` adalah kontrol aktif. `INTEGRITY OK` merujuk pada image. **Lolos pemeriksaan** merujuk pada struktur file. **Ambigu** menjelaskan batas kepastian asal atau urutan byte. Sebuah file bisa lolos pemeriksaan dan tetap ambigu. PDF menyajikan alasan per metode. Kasus lama tanpa data kepastian tampil sebagai **Belum dinilai**. Buat kasus baru untuk menjalankan ulang Detect.

Sebagai pembanding eksternal, gunakan `dftt_7_undel_ntfs.dd` dengan MD5 `e7dbb96759d9cd62b729463ebfe61dab`. Lihat [panduan Orang C](Job%20Orang%20C.md) untuk pembahasan NTFS, FAT terfragmentasi, dan batas pemeriksaan tiap format.

### Panduan Akuisisi

Di formulir **Triage**, buka **Panduan Akuisisi**. Pilih Linux (`dd`), Windows (FTK Imager), atau macOS (`dd`). Tombol **Salin** menyalin contoh perintah. Cocokkan model, nomor seri dan kapasitas disk sumber sebelum menjalankannya. Gunakan write blocker dan tulis image ke disk lain. Simpan checksum akuisisi untuk kolom **Expected hash**. Raw image tidak menyimpan checksum tersebut di dalamnya.

### Bukti Integritas dan Re-Verify Live

Di **Ringkasan & Partisi → Bukti Integritas**, bandingkan SHA-256 awal dan akhir. Klik **Re-Verify Sekarang** untuk membaca ulang salinan di `cases/<id>/evidence/`. Periksa waktu UTC, MD5, SHA-1, SHA-256, status `INTEGRITY OK` dan jumlah entri rantai custody yang valid. Verifikasi ulang tidak mengubah manifest, bukti, atau log. Hasilnya tampil di layar. **Unduh verify_report.txt** mengambil ringkasan pemeriksaan saat triage dan hasil pemeriksaan rantai custody. Jika hash berbeda atau rantai gagal, simpan catatan kasus dan selidiki penyebabnya sebelum memakai hasil.

### Timeline dan Hex Inspector

- Di **Timeline UTC & Artefak**, pilih batang histogram untuk membatasi rentang waktu. Gunakan **Reset rentang**, kolom pencarian, atau **Hanya yang terhapus**. **Unduh timeline.csv** mengambil seluruh CSV dari server. Jika tidak ada sistem file yang terbaca, CSV bisa tidak tersedia.
- Di **File Pulihan & Sektor**, pilih **Detail → Lihat di Hex Inspector** atau **Hex**. Dari **Ringkasan & Partisi**, pilih disk atau partisi lalu **Lihat di Hex**. `start_sector` adalah nomor sektor. Kalikan dengan ukuran sektor untuk memperoleh `offset_bytes`.
- Pada **Hex Inspector**, masukkan offset byte desimal atau heksadesimal berawalan `0x`, lalu tekan **Loncat**. Baca 16 byte per baris dan cocokkan signature dengan jenis file. **Sebelumnya** dan **Berikutnya** mengikuti panjang baca 256, 512, atau 1024 byte. Fitur ini hanya membaca raw image `.dd`, `.img`, dan `.raw`. Offset kontainer E01 berbeda dari posisi sektor logis.

### Laporan dan Panel Perintah CLI

Di **Custody, CLI & Report**, periksa apakah NSRL dimuat sebelum menyimpulkan ada file *known-good*. Buka atau unduh `report.pdf`, laporan verifikasi TXT, dan `hashes.csv`. **Perintah CLI (Read-Only)** menampilkan perintah reproduksi dan entri `extract_cmd` serta `detect_cmd` dari `custody.jsonl` jika ada. Log perintah bisa kosong bila modul memakai pustaka Python.

Tombol **Salin** hanya menyalin teks. Untuk mengulang analisis, periksa argumen, lokasi image dan referensi NSRL, lalu jalankan perintah reproduksi dari root proyek di terminal WSL dengan `.venv` aktif. Gunakan direktori keluaran terpisah yang belum memuat ID kasus tersebut. Contoh dari panel memakai `--cases-root replay-cases` agar log kasus asli tetap utuh.

## 4. Deploy frontend di Vercel

1. Di Vercel pilih **Add New → Project** dan impor repositori tim yang sudah memuat aset web. Gunakan **Root Directory** `web`, **Framework Preset** `Other`, dan kosongkan **Build Command**. Biarkan direktori output memakai root statis proyek. Tidak diperlukan instalasi paket atau build frontend.
2. Pastikan deployment hanya menyertakan frontend dan font. Jangan sertakan `cases/`, `test_data/`, `.venv`, kredensial, maupun isi NSRL. `vercel.json` memetakan `/static/*` ke file dalam root tersebut.
3. Pilih **Deploy**. Catat origin HTTPS produksi tanpa slash akhir. Gunakan origin persis itu pada langkah berikut.

Lihat [konfigurasi build Vercel](https://vercel.com/docs/deployments/configure-a-build) dan [konfigurasi vercel.json](https://vercel.com/docs/project-configuration/vercel-json).

## 5. Buka akses sementara lewat Cloudflare

Gunakan salinan proyek khusus demo yang hanya berisi kasus dan image latihan. Semua pemegang token bisa membaca seluruh kasus, melihat path dan log, mengunduh file, serta menjalankan pekerjaan. Token ini tidak membedakan pengguna. CORS mengatur origin browser. Lindungi API dengan token selama tunnel terbuka.

**Terminal Ubuntu pertama**. Hentikan server lokal dengan Ctrl+C setelah semua pekerjaan selesai. Ganti domain contoh dengan origin Vercel milik tim.

```bash
cd ~/Fordig-FP
source .venv/bin/activate
export DISKTRIAGE_CORS_ORIGINS="https://nama-proyek.vercel.app,http://localhost:8000,http://127.0.0.1:8000"
export DISKTRIAGE_MAX_UPLOAD_MB=100
export DISKTRIAGE_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
test -n "$DISKTRIAGE_API_TOKEN" && python web_app.py
```

Untuk menyalin token secara privat ke perangkat yang sama, jalankan `printf '%s' "$DISKTRIAGE_API_TOKEN" | clip.exe` sebelum menjalankan server jika integrasi clipboard Windows tersedia. Bersihkan clipboard sesudah menempelkan token. Jangan menaruhnya di URL, Git, tangkapan layar, atau `config.js`.

**Terminal Ubuntu kedua**. Pasang [cloudflared dari Cloudflare](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) sesuai arsitektur Ubuntu. Pastikan API tanpa token mengembalikan HTTP 401 sebelum memulai tunnel.

```bash
cloudflared --version
curl -i http://127.0.0.1:8000/api/health
```

Jika responsnya 200, periksa kembali variabel token dan restart FastAPI terlebih dahulu. Setelah mendapat 401, jalankan perintah berikut.

```bash
cloudflared tunnel --url http://127.0.0.1:8000
```

Frontend statis memakai `API_BASE_URL` dari `web/config.js` di luar loopback. Versi ini belum memiliki kolom token di Pengaturan. Untuk server yang mewajibkan token, gunakan perantara privat yang mengautentikasi pengguna dan menambahkan header Bearer di sisi server. Jangan menyimpan token di frontend atau menonaktifkan autentikasi pada tunnel publik. Tanpa perantara tersebut, gunakan demo lokal di bagian 2.

[Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) memakai hostname sementara. Untuk alamat `.trycloudflare.com` frontend memeriksa status tiap sekitar 500 ms. Mode lokal memakai SSE dan beralih ke polling jika koneksi gagal. Periksa konfigurasi deployment setiap kali alamat berubah.

Setelah demo, hentikan tunnel terlebih dahulu dengan Ctrl+C, tunggu pekerjaan selesai, lalu hentikan FastAPI dan jalankan `unset DISKTRIAGE_API_TOKEN DISKTRIAGE_CORS_ORIGINS DISKTRIAGE_MAX_UPLOAD_MB` di terminal pertama. Gunakan token baru untuk sesi berikutnya.

## 6. Pemecahan masalah

| Gejala | Tindakan |
|---|---|
| API Offline atau 401 | Periksa proses WSL, URL API, dan autentikasi pada perantara privat bila memakai tunnel. |
| CORS atau 403 | Samakan origin yang dibuka dengan daftar origin di terminal pertama, lalu restart FastAPI. |
| 413 | Pakai image yang lebih kecil atau salin image latihan ke `test_data/` di PC lab. |
| Hash tidak cocok | Periksa nilai pembanding dan sumber image. Gunakan ID baru setelah penyebabnya jelas. Pertahankan bukti dan log kasus pertama. |
| Folder tanpa busur sektor | Periksa sumber koordinat pada **Detail File**. File resident NTFS dan metadata yang tidak tersedia bisa tidak memiliki rentang sektor yang dapat ditampilkan. |
| Re-Verify melewati batas waktu | Browser menunggu hingga 180 detik. Periksa koneksi dan beban server sebelum mencoba kembali. |
