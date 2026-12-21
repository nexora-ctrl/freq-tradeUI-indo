import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

CONFIG_PATH = os.environ.get("FT_CONFIG_PATH", "/app/config.json")
API_BASE = os.environ.get("FT_API_BASE", "http://freqtrade:8080/api/v1")
POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "6"))


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def http_json(url, method="GET", headers=None, data=None, timeout=15):
    body = None
    req_headers = dict(headers or {})
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


class TelegramNotifier:
    def __init__(self, token, chat_id):
        self.token = str(token).strip()
        self.chat_id = str(chat_id).strip()
        self.base = f"https://api.telegram.org/bot{self.token}"
        self.offset = None

    def send(self, text, target_chat_id=None):
        if not self.token or not (target_chat_id or self.chat_id):
            return
        payload = {
            "chat_id": str(target_chat_id or self.chat_id),
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        try:
            http_json(f"{self.base}/sendMessage", method="POST", data=payload, timeout=15)
        except Exception as e:
            print(f"[TELEGRAM ERROR] Gagal kirim pesan: {e}", flush=True)

    def get_updates(self):
        params = {"timeout": 1}
        if self.offset is not None:
            params["offset"] = self.offset
        qs = urllib.parse.urlencode(params)
        try:
            res = http_json(f"{self.base}/getUpdates?{qs}", timeout=10)
            updates = res.get("result", [])
            for upd in updates:
                self.offset = upd["update_id"] + 1
            return updates
        except Exception:
            return []


class FreqtradeClient:
    def __init__(self, base_url, username, password):
        self.base = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.token = None

    def login(self):
        auth = base64.b64encode(f"{self.username}:{self.password}".encode("utf-8")).decode("ascii")
        res = http_json(
            f"{self.base}/token/login",
            method="POST",
            headers={"Authorization": f"Basic {auth}"},
            timeout=10,
        )
        self.token = res.get("access_token")
        return bool(self.token)

    def get(self, path):
        if not self.token:
            self.login()
        headers = {"Authorization": f"Bearer {self.token}"}
        try:
            return http_json(f"{self.base}{path}", headers=headers, timeout=12)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                self.login()
                headers = {"Authorization": f"Bearer {self.token}"}
                return http_json(f"{self.base}{path}", headers=headers, timeout=12)
            raise


def fmt_num(val, dec=4):
    try:
        n = float(val)
        return f"{n:,.{dec}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    except Exception:
        return "-"


def fmt_state(state):
    mapping = {
        "running": "Berjalan",
        "stopped": "Berhenti",
        "paused": "Dijeda (tidak buka entry baru)",
        "reload_config": "Memuat ulang konfigurasi",
    }
    return mapping.get(str(state or "").lower(), str(state or "Tidak diketahui"))


def esc(text):
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def handle_command(cmd, ft, tg, stake_currency):
    cmd = cmd.split("@")[0].strip().lower()
    if cmd in ("/start", "/help", "/bantuan"):
        tg.send(
            "<b>Bot Freqtrade (Bahasa Indonesia)</b>\n\n"
            "Perintah yang tersedia:\n"
            "• /status — Posisi transaksi yang sedang aktif\n"
            "• /profit — Ringkasan total profit &amp; win rate\n"
            "• /saldo — Cek total &amp; saldo tersedia\n"
            "• /harian — Laporan profit 7 hari terakhir\n"
            "• /bantuan — Tampilkan pesan ini"
        )
    elif cmd == "/status":
        trades = ft.get("/status")
        if not trades:
            tg.send("ℹ️ Saat ini <b>belum ada posisi aktif</b>.")
            return
        lines = [f"<b>📊 Posisi Aktif ({len(trades)})</b>"]
        for t in trades:
            arah = "SHORT" if t.get("is_short") else "LONG"
            p_abs = float(t.get("profit_abs") or 0)
            p_pct = float(t.get("profit_ratio") or 0) * 100
            icon = "🟢" if p_abs >= 0 else "🔴"
            lines.append(
                f"\n{icon} <b>#{t.get('trade_id')} {esc(t.get('pair'))}</b> ({arah})\n"
                f"Modal: {fmt_num(t.get('stake_amount'), 2)} {stake_currency}\n"
                f"Masuk: {fmt_num(t.get('open_rate'), 6)} → Kini: {fmt_num(t.get('current_rate'), 6)}\n"
                f"Profit: <b>{'+' if p_abs >= 0 else ''}{fmt_num(p_abs, 2)} {stake_currency} ({'+' if p_pct >= 0 else ''}{p_pct:.2f}%)</b>"
            )
        tg.send("\n".join(lines))
    elif cmd == "/profit":
        p = ft.get("/profit")
        p_abs = float(p.get("profit_closed_coin") or 0)
        p_pct = float(p.get("profit_closed_percent") or 0)
        wins = int(p.get("winning_trades") or 0)
        losses = int(p.get("losing_trades") or 0)
        total = wins + losses
        wr = (wins / total * 100) if total > 0 else 0.0
        icon = "🟢" if p_abs >= 0 else "🔴"
        tg.send(
            f"<b>{icon} Ringkasan Profit</b>\n\n"
            f"Profit Tertutup: <b>{'+' if p_abs >= 0 else ''}{fmt_num(p_abs, 2)} {stake_currency}</b>\n"
            f"Rata-rata: <b>{'+' if p_pct >= 0 else ''}{p_pct:.2f}%</b>\n"
            f"Menang / Kalah: <b>{wins} / {losses}</b> (Win Rate: <b>{wr:.1f}%</b>)\n"
            f"Total Semua Trade: {p.get('trade_count', 0)}"
        )
    elif cmd in ("/saldo", "/balance"):
        b = ft.get("/balance")
        total = float(b.get("total") or 0)
        avail = 0.0
        for c in b.get("currencies", []):
            if c.get("currency") == stake_currency:
                avail = float(c.get("free") or 0)
                break
        tg.send(
            f"<b>💰 Saldo Akun</b>\n\n"
            f"Total Saldo: <b>{fmt_num(total, 2)} {stake_currency}</b>\n"
            f"Saldo Tersedia: <b>{fmt_num(avail, 2)} {stake_currency}</b>"
        )
    elif cmd in ("/harian", "/daily"):
        d = ft.get("/daily?timescale=7")
        rows = d.get("data", [])
        if not rows:
            tg.send("ℹ️ Belum ada data laporan harian.")
            return
        lines = ["<b>📅 Laporan Profit 7 Hari Terakhir</b>"]
        for r in reversed(rows):
            p = float(r.get("abs_profit") or 0)
            icon = "🟢" if p >= 0 else "🔴"
            lines.append(f"{icon} {r.get('date')}: <b>{'+' if p >= 0 else ''}{fmt_num(p, 2)} {stake_currency}</b> ({r.get('trade_count', 0)} trade)")
        tg.send("\n".join(lines))


def main():
    print("[NOTIFIER] Memulai Telegram Notifier Bahasa Indonesia...", flush=True)
    cfg = load_config()
    tg_cfg = cfg.get("telegram", {})
    api_cfg = cfg.get("api_server", {})

    token = tg_cfg.get("token", "").strip()
    chat_id = str(tg_cfg.get("chat_id", "")).strip()
    if not token or not chat_id:
        print("[NOTIFIER] Token atau chat_id Telegram kosong di config.json. Menunggu...", flush=True)
        while True:
            time.sleep(30)

    tg = TelegramNotifier(token, chat_id)
    ft = FreqtradeClient(
        API_BASE,
        api_cfg.get("username", ""),
        api_cfg.get("password", ""),
    )

    # Tunggu sampai API Freqtrade siap
    stake_currency = cfg.get("stake_currency", "USDT")
    initialized = False
    while not initialized:
        try:
            show_cfg = ft.get("/show_config")
            stake_currency = show_cfg.get("stake_currency", stake_currency)
            mode = "SIMULASI (Dry Run)" if show_cfg.get("dry_run") else "UANG ASLI (Live)"
            ex = str(show_cfg.get("exchange", "-")).upper()
            tg.send(
                "<b>✅ Notifikasi Bahasa Indonesia Aktif</b>\n\n"
                f"Mode: <b>{esc(mode)}</b>\n"
                f"Exchange: <b>{esc(ex)}</b>\n"
                f"Status bot: <b>{esc(fmt_state(show_cfg.get('state')))}</b>\n\n"
                "Kirim /bantuan untuk melihat daftar perintah."
            )
            initialized = True
        except Exception as e:
            print(f"[NOTIFIER] Menunggu API Freqtrade ({e})...", flush=True)
            time.sleep(5)

    last_state = None
    seen_open_ids = set()
    seen_closed_ids = set()
    seen_errors = set()
    sent_alerts = set()
    first_sync = True
    base_equity = float(cfg.get("dry_run_wallet") or 500.0)
    daily_loss_limit_pct = 2.0
    drawdown_warn_pct = 5.0
    drawdown_halt_pct = 8.0

    # Sinkronkan offset update Telegram agar tidak membalas pesan lama saat restart
    tg.get_updates()

    while True:
        try:
            # 1. Cek perubahan status bot
            show_cfg = ft.get("/show_config")
            cur_state = show_cfg.get("state")
            if last_state is not None and cur_state != last_state:
                tg.send(f"🔄 <b>Status Bot Berubah:</b> {esc(fmt_state(cur_state))}")
            last_state = cur_state

            # 2. Cek posisi terbuka baru
            open_trades = ft.get("/status")
            cur_open_ids = set()
            for t in open_trades:
                tid = t.get("trade_id")
                cur_open_ids.add(tid)
                if not first_sync and tid not in seen_open_ids:
                    arah = "SHORT" if t.get("is_short") else "LONG"
                    tg.send(
                        f"🚀 <b>Posisi Baru Dibuka</b>\n\n"
                        f"ID: <b>#{tid}</b>\n"
                        f"Koin: <b>{esc(t.get('pair'))}</b> ({arah})\n"
                        f"Modal: <b>{fmt_num(t.get('stake_amount'), 2)} {stake_currency}</b>\n"
                        f"Harga Masuk: <b>{fmt_num(t.get('open_rate'), 6)}</b>"
                    )
            seen_open_ids = cur_open_ids

            # 3. Cek transaksi tertutup baru
            closed_res = ft.get("/trades?limit=25")
            closed_list = closed_res.get("trades", [])
            for t in closed_list:
                tid = t.get("trade_id")
                if not first_sync and tid not in seen_closed_ids:
                    p_abs = float(t.get("profit_abs") or 0)
                    p_pct = float(t.get("profit_ratio") or 0) * 100
                    icon = "🟢 PROFIT" if p_abs >= 0 else "🔴 RUGI"
                    tg.send(
                        f"<b>{icon} — Posisi Ditutup</b>\n\n"
                        f"ID: <b>#{tid}</b> | Koin: <b>{esc(t.get('pair'))}</b>\n"
                        f"Masuk: {fmt_num(t.get('open_rate'), 6)} → Keluar: {fmt_num(t.get('close_rate'), 6)}\n"
                        f"Hasil: <b>{'+' if p_abs >= 0 else ''}{fmt_num(p_abs, 2)} {stake_currency} ({'+' if p_pct >= 0 else ''}{p_pct:.2f}%)</b>\n"
                        f"Alasan: {esc(t.get('exit_reason') or '-')}"
                    )
                seen_closed_ids.add(tid)

            # 4. Cek log ERROR / CRITICAL terbaru
            logs_res = ft.get("/logs?limit=20")
            for entry in logs_res.get("logs", []):
                if len(entry) >= 4 and entry[2] in ("ERROR", "CRITICAL"):
                    key = f"{entry[0]}|{entry[3]}"
                    if not first_sync and key not in seen_errors:
                        msg = str(entry[3])[:350]
                        tg.send(f"⚠️ <b>Error Bot ({esc(entry[2])})</b>\n<code>{esc(msg)}</code>")
                    seen_errors.add(key)

            # 4b. Cek peringatan Daily Loss (2%) & Drawdown (5% warning / 8% halt)
            try:
                all_trades_res = ft.get("/trades?limit=200")
                all_closed = all_trades_res.get("trades", [])
                today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                eq = base_equity
                peak = base_equity
                daily_pnl = 0.0
                for tr in sorted(all_closed, key=lambda x: x.get("close_date") or ""):
                    pnl = float(tr.get("profit_abs") or 0.0)
                    eq += pnl
                    if eq > peak:
                        peak = eq
                    if str(tr.get("close_date") or "").startswith(today_utc):
                        daily_pnl += pnl
                dd_pct = ((peak - eq) / peak * 100.0) if peak > 0 else 0.0
                daily_pct = (daily_pnl / base_equity * 100.0) if base_equity > 0 else 0.0

                alert_daily_key = f"daily_loss|{today_utc}"
                if daily_pct <= -daily_loss_limit_pct and alert_daily_key not in sent_alerts:
                    tg.send(
                        f"🛑 <b>BATAS RUGI HARIAN ({daily_loss_limit_pct:.0f}%) TERCAPAI</b>\n\n"
                        f"PnL hari ini: <b>{daily_pct:.2f}% ({fmt_num(daily_pnl, 2)} {stake_currency})</b>\n"
                        "AQUILA akan menolak entry baru sampai hari berikutnya (UTC)."
                    )
                    sent_alerts.add(alert_daily_key)

                alert_dd_halt_key = f"dd_halt|{today_utc}"
                if dd_pct >= drawdown_halt_pct and alert_dd_halt_key not in sent_alerts:
                    tg.send(
                        f"🚨 <b>TRADING HALT — DRAWDOWN {dd_pct:.2f}%</b>\n\n"
                        f"Equity saat ini: <b>{fmt_num(eq, 2)} {stake_currency}</b> (Peak: {fmt_num(peak, 2)})\n"
                        f"Batas halt {drawdown_halt_pct:.0f}% tercapai. Entry baru dihentikan."
                    )
                    sent_alerts.add(alert_dd_halt_key)
                elif dd_pct >= drawdown_warn_pct and f"dd_warn|{today_utc}" not in sent_alerts:
                    tg.send(
                        f"⚠️ <b>PERINGATAN DRAWDOWN {dd_pct:.2f}%</b>\n\n"
                        f"Equity saat ini: <b>{fmt_num(eq, 2)} {stake_currency}</b> (Peak: {fmt_num(peak, 2)})\n"
                        f"Mendekati batas trading halt ({drawdown_halt_pct:.0f}%)."
                    )
                    sent_alerts.add(f"dd_warn|{today_utc}")
            except Exception as alert_err:
                print(f"[NOTIFIER ALERT CHECK ERROR] {alert_err}", flush=True)

            # Batasi memori cache error
            if len(seen_errors) > 200:
                seen_errors = set(list(seen_errors)[-100:])

            first_sync = False

            # 5. Proses perintah masuk dari Telegram (hanya pemilik chat_id)
            for upd in tg.get_updates():
                msg = upd.get("message") or {}
                sender_id = str((msg.get("chat") or {}).get("id", ""))
                text = (msg.get("text") or "").strip()
                if sender_id == chat_id and text.startswith("/"):
                    try:
                        handle_command(text, ft, tg, stake_currency)
                    except Exception as cmd_err:
                        tg.send(f"⚠️ Gagal menjalankan perintah: <code>{esc(cmd_err)}</code>")

        except Exception as e:
            print(f"[NOTIFIER LOOP ERROR] {e}", flush=True)

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
