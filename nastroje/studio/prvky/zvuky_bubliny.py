"""Zvuky jako komiksové bubliny: na „zvukové efekty“ kolem hlavy vyskakují nápisy („ťuk ťuk“, „cink!“, „švih“,
„klik“) a každý zazní přesně ve chvíli, kdy naskočí. Jde za osobu (maska).

Zadání Marcely 11. 12. 2026 (věta „a dokonce i zvukové efekty“): divák zvuky uslyší i uvidí.

Spec v osa["prvky"] (z plánu, Z_PLANU):
  {"typ": "zvuky_bubliny", "od": 8.4, "do": 11.0, "slova": [...], "slovo": "zvukové",
   "bubliny": [{"text": "ťuk ťuk", "zvuk": "klavesa"}, ...]}     # volitelně, jinak výchozí čtyři
"""
from PIL import Image, ImageDraw

from ..titulky import SIRKA
from ._k_reci import cas_slova, pismo
from ._spolecne import KREM, SVESTKOVA, karta, nasob_alfu, pruzne, rozloz_klic, stav_obecny

Z_PLANU = True
ZA_HLAVOU = True          # pravidlo Marcely 3. 11. 2026: efekty vždy za osobou (maska)
VYCHOZI = [{"text": "ťuk ťuk", "zvuk": "klavesa"}, {"text": "cink!", "zvuk": "cink"},
           {"text": "švih", "zvuk": "whoosh"}, {"text": "klik", "zvuk": "klik"}]
POZICE = [(250, 430, -8), (835, 380, 7), (215, 690, 6), (870, 650, -6)]     # střed x, y, náklon (kolem hlavy)
KROK = 0.24
NASKOK = 0.25
OBLAST = (20, 240, SIRKA - 20, 820)


def z_planu(spec, delka):
    zac = cas_slova(spec, spec.get("slovo", "zvukové")) - 0.05
    spec["casy"] = [round(max(0.1, zac + i * KROK), 2) for i in range(len(_bubliny(spec)))]
    spec["od"] = spec["casy"][0]
    spec["do"] = round(min(delka, max(float(spec["do"]), spec["casy"][-1] + 1.1)), 2)


def _bubliny(spec):
    return (spec.get("bubliny") or VYCHOZI)[:len(POZICE)]


def zvuky(spec):
    out = []
    for c, b in zip(spec["casy"], _bubliny(spec)):
        if b.get("zvuk") == "klavesa":
            out += [{"typ": "klavesa", "cas": round(c + k * 0.09, 2), "db": -12} for k in range(2)]
        elif b.get("zvuk"):
            out.append({"typ": b["zvuk"], "cas": c, "db": -14})
    return out


def _konec(spec):
    return spec["casy"][-1] - float(spec["od"]) + NASKOK


def pripravit(spec, styl, kontext):
    spec.setdefault("casy", [round(float(spec["od"]) + i * KROK, 2) for i in range(len(_bubliny(spec)))])
    spec["x"], spec["y"] = OBLAST[0], OBLAST[1]
    spec["sirka"], spec["vyska"] = OBLAST[2] - OBLAST[0], OBLAST[3] - OBLAST[1]


def stav(spec, t):
    return stav_obecny(spec, t, _konec(spec))


def obdelnik(spec, styl):
    return OBLAST


def _bublina(text):
    f = pismo("Shrikhand-Regular.ttf", 62)
    w = int(f.getlength(text)) + 64
    h = 120
    k, pad = karta(w, h, KREM + (255,), 60, stin=80, pad=24)
    ImageDraw.Draw(k).text((pad + w / 2, pad + h / 2 + 4), text, font=f, fill=SVESTKOVA + (255,), anchor="mm")
    return k


def vykresli(spec, styl, klic):
    t, odchod = rozloz_klic(klic, spec, _konec(spec))
    od = float(spec["od"])
    plat = Image.new("RGBA", (OBLAST[2] - OBLAST[0], OBLAST[3] - OBLAST[1]), (0, 0, 0, 0))
    for c, b, (x, y, rot) in zip(spec["casy"], _bubliny(spec), POZICE):
        p = (od + t - c) / NASKOK
        if p <= 0:
            continue
        m = pruzne(p)
        k = _bublina(b["text"])
        k = k.resize((max(1, int(k.width * m)), max(1, int(k.height * m))), Image.BILINEAR).rotate(rot, resample=Image.BICUBIC, expand=True)
        plat.alpha_composite(k, (int(x - OBLAST[0] - k.width / 2), int(y - OBLAST[1] - k.height / 2)))
    return nasob_alfu(plat, odchod), (OBLAST[0], OBLAST[1])
