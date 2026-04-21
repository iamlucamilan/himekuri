"""
main.py — runs on the Inky Frame 4.0" (Pico W)

Two modes of operation, chosen via the MODE constant below:

  MODE = "sd"    — read /sd/himekuri/YYYY-MM-DD.png from the SD card.
                   Default. Simplest setup — no network required.

  MODE = "http"  — fetch today's PNG over Wi-Fi from GitHub Pages,
                   stream it to flash, then decode from file.
                   No SD card needed.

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

Memory note
-----------
The 640×400 framebuffer alone is 104 KB, and the Pico W has only
264 KB SRAM. TLS handshake to GitHub Pages needs ~40 KB of scratch
that won't fit if we allocate PicoGraphics first. So in HTTP mode we
fetch + save to flash BEFORE instantiating PicoGraphics/pngdec.
"""

import inky_frame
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

# Scratch path on Pico flash for the fetched PNG.
TMP_PATH = "/today.png"


def today_iso():
    t = time.localtime()
    return "{:04d}-{:02d}-{:02d}".format(t[0], t[1], t[2])


def _base_url():
    try:
        from WIFI_CONFIG import BASE_URL
        return BASE_URL
    except ImportError:
        return DEFAULT_BASE_URL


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


def fetch_to_flash(date, wlan):
    """MODE == 'http'. Returns (ok, err_msg). Leaves PNG at TMP_PATH on success."""
    if wlan is None:
        return False, "No Wi-Fi — check WIFI_CONFIG.py"
    import urequests
    gc.collect()
    url = "{}/{}.png".format(_base_url(), date)
    try:
        r = urequests.get(url)
        if r.status_code != 200:
            status = r.status_code
            r.close()
            return False, "HTTP {} for\n{}".format(status, date)
        # Stream to flash in small chunks — never materialise the whole body.
        with open(TMP_PATH, "wb") as f:
            while True:
                chunk = r.raw.read(512)
                if not chunk:
                    break
                f.write(chunk)
        r.close()
        return True, None
    except Exception as e:
        return False, "net err: " + repr(e)[:64]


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
    date = today_iso()
    http_err = None
    wlan = None

    if MODE == "sd":
        try:
            inky_frame.sd_card.on()
        except Exception:
            pass

    if MODE == "http" or NTP_SYNC:
        wlan = _wifi_up()
        if NTP_SYNC:
            try_ntp(wlan)
            date = today_iso()  # re-read after potential NTP jump

    if MODE == "http":
        ok, err = fetch_to_flash(date, wlan)
        if not ok:
            http_err = err
        # Free Wi-Fi and urequests/TLS state before allocating the framebuffer.
        if wlan is not None:
            try:
                wlan.active(False)
            except Exception:
                pass
        wlan = None
        gc.collect()

    # NOW allocate graphics. Framebuffer + pngdec state together eat ~150 KB,
    # so we delay this until after any network I/O has freed its scratch.
    from picographics import PicoGraphics, DISPLAY_INKY_FRAME_4
    import pngdec
    graphics = PicoGraphics(display=DISPLAY_INKY_FRAME_4)
    WIDTH, HEIGHT = graphics.get_bounds()
    png = pngdec.PNG(graphics)

    def fallback(msg):
        graphics.set_pen(1)
        graphics.clear()
        graphics.set_pen(0)
        graphics.set_font("bitmap8")
        graphics.text("HIMEKURI", 20, 20, scale=4)
        graphics.text(msg, 20, 80, WIDTH - 40, scale=2)
        graphics.update()

    if MODE == "http":
        if http_err:
            fallback(http_err)
        else:
            try:
                png.open_file(TMP_PATH)
                png.decode(0, 0)
                graphics.update()
            except Exception as e:
                fallback("decode err: " + repr(e)[:64])
    else:  # SD mode
        path = "/sd/himekuri/{}.png".format(date)
        try:
            os.stat(path)
            png.open_file(path)
            png.decode(0, 0)
            graphics.update()
        except OSError:
            fallback("Missing {}\nRe-sync SD card.".format(date))

    sleep_until_tomorrow()


main()
