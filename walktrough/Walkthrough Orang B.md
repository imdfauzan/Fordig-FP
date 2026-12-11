# Walkthrough Orang B — Extract

Log berikut diambil dari PC Server lab (WSL Ubuntu, `ipan@DESKTOP-82JIOT4`).

## 1. Persiapan

```bash
cd ~/forensic/Fordig-FP
source .venv/bin/activate
sudo apt install -y mtools              # dibutuhkan tests/test_extract.py
sudo bash scripts/create_test_images.sh # image uji tim + answer_key.csv
```

## 2. Unit test modul Extract

`test_extract.py` membuat image FAT32 sintetik tanpa root (pakai mtools). Isinya History Chrome, places.sqlite Firefox, `.lnk` di folder Recent, `recently-used.xbel`, dan satu file yang dihapus.

```
(.venv) ipan@DESKTOP-82JIOT4:~/forensic/Fordig-FP$ pytest -v tests/test_extract.py
tests/test_extract.py::test_time_converters PASSED                         [ 25%]
tests/test_extract.py::test_parse_lnk PASSED                               [ 50%]
tests/test_extract.py::test_parse_bodyfile_deleted_and_pipe PASSED         [ 75%]
tests/test_extract.py::test_run_extract_end_to_end PASSED                  [100%]
4 passed in 1.27s
```

## 3. Pipeline penuh pada `test_fat32.img`

```
(.venv) ipan@DESKTOP-82JIOT4:~/forensic/Fordig-FP$ python run_all.py --case-id case01 --image test_data/test_fat32.img
[1/6] Collect: staging & hashing evidence for case 'case01'...
      SHA-256 initial: 46b14209536c5600abda0c4efffed41341adca73b95a7e14b1ef82cff72e6b36
      Partitions found: 1
[2/6] Extract: running timeline & artifact extraction...
      Extract status: ok
[3/6] Detect: running deleted recovery & carving...
      Detect status: stub
[4/6] Protect: hashing recovered files & exporting hashes.csv...
      Newly hashed recovered files: 0; total CSV rows: 7
[5/6] Protect: verifying final evidence integrity & custody chain...
      Evidence status: INTEGRITY OK
      Custody chain  : Chain verified (14 entries)
[6/6] Report: generating report...
      Report status: stub
```

## 4. Validasi output terhadap answer key

```
$ cat cases/case01/out/extract_summary.json | grep -A7 counts
  "counts": {
    "bodyfile_entries": 9,
    "deleted_entries": 3,
    "timeline_events": 10,
    "browser_events": 0,
    "recent_entries": 5,
    "artifacts_copied": 0
  },

$ grep ",True," cases/case01/out/timeline.csv | cut -d, -f1-7
2026-12-11T00:00:00+00:00,.a..,filesystem,p0,15,/deleted_doc.pdf,True
2026-12-11T00:00:00+00:00,.a..,filesystem,p0,12,/deleted_photo.jpg,True
2026-12-11T00:00:00+00:00,.a..,filesystem,p0,9,/deleted_secret.txt,True
2026-12-11T03:38:58+00:00,m..b,filesystem,p0,15,/deleted_doc.pdf,True
2026-12-11T03:38:58+00:00,m..b,filesystem,p0,12,/deleted_photo.jpg,True
2026-12-11T03:38:58+00:00,m..b,filesystem,p0,9,/deleted_secret.txt,True

$ grep test_fat32 test_data/answer_key.csv
test_fat32.img,/active_note.txt,5f5cda19...6bcc,false
test_fat32.img,/deleted_secret.txt,75a7c233...e1e7,true
test_fat32.img,/deleted_photo.jpg,5f20d3b0...56d2,true
test_fat32.img,/deleted_doc.pdf,9ceaa7dc...0c56,true
```

| File di answer key | Status di answer key | Di `timeline.csv` | Hasil |
|---|---|---|---|
| `/active_note.txt` | tidak dihapus | `deleted=False` | Cocok |
| `/deleted_secret.txt` | dihapus | inode 9, `deleted=True` | Cocok |
| `/deleted_photo.jpg` | dihapus | inode 12, `deleted=True` | Cocok |
| `/deleted_doc.pdf` | dihapus | inode 15, `deleted=True` | Cocok |

Catatan pembacaan:
- **Event `.a..` pukul 00:00:00.** FAT hanya menyimpan *tanggal* akses tanpa jam, jadi event akses selalu jatuh pada tengah malam.
- **Event `m..b`.** Waktu modified dan born sama karena file dibuat lalu langsung ditutup.
- **Nama file terhapus masih utuh.** Entri Long File Name (LFN) di FAT32 tidak ikut tertimpa saat file dihapus.
- **`browser_events` dan `artifacts_copied` bernilai 0.** Image uji tim memang tidak berisi artefak browser maupun `.lnk`. Parser browser dan recent files diuji di `test_extract.py`.

Inode di `timeline.csv` (9, 12, 15) bisa dipakai modul Detect untuk `icat`.

## 5. Seluruh test repo

```
$ pytest -v
tests/test_collect.py::test_verify_expected_hash PASSED
tests/test_collect.py::test_intake_and_integrity_ok_and_fail PASSED
tests/test_collect.py::test_real_images_with_pytsk3[test_fat32.img-FAT32-False] PASSED
tests/test_collect.py::test_real_images_with_pytsk3[test_ntfs.img-NTFS-False] PASSED
tests/test_collect.py::test_real_images_with_pytsk3[test_ext4.img-EXT4-False] PASSED
tests/test_collect.py::test_real_images_with_pytsk3[test_mbr_fat32.img-FAT32-True] PASSED
tests/test_extract.py::test_time_converters PASSED
tests/test_extract.py::test_parse_lnk PASSED
tests/test_extract.py::test_parse_bodyfile_deleted_and_pipe PASSED
tests/test_extract.py::test_run_extract_end_to_end PASSED
tests/test_protect.py::test_hash_file_detects_single_byte_change PASSED
tests/test_protect.py::test_custody_chain_and_tamper_detection PASSED
tests/test_protect.py::test_export_hashes_csv_and_hash_directory PASSED
13 passed in 8.35s
```

## 6. Image lain (NTFS dan MBR + FAT32)

```
$ python run_all.py --case-id case02 --image test_data/test_ntfs.img
[2/6] Extract: running timeline & artifact extraction...
      Extract status: ok
[5/6] Protect: verifying final evidence integrity & custody chain...
      Evidence status: INTEGRITY OK
      Custody chain  : Chain verified (14 entries)

$ python run_all.py --case-id case03 --image test_data/test_mbr_fat32.img
      Partitions found: 1
[2/6] Extract: running timeline & artifact extraction...
      Extract status: ok
[5/6] Protect: verifying final evidence integrity & custody chain...
      Evidence status: INTEGRITY OK
      Custody chain  : Chain verified (14 entries)
```

Pada image MBR, Collect menemukan 1 partisi berisi filesystem. Extract otomatis memakai `start_sector` partisi tersebut untuk `fls -o`.

## Kesimpulan

Semua file terhapus pada answer key terdeteksi di `timeline.csv` dengan `deleted=True`. Evidence tidak berubah (`INTEGRITY OK`) dan semua output Extract tercatat di custody chain yang valid, baik untuk FAT32, NTFS, maupun MBR + FAT32.