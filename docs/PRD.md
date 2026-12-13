# Product Requirements Document (PRD) — Modul 4: Detect (`Disk Image Triage and Recovery`)

## Problem Statement

Dalam proyek Final Project Digital Forensics (`ET234712`, Kelompok 4 — Topik 8: *Disk Image Triage and Recovery*), modul **1. Collect**, **2. Protect**, dan **3. Extract** sudah selesai diimplementasikan, namun modul **4. Detect** masih berupa *stub* kosong yang tidak memulihkan file apa pun. Tanpa modul Detect yang fungsional, pipeline tidak dapat memulihkan file yang telah dihapus pengguna maupun memindai ruang tidak teralokasi (*unallocated space*) untuk dicocokkan terhadap kunci jawaban (*answer key*) saat Demo Week 16.

Selain itu, anggota tim pemegang modul Detect membutuhkan alur kerja dan kode yang bersih, terukur pada barang bukti di luar data uji buatan rekan (*unseen test images*), serta mematuhi aturan ketat forensik digital (bukti asli *read-only*, setiap file pulihan ter-hash di *custody log*, dan tidak ada modifikasi byte bukti).

## Solution

Membangun implementasi penuh **Modul 4: Detect** yang terintegrasi langsung ke pipeline Python `disktriage` melalui dua lapisan pemulihan saling melengkapi:
1. **Metadata-based Deleted File Recovery:** Menggunakan The Sleuth Kit (`fls -d` + `icat`, dengan fallback `pytsk3`) untuk menemukan dan mengekstrak entri file yang sudah dihapus pada setiap partisi teralokasi.
2. **Signature-based File Carving:** Menggunakan `PhotoRec` dalam mode non-interaktif (`/cmd`, dengan fallback *signature carver* Python untuk ruang tidak teralokasi) guna memulihkan file ketika *metadata* sistem file sudah hilang, terhapus pointer bloknya (misalnya pada `ext4`), atau partisi/boot sector rusak.
3. **Read-Only File Health Validation:** Memeriksa kecocokan *magic header/footer* setiap file hasil pemulihan tanpa mengubah 1 byte pun isi file bukti, agar investigator tahu mana file yang utuh (`intact`) dan mana yang terpotong/tertimpa sebagian (`truncated_or_corrupted`), sembari menjaga nilai hash SHA-256 100% autentik.

## User Stories

1. As a forensic examiner (student running the demo), I want to run one unified pipeline command on an unseen disk image, so that deleted files are automatically recovered without manual terminal steps.
2. As a forensic examiner, I want the Detect module to open and read the disk image strictly in read-only mode, so that initial and final SHA-256 integrity checks always report `INTEGRITY OK`.
3. As a forensic examiner, I want deleted files with intact filesystem metadata to be recovered with their original filenames and paths via `fls -d` and `icat`, so that findings are immediately readable and traceable to their inode.
4. As a forensic examiner, I want multi-partition disk images (such as MBR/GPT) to use the partition's sector offset (`start_sector`) for Sleuth Kit CLI tools and byte offset (`offset_bytes`) for `pytsk3`, so that nested partitions are handled accurately.
5. As a forensic examiner, I want reallocated deleted entries (`(realloc)`) and virtual filesystem metadata entries (`$OrphanFiles`, `$FAT1`, `$MFT`) to be skipped during deleted recovery, so that unrelated active files or system noise are not misreported as recovered evidence.
6. As a forensic examiner, I want zero-byte metadata recoveries (common on `ext4` when `rm` clears block pointers) to be detected and deferred to file carving, so that empty placeholder files do not pollute recovery counts or mask real carved evidence.
7. As a forensic examiner, I want `PhotoRec` to run non-interactively on unallocated space, so that deleted files whose metadata was destroyed or wiped (including `ext4` and damaged boot sectors) are still recovered by file signature.
8. As a forensic examiner, I want carved files that match active (non-deleted) files or duplicate already-recovered hashes to be filtered out, so that `recovered/` stays clean, focused on deleted evidence, and avoids redundant duplicates.
9. As a forensic examiner, I want every recovered file to be hashed (MD5, SHA-1, SHA-256) and logged into `custody.jsonl` with explicit `source_method` (`icat` or `photorec`) and `source_inode`, so that downstream `hashes.csv` and NSRL filtering in the Report module work seamlessly.
10. As a forensic examiner, I want every external CLI command executed by Detect (`fls`, `icat`, `photorec`) to be recorded in `custody.jsonl` with UTC timestamps and return codes, so that the forensic process is fully auditable.
11. As a forensic examiner, I want a read-only file health check on every recovered file (`intact`, `truncated_or_corrupted`, or `unverified_binary`) written to a summary JSON without modifying recovered file bytes, so that partially overwritten files are transparently documented without breaking SHA-256 matching.
12. As a developer testing Detect standalone, I want to run Detect directly from the command line against any disk image without running the whole pipeline, so that I can iterate and debug rapidly.
13. As a developer working on Fedora Linux (while teammates use WSL Ubuntu), I want a dedicated Fedora setup script that installs Sleuth Kit, PhotoRec, and Python dependencies without breaking Ubuntu's `setup.sh`, so that all team environments stay compatible.
14. As a student preparing for Demo Week 16, I want automated accuracy benchmarks against both teammate synthetic images (FAT32, NTFS, ext4, MBR+FAT32) and unseen/public forensic images (such as DFTT #11), so that I can verify the tool generalizes beyond one test set.
15. As a student being graded individually on code understanding and Git history, I want clear, modular code and accompanying team walkthrough documentation, so that I can confidently explain every step of Detect during the live demo.

## Implementation Decisions

- **Module Contract Preservation:** The Detect entry point preserves the exact signature and return payload expected by the pipeline runner: receiving `EvidenceContext`, `CustodyLog`, `out_dir`, `work_dir`, and optional `manifest`, saving recovered outputs under `out_dir/recovered`, and returning `status`, `recovered_dir`, `recovered_count`, plus structured method counts and summary path.
- **Two-Layer Recovery with Graceful Fallbacks:**
  - Layer 1 runs Sleuth Kit `fls -r -d -p -o <start_sector>` and `icat -r -o <start_sector>`, falling back to read-only `pytsk3` unallocated directory traversal if Sleuth Kit binaries are unavailable.
  - Layer 2 runs non-interactive `PhotoRec` (`/cmd`) targeting unallocated/free space when supported (and whole-partition carving with active-file hash exclusion when needed), falling back to a lightweight pure-Python magic-byte signature carver (JPEG, PNG, PDF, GIF, ZIP) on unallocated blocks if `PhotoRec` is unavailable.
- **Active-File & Duplicate Hash Filtering:** Before registering carved outputs, SHA-256 hashes of active (allocated) files across partitions are computed via read-only `pytsk3` reads so carving does not re-emit untouched active files, and identical hashes already recovered are skipped to keep evidence clean.
- **Path Safety:** All recovered relative paths from filesystem metadata are sanitized to prevent directory traversal (`..`) and filename collisions while preserving readable original names.
- **Read-Only Health Validation (Zero Byte Mutation):** File health inspection checks header/footer signatures (JPEG SOI/EOI, PNG signature/IEND, PDF header/`%%EOF`, ZIP magic/EOCD, UTF-8 text validity) strictly read-only and stores results in `detect_summary.json`.
- **Single-Language Team Architecture (Phase 1 First):** All core Detect logic remains in Python within the existing `disktriage` package so team integration stays unbroken and lightweight for 1 GiB RAM VMs. Any web UI wrapper is explicitly deferred to an optional Phase 2 after Phase 1 achieves full test and accuracy verification.

## Testing Decisions

- **Testing Philosophy:** Test external, observable forensic guarantees rather than internal helper details — specifically: exact SHA-256 recovery of deleted files, zero-byte mutation of the source disk image (`before == after`), valid SHA-256 custody hash chains, accurate handling of deleted files in nested subdirectories, carving recovery when filesystem metadata is absent/corrupted, and accurate read-only classification of intact vs truncated files.
- **Primary Test Seam:** `run_detect(...)` invoked through `EvidenceContext` and `CustodyLog` on ephemeral synthetic images (rootless FAT32 via `mtools` plus raw signature-carving images), matching the prior art established in `tests/test_extract.py`, `tests/test_collect.py`, and `tests/test_protect.py`.
- **Extended Accuracy Seam:** End-to-end benchmark runner comparing recovered SHA-256/MD5 hashes against published answer keys across three suites: (1) teammate 4-image suite (FAT32, NTFS, ext4, MBR+FAT32), (2) unseen hard synthetic suite (nested directories, spaces in filenames, wiped metadata, truncated JPEG/PDF), and (3) optional public DFTT #11 FAT32 carving benchmark.

## Out of Scope

- **Modifying or "repairing" bytes of recovered evidence files:** Strictly prohibited in `out/recovered/` because altering any byte invalidates cryptographic hashes and violates forensic procedure compliance.
- **Rewriting backend modules in Go, Rust, or building a separate Next.js backend:** Out of scope for Phase 1 to preserve the team's unified Python pipeline contract.
- **NSRL known-good filtering and PDF report generation:** Owned by Person D (`Report` module).
- **Timeline construction and browser/recent artifact parsing:** Owned by Person B (`Extract` module).
- **Live memory acquisition or encrypted container cracking:** Outside Topic 8 scope.

## Further Notes

- Rubric alignment (Week 15 Slide 31): 30 pts Execution & Procedure Compliance (read-only + hashed), 20 pts Accuracy (answer key match), 20 pts Individual Level of Understanding (live code Q&A), 15 pts Report, 15 pts Subjective (effort & Git history).
- All original PDFs under `Prompt_Pendukung/` remain strictly unmodified.
