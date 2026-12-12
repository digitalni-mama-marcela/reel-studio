"""Barvy a fonty: na slovo „barvy“ vyskočí nad hlavou barevné tečky značky, na slovo „fonty“ se za hlavou objeví
velké slovo, které rychle střídá písma a zastaví se na písmu značky. Jde za osobu (maska).

Zadání Marcely 11. 12. 2026 („buď kreativní, vymysli něco nového k tomu, co říkám“), věta
„použije moje barvy a fonty“. Ukazuje to, co věta říká, místo statické karty.

Spec v osa["prvky"] (z plánu, Z_PLANU):
  {"typ": "barvy_fonty", "od": 6.7, "do": 9.6, "slova": [...],
   "barvy": ["#4A3340", "#D48BA0", "#F5D6D9", "#CED4AC", "#FBF6EF"],   # volitelně, výchozí paleta značky Marcely
   "text": "fonty", "slovo_barvy": "barvy", "slovo_fonty": "fonty", "y_slova": 470}   # y_slova = střed slova
"""
import math

from PIL import Image, ImageDraw, ImageFilter

from ..titulky import SIRKA
from ._k_reci import cas_slova, hex_rgb, pismo
from ._spolecne import nasob_alfu, pruzne, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
PALETA = ["#4A3340", "#D48BA0", "#F5D6D9", "#CED4AC", "#FBF6EF"]
PISMA = [("PlayfairDisplay-wght.ttf", "Bold"), ("Anton-Regular.ttf", None), ("Caveat-wght.ttf", "Bold"),
         ("Montserrat-wght.ttf", "ExtraBold"), ("Shrikhand-Regular.ttf", None), ("InstrumentSerif-Italic.ttf", None),
         ("DMSerifDisplay-Regular.ttf", None), ("PlayfairDisplay-wght.ttf", "Bold")]
KROK_TECKY = 0.08         # tečky naskakují po sobě
KROK_PISMA = 0.11         # jak rychle se střídají písma
NASKOK = 0.22
PRUMER = 92
OBLAST = (30, 220, SIRKA - 30, 800)


def z_planu(spec, delka):
    spec["t_barvy"] = round(cas_slova(spec, spec.get("slovo_barvy", "barvy")), 2)
    spec["t_fonty"] = round(max(spec["t_barvy"] + 0.3, cas_slova(spec, spec.get("slovo_fonty", "fonty"), spec["t_barvy"] + 0.6)), 2)
    spec["od"] = round(max(0.1, spec["t_barvy"] - 0.05), 2)
    spec["do"] = round(min(delka, max(float(spec["do"]), spec["t_fonty"] + KROK_PISMA * len(PISMA) + 1.0)), 2)


def zvuky(spec):
    out = [{"typ": "pink", "cas": round(spec["t_barvy"] + i * KROK_TECKY, 2), "db": -22} for i in range(len(_barvy(spec)))]
    out += [{"typ": "klik", "cas": round(spec["t_fonty"] + i * KROK_PISMA, 2), "db": -24} for i in range(len(PISMA))]
    return out


def _barvy(spec):
    return [hex_rgb(b) for b in (spec.get("barvy") or PALETA)][:6]


def _konec_animace(spec):
    return spec["t_fonty"] - float(spec["od"]) + KROK_PISMA * len(PISMA) + NASKOK


def pripravit(spec, styl, kontext):
    spec.setdefault("t_barvy", float(spec["od"]))
    spec.setdefault("t_fonty", float(spec["od"]) + 0.8)
    spec["x"], spec["y"] = OBLAST[0], OBLAST[1]
    spec["sirka"], spec["vyska"] = OBLAST[2] - OBLAST[0], OBLAST[3] - OBLAST[1]


def stav(spec, t):
    return stav_obecny(spec, t, _konec_animace(spec))


def obdelnik(spec, styl):
    return OBLAST


def _pozice_tecek(n):
    """Oblouk nad hlavou (od levé strany přes vršek k pravé)."""
    cx, cy, r = SIRKA / 2, 640, 440
    out = []
    for i in range(n):
        uhel = math.radians(200 + i * (140 / max(1, n - 1)))
        out.append((cx + math.cos(uhel) * r * 1.0, cy + math.sin(uhel) * r * 0.8))
    return out


def vykresli(spec, styl, klic):
    t, odchod = rozloz_klic(klic, spec, _konec_animace(spec))
    od = float(spec["od"])
    plat = Image.new("RGBA", (OBLAST[2] - OBLAST[0], OBLAST[3] - OBLAST[1]), (0, 0, 0, 0))
    barvy = _barvy(spec)
    # tečky barev
    vrstva = Image.new("RGBA", plat.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(vrstva)
    for i, ((x, y), b) in enumerate(zip(_pozice_tecek(len(barvy)), barvy)):
        p = (od + t - spec["t_barvy"] - i * KROK_TECKY) / NASKOK
        if p <= 0:
            continue
        r = PRUMER / 2 * pruzne(p)
        x, y = x - OBLAST[0], y - OBLAST[1] + math.sin((od + t) * 2.4 + i) * 5
        d.ellipse((x - r, y - r, x + r, y + r), fill=b + (255,), outline=(255, 255, 255, 255), width=5)
    stin = vrstva.getchannel("A").filter(ImageFilter.GaussianBlur(8)).point(lambda v: int(v * 0.35))
    s_img = Image.new("RGBA", plat.size, (0, 0, 0, 0))
    s_img.putalpha(stin)
    plat.alpha_composite(s_img, (4, 6))
    plat.alpha_composite(vrstva)
    # slovo, které střídá písma
    tf = od + t - spec["t_fonty"]
    if tf > 0:
        i = min(len(PISMA) - 1, int(tf / KROK_PISMA))
        soubor, varianta = PISMA[i]
        f = pismo(soubor, int(spec.get("velikost", 150)), varianta)
        txt = spec.get("text", "fonty")
        meritko = pruzne(min(1.0, tf / NASKOK)) if i == 0 else 1.0
        vrstva = Image.new("RGBA", plat.size, (0, 0, 0, 0))
        dd = ImageDraw.Draw(vrstva)
        stred = (plat.size[0] / 2, int(spec.get("y_slova", 470)) - OBLAST[1])
        dd.text((stred[0] + 4, stred[1] + 6), txt, font=f, fill=(0, 0, 0, 90), anchor="mm")
        dd.text(stred, txt, font=f, fill=(255, 255, 255, 255), anchor="mm")
        if meritko < 0.999:
            w, h = vrstva.size
            m = vrstva.resize((max(1, int(w * meritko)), max(1, int(h * meritko))), Image.BILINEAR)
            vrstva = Image.new("RGBA", plat.size, (0, 0, 0, 0))
            vrstva.alpha_composite(m, (int((w - m.width) / 2), int((h - m.height) / 2)))
        plat.alpha_composite(vrstva)
    return nasob_alfu(plat, odchod), (OBLAST[0], OBLAST[1])
