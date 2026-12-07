# Final Project - Forensik Digital

2 kategori kompleksitas berdasarkan bobot pengerjaan:
* **Full Project**: Proyek utuh dengan kompleksitas penuh.
* **Lighter Project**: Proyek dengan cakupan sedikit lebih ringan, namun mewajibkan penambahan **satu modul ekstra (*Extra Module*)** spesifik.

| No | Nama Proyek | Tingkat Kesulitan | Keterangan Khusus |
| :--- | :--- | :---: | :--- |
| **8** | **Disk Image Triage and Recovery** | Full Project | Pemulihan file terhapus dan *file carving* dari *disk image*. |

---

## Detail Topik & Arsitektur Proyek

### 8. Disk Image Triage and Recovery
> **Tujuan Utama:** Menemukan dan memulihkan barang bukti dari sebuah *disk image*, termasuk file-file yang telah dihapus oleh pengguna.

#### Alur Kerja (5 Modul)
1. **Collect**: Membuka/*mount* *disk image* dalam mode *read-only* menggunakan `pytsk3`.
2. **Protect**: Melakukan *hashing* terhadap *disk image* awal dan setiap file yang berhasil dipulihkan.
3. **Extract**: Membangun *file system timeline* serta mengekstrak riwayat peramban dan daftar *recent files*.
4. **Detect**: Memulihkan file yang dihapus melalui metadata sistem file (`fls`/`icat`) serta melakukan *file carving* berdasarkan *file signature* pada ruang tidak teralokasi (*unallocated space*).
5. **Report**: Menyaring file sistem yang aman (*known good files*) menggunakan database **NSRL**, lalu menulis laporan sumber tiap temuan.

#### Skenario Pengujian Saat Demo
Sebuah *public test image* berukuran kecil yang berisi file terhapus beserta daftar kunci jawabannya akan diujikan saat demo.

#### Arsitektur Sistem
```mermaid
flowchart LR
    subgraph Evidence
        A[("Demo Input: Disk Image<br/>(Small public test image berisi file terhapus)")]
    end

    subgraph YourTool ["Your Tool"]
        direction TB
        M1["1. Collect: Image Opener<br/>(Verifikasi hash, buka read-only dengan pytsk3)"]
        
        M3["3. Extract: Timeline Builder<br/>(fls & mactime, riwayat browser)"]
        DB1[("timeline.csv")]
        
        M4A["4. Detect: Deleted Recovery<br/>(fls -d daftar entri, icat salin berdasarkan inode)"]
        M4B["4. Detect: Carver<br/>(PhotoRec memindai unallocated space)"]
        DB2[("recovered/")]
        
        M2["2. Protect: Hasher<br/>(SHA-256 setiap file pulihan & image)"]
        DB3[("hashes.csv")]

        M1 -->|file system| M3
        M3 -->|rows| DB1
        M1 -->|entries| M4A
        M1 -->|unallocated| M4B
        M4A -->|files| DB2
        M4B -->|carved files| DB2
        DB2 -->|every file| M2
        M2 -->|save| DB3
    end

    subgraph Output
        M5["5. Report: Report<br/>(Menyaring file aman via NSRL, mencatat sumber tiap file)"]
        DB4[("report.pdf")]
        M5 --> DB4
    end

    A -->|read only| M1
    DB1 -->|timeline| M5
    M2 -->|hashed files| M5
```
---

## Pembagian Job

| Orang | Modul |
|-|-|
|A	| Collect + Protect: buka image read-only, hash sebelum dan sesudah, custody.jsonl |
|B	| Extract: timeline (fls/mactime), riwayat browser, recent files |
|C	| Detect: recovery lewat fls -d dan icat, carving PhotoRec |
|D	| Report: filter NSRL, laporan PDF, dan satu perintah untuk menjalankan semuanya |