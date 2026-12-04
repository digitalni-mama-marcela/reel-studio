"""Ozdoby a prezentace screenshotů pro slidy karuselu. Kreslí jen Pillow a numpy, nic se nestahuje.

  A  ručně kreslené značky:  kolecko, podtrzeni, fix, sipka, jiskra, fajfka, krizek (kreslí do obrázku, vrátí ho)
  B  papír a nálepky:        paska, lepici_papirek, stitek, pilulka (vrátí RGBA k vložení)
  C  screenshot a fotka:     karta, naklon, polaroid, okno_aplikace, telefon (vrátí RGBA), skleneny_panel, lupa
                             (kreslí přímo do pozadí a vrátí ho)
  D  karta_poznamky:         obecná bílá karta poznámky nebo příspěvku

Velikosti jsou v px výsledného kreslení. Kdo kreslí slide ve dvojnásobku (karusel_kresba, N = 2), předá dvojnásobné
velikosti a meritko=2 (stíny a odsazení se řídí meritkem, aby byl stín na celém slidu stejný). Tvary se kreslí
4x větší a zmenšují (hladké hrany), písmo se kreslí v cílové velikosti (ostré). Světlo je vždycky shora: stín padá
jen dolů. Náhoda roztřesené ruky je řízená `seed`: stejný seed = stejný obrázek.

Obrázek se nikdy nezvětší víc než 2x (text ve screenshotu by se rozmazal). Když by to bylo potřeba, výsledek je
menší, než se chtělo. Vrácené RGBA mají průhledné okraje rovnoměrně kolem, takže se vkládají na střed;
`obr.info["obsah"]` (x0, y0, x1, y1) říká, kde je samotná karta bez stínu.

Žádné logo ani vzhled skutečné aplikace: jen obecné tvary (okno se třemi tečkami, šedá hlavička, kolečko s iniciálou).
"""
import math
import sys
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from . import karusel_video, titulky

SS = 4                              # tvary se kreslí 4x větší a zmenší (hladké hrany)
NEJVIC_ZVETSENI = 2.0               # screenshot ani fotku nikdy nezvětšit víc než 2x
# stín při meritko=1 (slide 1080 px na šířku): (posun dolů, rozmazání, síla). Dvě vrstvy: měkký a kontaktní.
STIN_MEKKY = (16, 26, 0.20)
STIN_KONTAKT = (3, 5, 0.16)
BARVA_STINU = (24, 18, 26)
PAPIR = (251, 250, 246)             # bílá fotky, papírku a karty (lehce teplá, ne čistá bílá)
MESICE = ("ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října",
          "listopadu", "prosince")
CESKE_ZNAKY = "ěščřžýáíéúůťďňĚŠČŘŽÝÁÍÉÚŮŤĎŇ"


# ------------------------------------------------------------------ drobnosti
def _barva(c):
    """(r, g, b) z hex řetězce (#RGB, #RRGGBB, #RRGGBBAA) nebo n-tice."""
    if isinstance(c, str):
        h = c.strip().lstrip("#")
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(int(v) for v in c[:3])


def _mix(a, b, t):
    a, b = _barva(a), _barva(b)
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _jas(c):
    r, g, b = _barva(c)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


def _obr(x):
    """Obrázek z PIL obrázku, ImageDraw (kreslí se do jeho obrázku) nebo cesty."""
    if isinstance(x, ImageDraw.ImageDraw):
        return x._image
    if isinstance(x, Image.Image):
        return x
    with Image.open(x) as im:
        return im.copy()


@lru_cache(maxsize=64)
def _pismo_cache(soubor, velikost, varianta):
    return titulky.pismo(soubor, velikost, varianta)


def _pismo(p, velikost=None, varianta=None):
    """Písmo: FreeTypeFont, n-tice (soubor, velikost[, varianta]) nebo název souboru v balicek/pisma."""
    if isinstance(p, ImageFont.FreeTypeFont):
        return p
    if isinstance(p, (tuple, list)):
        return _pismo_cache(p[0], int(p[1]), p[2] if len(p) > 2 else None)
    if isinstance(p, str):
        return _pismo_cache(p, int(velikost or 40), varianta)
    return _pismo_cache("Inter-wght.ttf", int(velikost or 40), varianta or "Medium")


def _ui(velikost, varianta="Regular"):
    """Písmo rozhraní (Inter): hlavičky, jména, data."""
    return _pismo_cache("Inter-wght.ttf", max(6, int(round(velikost))), varianta)


def _tucne(f):
    """Tučná varianta téhož písma (u proměnného písma), jinak totéž písmo."""
    try:
        t = ImageFont.truetype(f.path, f.size)
        for jmeno in (b"Bold", b"SemiBold", b"ExtraBold"):
            if jmeno in t.get_variation_names():
                t.set_variation_by_name(jmeno.decode())
                return t
    except Exception:
        pass
    return f


def chybejici_znaky(pismo, text):
    """Znaky textu, pro které písmo nemá glyf (nakreslilo by prázdný čtverec). Mezery se nepočítají."""
    f = _pismo(pismo)

    def otisk(z):
        im = Image.new("L", (f.size * 3, f.size * 3), 0)
        ImageDraw.Draw(im).text((f.size, f.size), z, font=f, fill=255)
        return im.tobytes()

    nic = otisk("\U0010FFFD")
    chybi = []
    for z in dict.fromkeys(text):
        if z.isspace():
            continue
        o = otisk(z)
        if o == nic or not any(o):
            chybi.append(z)
    return chybi


def _sum(rng, u, amp, frekv=(0.6, 2.5), n=3):
    """Hladký náhodný průběh (součet sinusovek), zhruba v rozsahu -amp..amp. u: pole 0..1 (nebo víc)."""
    u = np.asarray(u, dtype=np.float64)
    out = np.zeros_like(u)
    for _ in range(n):
        f, faze, a = rng.uniform(*frekv), rng.uniform(0, 2 * math.pi), rng.uniform(0.5, 1.0)
        out += a * np.sin(2 * math.pi * f * u + faze)
    return out * (amp / n) * 1.5


def _profil(u, tloustka, rng, nabeh=0.06, dobeh=0.18, konec=0.45, kolisani=0.10):
    """Tlak pera podél tahu: rychlý náběh, slábnoucí konec, drobné kolísání."""
    a = np.clip(u / max(nabeh, 1e-6), 0, 1)
    a = 0.6 + 0.4 * np.sin(a * math.pi / 2)
    b = np.clip((1 - u) / max(dobeh, 1e-6), 0, 1)
    b = konec + (1 - konec) * np.sin(b * math.pi / 2)
    return tloustka * a * b * (1 + _sum(rng, u, kolisani, (1.0, 4.0)))


def _prevzorkuj(body, sirky, krok):
    """Lomená čára rovnoměrně po `krok` (stejné jednotky jako body), šířky se dopočítají."""
    body = np.asarray(body, dtype=np.float64)
    sirky = np.asarray(sirky, dtype=np.float64)
    d = np.hypot(*np.diff(body, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(d)])
    n = max(2, int(math.ceil(s[-1] / max(krok, 1e-6))) + 1)
    t = np.linspace(0.0, s[-1], n)
    return (np.stack([np.interp(t, s, body[:, 0]), np.interp(t, s, body[:, 1])], axis=1), np.interp(t, s, sirky))


def _otoc(body, stred, uhel_st):
    a = math.radians(uhel_st)
    c, s = math.cos(a), math.sin(a)
    p = np.asarray(body, dtype=np.float64) - stred
    return np.stack([p[:, 0] * c - p[:, 1] * s, p[:, 0] * s + p[:, 1] * c], axis=1) + stred


def _bezier(body, n):
    """Bézierova křivka libovolného stupně (de Casteljau), n bodů."""
    p = np.asarray(body, dtype=np.float64)
    u = np.linspace(0.0, 1.0, n)[:, None]
    k = len(p) - 1
    out = np.zeros((n, 2))
    for i, b in enumerate(p):
        out += math.comb(k, i) * (u ** i) * ((1 - u) ** (k - i)) * b
    return out


def _poloz_masku(img, maska, xy, barva, alfa=1.0):
    """Vybarví masku (L) barvou do obrázku na pozici xy (smí přesahovat okraj). Mění obrázek na místě."""
    if alfa < 1.0:
        maska = maska.point(lambda v: int(round(v * alfa)))
    x, y = int(xy[0]), int(xy[1])
    cx0, cy0 = max(0, -x), max(0, -y)
    cx1, cy1 = min(maska.width, img.width - x), min(maska.height, img.height - y)
    if cx1 <= cx0 or cy1 <= cy0:
        return img
    maska = maska.crop((cx0, cy0, cx1, cy1))
    dx, dy = x + cx0, y + cy0
    if img.mode == "RGBA":
        v = Image.new("RGBA", maska.size, _barva(barva) + (255,))
        v.putalpha(maska)
        img.alpha_composite(v, (dx, dy))
    else:
        img.paste(_barva(barva), (dx, dy, dx + maska.width, dy + maska.height), maska)
    return img


def vloz(img, rgba, xy=None, stred=None):
    """Vloží RGBA kousek do obrázku (RGB i RGBA, na místě; smí přesahovat okraj). stred = vložit středem na bod."""
    img = _obr(img)
    if stred is not None:
        xy = (int(round(stred[0] - rgba.width / 2)), int(round(stred[1] - rgba.height / 2)))
    x, y = int(xy[0]), int(xy[1])
    cx0, cy0 = max(0, -x), max(0, -y)
    cx1, cy1 = min(rgba.width, img.width - x), min(rgba.height, img.height - y)
    if cx1 <= cx0 or cy1 <= cy0:
        return img
    kus = rgba.crop((cx0, cy0, cx1, cy1)).convert("RGBA")
    if img.mode == "RGBA":
        img.alpha_composite(kus, (x + cx0, y + cy0))
    else:
        img.paste(kus, (x + cx0, y + cy0), kus)
    return img


def _vykresli(img, tahy, barva, alfa=1.0):
    """Nakreslí ručně vedené tahy. tahy: [(body Nx2, šířky N)] v px obrázku. Kreslí se 4x větší a zmenší."""
    img = _obr(img)
    r = max(float(np.max(s)) for _, s in tahy) / 2 + 2
    vse = np.concatenate([np.asarray(b, dtype=np.float64) for b, _ in tahy])
    x0, y0 = int(math.floor(vse[:, 0].min() - r)), int(math.floor(vse[:, 1].min() - r))
    x1, y1 = int(math.ceil(vse[:, 0].max() + r)), int(math.ceil(vse[:, 1].max() + r))
    m = Image.new("L", ((x1 - x0) * SS, (y1 - y0) * SS), 0)
    d = ImageDraw.Draw(m)
    for body, sirky in tahy:
        p = (np.asarray(body, dtype=np.float64) - (x0, y0)) * SS
        w = np.maximum(np.asarray(sirky, dtype=np.float64) * SS / 2, 0.6 * SS)
        p, w = _prevzorkuj(p, w, max(0.75, 0.22 * float(np.min(w))))
        for (x, y), rr in zip(p, w):
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
    return _poloz_masku(img, m.reduce(SS), (x0, y0), barva, alfa)


def _rozmaz(maska, sigma):
    """Gaussovo rozmazání; velké se dělá na zmenšenině (rychlé, výsledek stejný)."""
    if sigma <= 0:
        return maska
    if sigma <= 6:
        return maska.filter(ImageFilter.GaussianBlur(sigma))
    k = max(2, int(sigma / 3))
    mala = maska.resize((max(1, maska.width // k), max(1, maska.height // k)), Image.BOX)
    mala = mala.filter(ImageFilter.GaussianBlur(sigma / k))
    return mala.resize(maska.size, Image.BILINEAR)


def _okraj_stinu(meritko, sila=1.0):
    p, r, _ = STIN_MEKKY
    return int(math.ceil((p + 2.6 * r) * meritko * max(0.5, sila)))


def _stin(alfa, meritko=1.0, sila=1.0, okraj=None):
    """Maska stínu (L) pro tvar s alfou `alfa`, posunutá dolů, v plátně s okrajem `okraj` kolem."""
    M = _okraj_stinu(meritko, sila) if okraj is None else okraj
    W, H = alfa.width + 2 * M, alfa.height + 2 * M
    celkem = np.zeros((H, W), dtype=np.float32)
    for posun, rozm, s in (STIN_MEKKY, STIN_KONTAKT):
        v = Image.new("L", (W, H), 0)
        v.paste(alfa, (M, M + int(round(posun * meritko * sila))))
        a = np.asarray(_rozmaz(v, rozm * meritko * max(0.5, sila)), dtype=np.float32) / 255 * min(1.0, s * sila)
        celkem = 1 - (1 - celkem) * (1 - a)
    return Image.fromarray((celkem * 255).clip(0, 255).astype(np.uint8), "L"), M


def se_stinem(rgba, meritko=1.0, sila=1.0):
    """Kousek s měkkým stínem (světlo shora). Okraje jsou kolem rovnoměrné, kousek je přesně uprostřed."""
    rgba = rgba.convert("RGBA")
    maska, M = _stin(rgba.getchannel("A"), meritko, sila)
    out = Image.new("RGBA", maska.size, BARVA_STINU + (0,))
    out.putalpha(maska)
    out.alpha_composite(rgba, (M, M))
    out.info["obsah"] = (M, M, M + rgba.width, M + rgba.height)
    return out


def _zaobleny(w, h, polomer):
    return karusel_video._zaobleny((int(w), int(h)), max(0.0, float(polomer)), SS)


def _prstenec(w, h, polomer, tloustka):
    """Maska lemu tloušťky `tloustka` uvnitř zaobleného obdélníku (hladká)."""
    s = SS
    m = Image.new("L", (int(w) * s, int(h) * s), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=max(0, polomer * s), fill=255)
    t = tloustka * s
    d.rounded_rectangle((t, t, w * s - 1 - t, h * s - 1 - t), radius=max(0, (polomer - tloustka) * s), fill=0)
    return m.reduce(s)


def _zmen(im, velikost):
    """Zmenšení nebo zvětšení screenshotu s ohledem na čitelnost textu."""
    w, h = int(velikost[0]), int(velikost[1])
    if (w, h) == im.size:
        return im.copy()
    s = w / im.width
    out = im.resize((w, h), Image.LANCZOS, reducing_gap=3.0 if s < 0.5 else None)
    if s < 0.7:                      # silné zmenšení: jemné doostření, ať drobný text nezešedne
        out = out.filter(ImageFilter.UnsharpMask(radius=0.8, percent=40, threshold=2))
    return out


def _meritko_obrazku(im_w, im_h, max_w, max_h):
    return min(max_w / im_w, max_h / im_h, NEJVIC_ZVETSENI)


# ================================================================== A. ručně kreslené značky
def kolecko(img, box, barva, tloustka=6, seed=0, smycky=1.1, presah=0.12):
    """Ručně nakreslené kolečko kolem slova (box = x0, y0, x1, y1 textu). Lehce přetáhne, 1,1 otočky, roztřesené."""
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = [float(v) for v in box]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = x1 - x0, y1 - y0
    rx = w / 2 * (1 + presah * 0.6) + h * 0.26 + tloustka
    ry = h / 2 * (1.45 + presah) + tloustka
    n = int(max(240, 2 * math.pi * max(rx, ry) * smycky / 1.2))
    u = np.linspace(0.0, 1.0, n)
    smer = 1 if rng.uniform() < 0.7 else -1
    th0 = rng.uniform(-2.5, -2.0) if smer > 0 else rng.uniform(-1.2, -0.7)    # začíná vlevo nebo vpravo nahoře
    th = th0 + smer * 2 * math.pi * smycky * u
    spir = 1 + rng.uniform(0.05, 0.09) * (u - 0.35) * (1 if rng.uniform() < 0.5 else -1)   # konec nepadne na začátek
    vlna = 1 + _sum(rng, u * smycky, 0.03, (1.0, 2.6))
    vejce = 1 + rng.uniform(0.02, 0.05) * np.sin(th + rng.uniform(0, 2 * math.pi))      # jedna strana bříškatější
    px = cx + rx * spir * vlna * vejce * np.cos(th)
    py = cy + ry * spir * vlna * np.sin(th)
    body = _otoc(np.stack([px, py], axis=1), (cx, cy), rng.uniform(-4.0, 4.0))
    sirky = _profil(u, tloustka, rng, nabeh=0.03, dobeh=0.10, konec=0.35, kolisani=0.18)
    return _vykresli(img, [(body, sirky)], barva)


def _cara(rng, x0, x1, y, tloustka, sklon=None, vlnitost=0.35):
    L = max(1.0, x1 - x0)
    n = int(max(60, L / 2))
    u = np.linspace(0.0, 1.0, n)
    sklon = rng.uniform(-0.012, 0.012) if sklon is None else sklon
    yy = y + sklon * L * (u - 0.5) + _sum(rng, u, tloustka * vlnitost, (0.5, 1.8)) \
        - 0.6 * tloustka * np.sin(u * math.pi) * rng.uniform(0, 1)            # mírný oblouk jako od zápěstí
    return np.stack([x0 + L * u, yy], axis=1), u


def podtrzeni(img, x0, x1, y, barva, tloustka=5, druh="vlnka", seed=0):
    """Ručně nakreslené podtržení od x0 do x1 na výšce y. druh: vlnka, swoosh, dvojite, fix."""
    rng = np.random.default_rng(seed)
    x0, x1, y, t = float(x0), float(x1), float(y), float(tloustka)
    L = max(1.0, x1 - x0)
    if druh == "fix":
        return _pas(img, x0 - t * 0.6, x1 + t * 0.6, y, t * 3.2, barva, 0.85, rng, sklon=rng.uniform(-0.01, 0.01))
    if druh == "vlnka":
        n = int(max(120, L))
        u = np.linspace(0.0, 1.0, n)
        vln = max(t * 7.0, 14.0)
        amp = max(t * 1.1, 3.0) * (1 + _sum(rng, u, 0.15))
        xx = x0 + L * u
        yy = y + amp * np.sin(2 * math.pi * (xx - x0) / vln + rng.uniform(0, 1)) + rng.uniform(-0.01, 0.01) * L * (u - .5)
        body = np.stack([xx + _sum(rng, u, t * 0.25), yy], axis=1)
        return _vykresli(img, [(body, _profil(u, t, rng, dobeh=0.12, konec=0.5))], barva)
    if druh == "swoosh":
        h = max(t * 2.2, L * 0.07)
        b = _bezier([(x0 - 0.02 * L, y + 0.2 * h), (x0 + 0.35 * L, y + 0.9 * h), (x0 + 0.78 * L, y + 0.35 * h),
                     (x1 + 0.04 * L, y - 1.0 * h)], int(max(120, L)))
        u = np.linspace(0.0, 1.0, len(b))
        b[:, 1] += _sum(rng, u, t * 0.2)
        sirky = t * 1.35 * (0.75 + 0.25 * np.sin(np.clip(u / 0.08, 0, 1) * math.pi / 2)) * (1 - 0.82 * u ** 1.6)
        return _vykresli(img, [(b, sirky)], barva)
    if druh == "dvojite":
        b1, u1 = _cara(rng, x0 - 0.02 * L, x1 + 0.02 * L, y, t)
        b2, u2 = _cara(rng, x0 + 0.06 * L, x1 - 0.03 * L, y + t * 2.6, t)
        return _vykresli(img, [(b1, _profil(u1, t, rng)), (b2, _profil(u2, t * 0.9, rng))], barva)
    raise ValueError("neznámý druh podtržení: %s (vlnka, swoosh, dvojite, fix)" % druh)


def _pas(img, x0, x1, yc, vyska, barva, alfa, rng, sklon=0.0):
    """Tah zvýrazňovače: pás s roztřepenými konci, jemnými podélnými proužky a sytějšími konci."""
    img = _obr(img)
    L, v = max(2.0, x1 - x0), max(2.0, vyska)
    pad = v * 0.35 + abs(sklon) * L + 2
    bx0, by0 = int(math.floor(x0 - pad)), int(math.floor(yc - v / 2 - pad))
    W, H = int(math.ceil(L + 2 * pad)), int(math.ceil(v + 2 * pad))
    Ws, Hs = W * SS, H * SS
    xs = (np.arange(Ws) + 0.5) / SS + bx0                  # souřadnice v px obrázku
    ys = (np.arange(Hs) + 0.5) / SS + by0
    u = np.clip((xs - x0) / L, 0, 1)
    stred = yc + sklon * L * (u - 0.5) + _sum(rng, u, v * 0.03, (0.5, 1.5))
    horni = stred - v / 2 + _sum(rng, u, v * 0.035, (1.0, 3.0))
    dolni = stred + v / 2 + _sum(rng, u, v * 0.035, (1.0, 3.0))
    yrel = (ys - (yc - v / 2)) / v                         # 0 nahoře, 1 dole

    def roztrepeni(n):
        z = rng.normal(0, 1, n)
        k = np.ones(max(1, SS * 2)) / max(1, SS * 2)
        return np.convolve(z, k, mode="same") * v * 0.09

    nakl = math.tan(math.radians(rng.uniform(8, 18)))     # hrot fixu je šikmo seříznutý
    lev = x0 + (yrel - 0.5) * v * nakl + roztrepeni(Hs)
    prav = x1 + (yrel - 0.5) * v * nakl + roztrepeni(Hs)
    X, Y = np.meshgrid(xs, ys)
    a = np.clip((Y - horni[None, :]) * SS + 0.5, 0, 1) * np.clip((dolni[None, :] - Y) * SS + 0.5, 0, 1)
    a *= np.clip((X - lev[:, None]) * SS + 0.5, 0, 1) * np.clip((prav[:, None] - X) * SS + 0.5, 0, 1)
    proužky = 1 - 0.10 * np.clip(np.convolve(rng.uniform(0, 1, Hs), np.ones(SS) / SS, mode="same"), 0, 1)
    konce = 1 + 0.12 * (np.exp(-np.abs(X - lev[:, None]) / (v * 0.35)) + np.exp(-np.abs(prav[:, None] - X) / (v * 0.35)))
    a = np.clip(a * proužky[:, None] * konce * alfa, 0, 1)
    m = Image.fromarray((a * 255).astype(np.uint8), "L").reduce(SS)
    return _poloz_masku(img, m, (bx0, by0), barva)


def fix(img, box, barva, alfa=0.45, seed=0):
    """Tah zvýrazňovače za textem (kreslí se před textem). O kus vyšší a delší než text, konce roztřepené."""
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = [float(c) for c in box]
    h = y1 - y0
    return _pas(img, x0 - h * 0.14, x1 + h * 0.18, (y0 + y1) / 2 + h * 0.04, h * 1.14, barva, alfa, rng,
                sklon=rng.uniform(-0.015, 0.01))


def sipka(img, start, cil, barva, tloustka=5, ohnuti=0.3, seed=0, hrot=None):
    """Zahnutá ručně kreslená šipka ze `start` do `cil` (hrot je na cíli). ohnuti: + doleva, - doprava, 0 rovná."""
    rng = np.random.default_rng(seed)
    P0, P2 = np.array(start, dtype=np.float64), np.array(cil, dtype=np.float64)
    d = P2 - P0
    L = max(1.0, float(np.hypot(*d)))
    nrm = np.array([d[1], -d[0]]) / L
    P1 = (P0 + P2) / 2 + nrm * ohnuti * L * 0.5 + d * rng.uniform(-0.08, 0.08)
    n = int(max(80, L / 1.5))
    b = _bezier([P0, P1, P2], n)
    u = np.linspace(0.0, 1.0, n)
    b += nrm[None, :] * (_sum(rng, u, tloustka * 0.35, (0.8, 2.0)) * np.sin(u * math.pi))[:, None]
    tahy = [(b, _profil(u, tloustka, rng, nabeh=0.04, dobeh=0.08, konec=0.75))]
    smer = P2 - b[int(n * 0.9)]
    smer /= max(1e-9, float(np.hypot(*smer)))
    delka = float(hrot) if hrot else min(max(tloustka * 4.5, L * 0.13), L * 0.4)
    for znam in (1, -1):
        a = math.radians(rng.uniform(25, 33)) * znam
        c, s = math.cos(a), math.sin(a)
        zpet = -np.array([smer[0] * c - smer[1] * s, smer[0] * s + smer[1] * c])
        k = P2 + zpet * delka * rng.uniform(0.88, 1.08)
        ohyb = (P2 + k) / 2 + np.array([zpet[1], -zpet[0]]) * znam * delka * 0.06
        m = 40
        hb = _bezier([P2 + smer * tloustka * 0.2, ohyb, k], m)
        hu = np.linspace(0.0, 1.0, m)
        tahy.append((hb, tloustka * (1.0 - 0.45 * hu)))
    return _vykresli(img, tahy, barva)


def jiskra(img, stred, velikost, barva, druh="hvezda", seed=0):
    """Malá jiskra: čtyřcípá hvězdička s prohnutými stranami. druh="dvojita" přidá menší jiskru vedle."""
    img = _obr(img)
    rng = np.random.default_rng(seed)

    def hvezda(cx, cy, R):
        t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
        p = 2.4
        x = np.sign(np.cos(t)) * np.abs(np.cos(t)) ** p * R * 0.82
        y = np.sign(np.sin(t)) * np.abs(np.sin(t)) ** p * R
        return np.stack([x + cx, y + cy], axis=1)

    cx, cy = float(stred[0]), float(stred[1])
    R = float(velikost) / 2
    tvary = [hvezda(cx, cy, R)]
    if druh == "dvojita":
        a = rng.uniform(-0.9, -0.5)
        tvary.append(hvezda(cx + math.cos(a) * R * 1.35, cy + math.sin(a) * R * 1.35, R * 0.42))
    vse = np.concatenate(tvary)
    x0, y0 = int(math.floor(vse[:, 0].min())) - 2, int(math.floor(vse[:, 1].min())) - 2
    x1, y1 = int(math.ceil(vse[:, 0].max())) + 2, int(math.ceil(vse[:, 1].max())) + 2
    m = Image.new("L", ((x1 - x0) * SS, (y1 - y0) * SS), 0)
    d = ImageDraw.Draw(m)
    for tv in tvary:
        d.polygon([tuple(v) for v in (tv - (x0, y0)) * SS], fill=255)
    return _poloz_masku(img, m.reduce(SS), (x0, y0), barva)


def fajfka(img, box, barva, tloustka=None, seed=0):
    """Ručně nakreslená fajfka v boxu (x0, y0, x1, y1)."""
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = [float(c) for c in box]
    w, h = x1 - x0, y1 - y0
    t = float(tloustka) if tloustka else max(2.0, 0.12 * min(w, h))
    j = lambda s: rng.uniform(-s, s)  # noqa: E731
    A = (x0 + 0.04 * w + j(0.03 * w), y0 + 0.52 * h + j(0.04 * h))
    B = (x0 + 0.36 * w + j(0.03 * w), y0 + 0.92 * h)
    C = (x1 - 0.02 * w + j(0.02 * w), y0 + 0.04 * h + j(0.04 * h))
    k1 = _bezier([A, (x0 + 0.22 * w, y0 + 0.70 * h), B], 40)
    k2 = _bezier([B, (x0 + 0.52 * w, y0 + 0.55 * h), (x0 + 0.70 * w, y0 + 0.22 * h), C], 80)
    body = np.concatenate([k1, k2[1:]])
    u = np.linspace(0.0, 1.0, len(body))
    return _vykresli(img, [(body, _profil(u, t, rng, nabeh=0.10, dobeh=0.25, konec=0.35))], barva)


def krizek(img, box, barva, tloustka=None, seed=0):
    """Ručně nakreslený křížek v boxu (x0, y0, x1, y1): dva lehce prohnuté tahy."""
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = [float(c) for c in box]
    w, h = x1 - x0, y1 - y0
    t = float(tloustka) if tloustka else max(2.0, 0.12 * min(w, h))
    tahy = []
    for (a, b) in (((x0 + 0.08 * w, y0 + 0.06 * h), (x1 - 0.04 * w, y1 - 0.08 * h)),
                   ((x1 - 0.10 * w, y0 + 0.04 * h), (x0 + 0.06 * w, y1 - 0.02 * h))):
        a = np.array(a) + rng.uniform(-0.03, 0.03, 2) * (w, h)
        b = np.array(b) + rng.uniform(-0.03, 0.03, 2) * (w, h)
        d = b - a
        stred = (a + b) / 2 + np.array([d[1], -d[0]]) * rng.uniform(-0.08, 0.08)
        body = _bezier([a, stred, b], 60)
        u = np.linspace(0.0, 1.0, 60)
        tahy.append((body, _profil(u, t, rng, nabeh=0.08, dobeh=0.25, konec=0.4)))
    return _vykresli(img, tahy, barva)


# ================================================================== B. papír a nálepky
def _sum_obrazek(w, h, rng, sila, rozmazani=0.6):
    """Jemná zrnitost papíru (pole w x h, střed 0)."""
    z = rng.normal(0, 1, (h, w)).astype(np.float32)
    im = Image.fromarray(((z * 40) + 128).clip(0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(rozmazani))
    return (np.asarray(im, dtype=np.float32) - 128) / 40 * sila


def paska(sirka, vyska, barva, alfa=0.55, seed=0, vzor=None):
    """Průsvitná washi páska s natrženými konci. vzor: None, "pruhy" (šikmé proužky), "tecky". Vrátí RGBA."""
    rng = np.random.default_rng(seed)
    w, h = max(8, int(sirka)), max(4, int(vyska))
    Ws, Hs = w * SS, h * SS
    hloubka = max(2.0, h * 0.09) * SS

    def zuby():
        n = max(4, int(h / max(3.0, h * 0.12)))
        yy = np.linspace(0, Hs, n + 1)
        xx = rng.uniform(0.15, 1.0, n + 1) * hloubka
        xx[::2] *= 0.35
        jemne = np.convolve(rng.normal(0, 1, Hs), np.ones(SS) / SS, mode="same") * SS * 0.35
        return np.interp(np.arange(Hs), yy, xx) + jemne

    lev, prav = zuby(), Ws - zuby()
    X = np.arange(Ws)[None, :] + 0.5
    a = np.clip(X - lev[:, None], 0, 1) * np.clip(prav[:, None] - X, 0, 1)
    maska = Image.fromarray((a * 255).astype(np.uint8), "L").reduce(SS)
    zakl = np.array(_barva(barva), dtype=np.float32)
    rgb = np.ones((h, w, 3), np.float32) * zakl
    rgb *= (1 + _sum_obrazek(w, h, rng, 0.035))[:, :, None]                    # vlákna papíru
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    rgb *= 1 + 0.05 * (0.5 - np.abs(y - 0.45))                                   # jemný lesk uprostřed
    alfa_pole = np.full((h, w), float(alfa), np.float32)
    alfa_pole[:max(1, h // 30)] *= 1.25                                         # hrany pásky trochu sytější
    alfa_pole[-max(1, h // 30):] *= 1.25
    if vzor in ("pruhy", "tecky"):
        svetla = np.array(_mix(barva, (255, 255, 255), 0.55), np.float32)
        Y, Xg = np.mgrid[0:h, 0:w].astype(np.float32)
        if vzor == "pruhy":
            perioda = max(6.0, h * 0.42)
            f = ((Xg + Y) % perioda) / perioda
            v = np.clip((np.abs(f - 0.5) - 0.25) * perioda * 0.6, 0, 1)[:, :, None]   # vyhlazené hrany proužků
        else:
            krok = max(6.0, h * 0.34)
            dx = (Xg % krok) - krok / 2
            dy = ((Y + (Xg // krok % 2) * krok / 2) % krok) - krok / 2
            v = np.clip(krok * 0.18 - np.hypot(dx, dy) + 0.5, 0, 1)[:, :, None]
        rgb = rgb * (1 - v) + svetla * v
    out = Image.fromarray(rgb.clip(0, 255).astype(np.uint8), "RGB").convert("RGBA")
    a2 = np.asarray(maska, np.float32) / 255 * np.clip(alfa_pole, 0, 1)
    out.putalpha(Image.fromarray((a2 * 255).astype(np.uint8), "L"))
    return out


def _zalom(text, f, sirka):
    """Zalomí text do řádků široké nejvýš `sirka` px (\\n = nový řádek, prázdný řádek zůstane)."""
    radky = []
    for odstavec in str(text).split("\n"):
        slova, radek = odstavec.split(), ""
        if not slova:
            radky.append("")
            continue
        for s in slova:
            zkus = (radek + " " + s).strip()
            if radek and f.getlength(zkus) > sirka:
                radky.append(radek)
                radek = s
            else:
                radek = zkus
        radky.append(radek)
    return radky


def lepici_papirek(sirka, vyska, barva, uhel=0.0, seed=0, meritko=1.0, text=None, pismo=None, barva_textu=None):
    """Lepicí papírek s měkkým stínem a lehce odchlípnutým spodkem (stín dole hlubší). Vrátí RGBA (natočené o uhel,
    kladný po směru hodinových ručiček). Volitelně text psaný rukou (Caveat), zalomený na šířku."""
    rng = np.random.default_rng(seed)
    w, h = int(sirka), int(vyska)
    zakl = np.array(_barva(barva), np.float32)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    svetlo = 1 - 0.035 * np.clip(1 - y / 0.13, 0, 1) ** 0.5           # lepicí proužek nahoře o chlup tmavší
    svetlo = svetlo + 0.05 * np.clip((y - 0.55) / 0.45, 0, 1) ** 1.5 * (0.6 + 0.4 * x)   # odchlípnutý spodek chytá světlo
    svetlo = svetlo - 0.05 * np.exp(-((1 - y) / 0.025) ** 2)              # tenký stín na spodní hraně ohybu
    svetlo = svetlo * (1 + _sum_obrazek(w, h, rng, 0.012))
    rgb = (zakl[None, None, :] * svetlo[:, :, None]).clip(0, 255).astype(np.uint8)
    papir = Image.fromarray(rgb, "RGB").convert("RGBA")
    papir.putalpha(_zaobleny(w, h, max(1.0, 0.008 * w)))
    if text:
        f = _pismo(pismo) if pismo else _pismo_cache("Caveat-wght.ttf", max(10, int(h * 0.13)), "Bold")
        ink = _barva(barva_textu) if barva_textu else _mix(barva, (30, 26, 30), 0.82)
        okraj = int(w * 0.1)
        d = ImageDraw.Draw(papir)
        yy = int(h * 0.16)
        for r in _zalom(text, f, w - 2 * okraj):
            d.text((okraj, yy), r, font=f, fill=ink + (255,))
            yy += int(f.size * 1.12)
    # stín: nahoře u papírku těsně, dole (odchlípnuto) dál a měkčeji
    M = _okraj_stinu(meritko) + int(8 * meritko)
    W, H = w + 2 * M, h + 2 * M
    s = Image.new("L", (W * 2, H * 2), 0)
    roztah = 4 * meritko
    ImageDraw.Draw(s).polygon([((M + 1) * 2, (M + 2 * meritko) * 2), ((M + w - 1) * 2, (M + 2 * meritko) * 2),
                               ((M + w + roztah) * 2, (M + h + 12 * meritko) * 2), ((M - roztah) * 2, (M + h + 12 * meritko) * 2)],
                              fill=255)
    s = s.resize((W, H), Image.LANCZOS)
    grad = np.clip(np.linspace(-0.2, 1.0, H, dtype=np.float32), 0, 1)[:, None] * 0.75 + 0.25
    s = Image.fromarray((np.asarray(s, np.float32) * grad).astype(np.uint8), "L")
    s = _rozmaz(s, 12 * meritko).point(lambda v: int(v * 0.42))
    kontakt = Image.new("L", (W, H), 0)
    kontakt.paste(papir.getchannel("A"), (M, M + int(round(1.5 * meritko))))
    kontakt = _rozmaz(kontakt, 2.5 * meritko).point(lambda v: int(v * 0.18))
    stin = ImageChops.lighter(s, kontakt)
    out = Image.new("RGBA", (W, H), BARVA_STINU + (0,))
    out.putalpha(stin)
    if uhel:
        out = naklon(out, uhel)
        cely = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cely.alpha_composite(papir, (M, M))
        cely = naklon(cely, uhel)
        out.alpha_composite(cely)
        return out
    out.alpha_composite(papir, (M, M))
    out.info["obsah"] = (M, M, M + w, M + h)
    return out


def stitek(text, pismo, barva_pozadi, barva_textu, okraj=5, stin_posun=10, polomer=14, barva_okraje=None,
           odsazeni=None):
    """Neobrutalistický štítek: tlustý obrys a tvrdý posunutý stín bez rozmazání (dolů vpravo). Vrátí RGBA
    velikosti štítek + stin_posun; info["obsah"] = samotný štítek (bez stínu)."""
    f = _pismo(pismo)
    if barva_okraje is None:
        barva_okraje = barva_textu if _jas(barva_textu) < 0.25 else (20, 18, 20)
    cap = -f.getbbox("H", anchor="ls")[1]
    tw = f.getlength(text)
    px = odsazeni if odsazeni is not None else f.size * 0.7
    py = f.size * 0.5
    w = int(round(tw + 2 * px + 2 * okraj))
    h = int(round(cap + 2 * py + 2 * okraj))
    sp = int(round(stin_posun))
    W, H = w + sp, h + sp
    m_stin = Image.new("L", (W * SS, H * SS), 0)
    m_obrys = Image.new("L", (W * SS, H * SS), 0)
    m_vypln = Image.new("L", (W * SS, H * SS), 0)
    R = min(polomer, h / 2) * SS
    ImageDraw.Draw(m_stin).rounded_rectangle((sp * SS, sp * SS, (sp + w) * SS - 1, (sp + h) * SS - 1), radius=R, fill=255)
    ImageDraw.Draw(m_obrys).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=R, fill=255)
    o = okraj * SS
    ImageDraw.Draw(m_vypln).rounded_rectangle((o, o, w * SS - 1 - o, h * SS - 1 - o), radius=max(0, R - o), fill=255)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _poloz_masku(out, m_stin.reduce(SS), (0, 0), barva_okraje)
    _poloz_masku(out, m_obrys.reduce(SS), (0, 0), barva_okraje)
    _poloz_masku(out, m_vypln.reduce(SS), (0, 0), barva_pozadi)
    ImageDraw.Draw(out).text((w / 2, h / 2 + cap / 2), text, font=f, fill=_barva(barva_textu) + (255,), anchor="ms")
    out.info["obsah"] = (0, 0, w, h)
    return out


def pilulka(text, pismo, barva_pozadi, barva_textu, odsazeni=None, tecka=None, obrys=None):
    """Pilulka (zcela zaoblený štítek). tecka = barva malé tečky před textem, obrys = (tloušťka, barva). Vrátí RGBA."""
    f = _pismo(pismo)
    cap = -f.getbbox("H", anchor="ls")[1]
    tw = f.getlength(text)
    px = odsazeni if odsazeni is not None else f.size * 0.85
    h = int(round(cap + f.size * 1.05))
    r_t = cap * 0.32
    mezera = (r_t * 2 + f.size * 0.4) if tecka else 0
    w = int(round(tw + 2 * px + mezera))
    m = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=h * SS / 2, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if obrys:
        t, b = obrys
        _poloz_masku(out, m.reduce(SS), (0, 0), b)
        m2 = Image.new("L", (w * SS, h * SS), 0)
        ImageDraw.Draw(m2).rounded_rectangle((t * SS, t * SS, (w - t) * SS - 1, (h - t) * SS - 1),
                                             radius=(h / 2 - t) * SS, fill=255)
        _poloz_masku(out, m2.reduce(SS), (0, 0), barva_pozadi)
    else:
        _poloz_masku(out, m.reduce(SS), (0, 0), barva_pozadi)
    x = px
    if tecka:
        mt = Image.new("L", (w * SS, h * SS), 0)
        cx, cy = (px + r_t) * SS, h / 2 * SS
        ImageDraw.Draw(mt).ellipse((cx - r_t * SS, cy - r_t * SS, cx + r_t * SS, cy + r_t * SS), fill=255)
        _poloz_masku(out, mt.reduce(SS), (0, 0), tecka)
        x += mezera
    ImageDraw.Draw(out).text((x, h / 2 + cap / 2), text, font=f, fill=_barva(barva_textu) + (255,), anchor="ls")
    out.info["obsah"] = (0, 0, w, h)
    return out


# ================================================================== C. screenshot a fotka
def karta(obr, max_sirka, max_vyska, polomer=None, stin=True, okraj=None, meritko=1.0):
    """Screenshot nebo fotka jako zaoblená karta s měkkým stínem. Vejde se do max_sirka x max_vyska (bez stínu),
    nikdy se nezvětší víc než 2x. okraj: None, tloušťka (jemná linka) nebo (tloušťka, barva). Vrátí RGBA."""
    im = _obr(obr).convert("RGBA")
    s = _meritko_obrazku(im.width, im.height, max_sirka, max_vyska)
    w, h = max(1, int(round(im.width * s))), max(1, int(round(im.height * s)))
    im = _zmen(im, (w, h))
    R = float(polomer) if polomer is not None else round(0.035 * min(w, h * 1.2))
    a = ImageChops.multiply(im.getchannel("A"), _zaobleny(w, h, R))
    im.putalpha(a)
    if okraj:
        t, b = (okraj, None) if isinstance(okraj, (int, float)) else okraj
        if b is None:
            b = (0, 0, 0)
            alfa = 0.14
        else:
            alfa = 1.0
        _poloz_masku(im, _prstenec(w, h, R, t), (0, 0), b, alfa)
        im.putalpha(a)
    if not stin:
        im.info["obsah"] = (0, 0, w, h)
        return im
    return se_stinem(im, meritko)


def naklon(rgba, uhel):
    """Natočení o `uhel` stupňů (kladný po směru hodinových ručiček), plátno se zvětší. Natáčí se ve dvojnásobku
    v předem vynásobené alfě: hladké hrany a žádný tmavý lem."""
    im = _obr(rgba).convert("RGBA")
    if abs(float(uhel)) < 1e-4:
        return im.copy()
    p = ImageOps.expand(im, 2, fill=(0, 0, 0, 0)).convert("RGBa")
    p = p.resize((p.width * 2, p.height * 2), Image.LANCZOS)
    p = p.rotate(-float(uhel), resample=Image.BICUBIC, expand=True)
    return p.reduce(2).convert("RGBA")


def _fotka_do_okna(im, okno_w, okno_h):
    """Ořízne fotku na poměr okna (střed) a zmenší; vrátí (obrázek, skutečná šířka, výška) bez zvětšení přes 2x."""
    pomer = okno_w / okno_h
    if im.width / im.height > pomer:
        cw, ch = im.height * pomer, im.height
    else:
        cw, ch = im.width, im.width / pomer
    x0, y0 = (im.width - cw) / 2, (im.height - ch) / 2
    vyrez = im.crop((int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch))))
    s = min(okno_w / vyrez.width, NEJVIC_ZVETSENI)
    w, h = max(1, int(round(vyrez.width * s))), max(1, int(round(vyrez.width * s / pomer)))
    return _zmen(vyrez, (w, h)), w, h


def polaroid(obr, sirka, uhel=0.0, paska=True, seed=0, meritko=1.0, pomer=1.0, popisek=None, barva_pasky="#EBD9B4"):
    """Fotka v bílém rámečku (dole širším), volitelně přilepená páskou nahoře a s popiskem psaným rukou.
    pomer = šířka/výška okna fotky (1 = čtverec). Když by se fotka zvětšila víc než 2x, je polaroid menší. Vrátí RGBA."""
    rng = np.random.default_rng(seed)
    im = _obr(obr).convert("RGB")
    bok = round(sirka * 0.055)
    foto, fw, fh = _fotka_do_okna(im, sirka - 2 * bok, (sirka - 2 * bok) / pomer)
    bok = round(fw * 0.058)
    w = fw + 2 * bok
    spodek = round(w * 0.21)
    h = bok + fh + spodek
    rgb = np.ones((h, w, 3), np.float32) * np.array(PAPIR, np.float32)
    rgb *= (1 + _sum_obrazek(w, h, rng, 0.010))[:, :, None]
    ram = Image.fromarray(rgb.clip(0, 255).astype(np.uint8), "RGB").convert("RGBA")
    ram.paste(foto, (bok, bok))
    # fotka je do papíru zapuštěná: tenká linka a jemný stín u horní hrany
    d = ImageDraw.Draw(ram)
    d.rectangle((bok - 1, bok - 1, bok + fw, bok + fh), outline=(0, 0, 0, 26))
    hloubka = max(2, int(fw * 0.012))
    stinek = np.linspace(0.16, 0, hloubka, dtype=np.float32)[:, None, None]
    pruh = np.asarray(ram.crop((bok, bok, bok + fw, bok + hloubka)).convert("RGB"), np.float32) * (1 - stinek)
    ram.paste(Image.fromarray(pruh.astype(np.uint8), "RGB"), (bok, bok))
    if popisek:
        f = _pismo_cache("Caveat-wght.ttf", max(10, int(spodek * 0.42)), "Bold")
        d.text((w / 2, bok + fh + spodek * 0.55), popisek, font=f, fill=(48, 42, 48, 255), anchor="mm")
    ram.putalpha(_zaobleny(w, h, max(1.0, w * 0.006)))
    navrch = 0
    if paska:
        p = globals()["paska"](round(w * 0.36), round(w * 0.105), barva_pasky, 0.62, seed)
        p = naklon(p, rng.uniform(-7, 7))
        navrch = p.height // 2 + 2
        cely = Image.new("RGBA", (w, h + 2 * navrch), (0, 0, 0, 0))
        cely.alpha_composite(ram, (0, navrch))
        cely.alpha_composite(p, (int(w / 2 - p.width / 2 + rng.uniform(-0.04, 0.04) * w), navrch - p.height // 2))
        ram = cely
    return se_stinem(naklon(ram, uhel), meritko)


def okno_aplikace(obr, sirka, tema="svetle", titulek="", max_vyska=None, meritko=1.0, tecky="barevne", stin=True):
    """Screenshot v obecném okně aplikace: lišta se třemi tečkami a nadpisem, zaoblené rohy, jemný lem, stín.
    tema: svetle | tmave. max_vyska ořízne dlouhý screenshot odspodu. Okno je nejvýš 2x širší než screenshot."""
    im = _obr(obr).convert("RGB")
    w = int(min(sirka, im.width * NEJVIC_ZVETSENI))
    lista = int(round(max(22, w * 0.062)))
    ch = int(round(im.height * w / im.width))
    obsah = _zmen(im, (w, ch))
    if max_vyska and lista + ch > max_vyska:
        ch = int(max_vyska - lista)
        obsah = obsah.crop((0, 0, w, ch))
    tmave = tema == "tmave"
    b_lista = (40, 39, 45) if tmave else (241, 240, 243)
    b_cara = (255, 255, 255, 22) if tmave else (0, 0, 0, 24)
    b_text = (168, 166, 176) if tmave else (112, 110, 120)
    h = lista + ch
    R = round(w * 0.028)
    okno = Image.new("RGBA", (w, h), b_lista + (255,))
    okno.paste(obsah, (0, lista))
    d = ImageDraw.Draw(okno)
    d.line((0, lista - 1, w, lista - 1), fill=b_cara, width=1)
    barvy = ((236, 112, 99), (242, 190, 92), (122, 196, 112)) if tecky == "barevne" else \
        (((88, 87, 96),) * 3 if tmave else ((204, 203, 210),) * 3)
    r = lista * 0.14
    m = Image.new("L", (w * SS, lista * SS), 0)
    for i, b in enumerate(barvy):
        mi = Image.new("L", (w * SS, lista * SS), 0)
        cx, cy = (lista * 0.62 + i * r * 3.3) * SS, lista / 2 * SS
        ImageDraw.Draw(mi).ellipse((cx - r * SS, cy - r * SS, cx + r * SS, cy + r * SS), fill=255)
        _poloz_masku(okno, mi.reduce(SS), (0, 0), b)
    del m
    if titulek:
        f = _ui(lista * 0.38, "Medium")
        d.text((w / 2, lista / 2), titulek, font=f, fill=b_text + (255,), anchor="mm")
    _poloz_masku(okno, _prstenec(w, h, R, max(1.0, w / 900)), (0, 0), (255, 255, 255) if tmave else (0, 0, 0),
                 0.16 if tmave else 0.12)
    okno.putalpha(_zaobleny(w, h, R))
    if not stin:
        okno.info["obsah"] = (0, 0, w, h)
        return okno
    return se_stinem(okno, meritko)


def telefon(obr, sirka, uhel=0.0, meritko=1.0, stin=True):
    """Screenshot v telefonu (karusel_video.kresli_telefon), s měkkým stínem dolů. Screenshot se vejde na šířku
    displeje (boky se neořezávají, text zůstane celý); co je navíc dole, se ořízne, co chybí, doplní barvou spodního
    okraje. Když by se screenshot zvětšil víc než 2x, je telefon užší. Vrátí RGBA, střed telefonu uprostřed."""
    im = _obr(obr).convert("RGB")
    sirka = int(sirka)
    for _ in range(3):
        dsp = karusel_video._rozmery(sirka)["displej"]
        s = dsp["w"] / im.width
        if s <= NEJVIC_ZVETSENI + 1e-6:
            break
        sirka = int(sirka * NEJVIC_ZVETSENI / s) - 2
    vyska_zdroje = int(round(dsp["h"] / s))               # výška screenshotu, která se vejde na displej
    if im.height >= vyska_zdroje:
        displej = im.crop((0, 0, im.width, vyska_zdroje))
    else:
        spodek = tuple(int(v) for v in np.asarray(im.crop((0, im.height - 2, im.width, im.height))).reshape(-1, 3).mean(0))
        displej = Image.new("RGB", (im.width, vyska_zdroje), spodek)
        displej.paste(im, (0, 0))
    t = karusel_video.kresli_telefon(sirka, displej=displej, uhel=uhel)["telefon"]
    D = t.width
    x0, y0, x1, y1 = t.getchannel("A").getbbox() or (0, 0, D, D)
    pul_w = max(D / 2 - x0, x1 - D / 2)
    pul_h = max(D / 2 - y0, y1 - D / 2)
    t = t.crop((int(D / 2 - pul_w), int(D / 2 - pul_h), int(math.ceil(D / 2 + pul_w)), int(math.ceil(D / 2 + pul_h))))
    return se_stinem(t, meritko, sila=1.1) if stin else t


def skleneny_panel(pozadi_img, box, polomer=None, alfa=0.35, meritko=1.0, rozmazani=None, barva=(255, 255, 255),
                   stin=True):
    """Matné sklo: rozmazaný kus pozadí pod panelem, bílý nádech, světlejší horní hrana a vlasová linka.
    Kreslí přímo do pozadí (RGB i RGBA) a vrátí ho."""
    img = _obr(pozadi_img)
    x0, y0, x1, y1 = [int(round(c)) for c in box]
    w, h = x1 - x0, y1 - y0
    R = float(polomer) if polomer is not None else round(min(w, h) * 0.08)
    sigma = float(rozmazani) if rozmazani is not None else 26 * meritko
    if stin:
        tvar = _zaobleny(w, h, R)
        ms, M = _stin(tvar, meritko, 0.55)
        vrstva = Image.new("RGBA", ms.size, BARVA_STINU + (0,))
        vrstva.putalpha(ms)
        vloz(img, vrstva, (x0 - M, y0 - M))
    M = int(math.ceil(sigma * 2.6))
    pole = np.asarray(img.convert("RGB"), dtype=np.uint8)
    pad = np.pad(pole, ((M, M), (M, M), (0, 0)), mode="edge")
    kus = pad[y0:y1 + 2 * M, x0:x1 + 2 * M] if (x0 >= -M and y0 >= -M) else None
    if kus is None or kus.shape[0] != h + 2 * M or kus.shape[1] != w + 2 * M:
        kus = np.asarray(ImageOps.fit(img.convert("RGB"), (w + 2 * M, h + 2 * M)))
    rozm = Image.fromarray(kus, "RGB").filter(ImageFilter.GaussianBlur(sigma)).crop((M, M, M + w, M + h))
    rozm = ImageEnhance.Color(rozm).enhance(1.12)
    pole = np.asarray(rozm, np.float32)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    nadech = alfa * (1.15 - 0.3 * y)                                        # nahoře o chlup světlejší
    pole = pole * (1 - nadech) + np.array(_barva(barva), np.float32) * nadech
    pole += _sum_obrazek(w, h, np.random.default_rng(7), 2.2, 0.4)[:, :, None]   # jemná zrnitost matného skla
    panel = Image.fromarray(pole.clip(0, 255).astype(np.uint8), "RGB").convert("RGBA")
    lem = np.asarray(_prstenec(w, h, R, max(1.0, 1.4 * meritko)), np.float32) / 255
    lem *= (0.75 - 0.45 * np.linspace(0, 1, h, dtype=np.float32))[:, None]   # linka nahoře jasná, dole slabší
    _poloz_masku(panel, Image.fromarray((lem * 255).astype(np.uint8), "L"), (0, 0), (255, 255, 255))
    panel.putalpha(_zaobleny(w, h, R))
    return vloz(img, panel, (x0, y0))


def lupa(obr, oblast, kam, polomer=None, barva_kruhu="#141414", zoom=2.0, tloustka=None, meritko=1.0, sipka_ano=True,
         barva_sipky=None, seed=0):
    """Lupa: střed `oblast` (x0, y0, x1, y1) obrázku zvětšený 2x v kruhu se středem `kam`, s obroučkou a stínem.
    polomer None = kruh, do kterého se vejde celá oblast. Oblast se na obrázku označí tenkým zaobleným rámečkem a z něj vede ručně kreslená šipka k lupě. Kreslí do `obr` a vrátí ho."""
    img = _obr(obr)
    zoom = min(float(zoom), NEJVIC_ZVETSENI)
    ox0, oy0, ox1, oy1 = [float(c) for c in oblast]
    ocx, ocy = (ox0 + ox1) / 2, (oy0 + oy1) / 2
    R = int(round(polomer if polomer else max(ox1 - ox0, oy1 - oy0) * zoom / 2 * 1.1))
    t = float(tloustka) if tloustka else max(3.0, R * 0.05)
    barva_kruhu = _barva(barva_kruhu)
    barva_sipky = barva_kruhu if barva_sipky is None else _barva(barva_sipky)
    # výřez se bere před kreslením značek (v lupě nesmí být kroužek ani šipka)
    strana = 2 * R / zoom
    zdroj = img.convert("RGB")
    M = int(math.ceil(strana)) + 2
    pad = Image.fromarray(np.pad(np.asarray(zdroj), ((M, M), (M, M), (0, 0)), mode="edge"), "RGB")
    sx0, sy0 = ocx - strana / 2 + M, ocy - strana / 2 + M
    vyrez = pad.resize((2 * R, 2 * R), Image.LANCZOS, box=(sx0, sy0, sx0 + strana, sy0 + strana))
    # zaoblený rámeček kolem oblasti a šipka
    od = t * 1.4
    rw, rh = (ox1 - ox0) + 2 * od, (oy1 - oy0) + 2 * od
    rr = min(rh, rw) / 2 * 0.6
    mo = Image.new("L", (int(math.ceil(rw)) * SS + SS, int(math.ceil(rh)) * SS + SS), 0)
    ImageDraw.Draw(mo).rounded_rectangle((0, 0, rw * SS, rh * SS), radius=rr * SS, outline=255,
                                         width=int(round(t * 0.6 * SS)))
    _poloz_masku(img, mo.reduce(SS), (int(round(ox0 - od)), int(round(oy0 - od))), barva_kruhu)
    kx, ky = float(kam[0]), float(kam[1])
    v = np.array([kx - ocx, ky - ocy])
    vzd = float(np.hypot(*v))
    if vzd > 1e-6:
        v /= vzd
        r_o = min(rw / 2 / max(abs(v[0]), 1e-9), rh / 2 / max(abs(v[1]), 1e-9))   # kde paprsek opustí rámeček
    if sipka_ano and vzd > 1e-6 and vzd > r_o + R + t * 8:
        mezera = t * 1.8
        a = np.array([ocx, ocy]) + v * (r_o + mezera)
        b = np.array([kx, ky]) - v * (R + t + mezera)
        sipka(img, tuple(a), tuple(b), barva_sipky, max(2.5, t * 0.75), 0.35 if seed % 2 == 0 else -0.35, seed)
    # stín, obsah, obroučka
    D = 2 * (R + int(math.ceil(t))) + 2
    mk = Image.new("L", (D * SS, D * SS), 0)
    ImageDraw.Draw(mk).ellipse((SS, SS, (D - 1) * SS, (D - 1) * SS), fill=255)
    kruh = mk.reduce(SS)
    ms, Ms = _stin(kruh, meritko, 0.9)
    vrstva = Image.new("RGBA", ms.size, BARVA_STINU + (0,))
    vrstva.putalpha(ms)
    lx, ly = int(round(kx - D / 2)), int(round(ky - D / 2))
    vloz(img, vrstva, (lx - Ms, ly - Ms))
    cocka = Image.new("RGBA", (D, D), barva_kruhu + (255,))
    mv = Image.new("L", (D * SS, D * SS), 0)
    o = (D / 2 - R) * SS
    ImageDraw.Draw(mv).ellipse((o, o, D * SS - o, D * SS - o), fill=255)
    mv = mv.reduce(SS)
    vnitrek = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    vnitrek.paste(vyrez, (int(D / 2 - R), int(D / 2 - R)))
    cocka.paste(vnitrek.convert("RGB"), (0, 0), mv)
    cocka.putalpha(kruh)
    return vloz(img, cocka, (lx, ly))


# ================================================================== D. karta poznámky nebo příspěvku
def _datum_cesky(datum):
    if datum is None:
        datum = date.today()
    if isinstance(datum, str):
        return datum
    s = "%d. %s %d" % (datum.day, MESICE[datum.month - 1], datum.year)
    if isinstance(datum, datetime):
        s += " v %d:%02d" % (datum.hour, datum.minute)
    return s


def _inicialy(jmeno):
    casti = [c for c in str(jmeno or "").split() if c]
    return ("".join(c[0] for c in casti[:2]) or "?").upper()


def karta_poznamky(text_radky, pismo, sirka, styl="poznamky", jmeno=None, handle=None, avatar=None, datum=None,
                   barva_akcentu="#D48BA0", meritko=1.0, stin=True, nadpis_tucne=True):
    """Obecná bílá karta: "poznamky" (šedá hlavička se šipkou zpět a třemi tečkami, řádek s datem, první řádek
    tučně) nebo "prispevek" (kolečko s fotkou nebo iniciálami, tučné jméno, šedý @handle, text vlevo).
    text_radky: seznam řádků nebo text; dlouhé řádky se zalomí. Vrátí RGBA se stínem; info["obsah"] = karta."""
    f = _pismo(pismo)
    fs = f.size
    if isinstance(text_radky, str):
        text_radky = text_radky.split("\n")
    w = int(sirka)
    pad = int(round(w * 0.075))
    sirka_textu = w - 2 * pad
    radek = int(round(fs * 1.36))
    tucne = _tucne(f)
    radky = []                                           # (text, písmo)
    for i, r in enumerate(text_radky):
        fr = tucne if (styl == "poznamky" and nadpis_tucne and i == 0) else f
        for z in _zalom(r, fr, sirka_textu):
            radky.append((z, fr))
    seda = (142, 142, 150)
    if styl == "poznamky":
        hlav = int(round(fs * 2.2))
        f_dat = _ui(fs * 0.62)
        h_dat = int(round(fs * 1.9))
        hore = hlav + h_dat
    elif styl == "prispevek":
        av = int(round(fs * 2.5))
        f_jm, f_h = _ui(fs * 0.92, "Bold"), _ui(fs * 0.80)
        hore = pad + av + int(fs * 0.75)
    else:
        raise ValueError("neznámý styl karty: %s (poznamky, prispevek)" % styl)
    h = hore + radek * len(radky) + int(pad * (0.9 if styl == "poznamky" else 0.8)) + \
        (int(fs * 1.6) if styl == "prispevek" else 0)
    R = round(w * 0.045)
    k = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    d = ImageDraw.Draw(k)
    if styl == "poznamky":
        d.rectangle((0, 0, w, hlav), fill=(244, 244, 247, 255))
        d.line((0, hlav, w, hlav), fill=(226, 226, 232, 255), width=max(1, int(round(w / 700))))
        # šipka zpět a tři tečky v kolečku: obecné tvary, kreslí se 4x
        m = Image.new("L", (w * SS, hlav * SS), 0)
        dm = ImageDraw.Draw(m)
        cy, sz = hlav / 2, hlav * 0.2
        cx = pad * 0.9
        dm.line([((cx + sz * 0.55) * SS, (cy - sz) * SS), (cx * SS, cy * SS), ((cx + sz * 0.55) * SS, (cy + sz) * SS)],
                fill=255, width=int(max(2, hlav * 0.055) * SS), joint="curve")
        rk = hlav * 0.24
        kx = w - pad * 0.9 - rk
        dm.ellipse(((kx - rk) * SS, (cy - rk) * SS, (kx + rk) * SS, (cy + rk) * SS), outline=255,
                   width=int(max(1.5, hlav * 0.04) * SS))
        for j in (-1, 0, 1):
            tx, rt = kx + j * rk * 0.42, rk * 0.11
            dm.ellipse(((tx - rt) * SS, (cy - rt) * SS, (tx + rt) * SS, (cy + rt) * SS), fill=255)
        _poloz_masku(k, m.reduce(SS), (0, 0), (150, 150, 158))
        d.text((w / 2, hlav + h_dat * 0.55), _datum_cesky(datum), font=f_dat, fill=seda + (255,), anchor="mm")
    else:
        m = Image.new("L", (av * SS, av * SS), 0)
        ImageDraw.Draw(m).ellipse((0, 0, av * SS - 1, av * SS - 1), fill=255)
        m = m.reduce(SS)
        if avatar is not None:
            a = ImageOps.fit(_obr(avatar).convert("RGB"), (av, av), Image.LANCZOS)
        else:
            a = Image.new("RGB", (av, av), _barva(barva_akcentu))
            fi = _ui(av * 0.38, "SemiBold")
            ImageDraw.Draw(a).text((av / 2, av / 2), _inicialy(jmeno), font=fi,
                                   fill=(255, 255, 255) if _jas(barva_akcentu) < 0.6 else (40, 36, 40), anchor="mm")
        k.paste(a, (pad, pad), m)
        tx = pad + av + int(fs * 0.55)
        if jmeno:
            d.text((tx, pad + av * 0.08), str(jmeno), font=f_jm, fill=(22, 22, 26, 255), anchor="lt")
        if handle:
            hnd = handle if str(handle).startswith("@") else "@" + str(handle)
            d.text((tx, pad + av * 0.55), hnd, font=f_h, fill=seda + (255,), anchor="lt")
    y = hore + int(fs * 0.15)
    for t, fr in radky:
        d.text((pad, y), t, font=fr, fill=(28, 28, 32, 255), anchor="lt")
        y += radek
    if styl == "prispevek":
        y += int(fs * 0.35)
        d.text((pad, y), _datum_cesky(datum), font=_ui(fs * 0.62), fill=seda + (255,), anchor="lt")
    _poloz_masku(k, _prstenec(w, h, R, max(1.0, w / 800)), (0, 0), (0, 0, 0), 0.08)
    k.putalpha(_zaobleny(w, h, R))
    if not stin:
        k.info["obsah"] = (0, 0, w, h)
        return k
    return se_stinem(k, meritko)


# ================================================================== ukázka (prehled.jpg)
def falesny_screenshot(sirka=900, vyska=1600, tmave=False):
    """Umělý screenshot chatu pro zkoušky a ukázky (žádná skutečná aplikace)."""
    s = sirka / 900
    bg = (18, 18, 22) if tmave else (250, 249, 252)
    txt = (236, 236, 240) if tmave else (24, 24, 28)
    im = Image.new("RGB", (sirka, vyska), bg)
    d = ImageDraw.Draw(im)
    f_stav, f_jm, f_sub, f = _ui(30 * s, "SemiBold"), _ui(36 * s, "SemiBold"), _ui(26 * s), _ui(34 * s)
    d.text((54 * s, 38 * s), "9:41", font=f_stav, fill=txt)
    for i in range(3):
        d.rounded_rectangle(((sirka - 150 * s) + i * 16 * s, (48 - i * 6) * s, (sirka - 140 * s) + i * 16 * s, 66 * s),
                            radius=2 * s, fill=txt)
    d.rounded_rectangle((sirka - 92 * s, 44 * s, sirka - 46 * s, 68 * s), radius=6 * s, outline=txt, width=max(1, int(2 * s)))
    d.rounded_rectangle((sirka - 88 * s, 48 * s, sirka - 60 * s, 64 * s), radius=3 * s, fill=txt)
    hl = 200 * s
    d.line((0, hl, sirka, hl), fill=(40, 40, 46) if tmave else (228, 227, 233), width=max(1, int(2 * s)))
    d.line([(60 * s, 125 * s), (44 * s, 141 * s), (60 * s, 157 * s)], fill=(212, 139, 160), width=int(5 * s), joint="curve")
    d.ellipse((96 * s, 106 * s, 166 * s, 176 * s), fill=(212, 139, 160))
    d.text((131 * s, 141 * s), "P", font=_ui(32 * s, "Bold"), fill=(255, 255, 255), anchor="mm")
    d.text((186 * s, 112 * s), "Plánovač obsahu", font=f_jm, fill=txt)
    d.text((186 * s, 154 * s), "odpovídá hned", font=f_sub, fill=(140, 140, 150))

    def bublina(y, radky, vpravo):
        sir = max(f.getlength(r) for r in radky) + 56 * s
        vys = len(radky) * 48 * s + 36 * s
        x0 = sirka - 40 * s - sir if vpravo else 40 * s
        barva = (212, 139, 160) if vpravo else ((40, 40, 48) if tmave else (236, 235, 241))
        d.rounded_rectangle((x0, y, x0 + sir, y + vys), radius=30 * s, fill=barva)
        for i, r in enumerate(radky):
            d.text((x0 + 28 * s, y + 18 * s + i * 48 * s), r, font=f,
                   fill=(255, 255, 255) if vpravo else txt)
        return y + vys + 26 * s

    y = hl + 50 * s
    d.text((sirka / 2, y), "Dnes 8:02", font=f_sub, fill=(150, 150, 160), anchor="mt")
    y += 64 * s
    y = bublina(y, ["Naplánuj mi obsah", "na tento týden"], True)
    y = bublina(y, ["Ahoj, tady je tvůj plán na týden:"], False)
    y = bublina(y, ["Po  natočit 2 reely (20 min)", "St  karusel z úterního reelu",
                    "Čt  odpovědět na komentáře", "Pá  shrnutí týdne do příběhu"], False)
    y = bublina(y, ["Super, děkuju!"], True)
    y = bublina(y, ["Ráda. Chceš k pondělí", "i první větu reelu?"], False)
    d.rounded_rectangle((36 * s, vyska - 140 * s, sirka - 36 * s, vyska - 56 * s), radius=42 * s,
                        fill=(32, 32, 38) if tmave else (240, 239, 244))
    d.text((80 * s, vyska - 98 * s), "Napiš zprávu…", font=f, fill=(150, 150, 160), anchor="lm")
    return im


def _falesna_fotka(w=800, h=800, seed=3):
    rng = np.random.default_rng(seed)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    nebe = np.array([246, 196, 160], np.float32) * (1 - y) + np.array([214, 120, 140], np.float32) * y
    rgb = np.ones((h, w, 3), np.float32) * nebe[:, None, :]
    im = Image.fromarray(rgb.astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    d.ellipse((w * 0.56, h * 0.28, w * 0.80, h * 0.52), fill=(255, 232, 196))
    for i, (b, z) in enumerate((((176, 96, 120), 0.62), ((130, 70, 98), 0.72), ((86, 48, 72), 0.84))):
        xs = np.linspace(0, w, 40)
        ys = h * z + np.sin(xs / w * 6 + rng.uniform(0, 6)) * h * 0.04 + rng.normal(0, h * 0.005, 40)
        d.polygon([(0, h)] + list(zip(xs, ys)) + [(w, h)], fill=b)
    return im.filter(ImageFilter.GaussianBlur(1.2))


def _popis(img, xy, text, tmave):
    f = _ui(22, "Medium")
    ImageDraw.Draw(img).text(xy, text, font=f, fill=(150, 146, 152) if tmave else (130, 122, 128), anchor="lt")


def _panel(tmave, casy):
    W, H = 1080, 3740
    bg = (30, 27, 31) if tmave else (251, 246, 239)
    ink = (245, 238, 232) if tmave else (46, 42, 44)
    akc = (212, 139, 160)
    zlut = (246, 214, 92) if not tmave else (240, 200, 70)
    img = Image.new("RGBA", (W, H), bg + (255,))
    d = ImageDraw.Draw(img)
    serif = _pismo_cache("PlayfairDisplay-wght.ttf", 64, "Bold")
    shot = falesny_screenshot(900, 1600, tmave=tmave)

    def mer(nazev, fn, *a, **k):
        t0 = time.perf_counter()
        r = fn(*a, **k)
        casy.setdefault(nazev, []).append((time.perf_counter() - t0) * 1000)
        return r

    _popis(img, (60, 30), "A  ručně kreslené značky" + ("  (tmavé pozadí)" if tmave else "  (krémové pozadí)"), tmave)
    # řádek 1: kolečko, fix, vlnka
    y = 110
    slova = [("10 minut", "kolecko"), ("systém", "fix"), ("každý den", "vlnka")]
    x = 60
    for slovo, druh in slova:
        bb = d.textbbox((x, y), slovo, font=serif, anchor="lt")
        if druh == "fix":
            mer("fix", fix, img, bb, zlut if not tmave else akc, 0.5 if not tmave else 0.55, seed=4)
        d.text((x, y), slovo, font=serif, fill=ink, anchor="lt")
        if druh == "kolecko":
            mer("kolecko", kolecko, img, bb, akc, 5, seed=2)
        if druh == "vlnka":
            mer("podtrzeni", podtrzeni, img, bb[0], bb[2], bb[3] + 14, akc, 4, "vlnka", seed=1)
        x = bb[2] + 70
    # řádek 2: čtyři podtržení
    y = 290
    f_m = _pismo_cache("DMSans-wght.ttf", 44, "Bold")
    x = 60
    for druh in ("vlnka", "swoosh", "dvojite", "fix"):
        bb = d.textbbox((x, y), druh, font=f_m, anchor="lt")
        if druh == "fix":
            mer("podtrzeni", podtrzeni, img, bb[0], bb[2], bb[3] + 2, zlut if not tmave else akc, 5, druh, seed=5)
        d.text((x, y), druh, font=f_m, fill=ink, anchor="lt")
        if druh != "fix":
            mer("podtrzeni", podtrzeni, img, bb[0], bb[2], bb[3] + 14, akc, 5, druh, seed=5)
        x = bb[2] + 80
    # řádek 3: šipky, jiskry, fajfka, křížek
    y = 430
    mer("sipka", sipka, img, (80, y + 140), (330, y + 30), ink, 5, 0.45, seed=3)
    mer("sipka", sipka, img, (380, y + 40), (560, y + 150), akc, 6, -0.5, seed=8)
    mer("jiskra", jiskra, img, (650, y + 70), 70, zlut, "dvojita", seed=1)
    mer("jiskra", jiskra, img, (740, y + 140), 34, akc)
    mer("fajfka", fajfka, img, (810, y + 40, 900, y + 130), (98, 170, 120) if not tmave else (130, 210, 150), seed=2)
    mer("krizek", krizek, img, (930, y + 45, 1010, y + 125), (214, 88, 88), seed=2)

    _popis(img, (60, 650), "B  páska, lepicí papírek, štítek, pilulka", tmave)
    y = 710
    p1 = mer("paska", paska, 260, 64, "#E9B7C6", 0.6, seed=1)
    vloz(img, naklon(p1, -6), (60, y))
    p2 = mer("paska", paska, 240, 60, "#9CC9B4", 0.6, seed=2, vzor="pruhy")
    vloz(img, naklon(p2, 4), (60, y + 110))
    p3 = mer("paska", paska, 240, 60, "#F2CF7A", 0.65, seed=3, vzor="tecky")
    vloz(img, naklon(p3, -2), (60, y + 210))
    lp = mer("lepici_papirek", lepici_papirek, 300, 300, "#FBE38C", -4, seed=2,
             text="Natočit ráno, střih večer. 20 minut.")
    vloz(img, lp, stred=(510, y + 165))
    st = mer("stitek", stitek, "NOVÉ: KROK 1", _pismo_cache("DMSans-wght.ttf", 40, "ExtraBold"), "#F6D65C", "#141414",
             5, 10, 14, barva_okraje="#141414" if not tmave else "#F5EEE8")
    vloz(img, st, (730, y + 10))
    st2 = mer("stitek", stitek, "Přečti si to", _pismo_cache("DMSans-wght.ttf", 34, "Bold"), "#FFFFFF", "#141414",
              4, 8, 26)
    vloz(img, st2, (740, y + 120))
    pi = mer("pilulka", pilulka, "Úterý · 9:00", _ui(30, "SemiBold"), "#2E2A2C" if not tmave else "#F5EEE8",
             "#FFFFFF" if not tmave else "#2E2A2C", tecka=akc)
    vloz(img, pi, (740, y + 225))
    pi2 = mer("pilulka", pilulka, "šablona zdarma", _ui(28, "Medium"), bg, ink, obrys=(2, ink))
    vloz(img, pi2, (740, y + 295))

    _popis(img, (60, 1080), "C  screenshot: karta, polaroid, okno světlé a tmavé, telefon", tmave)
    y = 1130
    k = mer("karta", karta, shot, 300, 520, None, True, 1)
    vloz(img, k, stred=(210, y + 280))
    pol = mer("polaroid", polaroid, _falesna_fotka(), 330, -5, True, seed=4, popisek="léto 2026")
    vloz(img, pol, stred=(560, y + 270))
    tel = mer("telefon", telefon, shot, 250, 4)
    vloz(img, tel, stred=(890, y + 280))
    y = 1720
    ok1 = mer("okno_aplikace", okno_aplikace, shot, 470, "svetle", "Plánovač", 560)
    vloz(img, naklon(ok1, -2), stred=(290, y + 300))
    ok2 = mer("okno_aplikace", okno_aplikace, falesny_screenshot(900, 1600, True), 470, "tmave", "Plánovač", 560)
    vloz(img, ok2, stred=(790, y + 300))

    _popis(img, (60, 2360), "C  matné sklo a lupa", tmave)
    y = 2410
    # barevné pozadí pod sklem: kruhy, ať je rozmazání vidět
    for (cx, cy, r, b) in ((180, y + 120, 130, akc), (420, y + 260, 150, (246, 196, 120)), (300, y + 60, 70, (120, 170, 200))):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=b)
    t0 = time.perf_counter()
    skleneny_panel(img, (110, y + 60, 520, y + 330), 32, 0.30 if not tmave else 0.18)
    casy.setdefault("skleneny_panel", []).append((time.perf_counter() - t0) * 1000)
    f_g = _ui(34, "SemiBold")
    d.text((150, y + 110), "3 kroky", font=f_g, fill=(30, 28, 32))
    d.text((150, y + 165), "k prvnímu reelu", font=_ui(28), fill=(50, 46, 52))
    kk = karta(shot, 360, 640, None, True, 1)
    vloz(img, kk, stred=(760, y + 330))
    ob = kk.info["obsah"]
    ox, oy = 760 - kk.width // 2 + ob[0], y + 330 - kk.height // 2 + ob[1]
    s = (ob[2] - ob[0]) / shot.width
    oblast = (ox + 250 * s, oy + 482 * s, ox + 470 * s, oy + 552 * s)
    t0 = time.perf_counter()
    lupa(img, oblast, (290, y + 500), None, barva_kruhu=akc if tmave else "#2E2A2C", seed=1)
    casy.setdefault("lupa", []).append((time.perf_counter() - t0) * 1000)

    _popis(img, (60, 3110), "D  karta poznámky a příspěvku", tmave)
    y = 3160
    f_t = _pismo_cache("Inter-wght.ttf", 30, "Regular")
    kp = mer("karta_poznamky", karta_poznamky, ["Ranní rutina", "Natočit 2 reely, než se všichni vzbudí.",
                                                 "Střih nechám studiu. Večer jen zkontroluju titulky."], f_t, 470,
             "poznamky", datum=date(2026, 12, 4))
    vloz(img, kp, stred=(290, y + 230))
    kq = mer("karta_poznamky", karta_poznamky, ["Přestala jsem stříhat večer.",
                                                 "Teď? Natočím ráno a do 8:00 je hotovo."], f_t, 480, "prispevek",
             jmeno="Marcela Kamenická", handle="digitalni_mama_marcela", datum=datetime(2026, 12, 4, 7, 58))
    vloz(img, kq, stred=(790, y + 200))
    return img.convert("RGB")


def _slide_ukazka(casy):
    """Slide 1080x1440 kreslený ve dvojnásobku (meritko=2) a zmenšený, jak to dělá karusel_kresba."""
    N = 2
    img = Image.new("RGB", (1080 * N, 1440 * N), (251, 246, 239))
    d = ImageDraw.Draw(img)
    shot = falesny_screenshot(900, 1600)
    ok = okno_aplikace(shot, 600 * N, "svetle", "Plánovač", 760 * N, meritko=N)
    vloz(img, naklon(ok, -2.5), stred=(560 * N, 560 * N))
    p = paska(220 * N, 56 * N, "#E9B7C6", 0.6, seed=9)
    vloz(img, naklon(p, -4), stred=(560 * N, 180 * N))
    f = _pismo_cache("PlayfairDisplay-wght.ttf", 92 * N, "Bold")
    x, y = 96 * N, 1130 * N
    t1 = "Plán na týden"
    bb = d.textbbox((x, y), t1, font=f, anchor="lt")
    fix(img, (bb[0] + 330 * N, bb[1], bb[2], bb[3]), (246, 214, 92), 0.55, seed=2)
    d.text((x, y), t1, font=f, fill=(46, 42, 44), anchor="lt")
    f2 = _pismo_cache("Montserrat-wght.ttf", 40 * N, "Medium")
    d.text((x, y + 140 * N), "za 2 minuty, ne za hodinu", font=f2, fill=(46, 42, 44), anchor="lt")
    bb2 = d.textbbox((x, y + 140 * N), "za 2 minuty", font=f2, anchor="lt")
    kolecko(img, bb2, (212, 139, 160), 5 * N, seed=6)
    sipka(img, (940 * N, 1080 * N), (870 * N, 880 * N), (46, 42, 44), 5 * N, 0.5, seed=4)
    jiskra(img, (985 * N, 160 * N), 60 * N, (212, 139, 160), "dvojita", seed=2)
    st = stitek("KROK 1", _pismo_cache("DMSans-wght.ttf", 34 * N, "ExtraBold"), "#F6D65C", "#141414", 5 * N, 9 * N,
                14 * N)
    vloz(img, st, (96 * N, 96 * N))
    return img.resize((1080, 1440), Image.LANCZOS)


def ukazka(slozka):
    """Nakreslí prehled.jpg (všechno na krémovém a tmavém pozadí) a ukazka-slide.jpg (slide ve dvojnásobku)."""
    slozka = Path(slozka)
    slozka.mkdir(parents=True, exist_ok=True)
    casy = {}
    t0 = time.perf_counter()
    a, b = _panel(False, casy), _panel(True, casy)
    prehled = Image.new("RGB", (a.width + b.width, a.height))
    prehled.paste(a, (0, 0))
    prehled.paste(b, (a.width, 0))
    prehled.save(slozka / "prehled.jpg", quality=90)
    t1 = time.perf_counter()
    _slide_ukazka(casy).save(slozka / "ukazka-slide.jpg", quality=92)
    casy["slide 2x celý"] = [(time.perf_counter() - t1) * 1000]
    casy["prehled celý"] = [(t1 - t0) * 1000]
    return {k: (round(min(v), 1), round(max(v), 1)) for k, v in casy.items()}


if __name__ == "__main__":
    for k, v in ukazka(sys.argv[1] if len(sys.argv) > 1 else ".").items():
        print("%-16s %7.1f až %7.1f ms" % (k, v[0], v[1]))
