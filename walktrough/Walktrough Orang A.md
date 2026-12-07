## Eksekusi di PC Server (WSL Ubuntu)

> **Alur kerja:** Edit file di **Laptop 1 (ASUS)** → `git push` ke GitHub → SSH ke **PC Server (WSL Ubuntu)** → `git pull` → jalankan semua script & test di PC Server.

### 3. Setup Dependencies & Virtual Environment (Cukup 1x di Awal / Saat `requirements.txt` Berubah)

```bash
chmod +x setup.sh scripts/create_test_images.sh
./setup.sh
source .venv/bin/activate
```

Verifikasi `pytsk3` dan tools Sleuth Kit sudah aktif:

```bash
python -c "import pytsk3; print('TSK:', pytsk3.TSK_VERSION_STR)"
```

### 4. Jalankan Unit Test Awal (`protect` & `collect` non-image)

```bash
source .venv/bin/activate
pytest -v tests/test_protect.py #ada error disini, jadi ada command tambahan
```
Command tambahan yg dilakukan:
```bash
printf "[pytest]\npythonpath = .\n" > pytest.ini
pytest -v tests/test_protect.py
python -c "import site; open(site.getsitepackages()[0] + '/fordig.pth', 'w').write('$PWD\n')"
pytest -v tests/test_protect.py #baru berhasil
```
### 5. Buat Test Image Sintetik (`FAT32`, `NTFS`, `EXT4`, `MBR+FAT32`) & Kunci Jawaban

Script ini membutuhkan `sudo` untuk `mount -o loop` dan `losetup`. File image disimpan di `test_data/` (otomatis di-ignore oleh `.gitignore` agar tidak ter-push ke GitHub).

```bash
sudo bash scripts/create_test_images.sh
```

Verifikasi struktur partisi & isi image dengan Sleuth Kit (sesuai Fase 3):

```bash
# Cek image tanpa tabel partisi (offset sektor 0)
fsstat -o 0 test_data/test_fat32.img
fls -r -o 0 test_data/test_fat32.img

# Cek image dengan tabel partisi MBR (catatan: lihat kolom Start dari mmls)
mmls test_data/test_mbr_fat32.img
fsstat -o 2048 test_data/test_mbr_fat32.img
fls -r -o 2048 test_data/test_mbr_fat32.img
```

### 6. Jalankan Full Test Suite (Unit + Integration Test pada 4 Test Image)

```bash
source .venv/bin/activate
pytest -v
```

Semua test di `tests/test_protect.py` dan `tests/test_collect.py` harus berstatus `PASSED` (termasuk uji 4 image di `test_data/`).

### 7. Uji Jalankan Pipeline Lengkap (`run_all.py`) & Cek Output

Jalankan pipeline pada salah satu image uji, misalnya `test_mbr_fat32.img`:

```bash
source .venv/bin/activate

# Ambil SHA-256 awal sebagai simulasi hash dari dosen (opsional)
EXPECTED=$(sha256sum test_data/test_mbr_fat32.img | awk '{print $1}')

python run_all.py \
  --case-id case01 \
  --image test_data/test_mbr_fat32.img \
  --expected-hash "$EXPECTED"
```

Periksa hasil output di `cases/case01/`:

```bash
cat cases/case01/out/manifest.json
cat cases/case01/custody/custody.jsonl
cat cases/case01/out/hashes.csv
ls -l cases/case01/evidence/   # pastikan permission -r--r--r-- (444)
```

Opsional — kunci `custody.jsonl` agar benar-benar *append-only* di filesystem ext4 Linux:

```bash
sudo chattr +a cases/case01/custody/custody.jsonl
```

### 8. Inspeksi Cepat Image Secara Standalone (Via `collect.py`)

```bash
python -m disktriage.collect test_data/test_ntfs.img
python -m disktriage.collect test_data/test_mbr_fat32.img
```

### 9. Handoff ke Tim B, C, D

Contoh file kontrak (`manifest.json`, `custody.jsonl`, `hashes.csv`) sudah tersedia di `examples/handoff_sample/` dan kontrak antar modul sudah tertulis di `README.md`. Jika ingin me-regenerate sample:

```bash
python scripts/generate_handoff_samples.py
```

### Catatan Troubleshooting WSL Ubuntu

- **SSH server di WSL2**: Jika `systemctl enable --now ssh` gagal karena systemd belum aktif di WSL, jalankan `sudo service ssh start`.
- **Error `mount: failed to setup loop device`**: Pastikan memakai **WSL2** (bukan WSL1). Cek dari PowerShell Windows dengan `wsl -l -v`.
- **Error `\r: command not found` saat menjalankan `.sh`**: Repo sudah memakai `.gitattributes` (`eol=lf`). Jika tetap terjadi, jalankan `sed -i 's/\r$//' setup.sh scripts/create_test_images.sh`.
- **Jangan push folder `test_data/` atau `cases/*/evidence/` ke GitHub**: Sudah ditangani oleh `.gitignore` supaya ukuran repo tetap ringan.

---

## Log Eksekusi di PC Server
```bash
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ pytest -v tests/test_protect.py
======================================================================== test session starts ========================================================================
platform linux -- Python 3.14.4, pytest-9.2.0, pluggy-1.7.0 -- /home/pc04-labdti/Fordig-FP/.venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/pc04-labdti/Fordig-FP
configfile: pytest.ini
collected 3 items                                                                                                                                                   

tests/test_protect.py::test_hash_file_detects_single_byte_change PASSED                                                                                       [ 33%]
tests/test_protect.py::test_custody_chain_and_tamper_detection PASSED                                                                                         [ 66%]
tests/test_protect.py::test_export_hashes_csv_and_hash_directory PASSED                                                                                       [100%]

========================================================================= 3 passed in 0.03s =========================================================================
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ sudo bash scripts/create_test_images.sh
=== Creating test_data/test_fat32.img (fat32, no partition table) ===
=== Creating test_data/test_ntfs.img (ntfs, no partition table) ===
test_data/test_ntfs.img is not a block device.
mkntfs forced anyway.
The sector size was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 512 bytes.
The partition start sector was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 0.
The number of sectors per track was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 0.
The number of heads was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 0.
To boot from a device, Windows needs the 'partition start sector', the 'sectors per track' and the 'number of heads' to be set.
Windows will not be able to boot from this device.
=== Creating test_data/test_ext4.img (ext4, no partition table) ===
=== Creating test_data/test_mbr_fat32.img (MBR partition table + FAT32) ===

=== Done! Generated images in test_data/ ===
total 197M
-rw-r--r-- 1 pc04-labdti pc04-labdti 1.7K Dec  7 14:39 answer_key.csv
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:39 test_ext4.img
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:39 test_fat32.img
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:39 test_mbr_fat32.img
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:39 test_ntfs.img

=== Answer Key (test_data/answer_key.csv) ===
image,path,sha256,deleted
test_fat32.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_fat32.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_fat32.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_fat32.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
test_ntfs.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_ntfs.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_ntfs.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_ntfs.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
test_ext4.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_ext4.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_ext4.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_ext4.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
test_mbr_fat32.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_mbr_fat32.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_mbr_fat32.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_mbr_fat32.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ sudo bash scripts/create_test_images.sh
=== Creating test_data/test_fat32.img (fat32, no partition table) ===
=== Creating test_data/test_ntfs.img (ntfs, no partition table) ===
test_data/test_ntfs.img is not a block device.
mkntfs forced anyway.
The sector size was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 512 bytes.
The partition start sector was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 0.
The number of sectors per track was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 0.
The number of heads was not specified for test_data/test_ntfs.img and it could not be obtained automatically.  It has been set to 0.
To boot from a device, Windows needs the 'partition start sector', the 'sectors per track' and the 'number of heads' to be set.
Windows will not be able to boot from this device.
=== Creating test_data/test_ext4.img (ext4, no partition table) ===
=== Creating test_data/test_mbr_fat32.img (MBR partition table + FAT32) ===

=== Done! Generated images in test_data/ ===
total 197M
-rw-r--r-- 1 pc04-labdti pc04-labdti 1.7K Dec  7 14:43 answer_key.csv
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:43 test_ext4.img
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:43 test_fat32.img
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:43 test_mbr_fat32.img
-r--r--r-- 1 pc04-labdti pc04-labdti  64M Dec  7 14:43 test_ntfs.img

=== Answer Key (test_data/answer_key.csv) ===
image,path,sha256,deleted
test_fat32.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_fat32.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_fat32.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_fat32.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
test_ntfs.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_ntfs.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_ntfs.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_ntfs.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
test_ext4.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_ext4.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_ext4.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_ext4.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
test_mbr_fat32.img,/active_note.txt,5f5cda192d49a72be7a077a73fa67db4196d212e2e8fd13aa342b1523ec56bcc,false
test_mbr_fat32.img,/deleted_secret.txt,75a7c233cb19404396d9368adeb8dff5894b60922cf320270d0409d0a319e1e7,true
test_mbr_fat32.img,/deleted_photo.jpg,5f20d3b0b004d72fa0fd1e18293a0a484ce6d24a7b26555daa7e93c3516756d2,true
test_mbr_fat32.img,/deleted_doc.pdf,9ceaa7dc492cd52464c9ea763f597180ffa436c4ca31edda566e9b3586ac0c56,true
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ fsstat -o 0 test_data/test_fat32.img
FILE SYSTEM INFORMATION
--------------------------------------------
File System Type: FAT32

OEM Name: mkfs.fat
Volume ID: 0x3b12c98e
Volume Label (Boot Sector): TESTFAT    
Volume Label (Root Directory): TESTFAT    
File System Type Label: FAT32   
Next Free Sector (FS Info): 2059
Free Sector Count (FS Info): 129020

Sectors before file system: 0

File System Layout (in sectors)
Total Range: 0 - 131071
* Reserved: 0 - 31
** Boot Sector: 0
** FS Info Sector: 1
** Backup Boot Sector: 6
* FAT 0: 32 - 1040
* FAT 1: 1041 - 2049
* Data Area: 2050 - 131071
** Cluster Area: 2050 - 131071
*** Root Directory: 2050 - 2050

METADATA INFORMATION
--------------------------------------------
Range: 2 - 2064358
Root Directory: 2

CONTENT INFORMATION
--------------------------------------------
Sector Size: 512
Cluster Size: 512
Total Cluster Range: 2 - 129023

FAT CONTENTS (in sectors)
--------------------------------------------
2050-2050 (1) -> EOF
2051-2051 (1) -> EOF
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ fls -r -o 0 test_data/test_fat32.img
r/r 3:  TESTFAT     (Volume Label Entry)
r/r 6:  active_note.txt
r/r * 9:        deleted_secret.txt
r/r * 12:       deleted_photo.jpg
r/r * 15:       deleted_doc.pdf
v/v 2064355:    $MBR
v/v 2064356:    $FAT1
v/v 2064357:    $FAT2
V/V 2064358:    $OrphanFiles
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ mmls test_data/test_mbr_fat32.img
DOS Partition Table
Offset Sector: 0
Units are in 512-byte sectors

      Slot      Start        End          Length       Description
000:  Meta      0000000000   0000000000   0000000001   Primary Table (#0)
001:  -------   0000000000   0000002047   0000002048   Unallocated
002:  000:000   0000002048   0000131071   0000129024   Win95 FAT32 (0x0c)
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ fsstat -o 2048 test_data/test_mbr_fat32.img
FILE SYSTEM INFORMATION
--------------------------------------------
File System Type: FAT32

OEM Name: mkfs.fat
Volume ID: 0x3b276fea
Volume Label (Boot Sector): MBRFAT32   
Volume Label (Root Directory): MBRFAT32   
File System Type Label: FAT32   
Next Free Sector (FS Info): 2027
Free Sector Count (FS Info): 127004

Sectors before file system: 2048

File System Layout (in sectors)
Total Range: 0 - 129023
* Reserved: 0 - 31
** Boot Sector: 0
** FS Info Sector: 1
** Backup Boot Sector: 6
* FAT 0: 32 - 1024
* FAT 1: 1025 - 2017
* Data Area: 2018 - 129023
** Cluster Area: 2018 - 129023
*** Root Directory: 2018 - 2018

METADATA INFORMATION
--------------------------------------------
Range: 2 - 2032102
Root Directory: 2

CONTENT INFORMATION
--------------------------------------------
Sector Size: 512
Cluster Size: 512
Total Cluster Range: 2 - 127007

FAT CONTENTS (in sectors)
--------------------------------------------
2018-2018 (1) -> EOF
2019-2019 (1) -> EOF
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ fls -r -o 2048 test_data/test_mbr_fat32.img
r/r 3:  MBRFAT32    (Volume Label Entry)
r/r 6:  active_note.txt
r/r * 9:        deleted_secret.txt
r/r * 12:       deleted_photo.jpg
r/r * 15:       deleted_doc.pdf
v/v 2032099:    $MBR
v/v 2032100:    $FAT1
v/v 2032101:    $FAT2
V/V 2032102:    $OrphanFiles
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ pytest -v
======================================================================== test session starts ========================================================================
platform linux -- Python 3.14.4, pytest-9.2.0, pluggy-1.7.0 -- /home/pc04-labdti/Fordig-FP/.venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/pc04-labdti/Fordig-FP
configfile: pytest.ini
collected 9 items                                                                                                                                                   

tests/test_collect.py::test_verify_expected_hash PASSED                                                                                                       [ 11%]
tests/test_collect.py::test_intake_and_integrity_ok_and_fail PASSED                                                                                           [ 22%]
tests/test_collect.py::test_real_images_with_pytsk3[test_fat32.img-FAT32-False] PASSED                                                                        [ 33%]
tests/test_collect.py::test_real_images_with_pytsk3[test_ntfs.img-NTFS-False] PASSED                                                                          [ 44%]
tests/test_collect.py::test_real_images_with_pytsk3[test_ext4.img-EXT4-False] PASSED                                                                          [ 55%]
tests/test_collect.py::test_real_images_with_pytsk3[test_mbr_fat32.img-FAT32-True] PASSED                                                                     [ 66%]
tests/test_protect.py::test_hash_file_detects_single_byte_change PASSED                                                                                       [ 77%]
tests/test_protect.py::test_custody_chain_and_tamper_detection PASSED                                                                                         [ 88%]
tests/test_protect.py::test_export_hashes_csv_and_hash_directory PASSED                                                                                       [100%]

========================================================================= 9 passed in 3.08s =========================================================================
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ EXPECTED=$(sha256sum test_data/test_mbr_fat32.img | awk '{print $1}')
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ python run_all.py \
  --case-id case01 \
  --image test_data/test_mbr_fat32.img \
  --expected-hash "$EXPECTED"
[1/6] Collect: staging & hashing evidence for case 'case01'...
      SHA-256 initial: 53a805a564da012b8590ff1b50a40c801d04190eccabdce8c24d05a6ccf26fc5
      Partitions found: 1
[2/6] Extract: running timeline & artifact extraction...
      Extract status: stub
[3/6] Detect: running deleted recovery & carving...
      Detect status: stub
[4/6] Protect: hashing recovered files & exporting hashes.csv...
      Newly hashed recovered files: 0; total CSV rows: 1
[5/6] Protect: verifying final evidence integrity & custody chain...
      Evidence status: INTEGRITY OK
      Custody chain  : Chain verified (6 entries)
[6/6] Report: generating report...
      Report status: stub
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ cat cases/case01/out/manifest.json
{
  "case_id": "case01",
  "created_at_utc": "2026-12-07T07:46:58.267821+00:00",
  "image_path": "/home/pc04-labdti/Fordig-FP/cases/case01/evidence/test_mbr_fat32.img",
  "image_size": 67108864,
  "initial_hashes": {
    "md5": "a832a4a8a9704061a494d14c9a883160",
    "sha1": "f033b74553ee1a78daf45d09f4b34c5819ab67ec",
    "sha256": "53a805a564da012b8590ff1b50a40c801d04190eccabdce8c24d05a6ccf26fc5"
  },
  "expected_hash_check": {
    "algorithm": "sha256",
    "expected": "53a805a564da012b8590ff1b50a40c801d04190eccabdce8c24d05a6ccf26fc5",
    "actual": "53a805a564da012b8590ff1b50a40c801d04190eccabdce8c24d05a6ccf26fc5",
    "match": true
  },
  "partitions": [
    {
      "index": 2,
      "desc": "Win95 FAT32 (0x0c)",
      "start_sector": 2048,
      "length_sectors": 129024,
      "offset_bytes": 1048576,
      "length_bytes": 66060288,
      "sector_size": 512,
      "fstype": "FAT32",
      "block_size": 512
    }
  ]
}
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ sudo chattr +a cases/case01/custody/custody.jsonl
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ python -m disktriage.collect test_data/test_ntfs.img
<frozen runpy>:128: RuntimeWarning: 'disktriage.collect' found in sys.modules after import of package 'disktriage', but prior to execution of 'disktriage.collect'; this may result in unpredictable behaviour
{
  "image_path": "test_data/test_ntfs.img",
  "partitions": [
    {
      "index": 0,
      "desc": "no partition table",
      "start_sector": 0,
      "length_sectors": null,
      "offset_bytes": 0,
      "length_bytes": null,
      "sector_size": 512,
      "fstype": "NTFS",
      "block_size": 4096
    }
  ]
}
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ python -m disktriage.collect test_data/test_mbr_fat32.img
<frozen runpy>:128: RuntimeWarning: 'disktriage.collect' found in sys.modules after import of package 'disktriage', but prior to execution of 'disktriage.collect'; this may result in unpredictable behaviour
{
  "image_path": "test_data/test_mbr_fat32.img",
  "partitions": [
    {
      "index": 2,
      "desc": "Win95 FAT32 (0x0c)",
      "start_sector": 2048,
      "length_sectors": 129024,
      "offset_bytes": 1048576,
      "length_bytes": 66060288,
      "sector_size": 512,
      "fstype": "FAT32",
      "block_size": 512
    }
  ]
}
(.venv) pc04-labdti@DESKTOP-OTNH21C:~/Fordig-FP$ python scripts/generate_handoff_samples.py
Generated handoff samples in /home/pc04-labdti/Fordig-FP/examples/handoff_sample
Custody verification: Chain verified (5 entries)
```