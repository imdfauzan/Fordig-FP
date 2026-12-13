# Development History & Experiment Log — Modul 4: Detect

Catatan riwayat perkembangan, hasil audit, dan benchmark pengujian untuk Modul 4 (`Detect`) pada proyek `Fordig-FP`.

---

## 2026-12-13 — Fase 0: Studi Materi Kuliah, Audit Repo & Perencanaan

### 1. Konversi Materi Kuliah ke Knowledge Base Permanen
- Membaca penuh (teks + pemeriksaan visual slide diagram/infografis) dan mengonversi 4 materi PDF kuliah **Digital Forensics (`ET234712`)**:
  - `Prompt_Pendukung/markdown/week-09-mobile-device-forensics.md` (38 slide)
  - `Prompt_Pendukung/markdown/week-10-hands-on-mobile-device-forensics.md` (15 slide)
  - `Prompt_Pendukung/markdown/week-11-network-forensics.md` (27 slide)
  - `Prompt_Pendukung/markdown/week-15-final-project-preparation.md` (32 slide)
  - `Prompt_Pendukung/markdown/README.md` (indeks & sintesis lintas materi)
- Membuat `AGENTS.md` di root repository agar setiap sesi AI Agent baru otomatis memahami konteks kuliah dan Final Project Topik 8.

### 2. Audit Codebase Tim & Keputusan Arsitektur
- Mengaudit `collect.py`, `protect.py`, `run_all.py` (Orang A — selesai) dan `extract.py` + `tests/test_extract.py` (Orang B — selesai, kualitas ~92/100 dengan 3 catatan minor terdokumentasi di `docs/MEMORY.md`).
- Mengidentifikasi bahwa laptop pengembang menjalankan **Fedora Linux 45** (berbeda dengan `setup.sh` Ubuntu milik Orang A) sehingga dibuatkan `scripts/setup_fedora.sh` terpisah tanpa menyentuh `setup.sh`.
- **Keputusan Desain Disetujui User:**
  1. Fokus Fase 1 menyelesaikan inti Python `disktriage/detect.py` agar 100% menyatu dengan pipeline `run_all.py` (Web UI berbasis Python ditunda sebagai Fase 2 opsional).
  2. Menjaga keaslian byte bukti di `out/recovered/` (tidak melakukan edit/repair byte pada bukti asli), dan menambahkan pemeriksaan keutuhan *read-only* (`intact` vs `truncated_or_corrupted`) di `out/detect_summary.json`.
  3. Menyiapkan pengujian 3 tingkat: unit test rootless (`tests/test_detect.py`), benchmark 4 image rekan (`test_fat32`, `test_ntfs`, `test_ext4`, `test_mbr_fat32`), serta *unseen hard suite* + dukungan benchmark publik **DFTT #11**.

---

## 2026-12-13 — Fase 1: Implementasi Modul Detect, Unit Tests & Unseen Benchmark

### Perubahan Utama
- Menambahkan `scripts/setup_fedora.sh` (setup Fedora Linux via `dnf` tanpa mengubah `setup.sh` Ubuntu).
- Mengimplementasikan penuh `disktriage/detect.py`:
  - Layer 1: `fls -r -d -p -o <start_sector>` + `icat -r -o <start_sector>` (filter `(realloc)`, direktori, entri virtual, 0-byte `ext4`) + fallback `pytsk3`.
  - Layer 2: `PhotoRec` non-interaktif (`/cmd`, `mode_ext2` otomatis untuk partisi EXT) + fallback *signature carver* Python (`JPEG`, `PNG`, `PDF`, `GIF`, `ZIP`) + penyaringan file aktif (`active_hashes`) & deduplikasi.
  - Layer 3: `inspect_file_health()` secara *read-only* (`intact` vs `truncated_or_corrupted` vs `header_mismatch_or_corrupted` vs `unverified_binary`) disimpan ke `out/detect_summary.json`.
  - CLI mandiri `python -m disktriage.detect <image> --case-id <id>`.
- Menambahkan `tests/test_detect.py` (7 test end-to-end & mock jalur CLI `fls`/`icat`/`photorec`).
- Menambahkan `scripts/benchmark_detect.py` dengan 3 suite: `--suite teammate`, `--suite unseen-hard`, dan `--suite dftt11`.
- Menyusun dokumentasi tim `walktrough/Job Orang C.md` dan `walktrough/Walkthrough Orang C.md`.

### Hasil Verifikasi (Pra-`sudo dnf install` — Mode Fallback + Mock CLI)
- `pytest -v`: **16 passed, 4 skipped** (`0.92s`). Seluruh test `test_detect.py` (7/7), `test_extract.py` (4/4), `test_protect.py` (3/3), dan `test_collect.py` rootless (2/2) lulus.
- `python scripts/benchmark_detect.py --suite unseen-hard`: **9/9 (100.0%)**:
  - `unseen_nested_fat32.img`: `4/4 (100%)`, termasuk deteksi `broken.jpg` sebagai `truncated_or_corrupted` tanpa mengubah byte asli.
  - `unseen_corrupted_boot.img` (8.192 byte boot sector + backup boot sector dihapus): `2/2 (100%)` murni dari *file carving* (`metadata=none`).
  - `unseen_mbr_offset2048.img` (MBR `start_sector=2048`, `offset_bytes=1048576`): `3/3 (100%)`.
- Smoke test `run_all.py` pada replika persis payload `scripts/create_test_images.sh` (FAT32, MBR+FAT32, EXT4): **3/3 (100%)** pada ketiganya, `Active falsely recovered: False`, `Newly hashed recovered files: 0`, `Evidence status: INTEGRITY OK`, `Custody chain: Chain verified (21 entries)`.
- Hardening *double recheck* pada `disktriage/detect.py`: menambahkan `cwd=carve_work` + path absolut image saat memanggil `PhotoRec` agar `photorec.ses` tidak mengotori root repo, melewati inode `0` rusak di `parse_fls_deleted()`, dan mendukung spasi opsional sebelum `(realloc)`.
- Menambahkan panduan penggunaan repo lengkap di `walktrough/Panduan Menjalankan Repo.md`.

### Langkah Berikutnya (Menunggu Eksekusi `sudo` oleh User di Terminal)
- Jalankan `bash scripts/setup_fedora.sh` untuk menginstal binary asli `fls`, `icat`, `mactime`, dan `photorec`.
- Jalankan `sudo bash scripts/create_test_images.sh`, lalu uji ulang `pytest -v` (20/20 test) dan `python scripts/benchmark_detect.py --suite teammate` serta `--suite dftt11`.
