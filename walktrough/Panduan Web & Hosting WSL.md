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

1. Buka [halaman lokal](http://127.0.0.1:8000/). Kosongkan API Base URL dan token untuk mode lokal tanpa autentikasi. Jika pengaturan lama masih tersimpan, buka ikon roda gigi, hapus kedua nilai dan simpan.
2. Periksa **API Online** dan daftar engine di Pengaturan. [Health](http://127.0.0.1:8000/api/health) menampilkan ketersediaan alat dan batas unggahan. Jika PhotoRec tidak ditemukan, Detect memakai Python carver. Jika fls atau icat tidak tersedia, Detect menggunakan pytsk3.
3. Pilih **Image Lokal Server** untuk image besar yang sudah ada di `test_data/`. Path manual juga dibatasi ke folder tersebut. **Upload Disk Image** mengirim satu file ke server. Format utama adalah `.img`, `.dd`, dan `.raw`. Dukungan `.E01` bergantung pada engine yang terpasang.
4. Buka **Opsi lanjutan** untuk mengisi Case ID unik, hash pembanding MD5, SHA-1 atau SHA-256, dan satu sumber NSRL. Pilih file atau path di `test_data/` berformat TXT, CSV, DB, atau SQLite. ID kosong dibuat otomatis. ID lama ditolak dengan HTTP 409, termasuk ID pekerjaan gagal.
5. Tekan **Mulai Triage**. Progres berasal dari event server. Hasil baru diminta setelah pekerjaan selesai. Klik tanda sektor atau baris folder untuk memeriksa byte offset, hash dan preview. Posisi sudut mengikuti sektor logis image. Jarak radial memisahkan penanda. Entri tanpa koordinat tetap bisa dibuka melalui daftar.
6. Di **Hasil & Dossier**, periksa hash awal dan akhir, filter timeline UTC, buka entri custody, lalu lihat atau unduh PDF. Preview teks terbatas 64 KiB. Gambar dan PDF hingga 10 MiB dapat ditampilkan langsung jika browser mendukungnya. File lain hanya bisa diunduh. Hindari membuka file pulihan yang tidak dipercaya di luar lingkungan terisolasi.
7. **Riwayat Kasus** membuka kembali hasil di `cases/`. **Putar Ulang Animasi** memakai data yang sudah dimuat tanpa menjalankan ulang pipeline. Ringkasan, PDF, dan entri custody tersimpan di disk. Log progres langsung berakhir saat proses server berhenti.

## 3. Deploy frontend di Vercel

1. Di Vercel pilih **Add New → Project** dan impor repositori tim yang sudah memuat aset web. Gunakan **Root Directory** `web`, **Framework Preset** `Other`, dan kosongkan **Build Command**. Biarkan direktori output memakai root statis proyek. Tidak diperlukan instalasi paket atau build frontend.
2. Pastikan deployment hanya menyertakan frontend dan font. Jangan sertakan `cases/`, `test_data/`, `.venv`, kredensial, maupun isi NSRL. `vercel.json` memetakan `/static/*` ke file dalam root tersebut.
3. Pilih **Deploy**. Catat origin HTTPS produksi tanpa slash akhir. Gunakan origin persis itu pada langkah berikut.

Lihat [konfigurasi build Vercel](https://vercel.com/docs/deployments/configure-a-build) dan [konfigurasi vercel.json](https://vercel.com/docs/project-configuration/vercel-json).

## 4. Buka akses sementara lewat Cloudflare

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

Di halaman Vercel, buka **Pengaturan**. Masukkan origin HTTPS `https://….trycloudflare.com` dari terminal, tanpa path, lalu masukkan **API Token**. Tekan **Simpan & hubungkan** dan pastikan indikator berubah menjadi **API Online**. Nilai disimpan di `sessionStorage` tab tersebut. Jika berganti server, kosongkan token lama sebelum menghubungkan origin baru. Tutup tab setelah demo.

[Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) ditujukan untuk pengujian, menghasilkan hostname sementara dan tidak mendukung SSE. Frontend memakai polling status dengan jeda sekitar 500 ms saat memakai Quick Tunnel atau token. Mode lokal tanpa token memakai SSE dan beralih ke polling jika koneksi gagal atau tidak menerima event selama 2,5 detik. Perubahan hostname cukup ditangani dari Pengaturan tanpa deployment ulang.

Setelah demo, hentikan tunnel terlebih dahulu dengan Ctrl+C, tunggu pekerjaan selesai, lalu hentikan FastAPI dan jalankan `unset DISKTRIAGE_API_TOKEN DISKTRIAGE_CORS_ORIGINS DISKTRIAGE_MAX_UPLOAD_MB` di terminal pertama. Gunakan token baru untuk sesi berikutnya.

## 5. Pemecahan masalah

| Gejala | Tindakan |
|---|---|
| API Offline atau 401 | Periksa proses WSL, URL terbaru, dan token pada tab aktif. |
| CORS atau 403 | Samakan origin yang dibuka dengan daftar origin di terminal pertama, lalu restart FastAPI. |
| 413 | Pakai image yang lebih kecil atau salin image latihan ke `test_data/` di PC lab. |
| Hash tidak cocok | Periksa nilai pembanding dan sumber image. Gunakan ID baru setelah penyebabnya jelas. Pertahankan bukti dan log kasus pertama. |
| Folder tanpa busur sektor | Periksa sumber koordinat pada dossier. File resident NTFS dan metadata yang tidak tersedia tidak memiliki rentang sektor yang bisa ditampilkan. |
