# Panduan Menjalankan Repository `Fordig-FP` (Disk Image Triage and Recovery)

Panduan praktis langkah demi langkah untuk memasang dependensi, membuat data latihan, menjalankan pengujian otomatis, menjalankan satu modul saja, hingga menjalankan pipeline lengkap dari awal sampai akhir.

---

## 1. Clone & Instalasi Environment (Cukup 1 Kali)

```bash
git clone https://github.com/imdfauzan/Fordig-FP.git
cd Fordig-FP
```

Pilih sesuai sistem operasi yang dipakai:

### Opsi A — Ubuntu / WSL Ubuntu (PC Server Lab)
```bash
chmod +x setup.sh scripts/create_test_images.sh
./setup.sh
sudo apt install -y mtools          # dibutuhkan unit test tanpa root
source .venv/bin/activate
```

### Opsi B — Fedora Linux
```bash
chmod +x scripts/setup_fedora.sh scripts/create_test_images.sh
bash scripts/setup_fedora.sh
source .venv/bin/activate
```

> **Catatan:** Setiap kali membuka terminal baru, cukup aktifkan environment Python dengan `source .venv/bin/activate`.

### Verifikasi Tool Terpasang
```bash
python -c "import pytsk3; print('pytsk3:', pytsk3.TSK_VERSION_STR)"
which fls icat mactime mmls fsstat photorec mcopy
```

---

## 2. Membuat Disk Image Latihan & Kunci Jawaban (`test_data/`)

Skrip berikut membuat 4 disk image uji (`test_fat32.img`, `test_ntfs.img`, `test_ext4.img`, `test_mbr_fat32.img`) lengkap dengan 3 file terhapus + 1 file aktif dan mencatat SHA-256 aslinya di `test_data/answer_key.csv`:

```bash
sudo bash scripts/create_test_images.sh
```

*(Folder `test_data/` otomatis diabaikan oleh `.gitignore` sehingga file `.img` berukuran besar tidak ikut ter-upload ke GitHub.)*

---

## 3. Menjalankan Pengujian Otomatis (`pytest`)

```bash
source .venv/bin/activate
pytest -v
```

- Jika `test_data/` **sudah dibuat**, seluruh **20/20 test** (Collect, Protect, Extract, Detect) akan berjalan dan lulus.
- Jika `test_data/` **belum dibuat**, 16 test rootless tetap berjalan dan lulus, sedangkan 4 test `test_real_images_with_pytsk3` otomatis dilewati (*skipped*).

---

## 4. Menjalankan Pipeline Lengkap (Satu Perintah Utama)

Untuk menganalisis sebuah file disk image (`.img`, `.dd`, `.raw`, `.E01`) secara menyeluruh melalui seluruh tahap (`Collect -> Extract -> Detect -> Protect -> Report`):

```bash
source .venv/bin/activate
python run_all.py --case-id case01 --image test_data/test_mbr_fat32.img
```

### Opsi Tambahan `run_all.py`
| Opsi | Fungsi |
| :--- | :--- |
| `--case-id <nama>` | Nama folder kasus di bawah `cases/<nama>/` (wajib). |
| `--image <path>` | Path ke file disk image barang bukti (wajib). |
| `--expected-hash <hash>` | Verifikasi hash awal (MD5/SHA-1/SHA-256) saat barang bukti diterima (opsional). |
| `--no-copy` | Baca image langsung tanpa menyalin ke `cases/<id>/evidence/` (hemat ruang disk). |
| `--skip-extract` / `--skip-detect` / `--skip-report` | Lewati modul tertentu saat debugging. |

---

## 5. Menjalankan Modul Secara Mandiri (Untuk Latihan / Debugging)

- **Modul 3 — Extract saja:**
  ```bash
  python -m disktriage.extract test_data/test_fat32.img --case-id uji_extract
  ```
- **Modul 4 — Detect saja (`fls -d`/`icat` + `PhotoRec`):**
  ```bash
  python -m disktriage.detect test_data/test_fat32.img --case-id uji_detect
  ```

---

## 6. Menjalankan Benchmark Akurasi Modul `Detect`

Skrip `scripts/benchmark_detect.py` membandingkan SHA-256/MD5 file hasil pemulihan terhadap kunci jawaban secara otomatis:

```bash
# 1. Evaluasi terhadap 4 disk image rekan di test_data/ vs answer_key.csv
python scripts/benchmark_detect.py --suite teammate

# 2. Evaluasi terhadap 3 skenario unseen lebih sulit (tanpa root: subfolder, boot sector rusak, MBR offset 2048)
python scripts/benchmark_detect.py --suite unseen-hard

# 3. Evaluasi terhadap dataset forensik publik DFTT #11 (butuh koneksi internet)
python scripts/benchmark_detect.py --suite dftt11
```

---

## 7. Memahami Struktur Output Kasus (`cases/<case_id>/`)

Setelah `run_all.py` selesai, seluruh hasil tersimpan rapi di:

```text
cases/<case_id>/
├── evidence/                  # Salinan read-only (0444) disk image bukti
├── custody/
│   └── custody.jsonl          # Log berantai hash SHA-256 (append-only, UTC)
├── work/                      # File kerja sementara (bodyfile.txt, dll.)
└── out/
    ├── manifest.json          # Metadata partisi (start_sector, offset_bytes, fstype) & hash awal
    ├── timeline.csv           # Super-timeline gabungan UTC (Extract)
    ├── timeline_mactime.csv   # Output mentah mactime TSK (Extract)
    ├── browser_history.csv    # Riwayat kunjungan & unduhan browser (Extract)
    ├── recent_files.csv       # Artefak .lnk, .xbel, & 50 file terbaru (Extract)
    ├── detect_summary.json    # Ringkasan recovery, engine, & status keutuhan file (Detect)
    ├── recovered/
    │   ├── icat/              # File pulihan lewat metadata sistem file (fls -d + icat)
    │   └── photorec/          # File pulihan lewat file carving di unallocated space (PhotoRec)
    ├── hashes.csv             # Daftar lengkap MD5/SHA-1/SHA-256 semua bukti & file pulihan
    └── report.pdf             # Laporan akhir setelah penyaringan NSRL (Report)
```

---

## 8. Daftar Periksa Cepat Sebelum Demo Week 16

1. Pastikan output terminal `run_all.py` selalu menampilkan:
   - `Newly hashed recovered files: 0`
   - `Evidence status: INTEGRITY OK`
   - `Custody chain  : Chain verified (...)`
2. Pastikan `git status` bersih dari file sementara (`cases/`, `test_data/`, `.venv/` sudah masuk `.gitignore`).
3. Uji ulang dengan perintah `pytest -v` sebelum presentasi/demo.
