"""Hook na pozadí: obří nápis za osobou jako na obálce časopisu, řádky dopadají jeden po druhém (malý řádek kurzívou,
velké řádky přes celou šířku). Osoba stojí před nápisem (maska), takže hlava část písmen zakryje a je to „za ní“.

Zadání Marcely 12. 12. 2026: „hookem na pozadí: Nechci se učit stříhat videa.“ Jde za osobu (maska).

Spec v osa["prvky"] (z plánu, Z_PLANU; řádky v "nastaveni"):
  {"typ": "hook_pozadi", "od": 0.1, "do": 4.9,
   "radky": ["*Nechci se učit*", "STŘÍHAT", "VIDEA."],    # řádek mezi hvězdičkami = malá kurzíva
   "y": 240, "krok": 0.28, "sirka_textu": 900}
"""
from PIL import Image, ImageDraw, ImageFilter

from ..titulky import SIRKA
from ._k_reci import pismo
from ._spolecne import nasob_alfu, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
DOPAD = 0.22              # řádek dopadne ze 125 % na 100 %
MEZERA = 6
BILA = (255, 255, 255, 255)


def z_planu(spec, delka):
    spec["od"] = 0.1 if float(spec["od"]) < 0.5 else spec["od"]
    spec["do"] = round(min(delka, float(spec["do"])), 2)


def zvuky(spec):
    return [{"typ": "whoosh" if i == 0 else "vystrel", "cas": round(float(spec["od"]) + i * _krok(spec), 2), "db": -18 if i else -16}
            for i in range(len(_radky(spec)))]


def _krok(spec):
    return float(spec.get("krok", 0.28))


def _radky(spec):
    out = []
    for r in spec.get("radky") or ["*Nechci se učit*", "STŘÍHAT", "VIDEA."]:
        maly = r.startswith("*") and r.endswith("*") and len(r) > 2
        out.append((r.strip("*"), maly))
    return out


def _font(text, maly, sirka):
    if maly:
        return pismo("InstrumentSerif-Italic.ttf", 104)
    vel = 320
    while vel > 80:
        f = pismo("Anton-Regular.ttf", vel)
        if f.getlength(text) <= sirka:
            return f
        vel -= 6
    return pismo("Anton-Regular.ttf", vel)


def _rozlozeni(spec):
    sirka = int(spec.get("sirka_textu", 900))      # „sirka“ přepíše pripravit() na šířku plochy prvku
    y = int(spec.get("y", 240))
    out = []
    for text, maly in _radky(spec):
        f = _font(text, maly, sirka)
        x0, y0, x1, y1 = f.getbbox(text)
        h = y1 - y0
        out.append({"text": text, "maly": maly, "font": f, "y": y - y0, "h": h, "w": x1 - x0, "x0": x0})
        y += h + (MEZERA if not maly else 18)
    return out, y


def _konec(spec):
    return (len(_radky(spec)) - 1) * _krok(spec) + DOPAD


def pripravit(spec, styl, kontext):
    rozl, dno = _rozlozeni(spec)
    spec["x"], spec["y"] = 0, int(spec.get("y", 240)) - 30
    spec["sirka"], spec["vyska"] = SIRKA, dno - spec["y"] + 40


def stav(spec, t):
    return stav_obecny(spec, t, _konec(spec))


def obdelnik(spec, styl):
    return (40, spec["y"], SIRKA - 40, spec["y"] + spec["vyska"])


def vykresli(spec, styl, klic):
    t, odchod = rozloz_klic(klic, spec, _konec(spec))
    rozl, _ = _rozlozeni(spec)
    y_plat = spec["y"]
    plat = Image.new("RGBA", (SIRKA, spec["vyska"]), (0, 0, 0, 0))
    for i, r in enumerate(rozl):
        p = (t - i * _krok(spec)) / DOPAD
        if p <= 0:
            continue
        p = min(1.0, p)
        m = 1.25 - 0.25 * (1 - (1 - p) ** 3)
        vrstva = Image.new("RGBA", (r["w"] + 80, r["h"] + 80), (0, 0, 0, 0))
        d = ImageDraw.Draw(vrstva)
        d.text((40 - r["x0"], 40 - (r["y"] - (r["y"])) - r["font"].getbbox(r["text"])[1]), r["text"], font=r["font"], fill=BILA)
        stin = vrstva.getchannel("A").filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.45))
        s_img = Image.new("RGBA", vrstva.size, (25, 15, 22, 0))
        s_img.putalpha(stin)
        hotovo = Image.new("RGBA", vrstva.size, (0, 0, 0, 0))
        hotovo.alpha_composite(s_img, (0, 6))
        hotovo.alpha_composite(vrstva)
        if m != 1.0:
            hotovo = hotovo.resize((max(1, int(hotovo.width * m)), max(1, int(hotovo.height * m))), Image.BILINEAR)
        hotovo = nasob_alfu(hotovo, min(1.0, p * 2))
        cx = SIRKA / 2
        cy = r["y"] + r["font"].getbbox(r["text"])[1] + r["h"] / 2 - y_plat
        plat.alpha_composite(hotovo, (int(cx - hotovo.width / 2), int(cy - hotovo.height / 2)))
    return nasob_alfu(plat, odchod), (0, y_plat)
