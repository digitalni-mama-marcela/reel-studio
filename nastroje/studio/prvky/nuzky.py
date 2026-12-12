"""Nůžky přestříhnou obraz: na slovo „sestříhá“ se přes šířku objeví čárkovaná čára a nůžky po ní projedou,
za nimi se obraz „rozstřihne“ (čára se rozestoupí). Se zvukem stříhání. Jde za osobu (maska).

Zadání Marcely 11. 12. 2026 (věta „dám ho Claudovi a on mi ho sestříhá“).

Spec v osa["prvky"] (z plánu, Z_PLANU):
  {"typ": "nuzky", "od": 18.2, "do": 19.4, "slova": [...], "slovo": "sestříhá", "y": 470, "jizda": 0.7}
"""
import math

from PIL import Image, ImageDraw

from ..titulky import SIRKA
from ._k_reci import cas_slova
from ._spolecne import nasob_alfu, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
OKRAJ = 50
VYSKA = 220
BILA = (255, 255, 255, 255)
SVESTKOVA = (74, 51, 64, 255)


def z_planu(spec, delka):
    spec["od"] = round(max(0.1, cas_slova(spec, spec.get("slovo", "sestříhá")) - 0.25), 2)
    spec["do"] = round(min(delka, spec["od"] + float(spec.get("jizda", 0.7)) + 0.9), 2)


def zvuky(spec):
    zac, jizda = float(spec["od"]) + 0.2, float(spec.get("jizda", 0.7))
    return [{"typ": "nuzky", "cas": round(zac + i * jizda / 4, 2), "db": -12} for i in range(4)]


def _konec(spec):
    return 0.2 + float(spec.get("jizda", 0.7)) + 0.2


def pripravit(spec, styl, kontext):
    spec["y"] = int(spec.get("y") or 470) - VYSKA // 2
    spec["x"], spec["sirka"], spec["vyska"] = 0, SIRKA, VYSKA


def stav(spec, t):
    return stav_obecny(spec, t, _konec(spec))


def obdelnik(spec, styl):
    return (OKRAJ, spec["y"], SIRKA - OKRAJ, spec["y"] + spec["vyska"])


def _nuzky(d, x, y, otevreni, m=1.6):
    """Nůžky hrotem doprava, střed čepu v (x, y); otevreni 0..1; m = měřítko."""
    u = math.radians(8 + 18 * otevreni)
    for znam in (-1, 1):
        hx, hy = x + 70 * m * math.cos(u), y + znam * 70 * m * math.sin(u)
        d.line((x - 10 * m, y - znam * 8 * m, hx, hy), fill=BILA, width=int(12 * m))
        d.line((x - 10 * m, y - znam * 8 * m, hx, hy), fill=SVESTKOVA, width=int(5 * m))
        ox, oy = x - 52 * m, y - znam * (22 + 16 * otevreni) * m
        d.ellipse((ox - 24 * m, oy - 18 * m, ox + 24 * m, oy + 18 * m), outline=BILA, width=int(12 * m))
        d.ellipse((ox - 24 * m, oy - 18 * m, ox + 24 * m, oy + 18 * m), outline=SVESTKOVA, width=int(5 * m))
        d.line((x - 4 * m, y, ox + 18 * m, oy + znam * 6 * m), fill=SVESTKOVA, width=int(6 * m))
    d.ellipse((x - 8 * m, y - 8 * m, x + 8 * m, y + 8 * m), fill=SVESTKOVA)


def vykresli(spec, styl, klic):
    t, odchod = rozloz_klic(klic, spec, _konec(spec))
    jizda = float(spec.get("jizda", 0.7))
    im = Image.new("RGBA", (SIRKA, VYSKA), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cy = VYSKA // 2
    q = max(0.0, min(1.0, (t - 0.2) / jizda))
    xn = OKRAJ + (SIRKA - 2 * OKRAJ) * q
    roz = 0 if q <= 0 else 7
    # rozstřižená část (za nůžkami) se rozestoupí, před nůžkami čárkovaná čára
    if q > 0:
        d.line((OKRAJ, cy - roz, xn, cy - roz), fill=BILA, width=5)
        d.line((OKRAJ, cy + roz, xn, cy + roz), fill=BILA, width=5)
    for x in range(int(xn), SIRKA - OKRAJ, 44):
        d.line((x, cy, min(x + 26, SIRKA - OKRAJ), cy), fill=BILA, width=6)
    if q < 1.0 or t < _konec(spec):
        _nuzky(d, xn + 60, cy, abs(math.sin(t * 22)))
    return nasob_alfu(im, odchod), (0, spec["y"])
