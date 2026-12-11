# Job Orang B — Extract (`disktriage/extract.py`)

Peran B adalah modul **3. Extract / Timeline builder** pada diagram: membaca filesystem dari `EvidenceContext` (read-only), lalu menghasilkan timeline aktivitas, riwayat browser, dan daftar recent files. Output utama `timeline.csv` dipakai D (Report).

## Kontrak

```python
run_extract(ctx, custody, out_dir, work_dir, manifest=None) -> dict
# return: {"status", "timeline_csv", "browser_history_csv", "recent_files_csv", "artifacts", "counts"}
```

## Alur kerja

| Tahap | Cara | Output |
|---|---|---|
| Bodyfile | `fls -r -m / -z UTC -o <start_sector>` per partisi (fallback: walker `pytsk3` bila `fls` tidak ada) | `work/bodyfile.txt` |
| mactime | `mactime -b bodyfile -d -y -z UTC` (output mentah TSK) | `out/timeline_mactime.csv` |
| Artefak | Telusuri FS via pytsk3 (termasuk entri terhapus), salin `History` (Chrome/Edge/Brave), `places.sqlite` (Firefox), `History.db` (Safari), `*.lnk` di folder `Recent`, `recently-used.xbel` + file `-wal/-journal` | `out/artifacts/` |
| Browser | Query SQLite pada **salinan kerja** (bukan salinan bukti): visits, downloads | `out/browser_history.csv` |
| Recent files | Parser LNK (MS-SHLLINK), parser XBEL, + 50 file terbaru dari metadata FS | `out/recent_files.csv` |
| Super-timeline | Gabungan event MACB filesystem + browser + recent, urut waktu | `out/timeline.csv` |

## Kolom `timeline.csv` (untuk D)

`timestamp_utc, macb, source, partition, inode, path, deleted, size, mode, description`

- `source`: `filesystem`, `browser:Chrome`, `browser:Firefox`, `windows_lnk`, `xbel_visited`, dst.
- `macb`: gaya mactime, mis. `m.cb` = modified, changed, born pada detik yang sama.
- `deleted=True` untuk entri yang namanya sudah terhapus (ditandai `(deleted)` oleh fls).

## Aturan yang dipatuhi

1. Evidence hanya dibaca (pytsk3 / `fls`); test memverifikasi byte image tidak berubah.
2. Semua waktu UTC ISO-8601 (`TZ=UTC`, `-z UTC`, konversi epoch WebKit/PRTime/Cocoa/FILETIME).
3. Semua output + setiap salinan artefak lewat `custody.hash_and_log(...)`; setiap perintah CLI dicatat sebagai `extract_cmd`.
4. Offset: `start_sector` untuk `fls -o`, `offset_bytes` lewat `ctx.open_fs()`.

## Batasan yang diketahui

- FAT menyimpan waktu lokal tanpa zona; tool mengasumsikan UTC (`-z UTC`). Jika image berasal dari zona lain (mis. WIB), sebutkan di laporan.
- Jump Lists, Registry `RecentDocs`, dan cache browser belum diparse.
- Pada FAT, huruf pertama nama file terhapus diganti `_` (perilaku normal FAT, bukan bug).
