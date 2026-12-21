# Freqtrade Docker (Portable Setup)

Project ini sudah disiapkan agar **100% portable** di Windows:
- Semua volume memakai **path relatif** (`./user_data:/freqtrade/user_data`).
- Tidak bergantung pada Python Laragon (`C:\laragon\bin\python`).
- Port default diatur ke **`8085`** (FreqUI asli) dan **`8086`** (Dashboard Bahasa Indonesia) supaya tidak bentrok dengan port `8080` milik Laragon.

## Akses Web Dashboard
- **Dashboard Bahasa Indonesia (Font Sora):** `http://localhost:8086`
  - Status koneksi, kontrol bot (Mulai/Jeda/Hentikan/Reload), ringkasan saldo & profit.
  - Grafik candlestick interaktif + indikator (BB, TEMA, Volume, RSI, Sinyal) + garis harga Entry.
  - Laporan profit harian (14 hari), performa per koin, dan grafik Equity Curve.
  - Filter & pencarian riwayat transaksi + **Export CSV**.
  - Pengelolaan **Kunci Koin (Locks)** dan **Force Entry / Force Exit**.
  - Filter & pencarian Log Bot + banner pengingat keamanan.
- **FreqUI Asli (English):** `http://localhost:8085`
Login menggunakan Username & Password API dari `user_data/config.json`.

## Urutan File yang Dijalankan
Jalankan berurutan dari atas ke bawah:

1. **`01. Install WSL2 dan Docker (Run as Admin).bat`** — Otomatis cek & instal WSL 2 + Docker Desktop jika belum ada.
2. **`02. Setup Awal Freqtrade.bat`** — Mengunduh image Freqtrade, membuat folder `user_data/`, dan membuat `config.json`.
3. **`03. Jalankan Bot (Start).bat`** — Menjalankan bot Freqtrade dan Dashboard Indonesia di background.
4. **`04. Lihat Log Bot.bat`** — Melihat log bot secara live (`Ctrl+C` untuk keluar).
5. **`05. Hentikan Bot (Stop).bat`** — Menghentikan bot & dashboard (jalankan ini dulu sebelum copy folder ke PC lain).
6. **`06. Backup Data.bat`** — Backup otomatis `config.json`, `tradesv3.sqlite`, `strategies/`, dan `.env` ke folder `backups\`.
7. **`07. Update Freqtrade.bat`** — Memperbarui image Docker ke versi terbaru tanpa menghapus data Anda.
8. **`08. Download Data & Backtest.bat`** — Unduh data historis dan uji strategi sebelum live.

## Cara Copy / Pindahkan ke PC Lain
1. Di PC lama, jalankan **`05. Hentikan Bot (Stop).bat`** agar database `tradesv3.sqlite` tidak terkunci.
2. Copy seluruh folder ini ke PC baru (lokasi bebas).
3. Di PC baru:
   - Jika belum ada Docker: jalankan **`01. Install WSL2 dan Docker (Run as Admin).bat`**, restart PC, lalu buka Docker Desktop.
   - Setelah Docker Desktop berstatus *Engine running*, langsung double-click **`03. Jalankan Bot (Start).bat`**.

## Catatan Keamanan
- Jangan bagikan `user_data/config.json` jika sudah berisi API key exchange atau token Telegram asli.
- Sebelum beralih ke uang asli (`dry_run: false`), ganti password API default, revoke token Telegram jika pernah dibagikan, dan jalankan **`06. Backup Data.bat`**.
- Port API default hanya dibuka ke `127.0.0.1` (localhost PC Anda saja).
