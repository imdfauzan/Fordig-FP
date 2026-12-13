# Job Orang C — Detect (`disktriage/detect.py`)

**Penanggung Jawab:** M. Hikari Reiziq Rakhmadinta (`5027241079`)

Peran C adalah modul **4. Detect (Deleted Recovery & File Carving)** pada diagram arsitektur Project 8: membaca *disk image* melalui `EvidenceContext` secara *read-only*, memulihkan file yang telah dihapus melalui metadata sistem file (`fls -d` + `icat`) dan melalui *file carving* di *unallocated space* (`PhotoRec`), menyimpan seluruh file hasil pemulihan ke `out/recovered/`, serta mendaftarkan setiap file ke `custody.jsonl` agar otomatis tercantum di `hashes.csv` untuk dipakai Orang D (`Report`).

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
#     "summary_json": Path,
# }
```

---

## Alur Kerja 3 Lapis

| Lapis | Cara Kerja | Output |
| :--- | :--- | :--- |
| **0. Hash File Aktif** | Menelusuri partisi lewat `pytsk3` (*read-only*) untuk mencatat SHA-256 file aktif (yang tidak dihapus), agar tahap carving tidak menduplikasi file aktif. | Himpunan `active_hashes` di memori |
| **1. Metadata Recovery** | Menjalankan `fls -r -d -p -o <start_sector> <image>` untuk mendaftar file terhapus beserta nomor `inode`-nya (melewati direktori, entri virtual `$OrphanFiles`/`$MFT`, dan inode `(realloc)`), lalu menyalin isinya memakai `icat -r -o <start_sector> <image> <inode>`. Jika binary `fls`/`icat` belum terpasang di PATH, otomatis fallback ke `pytsk3`. | `out/recovered/icat/p<index>/...` |
| **2. File Carving** | Menjalankan `photorec /d <work_dir>/photorec_raw/recup /cmd <image> ...` dalam mode non-interaktif untuk memindai *unallocated space* berdasarkan *file signature* (tetap berjalan walaupun *boot sector* / sistem file rusak total!). Jika `photorec` belum terpasang di PATH, otomatis fallback ke *signature carver* Python murni (JPEG, PNG, PDF, GIF, ZIP). File aktif dan duplikat disaring berdasarkan SHA-256. | `out/recovered/photorec/...` |
| **3. Validasi Keutuhan *Read-Only*** | Memeriksa kecocokan *magic header* & *footer* setiap file hasil pemulihan (`intact`, `truncated_or_corrupted`, `header_mismatch_or_corrupted`, atau `unverified_binary`) **tanpa mengubah 1 byte pun isi bukti**, lalu menyimpan ringkasan ke JSON. | `out/detect_summary.json` |

---

## Pencatatan Custody (`custody.jsonl` & `hashes.csv`)

Setiap file yang disimpan di `out/recovered/` wajib didaftarkan lewat:
- Hasil `icat`:
  ```python
  custody.hash_and_log(
      str(dest),
      action="recover_file",
      source_method="icat",
      source_inode=inode,
      source_path=rel_path,
      partition=part_label,
      file_health=health["status"],
  )
  ```
- Hasil `PhotoRec`:
  ```python
  custody.hash_and_log(
      str(dest),
      action="recover_file",
      source_method="photorec",
      source_inode="unallocated",
      source_path=cand.name,
      partition="unallocated",
      file_health=health["status"],
  )
  ```
- Setiap perintah CLI (`fls`, `icat`, `photorec`) juga dicatat sebagai aksi `detect_cmd` dengan `TZ=UTC` dan `returncode`.

---

## Aturan Forensik yang Dipatuhi

1. **Read-Only Evidence:** Disk image bukti tidak pernah dibuka dalam mode tulis; unit test memverifikasi byte image sebelum dan sesudah `run_detect()` identik 100%.
2. **Tidak Mengubah Byte File Pulihan:** File yang sebagian tertimpa/terpotong tetap disimpan apa adanya agar SHA-256 autentik, dan status kerusakannya hanya dilaporkan pada `detect_summary.json`.
3. **Satuan Offset Akurat:** Menggunakan `part["start_sector"]` (sektor) untuk `fls -o` / `icat -o`, dan `part["offset_bytes"]` (byte) untuk `ctx.open_fs(part)`.
4. **Keamanan Path:** `_safe_rel_path()` membersihkan `..`, backslash, null byte, dan karakter berbahaya agar disk image asing saat demo tidak bisa menulis keluar dari `out/recovered/`.

---

## Ringkasan Fungsi Utama (Panduan Penjelasan Demo Week 16)

- `parse_fls_deleted(fls_output)` — Membaca baris teks keluaran `fls -r -d -p`, mengambil nomor `inode` dan path, serta membuang direktori, entri virtual (`$OrphanFiles`), dan inode yang sudah dipakai ulang (`(realloc)`).
- `_recover_deleted_metadata(...)` — Memulihkan file terhapus berdasarkan daftar isi sistem file (`fls`/`icat`, atau fallback `pytsk3`). Jika hasilnya 0 byte (misalnya pada Linux `ext4` yang menghapus pointer blok saat `rm`), file dilewati agar dipulihkan oleh tahap carving.
- `_collect_active_hashes(...)` — Menghitung SHA-256 seluruh file yang masih aktif supaya file carving tidak salah memasukkan file yang memang belum dihapus.
- `_carve_unallocated(...)` — Memanggil `PhotoRec` secara non-interaktif (atau fallback *signature carver* Python) untuk memulihkan file berdasarkan *header/footer* di ruang kosong, bahkan ketika *boot sector* rusak total.
- `inspect_file_health(path)` — Mengecek apakah *header* dan *footer* file hasil pulihan lengkap (`intact`) atau terpotong (`truncated_or_corrupted`) tanpa menyentuh byte file.
- `run_detect(...)` — Fungsi utama yang dipanggil oleh `run_all.py` untuk mengoordinasikan seluruh tahapan di atas dan menulis `out/detect_summary.json`.

## Batasan yang Diketahui

- Pada sistem file Linux `ext4`, perintah `rm` menghapus pointer blok data pada inode sehingga `icat` dapat menghasilkan 0 byte; konten file biner (JPEG/PDF/PNG/ZIP) di `ext4` dipulihkan oleh tahap *file carving* (`PhotoRec`), tetapi nama asli file carving tidak tersimpan di dalam blok data mentah.
- *File carving* bergantung pada *file signature* (*header/footer*) dan data yang tersimpan berurutan (*contiguous*); file yang terfragmentasi parah pada *unallocated space* bisa terpotong sebagian (*truncated*).
