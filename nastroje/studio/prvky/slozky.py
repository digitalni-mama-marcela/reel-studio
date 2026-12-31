"""Složka s kurzorem nad hlavou, po kliknutí z ní vyskočí podsložky s popisky kolem hlavy. Jde za osobu (maska).

Zadání Marcely 14. 12. 2026 (reel „Claude je nebezpečnější“, forma ze vzoru: „obsahový plán na celý měsíc“
= složka, ze které se rozbalí nápady, harmonogram, analýza trendů). Vlastní kresba složky a kurzoru, bez loga systému.

Spec v osa["prvky"] (z plánu, Z_PLANU; v "nastaveni"):
  {"typ": "slozky", "od": 9.9, "do": 12.5, "slova": [...], "slovo": "vytváří",
   "podslozky": ["nápady", "harmonogram", "analýza trendů"], "y_slozky": 330,
   "mista": [[225, 600], [855, 600], [870, 880]]}
  slovo      složka naskočí 0,15 s před tímto slovem (výchozí začátek prvku)
  podslozky  1 až 4 popisky; vyskakují po 0,3 s (s "na_slova": true až na první slovo popisku)
  y_slozky   střed hlavní složky (výchozí 330, pod horním bezpečným pásmem)
  mista      středy podsložek (výchozí vlevo a vpravo vedle hlavy a vpravo u ramene)
"""
from PIL import Image, ImageDraw, ImageFilter

from ..titulky import SIRKA
from ._k_reci import cas_slova, pismo
from ._spolecne import hladce, nasob_alfu, pruzne, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)

MODRA = (98, 172, 236)
MODRA_TMAVA = (72, 146, 214)
MODRA_SVETLA = (138, 196, 245)
NASKOK = 0.3              # hlavní složka naskočí
KURZOR_S = 0.4            # kurzor dojede ke složce
VYSKOK_S = 0.35           # podsložka doletí na místo
MEZERA_S = 0.3            # podsložky bez vlastního slova jdou po sobě
HLAVNI = (190, 146)
MALA = (128, 98)
MISTA = [(225, 600), (855, 600), (870, 880), (210, 880)]
Y0, Y1 = 230, 1010        # plocha prvku (nad hlavou a kolem ní)


def _casy(spec):
    """(klik, [časy podsložek]) v sekundách od začátku prvku."""
    od = float(spec["od"])
    klik = NASKOK + KURZOR_S
    casy, dalsi = [], klik + 0.15
    for p in spec.get("podslozky", [])[:4]:
        # na slova jen s "na_slova": true (popisek „analýza“ jinak chytil „Analyzuje“ z další věty, 14. 12. 2026)
        c = cas_slova(spec, p.split()[0], -1.0) - od if (p.split() and spec.get("na_slova")) else -1.0
        c = max(dalsi, c) if c >= 0 else dalsi
        casy.append(round(c, 3))
        dalsi = c + MEZERA_S
    return klik, casy


def z_planu(spec, delka):
    zac = cas_slova(spec, spec.get("slovo", ""), float(spec["od"]) + 0.15)
    spec["od"] = round(max(0.1, zac - 0.15), 2)
    _, casy = _casy(spec)
    konec = spec["od"] + (casy[-1] if casy else 0.0) + VYSKOK_S + 1.0
    spec["do"] = round(min(delka, max(float(spec["do"]), konec)), 2)


def zvuky(spec):
    od = float(spec["od"])
    klik, casy = _casy(spec)
    # klik myši na hlavní složku a u každé podsložky (Marcela 14. 12. 2026: „jako bys klikal myškou u každé složky“)
    return [{"typ": "mys", "cas": round(od + klik, 2), "db": -14}] + \
        [{"typ": "mys", "cas": round(od + c, 2), "db": -15} for c in casy]


def pripravit(spec, styl, kontext):
    spec["x"], spec["y"] = 0, Y0
    spec["sirka"], spec["vyska"] = SIRKA, Y1 - Y0


def stav(spec, t):
    _, casy = _casy(spec)
    return stav_obecny(spec, t, (casy[-1] if casy else 1.0) + VYSKOK_S + 0.3)


def obdelnik(spec, styl):
    return (spec["x"], spec["y"], spec["x"] + spec["sirka"], spec["y"] + spec["vyska"])


def _slozka(w, h):
    """Obrázek složky (bez loga systému): ouško, zadní díl a světlejší přední díl."""
    pad = 16
    im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    stin = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(stin).rounded_rectangle((pad, pad + 8, pad + w, pad + h + 6), radius=int(w * 0.07), fill=(0, 0, 0, 70))
    im.alpha_composite(stin.filter(ImageFilter.GaussianBlur(8)))
    d = ImageDraw.Draw(im)
    r = max(4, int(w * 0.06))
    d.rounded_rectangle((pad, pad, pad + w * 0.42, pad + h * 0.3), radius=r, fill=MODRA_TMAVA)
    d.rounded_rectangle((pad, pad + h * 0.12, pad + w, pad + h), radius=r, fill=MODRA_TMAVA)
    d.rounded_rectangle((pad, pad + h * 0.24, pad + w, pad + h), radius=r, fill=MODRA)
    d.line((pad + r, pad + h * 0.24 + 2, pad + w - r, pad + h * 0.24 + 2), fill=MODRA_SVETLA, width=max(2, int(h * 0.025)))
    return im


def _kurzor(v=62):
    """Šipka kurzoru: bílá s černým obrysem."""
    s = v / 46.0
    body = [(0, 0), (0, 34), (9, 26), (15, 40), (21, 37), (15, 24), (26, 24)]
    im = Image.new("RGBA", (int(40 * s), int(50 * s)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(4 * s + x * s, 4 * s + y * s) for x, y in body], fill=(255, 255, 255), outline=(20, 20, 20), width=max(2, int(2.5 * s)))
    return im


def _stitek(text):
    f = pismo("Montserrat-wght.ttf", 30, "SemiBold")
    w = int(f.getlength(text)) + 34
    im = Image.new("RGBA", (w + 20, 70), (0, 0, 0, 0))
    stin = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(stin).rounded_rectangle((10, 14, 10 + w, 60), radius=23, fill=(0, 0, 0, 60))
    im.alpha_composite(stin.filter(ImageFilter.GaussianBlur(5)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 10, 10 + w, 56), radius=23, fill=(255, 255, 255, 245))
    d.text((10 + w / 2, 33), text, font=f, fill=(40, 40, 40), anchor="mm")
    return im


def _poloz(plat, im, cx, cy, meritko=1.0, alfa=1.0):
    if meritko <= 0.01 or alfa <= 0.01:
        return
    if abs(meritko - 1.0) > 0.003:
        im = im.resize((max(1, int(im.width * meritko)), max(1, int(im.height * meritko))), Image.BILINEAR)
    plat.alpha_composite(nasob_alfu(im, alfa), (int(cx - im.width / 2), int(cy - im.height / 2 - Y0)))


def vykresli(spec, styl, klic):
    klik, casy = _casy(spec)
    t, odchod = rozloz_klic(klic, spec, (casy[-1] if casy else 1.0) + VYSKOK_S + 0.3)
    plat = Image.new("RGBA", (SIRKA, Y1 - Y0), (0, 0, 0, 0))
    hx, hy = SIRKA / 2, float(spec.get("y_slozky") or 330)
    mista = [tuple(m) for m in (spec.get("mista") or MISTA)]
    # podsložky letí z hlavní složky na své místo, pod nimi naskočí popisek
    mala = _slozka(*MALA)
    for i, (txt, c) in enumerate(zip(spec.get("podslozky", [])[:4], casy)):
        q = (t - c) / VYSKOK_S
        if q <= 0:
            continue
        e = hladce(q)
        mx, my = mista[i % len(mista)]
        x, y = hx + (mx - hx) * e, hy + (my - hy) * e - 60 * 4 * e * (1 - e)
        _poloz(plat, mala, x, y, 0.35 + 0.65 * pruzne(min(1.0, q)), min(1.0, q * 3))
        if q > 0.7:
            _poloz(plat, _stitek(txt), mx, my + MALA[1] / 2 + 34, 1.0, min(1.0, (q - 0.7) / 0.5))
    # hlavní složka: naskočí, při kliknutí se krátce zmáčkne
    m = pruzne(min(1.0, t / NASKOK))
    u = (t - klik) / 0.18
    if 0 <= u < 1:
        m *= 1.0 - 0.08 * (1 - abs(2 * u - 1))
    _poloz(plat, _slozka(*HLAVNI), hx, hy, m, min(1.0, t / 0.12))
    # kurzor přijede zprava zdola ke složce, klikne a po vyskočení podsložek zmizí
    if t > NASKOK * 0.5:
        p = hladce((t - NASKOK * 0.5) / (klik - NASKOK * 0.5))
        sx, sy, cx, cy = hx + 230, hy + 190, hx + 40, hy + 18
        konec_k = (casy[0] if casy else klik) + 0.5
        a = 1.0 if t < konec_k else max(0.0, 1 - (t - konec_k) / 0.25)
        km = 0.88 if 0 <= u < 1 else 1.0
        k = _kurzor()
        _poloz(plat, k, sx + (cx - sx) * p + k.width / 2, sy + (cy - sy) * p + k.height / 2, km, a)
    return nasob_alfu(plat, odchod), (spec["x"], spec["y"])
