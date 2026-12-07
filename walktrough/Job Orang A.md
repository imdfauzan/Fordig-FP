Peranmu A (Collect + Protect) adalah fondasi pipeline: semua modul lain bergantung pada `custody.jsonl`, hasil hash, dan *evidence context* darimu. Jadi **antarmuka ke B, C, D harus selesai paling awal**, supaya mereka tidak menunggu.

## Keputusan lingkungan: 
Laptopmu (ASUS) meng SSH PC Server (WSL Ubuntu)

## Fase 0: Setup (Hari 1)

**0.1 SSH WSL Ubuntu**

```bash
sudo apt update && sudo apt install -y openssh-server git python3-venv python3-pip \
  build-essential python3-dev libtsk-dev sleuthkit testdisk ewf-tools \
  ntfs-3g dosfstools exfatprogs exiftool
sudo systemctl enable --now ssh
ip a    # catat IP server
```

**0.2 Python environment**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install pytsk3
python -c "import pytsk3; print(pytsk3.TSK_VERSION_STR)"
```

Kalau `pip install pytsk3` gagal, coba `sudo apt install python3-pytsk3`.

**0.3 Repo GitHub dan struktur folder**

```
Fordig-FP/
    disktriage/
        protect.py      # hasher + custody (milikmu)
        collect.py      # evidence context (milikmu)
        extract.py      # B
        detect.py       # C
        report.py       # D
    run_all.py        # runner (kamu buat kerangkanya, D menyelesaikan)
    setup.sh
    requirements.txt
    tests/
    cases/
        <case_id>/
            evidence/         # image asli, read-only
            custody/custody.jsonl
            work/
            out/              # timeline.csv, recovered/, hashes.csv, report.pdf
```

**0.4 Kontrak antar modul.** Tulis di `README` dan bagikan ke tim hari ini juga:

- Input semua modul: `EvidenceContext` (dari `collect.py`) dan `CustodyLog` (dari `protect.py`).
- Setiap file yang dihasilkan modul mana pun (timeline.csv, file pulihan, dll.) wajib lewat `protect.hash_and_log(...)`.
- Semua waktu dalam UTC.

## Fase 1: Data uji (Hari 1–2)

Kamu butuh beberapa image dengan kunci jawaban. Ada tiga sumber.

**A. Image buatan sendiri (paling cepat, tanpa flashdisk).** Bikin image kecil (256 MB–1 GB).

```bash
dd if=/dev/zero of=test_fat.img bs=1M count=512
mkfs.vfat -F 32 test_fat.img
mkdir /tmp/m && sudo mount -o loop test_fat.img /tmp/m
# isi dengan file (jpg, pdf, txt), catat daftar + sha256-nya, lalu hapus sebagian
sudo umount /tmp/m
```

Ulangi dengan `mkfs.ntfs -F` dan `mkfs.ext4`. Simpan `answer_key.csv` (path, sha256, dihapus atau tidak).

**B. Flashdisk 32 GB.** Pakai flashdisk untuk dua hal:

1. **Latihan akuisisi sungguhan.** Ini nilai plus di bagian *Procedure Compliance*. Partisi kecil saja (misalnya 1–2 GB berisi FAT32/NTFS dan file terhapus), lalu image-kan:

```bash
lsblk -o NAME,SIZE,FSTYPE,MODEL,TRAN,MOUNTPOINT   # cari flashdisk: ~32G, TRAN=usb
sudo umount /dev/sdX*                              # ganti sdX, JANGAN salah device!
sudo blockdev --setro /dev/sdX                     # simulasi write blocker
sudo dd if=/dev/sdX of=cases/case01/evidence/flash.dd bs=4M status=progress conv=noerror,sync
sha256sum /dev/sdX flash.dd                        # kedua hash harus sama
```

   Hati-hati: salah ketik `of=` bisa menimpa disk PC-mu. Image seluruh 32 GB juga lama (puluhan menit per hash), jadi untuk pengembangan lebih baik pakai image kecil dari opsi A.
2. **Penyimpanan eksternal** untuk backup `cases/`.

**C. Image publik dengan kunci jawaban.** Cari "DFTT" (Digital Forensics Tool Testing, Brian Carrier), "NIST CFReDS", dan "Digital Corpora". Di sana ada test image untuk file terhapus dan carving. Cek link-nya sendiri karena bisa berubah. Tanyakan juga ke dosen: format image demo (raw atau E01) dan filesystem-nya (FAT, NTFS, atau ext4).

## Fase 2: Modul Protect (Hari 2–3). Bangun dulu karena semua bergantung padanya

**Tugasnya:**
1. Hash file dengan satu kali baca: MD5, SHA-1, SHA-256 sekaligus. SHA-256 untuk integritas, sedangkan MD5/SHA-1 dipakai D untuk mencocokkan NSRL (cek kolom hash di versi RDS yang dipakai D).
2. Catat semua kejadian ke `custody.jsonl` (append-only), dengan rantai hash antar-entri.

```python
# protect.py
import hashlib, json, os, socket, getpass
from datetime import datetime, timezone

def hash_file(path, chunk=1 << 20):
    md5, sha1, sha256 = hashlib.md5(), hashlib.sha1(), hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while b := f.read(chunk):
            md5.update(b); sha1.update(b); sha256.update(b); size += len(b)
    return {"md5": md5.hexdigest(), "sha1": sha1.hexdigest(),
            "sha256": sha256.hexdigest(), "size": size}

class CustodyLog:
    def __init__(self, path, case_id, actor=None):
        self.path, self.case_id = path, case_id
        self.actor = actor or getpass.getuser()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.prev = self._last_hash()

    def _last_hash(self):
        last = None
        if os.path.exists(self.path):
            with open(self.path, "rb") as f:
                for line in f:
                    if line.strip(): last = line.rstrip(b"\n")
        return hashlib.sha256(last).hexdigest() if last else "0" * 64

    def append(self, action, target, **extra):
        entry = {"ts_utc": datetime.now(timezone.utc).isoformat(),
                 "case_id": self.case_id, "actor": self.actor,
                 "host": socket.gethostname(), "action": action,
                 "target": str(target), **extra, "prev": self.prev}
        line = json.dumps(entry, sort_keys=True, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n"); f.flush(); os.fsync(f.fileno())
        self.prev = hashlib.sha256(line.encode("utf-8")).hexdigest()
        return entry

    def hash_and_log(self, path, action="hash", **extra):   # dipakai B, C, D
        h = hash_file(path)
        self.append(action, path, **h, **extra)
        return h
```

**Tambahan yang perlu dibuat:**
- `verify_chain(path)`: baca ulang tiap baris dan cek `prev`. Untuk bukti bahwa log tidak diubah.
- `export_hashes_csv(...)`: kolom `path, size, md5, sha1, sha256, source_method, source_inode, ts_utc`. Ini yang dipakai D di laporan.
- Opsional: `sudo chattr +a custody.jsonl` (hanya jalan di filesystem ext4).

**Output Fase 2:** `protect.py`, `custody.jsonl` contoh, dan unit test (ubah 1 byte lalu hash harus beda).

## Fase 3: Modul Collect (Hari 3–5)

**Alur satu kali jalan:**

1. **Intake:** salin atau letakkan image ke `cases/<id>/evidence/`, lalu `chmod 444`. Kalau dosen memberi hash, **bandingkan** dengan hash hitunganmu, dan catat hasilnya.
2. **Hash awal** (`hash_and_log(action="evidence_intake")`).
3. **Buka read-only** dengan pytsk3. Tidak perlu `mount`. `Img_Info` sudah read-only.
4. **Deteksi struktur:** ada tabel partisi atau filesystem langsung di offset 0? Banyak test image dan flashdisk tidak punya tabel partisi, jadi wajib ada fallback.
5. **Tulis `manifest.json`:** path image, hash, daftar partisi (offset sektor dan byte, tipe filesystem, ukuran blok).
6. **Hash akhir** setelah pipeline selesai, lalu bandingkan dengan hash awal. Cetak `INTEGRITY OK` atau `INTEGRITY FAIL`. Ini inti dari 30 poin *Procedure Compliance*.

```python
# collect.py
import pytsk3

def fs_name(ftype):
    for n in ("NTFS","FAT12","FAT16","FAT32","EXFAT","EXT2","EXT3","EXT4","HFS"):
        if ftype == getattr(pytsk3, "TSK_FS_TYPE_" + n, None):
            return n
    return f"unknown({ftype})"

class EvidenceContext:
    def __init__(self, image_path):
        self.image_path = image_path
        self.img = pytsk3.Img_Info(image_path)
        self.partitions = self._find_partitions()

    def _find_partitions(self):
        parts = []
        try:
            vol = pytsk3.Volume_Info(self.img)
            bs = vol.info.block_size
            for p in vol:
                if p.flags != pytsk3.TSK_VS_PART_FLAG_ALLOC:
                    continue
                parts.append({"index": p.addr, "desc": p.desc.decode(errors="replace"),
                              "start_sector": p.start, "offset_bytes": p.start * bs})
        except IOError:   # tidak ada tabel partisi
            parts.append({"index": 0, "desc": "no partition table",
                          "start_sector": 0, "offset_bytes": 0})
        for part in parts:
            try:
                fs = pytsk3.FS_Info(self.img, offset=part["offset_bytes"])
                part["fstype"] = fs_name(fs.info.ftype)
                part["block_size"] = fs.info.block_size
            except IOError:
                part["fstype"] = None   # bukan filesystem yang dikenali
        return parts

    def open_fs(self, part):
        return pytsk3.FS_Info(self.img, offset=part["offset_bytes"])
```

**Cara memverifikasi hasilmu:** bandingkan dengan perintah Sleuth Kit.

```bash
mmls image.dd                 # tabel partisi dan offset sektor
fsstat -o <sektor> image.dd   # tipe filesystem
fls -r -o <sektor> image.dd   # daftar file
```

Catatan: pytsk3 memakai offset dalam **byte**, sedangkan perintah CLI (`fls -o`) memakai **sektor**. B dan C akan sering salah di sini, jadi simpan keduanya di manifest.

Kalau perlu mount manual untuk mengecek, pakai `losetup -r` atau `mount -o ro,loop,noload` (`noload` mencegah replay journal ext3/4 yang bisa mengubah image).

**Fitur tambahan (opsional, nilai plus):**
- Subcommand `acquire` (dd dari device + verifikasi hash).
- Dukungan E01 lewat `libewf`/`ewfmount`.

**Output Fase 3:** `collect.py`, `manifest.json`, `INTEGRITY OK/FAIL`, dan unit test untuk tiga image uji (FAT, NTFS, ext4, plus satu tanpa partisi).

## Fase 4: Kerangka runner (Hari 4)

Buat `run_all.py` sebagai kerangka supaya semua modul tahu urutannya:

```
1. Collect  : intake + hash awal + buka image + manifest
2. Extract  : B (timeline, browser, recent files)
3. Detect   : C (fls/icat + carving)
4. Protect  : hash semua file pulihan + export hashes.csv
5. Protect  : hash akhir + bandingkan dengan hash awal
6. Report   : D (NSRL + PDF)
```

Panggilan modul B, C, D cukup berupa *stub* dulu. D yang menyempurnakannya nanti.

## Fase 5: Handoff

Targetnya **Hari 4–5** untuk versi 1. Hari 2 pun kamu bisa kasih `manifest.json` contoh dan `custody.jsonl` palsu supaya mereka mulai tanpa menunggu.

**Ke B (Extract):**
- Yang dikasih: `EvidenceContext`, `manifest.json`, dan `CustodyLog`.
- B mengerjakan: timeline (fls/mactime), riwayat browser, recent files, semua dalam UTC.
- Aturan untuk B: `hash_and_log` setiap file output (`timeline.csv` dll.).

**Ke C (Detect):**
- Yang dikasih: `EvidenceContext`, plus offset sektor dan byte per partisi.
- C mengerjakan: recovery lewat fls -d dan icat, carving PhotoRec di unallocated space.
- Output C: `out/recovered/` plus pemanggilan `hash_and_log(file, source_method=..., source_inode=...)` per file. Ini yang mengisi `hashes.csv`.

**Ke D (Report):**
- Yang dikasih: `custody.jsonl`, `hashes.csv`, `manifest.json`, `verify_chain()`, dan hasil `INTEGRITY OK/FAIL`.
- D menyatukan semuanya di `run_all.py` dan laporan, ditambah filter NSRL.
- Hash MD5/SHA-1/SHA-256 sudah tersedia di `hashes.csv`, jadi D tidak perlu menghitung ulang.

## Jadwal untukmu

| Hari | Kerjaan |
|---|---|
| 1 | Setup server + SSH, repo, kontrak antar modul |
| 2 | `protect.py` + data uji (image buatan, kunci jawaban); kasih sampel ke B, C, D |
| 3–4 | `collect.py`, manifest, kerangka `run_all.py` |
| 5 | Handoff v1 ke B, C, D |
| 6–7 | Bantu integrasi, edge case (tanpa partisi, ext4, image rusak), E01 kalau sempat |
| 8 | Uji buta: teman bikin image baru yang belum pernah dilihat, jalankan dari nol |
| 9 | Kumpulkan bukti untuk laporan, latihan menjelaskan kode |
| 10 | Buffer |

## Untuk poin *Level of Understanding*

Siapkan jawaban untuk pertanyaan seperti ini:
- Kenapa hash sebelum dan sesudah? Apa itu *chain of custody*?
- Kenapa SHA-256, dan apa bedanya dengan MD5?
- Kenapa tidak boleh `mount` read-write, dan apa itu write blocker?
- Apa beda partisi dan filesystem, dan kenapa offset penting?
- Bagaimana `prev` hash membuat log sulit dimanipulasi?