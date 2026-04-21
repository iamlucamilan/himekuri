"""
main.py — runs on the Inky Frame 4.0" (Pico W)

Two modes of operation, chosen via the MODE constant below:

  MODE = "sd"    — read /sd/himekuri/YYYY-MM-DD.png from the SD card.
                   Default. Simplest setup — no network required.

  MODE = "http"  — fetch today's PNG over Wi-Fi from GitHub Pages.
                   No SD card needed. Handy if your laptop can't write to
                   SD (corp policy, missing reader, etc.).

Setup
-----
1. Flash the Pimoroni Inky Frame 4.0 MicroPython build to the Pico W:
   https://github.com/pimoroni/pimoroni-pico-rp2xxx/releases
2. Copy this file to the Pico as main.py (Thonny is easiest).
3. For HTTP mode (or to enable NTP time-sync on boot), create a
   WIFI_CONFIG.py next to main.py. Start from WIFI_CONFIG.example.py.
4. For SD mode, insert an SD card containing /himekuri/YYYY-MM-DD.png
   files rendered by render_himekuri.py on a host machine.
5. Press reset — the Pico draws today, then deep-sleeps until 04:00.
"""

import inky_frame
from picographics import PicoGraphics, DISPLAY_INKY_FRAME_4
import pngdec
import machine
import time
import os
import gc

# ─── Config ────────────────────────────────────────────────────────
MODE = "sd"                                    # "sd" or "http"
WAKE_HOUR = 4
WAKE_MINUTE = 0
NTP_SYNC = True                                # Wi-Fi NTP on each wake

# Default URL when MODE = "http". Override in WIFI_CONFIG.py by setting
# BASE_URL = "https://<you>.github.io/<repo>/himekuri".
DEFAULT_BASE_URL = "https://iamlucamilan.github.io/himekuri/himekuri"

# ─── Graphics ──────────────────────────────────────────────────────
graphics = PicoGraphics(display=DISPLAY_INKY_FRAME_4)
WIDTH, HEIGHT = graphics.get_bounds()          # 640 x 400
png = pngdec.PNG(graphics)


def today_iso():
    t = time.localtime()
    return "{:04d}-{:02d}-{:02d}".format(t[0], t[1], t[2])


def fallback_screen(msg):
    """Drawn message shown when the image is missing or fetch fails."""
    graphics.set_pen(1)  # white
    graphics.clear()
    graphics.set_pen(0)  # black
    graphics.set_font("bitmap8")
    graphics.text("HIMEKURI", 20, 20, scale=4)
    graphics.text(msg, 20, 80, WIDTH - 40, scale=2)
    graphics.update()


def _wifi_up():
    """Bring Wi-Fi up. Returns the wlan object on success, None on failure."""
    try:
        import network
        from WIFI_CONFIG import SSID, PSK
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        if not wlan.isconnected():
            wlan.connect(SSID, PSK)
            for _ in range(40):
                if wlan.isconnected():
                    break
                time.sleep(0.5)
        return wlan if wlan.isconnected() else None
    except Exception as e:
        print("wifi failed:", e)
        return None


def try_ntp(wlan):
    if wlan is None:
        return
    try:
        import ntptime
        ntptime.settime()
    except Exception as e:
        print("ntp failed:", e)


def _base_url():
    try:
        from WIFI_CONFIG import BASE_URL
        return BASE_URL
    except ImportError:
        return DEFAULT_BASE_URL


def _show_sd(date):
    path = "/sd/himekuri/{}.png".format(date)
    try:
        os.stat(path)
    except OSError:
        fallback_screen("Missing {}\nRe-sync SD card.".format(date))
        return
    png.open_file(path)
    png.decode(0, 0)
    graphics.update()


def _show_http(date, wlan):
    if wlan is None:
        fallback_screen("No Wi-Fi — check WIFI_CONFIG.py")
        return
    import urequests
    gc.collect()
    url = "{}/{}.png".format(_base_url(), date)
    tmp = "/today.png"
    try:
        r = urequests.get(url)
        status = r.status_code
        if status != 200:
            fallback_screen("HTTP {} for\n{}".format(status, date))
            r.close()
            return
        # Stream to flash in small chunks. Loading r.content into RAM alongside
        # the 128 KB framebuffer + TLS state blows the Pico W heap (ENOMEM).
        with open(tmp, "wb") as f:
            while True:
                chunk = r.raw.read(512)
                if not chunk:
                    break
                f.write(chunk)
        r.close()
        gc.collect()
        png.open_file(tmp)
        png.decode(0, 0)
        graphics.update()
    except Exception as e:
        fallback_screen("net err: " + repr(e)[:64])


def display_today(wlan):
    date = today_iso()
    if MODE == "http":
        _show_http(date, wlan)
    else:
        _show_sd(date)


def sleep_until_tomorrow():
    now = time.localtime()
    if now[3] >= WAKE_HOUR:
        ts = time.mktime((now[0], now[1], now[2]+1, WAKE_HOUR, WAKE_MINUTE, 0, 0, 0))
    else:
        ts = time.mktime((now[0], now[1], now[2],   WAKE_HOUR, WAKE_MINUTE, 0, 0, 0))
    seconds = max(60, ts - time.mktime(now))
    print("sleeping for", seconds, "s")
    inky_frame.sleep_for(seconds // 60)


def main():
    if MODE == "sd":
        try:
            inky_frame.sd_card.on()
        except Exception:
            pass
    wlan = None
    if MODE == "http" or NTP_SYNC:
        wlan = _wifi_up()
        if NTP_SYNC:
            try_ntp(wlan)
    display_today(wlan)
    if wlan is not None:
        try:
            wlan.active(False)
        except Exception:
            pass
    sleep_until_tomorrow()


main()
