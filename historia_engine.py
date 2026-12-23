"""
historia_engine.py — Motor de animación 2D por código (figuras de palo en silueta).
100% gratis: Pillow + numpy + FFmpeg. Sin IA de imágenes.

Escena = fondo + personajes (con acción animada) + objetos + número opcional + cámara.
Los subtítulos (palabra activa resaltada) se dibujan directo sobre cada frame.
"""
import math, random, os
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
GROUND = 1580                       # línea del suelo (pies de los personajes)
OVER = 1.12                         # sobredimensión del fondo para mover la cámara

# Paleta
SKY_TOP, SKY_BOT = (7, 12, 34), (27, 44, 92)
INK      = (6, 8, 16)               # siluetas
FAR, MID = (30, 46, 88), (18, 28, 60)
AMBER    = (242, 163, 58)
CYAN     = (127, 212, 255)
RED      = (224, 69, 58)
MOON     = (226, 234, 255)
GRAY_TXT = (150, 160, 185)
WHITE    = (255, 255, 255)

FONDOS   = ["noche_montanas", "ciudad", "fabrica", "estadio", "oficina", "acantilado", "casa"]
ACCIONES = ["quieto", "caminar", "correr", "senalar", "caer", "celebrar", "triste", "trabajar", "pensar", "saltar", "discutir", "multitud"]
OBJETOS  = ["monitores", "pelota", "auto_policia", "auto", "trofeo", "dinero", "cruces_rojas", "pila",
            "grafico_sube", "grafico_baja", "foco", "mando", "documentos", "reloj", "celular", "interrogacion"]


def _font_path(bold=True):
    cands = (["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
             if bold else
             ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"])
    return next((p for p in cands if os.path.exists(p)), None)

@lru_cache(maxsize=32)
def font(size, bold=True):
    p = _font_path(bold)
    return ImageFont.truetype(p, size) if p else ImageFont.load_default()


# ═══════════════════════════ FONDOS ═══════════════════════════════════════════
def _gradient(w, h, top, bot):
    t = np.linspace(0, 1, h)[:, None]
    arr = (np.array(top)[None, None, :] * (1 - t[..., None]) + np.array(bot)[None, None, :] * t[..., None])
    return Image.fromarray(np.repeat(arr, w, axis=1).astype(np.uint8), "RGB")

def _ridge(rng, w, base, amp, step=60):
    pts, x = [], 0
    while x <= w + step:
        pts.append((x, base - abs(rng.gauss(0, 1)) * amp - rng.random() * amp * 0.4))
        x += step * (0.6 + rng.random())
    return pts

def _moon(img, cx, cy, r):
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([cx - r * 3, cy - r * 3, cx + r * 3, cy + r * 3], fill=(120, 150, 230, 70))
    glow = glow.filter(ImageFilter.GaussianBlur(r * 1.2))
    img.alpha_composite(glow)
    ImageDraw.Draw(img).ellipse([cx - r, cy - r, cx + r, cy + r], fill=MOON + (255,))

def _vignette(w, h):
    y, x = np.ogrid[:h, :w]
    d = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2)
    a = np.clip((d - 0.75) * 180, 0, 150).astype(np.uint8)
    v = np.zeros((h, w, 4), np.uint8); v[..., 3] = a
    return Image.fromarray(v, "RGBA")

def build_background(kind, seed):
    """Fondo estático sobredimensionado (OVER) para paneo/zoom de cámara."""
    rng = random.Random(seed)
    bw, bh = int(W * OVER), int(H * OVER)
    off = (bh - H) // 2
    g = GROUND + off
    img = _gradient(bw, bh, SKY_TOP, SKY_BOT).convert("RGBA")
    d = ImageDraw.Draw(img)
    # estrellas fijas tenues
    for _ in range(140):
        x, y = rng.randrange(bw), rng.randrange(int(bh * 0.55))
        s = rng.choice([1, 1, 2, 2, 3])
        c = rng.randint(120, 220)
        d.ellipse([x, y, x + s, y + s], fill=(c, c, min(255, c + 30), 255))
    if kind != "oficina":
        _moon(img, int(bw * rng.uniform(0.74, 0.86)), int(bh * rng.uniform(0.33, 0.38)), 64)
        d = ImageDraw.Draw(img)

    if kind in ("noche_montanas", "acantilado", "casa", "fabrica"):
        d.polygon([(0, bh)] + _ridge(rng, bw, g - 380, 260, 90) + [(bw, bh)], fill=FAR)
        d.polygon([(0, bh)] + _ridge(rng, bw, g - 170, 150, 70) + [(bw, bh)], fill=MID)

    if kind == "ciudad":
        x = 0
        while x < bw:
            bwid, bhgt = rng.randint(90, 190), rng.randint(300, 900)
            col = FAR if rng.random() < 0.5 else MID
            d.rectangle([x, g - bhgt, x + bwid, g], fill=col)
            for wy in range(g - bhgt + 30, g - 30, 46):
                for wx in range(x + 18, x + bwid - 22, 34):
                    if rng.random() < 0.22:
                        d.rectangle([wx, wy, wx + 14, wy + 22], fill=AMBER + (255,))
            x += bwid + rng.randint(4, 24)

    if kind == "fabrica":
        for i in range(3):
            x0 = int(bw * (0.08 + i * 0.3)); fw = 260
            d.rectangle([x0, g - 360, x0 + fw, g], fill=INK)
            d.rectangle([x0 + 40, g - 560, x0 + 90, g - 360], fill=INK)
            for wy in range(g - 320, g - 60, 70):
                for wx in range(x0 + 30, x0 + fw - 40, 60):
                    d.rectangle([wx, wy, wx + 30, wy + 34], fill=AMBER + (255,))

    if kind == "estadio":
        for i, col in enumerate([FAR, MID, INK]):
            top = g - 520 + i * 150
            d.polygon([(0, top + 120), (bw * 0.15, top), (bw * 0.85, top), (bw, top + 120), (bw, g), (0, g)], fill=col)
        for lx in (0.12, 0.88):
            x0 = int(bw * lx)
            d.rectangle([x0 - 6, g - 900, x0 + 6, g - 380], fill=INK)
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(glow).ellipse([x0 - 120, g - 1000, x0 + 120, g - 800], fill=(255, 240, 200, 120))
            img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)))
            d = ImageDraw.Draw(img)
            d.rectangle([x0 - 50, g - 930, x0 + 50, g - 880], fill=(255, 245, 220, 255))
        d.rectangle([0, g - 40, bw, bh], fill=(14, 40, 44))

    if kind == "oficina":
        d.rectangle([0, 0, bw, bh], fill=(14, 20, 44))
        wx0, wy0 = int(bw * 0.55), int(bh * 0.33)
        d.rectangle([wx0, wy0, wx0 + 340, wy0 + 420], fill=(24, 40, 86))
        _moon(img, wx0 + 230, wy0 + 120, 46)
        d = ImageDraw.Draw(img)
        d.rectangle([wx0 - 16, wy0 - 16, wx0 + 356, wy0 + 436], outline=INK, width=22)
        d.line([wx0 + 170, wy0, wx0 + 170, wy0 + 420], fill=INK, width=14)
        d.rectangle([0, int(bh * 0.08), bw, int(bh * 0.09)], fill=(10, 14, 30))

    if kind == "casa":
        x0 = int(bw * 0.58)
        d.rectangle([x0, g - 330, x0 + 380, g], fill=INK)
        d.polygon([(x0 - 40, g - 330), (x0 + 190, g - 520), (x0 + 420, g - 330)], fill=INK)
        d.rectangle([x0 + 60, g - 250, x0 + 150, g - 160], fill=AMBER + (255,))
        d.rectangle([x0 + 230, g - 250, x0 + 320, g - 160], fill=AMBER + (255,))

    # suelo
    if kind == "acantilado":
        d.polygon([(0, g), (bw * 0.36, g), (bw * 0.40, bh), (0, bh)], fill=INK)
        d.polygon([(bw * 0.62, g), (bw, g), (bw, bh), (bw * 0.58, bh)], fill=INK)
    else:
        d.rectangle([0, g, bw, bh], fill=INK)
    img.alpha_composite(_vignette(bw, bh))
    return img.convert("RGB")


# ═══════════════════════════ PERSONAJES ═══════════════════════════════════════
def _pose(action, t, phase):
    """Ángulos (grados, 0 = hacia abajo, + = hacia adelante) y offsets por acción."""
    s = math.sin((t + phase) * 2 * math.pi * 1.6)
    p = dict(lean=0, armL=(10, 10), armR=(-10, 10), legL=(4, 0), legR=(-4, 0), bob=0, rot=0, dy=0, head=0)
    if action == "quieto":
        p["bob"] = math.sin((t + phase) * 2) * 3
    elif action in ("caminar", "correr"):
        k = 1.0 if action == "caminar" else 1.8
        sp = math.sin((t + phase) * 2 * math.pi * (1.6 if action == "caminar" else 2.6))
        p["legL"] = (28 * k * sp, max(0, -40 * k * sp)); p["legR"] = (-28 * k * sp, max(0, 40 * k * sp))
        p["armL"] = (-30 * k * sp, 25); p["armR"] = (30 * k * sp, 25)
        p["lean"] = 6 if action == "caminar" else 18
        p["bob"] = abs(sp) * (-6 * k)
    elif action == "senalar":
        p["armR"] = (85, 5); p["armL"] = (10, 15); p["bob"] = math.sin(t * 3) * 2
    elif action == "celebrar":
        j = abs(math.sin((t + phase) * 2 * math.pi * 1.3))
        p["armL"] = (160 + s * 15, -10); p["armR"] = (-160 - s * 15, 10)
        p["dy"] = -j * 60; p["legL"] = (15, 20 * j); p["legR"] = (-15, 20 * j)
    elif action == "triste":
        p["lean"] = 22; p["head"] = 14; p["armL"] = (4, 4); p["armR"] = (-4, 4)
        p["bob"] = math.sin(t * 1.2) * 2
    elif action == "trabajar":
        p["armL"] = (70, 55 + s * 12); p["armR"] = (65, 60 - s * 12); p["lean"] = 10
    elif action == "pensar":
        p["armR"] = (140, 150); p["armL"] = (25, 70); p["head"] = -8
        p["bob"] = math.sin(t * 1.5) * 2
    elif action == "saltar":
        j = abs(math.sin((t + phase) * 2 * math.pi * 0.9))
        p["dy"] = -j * 140; p["armL"] = (130 * j + 20, -20); p["armR"] = (-130 * j - 20, 20)
        p["legL"] = (25 * j, 50 * j); p["legR"] = (-15 * j, 60 * j)
    elif action == "discutir":
        a = math.sin((t + phase) * 2 * math.pi * 2.2)
        p["armR"] = (70 + 35 * a, 30 - 20 * a); p["armL"] = (40 - 25 * a, 60); p["lean"] = 8 + 4 * a
        p["bob"] = abs(a) * -4
    elif action == "caer":
        k = min(1.0, t / 0.9)
        p["rot"] = 90 * (k ** 2); p["armL"] = (120 * k, 0); p["armR"] = (-100 * k, 0)
        p["legL"] = (30 * k, 10); p["legR"] = (-20 * k, 30)
    return p

def _pt(o, ang, L, d):
    a = math.radians(ang)
    return (o[0] + d * math.sin(a) * L, o[1] + math.cos(a) * L)

def draw_figure(draw, x, y, h, action, t, phase=0.0, direction=1, color=INK, eyes=True):
    p = _pose(action, t, phase)
    lw = max(3, int(h * 0.055))
    d = direction
    y = y + p["dy"] + p["bob"]
    hip = (x, y - h * 0.47)
    lean = p["lean"] * d
    neck = (hip[0] + math.sin(math.radians(lean)) * h * 0.30, hip[1] - math.cos(math.radians(lean)) * h * 0.30)
    head_c = (neck[0] + math.sin(math.radians(lean + p["head"] * d)) * h * 0.11,
              neck[1] - math.cos(math.radians(lean + p["head"] * d)) * h * 0.11)
    shoulder = (hip[0] + (neck[0] - hip[0]) * 0.85, hip[1] + (neck[1] - hip[1]) * 0.85)
    segs = []
    for (a1, a2) in (p["legL"], p["legR"]):
        knee = _pt(hip, a1, h * 0.25, d); foot = _pt(knee, a1 - a2, h * 0.25, d)
        segs += [(hip, knee), (knee, foot)]
    for (a1, a2) in (p["armL"], p["armR"]):
        elbow = _pt(shoulder, a1, h * 0.18, d); hand = _pt(elbow, a1 + a2, h * 0.17, d)
        segs += [(shoulder, elbow), (elbow, hand)]
    segs.append((hip, neck))
    r = h * 0.095
    # rotación global (caída) alrededor de los pies
    if p["rot"]:
        ang = math.radians(p["rot"] * d); cx, cy = x, y
        rot = lambda q: (cx + (q[0] - cx) * math.cos(ang) - (q[1] - cy) * math.sin(ang),
                         cy + (q[0] - cx) * math.sin(ang) + (q[1] - cy) * math.cos(ang))
        segs = [(rot(a), rot(b)) for a, b in segs]; head_c = rot(head_c)
    for a, b in segs:
        draw.line([a, b], fill=color, width=lw)
        for q in (a, b):
            draw.ellipse([q[0] - lw / 2, q[1] - lw / 2, q[0] + lw / 2, q[1] + lw / 2], fill=color)
    draw.ellipse([head_c[0] - r, head_c[1] - r, head_c[0] + r, head_c[1] + r], fill=color)
    if eyes:
        er = max(2, h * 0.014)
        for ex in (0.25, 0.62):
            cx = head_c[0] + d * r * (ex - 0.1); cy = head_c[1] - r * 0.1
            draw.ellipse([cx - er, cy - er, cx + er, cy + er], fill=WHITE)


# ═══════════════════════════ OBJETOS ══════════════════════════════════════════
def _glow(img, box, color, blur=30, alpha=110):
    g = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse(box, fill=color + (alpha,))
    img.alpha_composite(g.filter(ImageFilter.GaussianBlur(blur)))

def draw_object(img, kind, x, t, dur, rng_seed=0, y=None):
    d = ImageDraw.Draw(img)
    X = int(x * W); g = GROUND
    k = min(1.0, t / max(dur, 0.1))
    if kind == "monitores":
        d.rectangle([X - 260, g - 190, X + 260, g - 170], fill=INK)
        for i, dx in enumerate((-170, 0, 170)):
            flick = 0.85 + 0.15 * math.sin(t * 9 + i)
            scr = tuple(int(c * flick) for c in CYAN)
            _glow(img, [X + dx - 110, g - 420, X + dx + 110, g - 200], CYAN, 35, 70)
            d = ImageDraw.Draw(img)
            d.rectangle([X + dx - 75, g - 350, X + dx + 75, g - 230], fill=INK)
            d.rectangle([X + dx - 62, g - 338, X + dx + 62, g - 242], fill=scr)
            for ln in range(3):
                d.rectangle([X + dx - 50, g - 325 + ln * 26, X + dx - 50 + int(90 * ((t * 1.3 + ln * 0.3 + i) % 1)), g - 315 + ln * 26], fill=INK)
            d.rectangle([X + dx - 10, g - 230, X + dx + 10, g - 190], fill=INK)
    elif kind == "pelota":
        bx = X + int(260 * math.sin(t * 1.4))
        by = g - 30 - abs(math.sin(t * 3.2)) * 380
        d.ellipse([bx - 30, by - 30, bx + 30, by + 30], fill=WHITE)
        for a in (0, 72, 144, 216, 288):
            px = bx + 15 * math.cos(math.radians(a + t * 200)); py = by + 15 * math.sin(math.radians(a + t * 200))
            d.ellipse([px - 7, py - 7, px + 7, py + 7], fill=INK)
    elif kind in ("auto", "auto_policia"):
        cx = int(-300 + (W + 600) * ((t / max(dur, 0.1) + x) % 1.0))
        d.rounded_rectangle([cx - 170, g - 110, cx + 170, g - 30], 22, fill=INK)
        d.polygon([(cx - 100, g - 110), (cx - 60, g - 170), (cx + 70, g - 170), (cx + 115, g - 110)], fill=INK)
        d.rectangle([cx + 150, g - 95, cx + 172, g - 75], fill=AMBER)
        for wx in (-105, 105):
            d.ellipse([cx + wx - 38, g - 68, cx + wx + 38, g + 8], fill=(30, 34, 50))
            d.ellipse([cx + wx - 16, g - 46, cx + wx + 16, g - 14], fill=INK)
        if kind == "auto_policia":
            on = int(t * 6) % 2 == 0
            c1, c2 = (RED, (60, 110, 255)) if on else ((60, 110, 255), RED)
            _glow(img, [cx - 80, g - 260, cx + 80, g - 120], c1, 30, 150)
            d = ImageDraw.Draw(img)
            d.rectangle([cx - 40, g - 192, cx - 4, g - 170], fill=c1); d.rectangle([cx + 4, g - 192, cx + 40, g - 170], fill=c2)
    elif kind == "trofeo":
        pulse = 0.6 + 0.4 * math.sin(t * 3)
        _glow(img, [X - 200, g - 560, X + 200, g - 160], AMBER, 50, int(120 * pulse))
        d = ImageDraw.Draw(img)
        d.polygon([(X - 110, g - 470), (X + 110, g - 470), (X + 70, g - 330), (X - 70, g - 330)], fill=AMBER)
        d.arc([X - 170, g - 470, X - 60, g - 370], 90, 270, fill=AMBER, width=16)
        d.arc([X + 60, g - 470, X + 170, g - 370], 270, 90, fill=AMBER, width=16)
        d.rectangle([X - 18, g - 330, X + 18, g - 250], fill=AMBER)
        d.rectangle([X - 80, g - 250, X + 80, g - 205], fill=AMBER)
    elif kind == "dinero":
        rng = random.Random(rng_seed)
        for i in range(26):
            cx = rng.randint(80, W - 80); sp = rng.uniform(250, 520)
            cy = ((rng.uniform(0, 1) * 1500 + t * sp) % 1500) + 200
            if cy > g - 10: continue
            ang = (t * rng.uniform(80, 200) + i * 30) % 360
            wdt = abs(math.cos(math.radians(ang))) * 30 + 6
            d.ellipse([cx - wdt, cy - 30, cx + wdt, cy + 30], fill=AMBER, outline=(180, 110, 30), width=4)
    elif kind == "cruces_rojas":
        n = 5
        for i in range(n):
            if k < i / n: break
            cx = int(W * (0.15 + 0.7 * i / (n - 1))); cy = 760 + (i % 2) * 80
            sc = min(1, (k - i / n) * n * 2.5); s = 60 * sc
            d.line([cx - s, cy - s, cx + s, cy + s], fill=RED, width=18)
            d.line([cx - s, cy + s, cx + s, cy - s], fill=RED, width=18)
    elif kind == "pila":
        rng = random.Random(rng_seed)
        n = int(4 + 22 * k)
        for i in range(n):
            wv = rng.randint(120, 200); off = rng.randint(-30, 30)
            yb = g - i * 38
            col = rng.choice([(40, 46, 70), (60, 40, 50), (36, 60, 70), INK])
            d.rounded_rectangle([X - wv // 2 + off, yb - 34, X + wv // 2 + off, yb], 8, fill=col, outline=INK, width=4)
    elif kind in ("grafico_sube", "grafico_baja"):
        up = kind == "grafico_sube"; col = AMBER if up else RED
        x0, x1, ybase = 160, W - 160, 1250
        d.line([x0, ybase, x1, ybase], fill=(60, 70, 110), width=6); d.line([x0, ybase, x0, 650], fill=(60, 70, 110), width=6)
        rng = random.Random(rng_seed); pts = []
        for i in range(9):
            fx = i / 8
            trend = fx if up else (1 - fx)
            pts.append((x0 + (x1 - x0) * fx, ybase - 80 - trend * 450 + rng.uniform(-50, 50)))
        m = max(2, int(len(pts) * min(1, k * 1.4)))
        d.line(pts[:m], fill=col, width=16, joint="curve")
        ex, ey = pts[m - 1]; d.ellipse([ex - 18, ey - 18, ex + 18, ey + 18], fill=col)
    elif kind == "foco":
        pulse = 0.5 + 0.5 * math.sin(t * 5)
        cy = (y or 0.42) * H
        _glow(img, [X - 160, cy - 160, X + 160, cy + 160], AMBER, 45, int(80 + 100 * pulse))
        d = ImageDraw.Draw(img)
        d.ellipse([X - 60, cy - 70, X + 60, cy + 50], fill=(255, 220, 120))
        d.rectangle([X - 30, cy + 45, X + 30, cy + 85], fill=(90, 90, 110))
    elif kind == "mando":
        cy = int((y or 0.45) * H) + int(math.sin(t * 2) * 12)
        _glow(img, [X - 260, cy - 160, X + 260, cy + 160], AMBER, 50, 70)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([X - 200, cy - 80, X + 200, cy + 80], 70, fill=INK, outline=AMBER, width=8)
        d.rectangle([X - 130, cy - 12, X - 70, cy + 12], fill=AMBER); d.rectangle([X - 112, cy - 30, X - 88, cy + 30], fill=AMBER)
        for bx, by in ((90, -20), (130, 10), (60, 15)):
            d.ellipse([X + bx - 14, cy + by - 14, X + bx + 14, cy + by + 14], fill=AMBER)
    elif kind == "documentos":
        for i in range(6):
            ox = int(math.sin(i * 1.7) * 30); yb = g - i * 16
            d.rectangle([X - 120 + ox, yb - 150, X + 120 + ox, yb], fill=(220, 224, 236), outline=INK, width=4)
            for ln in range(4):
                d.line([X - 90 + ox, yb - 120 + ln * 25, X + 80 + ox, yb - 120 + ln * 25], fill=(140, 150, 170), width=5)
    elif kind == "reloj":
        cy = int((y or 0.42) * H)
        d.ellipse([X - 150, cy - 150, X + 150, cy + 150], fill=(220, 224, 236), outline=INK, width=14)
        for a, L, wdt in ((t * 360 * 0.8, 120, 10), (t * 360 * 0.07, 80, 16)):
            d.line([X, cy, X + L * math.sin(math.radians(a)), cy - L * math.cos(math.radians(a))], fill=INK, width=wdt)
    elif kind == "celular":
        cy = int((y or 0.45) * H)
        _glow(img, [X - 160, cy - 260, X + 160, cy + 260], CYAN, 50, 80)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([X - 95, cy - 190, X + 95, cy + 190], 26, fill=INK)
        d.rounded_rectangle([X - 78, cy - 165, X + 78, cy + 165], 14, fill=CYAN)
        for ln in range(5):
            d.rounded_rectangle([X - 60, cy - 140 + ln * 55, X + 60 - (ln % 2) * 40, cy - 110 + ln * 55], 8, fill=(40, 90, 130))
    elif kind == "interrogacion":
        cy = int((y or 0.42) * H) + int(math.sin(t * 2.5) * 15)
        d.text((X, cy), "?", font=font(260), fill=AMBER, anchor="mm", stroke_width=8, stroke_fill=INK)


# ═══════════════════════════ ESCENA → FRAME ═══════════════════════════════════
class SceneRenderer:
    def __init__(self, scene, idx, duration):
        self.s, self.idx, self.dur = scene, idx, max(0.5, duration)
        self.bg = build_background(scene.get("fondo", "noche_montanas"), seed=idx * 97 + 11)
        self.cam = scene.get("camara", random.Random(idx).choice(["zoom_in", "zoom_out", "pan"]))
        self.rng = random.Random(idx * 7 + 3)
        self.twinkle = [(self.rng.randrange(W), self.rng.randrange(int(H * 0.5)), self.rng.random() * 6) for _ in range(40)]

    def _camera(self, t):
        k = t / self.dur; bw, bh = self.bg.size
        if self.cam == "zoom_out":
            z = 1.0 + (OVER - 1.0) * k
        elif self.cam == "pan":
            z = 1.0
        else:
            z = OVER - (OVER - 1.0) * k
        if t < 0.18:                        # golpe de zoom al entrar a la escena
            z = min(z * (1 + (0.18 - t) * 0.35), OVER)
        cw, ch = bw / z, bh / z
        cx = bw / 2 + (math.sin(k * math.pi - math.pi / 2) * (bw - cw) / 2 if self.cam == "pan" else 0)
        cy = bh / 2
        box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
        return self.bg.resize((W, H), Image.BILINEAR, box=box)

    def frame(self, t):
        img = self._camera(t).convert("RGBA")
        d = ImageDraw.Draw(img)
        for (x, y, ph) in self.twinkle:
            a = 0.5 + 0.5 * math.sin(t * 3 + ph)
            c = int(150 + 105 * a); s = 2 + int(a * 2)
            d.point([(x, y)], fill=(c, c, 255)); d.ellipse([x - s / 2, y - s / 2, x + s / 2, y + s / 2], fill=(c, c, 255, int(255 * a)))
        fig_x = [float(p.get("x", 0.5)) for p in self.s.get("personajes", []) if p.get("accion") != "multitud"]
        for j, ob in enumerate(self.s.get("objetos", [])):
            if ob.get("tipo") in OBJETOS:
                ox = float(ob.get("x", 0.5))
                # no tapar a los personajes: separar objeto de la figura más cercana
                if ob["tipo"] not in ("dinero", "cruces_rojas", "grafico_sube", "grafico_baja", "auto", "auto_policia", "pelota"):
                    for fx in fig_x:
                        if abs(ox - fx) < 0.22:
                            ox = fx + 0.3 if fx < 0.5 else fx - 0.3
                draw_object(img, ob["tipo"], min(0.88, max(0.12, ox)), t, self.dur, self.idx * 13 + j, ob.get("y"))
        d = ImageDraw.Draw(img)
        for j, pj in enumerate(self.s.get("personajes", [])):
            act = pj.get("accion", "quieto")
            if act not in ACCIONES: act = "quieto"
            x = float(pj.get("x", 0.5)) * W; dirn = 1 if int(pj.get("direccion", 1)) >= 0 else -1
            h = 440 * float(pj.get("escala", 1.0))
            if act == "multitud":
                rr = random.Random(self.idx * 31 + j)
                for m in range(14):
                    mx = W * (m + 0.5) / 14 + rr.uniform(-20, 20)
                    draw_figure(d, mx, GROUND + 10, 190 * rr.uniform(0.85, 1.1),
                                "celebrar" if rr.random() < 0.5 else "quieto", t, rr.random(), rr.choice([1, -1]))
                continue
            if act in ("caminar", "correr"):
                speed = (120 if act == "caminar" else 300) * dirn
                x = (x + speed * t) % (W + 200) - 100 if abs(speed * self.dur) > W * 0.6 else x + speed * t
            draw_figure(d, x, GROUND, h, act, t, phase=j * 0.37, direction=dirn)
        if self.s.get("numero"):
            n = int(self.s["numero"]); k = min(1.0, (t / max(self.dur * 0.7, 0.3)))
            if 1800 <= n <= 2100:            # años: se muestran fijos, sin separador
                txt = str(n)
            else:
                val = int(n * (1 - (1 - k) ** 3))
                txt = f"{val:,}".replace(",", ".")
            f = font(150); tw = d.textlength(txt, font=f)
            cy = 640
            d.rounded_rectangle([W / 2 - tw / 2 - 30, cy - 95, W / 2 + tw / 2 + 30, cy + 95], 24, outline=WHITE, width=6)
            d.text((W / 2, cy), txt, font=f, fill=WHITE, anchor="mm")
        return img


# ═══════════════════════════ SUBTÍTULOS ESTILO REEL ═══════════════════════════
def group_words(words, n=3, breaks=None):
    """words: [(texto, inicio, fin)] → grupos de ≤n palabras; nunca cruzan una frase/escena (breaks = índices)."""
    groups, cur = [], []
    breaks = set(breaks or [])
    for i, w in enumerate(words):
        if cur and (len(cur) == n or i in breaks or cur[-1][0].endswith((".", "?", "!"))):
            groups.append((cur, cur[0][1], cur[-1][2])); cur = []
        cur.append(w)
    if cur:
        groups.append((cur, cur[0][1], cur[-1][2]))
    for i in range(len(groups) - 1):          # que cada grupo dure hasta el siguiente
        c, s, e = groups[i]; groups[i] = (c, s, max(e, groups[i + 1][1]))
    return groups

def draw_captions(img, groups, t, y=390):
    cur = next((g for g in groups if g[1] <= t < g[2] + 0.05), None)
    if not cur: return
    d = ImageDraw.Draw(img)
    chunk = cur[0]
    for size in (84, 74, 64, 56):
        fb, fr = font(size, True), font(size, False)
        widths = [d.textlength(wd, font=fb) for wd, _, _ in chunk]
        gap = size * 0.32
        total = sum(widths) + gap * (len(chunk) - 1)
        if total < W - 120: break
    x = W / 2 - total / 2
    for (wd, s, e), wdt in zip(chunk, widths):
        active = s <= t
        current = active and (t < e + 0.02 or (wd, s, e) == chunk[-1] and t < cur[2])
        if current:
            pad = 12
            d.rounded_rectangle([x - pad, y - size * 0.62, x + wdt + pad, y + size * 0.62], 10, outline=WHITE, width=5)
            d.text((x, y), wd, font=fb, fill=WHITE, anchor="lm")
        else:
            d.text((x, y), wd, font=fr, fill=WHITE if active else GRAY_TXT, anchor="lm")
        x += wdt + gap


def draw_watermark(img, text="@iaaldia.cl"):
    d = ImageDraw.Draw(img)
    d.text((W / 2, 1640), text, font=font(34, False), fill=(200, 205, 225, 150), anchor="mm")
