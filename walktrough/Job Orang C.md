# Job Orang C — Detect (`disktriage/detect.py`)

**Penanggung Jawab:** M. Hikari Reiziq Rakhmadinta (`5027241079`)

Peran C adalah modul **4. Detect (Deleted Recovery & File Carving)** pada diagram arsitektur Project 8: membaca *disk image* melalui `EvidenceContext` secara *read-only*, memulihkan file yang telah dihapus melalui metadata sistem file (`fls -d` + `icat`) dan melalui *file carving* sesuai peta alokasi tiap partisi, menyimpan seluruh file hasil pemulihan ke `out/recovered/`, serta mendaftarkan setiap file ke `custody.jsonl` agar otomatis tercantum di `hashes.csv` untuk dipakai Orang D (`Report`).

---

## Kontrak Modul

```python
run_detect(ctx, custody, out_dir, work_dir, manifest=None) -> dict
# return: {
#     "status": "ok",
#     "recovered_dir": Path,
#     "recovered_count": int,
#     "unique_sha256_count": int,
#     "counts": dict,
#     "carving_scans": list,
#     "summary_json": Path,
# }
```

---

## Menjelaskan hasil pemulihan

Tunjukkan tiga hal secara terpisah saat demo.

1. **Integritas image**. Bandingkan SHA-256 awal dengan hash setelah triage, kemudian jalankan **Re-Verify Sekarang**. Kecocokan membuktikan salinan yang dibaca masih memiliki isi yang sama.
2. **Asal file**. Buka **File Pulihan & Sektor → Detail**. Tunjukkan metode, inode, sektor dan **Dasar penilaian**. Satu file dapat ditemukan lewat dua metode. Hitung jumlah isi unik dari SHA-256.
3. **Kondisi isi**. Baca **Pemeriksaan format**. Bandingkan SHA-256 hasil dengan kunci terpisah bila tersedia. File yang dapat dibuka masih mungkin memiliki sebagian isi yang salah.

## Dari image ke daftar hasil

- `scan_regions()` di `disktriage/allocation.py` membaca tabel FAT12/16/32, `$Bitmap` NTFS atau daftar blok bebas dari `blkls -A -l` untuk sistem file lain. Offset byte dihitung dari awal image. `fls`, `icat` dan `blkls` menggunakan `-o start_sector`. pytsk3 menggunakan `offset_bytes`.
- `_recover_deleted_metadata()` memakai `fls -r -d -p` dan `icat -r`, atau menelusuri metadata dengan pytsk3. Direktori virtual `$OrphanFiles` dilewati sebagai objek, sedangkan file reguler di dalamnya hanya diambil bila metadata menunjukkan status terhapus. Stream NTFS seperti `mult1.dat:ADS` diperiksa terpisah. Inode yang telah dipakai ulang dilewati. Hasil nol byte dicatat di `zero_byte_metadata_entries`.
- `_carve_unallocated()` membuat salinan kerja sementara per partisi. Hanya rentang yang dipilih disalin ke posisi aslinya. Dengan demikian dua potongan yang dipisahkan cluster aktif tetap terpisah. PhotoRec membaca salinan tersebut. Pemindai Python dapat mencari JPEG, PNG, PDF, GIF dan ZIP termasuk DOCX saat PhotoRec tidak tersedia atau gagal. Batas ukuran file untuk pemindai Python adalah 32 MiB.
- `_matches_source()` memeriksa posisi dan isi setiap rentang hasil carving dengan membaca kembali image. Kandidat tanpa koordinat yang bisa diperiksa, melintasi blok aktif pada peta yang valid, atau berbeda byte ditolak. File kosong, hasil carving duplikat dan hash yang cocok dengan file aktif yang telah dibaca juga disaring.
- `_record_recovery()` menyimpan hasil metadata di `out/recovered/icat/p<index>/` dan hasil carving di `out/recovered/photorec/`. `custody.hash_and_log()` mencatat setiap file pulihan dan `out/detect_summary.json`. Perintah alat tercatat sebagai `detect_cmd`. Waktu memakai UTC.

### Membaca tingkat kepastian

| Nilai `recovery_confidence` | Arti |
|---|---|
| `supported` | Metadata terhapus mendukung posisi data pada ruang bebas, atau isinya tersimpan langsung di entri MFT NTFS. |
| `candidate` | Signature dan byte hasil carving cocok di ruang bebas. Nama asli dan status penghapusan masih belum diketahui. |
| `ambiguous` | Ada keterbatasan, misalnya urutan cluster FAT hilang, ukuran berbeda, atau alokasi belum bisa dipastikan. Baca `recovery_reason`. |

`carving_scans` mencatat metode, cakupan, alasan, jumlah byte dan kandidat yang dilewati per partisi. `unallocated` memakai peta ruang bebas. Jika peta tidak terbaca, `whole_partition_fallback` mencakup seluruh partisi tersebut dan mungkin memuat file aktif. Pada image tanpa tabel partisi, cakupan ini dapat berarti seluruh image. Tanpa blok bebas, pemindaian dilewati.

Filter Dovecot PhotoRec dinonaktifkan karena rentang nol dapat memicu temuan email palsu dan menutupi file lain. Konsekuensinya, pemindaian PhotoRec ini tidak mencari pesan Dovecot. Pada DFTT #11, perubahan ini memungkinkan DOC dan XLS ditemukan kembali dengan MD5 yang cocok dengan kunci proyek.

### Pemeriksaan format

`disktriage/file_health.py` menyimpan status di `health.status`, alasan di `health.detail`, serta tahapan yang lolos di `health.checks`. Pemeriksaan tidak menambal header, mengisi fragmen yang hilang, atau mengubah isi file.

| Format | Pemeriksaan dan batas interpretasi |
|---|---|
| TXT | Validitas UTF-8 seluruh file dan karakter kontrol. Teks dengan encoding lain perlu diperiksa manual. |
| JPG / PNG | JPEG diperiksa hingga penutup EOI dan dekode piksel. PNG juga diperiksa dari IHDR hingga IEND beserta CRC setiap chunk. |
| PDF | Versi, `startxref`, tujuan offset XRef dan `%%EOF`. Untuk PDF linearized, pemindai Python memeriksa panjang /L dan penutup akhir agar tidak berhenti pada %%EOF pertama. Isi setiap halaman belum divalidasi. |
| DOCX | Struktur ZIP, CRC dan XML `[Content_Types].xml` serta `word/document.xml`. Tidak mengekstrak arsip ke disk. |

`intact` berarti lolos pemeriksaan format yang tersedia. `header_mismatch_or_corrupted` dan `truncated_or_corrupted` menunjukkan indikasi masalah. Format yang belum didukung atau melampaui batas diberi `unverified_binary`. Pemeriksaan gambar dibatasi 24 juta piksel dan 64 MiB. Arsip dibatasi 1.024 entri, 64 MiB setelah dekompresi dan 4 MiB per XML yang diperiksa.

## Latihan dan pengukuran

Dari root proyek, aktifkan lingkungan Python yang sudah berisi dependensi. Generator memerlukan `mkfs.fat` dan mtools, tanpa mount atau sudo. Jalankan generator hanya bila paket belum tersedia.

```bash
python scripts/generate_recovery_demo.py
(cd test_data && sha256sum -c demo_checksums.sha256)
python scripts/benchmark_detect.py --suite demo
```

Generator menolak menimpa paket. Untuk membuat set baru gunakan `--out test_data/latihan_baru` dan tambahkan `--test-data test_data/latihan_baru` pada perintah benchmark. Kunci dibuat dari byte sumber sebelum penghapusan. Detect tidak membacanya. `demo_checksums.sha256` berisi hash **image** untuk kolom Expected hash. `demo_answer_key.csv` berisi hash **tiap file**, offset, ukuran, kondisi serta status penghapusan. `demo_nsrl.csv` adalah contoh kecil untuk klasifikasi known-good di modul Report.

| Uji lokal | Hasil yang bisa dicocokkan |
|---|---|
| `demo_recovery_fat32.img` | Enam file terhapus cocok SHA-256 melalui metadata. Empat di antaranya juga ditemukan oleh carving. Lima kontrol aktif, termasuk file biner berisi PNG, tidak ikut dilaporkan. Satu file cocok NSRL. |
| `demo_carving_damaged.dd` | Sektor boot utama dan cadangan FAT32 sengaja dikosongkan. Empat file utuh cocok SHA-256. JPG dan PDF terpotong tidak berhasil dipulihkan persis. Keempat temuan berstatus ambigu karena peta alokasi hilang. |
| `demo_rusak_3.img` yang sudah tersedia | Tiga hasil menunjukkan masalah pada UTF-8, header JPEG dan akhir PDF. Contoh ini tidak dibuat oleh generator dua image. |
| [DFTT #7 NTFS](https://dftt.sourceforge.net/test7/) | 9/9 MD5 cocok dengan kunci, termasuk `sing2.dat` di `$OrphanFiles` dan stream ADS. |
| [DFTT #6 FAT](https://dftt.sourceforge.net/test6/) | 3/6 MD5 cocok. `frag1.dat`, `frag2.dat` dan `frag3.dat` cocok dengan contoh rekonstruksi salah pada kunci. Ketiganya ditandai ambigu. Dua file multicluster lain juga ambigu meskipun hash akhirnya cocok. |

Untuk demonstrasi FAT, jelaskan bahwa cluster yang saat ini bebas mungkin pernah digunakan ulang. Setelah rantainya dihapus, urutan asli beberapa cluster sulit dibuktikan. Kunci dipakai sesudah pemulihan agar hasil dapat dinilai secara independen.

Pada `--suite unseen-hard`, versi lama dengan JPEG buatan tangan menghasilkan 8/9 bersama PhotoRec. Set sintetis yang kini memakai gambar dari Pillow dan PDF dari ReportLab menghasilkan 9/9. Isi data uji berubah sehingga kedua skor tidak dapat dipakai untuk menyimpulkan peningkatan akurasi pada sampel yang sama.
