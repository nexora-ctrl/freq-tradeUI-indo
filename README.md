# Freqtrade Docker Portable + Dashboard & Telegram Bahasa Indonesia

Setup **Freqtrade** berbasis **Docker** yang dirancang **100% portable** untuk Windows:
- Semua volume memakai **path relatif** (`./user_data:/freqtrade/user_data`), sehingga bebas ditaruh di drive/folder mana saja.
- **Aman untuk pengguna Laragon** — tidak menyentuh Python/PHP/MySQL Laragon, dan memakai port default **`8085`** (FreqUI asli) serta **`8086`** (Dashboard Bahasa Indonesia) agar tidak bentrok dengan port `8080`.
- Dilengkapi **Dashboard Web Bahasa Indonesia (Font Sora)**, **Grafik Candlestick interaktif + indikator**, dan **Notifikasi Telegram Bahasa Indonesia**.

---

## Memulai di Komputer Baru

Ada 2 cara sesuai kebutuhan Anda:

### Cara A — Clone Baru dari GitHub
1. Pastikan **Git** terinstal di PC baru, lalu jalankan:
   ```powershell
   git clone https://github.com/nexora-ctrl/freq-tradeUI-indo.git
   cd freq-tradeUI-indo
   ```
   *(Atau klik **Code → Download ZIP** di GitHub lalu ekstrak ke folder bebas, misalnya `D:\Apps\FreqTrade`.)*
2. **Klik kanan** `01. Install WSL2 dan Docker (Run as Admin).bat` → pilih **Run as administrator**.
   - Script otomatis mengecek WSL 2 & Docker Desktop. Jika sudah terinstal akan **dilewati**, jika belum akan diinstal otomatis.
   - Jika diminta restart, **restart PC**, lalu buka aplikasi **Docker Desktop** sampai status di pojok kiri bawah hijau (**Engine running**).
3. Double-click **`02. Setup Awal Freqtrade.bat`**.
   - Mengunduh image Freqtrade, membuat folder `user_data/`, dan memandu pembuatan `user_data/config.json`.
   - *(Alternatif manual: copy `user_data/config.example.json` menjadi `user_data/config.json`, lalu isi `telegram` dan `api_server` sesuai keinginan.)*
   - **Tips:** Untuk belajar, pilih **`dry_run = Yes`** (mode simulasi tanpa uang asli).
4. Double-click **`03. Jalankan Bot (Start).bat`** — bot Freqtrade, Dashboard Indonesia, dan Notifier Telegram Indonesia langsung berjalan bersama di background.

### Cara B — Copy Seluruh Folder dari PC Lama (Bawa Semua Data)
1. Di PC lama, jalankan **`05. Hentikan Bot (Stop).bat`** terlebih dahulu agar database `user_data/tradesv3.sqlite` tidak terkunci.
2. Copy seluruh folder project ke PC baru (lokasi bebas, misalnya lewat flashdisk/external drive).
3. Di PC baru:
   - Jalankan **`01. Install WSL2 dan Docker (Run as Admin).bat`** (otomatis dilewati jika Docker & WSL 2 sudah ada).
   - Buka **Docker Desktop** sampai statusnya **Engine running**.
   - Langsung double-click **`03. Jalankan Bot (Start).bat`** — semua `config.json`, strategi, dan riwayat trade Anda langsung terpakai tanpa ubah path apa pun.

---

## Akses Web Dashboard

| Aplikasi | Alamat | Bahasa |
|---|---|---|
| **Dashboard Custom** | `http://localhost:8086` | Bahasa Indonesia (Font Sora) |
| **FreqUI Asli** | `http://localhost:8085` | Inggris |

Login menggunakan `username` & `password` yang ada di `user_data/config.json` (bagian `api_server`).

### Fitur Dashboard Bahasa Indonesia (`http://localhost:8086`)
- **Kontrol Bot:** Mulai, Jeda Entry Baru, Hentikan, dan Muat Ulang Config.
- **Ringkasan:** Saldo, Profit/Rugi tertutup, Win Rate, Posisi Aktif, dan indikator koneksi.
- **Grafik (Chart):** Candlestick interaktif, Bollinger Bands, TEMA, Volume, RSI (14), sinyal Beli/Jual, dan **garis harga Entry** posisi aktif.
- **Laporan & Statistik:** Grafik **Equity Curve**, profit harian (14 hari), dan performa per koin.
- **Riwayat Transaksi:** Pencarian koin, filter Menang/Kalah, dan **Export CSV**.
- **Koin & Locks:** Daftar whitelist, tombol **Kunci/Buka Kunci** koin, dan **Force Entry**.
- **Log Bot:** Filter level (`INFO` / `WARNING` / `ERROR`) dan pencarian kata kunci.

---

## Notifikasi & Perintah Telegram Bahasa Indonesia

Service `telegram-id` otomatis mengirim pesan ke Telegram Anda saat:
- Notifier aktif / status bot berubah (`Berjalan`, `Berhenti`, `Dijeda`)
- Posisi baru dibuka (LONG/SHORT, modal, harga masuk)
- Posisi ditutup (profit/rugi USDT & %, alasan keluar)
- Terjadi error kritis (`ERROR` / `CRITICAL`)

Perintah yang bisa dikirim ke bot Telegram Anda:
- `/bantuan` — Menampilkan daftar perintah
- `/status` — Melihat posisi aktif
- `/profit` — Ringkasan total profit & win rate
- `/saldo` — Total & saldo tersedia
- `/harian` — Laporan profit 7 hari terakhir

> **Catatan:** Pastikan `"telegram.enabled": false` di `user_data/config.json` agar notifikasi bahasa Inggris bawaan Freqtrade tidak terkirim dobel (token & `chat_id` tetap dibaca oleh service `telegram-id`).

---

## Urutan File `.bat`

| No | File | Fungsi |
|---|---|---|
| 01 | `01. Install WSL2 dan Docker (Run as Admin).bat` | Cek & instal WSL 2 + Docker Desktop (otomatis dilewati jika sudah ada) |
| 02 | `02. Setup Awal Freqtrade.bat` | Pull image, buat folder `user_data/`, dan buat `config.json` |
| 03 | `03. Jalankan Bot (Start).bat` | Menjalankan Freqtrade, Dashboard ID, dan Telegram Notifier |
| 04 | `04. Lihat Log Bot.bat` | Melihat log live (`Ctrl+C` hanya menutup log, bot tetap jalan) |
| 05 | `05. Hentikan Bot (Stop).bat` | Menghentikan semua container (wajib sebelum copy folder) |
| 06 | `06. Backup Data.bat` | Backup `config.json`, `tradesv3.sqlite`, `strategies/`, dan `.env` ke `backups\` |
| 07 | `07. Update Freqtrade.bat` | Update image Docker terbaru tanpa menghapus data `user_data/` |
| 08 | `08. Download Data & Backtest.bat` | Unduh data historis dan jalankan backtest strategi |

---

## Mengubah Port / Strategi
Copy `.env.example` menjadi `.env` (jika belum ada), lalu ubah sesuai kebutuhan:
```env
FT_IMAGE=freqtradeorg/freqtrade:stable
FT_CONTAINER_NAME=freqtrade
FT_PORT=8085
DASHBOARD_PORT=8086
FT_STRATEGY=SampleStrategy
```
Setelah diubah, jalankan `05. Hentikan Bot (Stop).bat` lalu `03. Jalankan Bot (Start).bat`.

---

## Troubleshooting Singkat
- **Binance gagal dimuat (`ExchangeNotAvailable` / Timeout):** Di sebagian jaringan ISP Indonesia, domain `api.binance.com` / `dapi.binance.com` diblokir. Gunakan **VPN / Cloudflare WARP**, atau ganti exchange di `user_data/config.json` ke exchange yang bisa diakses (misal `gate`).
- **Dashboard `localhost:8086` tidak bisa login:** Pastikan container `freqtrade` sudah selesai startup dan terhubung ke exchange (`04. Lihat Log Bot.bat`).
- **Docker tidak terdeteksi:** Pastikan aplikasi **Docker Desktop** sudah dibuka dan berstatus **Engine running**. Jika baru saja instal Docker, restart PC sekali.

---

## Catatan Keamanan
- File rahasia (`user_data/config.json`, `.env`, `tradesv3.sqlite`, `logs/`, `data/`, `backups/`) **sudah dikecualikan di `.gitignore`** agar tidak ikut ter-upload ke GitHub.
- Sebelum beralih ke uang asli (`dry_run: false`), **ganti password API default**, **revoke token Telegram** jika pernah dibagikan, dan jalankan **`06. Backup Data.bat`**.
- Port `8085` dan `8086` hanya dibuka ke `127.0.0.1` (localhost PC Anda saja).
