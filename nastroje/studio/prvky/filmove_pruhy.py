"""Filmové pruhy: černé pruhy nahoře a dole jako v kině, v horním pruhu titulky jako na začátku filmu
(„V HLAVNÍ ROLI MARCELA / Střih: Claude“). Pruhy přijedou, na konci odjedou. Text jen v horním pruhu pod hranicí
220 px (spodek obrazovky zakrývá Instagram).

Zadání Marcely 12. 12. 2026 („už to je na stejné brdo, dej tam nový styl, jako ve filmu“). Pruhy jsou rám obrazu,
nejdou přes hlavu (horní pruh končí nad hlavou), proto vpředu.

Spec v osa["prvky"] (z plánu, Z_PLANU; texty v "nastaveni"):
  {"typ": "filmove_pruhy", "od": 0.1, "do": 4.9, "maly": "V HLAVNÍ ROLI MARCELA", "velky": "Střih: Claude",
   "vyska_nahore": 420, "vyska_dole": 230}
"""
from PIL import Image, ImageDraw

from ..titulky import SIRKA, VYSKA
from ._k_reci import pismo
from ._spolecne import nasob_alfu, stav_obecny

Z_PLANU = True
ZA_HLAVOU = False         # rám obrazu nad hlavou a pod stolem, ne přes osobu
PRIJEZD, ODJEZD = 0.45, 0.5
CERNA = (12, 10, 11, 255)


def z_planu(spec, delka):
    spec["do"] = round(min(delka, float(spec["do"])), 2)


def zvuky(spec):
    return [{"typ": "whoosh", "cas": round(float(spec["od"]), 2), "db": -20},
            {"typ": "whoosh", "cas": round(max(float(spec["od"]), float(spec["do"]) - ODJEZD), 2), "db": -22}]


def pripravit(spec, styl, kontext):
    spec["x"], spec["y"], spec["sirka"], spec["vyska"] = 0, 0, SIRKA, VYSKA
    spec["za_hlavou"] = False     # Kreslic dává prvky za osobu, když to spec výslovně nezakáže; spodní pruh by prosvítal


def stav(spec, t):
    od, do = float(spec["od"]), float(spec["do"])
    if t < od or t >= do:
        return None
    rel, zbyva = t - od, do - t
    if rel < PRIJEZD + 0.6 or (zbyva < ODJEZD and not spec.get("bez_odjezdu")):
        return ("a", int(rel * 30))
    return "s"


def obdelnik(spec, styl):
    return (0, 0, SIRKA, int(spec.get("vyska_nahore", 420)))


def _hladce(q):
    q = max(0.0, min(1.0, q))
    return q * q * (3 - 2 * q)


def vykresli(spec, styl, klic):
    od, do = float(spec["od"]), float(spec["do"])
    rel = (PRIJEZD + 0.6) if klic == "s" else klic[1] / 30.0     # „s“ = pruhy stojí (mezi příjezdem a odjezdem)
    rel = min(rel, do - od)
    vn, vd = int(spec.get("vyska_nahore", 420)), int(spec.get("vyska_dole", 230))
    odjezd = 0.0 if spec.get("bez_odjezdu") else _hladce((rel - (do - od - ODJEZD)) / ODJEZD)
    p = _hladce(rel / PRIJEZD) * (1 - odjezd)
    im = Image.new("RGBA", (SIRKA, VYSKA), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, SIRKA, int(vn * p)), fill=CERNA)
    d.rectangle((0, VYSKA - int(vd * p), SIRKA, VYSKA), fill=CERNA)
    # titulky: malý řádek s prostrkaným písmem, pod ním velký řádek kurzívou; naskočí po příjezdu pruhů
    a = _hladce((rel - 0.12) / 0.22) * (1 if spec.get("bez_odjezdu") else 1 - _hladce((rel - (do - od - ODJEZD)) / (ODJEZD * 0.6)))
    if a > 0.01:
        txt = Image.new("RGBA", (SIRKA, vn), (0, 0, 0, 0))
        dt = ImageDraw.Draw(txt)
        f_m = pismo("Montserrat-wght.ttf", 30, "Medium")
        maly = spec.get("maly", "")
        mezera = 9
        sirka_m = sum(f_m.getlength(ch) + mezera for ch in maly) - mezera
        x = (SIRKA - sirka_m) / 2
        for ch in maly:
            dt.text((x, 236), ch, font=f_m, fill=(235, 228, 222, 255))
            x += f_m.getlength(ch) + mezera
        f_v = pismo("InstrumentSerif-Italic.ttf", 112)
        dt.text((SIRKA / 2, 352), spec.get("velky", ""), font=f_v, fill=(255, 255, 255, 255), anchor="mm")
        im.alpha_composite(nasob_alfu(txt, a), (0, 0))
    return im, (0, 0)
