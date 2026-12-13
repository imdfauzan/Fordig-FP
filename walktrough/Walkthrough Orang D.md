# Walkthrough Orang D — Report (`disktriage/report.py`)

**Penanggung Jawab:** Rafika Az Zahra Kusumastuti (`5027231050`)
**Lingkungan:** Windows 11 + WSL 2 Ubuntu, Python 3.12.3, `reportlab`, Sleuth Kit & PhotoRec asli (via `./setup.sh`).

---

## 1. Setup Environment (WSL Ubuntu)

```bash
wsl -d Ubuntu
cd "/mnt/d/Kuliah/Tahun 4/Semester 7/Forensik Digital/Tugas/Fordig-FP"
chmod +x setup.sh scripts/create_test_images.sh
./setup.sh && sudo apt install -y mtools
source .venv/bin/activate
pip install reportlab
sudo bash scripts/create_test_images.sh
```

> Catatan: `wsl` tanpa `-d` sempat membuka distro `docker-desktop` (tanpa `bash`) sehingga `./setup.sh` gagal dengan `env: can't execute 'bash'`. Solusi: `wsl -d Ubuntu` / `wsl --set-default Ubuntu`.

## 2. Pipeline Penuh dengan Report

```text
$ python run_all.py --case-id case01 --image test_data/test_fat32.img
[1/6] Collect: staging & hashing evidence for case 'case01'...
      SHA-256 initial: 89bae317b4bb3f6ac2af4f84a57ae8a35c9ed06eca8be095fb6afa4fcb021e9c
      Partitions found: 1
[2/6] Extract: running timeline & artifact extraction...
      Extract status: ok
[3/6] Detect: running deleted recovery & carving...
      Detect status: ok
[4/6] Protect: hashing recovered files & exporting hashes.csv...
      Newly hashed recovered files: 0; total CSV rows: 12
[5/6] Protect: verifying final evidence integrity & custody chain...
      Evidence status: INTEGRITY OK
      Custody chain  : Chain verified (25 entries)
[6/6] Report: generating report...
      Report status: ok
```

## 3. Hasil `report.pdf` (case01, `test_fat32.img`)

| Bagian | Hasil |
| :--- | :--- |
| Integritas | SHA-256 awal = akhir `89bae317…21e9c` → **INTEGRITY OK**, **Custody chain verified** |
| Partisi | `p0`, no partition table, FAT32, start sector 0 |
| Pemulihan | 4 file pulihan (3 `icat` + 1 `photorec`) → **3 SHA-256 unik** |
| Barang bukti | `deleted_secret.txt` (inode 9), `deleted_photo.jpg` (inode 12), `deleted_doc.pdf` (inode 15 + `photorec` unallocated) — semua `intact` |
| Timeline | 6 event file terhapus (3 file × MACB `.a..` & `m..b`), 5 recent files, 0 browser |
| Custody | 25 entri, ujung rantai `59ee7850…7a69` |

![report.pdf case01](screenshots/report_pdf_case01.png)

## 4. Uji Filter NSRL (NSRL Tiruan, UPPERCASE)

```text
$ echo "D8D992FA63A922961BE42717863A5419" > /tmp/known_good.txt   # MD5 deleted_secret.txt
$ python -m disktriage.report --case-dir cases/case01 --nsrl /tmp/known_good.txt
```

Hasil: `known_good: 1` (`deleted_secret.txt` masuk tabel *File known-good yang dibuang*), `evidence: 2`. Membuktikan normalisasi UPPERCASE → lowercase bekerja.

Setelah report ditambahkan ke custody, rantai tetap valid:

```text
$ python -c "from disktriage.protect import verify_chain; print(verify_chain('cases/case01/custody/custody.jsonl').message)"
Chain verified (26 entries)
```

## 5. Unit Test

```text
$ pytest -v
tests/test_report.py::test_report_pdf_created_and_logged_in_custody PASSED
tests/test_report.py::test_nsrl_filter_is_case_insensitive PASSED
tests/test_report.py::test_missing_optional_inputs_do_not_crash PASSED
tests/test_report.py::test_classify_dedups_by_sha256_and_ignores_non_recovery_rows PASSED
tests/test_report.py::test_load_nsrl_from_rds_sqlite PASSED
=================== 3 failed, 22 passed in 21.73s ===================
```

3 test yang gagal bukan dari modul Report dan sudah dilaporkan ke pemilik modul:

| Test | Pemilik | Penyebab |
| :--- | :--- | :--- |
| `test_real_images_with_pytsk3[test_mbr_fat32.img]` | A | Di WSL, `losetup -P` tidak membuat `${LOOP_DEV}p1` → partisi tidak ter-format (`mmls` OK, `fsstat -o 2048` gagal) |
| `test_run_detect_corrupted_filesystem_carving` | C | Dengan `photorec` asli terpasang, JPEG hasil carving berbeda SHA-256 dari python carver |
| `test_cli_branches_fls_icat_and_photorec` | C | Path repo mengandung spasi sehingga shebang `#!<python>` stub `fls`/`icat` gagal |