"""Hodiny nad hlavou, jejichž ručičky se roztočí, když řekne „kolik času“: hodiny stříhání letí. Jde za osobu (maska).

Zadání Marcely 11. 12. 2026 (věta „protože jsem věděla, kolik času pak strávím stříháním“). Bez čísel, ať reel
neslibuje údaj, který není změřený.

Spec v osa["prvky"] (z plánu, Z_PLANU):
  {"typ": "hodiny", "od": 12.8, "do": 15.9, "slova": [...], "slovo": "kolik", "y": 420, "prumer": 300,
   "otacek": 6}        # kolik otáček udělá velká ručička
"""
import math

from PIL import Image, ImageDraw, ImageFilter

from ..titulky import SIRKA
from ._k_reci import cas_slova
from ._spolecne import KREM, SVESTKOVA, nasob_alfu, pruzne, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
NASKOK = 0.3
RUZOVA = (212, 139, 160)


def z_planu(spec, delka):
    spec["od"] = round(max(0.1, cas_slova(spec, spec.get("slovo", "kolik")) - 0.15), 2)
    spec["do"] = round(min(delka, max(float(spec["do"]), spec["od"] + 2.4)), 2)


def zvuky(spec):
    return [{"typ": "stopky", "cas": round(float(spec["od"]) + 0.1, 2), "db": -16}]


def pripravit(spec, styl, kontext):
    p = int(spec.get("prumer", 300))
    spec["x"] = (SIRKA - p) // 2 - 30
    spec["y"] = int(spec.get("y") or 420) - p // 2 - 30
    spec["sirka"], spec["vyska"] = p + 60, p + 60


def stav(spec, t):
    k = stav_obecny(spec, t, None)       # ručičky se točí celou dobu
    return None if k is None else (k if k[0] == "z" else ("a", int((t - float(spec["od"])) * 30)))


def obdelnik(spec, styl):
    return (spec["x"], spec["y"], spec["x"] + spec["sirka"], spec["y"] + spec["vyska"])


def vykresli(spec, styl, klic):
    t, odchod = rozloz_klic(klic, spec, 1e9)
    p = int(spec.get("prumer", 300))
    pad = 30
    im = Image.new("RGBA", (p + 2 * pad, p + 2 * pad), (0, 0, 0, 0))
    stin = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(stin).ellipse((pad, pad + 10, pad + p, pad + p + 10), fill=(0, 0, 0, 90))
    im.alpha_composite(stin.filter(ImageFilter.GaussianBlur(12)))
    d = ImageDraw.Draw(im)
    c = pad + p / 2
    d.ellipse((pad, pad, pad + p, pad + p), fill=KREM + (255,), outline=SVESTKOVA + (255,), width=10)
    for i in range(12):
        u = math.radians(i * 30)
        r1, r2 = p / 2 - 22, p / 2 - (44 if i % 3 == 0 else 34)
        d.line((c + math.sin(u) * r1, c - math.cos(u) * r1, c + math.sin(u) * r2, c - math.cos(u) * r2),
               fill=SVESTKOVA + (255,), width=8 if i % 3 == 0 else 4)
    trvani = max(0.5, float(spec["do"]) - float(spec["od"]))
    # ručičky zrychlí a ke konci zpomalí (hladký průběh), velká udělá „otacek“ otáček
    q = min(1.0, t / trvani)
    q = q * q * (3 - 2 * q)
    u_m = math.radians(360 * float(spec.get("otacek", 6)) * q)
    u_h = math.radians(300 + 360 * float(spec.get("otacek", 6)) * q / 12)
    d.line((c, c, c + math.sin(u_h) * p * 0.24, c - math.cos(u_h) * p * 0.24), fill=SVESTKOVA + (255,), width=14)
    d.line((c, c, c + math.sin(u_m) * p * 0.36, c - math.cos(u_m) * p * 0.36), fill=RUZOVA + (255,), width=9)
    d.ellipse((c - 12, c - 12, c + 12, c + 12), fill=SVESTKOVA + (255,))
    m = pruzne(min(1.0, t / NASKOK))
    x, y = spec["x"], spec["y"]
    if m < 0.999:
        w = max(1, int(im.width * m))
        im = im.resize((w, w), Image.BILINEAR)
        x, y = x + (p + 2 * pad - w) // 2, y + (p + 2 * pad - w) // 2
    return nasob_alfu(im, odchod), (x, y)
