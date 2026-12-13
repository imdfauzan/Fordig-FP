# Technical Memory — `Fordig-FP` (Modul 4: Detect & Integrasi Tim)

Dokumen ini menyimpan pengetahuan teknis, temuan audit kode tim, perilaku unik tiap sistem file, dan parameter CLI terverifikasi agar pengembang dan AI Agent tidak mengulang kesalahan yang sama.

---

## 1. Perilaku Penghapusan File per Filesystem (Wajib Paham untuk Demo!)

| Filesystem | Apa yang Terjadi Saat File Dihapus (`rm` / Delete) | Hasil `fls -d` + `icat` | Peran `PhotoRec` (Carving) |
| :--- | :--- | :--- | :--- |
| **FAT32** | Byte pertama nama file di *directory entry* diganti menjadi `0xE5` (ditampilkan TSK sebagai `_`, mis. `_eleted_secret.txt`). Cluster data dan ukuran file biasanya masih tercatat di entri direktori selama belum ditimpa. | ✅ Menemukan nama (`_...`) & memulihkan isi file utuh dengan `icat` (selama file tidak terfragmentasi parah). | ✅ Melengkapi pemulihan jika *directory entry* atau *boot sector* rusak (seperti pada DFTT #11). |
| **NTFS** | Entri di `$MFT` ditandai tidak aktif (*unallocated*), tetapi atribut `$DATA` (baik *resident* untuk file kecil maupun *data runs* untuk file besar) umumnya masih utuh sampai record MFT dipakai ulang. | ✅ Sangat akurat: nama asli utuh + `icat` memulihkan isi file persis aslinya (termasuk inode berformat `42-128-1`). | ✅ Cadangan jika record `$MFT` sudah ditimpa (*reallocated*). |
| **ext4** *(Linux)* | Saat `rm` dijalankan, kernel Linux **meng-nol-kan `i_size` dan *extent tree* / pointer blok data** pada inode yang dihapus! | ⚠️ `fls -d` sering masih melihat nama file + inode, **tetapi `icat` menghasilkan 0 byte** karena pointer blok sudah dihapus kernel! | ⭐ **KRITIS!** Hanya *file carving* (`PhotoRec` / signature carver) di *unallocated space* yang dapat memulihkan konten file JPEG/PDF/dokumen yang terhapus di `ext4`! |

---

## 2. Aturan Kontrak Repo & Jebakan Teknis Penting

1. **Satuan Offset (`start_sector` vs `offset_bytes`):**
   - **Sleuth Kit CLI** (`fls -o`, `icat -o`, `blkls -o`) wajib memakai **`part["start_sector"]`** (satuan **sektor**, 512 byte per sektor).
   - **`pytsk3.FS_Info(img, offset=...)`** wajib memakai **`part["offset_bytes"]`** (satuan **byte** = `start_sector * sector_size`).
   - Pada image tanpa tabel partisi (*superfloppy*, mis. `test_fat32.img`): `start_sector = 0`, `offset_bytes = 0`.
   - Pada image berpartisi MBR (`test_mbr_fat32.img`, partisi mulai 1 MiB): `start_sector = 2048`, `offset_bytes = 1048576`.

2. **Entri `(realloc)` pada `fls -d`:**
   - Baris output `fls` dapat berupa:
     - `r/r * 5:	_eleted_secret.txt` → entri terhapus normal (layak diekstrak `icat`).
     - `r/r * 5(realloc):	old_file.txt` → nomor inode `5` sudah **dipakai ulang oleh file aktif lain**! Jika tetap di-`icat`, yang terekstrak adalah isi file aktif baru (false positive). Wajib di-skip atau tidak dicampur sebagai recovery valid!

3. **Format Non-Interaktif `PhotoRec` (`/cmd`):**
   - Sintaks umum:
     `photorec /d <output_prefix_dir> /cmd <image_path> <comma_separated_commands>`
   - Catatan penting perilaku `/d`: PhotoRec membuat sub-folder `<output_prefix_dir>.1`, `<output_prefix_dir>.2`, dst. di parent dari path `/d`! Oleh karena itu selalu arahkan `/d` ke folder khusus di dalam `work_dir` (mis. `work_dir / "photorec_raw" / "recup_dir"`), lalu pindai `work_dir / "photorec_raw"` secara rekursif (`rglob("*")`) untuk mengambil semua file hasil carving (kecuali `report.xml` internal PhotoRec).
   - Tipe tabel partisi untuk `/cmd`:
     - Image tanpa tabel partisi (`part["desc"] == "no partition table"`): gunakan `partition_none,options,mode_ext2,fileopt,everything,enable,search` (atau `freespace,search` bila didukung).
     - Image MBR/DOS: gunakan `partition_i386,...` (atau fallback `partition_none,...` agar tetap memindai seluruh raw image secara aman tanpa hang interaktif).
   - **Perhatian `PhotoRec` di mode whole-image vs freespace:** Jika PhotoRec memindai seluruh partisi/image, file **aktif** juga dapat ikut ter-carve. Oleh karena itu `detect.py` menghitung himpunan SHA-256 file aktif terlebih dahulu (via `pytsk3` read-only) agar hasil carving yang identik dengan file aktif disaring dan tidak mengotori `out/recovered/`.

4. **Kontrak Custody & Hashes (`protect.py` + `run_all.py`):**
   - Setiap file yang disimpan ke `out/recovered/` **wajib** didaftarkan lewat:
     ```python
     custody.hash_and_log(
         str(recovered_path),
         action="recover_file",
         source_method="icat",      # atau "photorec"
         source_inode=inode,        # atau "unallocated" untuk carving
     )
     ```
   - `run_all.py` tahap `[4/6]` memanggil `hash_directory(..., source_method="unregistered_recovery")` sebagai jaring pengaman. Target kualitas modul `Detect`: **`Newly hashed recovered files: 0`** (artinya 100% file pulihan sudah tercatat rapi oleh `detect.py` sendiri dengan `source_method` dan `source_inode` yang akurat!).

5. **Larangan Mengedit Byte Bukti:**
   - File di `out/recovered/` **tidak boleh dimodifikasi/di-repair byte-nya** karena akan mengubah hash SHA-256 dan menggagalkan pencocokan kunci jawaban (`answer_key`). Validasi keutuhan file (*intact* vs *truncated_or_corrupted*) dilakukan secara *read-only* dan dicatat di `out/detect_summary.json`.

---

## 3. Ringkasan Audit Modul Rekan (`Extract` — `disktriage/extract.py`)

Audit dilakukan sebelum implementasi Modul `Detect`:
- **Status Umum:** Sangat baik (~92/100), patuh *read-only*, menyalin SQLite + WAL/SHM ke scratch dir sebelum query, seluruh waktu UTC ISO-8601, seluruh output & CLI logged ke `custody.jsonl`, dan lulus desain unit test rootless via `mtools`.
- **Temuan Minor (untuk dicatat tim, tidak menghambat `Detect`):**
  1. `_classify()` mencocokkan semua file bernama `history` (case-insensitive) sebagai kandidat Chromium sehingga file teks non-SQLite bernama `history` ikut tersalin ke `out/artifacts/` (aman tidak crash karena dicek `SQLITE_MAGIC`, hanya sedikit menambah entri `hashes.csv`).
  2. `entries[full.lower()]` menyatukan kapitalisasi path sehingga pada `ext4` case-sensitive dua file dengan nama berbeda kapitalisasi saja di folder sama dapat saling menimpa di kamus pencarian.
  3. `export_hashes_csv()` di `run_all.py` mengekspor seluruh entri ber-hash dari `custody.jsonl` (termasuk `extract_artifact` dan `extract_intermediate`), sehingga Orang D (`report.py`) sebaiknya memfilter baris berdasarkan kolom `source_method` (`icat`, `photorec`, dll.) saat menyusun daftar barang bukti pulihan.

---

## 4. Perbedaan Environment (Fedora Linux 45 vs WSL Ubuntu)

- Rekan tim menggunakan **WSL Ubuntu** (`setup.sh` memakai `apt`).
- Laptop Orang C (Detect) menjalankan **Fedora Linux 45** (`dnf`).
- Solusi: pertahankan `setup.sh` asli tetap utuh untuk teman di Ubuntu, dan gunakan `scripts/setup_fedora.sh` khusus Fedora (`sleuthkit`, `testdisk`, `libtsk-devel`, `python3-devel`, `ntfs-3g`, `dosfstools`, `exfatprogs`, `mtools`, `parted`, `perl-Image-ExifTool`).
