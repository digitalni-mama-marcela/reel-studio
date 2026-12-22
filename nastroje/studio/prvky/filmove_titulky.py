"""Filmové titulkové karty nad hlavou: na každé vyjmenované slovo naskočí elegantní titulek prostrkaným písmem
(Bodoni Moda), který se při nástupu stáhne ze širokého prostrkání (jako titulky na začátku filmu), drží do dalšího
a s tenkou linkou pod sebou. Jde za osobu (maska).

Zadání Marcely 12. 12. 2026 („nový styl, buď kreativní“), věta „přidá nadpis, přiblíží záběr, použije moje barvy
a fonty a dokonce i zvukové efekty“.

Spec v osa["prvky"] (z plánu, Z_PLANU; karty v "nastaveni"):
  {"typ": "filmove_titulky", "od": 12.7, "do": 19.2, "slova": [...],
   "karty": [["nadpis", "NADPIS"], ["přiblíží", "PŘIBLÍŽENÍ"], ["barvy", "BARVY & FONTY"], ["zvukové", "ZVUKY"]],
   "y": 360, "cislovat": true}
"""
from PIL import Image, ImageDraw, ImageFilter

from ..titulky import SIRKA
from ._k_reci import cas_slova, pismo
from ._spolecne import nasob_alfu, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
NASTUP = 0.45
VYSKA_PLOCHY = 300


def z_planu(spec, delka):
    karty = spec.get("karty") or []
    spec["casy"] = []
    posledni = float(spec["od"]) - 0.2
    for slovo, _ in karty:
        c = max(posledni + 0.35, cas_slova(spec, slovo, posledni + 0.7) - 0.05)
        spec["casy"].append(round(c, 2))
        posledni = c
    if spec["casy"]:
        spec["od"] = spec["casy"][0]
        spec["do"] = round(min(delka, max(float(spec["do"]), spec["casy"][-1] + 1.4)), 2)


def zvuky(spec):
    return [{"typ": "klik", "cas": c, "db": -22} for c in spec.get("casy", [])]


def pripravit(spec, styl, kontext):
    spec["y"] = int(spec.get("y") or 360) - VYSKA_PLOCHY // 2
    spec["x"], spec["sirka"], spec["vyska"] = 0, SIRKA, VYSKA_PLOCHY


def stav(spec, t):
    k = stav_obecny(spec, t, None)
    return None if k is None else (k if k[0] == "z" else ("a", int((t - float(spec["od"])) * 30)))


def obdelnik(spec, styl):
    return (80, spec["y"], SIRKA - 80, spec["y"] + spec["vyska"])


def _karta(text, cislo, q, sirka_max=920):
    """Titulek: prostrkání se stahuje z 0,9 em na 0,22 em, průhlednost naskočí."""
    vel = 92
    f = pismo("BodoniModa-wght.ttf", vel, "Regular")
    while vel > 50 and sum(f.getlength(ch) for ch in text) + 0.22 * vel * (len(text) - 1) > sirka_max:
        vel -= 4
        f = pismo("BodoniModa-wght.ttf", vel, "Regular")
    e = 1 - (1 - q) ** 3
    mezera = vel * (0.9 - 0.68 * e)
    im = Image.new("RGBA", (SIRKA, VYSKA_PLOCHY), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sirka = sum(f.getlength(ch) for ch in text) + mezera * (len(text) - 1)
    x = (SIRKA - sirka) / 2
    y = VYSKA_PLOCHY / 2 + 10
    for ch in text:
        d.text((x, y), ch, font=f, fill=(255, 255, 255, 255), anchor="ls")
        x += f.getlength(ch) + mezera
    if cislo:
        f_c = pismo("Montserrat-wght.ttf", 26, "Medium")
        d.text((SIRKA / 2, y - vel - 26), cislo, font=f_c, fill=(255, 255, 255, 230), anchor="ms")
    linka = 140 * e
    d.line((SIRKA / 2 - linka, y + 26, SIRKA / 2 + linka, y + 26), fill=(255, 255, 255, 220), width=3)
    stin = im.getchannel("A").filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.5))
    s = Image.new("RGBA", im.size, (20, 12, 18, 0))
    s.putalpha(stin)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(s, (0, 4))
    out.alpha_composite(im)
    return nasob_alfu(out, min(1.0, q * 2.2))


def vykresli(spec, styl, klic):
    od, do = float(spec["od"]), float(spec["do"])
    t = od + (klic[1] / 30.0 if klic[0] == "a" else (do - od) - klic[1] / 30.0)
    odchod = 1.0 if klic[0] == "a" else max(0.0, min(1.0, (klic[1] / 30.0) / 0.25)) ** 2
    casy, karty = spec.get("casy") or [], spec.get("karty") or []
    i = max((j for j, c in enumerate(casy) if c <= t + 1e-6), default=None)
    if i is None:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0)), (0, spec["y"])
    q = min(1.0, (t - casy[i]) / NASTUP)
    cislo = ("%02d" % (i + 1)) if spec.get("cislovat", True) else None
    im = _karta(karty[i][1], cislo, q)
    return nasob_alfu(im, odchod), (0, spec["y"])
