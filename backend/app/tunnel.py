"""Lokal ishlatish uchun avtomatik tunnel + bot nazoratchisi.

    python -m app.tunnel

Nima qiladi:
  1. cloudflared quick tunnel ochadi (frontend: http://[::1]:5173 → https://....trycloudflare.com)
  2. yangi manzilni .env dagi WEBAPP_URL ga yozadi (uvicorn --reload o'zi qayta yuklanadi)
  3. botni (app.bot_polling) ishga tushiradi va barcha chatlardagi menyu tugmalarini yangilaydi
  4. har 30 soniyada tunnelni tekshiradi; o'chib qolsa yoki internet uzilib qaytsa —
     yangi tunnel ochib, hammasini avtomatik qayta sozlaydi.
Bot ham shu skript ichida ishlaydi — alohida `app.bot_polling` ni ishga tushirmang.
"""

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
ENV = BACKEND / ".env"
LOCAL = os.environ.get("TUNNEL_TARGET", "http://[::1]:5173")
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
CHECK_EVERY = 30
MAX_FAILS = 3

log = logging.getLogger("laundry.tunnel")


def find_cloudflared() -> str:
    for c in (shutil.which("cloudflared"),
              r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
              r"C:\Program Files\cloudflared\cloudflared.exe"):
        if c and Path(c).exists():
            return c
    raise SystemExit("cloudflared topilmadi. O'rnating: winget install Cloudflare.cloudflared")


def set_env_url(url: str) -> None:
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    out, done = [], False
    for line in lines:
        if line.startswith("WEBAPP_URL="):
            out.append(f"WEBAPP_URL={url}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"WEBAPP_URL={url}")
    ENV.write_text("\n".join(out) + "\n", encoding="utf-8")
    (BACKEND / "app" / "config.py").touch()  # uvicorn --reload yangi .env ni o'qishi uchun


def start_tunnel(exe: str) -> tuple[subprocess.Popen, str]:
    proc = subprocess.Popen(
        [exe, "tunnel", "--no-autoupdate", "--url", LOCAL],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    found: list[str] = []
    ready = threading.Event()

    def reader() -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            if not found and (m := URL_RE.search(line)):
                found.append(m.group(0))
            if found and "Registered tunnel connection" in line:
                ready.set()
        ready.set()

    threading.Thread(target=reader, daemon=True).start()
    ready.wait(90)
    if not found or proc.poll() is not None:
        proc.kill()
        raise RuntimeError("tunnel manzili olinmadi")
    return proc, found[0]


def healthy(url: str) -> bool:
    try:
        return httpx.get(f"{url}/api/health", timeout=15).status_code == 200
    except httpx.HTTPError:
        return False


def start_bot() -> subprocess.Popen:
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    return subprocess.Popen([sys.executable, "-m", "app.bot_polling"], cwd=BACKEND, env=env)


def refresh_buttons() -> None:
    from . import config, telegram
    config.get_settings.cache_clear()
    try:
        n = telegram.refresh_all_menu_buttons()
        log.info("Menyu tugmalari yangilandi: %d ta chat", n)
    except Exception as e:  # noqa: BLE001
        log.warning("Menyu tugmalarini yangilab bo'lmadi: %s", e)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    os.chdir(BACKEND)
    exe = find_cloudflared()
    tunnel: subprocess.Popen | None = None
    bot: subprocess.Popen | None = None
    try:
        while True:
            try:
                log.info("Tunnel ochilmoqda → %s", LOCAL)
                tunnel, url = start_tunnel(exe)
            except Exception as e:  # noqa: BLE001
                log.warning("Tunnel ochilmadi (%s) — 15 soniyadan keyin qayta", e)
                time.sleep(15)
                continue
            log.info("Tunnel: %s", url)
            set_env_url(url)
            for _ in range(20):  # DNS tarqalishi va backend qayta yuklanishini kutamiz
                if healthy(url):
                    break
                time.sleep(3)
            if bot and bot.poll() is None:
                bot.terminate()
                bot.wait(10)
            bot = start_bot()
            time.sleep(3)
            refresh_buttons()
            log.info("✅ Tayyor. Telegram'da /start yuboring.")

            fails = 0
            while fails < MAX_FAILS:
                time.sleep(CHECK_EVERY)
                if bot.poll() is not None:
                    log.warning("Bot to'xtab qoldi — qayta ishga tushiramiz")
                    bot = start_bot()
                if tunnel.poll() is not None:
                    log.warning("cloudflared to'xtab qoldi")
                    break
                fails = 0 if healthy(url) else fails + 1
                if fails:
                    log.warning("Tunnel javob bermadi (%d/%d)", fails, MAX_FAILS)
            log.warning("Tunnel ishlamayapti — yangisini ochamiz")
            tunnel.kill()
    except KeyboardInterrupt:
        log.info("To'xtatildi")
    finally:
        for p in (tunnel, bot):
            if p and p.poll() is None:
                p.kill()


if __name__ == "__main__":
    main()
