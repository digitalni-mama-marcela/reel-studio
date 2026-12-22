"""Filmová klapka nad hlavou: na slovo „natočím“ přiletí klapka, horní rameno se otevře a cvakne (se zvukem).
Jde za osobu (maska).

Zadání Marcely 12. 12. 2026 („jako ve filmu, buď kreativní“), věta „Teď natočím video…“.

Spec v osa["prvky"] (z plánu, Z_PLANU; v "nastaveni"):
  {"typ": "klapka", "od": 5.2, "do": 7.0, "slova": [...], "slovo": "natočím", "stred": [300, 400],
   "radky": ["SCÉNA 1", "ZÁBĚR 1", "Marcela"]}
"""
import math

from PIL import Image, ImageDraw

from ._k_reci import cas_slova, pismo
from ._spolecne import nasob_alfu, pruzne, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
W, H = 330, 250           # deska
RAMENO = 62
PRILET, OTEVRENO, CVAK = 0.25, 0.35, 0.12
CERNA = (22, 18, 20, 255)
BILA = (250, 248, 245, 255)


def z_planu(spec, delka):
    spec["od"] = round(max(0.1, cas_slova(spec, spec.get("slovo", "natočím")) - 0.3), 2)
    spec["do"] = round(min(delka, max(float(spec["do"]), spec["od"] + 1.9)), 2)


def _cas_cvaku(spec):
    return PRILET + OTEVRENO + CVAK


def zvuky(spec):
    return [{"typ": "whoosh", "cas": round(float(spec["od"]), 2), "db": -20},
            {"typ": "cvak", "cas": round(float(spec["od"]) + _cas_cvaku(spec), 2), "db": -8}]


def pripravit(spec, styl, kontext):
    cx, cy = spec.get("stred") or (300, 400)
    spec["x"], spec["y"] = int(cx - W / 2 - 40), int(cy - H / 2 - 280)
    spec["sirka"], spec["vyska"] = W + 80, H + 300


def stav(spec, t):
    k = stav_obecny(spec, t, None)
    return None if k is None else (k if k[0] == "z" else ("a", int((t - float(spec["od"])) * 30)))


def obdelnik(spec, styl):
    return (spec["x"], spec["y"], spec["x"] + spec["sirka"], spec["y"] + spec["vyska"])


def _pruhy(d, box, posun=0):
    x0, y0, x1, y1 = box
    krok = 44
    x = x0 - krok + posun
    while x < x1:
        d.polygon([(max(x0, x), y0), (max(x0, min(x1, x + krok / 2)), y0),
                   (max(x0, min(x1, x + krok / 2 + 18)), y1), (max(x0, min(x1, x + 18)), y1)], fill=BILA)
        x += krok


def vykresli(spec, styl, klic):
    od, do = float(spec["od"]), float(spec["do"])
    t = klic[1] / 30.0 if klic[0] == "a" else (do - od) - klic[1] / 30.0
    odchod = 1.0 if klic[0] == "a" else max(0.0, min(1.0, (klic[1] / 30.0) / 0.25)) ** 2
    im = Image.new("RGBA", (spec["sirka"], spec["vyska"]), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ox, oy = 40, 282
    # deska
    d.rounded_rectangle((ox, oy, ox + W, oy + H), 14, fill=CERNA)
    _pruhy(d, (ox, oy, ox + W, oy + 40))
    radky = spec.get("radky") or ["SCÉNA 1", "ZÁBĚR 1", "Marcela"]
    f_m = pismo("Montserrat-wght.ttf", 26, "SemiBold")
    f_v = pismo("InstrumentSerif-Italic.ttf", 64)
    d.text((ox + 24, oy + 62), radky[0], font=f_m, fill=BILA)
    d.text((ox + W - 24, oy + 62), radky[1], font=f_m, fill=BILA, anchor="ra")
    d.line((ox + 18, oy + 104, ox + W - 18, oy + 104), fill=(120, 112, 116, 255), width=2)
    d.text((ox + W / 2, oy + 172), radky[2] if len(radky) > 2 else "", font=f_v, fill=BILA, anchor="mm")
    # rameno: otevře se a cvakne (otáčí se kolem levého horního rohu desky)
    if t < PRILET:
        uhel = 28.0
    elif t < PRILET + OTEVRENO:
        uhel = 28.0 + 6 * math.sin((t - PRILET) / OTEVRENO * math.pi)
    elif t < _cas_cvaku(spec):
        q = (t - PRILET - OTEVRENO) / CVAK
        uhel = 28.0 * (1 - q * q)
    else:
        uhel = max(0.0, 3 * math.sin((t - _cas_cvaku(spec)) * 30) * math.exp(-(t - _cas_cvaku(spec)) * 9))
    # plátno ramene je vysoké, ať se zvednutý konec neořízne; pant vlevo dole, konec ramene jde nahoru vpravo
    rameno = Image.new("RGBA", (W + 40, 300), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rameno)
    dr.rounded_rectangle((20, 240, 20 + W, 280), 8, fill=CERNA)
    _pruhy(dr, (20, 240, 20 + W, 280), posun=22)
    rameno = rameno.rotate(uhel, center=(20, 280), resample=Image.BICUBIC)
    im.alpha_composite(rameno, (ox - 20, oy - 280 - 2))
    # přílet: zvětšení s pružením
    m = pruzne(min(1.0, t / PRILET))
    if abs(m - 1.0) > 1e-3:
        w2, h2 = max(1, int(im.width * m)), max(1, int(im.height * m))
        mal = im.resize((w2, h2), Image.BILINEAR)
        im = Image.new("RGBA", (spec["sirka"], spec["vyska"]), (0, 0, 0, 0))
        im.alpha_composite(mal.crop((max(0, (w2 - spec["sirka"]) // 2), max(0, (h2 - spec["vyska"]) // 2),
                                     max(0, (w2 - spec["sirka"]) // 2) + min(w2, spec["sirka"]),
                                     max(0, (h2 - spec["vyska"]) // 2) + min(h2, spec["vyska"]))),
                           (max(0, (spec["sirka"] - w2) // 2), max(0, (spec["vyska"] - h2) // 2)))
    return nasob_alfu(im, odchod * min(1.0, t / 0.12)), (spec["x"], spec["y"])
