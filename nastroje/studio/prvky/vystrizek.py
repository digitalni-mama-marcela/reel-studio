"""Výstřižek: malý portrét osoby (obrázek s průhledností) vedle hlavy. Nůžky ho podél obrysu obstřihnou (čárkovaná
čára se kreslí za nimi), pak se z portrétu stane nálepka: bílý okraj, stín, lehce se nadzvedne a pootočí.

Zadání Marcely 12. 12. 2026 („nové efekty, buď kreativní“), věta „Stříhal mi je Claude“: stříhání doslova.
Jde za osobu (maska).

Spec v osa["prvky"] (z plánu, Z_PLANU; v "nastaveni"):
  {"typ": "vystrizek", "od": 11.2, "do": 13.0, "soubor": "vystrizek.png", "stred": [890, 430], "vyska_obrazku": 340,
   "strih_s": 1.0}
  soubor  PNG s průhledností v PODKLADY-SEM (portrét osoby bez pozadí)
"""
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ._spolecne import najdi_soubor, nasob_alfu, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
OKRAJ = 12                # bílý okraj nálepky
PAD = 60
BILA = (255, 255, 255, 255)
SVESTKOVA = (74, 51, 64, 255)


def z_planu(spec, delka):
    spec["do"] = round(min(delka, float(spec["od"]) + 0.25 + float(spec.get("strih_s", 1.0)) + float(spec.get("drzet", 1.0))), 2)


def zvuky(spec):
    zac, s = float(spec["od"]) + 0.25, float(spec.get("strih_s", 1.0))
    return [{"typ": "nuzky", "cas": round(zac + i * s / 5, 2), "db": -13} for i in range(5)] + \
           [{"typ": "pink", "cas": round(zac + s + 0.05, 2), "db": -18}]


@lru_cache(maxsize=4)
def _obraz(cesta, vyska):
    im = Image.open(cesta).convert("RGBA")
    s = vyska / im.height
    im = im.resize((max(1, round(im.width * s)), vyska), Image.LANCZOS)
    a = im.getchannel("A").point(lambda v: 255 if v > 128 else 0)
    im.putalpha(a)
    # nálepka: bílý okraj kolem postavy
    okraj = a.filter(ImageFilter.MaxFilter(2 * OKRAJ + 1))
    plat = Image.new("RGBA", (im.width + 2 * PAD, im.height + 2 * PAD), (0, 0, 0, 0))
    bila = Image.new("RGBA", plat.size, (0, 0, 0, 0))
    bila.paste(BILA, (PAD, PAD), okraj)
    foto = Image.new("RGBA", plat.size, (0, 0, 0, 0))
    foto.alpha_composite(im, (PAD, PAD))
    # obrys pro nůžky (po okraji nálepky), body po obvodu
    import cv2
    m = np.zeros((plat.height, plat.width), np.uint8)
    m[PAD:PAD + im.height, PAD:PAD + im.width] = np.array(okraj)
    obrysy, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(obrysy, key=cv2.contourArea)[:, 0, :].astype(float)
    # začátek nahoře (hlava), po směru hodin
    zac = int(np.argmin(c[:, 1] + 0.001 * np.abs(c[:, 0] - c[:, 0].mean())))
    c = np.roll(c, -zac, axis=0)
    return foto, bila, [tuple(p) for p in c[::3]]


def pripravit(spec, styl, kontext):
    cesta = najdi_soubor(spec.get("soubor", "vystrizek.png"), kontext)
    spec["cesta"] = str(cesta)
    foto, _, _ = _obraz(spec["cesta"], int(spec.get("vyska_obrazku", 340)))
    cx, cy = spec.get("stred") or (890, 430)
    spec["x"], spec["y"] = int(cx - foto.width / 2), int(cy - foto.height / 2)
    spec["sirka"], spec["vyska"] = foto.width, foto.height


def stav(spec, t):
    k = stav_obecny(spec, t, None)
    return None if k is None else (k if k[0] == "z" else ("a", int((t - float(spec["od"])) * 30)))


def obdelnik(spec, styl):
    return (spec["x"], spec["y"], spec["x"] + spec["sirka"], spec["y"] + spec["vyska"])


def _nuzky(d, x, y, uhel, otevreni):
    for zn in (-1, 1):
        u = uhel + zn * math.radians(10 + 16 * otevreni)
        hx, hy = x + 62 * math.cos(u), y + 62 * math.sin(u)
        d.line((x, y, hx, hy), fill=BILA, width=10)
        d.line((x, y, hx, hy), fill=SVESTKOVA, width=4)
        ub = uhel + math.pi - zn * 0.45
        ox, oy = x + 40 * math.cos(ub), y + 40 * math.sin(ub)
        d.ellipse((ox - 16, oy - 16, ox + 16, oy + 16), outline=BILA, width=9)
        d.ellipse((ox - 16, oy - 16, ox + 16, oy + 16), outline=SVESTKOVA, width=4)


def vykresli(spec, styl, klic):
    od, do = float(spec["od"]), float(spec["do"])
    t = klic[1] / 30.0 if klic[0] == "a" else (do - od) - klic[1] / 30.0
    odchod = 1.0 if klic[0] == "a" else max(0.0, min(1.0, (klic[1] / 30.0) / 0.25)) ** 2
    foto, bila, body = _obraz(spec["cesta"], int(spec.get("vyska_obrazku", 340)))
    s = float(spec.get("strih_s", 1.0))
    zac = 0.25
    q = max(0.0, min(1.0, (t - zac) / s))                       # jak daleko jsou nůžky
    hotovo = t >= zac + s
    vrstva = Image.new("RGBA", foto.size, (0, 0, 0, 0))
    if hotovo:
        vrstva.alpha_composite(bila)
    vrstva.alpha_composite(foto)
    d = ImageDraw.Draw(vrstva)
    if not hotovo:
        n = max(1, int(len(body) * q))
        # čárkovaná čára po obvodu tam, kde už nůžky byly
        for i in range(0, n - 1, 2):
            if (i // 2) % 2 == 0:
                d.line((body[i], body[i + 1]), fill=BILA, width=5)
        if 0 < q < 1:
            x, y = body[n - 1]
            x2, y2 = body[min(len(body) - 1, n + 3)]
            _nuzky(d, x, y, math.atan2(y2 - y, x2 - x), abs(math.sin(t * 24)))
    # po střihu se nálepka nadzvedne: zvětšení, pootočení, stín
    a = max(0.0, min(1.0, (t - zac - s) / 0.3)) if hotovo else 0.0
    e = 1 - (1 - a) ** 3
    if e > 0:
        stin = vrstva.getchannel("A").filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.45 * e))
        sv = Image.new("RGBA", vrstva.size, (20, 12, 18, 0))
        sv.putalpha(stin)
        pod = Image.new("RGBA", vrstva.size, (0, 0, 0, 0))
        pod.alpha_composite(sv, (0, int(10 * e)))
        pod.alpha_composite(vrstva)
        vrstva = pod.rotate(-5 * e, resample=Image.BICUBIC, expand=False)
        m = 1 + 0.06 * e
        vrstva = vrstva.resize((int(vrstva.width * m), int(vrstva.height * m)), Image.BILINEAR)
    vrstva = nasob_alfu(vrstva, min(1.0, t / 0.25) * odchod)
    return vrstva, (int(spec["x"] - (vrstva.width - foto.width) / 2), int(spec["y"] - (vrstva.height - foto.height) / 2))
