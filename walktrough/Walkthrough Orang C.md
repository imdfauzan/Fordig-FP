# Walkthrough Orang C — Detect

Catatan pengerjaan, pengujian unit test, benchmark *unseen*, dan verifikasi integrasi pipeline untuk modul `disktriage/detect.py` pada lingkungan Fedora Linux 45 (Python 3.15.2, `pytsk3 20261210`, `pytest 9.2.0`).

---

## 1. Persiapan Lingkungan

Karena skrip bawaan `setup.sh` dibuat untuk WSL Ubuntu (`apt`), dibuat skrip pendamping khusus Fedora (`scripts/setup_fedora.sh`) menggunakan `dnf` tanpa mengubah `setup.sh`:

```bash
# Di Fedora Linux (instal Sleuth Kit, PhotoRec/TestDisk, mtools, & .venv):
bash scripts/setup_fedora.sh
source .venv/bin/activate

# (Untuk PC Server WSL Ubuntu, cukup aktifkan .venv yang sudah dibuat Orang A):
source .venv/bin/activate
```

---

## 2. Pengujian Unit Test (`pytest -v`)

File `tests/test_detect.py` menguji 7 skenario tanpa membutuhkan akses `root`:
1. `test_parse_fls_deleted_filters_dirs_virtual_and_realloc` — verifikasi filter `(realloc)`, direktori, dan entri virtual.
2. `test_safe_rel_path_prevents_traversal` — proteksi *path traversal* (`../../etc/passwd`).
3. `test_inspect_file_health_read_only` — validasi status `intact` vs `truncated_or_corrupted` vs `header_mismatch_or_corrupted` tanpa mengubah byte file.
4. `test_run_detect_fat32_end_to_end` — pemulihan file terhapus di root & subfolder pada image FAT32 sintetik via `mtools`, memastikan file aktif tidak ikut ter-carve, dan integritas byte image terjaga.
5. `test_run_detect_corrupted_filesystem_carving` — carving JPEG, PDF, PNG, dan ZIP pada raw disk image yang sistem filenya rusak total (`partitions == []`).
6. `test_run_pipeline_integration_end_to_end` — integrasi penuh dengan `run_all.py` (`Collect -> Extract -> Detect -> Protect`).
7. `test_cli_branches_fls_icat_and_photorec` — verifikasi argumen CLI `fls -r -d -p -o`, `icat`, dan `photorec /d ... /cmd ...` (termasuk `mode_ext2` untuk partisi EXT4).

Hasil eksekusi terminal:

```text
(.venv) $ pytest -v
collected 20 items

tests/test_collect.py::test_verify_expected_hash PASSED                  [  5%]
tests/test_collect.py::test_intake_and_integrity_ok_and_fail PASSED      [ 10%]
tests/test_collect.py::test_real_images_with_pytsk3[test_fat32.img-FAT32-False] SKIPPED [ 15%]
tests/test_collect.py::test_real_images_with_pytsk3[test_ntfs.img-NTFS-False] SKIPPED [ 20%]
tests/test_collect.py::test_real_images_with_pytsk3[test_ext4.img-EXT4-False] SKIPPED [ 25%]
tests/test_collect.py::test_real_images_with_pytsk3[test_mbr_fat32.img-FAT32-True] SKIPPED [ 30%]
tests/test_detect.py::test_parse_fls_deleted_filters_dirs_virtual_and_realloc PASSED [ 35%]
tests/test_detect.py::test_safe_rel_path_prevents_traversal PASSED       [ 40%]
tests/test_detect.py::test_inspect_file_health_read_only PASSED          [ 45%]
tests/test_detect.py::test_run_detect_fat32_end_to_end PASSED            [ 50%]
tests/test_detect.py::test_run_detect_corrupted_filesystem_carving PASSED [ 55%]
tests/test_detect.py::test_run_pipeline_integration_end_to_end PASSED    [ 60%]
tests/test_detect.py::test_cli_branches_fls_icat_and_photorec PASSED     [ 65%]
tests/test_extract.py::test_time_converters PASSED                       [ 70%]
tests/test_extract.py::test_parse_lnk PASSED                             [ 75%]
tests/test_extract.py::test_parse_bodyfile_deleted_and_pipe PASSED       [ 80%]
tests/test_extract.py::test_run_extract_end_to_end PASSED                [ 85%]
tests/test_protect.py::test_hash_file_detects_single_byte_change PASSED  [ 90%]
tests/test_protect.py::test_custody_chain_and_tamper_detection PASSED    [ 95%]
tests/test_protect.py::test_export_hashes_csv_and_hash_directory PASSED  [100%]

======================== 16 passed, 4 skipped in 0.92s =========================
```

*(4 test `test_real_images_with_pytsk3` otomatis berjalan setelah `sudo bash scripts/create_test_images.sh` dijalankan.)*

---

## 3. Pengujian Benchmark Unseen (`scripts/benchmark_detect.py --suite unseen-hard`)

Untuk memastikan modul `Detect` tidak hanya bekerja pada image sederhana, dibuat 3 skenario uji *unseen* baru:
1. `unseen_nested_fat32.img`: sub-folder berlapis (`/work/2026/finance/`), nama file berspasi, file aktif pengalih perhatian, dan 1 JPEG terpotong (`broken.jpg`).
2. `unseen_corrupted_boot.img`: 8.192 byte awal FAT32 (primary + backup boot sector) di-nol-kan sehingga sistem file rusak total (`metadata=none`) dan hanya bisa diselamatkan lewat *file carving*.
3. `unseen_mbr_offset2048.img`: disk image dengan tabel partisi MBR mulai pada `start_sector=2048` (`offset_bytes=1048576`).

Hasil eksekusi terminal:

```text
(.venv) $ python scripts/benchmark_detect.py --suite unseen-hard

=== [unseen_nested_fat32.img] ===
  Engines   : metadata=pytsk3_fallback | carving=python_carver_fallback
  Integrity : OK | Custody chain: OK
  Accuracy  : 4/4 (100.0%)
    [PASS] /work/2026/memo alpha.txt           via ['pytsk3_deleted'] health=['intact']
    [PASS] /work/2026/finance/q4 report.pdf    via ['python_carver', 'pytsk3_deleted'] health=['intact']
    [PASS] /photos/beach.jpg                   via ['python_carver', 'pytsk3_deleted'] health=['intact']
    [PASS] /photos/broken.jpg (truncated)      via ['pytsk3_deleted'] health=['truncated_or_corrupted']

=== [unseen_corrupted_boot.img] ===
  Engines   : metadata=none | carving=python_carver_fallback
  Integrity : OK | Custody chain: OK
  Accuracy  : 2/2 (100.0%)
    [PASS] carved beach.jpg                    via ['python_carver'] health=['intact']
    [PASS] carved q4 report.pdf                via ['python_carver'] health=['intact']

=== [unseen_mbr_offset2048.img] ===
  Engines   : metadata=pytsk3_fallback | carving=python_carver_fallback
  Integrity : OK | Custody chain: OK
  Accuracy  : 3/3 (100.0%)
    [PASS] MBR /evidence/memo alpha.txt        via ['pytsk3_deleted'] health=['intact']
    [PASS] MBR /evidence/diagram.png           via ['python_carver', 'pytsk3_deleted'] health=['intact']
    [PASS] MBR /evidence/q4 report.pdf         via ['python_carver', 'pytsk3_deleted'] health=['intact']

>>> TOTAL UNSEEN-HARD SUITE: 9/9 (100.0%)
```

---

## 4. Uji Double-Recheck pada Replika Payload `create_test_images.sh` (FAT32, MBR+FAT32, EXT4)

Menggunakan 4 payload byte-for-byte identik dengan `scripts/create_test_images.sh` (`active_note.txt`, `deleted_secret.txt`, `deleted_photo.jpg`, `deleted_doc.pdf`) pada replika FAT32 (64 MiB), MBR+FAT32 (64 MiB, `start_sector=2048`), dan EXT4 (64 MiB via `mkfs.ext4 -d` + `debugfs rm`) melalui `run_all.py`:

| Image Uji | Integritas Bukti | Custody Chain | Unregistered Files | Akurasi Recovery (vs SHA-256 Asli) | File Aktif Terbawa? |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `sim_test_fat32.img` (FAT32) | `INTEGRITY OK` | `Valid (21 entries)` | `0` | **3/3 (100%)** (`deleted_secret.txt`, `deleted_photo.jpg`, `deleted_doc.pdf`) | Tidak (`False`) |
| `sim_test_mbr_fat32.img` (MBR+FAT32, `p2`) | `INTEGRITY OK` | `Valid (21 entries)` | `0` | **3/3 (100%)** (`deleted_secret.txt`, `deleted_photo.jpg`, `deleted_doc.pdf`) | Tidak (`False`) |
| `sim_test_ext4.img` (EXT4) | `INTEGRITY OK` | `Valid (21 entries)` | `0` | **3/3 (100%)** (`deleted_secret.txt`, `deleted_photo.jpg`, `deleted_doc.pdf`) | Tidak (`False`) |

Contoh log terminal `run_all.py` pada `sim_test_mbr_fat32.img`:

```text
[1/6] Collect: staging & hashing evidence for case 'sim_test_mbr_fat32'...
      SHA-256 initial: 04625c18a49efdbcc47caa1bb7586c22fc9fab3a0f7d816d8326f7a41df7f178
      Partitions found: 1
[2/6] Extract: running timeline & artifact extraction...
      Extract status: ok
[3/6] Detect: running deleted recovery & carving...
      Detect status: ok
[4/6] Protect: hashing recovered files & exporting hashes.csv...
      Newly hashed recovered files: 0; total CSV rows: 12
[5/6] Protect: verifying final evidence integrity & custody chain...
      Evidence status: INTEGRITY OK
      Custody chain  : Chain verified (21 entries)
[6/6] Report: skipped (--skip-report)
```

Poin verifikasi kunci:
- `Newly hashed recovered files: 0` → membuktikan 100% file hasil pemulihan di `out/recovered/` telah didaftarkan langsung oleh `detect.py` dengan `source_method` dan `source_inode` yang akurat.
- `Evidence status: INTEGRITY OK` dan `Custody chain: Chain verified (21 entries)` → membuktikan bukti asli tidak berubah dan rantai hash `custody.jsonl` valid.

---

## 5. Screenshot Output Terminal Verifikasi

Screenshot berikut diambil langsung dari eksekusi *live* `pytest -v`, `scripts/benchmark_detect.py --suite unseen-hard`, dan `run_all.py` di Fedora Linux 45 (Python 3.15.2, `.venv` dengan `pytsk3 20261210` & `pytest 9.2.0`):

![Detect Verification Terminal Log](./screenshots/detect_verification_terminal.png)

> **Catatan Kejujuran Verifikasi:** Screenshot di atas menunjukkan hasil eksekusi nyata pada mode fallback rootless (`pytsk3_fallback` & `python_carver_fallback`) plus unit test mock jalur CLI `fls`/`icat`/`photorec`. Empat test `test_real_images_with_pytsk3` tampil `SKIPPED` karena `sudo bash scripts/create_test_images.sh` belum dijalankan di mesin ini.

---

## 6. Pengujian Lanjutan Setelah Instalasi Sleuth Kit & PhotoRec (Dengan `sudo`)

Setelah `bash scripts/setup_fedora.sh` (instalasi `fls`, `icat`, `photorec`) dan `sudo bash scripts/create_test_images.sh` dijalankan di terminal lokal/server, jalankan 3 perintah berikut untuk memverifikasi mesin CLI asli (`fls_icat` + `photorec`) terhadap 4 image rekan dan dataset publik DFTT #11:

```bash
source .venv/bin/activate
pytest -v                                                  # semua 20/20 test aktif
python scripts/benchmark_detect.py --suite teammate        # 4 image rekan vs answer_key.csv
python scripts/benchmark_detect.py --suite dftt11          # dataset publik DFTT #11 (butuh internet)
```
