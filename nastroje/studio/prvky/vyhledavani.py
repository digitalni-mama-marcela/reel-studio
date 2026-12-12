"""Vyhledávací řádek nad hlavou: dotaz se píše po písmenech se zvukem klávesnice a bliká kurzor („dřív jsem to
hledala sama“). Jde za osobu (maska).

Zadání Marcely 11. 12. 2026 (věta „do mluvících videí se mi dřív vůbec nechtělo“). Forma podle inspiračního reelu
(vyhledávání jako připomínka dřívějšího trápení), text je vlastní. Kreslí se obecné pole, žádné logo ani vzhled
konkrétního vyhledávače.

Spec v osa["prvky"] (z plánu, Z_PLANU):
  {"typ": "vyhledavani", "od": 10.7, "do": 13.0, "text": "jak rychle sestříhat Reel?", "rychlost": 17, "y": 300}
"""
from PIL import Image, ImageDraw

from ..titulky import SIRKA
from ._k_reci import pismo
from ._spolecne import SVESTKOVA, karta, nasob_alfu, pruzne, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
SIRKA_POLE, VYSKA_POLE = 880, 116
NASKOK = 0.25
SEDA = (150, 140, 146)


def _psani(spec):
    return len(spec.get("text", "")) / float(spec.get("rychlost", 17))


def z_planu(spec, delka):
    spec["do"] = round(min(delka, max(float(spec["do"]), float(spec["od"]) + NASKOK + _psani(spec) + 1.0)), 2)


def zvuky(spec):
    zac = float(spec["od"]) + NASKOK
    krok = 1.0 / float(spec.get("rychlost", 17))
    return [{"typ": "klavesa", "cas": round(zac + i * krok, 2), "db": -20}
            for i, ch in enumerate(spec.get("text", "")) if ch != " " and i % 2 == 0]


def _konec(spec):
    return NASKOK + _psani(spec) + 0.6


def pripravit(spec, styl, kontext):
    spec["y"] = int(spec.get("y") or kontext["horni"] + 70)
    spec["x"] = (SIRKA - SIRKA_POLE) // 2 - 30
    spec["sirka"], spec["vyska"] = SIRKA_POLE + 60, VYSKA_POLE + 60


def stav(spec, t):
    k = stav_obecny(spec, t, _konec(spec))
    if k == "s":
        return ("s", int(t * 2) % 2)     # kurzor bliká i po dopsání
    return k


def obdelnik(spec, styl):
    return (spec["x"], spec["y"], spec["x"] + spec["sirka"], spec["y"] + spec["vyska"])


def vykresli(spec, styl, klic):
    if klic[0] == "s":
        t, odchod, kurzor = _konec(spec), 1.0, klic[1] == 0
    else:
        t, odchod = rozloz_klic(klic, spec, _konec(spec))
        kurzor = int(t * 2.5) % 2 == 0
    k, pad = karta(SIRKA_POLE, VYSKA_POLE, (255, 255, 255, 245), VYSKA_POLE // 2, stin=70, pad=30)
    d = ImageDraw.Draw(k)
    # lupa
    cx, cy = pad + 62, pad + VYSKA_POLE / 2 - 4
    d.ellipse((cx - 20, cy - 20, cx + 20, cy + 20), outline=SEDA, width=6)
    d.line((cx + 14, cy + 14, cx + 30, cy + 30), fill=SEDA, width=7)
    f = pismo("Montserrat-wght.ttf", 42, "Medium")
    txt = spec.get("text", "")
    psani = _psani(spec)
    n = len(txt) if t >= NASKOK + psani else max(0, int((t - NASKOK) / max(psani, 0.01) * len(txt)))
    x0 = pad + 112
    d.text((x0, pad + VYSKA_POLE / 2), txt[:n], font=f, fill=SVESTKOVA + (255,), anchor="lm")
    if kurzor:
        xk = x0 + f.getlength(txt[:n]) + 6
        d.line((xk, pad + 32, xk, pad + VYSKA_POLE - 32), fill=SVESTKOVA + (255,), width=4)
    m = pruzne(min(1.0, t / NASKOK))
    if m < 0.999:
        k = k.resize((max(1, int(k.width * m)), max(1, int(k.height * m))), Image.BILINEAR)
    x = spec["x"] + (SIRKA_POLE + 2 * pad - k.width) / 2 - pad + 30
    y = spec["y"] + (VYSKA_POLE + 2 * pad - k.height) / 2 - pad + 30
    return nasob_alfu(k, odchod), (int(x), int(y))
