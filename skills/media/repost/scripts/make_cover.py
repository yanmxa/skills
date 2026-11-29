#!/usr/bin/env python3
"""Generate a 3:4 (1080x1440) cover image that HIGHLIGHTS the content — never a
black video frame. Dark gradient bg, a big yellow keyword, a white subtitle, a
small english tagline and the channel handle. This is the channel's cover style.

Usage (run with /usr/bin/python3 — it has Pillow):
  /usr/bin/python3 make_cover.py \
      --keyword "BM25" --subtitle "AI Agent 搜索的意外利器" \
      --kicker "AI ENGINEER · SEARCH & RETRIEVAL" \
      --english "The unreasonable effectiveness of BM25" \
      --out downloads/xxx-cover.jpg

--keyword is the one punchy hook (kept short: a term/number). --subtitle is the
Chinese one-liner (wraps to <=2 lines). --kicker/--english/--handle are optional.
Pick a keyword+subtitle that state what the video is about at a glance.
"""
import argparse
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops, ImageEnhance

W, H = 1080, 1440          # default 3:4 (视频号); --landscape switches to 16:9 (B站)
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
YELLOW = (255, 209, 48)    # bright warm yellow (keyword)
WHITE = (248, 249, 255)    # near-pure white (subtitle)
GRAY = (166, 184, 212)     # cool steel-gray (kicker / english)
# Background: a dark "engineering blueprint" — near-black navy, a faint blue grid
# and one tight cool spotlight. Deliberately desaturated + geometric: structure,
# not a wash of color (the old indigo→violet gradient read as generic SaaS poster).
BG_TOP = (6, 9, 17)        # near-black navy   #060911
BG_BOT = (13, 25, 45)      # deep blue         #0D192D
PHOTO_FRAC = 0.62          # --bg-image covers this top fraction, fading out at its bottom
GLOW = (30, 86, 190)       # electric blue spotlight behind the keyword
GRID_MINOR = (86, 140, 214, 30)   # faint grid line
GRID_MAJOR = (110, 176, 255, 58)  # brighter grid line every 5th cell
FRAME = (120, 186, 255, 92)       # HUD frame outline
FRAME_TICK = (150, 214, 255, 235) # bright corner ticks


def wrap_cjk(draw, text, font, maxw):
    import re
    units = re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-']*|\s+|[^A-Za-z0-9\s]", text)
    lines, cur = [], ""
    for u in units:
        t = cur + u
        if draw.textlength(t.strip(), font=font) <= maxw or not cur.strip():
            cur = t
        else:
            lines.append(cur.strip())
            cur = u
    if cur.strip():
        lines.append(cur.strip())
    return lines


def center(d, txt, font, y, fill, shadow=None, stroke=0):
    w = d.textlength(txt, font=font)
    x = (W - w) / 2
    if shadow:
        d.text((x + shadow[0], y + shadow[1]), txt, font=font, fill=shadow[2])
    d.text((x, y), txt, font=font, fill=fill,
           stroke_width=stroke, stroke_fill=(8, 10, 22))


def build_bg(photo=None, focus=0.5):
    """A dark, structured tech backdrop: near-black navy gradient, a faint blue
    blueprint grid, one tight cool spotlight behind the keyword, and a vignette.
    Desaturated on purpose — the structure carries the "tech", not the color."""
    # vertical gradient (built as a 1px column, then stretched — fast)
    col = Image.new("RGB", (1, H))
    cp = col.load()
    for y in range(H):
        t = y / H
        cp[0, y] = tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * t) for i in range(3))
    img = col.resize((W, H)).convert("RGB")

    # blueprint grid: fine 1px lines, with a brighter line every 5th cell so the
    # mesh has a hierarchy and reads as a diagram rather than noise
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    step, major = 54, 5
    for i, x in enumerate(range(0, W + 1, step)):
        gd.line([(x, 0), (x, H)], fill=GRID_MAJOR if i % major == 0 else GRID_MINOR, width=1)
    for j, y in enumerate(range(0, H + 1, step)):
        gd.line([(0, y), (W, y)], fill=GRID_MAJOR if j % major == 0 else GRID_MINOR, width=1)
    img = Image.alpha_composite(img.convert("RGBA"), grid).convert("RGB")

    if photo:
        # Real picture (a video frame of the speaker / key scene) across the top,
        # cover-cropped around `focus` (0..1 horizontally), fading into the navy
        # so the text block below sits on a clean dark ground.
        ph = Image.open(photo).convert("RGB")
        top = int(H * PHOTO_FRAC)
        sc = max(W / ph.width, top / ph.height)
        ph = ph.resize((round(ph.width * sc), round(ph.height * sc)), Image.LANCZOS)
        x0 = int(min(max(ph.width * focus - W / 2, 0), ph.width - W))
        ph = ph.crop((x0, 0, x0 + W, top))
        ph = ImageEnhance.Color(ImageEnhance.Brightness(ph).enhance(0.9)).enhance(1.1)
        fade = Image.new("L", (1, top))
        for y in range(top):
            t = y / top
            fade.putpixel((0, y), 255 if t < 0.45 else int(255 * (1 - (t - 0.45) / 0.55) ** 1.6))
        img.paste(ph, (0, 0), fade.resize((W, top)))

    # a single tight spotlight behind the keyword (screen-blended → depth, not color)
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    cx, cy = W // 2, int(H * (0.68 if photo else 0.40))
    rx, ry = int(W * 0.46), int(H * 0.19)
    md.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=120)
    mask = mask.filter(ImageFilter.GaussianBlur(150))
    glow = Image.composite(Image.new("RGB", (W, H), GLOW), Image.new("RGB", (W, H), (0, 0, 0)), mask)
    img = ImageChops.screen(img, glow)

    # vignette: keep the center lit, ease the edges down so the text pops
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([int(-W * 0.25), int(-H * 0.18), int(W * 1.25), int(H * 1.18)], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(220))
    img = Image.composite(img, ImageEnhance.Brightness(img).enhance(0.72), vig)

    # HUD frame: a thin cool outline with bright corner ticks — the single
    # strongest "instrument panel" cue, and it costs no color saturation
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    m, t, arm = 30, 2, 46
    od.rectangle([m, m, W - m, H - m], outline=FRAME, width=t)
    for cx, sx in ((m, 1), (W - m, -1)):
        for cy, sy in ((m, 1), (H - m, -1)):
            od.line([(cx, cy), (cx + sx * arm, cy)], fill=FRAME_TICK, width=4)
            od.line([(cx, cy), (cx, cy + sy * arm)], fill=FRAME_TICK, width=4)
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyword", required=True)
    ap.add_argument("--subtitle", required=True)
    ap.add_argument("--kicker", default="")
    ap.add_argument("--english", default="")
    ap.add_argument("--handle", default="中英双语")
    ap.add_argument("--landscape", action="store_true", help="16:9 (1920x1080) cover for Bilibili instead of the default 3:4")
    ap.add_argument("--bg-image", dest="bg_image",
                    help="photo for the top of the cover (a video frame of the speaker / key scene, not a branded thumbnail)")
    ap.add_argument("--bg-focus", dest="bg_focus", type=float, default=0.5,
                    help="horizontal crop center of --bg-image, 0..1 (e.g. 0.7 when the speaker stands right)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    global W, H
    if a.landscape:
        W, H = 1920, 1080

    img = build_bg(a.bg_image, a.bg_focus)
    d = ImageDraw.Draw(img)

    maxw = W - 140
    # keyword size shrinks if long so it always fits one line
    ks = 200 if a.landscape else 240
    f_kw = ImageFont.truetype(FONT, ks)
    while d.textlength(a.keyword, font=f_kw) > maxw and ks > 90:
        ks -= 10
        f_kw = ImageFont.truetype(FONT, ks)
    f_kick = ImageFont.truetype(FONT, 34)
    # Subtitle: shrink the font until the whole line fits in <=2 lines, so we
    # NEVER truncate mid-word (the old [:2] slice silently dropped overflow).
    sub_size = 80 if a.landscape else 92
    f_sub = ImageFont.truetype(FONT, sub_size)
    while len(wrap_cjk(d, a.subtitle, f_sub, maxw)) > 2 and sub_size > 44:
        sub_size -= 4
        f_sub = ImageFont.truetype(FONT, sub_size)
    f_en = ImageFont.truetype(FONT, 34)
    f_tag = ImageFont.truetype(FONT, 36)

    # An orphan (1-2 chars alone on line 2) looks broken; shrink to one line instead.
    while (len(lines := wrap_cjk(d, a.subtitle, f_sub, maxw)) == 2
           and len(lines[1]) <= 2 and sub_size > 60):
        sub_size -= 4
        f_sub = ImageFont.truetype(FONT, sub_size)
    sub_lines = wrap_cjk(d, a.subtitle, f_sub, maxw)[:2]
    en_lines = wrap_cjk(d, a.english, f_en, maxw)[:2] if a.english else []
    # measure the stacked block (kicker, keyword, underline, subtitle, english) and center it
    kick_h = (f_kick.size + 30) if a.kicker else 0
    block = kick_h + ks + 40 + 70 + len(sub_lines)*(f_sub.size+18) + (20 + len(en_lines)*(f_en.size+8) if en_lines else 0)
    y = max(60, (H - block) // 2 - 20)
    sk = 0
    if a.bg_image:  # text block goes low, below the picture's face area
        y = max(int(H * 0.42), H - 150 - block)
        sk = 3

    if a.kicker:
        center(d, a.kicker, f_kick, y, GRAY, stroke=sk); y += kick_h
    # keyword with a soft dark shadow so it pops off the glow
    center(d, a.keyword, f_kw, y, YELLOW, shadow=(0, max(3, ks // 40), (12, 8, 30)), stroke=sk * 2); y += ks + 30
    d.rectangle([(W/2 - 90, y), (W/2 + 90, y + 10)], fill=YELLOW); y += 70
    for ln in sub_lines:
        center(d, ln, f_sub, y, WHITE, shadow=(0, 2, (10, 8, 26)), stroke=sk); y += f_sub.size + 18
    if en_lines:
        y += 20
        for ln in en_lines:
            center(d, ln, f_en, y, GRAY); y += f_en.size + 8
    if a.handle:
        center(d, a.handle, f_tag, H - 110, (120, 125, 140))

    if a.out.lower().endswith((".jpg", ".jpeg")):
        img.save(a.out, quality=90)
    else:
        img.save(a.out)
    print(f"cover -> {a.out} ({W}x{H})")


if __name__ == "__main__":
    main()
