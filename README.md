# himekuri

A **Noton-style Japanese tear-off calendar** for the Pimoroni Inky Frame 4.0".

Each day the Pico W wakes up, draws a hand-designed 640×400 page — big
numeral, vertical kanji rail, rokuyō stamp, mini-month, moon phase, and
the seasonal *sekki* — then deep-sleeps until 04:00 tomorrow. Runs for
months on four AAAs.

![himekuri sample](docs/sample.png)

## Why two pieces

MicroPython on the Pico can't load TrueType fonts (no Noto Serif JP, no
Work Sans), so the typography is baked on a host laptop and the Pico
just paints the finished picture.

```
┌───────────────────┐  render  ┌──────────────────────┐        ┌───────────────┐
│ any laptop/host   ├────────► │   main / gh-pages    ├──────► │ Inky Frame    │
│ render_himekuri.py│          │   ─────────────────  │  SD or │   main.py     │
└───────────────────┘          │  code  +  365 PNGs   │  HTTP  │ pngdec.decode │
                               └──────────────────────┘        └───────────────┘
```

## Hardware

| Item | Why |
| --- | --- |
| [Pimoroni Inky Frame 4.0" (Pico W)](https://shop.pimoroni.com/products/inky-frame-4) | 640×400 seven-colour e-ink, Pico W built in, battery + RTC + SD slot |
| 4× AAA batteries (lithium last longest) | Power. Deep-sleep draws microamps. |
| microSD card, FAT32 (any size) | Only needed for SD mode. Skip if using HTTP mode. |

## Quickstart (host)

```sh
git clone https://github.com/iamlucamilan/himekuri
cd himekuri

python3 -m venv .venv && source .venv/bin/activate
pip install pillow

# One-time: pull the fonts Pillow uses (all SIL OFL 1.1).
bash scripts/fetch-fonts.sh

# Sanity check — render today.
python render_himekuri.py --today -o today.png
```

Open `today.png`. That's what the Pico will show.

### CLI reference

```sh
# Single day
python render_himekuri.py --date 2026-03-31 -o march-31.png

# Whole month of PNGs for an SD card
python render_himekuri.py --month 2026-03 --out-dir ./sd/himekuri

# A whole year — 365 indexed PNGs, ~4 MB total
python render_himekuri.py --year 2026 --out-dir ./sd/himekuri

# Force JPG output instead of the default indexed PNG
python render_himekuri.py --year 2026 --out-dir ./sd/himekuri --format jpg
```

## Putting images on the device — pick one

### Mode A — SD card (default)

1. On the host: `python render_himekuri.py --year 2026 --out-dir ./sd/himekuri`
2. Copy `./sd/himekuri/*.png` into `/himekuri/` on the SD card (FAT32).
3. Pop the card into the Inky Frame. `main.py` ships with `MODE = "sd"` — just reset.

### Mode B — fetch over Wi-Fi from GitHub Pages

Useful if your machine's USB/SD is locked down or you want to update the
calendar remotely.

1. Fork this repo. Enable **GitHub Pages** in *Settings → Pages → Source:
   `gh-pages` branch*.
2. On your host: `bash scripts/publish-renders.sh 2026`.
   This renders 365 PNGs and force-pushes them to the `gh-pages` branch.
   GitHub Pages serves them at
   `https://<you>.github.io/himekuri/himekuri/YYYY-MM-DD.png`.
3. Flip `MODE = "http"` in `main.py`, set your Wi-Fi creds in `WIFI_CONFIG.py`
   (copy from `WIFI_CONFIG.example.py` — it's gitignored), and copy both
   to the Pico.
4. Reset. The Pico joins Wi-Fi, fetches today's PNG, draws it, and sleeps.

## Inky Frame firmware setup

1. Flash the **Pimoroni Inky Frame 4.0" MicroPython build** from the
   [Pimoroni releases](https://github.com/pimoroni/pimoroni-pico-rp2xxx/releases)
   (`pimoroni-inky_frame_4_0-…-micropython.uf2`).
2. Copy `main.py` to the Pico's flash (Thonny works well).
3. (Optional, required for HTTP mode or NTP sync) copy `WIFI_CONFIG.py`
   with your credentials.
4. Reset. The Pico draws today and deep-sleeps until 04:00 local.

## Design guide

The page is composed of five regions:

- **① Top strip** — accent dot, `HIMEKURI · 日めくり`, ISO week + month + year.
- **② Left rail** — vertical kanji for the Japanese weekday (e.g. `火曜日` for Tuesday), first glyph in the day's accent colour, English abbreviation underneath.
- **③ Main area** — eyebrow (English weekday, month name, old lunar name, day-of-year), the hero numeral in Work Sans Black 290px, and the rokuyō (六曜) six-day lucky-cycle stamp.
- **④ Right sidebar** — mini-month grid with today highlighted, moon phase disc, sekki (節気) seasonal tag.
- **⑤ Bottom strip** — `TEAR HERE`, palette swatches, ISO date stamp.

### Accent colour rules

- **Sunday** → red numeral + red slash across the numeral.
- **Saturday** → blue numeral.
- **Weekday** → black numeral.

### Palette

Seven inks, fixed by the panel firmware, no dithering:

`black` `white` `green` `blue` `red` `yellow` `orange`

Any colour you add in `render()` gets snapped to the nearest one by
`quantise()` before the image is written.

### Typography

| Role | Font | License |
| --- | --- | --- |
| Big numeral / eyebrow | Work Sans (Black / ExtraBold) | SIL OFL 1.1 |
| Latin mono labels | JetBrains Mono (Bold / Regular) | SIL OFL 1.1 |
| Japanese (hero, stamp, rail) | Noto Serif JP (Black / Bold) | SIL OFL 1.1 |
| Japanese (tiny labels) | Noto Sans JP (Bold) | SIL OFL 1.1 |

`scripts/fetch-fonts.sh` pulls them from upstream into `./fonts/` (gitignored).

## Customising

Every piece of the layout lives in `render()` in `render_himekuri.py`,
region by region. Edit, re-render, compare. If a new colour looks muddy,
you're outside the 7-ink palette — add it to `INK` or pick the nearest
neighbour.

Fonts are resolved through `FONT_CANDIDATES` — add your preferred
alternatives to that dict and `_find()` will auto-discover them in
`fonts/` or a handful of standard system paths.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Fonts look wrong / default bitmap | `bash scripts/fetch-fonts.sh` — TTFs/OTFs missing from `./fonts/`. |
| Colour looks muddy on device | You're dithering. Keep `dither=Image.NONE` in `quantise()`. |
| `Missing YYYY-MM-DD` on screen (SD mode) | Re-run `--year` or `--month` on host, copy result to SD. |
| `HTTP 404` on screen (HTTP mode) | gh-pages branch doesn't have that date yet. Run `scripts/publish-renders.sh`. |
| Pico doesn't wake | Batteries dead, or `inky_frame.sleep_for()` takes *minutes*, not seconds. |
| SD won't mount | Format as **FAT32**. The Pimoroni helper doesn't do exFAT. |

## Credits

- Noton 日めくり カレンダー — aesthetic inspiration.
- [Pimoroni](https://shop.pimoroni.com/products/inky-frame-4) — Inky Frame hardware + PicoGraphics.
- [Work Sans](https://fonts.google.com/specimen/Work+Sans) · [JetBrains Mono](https://www.jetbrains.com/lp/mono/) · [Noto Serif JP / Noto Sans JP](https://fonts.google.com/noto) — all SIL OFL 1.1.

## License

[MIT](./LICENSE) — do whatever, no warranty. Fonts retain their own SIL OFL 1.1 license; `scripts/fetch-fonts.sh` pulls them from their respective upstream repos at setup time rather than redistributing them here.
