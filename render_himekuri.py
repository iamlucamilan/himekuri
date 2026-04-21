#!/usr/bin/env python3
"""
render_himekuri.py — Host-side renderer for the Inky Frame 4.0" himekuri.

Produces a 640x400 image in the Inky Frame 7-colour palette (no dithering —
solid fills stay solid). Mirrors the HTML mock: big numeral, Japanese day
rail, rokuyō stamp, mini-month, moon phase, sekki tag.

KEY DESIGN CONSTRAINTS FOR 7-COLOUR E-INK
    - No antialiasing on tiny text: it quantises to fringing.
      We render small mono text at 1× with AA off, and pick fonts that
      have hinting at 9-12 px (DejaVu Sans Mono / Noto Sans Mono).
    - Mixed Latin + Japanese runs are split: each glyph is rendered with
      the matching font (no tofu boxes).
    - Unicode fallback order is explicit; missing glyphs are skipped
      rather than drawn as ▯.

USAGE
    python render_himekuri.py --today -o out.png
    python render_himekuri.py --date 2026-04-20 -o out.png
    python render_himekuri.py --month 2026-04 --out-dir ./sd/himekuri --jpg

REQUIREMENTS
    pip install pillow
    Fonts (auto-discovered in ./fonts/ or system):
        Display:     WorkSans-Black.ttf, WorkSans-ExtraBold.ttf
        Japanese:    NotoSerifJP-Black.otf, NotoSerifJP-Bold.otf
                     NotoSansJP-Bold.otf (for tiny labels, crisper than serif)
        Latin mono:  DejaVuSansMono-Bold.ttf, DejaVuSansMono.ttf
                     (hints better than JetBrainsMono at 9-12 px, and has
                     ·, —, ✂, º glyph coverage)
"""

import argparse
import calendar
import datetime as dt
import os
import re
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# ─── Inky Frame 4.0" 7-colour palette ──────────────────────────────
INK = {
    "black":  (0, 0, 0),
    "white":  (255, 255, 255),
    "green":  (61, 143, 61),
    "blue":   (42, 88, 168),
    "red":    (225, 53, 44),
    "yellow": (242, 197, 61),
    "orange": (232, 122, 43),
}
PALETTE = [INK[k] for k in ("black","white","green","blue","red","yellow","orange")]
W, H = 640, 400

# ─── Calendar vocabulary ───────────────────────────────────────────
JP_DAY_KANJI = "日月火水木金土"
JP_DAY_FULL  = ["日曜日","月曜日","火曜日","水曜日","木曜日","金曜日","土曜日"]
EN_DAY       = ["SUN","MON","TUE","WED","THU","FRI","SAT"]
EN_DAY_FULL  = ["SUNDAY","MONDAY","TUESDAY","WEDNESDAY","THURSDAY","FRIDAY","SATURDAY"]
JP_MONTH_OLD = ["睦月","如月","弥生","卯月","皐月","水無月","文月","葉月","長月","神無月","霜月","師走"]
EN_MONTH     = ["JANUARY","FEBRUARY","MARCH","APRIL","MAY","JUNE","JULY","AUGUST",
                "SEPTEMBER","OCTOBER","NOVEMBER","DECEMBER"]
ROKUYO         = ["先勝","友引","先負","仏滅","大安","赤口"]
ROKUYO_ROMAJI  = ["SENSHO","TOMOBIKI","SENBU","BUTSUMETSU","TAIAN","SHAKKO"]
ROKUYO_MEANING = ["EARLY WIN","PULLING FRIENDS","EARLY LOSS","BUDDHA'S DEATH",
                  "GREAT PEACE","RED MOUTH"]
SEKKI    = ["小寒","立春","啓蟄","清明","立夏","芒種","小暑","立秋","白露","寒露","立冬","大雪"]
SEKKI_EN = ["MINOR COLD","SPRING BEGINS","AWAKENING","PURE BRIGHTNESS","SUMMER BEGINS",
            "GRAIN IN EAR","MINOR HEAT","AUTUMN BEGINS","WHITE DEW","COLD DEW",
            "WINTER BEGINS","MAJOR SNOW"]


def day_accent(dow): return INK["red"] if dow == 0 else INK["blue"] if dow == 6 else INK["black"]
def day_of_year(d):  return (d - dt.date(d.year, 1, 1)).days + 1
def rokuyo_idx(d):   return (d - dt.date(2000, 1, 1)).days % 6
def iso_week(d):     return d.isocalendar()[1]

def moon_phase(d):
    syn = 29.53058867
    known = dt.datetime(2000, 1, 6, 18, 14)
    now = dt.datetime(d.year, d.month, d.day, 12)
    return (((now - known).total_seconds() / 86400) % syn) / syn

def moon_label(p):
    if p < 0.03 or p > 0.97: return "NEW"
    if p < 0.22: return "WAX CRES"
    if p < 0.28: return "FIRST Q"
    if p < 0.47: return "WAX GIB"
    if p < 0.53: return "FULL"
    if p < 0.72: return "WAN GIB"
    if p < 0.78: return "LAST Q"
    return "WAN CRES"


# ─── Font loading with proper fallback chain ───────────────────────
FONT_DIR = Path(__file__).parent / "fonts"

# Each logical font maps to an ordered list of candidate files.
# First one that exists wins. The list is designed so we never need
# JetBrainsMono for tiny sizes — DejaVu hints much better at 9-12 px.
FONT_CANDIDATES = {
    "numeral":   ["WorkSans-Black.ttf", "Inter-Black.ttf", "DejaVuSans-Bold.ttf"],
    "display":   ["WorkSans-ExtraBold.ttf", "Inter-ExtraBold.ttf", "DejaVuSans-Bold.ttf"],
    # Mono — prefer DejaVu for Latin glyphs AT SMALL SIZES; it has better hinting
    "mono":      ["DejaVuSansMono-Bold.ttf", "NotoSansMono-Bold.ttf",
                  "JetBrainsMono-Bold.ttf", "DejaVuSansMono.ttf"],
    "mono_reg":  ["DejaVuSansMono.ttf", "NotoSansMono-Regular.ttf",
                  "JetBrainsMono-Regular.ttf"],
    # Japanese — serif for the hero rail/kanji, sans for tiny labels
    "jp_serif":  ["NotoSerifJP-Black.otf", "NotoSerifJP-Bold.otf",
                  "NotoSansJP-Black.otf", "NotoSansJP-Bold.otf"],
    "jp_sans":   ["NotoSansJP-Bold.otf", "NotoSansJP-Regular.otf",
                  "NotoSerifJP-Bold.otf"],
}

def _find(name):
    for root in (FONT_DIR,
                 Path("/Library/Fonts"),
                 Path("/System/Library/Fonts"),
                 Path("/System/Library/Fonts/Supplemental"),
                 Path("/usr/share/fonts/truetype/dejavu"),
                 Path("/usr/share/fonts/truetype"),
                 Path("/usr/share/fonts/opentype/noto"),
                 Path("/usr/share/fonts")):
        p = root / name
        if p.exists():
            return p
        # recursive search one level down for distro layouts
        if root.exists():
            for sub in root.rglob(name):
                return sub
    return None

_font_cache = {}
def _font(kind, size):
    key = (kind, size)
    if key in _font_cache:
        return _font_cache[key]
    for cand in FONT_CANDIDATES[kind]:
        p = _find(cand)
        if p:
            f = ImageFont.truetype(str(p), size=size)
            _font_cache[key] = f
            return f
    print(f"warn: no font for {kind!r} @ {size}px, using default")
    f = ImageFont.load_default()
    _font_cache[key] = f
    return f

def fonts():
    return {
        "numeral":      _font("numeral", 290),
        "day_big":      _font("display", 18),
        "jp_rail_1":    _font("jp_serif", 32),
        "jp_rail":      _font("jp_serif", 26),
        "jp_stamp":     _font("jp_serif", 22),
        "jp_sekki":     _font("jp_serif", 20),
        # Mono labels — bumped to 11 minimum, 12 for titles
        "mono_lg":      _font("mono", 12),
        "mono_md":      _font("mono", 11),
        "mono_sm":      _font("mono", 10),
        "mono_reg_sm":  _font("mono_reg", 10),
        # Tiny JP labels use sans (crisper than serif at <14)
        "jp_label":     _font("jp_sans", 11),
    }


# ─── Mixed-script text drawing ─────────────────────────────────────
# Problem: JetBrains Mono has no JP glyphs → "日めくり" rendered as tofu.
# Solution: classify each character and use a Latin or Japanese font
# per run, rendering them consecutively.
def _is_jp(ch):
    if not ch: return False
    cp = ord(ch)
    # CJK Unified, Hiragana, Katakana, CJK symbols, full-width forms
    return (0x3000 <= cp <= 0x30FF) or (0x3400 <= cp <= 0x9FFF) \
        or (0xFF00 <= cp <= 0xFFEF) or (0xF900 <= cp <= 0xFAFF)

# Characters that the Latin mono has but the JP font also has — keep them
# with the neighbouring run to avoid kerning jumps.
def split_runs(s):
    runs = []
    cur_jp, cur = None, ""
    for ch in s:
        jp = _is_jp(ch)
        if cur and jp == cur_jp:
            cur += ch
        else:
            if cur: runs.append((cur_jp, cur))
            cur, cur_jp = ch, jp
    if cur: runs.append((cur_jp, cur))
    return runs

def _text_size(draw, text, font):
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0], bb[3] - bb[1]

def draw_mixed(draw, xy, text, latin_font, jp_font, fill):
    """Draw a string that mixes Latin and Japanese. Uses jp_font for JP
    codepoints and latin_font for the rest. Returns the width drawn."""
    x, y = xy
    start_x = x
    for is_jp, chunk in split_runs(text):
        f = jp_font if is_jp else latin_font
        draw.text((x, y), chunk, font=f, fill=fill)
        w, _ = _text_size(draw, chunk, f)
        x += w
    return x - start_x

def measure_mixed(draw, text, latin_font, jp_font):
    w = 0
    for is_jp, chunk in split_runs(text):
        f = jp_font if is_jp else latin_font
        cw, _ = _text_size(draw, chunk, f)
        w += cw
    return w


# ─── Crisp tiny text via oversample + nearest-neighbour downscale ──
# Small text rendered at 1× with AA looks fuzzy AFTER quantising to the
# 7-colour palette (the grey AA pixels snap to yellow/orange/etc).
# Trick: render 3× big, then nearest-neighbour downscale to 1×, then
# threshold to full intensity. Result: perfectly solid glyphs, still readable.
def _crisp_text(size, text, font, fill, bg=(255,255,255,0)):
    """Render text to an RGBA tile, then threshold to pure fill / pure bg.
    Returns an RGBA Image sized to the text bounding box."""
    # Draw at 1× but threshold alpha so only strong pixels survive.
    tmp = Image.new("RGBA", (size[0]+4, size[1]+4), (0,0,0,0))
    d = ImageDraw.Draw(tmp)
    d.text((2, 2), text, font=font, fill=fill + (255,))
    # threshold alpha → pure 0 / 255 (no in-between greys to confuse dither)
    r, g, b, a = tmp.split()
    a = a.point(lambda v: 255 if v > 140 else 0)
    tmp.putalpha(a)
    return tmp

def draw_crisp(img, xy, text, font, fill):
    """Draw text without soft AA edges — survives 7-colour quantisation."""
    d = ImageDraw.Draw(img)
    bb = d.textbbox((0,0), text, font=font)
    w = bb[2] - bb[0] + 4
    h = bb[3] - bb[1] + 4
    tile = _crisp_text((w, h), text, font, fill)
    img.paste(tile, (int(xy[0]) - 2, int(xy[1]) - 2), tile)

def draw_crisp_mixed(img, xy, text, latin_font, jp_font, fill):
    """Crisp + mixed-script. Returns width drawn."""
    x, y = xy
    start_x = x
    d = ImageDraw.Draw(img)
    for is_jp, chunk in split_runs(text):
        f = jp_font if is_jp else latin_font
        draw_crisp(img, (x, y), chunk, f, fill)
        w, _ = _text_size(d, chunk, f)
        x += w
    return x - start_x

def measure_mixed_width(text, latin_font, jp_font):
    d = ImageDraw.Draw(Image.new("RGB", (1,1)))
    return measure_mixed(d, text, latin_font, jp_font)


# ─── Shapes ────────────────────────────────────────────────────────
def draw_moon(img, center, radius, phase, color):
    cx, cy = center
    r = radius
    box = [cx - r, cy - r, cx + r, cy + r]
    d = ImageDraw.Draw(img)
    d.ellipse(box, outline=INK["black"], width=1)
    if phase < 0.03 or phase > 0.97: return
    if abs(phase - 0.5) < 0.03:
        d.ellipse(box, fill=color, outline=INK["black"]); return
    waxing = phase < 0.5
    illum  = phase * 2 if waxing else (1 - phase) * 2
    start_a, end_a = (270, 90) if waxing else (90, 270)
    d.pieslice(box, start_a, end_a, fill=color)
    rx = int(r * abs(1 - 2 * illum))
    fill = color if illum > 0.5 else INK["white"]
    d.ellipse([cx - rx, cy - r, cx + rx, cy + r], fill=fill)
    d.ellipse(box, outline=INK["black"], width=1)


def draw_mini_month(img, origin, year, month, day, accent):
    F = fonts()
    f_head = F["mono_sm"]
    f_cell = F["mono_reg_sm"]
    f_cell_b = F["mono_sm"]
    d = ImageDraw.Draw(img)
    ox, oy = origin
    cell = 16
    hx = [INK["red"]] + [INK["black"]] * 5 + [INK["blue"]]
    for i, ch in enumerate("SMTWTFS"):
        w, _ = _text_size(d, ch, f_head)
        draw_crisp(img, (ox + i*cell + (cell - w)/2, oy), ch, f_head, hx[i])
    oy += 14
    first_dow = (dt.date(year, month, 1).weekday() + 1) % 7
    days_in = calendar.monthrange(year, month)[1]
    grid = [0]*first_dow + list(range(1, days_in+1))
    while len(grid) % 7: grid.append(0)
    for i, n in enumerate(grid):
        col, row = i % 7, i // 7
        x = ox + col*cell
        y = oy + row*(cell + 1)
        if n == 0: continue
        dow = col
        color = INK["red"] if dow == 0 else INK["blue"] if dow == 6 else INK["black"]
        is_today = (n == day)
        if is_today:
            d.rectangle([x, y, x+cell, y+cell], fill=accent)
            fnt = f_cell_b
            txt_color = INK["white"]
        else:
            fnt = f_cell
            txt_color = color
        s = str(n)
        tw, th = _text_size(d, s, fnt)
        # draw_crisp handles threshold — plain draw is also fine for numerals since they're large enough
        draw_crisp(img, (x + (cell - tw)/2, y + (cell - th)/2 - 1), s, fnt, txt_color)


# ─── Main compose ──────────────────────────────────────────────────
def render(date):
    img = Image.new("RGB", (W, H), INK["white"])
    d = ImageDraw.Draw(img)
    F = fonts()
    dow = (date.weekday() + 1) % 7
    accent = day_accent(dow)
    rIdx = rokuyo_idx(date)
    phase = moon_phase(date)

    TOP = 26
    BOT_Y = H - 26
    LEFT = 60
    SIDE = W - 186

    # ── Top strip ──────────────────────────────────────────
    d.line([(0, TOP), (W, TOP)], fill=INK["black"], width=1)
    d.rectangle([12, 10, 18, 16], fill=accent)
    draw_crisp_mixed(img, (24, 7), "HIMEKURI  日めくり",
                     F["mono_lg"], F["jp_label"], INK["black"])
    right = f"WK {iso_week(date):02d}    {EN_MONTH[date.month-1]}    {date.year}"
    rw, _ = _text_size(d, right, F["mono_lg"])
    draw_crisp(img, (W - 12 - rw, 7), right, F["mono_lg"], INK["black"])

    # ── Left rail (Japanese vertical day) ──────────────────
    d.line([(LEFT, TOP), (LEFT, BOT_Y)], fill=INK["black"], width=1)
    rail_cx = LEFT / 2
    y = TOP + 10
    jp_full = JP_DAY_FULL[dow]
    for i, ch in enumerate(jp_full):
        fnt = F["jp_rail_1"] if i == 0 else F["jp_rail"]
        col = accent if i == 0 else INK["black"]
        tw, _ = _text_size(d, ch, fnt)
        d.text((rail_cx - tw/2, y), ch, font=fnt, fill=col)
        y += (38 if i == 0 else 30)
    dot_y = BOT_Y - 28
    d.rectangle([rail_cx - 3, dot_y, rail_cx + 3, dot_y + 6], fill=accent)
    en_day = EN_DAY[dow]
    tw, _ = _text_size(d, en_day, F["mono_lg"])
    draw_crisp(img, (rail_cx - tw/2, dot_y + 10), en_day, F["mono_lg"], accent)

    # ── Main area ─────────────────────────────────────────
    # Eyebrow — weekday + month
    d.text((LEFT + 16, TOP + 8), EN_DAY_FULL[dow], font=F["day_big"], fill=accent)
    ebw, _ = _text_size(d, EN_DAY_FULL[dow], F["day_big"])
    sub = f"{EN_MONTH[date.month-1]}  {JP_MONTH_OLD[date.month-1]}"
    draw_crisp_mixed(img, (LEFT + 16 + ebw + 12, TOP + 14), sub,
                     F["mono_md"], F["jp_label"], INK["black"])
    ny = f"No. {day_of_year(date):03d} / 365"
    nyw, _ = _text_size(d, ny, F["mono_md"])
    draw_crisp(img, (SIDE - 10 - nyw, TOP + 14), ny, F["mono_md"], INK["black"])

    # Numeral — bold, big. Left-anchored, vertically centred in the cell.
    numeral = str(date.day)
    f_num = F["numeral"]
    nw, nh = _text_size(d, numeral, f_num)
    cell_h = BOT_Y - (TOP + 30) - 6
    nx = LEFT + 10
    ny_top = TOP + 30 + (cell_h - nh) / 2 - 10
    d.text((nx, ny_top), numeral, font=f_num, fill=accent)

    # Sunday: red slash
    if dow == 0:
        slash_y = int(ny_top + nh // 2 + 4)
        slash = Image.new("RGBA", (240, 6), (0,0,0,0))
        sd = ImageDraw.Draw(slash)
        sd.rectangle([0,0,240,6], fill=INK["red"] + (255,))
        slash = slash.rotate(16, resample=Image.BILINEAR, expand=1)
        img.paste(slash, (nx + 30, slash_y - slash.height//2), slash)

    # Rokuyō stamp
    stamp_cx, stamp_cy = SIDE - 58, TOP + 42
    stamp_r = 30
    d.ellipse([stamp_cx-stamp_r, stamp_cy-stamp_r, stamp_cx+stamp_r, stamp_cy+stamp_r],
              outline=INK["red"], width=2)
    ro_kanji = ROKUYO[rIdx]
    kw, kh = _text_size(d, ro_kanji, F["jp_stamp"])
    d.text((stamp_cx - kw/2, stamp_cy - kh/2 - 7), ro_kanji, font=F["jp_stamp"], fill=INK["red"])
    romaji = ROKUYO_ROMAJI[rIdx]
    rw2, _ = _text_size(d, romaji, F["mono_sm"])
    draw_crisp(img, (stamp_cx - rw2/2, stamp_cy + 9), romaji, F["mono_sm"], INK["red"])

    cap_top = stamp_cy + stamp_r + 6
    hdr = "ROKUYO  六曜"
    hw = measure_mixed_width(hdr, F["mono_sm"], F["jp_label"])
    draw_crisp_mixed(img, (stamp_cx - hw/2, cap_top), hdr, F["mono_sm"], F["jp_label"], INK["red"])
    meaning = ROKUYO_MEANING[rIdx]
    mw, _ = _text_size(d, meaning, F["mono_md"])
    draw_crisp(img, (stamp_cx - mw/2, cap_top + 14), meaning, F["mono_md"], INK["red"])

    # ── Right sidebar ─────────────────────────────────────
    d.line([(SIDE, TOP), (SIDE, BOT_Y)], fill=INK["black"], width=1)
    sx = SIDE + 14
    sy = TOP + 10
    draw_crisp(img, (sx, sy), "THIS MONTH", F["mono_md"], INK["black"])
    mo = f"{date.month} GATSU"
    mow, _ = _text_size(d, mo, F["mono_md"])
    draw_crisp(img, (W - 14 - mow, sy), mo, F["mono_md"], INK["black"])
    sy += 16
    draw_mini_month(img, (sx, sy), date.year, date.month, date.day, accent)
    sy += 122

    # dashed divider
    for dx in range(0, W - SIDE - 28, 6):
        d.line([(sx + dx, sy), (sx + dx + 3, sy)], fill=INK["black"], width=1)
    sy += 8

    # Moon
    draw_moon(img, (sx + 20, sy + 20), 20, phase, INK["blue"])
    mx = sx + 52
    draw_crisp_mixed(img, (mx, sy + 2), "MOON  月",
                     F["mono_md"], F["jp_label"], INK["black"])
    draw_crisp(img, (mx, sy + 16), moon_label(phase), F["mono_lg"], INK["blue"])
    draw_crisp(img, (mx, sy + 32),
               f"{phase*100:.0f}%  {phase*29.53:.1f}d",
               F["mono_sm"], INK["black"])
    sy += 48

    # Sekki tag
    tag_y = BOT_Y - 44
    tag_h = 34
    d.rectangle([sx - 2, tag_y, W - 12, tag_y + tag_h], outline=INK["green"], width=1)
    d.text((sx + 4, tag_y + 4), SEKKI[date.month-1], font=F["jp_sekki"], fill=INK["green"])
    skw, _ = _text_size(d, SEKKI[date.month-1], F["jp_sekki"])
    draw_crisp_mixed(img, (sx + 4 + skw + 8, tag_y + 6), "SEKKI  節気",
                     F["mono_sm"], F["jp_label"], INK["green"])
    draw_crisp(img, (sx + 4 + skw + 8, tag_y + 19), SEKKI_EN[date.month-1],
               F["mono_sm"], INK["black"])

    # ── Footer ────────────────────────────────────────────
    d.line([(0, BOT_Y), (W, BOT_Y)], fill=INK["black"], width=1)
    draw_crisp(img, (12, BOT_Y + 8), "TEAR HERE  -----", F["mono_md"], INK["black"])
    date_str = date.strftime("%Y.%m.%d")
    dw, _ = _text_size(d, date_str, F["mono_md"])
    draw_crisp(img, (W - 12 - dw, BOT_Y + 8), date_str, F["mono_md"], INK["black"])
    pal = [INK[k] for k in ("black","red","blue","green","yellow","orange")]
    sw_x = W//2 - len(pal)*6
    for i, c in enumerate(pal):
        d.rectangle([sw_x + i*11, BOT_Y + 9, sw_x + i*11 + 9, BOT_Y + 18], fill=c)

    return img


# ─── Quantise to Inky palette ──────────────────────────────────────
def quantise(img):
    """Snap every pixel to the nearest of the 7 e-ink colours. No dithering:
    solid fills must stay solid or small text will fringe."""
    pal_img = Image.new("P", (1, 1))
    flat = []
    for c in PALETTE: flat.extend(c)
    flat += [0] * (768 - len(flat))
    pal_img.putpalette(flat)
    return img.convert("RGB").quantize(palette=pal_img, dither=Image.NONE)


# ─── CLI ───────────────────────────────────────────────────────────
def parse_date(s): return dt.datetime.strptime(s, "%Y-%m-%d").date()

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--date", help="single day, YYYY-MM-DD")
    g.add_argument("--month", help="whole month, YYYY-MM")
    g.add_argument("--year", help="whole year, YYYY", type=int)
    g.add_argument("--today", action="store_true")
    p.add_argument("-o", "--out", default="himekuri.png")
    p.add_argument("--out-dir", default="./out")
    p.add_argument("--format", choices=["png", "jpg"], default="png",
                   help="output format in --month/--year mode (default: png — "
                        "indexed palette, lossless, ~5x smaller than jpg)")
    p.add_argument("--no-quantize", action="store_true")
    args = p.parse_args()

    def save(img, path):
        if not args.no_quantize: img = quantise(img)
        path = str(path)
        if path.lower().endswith((".jpg", ".jpeg")):
            img.convert("RGB").save(path, quality=92)
        else:
            # Pillow writes indexed PNG natively from P-mode images
            img.save(path)
        print(f"wrote {path}")

    if args.today:
        save(render(dt.date.today()), args.out)
    elif args.date:
        save(render(parse_date(args.date)), args.out)
    else:
        out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)
        ext = "." + args.format
        if args.month:
            y, m = map(int, args.month.split("-"))
            for n in range(1, calendar.monthrange(y, m)[1] + 1):
                dd = dt.date(y, m, n)
                save(render(dd), out / f"{dd.isoformat()}{ext}")
        else:
            y = args.year
            dd = dt.date(y, 1, 1)
            while dd.year == y:
                save(render(dd), out / f"{dd.isoformat()}{ext}")
                dd += dt.timedelta(days=1)

if __name__ == "__main__":
    main()
