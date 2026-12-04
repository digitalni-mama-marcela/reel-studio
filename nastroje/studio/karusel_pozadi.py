"""Karusel: knihovna pozadí slidů. Kreslí náš kód (Pillow + numpy), nic se nestahuje.

  pozadi(druh, sirka, vyska, paleta, seed=0, slide=1, celkem=1, volby=None) -> PIL.Image (RGB)
  druhy()                         seznam (název, popis česky)
  bloky_rozvrh(vyska, slide, ...) kde jsou plochy u druhu „bloky“ (ať text sedí na jedné ploše, ne přes šev)
  barva_textu(img, box, paleta)   barva písma z palety, která je na pozadí v boxu nejčitelnější
  bezpecna_plocha(img, box)       rozptyl barev v boxu (malé číslo = klidná plocha pod text)
  prumer_barvy(img, box)          průměrná barva v boxu (r, g, b)

Pravidla: velikosti jsou konečná velikost kreslení (volající může dát dvojnásobek), všechno se škáluje podle šířky
(jednotka = šířka / 1080), žádné pevné px. Stejné vstupy = stejné pixely (numpy RandomState, žádný hash() ze str).
Pozadí nikdy nesmí zhoršit čitelnost: barvy skvrn, září a sluncí se posunou k základu, dokud má text z palety
kontrast aspoň 4,5 : 1 (WCAG AA). Slide a celkem: karusel je jedna dlouhá plocha (panoráma), každý slide je její
okno, takže tvary pokračují přes hranu slidu a celý karusel drží jednu rodinu.
"""
import colorsys
import math
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageStat

from . import cesty

ZAKLAD = 1080                     # šířka, ke které jsou vztažené všechny míry (jednotka u = sirka / 1080)
AA = 4.5                          # cílový kontrast textu na pozadí
CERNA, BILA = (0.0, 0.0, 0.0), (255.0, 255.0, 255.0)
SLONOVINA = (250.0, 246.0, 236.0)
NOC = (15.0, 15.0, 19.0)
PISMO_OBRI = "Montserrat-wght.ttf"

POPISY = {
    "plna": "Plná barva pozadí, na přání s jemným zrnem.",
    "papir": "Teplý papír s jemnými skvrnami a zrnem, volitelně linky, tečky nebo čtverečky.",
    "aura": "Měkký přechod z rozmazaných skvrn v odstínech palety, na každém slidu se posune.",
    "bloky": "Dvě až tři plné barevné plochy, rozvržení se střídá podle slidu.",
    "noc": "Skoro černá s jemnou mřížkou a jednou září v barvě zvýraznění.",
    "plakat": "Retro plakát: sytá barva, rastr z teček v rohu a jemné paprsky.",
    "luxus": "Slonová kost s dvojitým tenkým rámečkem a ozdobami v rozích.",
    "slunce": "Tmavé pozadí, zespodu vychází velké měkké slunce se slabými kruhy.",
    "obri_text": "Obří slabé číslo nebo slovo v pozadí, oříznuté okrajem slidu.",
    "prechod": "Jemný přechod mezi dvěma odstíny palety: svisle, šikmo nebo kruhově.",
}
# výchozí síla zrna 0..1 (1 = směrodatná odchylka 3 % rozsahu); volby {"zrno": x} ji přepíše
ZRNO = {"plna": 0.0, "papir": 0.55, "aura": 0.6, "bloky": 0.15, "noc": 0.45, "plakat": 0.8, "luxus": 0.3,
        "slunce": 0.45, "obri_text": 0.3, "prechod": 0.3}
BLOKY = ("horni_pole", "sikmy_pas", "spodni_pole", "tri_pole")   # střídají se podle čísla slidu


# ------------------------------------------------------------------ barvy
def _rgb(h):
    if isinstance(h, str):
        s = h.strip().lstrip("#")
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        if len(s) != 6:
            raise ValueError("barva %r není ve tvaru #RRGGBB" % h)
        return tuple(float(int(s[i:i + 2], 16)) for i in (0, 2, 4))
    return tuple(float(c) for c in h[:3])


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(int(round(max(0.0, min(255.0, c)))) for c in _rgb(rgb))


def _mix(a, b, t):
    """Barva mezi a a b (t = 0 je a, 1 je b)."""
    a, b = _rgb(a), _rgb(b)
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def _jas(rgb):
    c = [max(0.0, min(255.0, x)) / 255 for x in _rgb(rgb)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def kontrast(a, b):
    la, lb = sorted((_jas(a), _jas(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _hlidej(barva, text, kotva, cil=AA):
    """Posune barvu ke kotvě (obvykle základ pozadí), dokud na ní text nemá kontrast aspoň cil."""
    if kontrast(barva, text) >= cil or kontrast(kotva, text) < cil:
        return _rgb(barva)
    lo, hi = 0.0, 1.0                      # podíl kotvy
    for _ in range(16):
        mid = (lo + hi) / 2
        if kontrast(_mix(barva, kotva, mid), text) >= cil:
            hi = mid
        else:
            lo = mid
    return _mix(barva, kotva, hi)


def _odstin(barva, posun, syt=1.0):
    """Stejná barva s otočeným odstínem (posun 0..1 kola), sytost krát syt."""
    r, g, b = (c / 255 for c in _rgb(barva))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb((hh + posun) % 1.0, ll, max(0.0, min(1.0, ss * syt)))
    return (r * 255, g * 255, b * 255)


class _Paleta:
    """Paleta volajícího doplněná o odvozené tóny (tmavá a světlá krajní barva, světlý/tmavý text)."""

    def __init__(self, p):
        p = p or {}
        self.zaklad = _rgb(p.get("pozadi") or "#FBF6EF")
        self.svetly_zaklad = _jas(self.zaklad) > 0.3
        self.text = _rgb(p.get("text") or ("#2E2A2C" if self.svetly_zaklad else "#F3EAD8"))
        self.zv = _rgb(p.get("zvyrazneni") or _mix(self.zaklad, self.text, 0.5))
        if p.get("tmava"):
            self.tmava = _rgb(p["tmava"])
        else:
            t = min((self.text, self.zaklad, self.zv), key=_jas)
            while _jas(t) > 0.06:
                t = _mix(t, CERNA, 0.15)
            self.tmava = t
        if p.get("svetla"):
            self.svetla = _rgb(p["svetla"])
        else:
            s = max((self.text, self.zaklad), key=_jas)
            while _jas(s) < 0.75:
                s = _mix(s, BILA, 0.15)
            self.svetla = s

    def kandidati(self):
        """Barvy písma v pořadí, v jakém je chceme: text palety, pak její ostatní barvy, nakonec bílá a černá."""
        return [self.text, self.zaklad, self.svetla, self.tmava, BILA, (17.0, 17.0, 17.0)]

    def text_na(self, barva):
        for c in self.kandidati():
            if kontrast(c, barva) >= AA:
                return c
        return max(self.kandidati(), key=lambda c: kontrast(c, barva))


# ------------------------------------------------------------------ pomocné vrstvy
class _K:
    """Kontext kreslení jednoho pozadí."""

    def __init__(self, druh, w, h, p, seed, slide, celkem, volby):
        self.druh, self.w, self.h, self.p = druh, w, h, p
        self.u = w / ZAKLAD
        self.r = h / w                                  # výška v jednotkách šířky
        self.slide, self.celkem = slide, celkem
        self.t = (min(max(slide, 1), celkem) - 1) / (celkem - 1) if celkem > 1 else 0.5
        self.volby = volby
        self.rs = np.random.RandomState(_semeno(seed, druh))            # rodina: stejná pro všechny slidy
        self.rz = np.random.RandomState(_semeno(seed, druh, slide))     # zrno: jiné na každém slidu
        self.zrno_sila = 0.03 * max(0.0, float(volby.get("zrno", ZRNO[druh])))

    # malá mřížka pro hladká pole (kreslí se v malém a zvětší bikubicky)
    def mala(self, sirka=160):
        gw = max(2, min(self.w, sirka))
        gh = max(2, min(self.h, int(round(gw * self.r))))
        return gw, gh

    def souradnice(self, gw, gh, panorama=True):
        """X a Y (v šířkách slidu) pro mřížku gw x gh. X je v panoramatu: slide 2 začíná na x = 1."""
        x = (np.arange(gw, dtype=np.float32) + 0.5) / gw
        if panorama:
            x = x + (self.slide - 1)
        y = (np.arange(gh, dtype=np.float32) + 0.5) / gh * self.r
        return x[None, :], y[:, None]

    def plocha(self, barva):
        a = np.empty((self.h, self.w, 3), np.float32)
        a[:] = _rgb(barva)
        return a

    def zrno(self, a, sila=None):
        sila = self.zrno_sila if sila is None else sila
        if sila <= 0:
            return a
        n = max(1.0, self.u)                            # zrno ve velikosti pixelu při šířce 1080
        gw, gh = max(1, int(round(self.w / n))), max(1, int(round(self.h / n)))
        z = self.rz.standard_normal((gh, gw)).astype(np.float32)
        if (gw, gh) != (self.w, self.h):
            z = np.asarray(Image.fromarray(z).resize((self.w, self.h), Image.BILINEAR))
        a += (z * (sila * 255))[:, :, None]
        return a


def _semeno(*casti):
    return zlib.crc32("|".join(str(c) for c in casti).encode("utf-8")) & 0xFFFFFFFF


def _zvetsi(pole, w, h):
    """2D float pole zvětšené bikubicky na w x h."""
    pole = np.ascontiguousarray(pole, dtype=np.float32)
    if pole.shape == (h, w):
        return pole
    return np.asarray(Image.fromarray(pole).resize((w, h), Image.BICUBIC))


def _zvetsi_rgb(pole, w, h):
    return np.stack([_zvetsi(pole[:, :, i], w, h) for i in range(3)], axis=2)


def _sum(rs, gw, gh, bunek):
    """Nízkofrekvenční šum (hodnotový): náhodná mřížka zhruba bunek x bunek*poměr, zvětšená na gw x gh, sm. odch. 1."""
    bx = max(2, int(round(bunek)) + 2)
    by = max(2, int(round(bunek * gh / max(gw, 1))) + 2)
    g = rs.standard_normal((by, bx)).astype(np.float32)
    f = _zvetsi(g, gw, gh)
    return (f - f.mean()) / (f.std() + 1e-6)


def _pokryti_car(c, perioda, posun, sirka):
    """Vyhlazené pokrytí rovnoběžných čar (1D): pro středy pixelů c vrátí 0..1."""
    d = np.abs(np.mod(c + 0.5 - posun + perioda / 2, perioda) - perioda / 2)
    return np.clip(sirka / 2 + 0.5 - d, 0.0, 1.0).astype(np.float32)


def _poloz(a, maska, barva):
    """a = a * (1 - maska) + barva * maska (maska 2D 0..1)."""
    m = maska[:, :, None]
    a *= (1.0 - m)
    a += m * np.asarray(_rgb(barva), np.float32)
    return a


def _obraz(a, dither=True):
    if dither:                                   # trojúhelníkový dither ±1 úroveň proti pruhům v přechodech
        rs = np.random.RandomState(1)
        a = a + (rs.random_sample(a.shape[:2]).astype(np.float32) - rs.random_sample(a.shape[:2]).astype(np.float32))[:, :, None]
    return Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8))


# ------------------------------------------------------------------ druhy
def _plna(k):
    return k.zrno(k.plocha(k.p.zaklad))


def _papir(k):
    p = k.p
    zaklad = _mix(p.zaklad, (246.0, 236.0, 218.0), 0.22) if p.svetly_zaklad else p.zaklad
    a = k.plocha(zaklad)
    gw, gh = k.mala(240)
    skvrny = 0.65 * _sum(k.rs, gw, gh, 3) + 0.35 * _sum(k.rs, gw, gh, 9)
    jemne = _sum(k.rs, gw, gh, 45)
    x, y = k.souradnice(gw, gh, panorama=False)
    okraj = ((x - 0.5) / 0.5) ** 2 * 0.5 + ((y - k.r / 2) / (k.r / 2)) ** 2 * 0.5
    znak = -1.0 if p.svetly_zaklad else 1.0                  # světlý papír stárne do tmava, tmavý karton do světla
    pole = skvrny * 0.016 + jemne * 0.006 + znak * 0.03 * np.clip(okraj - 0.35, 0, None) ** 1.5
    pole = _zvetsi(pole, k.w, k.h)
    a += (pole * 255)[:, :, None]
    linky = k.volby.get("linky", "zadne") or "zadne"
    if linky != "zadne":
        nerovnost = 0.82 + 0.18 * np.tanh(_zvetsi(skvrny, k.w, k.h))
        u = k.u
        xs = np.arange(k.w, dtype=np.float32)
        ys = np.arange(k.h, dtype=np.float32)
        if linky == "linkovany":
            per = 62 * u
            m = _pokryti_car(ys, per, per * 2.2, max(1.0, 1.6 * u))[:, None] * np.ones((1, k.w), np.float32)
            a = _poloz(a, m * nerovnost, _mix(zaklad, p.text, 0.16))
            if k.volby.get("okraj"):
                mo = np.clip(max(1.0, 1.8 * u) / 2 + 0.5 - np.abs(xs + 0.5 - 74 * u), 0, 1).astype(np.float32)
                mo = mo[None, :] * np.ones((k.h, 1), np.float32)
                a = _poloz(a, mo * nerovnost, _mix(zaklad, (196.0, 72.0, 64.0), 0.45))
        elif linky == "ctverecky":
            per = 46 * u
            mx = _pokryti_car(xs, per, (k.w % per) / 2, max(1.0, 1.1 * u))
            my = _pokryti_car(ys, per, (k.h % per) / 2, max(1.0, 1.1 * u))
            m = np.maximum(mx[None, :], my[:, None])
            a = _poloz(a, m * nerovnost, _mix(zaklad, p.text, 0.11))
        elif linky == "tecky":
            per = 44 * u
            dx = np.abs(np.mod(xs + 0.5 - (k.w % per) / 2 + per / 2, per) - per / 2)
            dy = np.abs(np.mod(ys + 0.5 - (k.h % per) / 2 + per / 2, per) - per / 2)
            d = np.sqrt(dx[None, :] ** 2 + dy[:, None] ** 2)
            m = np.clip(max(0.8, 2.6 * u) + 0.5 - d, 0, 1)
            a = _poloz(a, m * nerovnost, _mix(zaklad, p.text, 0.22))
        else:
            raise ValueError("linky „%s“ neznám (zadne, linkovany, tecky, ctverecky)." % linky)
    return k.zrno(a)


def _aura(k):
    p = k.p
    zaklad = p.zaklad
    if p.svetly_zaklad:
        barvy = [_mix(zaklad, p.zv, 0.55), _mix(zaklad, _odstin(p.zv, 0.07, 0.9), 0.5),
                 _mix(zaklad, BILA, 0.7), _mix(zaklad, _odstin(p.zv, -0.08, 0.8), 0.42), _mix(zaklad, p.zv, 0.32)]
    else:
        barvy = [_mix(zaklad, p.zv, 0.5), _mix(zaklad, _odstin(p.zv, 0.07, 0.9), 0.35),
                 _mix(zaklad, CERNA, 0.35), _mix(zaklad, p.text, 0.12), _mix(zaklad, _odstin(p.zv, -0.08), 0.3)]
    barvy = [_hlidej(c, p.text, zaklad) for c in barvy]
    n = max(4, int(round(2.2 * k.celkem + 2)))
    rs = k.rs
    xs = np.linspace(-0.25, k.celkem + 0.25, n) + rs.uniform(-0.2, 0.2, n)
    ys = rs.uniform(-0.15, k.r + 0.15, n)
    rx = rs.uniform(0.38, 0.62, n)
    ry = rx * rs.uniform(0.75, 1.35, n)
    uhel = rs.uniform(0, math.pi, n)
    sila = rs.uniform(0.6, 0.9, n)
    poradi = rs.permutation(n)
    gw, gh = k.mala(180)
    x, y = k.souradnice(gw, gh)
    a = np.empty((gh, gw, 3), np.float32)
    a[:] = zaklad
    for i in poradi:
        # skvrny se mezi slidy jemně pohnou (plynou), panoráma drží návaznost přes hranu
        cx = xs[i] + 0.05 * math.sin(k.slide * 0.9 + i)
        cy = ys[i] + 0.04 * math.cos(k.slide * 0.7 + i * 1.3)
        dx, dy = x - cx, y - cy
        c, s = math.cos(uhel[i]), math.sin(uhel[i])
        d2 = ((dx * c + dy * s) / rx[i]) ** 2 + ((-dx * s + dy * c) / ry[i]) ** 2
        al = (sila[i] * np.exp(-d2 * 1.6))[:, :, None]
        a = a * (1 - al) + np.asarray(barvy[i % len(barvy)], np.float32) * al
    return k.zrno(_zvetsi_rgb(a, k.w, k.h))


def bloky_rozvrh(vyska, slide, paleta=None):
    """Kde jsou plochy druhu „bloky“ na slidu (varianta se střídá podle čísla slidu).

    Vrací {"varianta", "sev" (y hlavního švu v px), "pole": [{"od", "do", "role", ("barva", "text")}],
    "text_od", "text_do"} — text_od/text_do je pás, kde je jedna klidná plocha pro text (bez švu).
    U šikmého pásu jsou od/do pásu měřené uprostřed šířky. S paletou přidá ke každé ploše barvu a čitelnou
    barvu písma (hex)."""
    v = BLOKY[(int(slide) - 1) % len(BLOKY)]
    H = float(vyska)
    if v == "horni_pole":
        pole = [(0, 0.42, "kontrast"), (0.42, 1.0, "pozadi")]
        sev, text = 0.42, (0.48, 1.0)
    elif v == "sikmy_pas":
        pole = [(0, 0.16, "pozadi"), (0.16, 0.30, "zvyrazneni"), (0.30, 1.0, "pozadi")]
        sev, text = 0.30, (0.42, 1.0)
    elif v == "spodni_pole":
        pole = [(0, 0.40, "pozadi"), (0.40, 1.0, "kontrast")]
        sev, text = 0.40, (0.46, 1.0)
    else:                                         # tri_pole: horní plocha, tenký pruh zvýraznění, základ
        pole = [(0, 0.34, "kontrast"), (0.34, 0.375, "zvyrazneni"), (0.375, 1.0, "pozadi")]
        sev, text = 0.375, (0.44, 1.0)
    out = {"varianta": v, "sev": int(round(sev * H)), "text_od": int(round(text[0] * H)),
           "text_do": int(round(text[1] * H)),
           "pole": [{"od": int(round(a * H)), "do": int(round(b * H)), "role": r} for a, b, r in pole]}
    if paleta is not None:
        p = _Paleta(paleta)
        for f in out["pole"]:
            c = _barva_bloku(p, f["role"])
            f["barva"], f["text"] = _hex(c), _hex(p.text_na(c))
    return out


def _barva_bloku(p, role):
    if role == "pozadi":
        return p.zaklad
    if role == "zvyrazneni":
        return p.zv
    # kontrastní plocha: barva textu palety (krémová plocha na tmavé, švestková na světlé), jinak krajní tón
    if kontrast(p.text, p.zaklad) >= 3:
        return p.text
    return p.tmava if p.svetly_zaklad else p.svetla


def _bloky(k):
    p = k.p
    roz = bloky_rozvrh(k.h, k.slide)
    a = k.plocha(p.zaklad)
    ys = np.arange(k.h, dtype=np.float32) + 0.5
    xs = np.arange(k.w, dtype=np.float32) + 0.5
    for f in roz["pole"]:
        if f["role"] == "pozadi":
            continue
        barva = _barva_bloku(p, f["role"])
        if roz["varianta"] == "sikmy_pas":
            # pás stoupá zleva doprava; od/do platí uprostřed šířky
            sklon = 0.10 * k.h
            stred = (xs - k.w / 2) / max(k.w, 1) * -sklon
            horni = f["od"] + stred[None, :]
            dolni = f["do"] + stred[None, :]
            m = np.clip(ys[:, None] - horni + 0.5, 0, 1) * np.clip(dolni - ys[:, None] + 0.5, 0, 1)
        else:
            m = (np.clip(ys - f["od"] + 0.5, 0, 1) * np.clip(f["do"] - ys + 0.5, 0, 1))[:, None] \
                * np.ones((1, k.w), np.float32)
        a = _poloz(a, m.astype(np.float32), barva)
    return k.zrno(a)


def _noc(k):
    p = k.p
    zaklad = _mix(p.tmava, NOC, 0.5)
    while _jas(zaklad) > 0.012:
        zaklad = _mix(zaklad, CERNA, 0.2)
    svetlo = p.svetla
    zare = _hlidej(_mix(zaklad, p.zv, 0.6), svetlo, zaklad)
    # záře: v horní části (text je dole), mezi slidy putuje panorámou
    cx = k.rs.uniform(0.3, 0.7) + (k.slide - 1) + 0.28 * math.sin(k.rs.uniform(0, 6.28) + k.slide * 1.7)
    cy = k.rs.uniform(0.18, 0.42) * k.r
    gw, gh = k.mala(160)
    x, y = k.souradnice(gw, gh)
    tvar = np.exp(-(((x - cx) / 0.62) ** 2 + ((y - cy) / 0.55) ** 2) * 1.8).astype(np.float32)
    tvar = _zvetsi(tvar, k.w, k.h)
    a = k.plocha(zaklad)
    a = _poloz(a, tvar, zare)
    # mřížka 1 px (škálovaná), ~6 %, u záře o kus jasnější
    per = 72 * k.u
    lw = max(1.0, round(k.u))
    xs = np.arange(k.w, dtype=np.float32)
    ys = np.arange(k.h, dtype=np.float32)
    mx = _pokryti_car(xs, per, (k.w % per) / 2, lw)
    my = _pokryti_car(ys, per, (k.h % per) / 2, lw)
    m = np.maximum(mx[None, :], my[:, None]) * (0.045 + 0.035 * tvar)
    a = _poloz(a, m, svetlo)
    return k.zrno(a)


def _plakat(k):
    p = k.p
    podklad = k.volby.get("podklad", "zvyrazneni")
    zaklad = p.zv if podklad == "zvyrazneni" else p.zaklad
    svetly = _jas(zaklad) > 0.25
    inkoust = _mix(zaklad, p.tmava, 0.85) if svetly else _mix(zaklad, p.svetla, 0.85)
    vzor = k.volby.get("vzor", "obe")
    a = k.plocha(zaklad)
    u = k.u
    if vzor in ("obe", "paprsky"):
        # paprsky ze středu pod spodní hranou: střídání světlejších a tmavších klínů o ±2,5 %
        gw, gh = k.w, k.h
        ox, oy = k.w * 0.5, k.h * 1.12
        xs = np.arange(gw, dtype=np.float32) + 0.5 - ox
        ys = np.arange(gh, dtype=np.float32) + 0.5 - oy
        th = np.arctan2(ys[:, None], xs[None, :])
        rr = np.sqrt(xs[None, :] ** 2 + ys[:, None] ** 2)
        N = 16
        v = np.clip(0.5 + np.sin(N * th + k.rs.uniform(0, 1)) * rr / N, 0, 1) * 2 - 1
        sila = 0.014 * np.clip(rr / (0.25 * k.w), 0, 1)       # u středu splývá, ať nevzniká uzel
        a += (v * sila * 255 * (1 if not svetly else -1))[:, :, None]
    if vzor in ("obe", "tecky"):
        # rastr v horním rohu (střídá se levý/pravý), tečky se ke středu zmenšují
        vpravo = k.slide % 2 == 1
        R = 0.78 * k.w
        bw, bh = min(k.w, int(math.ceil(R))), min(k.h, int(math.ceil(R * 0.9)))
        x0 = k.w - bw if vpravo else 0
        xs = np.arange(x0, x0 + bw, dtype=np.float32) + 0.5
        ys = np.arange(0, bh, dtype=np.float32) + 0.5
        rx = (xs - (k.w if vpravo else 0))[None, :]
        ry = ys[:, None]
        d_roh = np.sqrt(rx ** 2 + ry ** 2)
        cell = 24 * u
        q = (rx + ry) / math.sqrt(2)
        w2 = (rx - ry) / math.sqrt(2)
        dq = np.mod(q, cell) - cell / 2
        dw = np.mod(w2, cell) - cell / 2
        d = np.sqrt(dq ** 2 + dw ** 2)
        polomer = 0.5 * cell * np.clip(1 - d_roh / R, 0, 1) ** 1.3
        m = np.clip(polomer - d + 0.5, 0, 1) * (polomer > 0.35 * u)
        oblast = a[0:bh, x0:x0 + bw]
        a[0:bh, x0:x0 + bw] = _poloz(oblast, (m * 0.22).astype(np.float32), inkoust)
    return k.zrno(a)


def _luxus(k):
    p = k.p
    zaklad = _mix(p.zaklad, SLONOVINA, 0.55) if p.svetly_zaklad else p.zaklad
    a = k.plocha(zaklad)
    gw, gh = k.mala(120)
    x, y = k.souradnice(gw, gh, panorama=False)
    vin = ((x - 0.5) / 0.5) ** 2 + ((y - k.r / 2) / (k.r / 2)) ** 2
    a += (_zvetsi(-0.018 * vin * (1 if p.svetly_zaklad else 0.6), k.w, k.h) * 255)[:, :, None]
    ss = 2 if k.w < 1600 else 1                       # malé kreslení: rámeček ve dvojnásobku kvůli hladkým hranám
    W, H, u = k.w * ss, k.h * ss, k.u * ss
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    o1, o2 = 40 * u, 54 * u                            # vnější a vnitřní linka
    w1, w2 = max(1, int(round(2.4 * u))), max(1, int(round(1.1 * u)))
    f1, f2 = int(255 * 0.40), int(255 * 0.30)
    if W - 1 - o1 > o1 and H - 1 - o1 > o1:          # na drobném formátu se rámeček nevejde, zůstane jen papír
        d.rectangle([o1, o1, W - 1 - o1, H - 1 - o1], outline=f1, width=w1)
    c = 30 * u                                         # vnitřní rámeček s vykrojenými rohy (čtvrtkruh dovnitř)
    L, T, R, B = o2, o2, W - 1 - o2, H - 1 - o2
    if R - L > 2 * c and B - T > 2 * c:
        for xa, ya, xb, yb in ((L + c, T, R - c, T), (L + c, B, R - c, B), (L, T + c, L, B - c), (R, T + c, R, B - c)):
            d.line([xa, ya, xb, yb], fill=f2, width=w2)
        for cx, cy, start in ((L, T, 0), (R, T, 90), (R, B, 180), (L, B, 270)):
            d.arc([cx - c, cy - c, cx + c, cy + c], start, start + 90, fill=f2, width=w2)
        # drobný kosočtverec ve výklenku každého rohu (ve středu vykrojení) a malý kroužek na vnitřní lince
        s = 7 * u
        for cx, cy in ((L, T), (R, T), (L, B), (R, B)):
            d.polygon([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)], fill=f1)
        tecka = 3.2 * u
        for cx, cy in (((L + R) / 2, T), ((L + R) / 2, B)):
            d.ellipse([cx - tecka, cy - tecka, cx + tecka, cy + tecka], fill=f1)
    if ss > 1:
        m = m.resize((k.w, k.h), Image.LANCZOS)
    a = _poloz(a, np.asarray(m, np.float32) / 255, p.text)
    return k.zrno(a)


def _slunce(k):
    p = k.p
    zaklad = p.zaklad if _jas(p.zaklad) < 0.12 else p.tmava
    svetlo = p.svetla if _jas(p.svetla) > _jas(p.text) or _jas(p.text) < 0.3 else p.text
    if kontrast(svetlo, zaklad) < AA:
        svetlo = BILA
    u = k.u
    R = 0.78 * k.w
    # velká kupole, ve které leží celý text; s každým slidem vyjde o kus výš, x se jemně vlní
    cx = k.w * (0.5 + 0.04 * math.sin(k.slide * 1.1 + k.rs.uniform(0, 6.28)))
    vrchol = k.h * (0.50 - 0.06 * k.t)
    cy = vrchol + R
    # slunce drží odstín zvýraznění: když je na světlý text moc světlé, ztmaví se (ne do šeda se základem)
    stin = _mix(p.zv, zaklad, 0.35)
    stin = _mix(stin, CERNA, 0.75)
    horni = _hlidej(p.zv, svetlo, stin)
    dolni = _hlidej(_mix(horni, zaklad, 0.45), svetlo, zaklad)
    obloha_nahore = _mix(zaklad, CERNA, 0.28)
    obloha_dole = _hlidej(_mix(zaklad, p.zv, 0.14), svetlo, zaklad)
    ys = np.arange(k.h, dtype=np.float32) + 0.5
    xs = np.arange(k.w, dtype=np.float32) + 0.5
    ty = (ys / max(k.h, 1))[:, None, None]
    a = np.asarray(obloha_nahore, np.float32) * (1 - ty) + np.asarray(obloha_dole, np.float32) * ty
    a = np.broadcast_to(a, (k.h, k.w, 3)).astype(np.float32)
    dist = np.sqrt((xs[None, :] - cx) ** 2 + (ys[:, None] - cy) ** 2)
    # záře kolem slunce
    halo = np.exp(-np.clip(dist - R, 0, None) / (0.22 * k.w)) * 0.22
    a = _poloz(a, halo.astype(np.float32), dolni)
    # slabé soustředné kruhy
    for nasobek, sila in ((1.16, 0.26), (1.34, 0.17), (1.56, 0.10)):
        m = np.clip(max(1.0, 1.6 * u) / 2 + 0.5 - np.abs(dist - R * nasobek), 0, 1) * sila
        a = _poloz(a, m.astype(np.float32), horni)
    # samotné slunce: měkká hrana, nahoře světlejší
    okraj = max(1.0, 7 * u)
    m = np.clip((R - dist) / okraj + 0.5, 0, 1).astype(np.float32)
    v = np.clip((ys[:, None, None] - (cy - R)) / R, 0, 1)
    barva = np.asarray(horni, np.float32) * (1 - v) + np.asarray(dolni, np.float32) * v
    mm = m[:, :, None]
    a = a * (1 - mm) + barva * mm
    return k.zrno(np.ascontiguousarray(a, dtype=np.float32))


def _pismo(cesta, velikost):
    cesta = Path(cesta) if cesta else cesty.PISMA / PISMO_OBRI
    velikost = max(1, int(velikost))
    try:
        f = ImageFont.truetype(str(cesta), velikost)
    except OSError:
        return ImageFont.load_default(size=velikost)
    try:
        osy = f.get_variation_axes()
        if osy:
            f.set_variation_by_axes([min(max(800, a["minimum"]), a["maximum"]) if i == 0 else a["default"]
                                     for i, a in enumerate(osy)])
    except (OSError, AttributeError):
        pass
    return f


def _obri_text(k):
    p = k.p
    text = str(k.volby.get("text") or k.slide)
    sila = float(k.volby.get("sila", 0.07 if p.svetly_zaklad else 0.05))
    a = k.plocha(p.zaklad)
    zkus = _pismo(k.volby.get("pismo"), 400)
    l, t, r, b = zkus.getbbox(text, anchor="ls")
    sw, sh = max(1, r - l), max(1, b - t)
    kratky = len(text) <= 3
    # krátké číslo přes celou výšku, delší slovo širší než slide; v obou případech ho okraj ořízne
    meritko = (1.08 * k.h / sh) if kratky else min(1.3 * k.w / sw, 0.62 * k.h / sh)
    meritko = min(meritko, 1.25 * k.w / sw) if kratky else meritko
    f = _pismo(k.volby.get("pismo"), 400 * meritko)
    l, t, r, b = f.getbbox(text, anchor="ls")
    vpravo = k.slide % 2 == 1
    cx = k.w * (0.62 if vpravo else 0.38) if kratky else k.w * (0.56 if vpravo else 0.44)
    cy = k.h * (0.40 if kratky else 0.30)
    m = Image.new("L", (k.w, k.h), 0)
    ImageDraw.Draw(m).text((cx - (l + r) / 2, cy - (t + b) / 2), text, font=f, fill=255, anchor="ls")
    a = _poloz(a, np.asarray(m, np.float32) / 255 * sila, p.text)
    return k.zrno(a)


def _prechod(k):
    p = k.p
    zaklad = p.zaklad
    if p.svetly_zaklad:
        c1, c2 = _mix(zaklad, BILA, 0.5), _mix(zaklad, p.zv, 0.34)
    else:
        c1, c2 = _mix(zaklad, CERNA, 0.4), _mix(_mix(zaklad, p.svetla, 0.10), p.zv, 0.12)
    c1, c2 = _hlidej(c1, p.text, zaklad), _hlidej(c2, p.text, zaklad)
    smer = k.volby.get("smer", "svisle")
    gw, gh = k.mala(200)
    x, y = k.souradnice(gw, gh, panorama=False)
    if smer == "svisle":
        t = np.broadcast_to(y / k.r, (gh, gw))
    elif smer == "uhlopricne":
        # sudé slidy zrcadlené: pravá hrana slidu navazuje barvou na levou hranu dalšího
        xx = x if k.slide % 2 == 1 else 1 - x
        t = (xx * 0.4 + (y / k.r) * 0.6)
    elif smer == "kruhovy":
        sx = 0.22 if k.slide % 2 == 1 else 0.78
        t = np.sqrt((x - sx) ** 2 + (y - 0.18 * k.r) ** 2) / math.hypot(0.8, 0.85 * k.r)
    else:
        raise ValueError("směr „%s“ neznám (svisle, uhlopricne, kruhovy)." % smer)
    t = np.clip(t, 0, 1)
    t = (t * t * (3 - 2 * t))[:, :, None]
    a = np.asarray(c1, np.float32) * (1 - t) + np.asarray(c2, np.float32) * t
    return k.zrno(_zvetsi_rgb(a.astype(np.float32), k.w, k.h))


_KRESLIC = {"plna": _plna, "papir": _papir, "aura": _aura, "bloky": _bloky, "noc": _noc, "plakat": _plakat,
            "luxus": _luxus, "slunce": _slunce, "obri_text": _obri_text, "prechod": _prechod}


# ------------------------------------------------------------------ veřejné API
def druhy():
    """Seznam (název, popis česky) všech druhů pozadí."""
    return [(n, POPISY[n]) for n in _KRESLIC]


def pozadi(druh, sirka, vyska, paleta, seed=0, slide=1, celkem=1, volby=None):
    """Nakreslí pozadí slidu. Vrací PIL.Image RGB v dané velikosti.

    img.info["barva_textu"] je barva písma z palety, která je na pozadí ve spodní části slidu nejčitelnější
    (tam karusel kreslí text). U „noc“ a „slunce“ je to světlá barva, u „bloky“ použij bloky_rozvrh."""
    if druh not in _KRESLIC:
        raise ValueError("Pozadí „%s“ neznám. Na výběr: %s." % (druh, ", ".join(_KRESLIC)))
    w, h = max(1, int(sirka)), max(1, int(vyska))
    celkem = max(1, int(celkem))
    slide = max(1, int(slide))
    k = _K(druh, w, h, _Paleta(paleta), int(seed), slide, celkem, dict(volby or {}))
    img = _obraz(_KRESLIC[druh](k), dither=druh not in ("plna",) or k.zrno_sila > 0)
    img.info["druh_pozadi"] = druh
    img.info["barva_textu"] = barva_textu(img, None, paleta)
    return img


def _box(img, box):
    w, h = img.size
    if box is None:                               # kde karusel kreslí text: dole, na střed
        box = (0.09, 0.55, 0.91, 0.92)
    x0, y0, x1, y1 = box
    if all(isinstance(v, float) and 0 <= v <= 1 for v in box):
        x0, x1, y0, y1 = x0 * w, x1 * w, y0 * h, y1 * h
    x0, x1 = sorted((int(round(x0)), int(round(x1))))
    y0, y1 = sorted((int(round(y0)), int(round(y1))))
    x0, y0 = max(0, min(w - 1, x0)), max(0, min(h - 1, y0))
    x1, y1 = max(x0 + 1, min(w, x1)), max(y0 + 1, min(h, y1))
    return (x0, y0, x1, y1)


def prumer_barvy(img, box=None):
    """Průměrná barva (r, g, b) v boxu (x0, y0, x1, y1) v px, nebo v podílech 0..1 (float)."""
    st = ImageStat.Stat(img.convert("RGB").crop(_box(img, box)))
    return tuple(int(round(c)) for c in st.mean[:3])


def bezpecna_plocha(img, box=None):
    """Rozptyl barev v boxu (průměr přes kanály R, G, B). Plná barva = 0; zrno papíru ~ desítky; přes šev stovky."""
    st = ImageStat.Stat(img.convert("RGB").crop(_box(img, box)))
    return float(sum(st.var[:3]) / 3)


def barva_textu(img, box, paleta):
    """Barva písma (hex) pro box: text palety, když má na průměrné barvě kontrast aspoň 4,5 : 1, jinak další
    barva palety (základ, světlá, tmavá), nakonec bílá nebo skoro černá."""
    return _hex(_Paleta(paleta).text_na(prumer_barvy(img, box)))


# ------------------------------------------------------------------ přehled pro oko (vzorky do vysledky-testu)
PALETY_UKAZKA = {
    "krem-svestka-ruzova": {"pozadi": "#FBF6EF", "text": "#4A3340", "zvyrazneni": "#D48BA0"},
    "zelena-krem-horcice": {"pozadi": "#1F3A2E", "text": "#F3EAD8", "zvyrazneni": "#D9A33A"},
    "bila-cerna-kobalt": {"pozadi": "#FFFFFF", "text": "#111111", "zvyrazneni": "#2F5BEA"},
}
VOLBY_UKAZKA = {"papir": {"linky": "linkovany", "okraj": True}, "obri_text": {"text": "3"},
                "prechod": {"smer": "uhlopricne"}, "plna": {"zrno": 0.4}}


def _ukazkovy_text(img, paleta, druh, slide=1):
    """Do vzorku napíše nadpis tam, kde ho kreslí karusel (dole na střed), barvou z barva_textu."""
    w, h = img.size
    u = w / ZAKLAD
    if druh == "bloky":
        roz = bloky_rozvrh(h, slide, paleta)
        pole = [f for f in roz["pole"] if f["od"] <= int(0.75 * h) < f["do"]][0]
        barva = pole["text"]
    else:
        barva = barva_textu(img, None, paleta)
    d = ImageDraw.Draw(img)
    f = _pismo(cesty.PISMA / "PlayfairDisplay-wght.ttf", 92 * u)
    try:
        f.set_variation_by_axes([600])
    except (OSError, AttributeError):
        pass
    radky = ["Tři věci, které", "dělám jinak"]
    y = h - 120 * u - len(radky) * 110 * u
    for r in radky:
        d.text((w / 2, y), r, font=f, fill=barva, anchor="ma")
        y += 110 * u
    return img


def prehled(slozka, sirka=1080, vyska=1440, nahled=300):
    """Nakreslí přehled všech druhů ve třech ukázkových paletách (prehled.jpg) a série přes 5 slidů."""
    slozka = Path(slozka)
    slozka.mkdir(parents=True, exist_ok=True)
    pis = _pismo(cesty.PISMA / "Inter-wght.ttf", 22)
    nh = int(nahled * vyska / sirka)
    mezera, hlava, bok = 16, 44, 230
    sloupce = list(_KRESLIC)
    W = bok + len(sloupce) * (nahled + mezera)
    H = hlava + len(PALETY_UKAZKA) * (nh + mezera)
    list_ = Image.new("RGB", (W, H), (236, 234, 230))
    d = ImageDraw.Draw(list_)
    for j, druh in enumerate(sloupce):
        d.text((bok + j * (nahled + mezera) + nahled / 2, 12), druh, font=pis, fill=(40, 40, 40), anchor="ma")
    for i, (jmeno, pal) in enumerate(PALETY_UKAZKA.items()):
        y = hlava + i * (nh + mezera)
        d.text((12, y + nh / 2), jmeno.replace("-", "\n"), font=pis, fill=(40, 40, 40), anchor="lm")
        for j, druh in enumerate(sloupce):
            img = pozadi(druh, sirka, vyska, pal, seed=7, slide=1, celkem=5, volby=VOLBY_UKAZKA.get(druh))
            img = _ukazkovy_text(img, pal, druh)
            if i == 0 or druh in ("aura", "slunce", "plakat"):
                img.save(slozka / ("%s_%s.jpg" % (druh, jmeno)), quality=90)
            list_.paste(img.resize((nahled, nh), Image.LANCZOS), (bok + j * (nahled + mezera), y))
    list_.save(slozka / "prehled.jpg", quality=90)
    for druh, pal in (("aura", "krem-svestka-ruzova"), ("slunce", "zelena-krem-horcice"),
                      ("bloky", "krem-svestka-ruzova"), ("noc", "bila-cerna-kobalt")):
        pas = Image.new("RGB", (5 * 216, 288))
        for s in range(1, 6):
            img = pozadi(druh, sirka, vyska, PALETY_UKAZKA[pal], seed=7, slide=s, celkem=5)
            img = _ukazkovy_text(img, PALETY_UKAZKA[pal], druh, s)
            pas.paste(img.resize((216, 288), Image.LANCZOS), ((s - 1) * 216, 0))
        pas.save(slozka / ("serie-%s.jpg" % druh), quality=90)
    return slozka / "prehled.jpg"
