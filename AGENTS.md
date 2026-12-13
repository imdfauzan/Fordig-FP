---
description: "Persistent course context and Digital Forensics (ET234712) knowledge digest for Fordig-FP (Weeks 09–11, Week 15 Final Project Preparation & Topic 8: Disk Image Triage and Recovery)."
---

# Workspace Context — Digital Forensics (`ET234712`) Final Project

File ini otomatis dimuat pada setiap sesi chat baru di workspace `Fordig-FP` agar AI Agent langsung memahami konteks mata kuliah, materi perkuliahan yang sudah dipelajari (Week 09–11), dan spesifikasi Final Project.

## 1. Course & Project Identity
- **Mata Kuliah:** Digital Forensics (`ET234712`) — S1 Teknologi Informasi, FTEIC, Institut Teknologi Sepuluh Nopember (ITS), Semester Ganjil 2026/2027.
- **Dosen:** Dr. Ir. Henning Titi Ciptaningtyas, S.Kom, M.Kom. & Deka Julian Arrizki, S.Kom., M.Kom.
- **Final Project (Kelompok 4 — Topik 8, Full Project):** **Disk Image Triage and Recovery** (`disktriage/`).
  - **Alur 5 Modul:** `1. Collect` (buka disk image *read-only* via `pytsk3`) → `2. Protect` (hash MD5/SHA-1/SHA-256 & hash-chained `custody.jsonl`) → `3. Extract` (`fls`/`mactime` UTC timeline, browser history, `.lnk`/`.xbel` recent files) → `4. Detect` (recovery via `fls -d`/`icat` + carving via `PhotoRec` di *unallocated space*) → `5. Report` (filter *known-good* via **NSRL**, generate `report.pdf`).
  - **Aturan Kerja Repo:** Lihat `Final-Project-Brief.md` dan `README.md`. Bukti selalu *read-only*, semua waktu wajib **UTC**, dan setiap output wajib dicatat via `custody.hash_and_log(...)`.

---

## 2. Knowledge Base Index (Converted Course Materials)

Seluruh materi PDF di `Prompt_Pendukung/` telah dibaca (termasuk diagram/gambar visual) dan dikonversi ke Markdown terstruktur di `Prompt_Pendukung/markdown/`. **Baca file lengkapnya saat butuh kutipan slide, diagram, kode, atau sitasi referensi:**

| Materi | File Markdown (Baca untuk Detail Penuh) | PDF Sumber (Jangan Diubah) |
| :--- | :--- | :--- |
| **Ringkasan & Peta Lintas Materi** | `Prompt_Pendukung/markdown/README.md` | — |
| **Week 09 — Mobile Device Forensics** | `Prompt_Pendukung/markdown/week-09-mobile-device-forensics.md` | `Prompt_Pendukung/Week 09 Mobile Device Forensics.pdf` (38 slides) |
| **Week 10 — Hands-on Mobile Device Forensics** | `Prompt_Pendukung/markdown/week-10-hands-on-mobile-device-forensics.md` | `Prompt_Pendukung/Week 10 Hands-on Mobile Device Forensics.pdf` (15 slides) |
| **Week 11 — Network Forensics** | `Prompt_Pendukung/markdown/week-11-network-forensics.md` | `Prompt_Pendukung/Week 11 Network Forensics.pdf` (27 slides) |
| **Week 15 — Final Project Preparation** | `Prompt_Pendukung/markdown/week-15-final-project-preparation.md` | `Prompt_Pendukung/Week 15 Final Project Preparation.pdf` (32 slides) |

---

## 3. Core Course Knowledge Digest (Week 09–11)

### Week 09: Mobile Device Forensics (*From scene isolation to acquisition levels*)
- **Konteks & Jejak Data:** Ponsel menyimpan *call logs, GPS, SMS/chat/email, foto/video, banking/home keys*. Data Indonesia 2026 (DataReportal): 331 jt koneksi seluler (116% populasi), 230 jt pengguna internet (80,5%), 180 jt identitas media sosial (62,9%). Jejak seluler: `Phone (MS) -> BTS -> BSC -> MSC -> Carrier` (CDR/lokasi di carrier butuh *warrant/subpoena*).
- **Anatomi Hardware:** *Holds evidence*: **RAM** (key saat AFU), **NAND** (user data terenkripsi), **Modem** (IMEI/network settings), **SIM** (IMSI/ICCID/PIN/PUK). *Holds keys*: **Secure Enclave** (hardware key di SoC). *No user data*: Battery (*pull last*, menjaga RAM hidup), Camera, Display (*manual extraction*), Port (*logical path*).
- **Scene Handling (5 Langkah):** `1. Document` (foto layar/posisi/kabel/waktu) → `2. Check power` (Off: biarkan mati; On: cek baterai) → `3. Unplug & seize PC` (hentikan sync) → `4. Isolate signal` (Airplane mode / Faraday bag / paint can; hindari Power Off karena memicu BFU) → `5. Keep power` (charger/power bank). **Aturan emas:** *"If you touch it, log it: what you did, when, and why."* Jangan browsing HP sitaan.
- **BFU vs AFU:**
  - **BFU (Before First Unlock):** `KEY IN RAM: NO` — data terenkripsi penuh (bahkan *physical copy* tetap terenkripsi).
  - **AFU (After First Unlock):** `KEY IN RAM: YES` — layar terkunci tapi kunci ada di RAM sehingga sebagian besar data dapat diakses tool lab. **Satu reboot/baterai habis menghapus RAM dan mengembalikan ke BFU!**
  - **Batas Waktu iOS:** 10× salah passcode → auto erase (FBI vs Apple 2016); **1 jam** → USB Restricted Mode (iOS 11.4.1, charge only); **72 jam** idle → Inactivity Reboot AFU→BFU (iOS 18.1). Prioritaskan akuisisi perangkat AFU terlebih dahulu.
- **Logical vs Physical & NIST SP 800-101 Rev. 1 Pyramid:**
  - *Logical* hanya menyalin active files; **hanya *Physical* (bit-for-bit forensic imaging)** yang menyalin *deleted files* dan *free space* untuk recovery.
  - **NIST 5-Level Pyramid** (mulai dari bawah, naik hanya seperlunya): `1. Manual` → `2. Logical` → **[PHYSICAL]** `3. Hex dump & JTAG` → `4. Chip-off` (desolder NAND/eMMC BGA) → `5. Micro read` (SEM/electron microscope).
- **SIM, Tools, IoA & Kasus:** SIM reader antistatis (membaca SIM bisa mengubah status unread SMS → catat; 3× salah PIN kunci SIM, butuh PUK carrier). Tools: Cellebrite UFED, MSAB XRY, Magnet AXIOM (RAM agent, min. 50% baterai), MOBILedit (built-in write-blocker), Paraben E3:DS, **MVT Amnesty** (open-source, deteksi IOC Pegasus). **IoA:** wearables (kasus **Fitbit Dabate** mematahkan alibi), vehicle, smart home (*memori kecil, cepat tertimpa*). **Batas Hukum vs Teknis:** Berhenti pada batas yang lebih rendah (*warrant/legal* vs *encryption/technical*). **Pegasus (2021):** zero-click spyware NSO Group, dideteksi via artefak residual & IOC di MVT.

### Week 10: Hands-on Mobile Device Forensics (*Analyze the sample without exposing yourself*)
- **OPSEC & Workflow Malware APK:** Verifikasi hash evidence terhadap manifest → **Static Analysis dulu** (gratis, tidak menghubungi C2) → **Contain before you launch** → **Dynamic Analysis hanya di sandbox terisolasi** agar *beacon* tidak membocorkan identitas analis.
- **Konsep Kunci:** `C2` (server pengendali), `Beacon` (check-in otomatis saat launch), `IOC`, `Static` vs `Dynamic analysis`, `Sandbox` (disposable).
- **Contoh Kasus `undangan.apk`:** Dari dekompilasi `jadx` terlihat `RECEIVE_SMS`, `READ_CONTACTS`, `usesCleartextTraffic="true"`, receiver `.SmsLogReceiver`, hardcoded HTTP C2 menyamar Telegram (`/bot<token>/sendMessage`), menulis `device_id` ke `shared_prefs`, dan langsung mengirim POST beacon saat app dibuka.
- **6 IOC Utama:** Suspicious permissions (`static`), Cleartext allowed (`static`), Hardcoded server address (`static`), Hidden strings/secrets (`static`), Debug signature (`static`), Callback on launch (`dynamic`). Timbang secara menyeluruh, bukan satu indikator saja.
- **Tools:** `jadx` (Java/Kotlin), `apktool` (manifest/resources/smali), `adb` & `logcat`, `Android Emulator (AVD)`, `mitmproxy` / `FakeNet` (containment/inspeksi trafik), `MobSF` (combined).

### Week 11: Network Forensics (*From live capture to a packet timeline you can defend*)
- **Motivasi:** `#SaltTyphoon` (intrusi jaringan telekomunikasi global 2024–2025, CISA AA25-239A).
- **Live Acquisition (Nelson et al., 2019):** Digunakan saat sistem terkompromi tidak boleh dimatikan karena 2 alasan utama: **Full Disk Encryption (kunci di RAM)** dan **Memory-only malware**. Bukti yang hilang saat shutdown: RAM, running processes, network connections, logged-on users, open/deleted files, disk encryption keys.
  - **Matriks Repeatability vs Volatile Data:** *Dead acquisition* (High repeat, Volatile lost) | *VM pause & copy* (High repeat, Volatile captured) | *Careless response* (Low, Lost — reboot/AV) | *Live acquisition* (Low repeat, Volatile captured — catatan & hash jadi bukti).
  - **4 Langkah Live Acquisition:** 1. Bring your own trusted tools (USB), 2. Write down everything (what/why/time), 3. Copy RAM first (ke disk eksternal, bukan disk tersangka), 4. Hash every file.
  - **Order of Volatility (RFC 3227):** `1. Cache & RAM (processes, ARP, routes)` → `2. Temp & swap` → `3. Disk` → `4. Remote logs` → `5. Topology` → `6. Backups`.
  - **Linux `/proc` Live Artifacts:** `/proc/PID/cmdline`, `/proc/PID/environ`, `/proc/PID/fd` (termasuk file terhapus yg masih dibuka), `/proc/PID/net/tcp` (hex). Hilang begitu proses mati.
- **Network Evidence (4 Pilar):** Full PCAP (*most detail* — **what**), Flow records NetFlow/IPFIX RFC 7011 (*long memory* — **when**), Device logs Firewall/Proxy/DNS/DHCP/VPN (*context* — **who**), IDS alerts Snort/Suricata (*leads*). Ingat: `Log ≠ break-in`, dan *Defense in Depth* = People + Technology + Operations. Baseline hash (*clean install vs victim*) mendeteksi file yang diubah penyerang.
- **Filters & Tools:** `tcpdump`, Wireshark, Snort, Tcpslice/Argus, Splunk/Nagios, Honeypot. **Capture filter** (`host 10.0.0.5`) membuang paket permanen sebelum rekam; **Display filter** (`ip.addr == 10.0.0.5`) menjaga PCAP utuh (*"Capture wide, filter later"*). Starter filters: `dns`, `http.request`, `tcp.flags.syn == 1 && tcp.flags.ack == 0`, `tls.handshake.extensions_server_name` (SNI).
- **Pipeline PCAP → Timeline (5 Tahap):** `Capture (SPAN/TAP) → Secure (hash) → Filter → Reconstruct (Follow TCP stream) → Correlate (Firewall/IDS/NetFlow)`. **Wajib selaraskan zona waktu (UTC) sebelum merge.**
- **Case Study Arunika (Live VM + Sensor PCAP):** Akun vendor masuk (Sun 23.10) → proses persisten berjalan (23.40) → eksfiltrasi (Mon 01.00) → tim tiba saat server & proses masih hidup (07.30). 6 istilah kunci: *Jump host, Exfiltration, Interval & jitter, SNI, `SSLKEYLOGFILE`, Network namespace*. 4 petunjuk investigasi: *Locked traffic* (`SSLKEYLOGFILE` dari proses hidup), *Odd lookups* (DNS exfil), *Scattered pieces* (reassembly), *A steady rhythm* (beacon interval/jitter). Prinsip: *"Save what vanishes first, then work from the recording."*

### Week 15: Final Project Preparation (*One forensic tool per team, shown live in Week 16*)
- **Format & Jadwal 10 Hari:** 1 tool forensik 5 modul (`Collect → Protect → Extract → Detect → Report`). Day 1–2 pilih proyek & data latihan publik → Day 3–7 bangun modul masing-masing → Week 15 checkpoint → Day 8–10 integrasi, tes, & laporan → Week 16 Demo pada **unseen new evidence**.
- **Rubrik Penilaian (100 poin):** Program Execution & Procedure Compliance (**30** — jalan di new evidence, evidence unchanged & hashed), Accuracy (**20** — cocok dengan answer key), **Level of Understanding (20 — dinilai per individu saat menjelaskan kode modulnya!)**, Report (**15** — tiap temuan disertai bukti), Subjective Points (**15** — effort & teamwork). **Git history menunjukkan siapa pembuat tiap modul.**
- **Pembagian Kelompok 4 (Topik 8 — Full Project `★★★`):**
  - **Orang A (Imam):** Collect + Protect (`collect.py`, `protect.py`, `run_all.py`) — *sudah selesai*.
  - **Orang B (Ivan):** Extract (`extract.py`) — *sudah selesai*.
  - **Orang C (User / M. Hikari Reiziq):** **Detect** (`disktriage/detect.py` — recovery `fls -d` + `icat` [fallback `pytsk3`] & carving `PhotoRec` [fallback signature carver Python] ke `out/recovered/`, validasi keutuhan *read-only* tanpa ubah byte bukti ke `out/detect_summary.json`, register via `custody.hash_and_log(...)`) — *fokus pengerjaan user*.
  - **Orang D (Rafika):** Report (`report.py` — filter NSRL & `report.pdf`).

### Dokumen Perencanaan & Memori Proyek (`docs/`)
- `docs/PRD.md`: Spesifikasi kebutuhan, user stories, keputusan arsitektur, dan *out of scope* Modul Detect.
- `docs/MEMORY.md`: Catatan teknis perilaku hapus file (`FAT32` `_` prefix, `NTFS` `$MFT`, `ext4` zeroed block pointers → wajib carving!), aturan `start_sector` vs `offset_bytes`, sintaks `PhotoRec /cmd`, audit `extract.py`, dan setup Fedora (`scripts/setup_fedora.sh`).
- `docs/HISTORY.md`: Log perkembangan dan hasil benchmark akurasi (synthetic rekan + unseen hard + DFTT #11).

---

## 4. Instructions for Future AI Agents
1. Saat user meminta bantuan mengerjakan modul **Detect (`disktriage/detect.py`)**, membuat **PPT/PDF Final Project**, menjawab pertanyaan teori/demo, atau mengaitkan proyek `disktriage` dengan materi kuliah, gunakan ringkasan di atas dan baca file detail yang relevan di `Prompt_Pendukung/markdown/`.
2. Selalu ingat bahwa **Git history** dan **pemahaman kode per individu (20 poin)** dinilai langsung oleh dosen saat Demo Week 16 — selalu jelaskan kode secara jernih agar user benar-benar paham setiap baris modul Detect miliknya.
3. Jangan pernah memodifikasi file PDF asli di `Prompt_Pendukung/`.
