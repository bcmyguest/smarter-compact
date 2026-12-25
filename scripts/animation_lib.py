"""Shared drawing code for the docs animations: theme colors, fonts, cards, arrows, the context bar and GIF output."""
import math
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
# DMSans.ttf from github.com/google/fonts (ofl/dmsans); SC_FONT_DIR overrides the directory.
FONT_DIR = Path(os.environ.get("SC_FONT_DIR", Path.home() / ".cache/smarter-compact/fonts"))
SANS_FONTS = [FONT_DIR / "DMSans.ttf", Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf")]
MONO_FONTS = [
    Path.home() / ".local/share/fonts/nerd-fonts/JetBrainsMonoNerdFontMono-Bold.ttf",
    FONT_DIR / "JetBrainsMono-Bold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
]

W, H = 1068, 536
SS = 2
FRAME_MS = 100

THEMES = {
    "light": {
        "outside": (245, 245, 249), "bg": (236, 239, 248), "grid": (214, 218, 236), "frame": (225, 227, 238),
        "card": (252, 253, 253), "card_hl": (248, 248, 253), "border": (214, 218, 236), "accent": (69, 81, 165),
        "text": (26, 28, 41), "muted": (85, 91, 114), "orange": (246, 234, 217), "brown": (184, 135, 95),
        "note": (232, 234, 249), "note_text": (54, 59, 99), "bar_bg": (252, 253, 253),
    },
    "dark": {
        "outside": (14, 16, 23), "bg": (17, 20, 32), "grid": (38, 43, 69), "frame": (52, 58, 84),
        "card": (20, 23, 38), "card_hl": (28, 32, 47), "border": (48, 54, 80), "accent": (170, 180, 245),
        "text": (236, 238, 247), "muted": (180, 185, 208), "orange": (58, 46, 28), "brown": (174, 156, 134),
        "note": (38, 45, 85), "note_text": (180, 187, 232), "bar_bg": (20, 23, 38),
    },
}

LX, LW = 28, 470
RX, RW = 592, 448
TOP = 114
CH, PITCH = 36, 42
PILL_H = 30
BAR_Y, BAR_H = 56, 16
TRIM_FRAC = 0.82


def load_font(paths, size, weight=None):
    """First loadable font from paths at size, with the variable weight axis set when present."""
    for p in paths:
        if p.exists():
            f = ImageFont.truetype(str(p), size * SS)
            if weight is not None:
                try:
                    f.set_variation_by_axes([min(max(size, 9), 40), weight])
                except OSError:
                    pass
            return f
    sys.exit(f"no font found in {paths}")


FONTS = {
    "card": load_font(SANS_FONTS, 21, 560), "tag": load_font(SANS_FONTS, 17, 600),
    "head": load_font(SANS_FONTS, 19, 700), "label": load_font(SANS_FONTS, 18, 400),
    "note": load_font(SANS_FONTS, 20, 700), "mono": load_font(MONO_FONTS, 18),
}


def ease(t):
    """Smoothstep on [0, 1]."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ramp(f, start, length=4):
    """0 before start, eased to 1 over length frames."""
    return ease((f - start) / length)


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(round(lerp(a, b, t)) for a, b in zip(c1, c2))


def bar_value(f, events):
    """Context fill as a fraction of trim_at_tokens at frame f; events are (start frame, target) pairs."""
    v = 0.0
    for start, target in events:
        if f >= start:
            v = lerp(v, target, ramp(f, start, 4))
    return v


def bezier(p0, p1, p2, p3, t):
    u = 1 - t
    return tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d for a, b, c, d in zip(p0, p1, p2, p3))


class Canvas:
    """Supersampled frame; all public coordinates are in output pixels."""

    def __init__(self, theme):
        self.c = THEMES[theme]
        self.img = Image.new("RGBA", (W * SS, H * SS), self.c["outside"] + (255,))

    def layer(self, alpha, fn):
        """Draw fn onto a transparent layer and composite it at alpha."""
        if alpha <= 0.01:
            return
        lay = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        fn(ImageDraw.Draw(lay))
        if alpha < 0.99:
            lay.putalpha(lay.getchannel("A").point(lambda a: round(a * alpha)))
        self.img.alpha_composite(lay)

    def background(self):
        d = ImageDraw.Draw(self.img)
        d.rounded_rectangle([0, 0, W * SS - 1, H * SS - 1], 16 * SS, fill=self.c["bg"], outline=self.c["frame"], width=3)
        for x in range(36, W - 4, 36):
            d.rectangle([x * SS, 3 * SS, x * SS + 1, (H - 3) * SS], fill=self.c["grid"])
        for y in range(36, H - 4, 36):
            d.rectangle([3 * SS, y * SS - 1, (W - 3) * SS, y * SS + 1], fill=self.c["grid"])

    def box(self, d, x, y, w, h, fill, outline, width=1.0, r=8):
        d.rounded_rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], r * SS, fill=fill, outline=outline,
                            width=max(1, round(width * SS)))

    def text(self, d, x, y, s, font, fill, anchor="lm", tracking=0.0):
        if not tracking:
            d.text((x * SS, y * SS), s, font=FONTS[font], fill=fill, anchor=anchor)
            return
        for ch in s:
            d.text((x * SS, y * SS), ch, font=FONTS[font], fill=fill, anchor=anchor)
            x += FONTS[font].getlength(ch) / SS + tracking

    def dashed_box(self, d, x, y, w, h, color, r=12, dash=6, gap=5):
        steps = []
        per = 2 * (w - 2 * r) + 2 * (h - 2 * r) + 2 * math.pi * r
        n = int(per)
        for i in range(n):
            steps.append(self._perimeter(x, y, w, h, r, i / n * per))
        for i in range(0, n, dash + gap):
            seg = steps[i:i + dash]
            if len(seg) > 1:
                d.line([(px * SS, py * SS) for px, py in seg], fill=color, width=2)

    @staticmethod
    def _perimeter(x, y, w, h, r, s):
        """Point at arc length s along a rounded rectangle, clockwise from the top-left straight edge."""
        segs = [("l", (x + r, y), (x + w - r, y)), ("a", (x + w - r, y + r), -90),
                ("l", (x + w, y + r), (x + w, y + h - r)), ("a", (x + w - r, y + h - r), 0),
                ("l", (x + w - r, y + h), (x + r, y + h)), ("a", (x + r, y + h - r), 90),
                ("l", (x, y + h - r), (x, y + r)), ("a", (x + r, y + r), 180)]
        for kind, a, b in segs:
            if kind == "l":
                ln = math.dist(a, b)
                if s <= ln:
                    t = s / ln
                    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t))
                s -= ln
            else:
                ln = math.pi * r / 2
                if s <= ln:
                    ang = math.radians(b + 90 * s / ln)
                    return (a[0] + r * math.cos(ang), a[1] + r * math.sin(ang))
                s -= ln
        return (x + r, y)

    def dashed_curve(self, d, p0, p3, color, progress=1.0, bend=0.5):
        """Dashed cubic curve from p0 toward p3, drawn up to progress."""
        dx = p3[0] - p0[0]
        p1, p2 = (p0[0] + dx * bend, p0[1]), (p3[0] - dx * bend, p3[1])
        n = 160
        pts = [bezier(p0, p1, p2, p3, i / n) for i in range(int(n * progress) + 1)]
        for i in range(0, len(pts) - 1, 4):
            seg = pts[i:i + 3]
            if len(seg) > 1:
                d.line([(px * SS, py * SS) for px, py in seg], fill=color, width=round(2.2 * SS))
        if progress >= 0.999 and len(pts) > 2:
            self.arrowhead(d, pts[-3], pts[-1], color)

    def arrowhead(self, d, a, b, color):
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        pts = [b] + [(b[0] - 9 * math.cos(ang + s), b[1] - 9 * math.sin(ang + s)) for s in (0.45, -0.45)]
        d.polygon([(px * SS, py * SS) for px, py in pts], fill=color)

    def final(self):
        return self.img.convert("RGB").resize((W, H), Image.LANCZOS)


def row_y(i):
    """Top of card row i in either column."""
    return TOP + i * PITCH


def card(cv, alpha, x, y, label, tag=None, hl=False, w=LW, font="card", fill=None, outline=None):
    """One card with an optional right-aligned tag."""
    c = cv.c

    def draw(d):
        cv.box(d, x, y, w, CH, fill or (c["card_hl"] if hl else c["card"]),
               outline or (c["accent"] if hl else c["border"]), 1.5 if (hl or outline) else 1.0)
        cv.text(d, x + 14, y + CH / 2, label, font, c["text"])
        if tag:
            cv.text(d, x + w - 12, y + CH / 2 + 1, tag, "tag", c["muted"], anchor="rm")

    cv.layer(alpha, draw)


def instruction_pill(cv, alpha, y):
    """The <compact-recap-restart> instruction attached to the newest message, whose card ends just above y."""
    c = cv.c

    def draw(d):
        d.line([((LX + 14) * SS, (y - 4) * SS), ((LX + 14) * SS, (y + PILL_H / 2) * SS),
                ((LX + 28) * SS, (y + PILL_H / 2) * SS)], fill=c["brown"], width=3)
        cv.box(d, LX + 28, y, 276, PILL_H, c["orange"], c["brown"], 1.5, r=15)
        cv.text(d, LX + 42, y + PILL_H / 2, "<compact-recap-restart>", "mono", c["text"])
        cv.text(d, LX + LW - 12, y + PILL_H / 2, "write the pad now", "tag", c["muted"], anchor="rm")

    cv.layer(alpha, draw)


def note_height(lines):
    return 40 + 25 * len(lines)


def note_block(cv, alpha, y, title, lines):
    """The restart note that stands in for the older turns."""
    c = cv.c

    def draw(d):
        cv.box(d, LX - 4, y, LW + 8, note_height(lines), c["note"], c["accent"], 2, r=10)
        cv.text(d, LX + 14, y + 20, title, "note", c["note_text"])
        for i, s in enumerate(lines):
            cv.text(d, LX + 14, y + 47 + i * 25, s, "label", c["text"])

    cv.layer(alpha, draw)


def heading(cv, x, title, sub=None):
    def draw(d):
        cv.text(d, x, 30, title, "head", cv.c["muted"], tracking=2.0)
        if sub:
            cv.text(d, x, 62, sub, "label", cv.c["muted"])

    cv.layer(1.0, draw)


def context_bar(cv, f, events):
    c = cv.c
    v = bar_value(f, events)
    trim_x = LX + TRIM_FRAC * LW

    def draw(d):
        cv.box(d, LX, BAR_Y, LW, BAR_H, c["bar_bg"], c["border"], 1, r=BAR_H / 2)
        fill_w = max(BAR_H, min(LW, TRIM_FRAC * LW * v))
        cv.box(d, LX, BAR_Y, fill_w, BAR_H, c["accent"], None, r=BAR_H / 2)
        for yy in range(BAR_Y - 8, BAR_Y + BAR_H + 8, 5):
            d.rectangle([round((trim_x - 1) * SS), yy * SS, round((trim_x + 1) * SS), (yy + 3) * SS], fill=c["brown"])
        cv.text(d, trim_x, BAR_Y + 37, "trim_at_tokens", "label", c["muted"], anchor="mm")

    cv.layer(1.0, draw)


def save_gif(frames, path, samples):
    """Quantize all frames to one palette, taken from the sample frames, so unchanged regions stay identical."""
    sample = Image.new("RGB", (W, H * len(samples)))
    for i, f in enumerate(samples):
        sample.paste(frames[f], (0, H * i))
    ref = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal = [fr.quantize(palette=ref, dither=Image.Dither.NONE) for fr in frames]
    pal[0].save(path, save_all=True, append_images=pal[1:], duration=FRAME_MS, loop=0, optimize=True, disposal=1)


def build(name, render, n_frames, samples):
    """Write docs/media/<name>.gif and <name>-dark.gif; a directory argument also gets every frame as PNG."""
    preview = sys.argv[1] if len(sys.argv) > 1 else None
    for theme, suffix in (("light", ""), ("dark", "-dark")):
        frames = [render(theme, f) for f in range(n_frames)]
        if preview:
            for f, frame in enumerate(frames):
                frame.save(Path(preview) / f"{name}{suffix}_{f:03d}.png")
        path = ROOT / f"docs/media/{name}{suffix}.gif"
        save_gif(frames, path, samples)
        print(path, len(frames))
