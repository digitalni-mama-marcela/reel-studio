"""Vzhledy karuselu: ať každý karusel nevypadá stejně (Marcela 4. 12. 2026).

Vzhled = písma podle úlohy (nadpis, akcent, text, štítek), styl zvýraznění, pozadí, rozvržení (zarovnání, poloha textu),
rytmus barev mezi slidy, podoba krabičky „ulož si“, screenshotu a klíčového slova. Barvy jsou vždycky její (paleta
karuselu: světlá, tmavá, zvýraznění); vzhled jen určuje, jak je použít. Vzhled „editorial“ kreslí původní kód
(karusel_kresba), ostatní tenhle modul.

Bloky slidu navíc k etapě 2: seznam (fajfky, kroky, odrážky), srovnání (dřív a teď), citát, obrázek (screenshot).
Ozdoby a pozadí kreslí karusel_ozdoby a karusel_pozadi; když chybí, slide se nakreslí jednodušeji, nikdy nespadne.
"""
import hashlib
import json
import webbrowser
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import karusel_kresba as kk
from . import projekt, titulky
from .hlaseni import Krok

N = kk.N
INTER, MONT, DMS = "Inter-wght.ttf", "Montserrat-wght.ttf", "DMSans-wght.ttf"
SERIF_I, DMSERIF, BODONI = "InstrumentSerif-Italic.ttf", "DMSerifDisplay-Regular.ttf", "BodoniModa-wght.ttf"
CAVEAT, MONO, MULISH, FRAUNCES = "Caveat-wght.ttf", "CourierPrime-Bold.ttf", "Mulish-wght.ttf", "Fraunces-wght.ttf"
SPACEG, SPACEMONO, ARCHIVO = "SpaceGrotesk-wght.ttf", "SpaceMono-Bold.ttf", "ArchivoBlack-Regular.ttf"
ANTON, BEBAS, SHRIKHAND, PATRICK = "Anton-Regular.ttf", "BebasNeue-Regular.ttf", "Shrikhand-Regular.ttf", "PatrickHand-Regular.ttf"
SPACEMONO_R = "SpaceMono-Regular.ttf"

# Každý vzhled: popis pro studentku, zem (světlá/tmavá), rytmus (role -> zem), pozadí (druh karusel_pozadi a volby),
# písma (soubor, varianta), velikosti nadpisu, zvýraznění, zarovnání, poloha textu, štítek, krabička, screenshot,
# klíčové slovo na posledním slidu. NÁVRH 4. 12., doladit podle Marcely.
VZHLEDY = {
    "editorial": {"nazev": "Editorial", "popis": "klidný časopisecký: nadpis písmem z tvého reelu, slovo na barevném podkladu, text dole"},
    "papir": {
        "nazev": "Papír", "popis": "papír se zrnem, tučné bezpatkové písmo a jedno slovo kurzívou, text vlevo nahoře, číslování",
        "zem": "svetla", "pozadi": ("papir", {"linky": "zadne"}),
        "nadpis": (INTER, "ExtraBold"), "akcent_pismo": (SERIF_I, None), "text": (INTER, "Regular"),
        "stitek_pismo": (MONO, None), "velikost": {"hook": 127, "vyrok": 112, "jine": 95}, "radek": 1.04,
        "akcent": "kurziva", "zarovnani": "vlevo", "poloha": "nahore", "stitek": "mono", "cislovani": True,
        "krabicka": "ramecek", "screenshot": "karta", "slovo": "zvyraznit", "obri_cislo": True},
    "plakat": {
        "nazev": "Plakát", "popis": "velké tučné VERZÁLKY, plná barva, nálepky a natočené karty, odvážný",
        "zem": "svetla", "rytmus": {"hook": "akcent", "vyrok": "tmava", "vyzva": "tmava"},
        "pozadi": ("plakat", {"podklad": "pozadi"}), "pozadi_zeme": {"tmava": ("plna", {"zrno": 0.5})},
        "nadpis": (MONT, "Black"), "akcent_pismo": None, "text": (MONT, "Medium"), "stitek_pismo": (MONT, "ExtraBold"),
        "velikost": {"hook": 156, "vyrok": 132, "jine": 110}, "radek": 0.98, "velka": True,
        "akcent": "barva", "zarovnani": "vlevo", "poloha": "stred", "stitek": "nalepka",
        "krabicka": "nalepka", "screenshot": "naklon", "slovo": "nalepka", "obalka_sipka": True},
    "aura": {
        "nazev": "Aura", "popis": "jemný barevný přechod, elegantní patkové písmo, skleněné karty, ženský a klidný",
        "zem": "svetla", "pozadi": ("aura", {}),
        "nadpis": (DMSERIF, None), "akcent_pismo": (SERIF_I, None), "text": (DMS, "Regular"), "stitek_pismo": (DMS, "Bold"),
        "velikost": {"hook": 134, "vyrok": 120, "jine": 102}, "radek": 1.08,
        "akcent": "kurziva", "zarovnani": "stred", "poloha": "stred", "stitek": "pilulka",
        "krabicka": "sklo", "screenshot": "karta", "slovo": "pilulka"},
    "zapisnik": {
        "nazev": "Zápisník", "popis": "linkovaný papír, ručně psaný nadpis, zvýrazňovač, šipky a lepicí papírky",
        "zem": "svetla", "pozadi": ("papir", {"linky": "linkovany", "okraj": True}),
        "nadpis": (CAVEAT, "Bold"), "akcent_pismo": None, "text": (DMS, "Medium"), "stitek_pismo": (CAVEAT, "Bold"),
        "velikost": {"hook": 166, "vyrok": 144, "jine": 122}, "radek": 1.0,
        "akcent": "fix", "zarovnani": "vlevo", "poloha": "nahore", "stitek": "rucne",
        "krabicka": "papirek", "screenshot": "polaroid", "slovo": "kolecko", "obalka_sipka": True},
    "bloky": {
        "nazev": "Barevné bloky", "popis": "slidy se střídají v plných barvách značky, velké písmo, slovo v ručním kroužku",
        "zem": "svetla", "rytmus": {"hook": "tmava", "sazky": "akcent", "vyrok": "akcent", "dukaz": "tmava", "vyzva": "akcent"},
        "pozadi": ("plna", {"zrno": 0.35}),
        "nadpis": (INTER, "Black"), "akcent_pismo": None, "text": (INTER, "Medium"), "stitek_pismo": (MONO, None),
        "velikost": {"hook": 144, "vyrok": 127, "jine": 107}, "radek": 1.0,
        "akcent": "kolecko", "zarovnani": "vlevo", "poloha": "dole", "stitek": "mono",
        "krabicka": "ramecek", "screenshot": "karta", "slovo": "pilulka"},
    "noc": {
        "nazev": "Noc", "popis": "tmavé pozadí s jemnou mřížkou a zářící barvou, technický styl pro AI a systémy",
        "zem": "tmava", "pozadi": ("noc", {}), "tmavost": 0.6,
        "nadpis": (INTER, "Bold"), "akcent_pismo": None, "text": (INTER, "Regular"), "stitek_pismo": (MONO, None),
        "velikost": {"hook": 127, "vyrok": 115, "jine": 98}, "radek": 1.06,
        "akcent": "barva", "zarovnani": "vlevo", "poloha": "stred", "stitek": "zavorky", "cislovani": True,
        "krabicka": "kod", "screenshot": "okno", "slovo": "cip"},
    "luxus": {
        "nazev": "Luxus", "popis": "slonovinový papír s jemným rámečkem, štíhlé verzálky a kurzíva, elegantní",
        "zem": "svetla", "pozadi": ("luxus", {}), "slonovina": 0.55,
        "nadpis": (BODONI, "Medium"), "akcent_pismo": (SERIF_I, None), "text": (MULISH, "Regular"), "stitek_pismo": (MULISH, "SemiBold"),
        "velikost": {"hook": 105, "vyrok": 95, "jine": 81}, "radek": 1.12, "velka": True,
        "akcent": "kurziva", "zarovnani": "stred", "poloha": "stred", "stitek": "linky",
        "krabicka": "ramecek", "screenshot": "karta", "slovo": "zvyraznit"},
    "slunce": {
        "nazev": "Slunce", "popis": "tmavý plakát s velkým kruhem barvy dole, verzálky a jedna věta kurzívou",
        "zem": "tmava", "pozadi": ("slunce", {}), "tmavost": 0.45,
        "nadpis": (MONT, "ExtraBold"), "akcent_pismo": (SERIF_I, None), "text": (MONT, "Regular"), "stitek_pismo": (MONO, None),
        "velikost": {"hook": 137, "vyrok": 120, "jine": 102}, "radek": 1.0, "velka": True,
        "akcent": "kurziva", "zarovnani": "stred", "poloha": "nahore", "stitek": "mono",
        "krabicka": "tmava", "screenshot": "telefon", "slovo": "pilulka"},
    "bento": {
        "nazev": "Bento", "popis": "obsah v zaoblených dlaždicích jako na moderním webu, velké číslo slidu, čisté a prémiové",
        "zem": "svetla", "rytmus": {"vyrok": "tmava"}, "pozadi": ("plna", {"zrno": 0.15}), "posun_pozadi": 0.05,
        "nadpis": (SPACEG, "Bold"), "akcent_pismo": None, "text": (DMS, "Medium"), "stitek_pismo": (SPACEMONO, None),
        "velikost": {"hook": 118, "vyrok": 104, "jine": 88}, "radek": 1.02,
        "akcent": "barva", "zarovnani": "vlevo", "poloha": "dole", "stitek": "mono", "panel": "dlazdice", "bok": 104,
        "krabicka": "ramecek", "screenshot": "dlazdice", "slovo": "pilulka"},
    "svycar": {
        "nazev": "Švýcarský", "popis": "přísná mřížka, obří číslo přes roh, všechno zarovnané vlevo, žádné ozdoby",
        "zem": "svetla", "rytmus": {"vyrok": "tmava"}, "pozadi": ("plna", {}),
        "nadpis": (INTER, "ExtraBold"), "akcent_pismo": None, "text": (INTER, "Regular"), "stitek_pismo": (SPACEMONO, None),
        "velikost": {"hook": 112, "vyrok": 100, "jine": 86}, "radek": 0.98,
        "akcent": "barva", "zarovnani": "vlevo", "poloha": "dole", "stitek": "zadny", "hlavicka": "svycar",
        "obri": True, "linka_nad": True, "krabicka": "ramecek", "screenshot": "ostry", "slovo": "zvyraznit"},
    "poznamky": {
        "nazev": "Poznámky", "popis": "jako poznámka v telefonu: bílá karta, datum, zarovnané vlevo, osobní a upřímné",
        "zem": "svetla", "pozadi": ("plna", {"zrno": 0.4}),
        "nadpis": (INTER, "Bold"), "akcent_pismo": None, "text": (INTER, "Regular"), "stitek_pismo": (INTER, "SemiBold"),
        "velikost": {"hook": 92, "vyrok": 84, "jine": 74}, "radek": 1.12,
        "akcent": "barva", "zarovnani": "vlevo", "poloha": "nahore", "stitek": "sedy", "panel": "poznamka", "bok": 112,
        "krabicka": "ramecek", "screenshot": "karta", "slovo": "zvyraznit"},
    "noviny": {
        "nazev": "Noviny", "popis": "novinový papír, hlavička vydání a linky, patkové písmo, citát mezi linkami",
        "zem": "svetla", "pozadi": ("papir", {"linky": "zadne"}), "novinovy": 0.45,
        "nadpis": (DMSERIF, None), "akcent_pismo": (SERIF_I, None), "text": (MULISH, "Regular"), "stitek_pismo": (SPACEMONO, None),
        "velikost": {"hook": 116, "vyrok": 96, "jine": 86}, "radek": 1.04,
        "akcent": "kurziva", "zarovnani": "vlevo", "poloha": "stred", "stitek": "mono", "hlavicka": "noviny",
        "linky_vyrok": True, "krabicka": "ramecek", "screenshot": "tisk", "slovo": "zvyraznit"},
    "retro": {
        "nazev": "Retro", "popis": "sedmdesátky: kulaté tučné písmo se stínem, duhové oblouky v rohu, hřejivé a hravé",
        "zem": "svetla", "rytmus": {"vyzva": "akcent"}, "pozadi": ("plna", {"zrno": 0.6}), "oblouky": True,
        "nadpis": (SHRIKHAND, None), "akcent_pismo": None, "text": (DMS, "Medium"), "stitek_pismo": (DMS, "ExtraBold"),
        "velikost": {"hook": 112, "vyrok": 100, "jine": 86}, "radek": 1.06, "stin_textu": True,
        "akcent": "barva", "zarovnani": "stred", "poloha": "stred", "stitek": "pilulka",
        "krabicka": "ramecek", "screenshot": "polaroid", "slovo": "pilulka"},
    "titulek": {
        "nazev": "Titulek", "popis": "obálka časopisu: obří úzké VERZÁLKY přes celou šířku, tmavé pozadí, silná barevná linka",
        "zem": "tmava", "rytmus": {"hook": "akcent", "vyrok": "akcent"}, "pozadi": ("plna", {"zrno": 0.4}), "tmavost": 0.3,
        "nadpis": (ANTON, None), "akcent_pismo": None, "text": (INTER, "Medium"), "stitek_pismo": (SPACEMONO, None),
        "velikost": {"hook": 130, "vyrok": 112, "jine": 96}, "radek": 1.0, "velka": True, "vyplnit": 2.0,
        "akcent": "barva", "zarovnani": "vlevo", "poloha": "dole", "stitek": "mono", "linka_nad": True, "linka_barva": True,
        "krabicka": "tmava", "screenshot": "ostry", "slovo": "cip"},
    "uctenka": {
        "nazev": "Účtenka", "popis": "účtenka z pokladny na tmavém pozadí: zubaté okraje, strojové písmo, čárový kód na konci",
        "zem": "svetla", "pozadi": ("papir", {"linky": "zadne"}), "panel": "uctenka", "vnejsi": "tmava", "bok": 200,
        "nadpis": (BEBAS, None), "akcent_pismo": None, "text": (SPACEMONO_R, None), "stitek_pismo": (SPACEMONO, None),
        "velikost": {"hook": 104, "vyrok": 92, "jine": 84}, "radek": 0.98, "velka": True,
        "akcent": "barva", "zarovnani": "stred", "poloha": "nahore", "stitek": "zavorky",
        "krabicka": "ramecek", "screenshot": "tisk", "slovo": "cip"},
    "papirky": {
        "nazev": "Papírky", "popis": "lepicí papírek s páskou na barevné nástěnce, čitelné ručně psané písmo, podtržení",
        "zem": "svetla", "pozadi": ("plna", {"zrno": 0.3}), "panel": "papirek", "vnejsi": "tint", "bok": 150,
        "nadpis": (PATRICK, None), "akcent_pismo": None, "text": (PATRICK, None), "stitek_pismo": (PATRICK, None),
        "velikost": {"hook": 104, "vyrok": 96, "jine": 84}, "radek": 1.04,
        "akcent": "podtrzeni", "zarovnani": "vlevo", "poloha": "nahore", "stitek": "sedy",
        "krabicka": "ramecek", "screenshot": "polaroid", "slovo": "kolecko"},
}
MIN_NADPIS = 44
MESICE = ("leden", "únor", "březen", "duben", "květen", "červen", "červenec", "srpen", "září", "říjen", "listopad", "prosinec")
MESICE_2 = ("ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října", "listopadu",
            "prosince")


def editorial_jako_vzhled(s):
    """Editorial (písma z její palety) pro slidy s novými bloky: stejný duch jako původní kresba."""
    nad = titulky.PISMA_NA_VYBER.get(s.get("pismo_nadpis")) or titulky.PISMA_NA_VYBER["Playfair Display"]
    tex = titulky.PISMA_NA_VYBER.get(s.get("pismo_text")) or titulky.PISMA_NA_VYBER["Montserrat"]
    return {"nazev": "Editorial", "zem": "puvodni", "pozadi": ("plna", {}), "nadpis": nad["nadpis"], "akcent_pismo": None,
            "text": tex["titulky"], "stitek_pismo": tex["nadpis"], "velikost": {"hook": 137, "vyrok": 122, "jine": 107},
            "radek": 1.1, "akcent": "marker", "zarovnani": "stred", "poloha": "stred", "stitek": "pilulka",
            "krabicka": "ramecek", "screenshot": "karta", "slovo": "zvyraznit"}
BOK, NAHORE, DOLE = 96, 170, 140


def nazvy():
    return list(VZHLEDY)


def popis_vzhledu():
    return ["%s (%s): %s" % (v["nazev"], k, v["popis"]) for k, v in VZHLEDY.items()]


def najdi(jmeno):
    """Vzhled podle klíče nebo názvu (bez ohledu na velikost písmen a diakritiku v klíči). None, když není."""
    if not jmeno:
        return None
    j = str(jmeno).strip().lower()
    for k, v in VZHLEDY.items():
        if j in (k, v["nazev"].lower()):
            return k
    return None


@lru_cache(maxsize=128)
def _f(spec, velikost):
    soubor, var = spec
    return titulky.pismo(soubor, int(velikost), var)


# ------------------------------------------------------------------ barvy podle země
def _rgb(h):
    return kk._rgb(h)


def zeme(s, V):
    """Tři země z palety: světlá (pozadí, text), tmavá, akcent. Barvy jsou její, vzhled jen posune tmavost/slonovinu."""
    a, b = _rgb(s["pozadi"]), _rgb(s["text"])
    svetla, tmava = (a, b) if kk._jas(a) >= kk._jas(b) else (b, a)
    if V.get("slonovina"):
        svetla = kk._mix(svetla, (250, 246, 236), V["slonovina"])
    if V.get("tmavost"):
        tmava = kk._mix(tmava, (8, 8, 10), V["tmavost"])
    if V.get("novinovy"):
        svetla = kk._mix(svetla, (233, 228, 216), V["novinovy"])
    zv = _rgb(s["zvyrazneni"])
    na_zv = tmava if kk.kontrast(tmava, zv) >= kk.kontrast(svetla, zv) else svetla
    Z = {"svetla": (svetla, tmava), "tmava": (tmava, svetla), "akcent": (zv, na_zv), "_zv": zv,
         "_svetla": svetla, "_tmava": tmava}
    if kk._jas(a) < kk._jas(b):                      # zvolila tmavé pozadí: světlé vzhledy ho drží, tmavé slidy obrátí
        zakl = (kk._mix(a, (8, 8, 10), V["tmavost"]) if V.get("tmavost") else a, b)
        Z["zakl"], Z["opak"] = zakl, (b, zakl[0])
    else:
        Z["zakl"], Z["opak"] = (svetla, tmava), (tmava, svetla)
    return Z


def barvy_slidu(s, V, role, cislo, celkem):
    """Barvy jednoho slidu podle rytmu vzhledu: pozadí, text, akcent (vždy čitelný), tlumený, krabička."""
    Z = zeme(s, V)
    zem = (V.get("rytmus") or {}).get(role) or V.get("zem", "svetla")
    if V.get("zem", "svetla") == "svetla" and zem in ("svetla", "tmava"):
        zem = "zakl" if zem == "svetla" else "opak"   # světlý vzhled: základ je její pozadí, „tmavý“ slide obrácený
    if zem == "puvodni":                              # editorial: přesně její pozadí a text
        Z["puvodni"] = (_rgb(s["pozadi"]), _rgb(s["text"]))
    bg, fg = Z[zem]
    zv = Z["_zv"]
    if kk.kontrast(zv, bg) < 2.2:                     # akcent splývá s pozadím: druhá barva palety
        alt = Z["_svetla"] if fg == Z["_tmava"] else Z["_tmava"]
        zv = alt if kk.kontrast(alt, bg) >= 2.2 and alt != fg else fg
    if kk.kontrast(fg, bg) < 4.5:                     # text dotáhnout k černé/bílé, až je čitelný
        cil = (12, 10, 12) if kk._jas(fg) < kk._jas(bg) else (255, 255, 255)
        for k in range(1, 11):
            fg2 = kk._mix(fg, cil, k / 10)
            if kk.kontrast(fg2, bg) >= 4.5:
                break
        fg = fg2
    na_zv = fg if kk.kontrast(fg, zv) >= kk.kontrast(bg, zv) else bg
    return {"zem": zem, "pozadi": bg, "text": fg, "zvyrazneni": zv, "text_na_zv": na_zv,
            "tlumeny": kk.tlumena(fg, bg, 0.4), "pod": kk._mix(fg, bg, 0.16), "krabicka": kk._mix(bg, fg, 0.07),
            "linka": kk._mix(bg, fg, 0.22), "paleta": {"pozadi": kk._hex(bg), "text": kk._hex(fg), "zvyrazneni": kk._hex(zv),
                                                        "tmava": kk._hex(Z["_tmava"]), "svetla": kk._hex(Z["_svetla"])}}


def _seed(*casti):
    return int(hashlib.md5("|".join(str(c) for c in casti).encode("utf-8")).hexdigest()[:8], 16)


# ------------------------------------------------------------------ ozdoby a pozadí (moduly pomocníků, s náhradou)
def _oz():
    try:
        from . import karusel_ozdoby
        return karusel_ozdoby
    except ImportError:
        return None


def _vloz(img, vysl):
    """Funkce ozdob buď kreslí přímo do obrázku, nebo vrátí vrstvu stejné velikosti."""
    if isinstance(vysl, Image.Image) and vysl.size == img.size and vysl is not img:
        if vysl.mode == "RGBA":
            base = img.convert("RGBA")
            base.alpha_composite(vysl)
            img.paste(base.convert(img.mode))
        else:
            img.paste(vysl)


def _ozdoba(img, jmeno, *args, **kw):
    oz = _oz()
    fn = getattr(oz, jmeno, None) if oz else None
    if not fn:
        return False
    try:
        _vloz(img, fn(img, *args, **kw))
        return True
    except Exception:  # noqa: BLE001  (ozdoba nikdy neshodí slide)
        return False


def _kus(jmeno, *args, **kw):
    """Samostatný kus z ozdob (RGBA obrázek k vložení) nebo None."""
    oz = _oz()
    fn = getattr(oz, jmeno, None) if oz else None
    if not fn:
        return None
    try:
        out = fn(*args, **kw)
        return out if isinstance(out, Image.Image) else None
    except Exception:  # noqa: BLE001
        return None


def _poloz(img, kus, x, y):
    kus = kus.convert("RGBA")
    base = img.convert("RGBA")
    base.alpha_composite(kus, (int(round(x)), int(round(y))))
    img.paste(base.convert(img.mode))


def pozadi(V, B, sirka, vyska, seed, cislo, celkem):
    druh, volby = (V.get("pozadi_zeme") or {}).get(B["zem"]) or V.get("pozadi") or ("plna", {})
    try:
        from . import karusel_pozadi
        return karusel_pozadi.pozadi(druh, sirka, vyska, B["paleta"], seed=seed, slide=cislo, celkem=celkem,
                                     volby=dict(volby or {})).convert("RGB")
    except Exception:  # noqa: BLE001  (bez modulu pozadí, nebo neznámý druh: plná barva)
        return Image.new("RGB", (sirka, vyska), B["pozadi"])


# ------------------------------------------------------------------ text
def _upper(t):
    return t.upper()


def _pismena(d, xy, text, font, barva, rozpal=0.12, anchor="ls"):
    """Text s proloženými písmeny (štítky verzálkami). Vrátí šířku."""
    x, y = xy
    mez = font.size * rozpal
    for ch in text:
        d.text((x, y), ch, font=font, fill=barva, anchor=anchor)
        x += font.getlength(ch) + mez
    return x - xy[0] - mez


def _sirka_pismen(text, font, rozpal=0.12):
    return sum(font.getlength(c) for c in text) + font.size * rozpal * max(0, len(text) - 1)


class _Blok:
    def __init__(self):
        self.casti = []          # (výška, kresli(img, d, y))

    def pridej(self, vyska, kresli):
        self.casti.append((vyska, kresli))

    def vyska(self):
        return sum(v for v, _ in self.casti)


def _mezera(b, px):
    b.pridej(px, lambda img, d, y: None)


class Kresba:
    """Jeden slide v jednom vzhledu: měří a kreslí bloky textu."""

    def __init__(self, V, B, sirka, vyska, seed):
        self.V, self.B, self.W, self.H, self.seed = V, B, sirka * N, vyska * N, seed
        self.bok = V.get("bok", BOK) * N
        self.max_s = self.W - 2 * self.bok

    def x(self, sirka_radku):
        return self.bok if self.V.get("zarovnani") == "vlevo" else (self.W - sirka_radku) / 2

    # -- nadpis s akcentem
    def nadpis(self, b, text, vel, vejde):
        V, B = self.V, self.B
        fn = _f(V["nadpis"], vel * N)
        fa = _f(V["akcent_pismo"], round(vel * 1.1) * N) if V.get("akcent") == "kurziva" and V.get("akcent_pismo") else fn
        ft = _f(V["text"], max(32, round(vel * 0.42)) * N)

        def font(w):
            return ft if w[1] == "t" else (fa if w[1] == "z" else fn)
        radky = []
        for radek in (text or "").split("\n"):
            us = kk._useky(radek)
            if V.get("velka"):
                us = [(w[0] if d == "t" else _upper(w[0]), d, l) for w, d, l in ((x, x[1], x[2]) for x in us)]
            if not us:
                continue
            if V.get("akcent", "marker") != "marker":     # tečka hned za zvýrazněním patří ke slovu (bez mezery)
                us = [(w[0], "z", w[2]) if w[2] and k and us[k - 1][1] == "z" and not w[0][:1].isalnum() else w
                      for k, w in enumerate(us)]
            rr, ok = kk._zalom(us, font, self.max_s)
            if len(rr) > 1 and len({w[1] == "t" for w in us}) > 1:
                rr, behy = [], []
                for w in us:
                    if behy and (behy[-1][-1][1] == "t") == (w[1] == "t"):
                        behy[-1].append(w)
                    else:
                        behy.append([(w[0], w[1], False)])
                for beh in behy:
                    r2, ok2 = kk._zalom(beh, font, self.max_s)
                    rr += r2
                    ok = ok and ok2
            vejde[0] = vejde[0] and ok
            radky += rr
        styl = V.get("akcent", "marker")
        for r in radky:
            ticho = all(w[1] == "t" for w in r)
            v = (ft if ticho else fn).size
            fo = font
            if V.get("vyplnit") and not ticho:          # řádek roztáhnout přes celou šířku (titulek)
                sir0 = kk._pozice(r, font)[1]
                k = min(self.max_s / max(1, sir0), V["vyplnit"])
                fr = _f(V["nadpis"], int(fn.size * k))
                fa_r = _f(V["akcent_pismo"], int(fa.size * k)) if fa is not fn else fr

                def fo(w, fr=fr, fa_r=fa_r):
                    return ft if w[1] == "t" else (fa_r if w[1] == "z" else fr)
                v = fr.size

            def kresli(img, d, y, r=r, v=v, font=fo):
                xs, sirka = kk._pozice(r, font)
                x0 = self.x(sirka)
                zakl = y + v * 0.9
                behy = []
                i = 0
                while i < len(r):
                    if r[i][1] == "z":
                        j = i
                        while j + 1 < len(r) and r[j + 1][1] == "z":
                            j += 1
                        a = x0 + xs[i]
                        e = x0 + xs[j] + font(r[j]).getlength(r[j][0])
                        behy.append((a, e))
                        i = j + 1
                    else:
                        i += 1
                for a, e in behy:                       # pod textem: marker, zvýrazňovač
                    box = (a - v * 0.1, zakl - v * 0.78, e + v * 0.1, zakl + v * 0.16)
                    if styl == "fix":
                        if not _ozdoba(img, "fix", box, B["zvyrazneni"], 0.55):
                            d.rectangle(box, fill=kk._mix(B["zvyrazneni"], B["pozadi"], 0.35))
                    elif styl == "marker":
                        d.rounded_rectangle(box, radius=v * 0.14, fill=B["zvyrazneni"])
                d = ImageDraw.Draw(img)
                if V.get("stin_textu"):                    # retro: posunutý stín písma v barvě
                    o = max(2, round(v * 0.055))
                    for w, xx in zip(r, xs):
                        if w[1] != "t":
                            d.text((x0 + xx + o, zakl + o), w[0], font=font(w), anchor="ls",
                                   fill=B["text"] if w[1] == "z" else B["zvyrazneni"])
                for w, xx in zip(r, xs):
                    if w[1] == "t":
                        barva = B["tlumeny"]
                    elif w[1] == "z" and styl in ("barva", "kurziva"):
                        barva = B["zvyrazneni"]
                    elif w[1] == "z" and styl == "marker":
                        barva = B["text_na_zv"]
                    else:
                        barva = B["text"]
                    d.text((x0 + xx, zakl), w[0], font=font(w), fill=barva, anchor="ls")
                for k, (a, e) in enumerate(behy):       # nad textem: kroužek, podtržení
                    if styl == "kolecko" and e - a > self.max_s * 0.55:   # dlouhé zvýraznění: podtržení, ne kroužek
                        if not _ozdoba(img, "podtrzeni", a, e, zakl + v * 0.14, B["zvyrazneni"], max(3, round(v * 0.06)),
                                       druh="swoosh", seed=self.seed + k):
                            ImageDraw.Draw(img).line((a, zakl + v * 0.14, e, zakl + v * 0.14), fill=B["zvyrazneni"],
                                                     width=max(3, round(v * 0.05)))
                    elif styl == "kolecko":
                        box = (a, zakl - v * 0.72, e, zakl + v * 0.06)
                        if not _ozdoba(img, "kolecko", box, B["zvyrazneni"], max(3, round(v * 0.06)), seed=self.seed + k,
                                       presah=0.04):
                            ImageDraw.Draw(img).ellipse(box, outline=B["zvyrazneni"], width=max(3, round(v * 0.05)))
                    elif styl == "podtrzeni":
                        if not _ozdoba(img, "podtrzeni", a, e, zakl + v * 0.14, B["zvyrazneni"], max(3, round(v * 0.06)),
                                       druh="swoosh", seed=self.seed + k):
                            ImageDraw.Draw(img).line((a, zakl + v * 0.14, e, zakl + v * 0.14), fill=B["zvyrazneni"],
                                                     width=max(3, round(v * 0.05)))
            b.pridej(round(v * (1.2 if ticho else V.get("radek", 1.08))), kresli)

    # -- odstavec (text pod nadpisem)
    def odstavec(self, b, text, vel, vejde, zvyraznit=None, barva=None):
        V, B = self.V, self.B
        f = _f(V["text"], vel * N)
        fb = _f((V["text"][0], "Bold" if V["text"][0] in (INTER, MONT, DMS, MULISH) else V["text"][1]), vel * N)
        slova = [(w, "z" if zvyraznit and w.strip(".,!?:;„“\"").upper() == zvyraznit.upper() else "n", False)
                 for w in text.split()]

        def font(w):
            return fb if w[1] == "z" else f
        rr, ok = kk._zalom(slova, font, self.max_s * (0.92 if V.get("zarovnani") == "vlevo" else 1))
        vejde[0] = vejde[0] and ok
        for r in rr:
            def kresli(img, d, y, r=r):
                xs, sirka = kk._pozice(r, font)
                pad = f.size * 0.2
                sirka += pad * 2 * sum(1 for w in r if w[1] == "z")
                x0 = self.x(sirka)
                zakl = y + f.size
                posun = 0
                for (w, druh, _), xx in zip(r, xs):
                    if druh == "z":
                        posun += pad
                    x = x0 + xx + posun
                    if druh == "z":
                        posun += pad
                    if druh == "z":
                        styl = V.get("slovo", "zvyraznit")
                        box = (x - f.size * 0.18, zakl - f.size * 0.86, x + font((w, "z")).getlength(w) + f.size * 0.18,
                               zakl + f.size * 0.24)
                        if styl == "kolecko":
                            d.text((x, zakl), w, font=fb, fill=B["text"], anchor="ls")
                            if not _ozdoba(img, "kolecko", (x, zakl - f.size * 0.72, x + fb.getlength(w), zakl + f.size * 0.05),
                                           B["zvyrazneni"], max(3, f.size // 14),
                                           seed=self.seed):
                                d.ellipse(box, outline=B["zvyrazneni"], width=max(3, f.size // 14))
                        else:
                            d.rounded_rectangle(box, radius=f.size * 0.2, fill=B["zvyrazneni"])
                            d.text((x, zakl), w, font=fb, fill=B["text_na_zv"], anchor="ls")
                    else:
                        d.text((x, zakl), w, font=f, fill=barva or B["pod"], anchor="ls")
            b.pridej(round(f.size * 1.36), kresli)

    # -- štítek nad nadpisem
    def stitek(self, b, text, cislo):
        V, B = self.V, self.B
        druh = V.get("stitek", "pilulka")
        if druh == "zadny":                            # štítek jde do hlavičky slidu (švýcarský) nebo se vynechá
            return
        if druh == "zavorky":
            text = "[ %s ]" % text
        if druh == "sedy":
            f = _f(V["stitek_pismo"], 30 * N)

            def kresli(img, d, y, f=f):
                d.text((self.x(f.getlength(text)), y + f.size), text, font=f, fill=B["tlumeny"], anchor="ls")
            b.pridej(round(f.size * 1.5), kresli)
            _mezera(b, 10 * N)
            return
        if druh in ("mono", "zavorky", "linky"):
            f = _f(V["stitek_pismo"], (32 if druh != "linky" else 28) * N)
            t = text.upper()
            sir = _sirka_pismen(t, f, 0.16)

            def kresli(img, d, y, t=t, f=f, sir=sir):
                if druh == "linky":
                    x0 = (self.W - sir) / 2
                    _pismena(d, (x0, y + f.size), t, f, B["tlumeny"], 0.16)
                    for xa, xb in ((x0 - 70 * N, x0 - 22 * N), (x0 + sir + 22 * N, x0 + sir + 70 * N)):
                        d.line((xa, y + f.size * 0.62, xb, y + f.size * 0.62), fill=B["linka"], width=2 * N)
                    return
                x0 = self.x(sir)
                barva = B["zvyrazneni"] if kk.kontrast(B["zvyrazneni"], B["pozadi"]) >= 3 else B["text"]
                _pismena(d, (x0, y + f.size), t, f, barva, 0.16)
                if druh == "mono" and V.get("zarovnani") == "vlevo":
                    d.line((x0, y + f.size * 1.75, x0 + 64 * N, y + f.size * 1.75), fill=B["linka"], width=2 * N)
            b.pridej(round(f.size * 2.0), kresli)
            _mezera(b, 22 * N)
            return
        if druh == "rucne":
            f = _f(V["stitek_pismo"], 52 * N)
            sir = f.getlength(text)

            def kresli(img, d, y, f=f, sir=sir):
                x0 = self.x(sir)
                d.text((x0, y + f.size * 0.9), text, font=f, fill=B["zvyrazneni"] if kk.kontrast(B["zvyrazneni"], B["pozadi"]) >= 2
                       else B["text"], anchor="ls")
                if not _ozdoba(img, "podtrzeni", x0, x0 + sir, y + f.size * 1.08, B["zvyrazneni"], 3 * N, druh="vlnka",
                               seed=self.seed + cislo):
                    d.line((x0, y + f.size * 1.08, x0 + sir, y + f.size * 1.08), fill=B["zvyrazneni"], width=3 * N)
            b.pridej(round(f.size * 1.3), kresli)
            _mezera(b, 14 * N)
            return
        if druh == "nalepka":
            f = _f(V["stitek_pismo"], 30 * N)
            kus = _kus("stitek", text.upper(), f, B["zvyrazneni"], B["text_na_zv"], okraj=4 * N, stin_posun=8 * N,
                       polomer=10 * N)
            if kus is not None:
                kus = kus.rotate(-3 if cislo % 2 else 2.5, expand=True, resample=Image.BICUBIC)

                def kresli(img, d, y, kus=kus):
                    _poloz(img, kus, self.x(kus.width), y)
                b.pridej(kus.height, kresli)
                _mezera(b, 26 * N)
                return
        f = _f(V["stitek_pismo"], 26 * N)                 # pilulka (i náhrada)
        t = text.upper()
        sir = _sirka_pismen(t, f, 0.08) + 44 * N

        def kresli(img, d, y, t=t, f=f, sir=sir):
            x0 = self.x(sir)
            d.rounded_rectangle((x0, y, x0 + sir, y + 54 * N), radius=27 * N, fill=B["zvyrazneni"])
            _pismena(d, (x0 + 22 * N, y + 27 * N), t, f, B["text_na_zv"], 0.08, anchor="lm")
        b.pridej(54 * N, kresli)
        _mezera(b, 30 * N)

    # -- velké číslo
    def cislo(self, b, t, vel, vejde):
        V, B = self.V, self.B
        f = _f(V["nadpis"], round(vel * 2.3) * N)
        if f.getlength(t) > self.max_s:
            vejde[0] = False

        def kresli(img, d, y, f=f):
            w = f.getlength(t)
            x0 = self.x(w)
            barva = B["zvyrazneni"] if kk.kontrast(B["zvyrazneni"], B["pozadi"]) >= 3 else B["text"]
            d.text((x0, y + f.size * 0.88), t, font=f, fill=barva, anchor="ls")
        b.pridej(round(f.size * 1.02), kresli)

    # -- seznam
    def seznam(self, b, sez, vejde):
        V, B = self.V, self.B
        styl = sez.get("styl", "odrazky")
        polozky = [str(p) for p in sez.get("polozky") or [] if str(p).strip()]
        f = _f(V["text"], 46 * N)
        fb = _f((V["text"][0], "Bold" if V["text"][0] in (INTER, MONT, DMS, MULISH) else V["text"][1]), 46 * N)
        znak = 66 * N
        rady = []
        for p in polozky:
            rr, ok = kk._zalom([(w, "n", False) for w in p.split()], fb if styl == "kroky" else f, self.max_s - znak - 20 * N,
                               vyvazit=False)
            vejde[0] = vejde[0] and ok
            rady.append(rr)
        sirka_bloku = max([znak + max(kk._pozice(r, f)[1] for r in rr) for rr in rady] or [0])
        x_bloku = self.bok if V.get("zarovnani") == "vlevo" else (self.W - sirka_bloku) / 2
        for k, rr in enumerate(rady, 1):
            vys = round(len(rr) * f.size * 1.34)

            def kresli(img, d, y, rr=rr, k=k):
                cx, cy = x_bloku + znak * 0.42, y + f.size * 0.62
                if styl == "kroky":
                    rad = znak * 0.40
                    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=B["zvyrazneni"])
                    d.text((cx, cy), str(k), font=_f(V["nadpis"], round(f.size * 0.75)), fill=B["text_na_zv"], anchor="mm")
                elif styl == "fajfky":
                    box = (cx - znak * 0.32, cy - znak * 0.32, cx + znak * 0.32, cy + znak * 0.32)
                    if not _ozdoba(img, "fajfka", box, B["zvyrazneni"]):
                        d.line((box[0], cy, cx - 2, box[3], box[2], box[1]), fill=B["zvyrazneni"], width=6 * N, joint="curve")
                elif styl == "krizky":
                    box = (cx - znak * 0.28, cy - znak * 0.28, cx + znak * 0.28, cy + znak * 0.28)
                    if not _ozdoba(img, "krizek", box, B["tlumeny"]):
                        d.line(box, fill=B["tlumeny"], width=5 * N)
                        d.line((box[0], box[3], box[2], box[1]), fill=B["tlumeny"], width=5 * N)
                else:
                    rad = znak * 0.13
                    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=B["zvyrazneni"])
                yy = y
                for r in rr:
                    d.text((x_bloku + znak, yy + f.size), " ".join(w[0] for w in r), font=fb if styl == "kroky" else f,
                           fill=B["text"], anchor="ls")
                    yy += round(f.size * 1.34)
            b.pridej(vys, kresli)
            _mezera(b, 22 * N)

    # -- srovnání dřív / teď
    def srovnani(self, b, sr, vejde):
        V, B = self.V, self.B
        stitky = sr.get("stitky") or ["Dřív", "Teď"]
        f = _f(V["text"], 44 * N)
        fb = _f((V["text"][0], "Bold" if V["text"][0] in (INTER, MONT, DMS, MULISH) else V["text"][1]), 48 * N)
        fl = _f(V["stitek_pismo"], 24 * N)
        pad = 32 * N
        for k, (stit, text) in enumerate(((stitky[0], sr.get("pred", "")), (stitky[1], sr.get("po", "")))):
            ff = f if k == 0 else fb
            rr, ok = kk._zalom([(w, "n", False) for w in str(text).split()], ff, self.max_s - 2 * pad)
            vejde[0] = vejde[0] and ok
            vys = pad * 2 + 34 * N + round(len(rr) * ff.size * 1.3)

            def kresli(img, d, y, rr=rr, ff=ff, vys=vys, k=k, stit=stit):
                x0, x1 = self.bok, self.W - self.bok
                fill = B["krabicka"] if k == 0 else B["zvyrazneni"]
                barva = B["tlumeny"] if k == 0 else B["text_na_zv"]
                d.rounded_rectangle((x0, y, x1, y + vys), radius=26 * N, fill=fill)
                _pismena(d, (x0 + pad, y + pad + fl.size), stit.upper(), fl, barva, 0.14)
                yy = y + pad + 34 * N
                for r in rr:
                    t = " ".join(w[0] for w in r)
                    d.text((x0 + pad, yy + ff.size), t, font=ff, fill=barva if k == 0 else B["text_na_zv"], anchor="ls")
                    if k == 0:
                        w = ff.getlength(t)
                        d.line((x0 + pad, yy + ff.size * 0.68, x0 + pad + w, yy + ff.size * 0.68), fill=barva, width=2 * N)
                    yy += round(ff.size * 1.3)
            b.pridej(vys, kresli)
            if k == 0:
                def sipka(img, d, y):
                    cx = self.W / 2
                    d.line((cx, y + 6 * N, cx, y + 40 * N), fill=B["tlumeny"], width=4 * N)
                    d.polygon([(cx - 14 * N, y + 30 * N), (cx + 14 * N, y + 30 * N), (cx, y + 48 * N)], fill=B["tlumeny"])
                b.pridej(56 * N, sipka)

    # -- krabička „ulož si“
    def krabicka(self, b, ku, vejde):
        V, B = self.V, self.B
        druh = V.get("krabicka", "ramecek")
        mono = druh == "kod"
        fk = _f((MONO, None) if mono else V["text"], (30 if mono else 32) * N)
        fl = _f(V["stitek_pismo"], 22 * N)
        pad = 36 * N
        sir_k = self.max_s - (60 * N if druh in ("papirek", "nalepka") else 0)
        rr, ok = kk._zalom([(w, "n", False) for w in ku["text"].split()], fk, sir_k - 2 * pad, vyvazit=False)
        vejde[0] = vejde[0] and ok
        vys = pad * 2 + 40 * N + round(len(rr) * fk.size * 1.36)
        stitek = (ku.get("stitek") or "Ulož si").upper()

        def obsah(img, d, x0, y, barva, barva_stitku):
            _pismena(d, (x0 + pad, y + pad + fl.size * 0.8), stitek, fl, barva_stitku, 0.14)
            yy = y + pad + 40 * N
            for r in rr:
                d.text((x0 + pad, yy + fk.size), ("" if not mono else "") + " ".join(w[0] for w in r), font=fk, fill=barva,
                       anchor="ls")
                yy += round(fk.size * 1.36)

        def kresli(img, d, y):
            x0 = (self.W - sir_k) / 2 if druh in ("papirek", "nalepka") else self.bok
            x1 = x0 + sir_k
            if druh in ("papirek", "nalepka"):
                kus = None
                if druh == "papirek":
                    kus = _kus("lepici_papirek", int(sir_k), int(vys), kk._mix(B["zvyrazneni"], (255, 255, 255), 0.55),
                               uhel=-1.5, seed=self.seed)
                if kus is not None:
                    _poloz(img, kus, x0 - (kus.width - sir_k) / 2, y - (kus.height - vys) / 2)
                    d2 = ImageDraw.Draw(img)
                    obsah(img, d2, x0, y, (40, 36, 38), (90, 80, 84))
                    return
                d.rectangle((x0 + 12 * N, y + 12 * N, x1 + 12 * N, y + vys + 12 * N), fill=B["text"])
                d.rectangle((x0, y, x1, y + vys), fill=B["zvyrazneni"], outline=B["text"], width=4 * N)
                obsah(img, d, x0, y, B["text_na_zv"], B["text_na_zv"])
                return
            if druh == "sklo":
                if _ozdoba(img, "skleneny_panel", img.copy(), (int(x0), int(y), int(x1), int(y + vys)), 30 * N, 0.35):
                    obsah(img, ImageDraw.Draw(img), x0, y, B["text"], B["tlumeny"])
                    return
            if druh in ("kod", "tmava"):
                fill = kk._mix(B["pozadi"], (255, 255, 255), 0.08) if kk._jas(B["pozadi"]) < 0.2 else B["text"]
                txt = B["text"] if kk._jas(B["pozadi"]) < 0.2 else B["pozadi"]
                d.rounded_rectangle((x0, y, x1, y + vys), radius=18 * N, fill=fill, outline=B["linka"], width=2 * N)
                obsah(img, d, x0, y, txt, B["zvyrazneni"])
                return
            d.rounded_rectangle((x0, y, x1, y + vys), radius=26 * N, fill=B["krabicka"], outline=B["linka"], width=2 * N)
            obsah(img, d, x0, y, B["text"], B["tlumeny"])
        b.pridej(vys + 12 * N, kresli)

    # -- klíčové slovo na posledním slidu (nálepka, pilulka, čip)
    def slovo(self, b, slovo, cislo):
        V, B = self.V, self.B
        druh = V.get("slovo")
        if druh not in ("nalepka", "pilulka", "cip") or not slovo:
            return
        if slovo.upper() in (self._nadpis_vyzvy or "").upper():   # slovo už je v nadpisu: podruhé ho nekreslit
            return
        f = _f(V["nadpis"], 64 * N)
        if druh == "nalepka":
            kus = _kus("stitek", slovo.upper(), f, B["zvyrazneni"], B["text_na_zv"], okraj=5 * N, stin_posun=12 * N,
                       polomer=14 * N)
            if kus is not None:
                kus = kus.rotate(-4, expand=True, resample=Image.BICUBIC)
                _mezera(b, 30 * N)
                b.pridej(kus.height, lambda img, d, y, kus=kus: _poloz(img, kus, self.x(kus.width), y))
                return
        t = ("[ %s ]" % slovo.upper()) if druh == "cip" else slovo.upper()
        sir = f.getlength(t) + 80 * N
        _mezera(b, 34 * N)

        def kresli(img, d, y, t=t, sir=sir):
            x0 = self.x(sir)
            if druh == "cip":
                d.rounded_rectangle((x0, y, x0 + sir, y + 112 * N), radius=14 * N, outline=B["zvyrazneni"], width=4 * N)
                d.text((x0 + sir / 2, y + 56 * N), t, font=f, fill=B["zvyrazneni"], anchor="mm")
            else:
                d.rounded_rectangle((x0, y, x0 + sir, y + 112 * N), radius=56 * N, fill=B["zvyrazneni"])
                d.text((x0 + sir / 2, y + 56 * N), t, font=f, fill=B["text_na_zv"], anchor="mm")
        b.pridej(112 * N, kresli)


def rozvrhni(slide, s, V, B, sirka, vyska, cislo, klicove_slovo=None, misto_navic=0, seed=0):
    """Text slidu ve vzhledu V: vrátí kresbu, blok, výšku a upozornění. Nadpis se zmenšuje do čitelné hranice."""
    role = slide.get("role", "bod")
    druh = "hook" if role == "hook" else ("vyrok" if role == "vyrok" else "jine")
    misto = (vyska - NAHORE - DOLE) * N - misto_navic
    misto -= {"uctenka": 400, "poznamka": 230, "papirek": 150}.get(V.get("panel"), 0) * N   # hlavička a patička karty
    vel = V["velikost"][druh]
    K = Kresba(V, B, sirka, vyska, seed)
    K._nadpis_vyzvy = slide.get("nadpis", "")
    while True:
        vejde = [True]
        b = _Blok()
        if slide.get("stitek"):
            K.stitek(b, slide["stitek"], cislo)
        if slide.get("citat"):
            fq = _f(V["akcent_pismo"] or V["nadpis"], round(vel * 2.2) * N)

            def uvozovky(img, d, y, fq=fq):             # horní uvozovky jako ozdoba nad textem (dolní by padly do řádku)
                d.text((K.x(fq.getlength("“")), y - fq.size * 0.12), "“", font=fq, fill=B["zvyrazneni"], anchor="lt")
            b.pridej(round(fq.size * 0.5), uvozovky)
        if slide.get("cislo"):
            K.cislo(b, str(slide["cislo"]), vel, vejde)
        K.nadpis(b, slide.get("nadpis", ""), vel, vejde)
        if slide.get("pod"):
            _mezera(b, 30 * N)
            K.odstavec(b, slide["pod"], max(32, round(46 * min(1.06, vel / V["velikost"][druh] + 0.12))), vejde,
                       zvyraznit=klicove_slovo if role == "vyzva" else None)
        if isinstance(slide.get("seznam"), dict):
            _mezera(b, 40 * N)
            K.seznam(b, slide["seznam"], vejde)
        if isinstance(slide.get("srovnani"), dict):
            _mezera(b, 40 * N)
            K.srovnani(b, slide["srovnani"], vejde)
        ku = slide.get("k_ulozeni")
        if isinstance(ku, dict) and ku.get("text"):
            _mezera(b, 44 * N)
            K.krabicka(b, ku, vejde)
        if role == "vyzva":
            K.slovo(b, klicove_slovo, cislo)
        if (b.vyska() <= misto and vejde[0]) or vel <= MIN_NADPIS:
            break
        vel = max(MIN_NADPIS, round(vel * 0.93))
    upo = [] if b.vyska() <= misto and vejde[0] else ["moc textu, rozděl ho na dva slidy nebo zkrať"]
    return K, b, b.vyska(), upo


def moc_textu(slide, s, cislo, celkem, klicove_slovo=None):
    """Vejde se text slidu? Jen měří (nic nekreslí), stejně jako kreslení. Vrátí True, když je ho moc."""
    sirka, vyska = kk.POMERY.get(s.get("pomer"), kk.POMERY["4:5"])
    vz = s.get("vzhled") or "editorial"
    ma_media = bool(slide.get("foto") or slide.get("obrazek_soubor") or isinstance(slide.get("video"), dict))
    if vz == "editorial" and not any(slide.get(k) for k in kk.NOVE_BLOKY):
        return bool(kk.rozvrhni(slide, s, sirka, vyska, klicove_slovo, ma_media)["upozorneni"])
    V = VZHLEDY.get(vz) if vz != "editorial" else editorial_jako_vzhled(s)
    B = barvy_slidu(s, V, slide.get("role", "bod"), cislo, celkem)
    misto_navic = round((vyska - NAHORE - DOLE) * N * 0.45) if ma_media else 0
    return bool(rozvrhni(slide, s, V, B, sirka, vyska, cislo, klicove_slovo, misto_navic)[3])


# ------------------------------------------------------------------ obrázek (screenshot) na slidu
def najdi_obrazek(reel, jmeno):
    """Screenshot nebo obrázek: celá cesta, PRACOVNI/karusel/obrazky/, PRACOVNI/karusel/fotky/, nebo PODKLADY-SEM."""
    if not jmeno or not reel:
        return None
    p = Path(str(jmeno)).expanduser()
    if p.is_absolute():
        return p if p.is_file() else None
    import unicodedata
    sl = projekt.slozky(Path(reel).expanduser())
    hledam = unicodedata.normalize("NFC", str(jmeno))
    for slozka in (sl["pracovni"] / "karusel" / "obrazky", sl["pracovni"] / "karusel" / "fotky", sl["podklady"]):
        c = slozka / str(jmeno)
        if c.is_file():
            return c
        if slozka.is_dir():                            # jméno z Macu (NFD) proti jménu v scenar.json (NFC)
            for x in slozka.iterdir():
                if unicodedata.normalize("NFC", x.name) == hledam and x.is_file():
                    return x
    return None


def _nacti_obrazek(cesta):
    """Screenshot do paměti (soubor hned zavřený, Windows ho pak nedrží). HEIC přes ffmpeg studia. None = nejde."""
    try:
        from . import karusel_obrazky
        return karusel_obrazky.otevri(cesta).convert("RGB")
    except Exception:  # noqa: BLE001
        pass
    try:
        with Image.open(cesta) as o:
            return ImageOps.exif_transpose(o).convert("RGB")
    except Exception:  # noqa: BLE001
        return None


def uprav_obrazek(obr, V, B, max_w, max_h, seed, uprava=None):
    """Screenshot podle vzhledu: karta se stínem, natočená karta, polaroid, okno aplikace, telefon. Vrátí RGBA."""
    druh = uprava or V.get("screenshot", "karta")
    obr = ImageOps.exif_transpose(obr).convert("RGB")
    kus = None
    if druh == "telefon":
        kus = _kus("telefon", obr, int(min(max_w, max_h / 2.15)), 4)
    elif druh == "polaroid":
        kus = _kus("polaroid", obr, int(min(max_w, max_h * 0.8)), -3 if seed % 2 else 3, paska=True, seed=seed)
    elif druh == "okno":
        kus = _kus("okno_aplikace", obr, int(max_w), tema="tmave" if kk._jas(B["pozadi"]) < 0.3 else "svetle")
    if druh in ("tisk", "ostry", "dlazdice"):
        o = obr.copy()
        if druh == "tisk":                             # novinový tisk: černobílý s nádechem akcentu
            g = ImageOps.grayscale(o)
            o = ImageOps.colorize(g, black=kk._mix(B["text"], (0, 0, 0), 0.3), white=kk._mix(B["pozadi"], (255, 255, 255), 0.4))
        o.thumbnail((int(max_w), int(max_h)), Image.LANCZOS)
        kus = Image.new("RGBA", o.size)
        if druh == "dlazdice":
            m = Image.new("L", o.size, 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, o.width - 1, o.height - 1), radius=28 * N, fill=255)
            kus.paste(o, (0, 0), m)
        else:
            kus.paste(o, (0, 0))
            ImageDraw.Draw(kus).rectangle((0, 0, o.width - 1, o.height - 1), outline=B["text"], width=max(2, N))
        return kus
    if kus is None:
        kus = _kus("karta", obr, int(max_w), int(max_h), 28 * N, stin=True)
        if kus is not None and druh == "naklon":
            k2 = _kus("naklon", kus, -2.5 if seed % 2 else 2.0) if hasattr(_oz(), "naklon") else None
            kus = k2 if k2 is not None else kus.rotate(-2.5, expand=True, resample=Image.BICUBIC)
    if kus is None:                                   # náhrada bez ozdob: zaoblený obrázek
        o = obr.copy()
        o.thumbnail((int(max_w), int(max_h)), Image.LANCZOS)
        m = Image.new("L", o.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, o.width - 1, o.height - 1), radius=24 * N, fill=255)
        kus = Image.new("RGBA", o.size)
        kus.paste(o, (0, 0), m)
    if kus.width > max_w or kus.height > max_h:
        kus.thumbnail((int(max_w), int(max_h)), Image.LANCZOS)
    return kus


# ------------------------------------------------------------------ hlavičky, panely, obří číslo
def _stin_karty(platno, box, polomer, sila=0.10):
    from PIL import ImageFilter
    x0, y0, x1, y1 = [int(v) for v in box]
    vrstva = Image.new("L", platno.size, 0)
    ImageDraw.Draw(vrstva).rounded_rectangle((x0, y0 + 14 * N, x1, y1 + 14 * N), radius=polomer, fill=int(255 * sila))
    vrstva = vrstva.filter(ImageFilter.GaussianBlur(26 * N))
    platno.paste(Image.new("RGB", platno.size, (0, 0, 0)), (0, 0), vrstva)


def _datum_cesky():
    from datetime import date
    d = date.today()
    return "%d. %s %d" % (d.day, MESICE_2[d.month - 1], d.year)


def bento_media(W, H, horni):
    """Bento se snímkem, fotkou nebo videem: nad textem dvě dlaždice, vlevo úzká s číslem slidu (asi čtvrtina),
    vpravo široká pro telefon s videem nebo fotku (Marcela 5. 12. 2026). Vrátí (levá, pravá) v px plátna (×N)."""
    M, G = 56 * N, 20 * N
    spodek = horni - 52 * N - G
    lev = (M, M, M + round((W - 2 * M - G) * 0.30), spodek)
    return lev, (lev[2] + G, M, W - M, spodek)


def _pred_textem(platno, V, B, slide, cislo, celkem, s, W, H, horni, vys, karta, ma_media):
    d = ImageDraw.Draw(platno)
    mono = _f((SPACEMONO, None), 22 * N)
    hl = V.get("hlavicka")
    if hl == "svycar":
        stit = (slide.get("stitek") or "").upper()
        _pismena(d, (BOK * N, 92 * N), "%02d / %02d%s" % (cislo, celkem, ("  —  " + stit) if stit else ""), mono, B["text"], 0.08)
        d.line((BOK * N, 116 * N, W - BOK * N, 116 * N), fill=B["text"], width=2 * N)
    elif hl == "noviny":
        from datetime import date
        dnes = date.today()
        hlava = "ČÍSLO %d · %s %d" % (cislo, MESICE[dnes.month - 1].upper(), dnes.year)
        if s.get("handle"):
            hlava += " · " + s["handle"].upper()
        w = _sirka_pismen(hlava, mono, 0.1)
        _pismena(d, ((W - w) / 2, 82 * N), hlava, mono, B["text"], 0.1)
        d.line((BOK * N, 102 * N, W - BOK * N, 102 * N), fill=B["text"], width=5 * N)
        d.line((BOK * N, 112 * N, W - BOK * N, 112 * N), fill=B["text"], width=max(1, N))
        d.line((BOK * N, H - 96 * N, W - BOK * N, H - 96 * N), fill=B["text"], width=max(1, N))
        _pismena(d, (BOK * N, H - 62 * N), "STRANA %d" % cislo, mono, B["tlumeny"], 0.1)
    if V.get("obri") and not slide.get("cislo") and not ma_media:
        f = _f((ARCHIVO, None), 640 * N)
        t = "%02d" % cislo
        w = f.getlength(t)
        barva = kk._mix(B["zvyrazneni"], B["pozadi"], 0.0 if kk.kontrast(B["zvyrazneni"], B["pozadi"]) >= 1.6 else 0.0)
        if cislo % 2:
            d.text((W - w * 0.78, 150 * N + f.size * 0.78), t, font=f, fill=barva, anchor="ls")
        else:
            d.text((-w * 0.2, 150 * N + f.size * 0.78), t, font=f, fill=barva, anchor="ls")
    if V.get("vnejsi"):                               # karta na jiném pozadí (účtenka na tmavém, papírek na nástěnce)
        Z = zeme(s, V)
        venku = Z["_tmava"] if V["vnejsi"] == "tmava" else kk._mix(Z["_svetla"], Z["_zv"], 0.42)
        ven = Image.new("RGB", platno.size, venku)
        if karta:
            m = Image.new("L", platno.size, 255)
            ImageDraw.Draw(m).rectangle(karta, fill=0)
            platno.paste(ven, (0, 0), m)
        d = ImageDraw.Draw(platno)
    if V.get("panel") == "uctenka" and karta:
        x0, y0, x1, y1 = karta
        zub = 22 * N
        maska = Image.new("L", platno.size, 0)
        dm = ImageDraw.Draw(maska)
        dm.rectangle((x0, y0 + zub, x1, y1 - zub), fill=255)
        k = x0
        while k < x1:                                 # zubaté okraje nahoře a dole
            dm.polygon([(k, y0 + zub), (k + zub, y0), (min(x1, k + 2 * zub), y0 + zub)], fill=255)
            dm.polygon([(k, y1 - zub), (k + zub, y1), (min(x1, k + 2 * zub), y1 - zub)], fill=255)
            k += 2 * zub
        papir = platno.copy()
        Z = zeme(s, V)
        platno.paste(Image.new("RGB", platno.size, Z["_tmava"]), (0, 0))
        _stin_karty(platno, karta, 4 * N, 0.25)
        platno.paste(papir, (0, 0), maska)
        d = ImageDraw.Draw(platno)
        f = _f((SPACEMONO_R, None), 24 * N)
        hlava = (s.get("handle") or "").upper() or "POKLADNA"
        d.text(((x0 + x1) / 2, y0 + 96 * N), hlava, font=_f((SPACEMONO, None), 30 * N), fill=B["text"], anchor="ms")
        d.text(((x0 + x1) / 2, y0 + 140 * N), "%s · %02d/%02d" % (_datum_cesky(), cislo, celkem), font=f,
               fill=B["tlumeny"], anchor="ms")
        _carkovane(d, x0 + 40 * N, x1 - 40 * N, y0 + 172 * N, B["tlumeny"])
        _carkovane(d, x0 + 40 * N, x1 - 40 * N, y1 - 150 * N, B["tlumeny"])
        if slide.get("role") == "vyzva":
            _kod(d, ((x0 + x1) / 2 - 220 * N, y1 - 128 * N, (x0 + x1) / 2 + 220 * N, y1 - 58 * N), B["text"], cislo + 7)
        else:
            d.text(((x0 + x1) / 2, y1 - 92 * N), "DĚKUJI ZA POZORNOST", font=f, fill=B["tlumeny"], anchor="ms")
    if V.get("panel") == "papirek" and karta:
        x0, y0, x1, y1 = karta
        papirek = kk._mix(B["pozadi"], (255, 255, 255), 0.45)
        _stin_karty(platno, karta, 6 * N, 0.18)
        d = ImageDraw.Draw(platno)
        d.rectangle(karta, fill=papirek)
        kus = _kus("paska", 300 * N, 70 * N, kk._mix(B["zvyrazneni"], (255, 255, 255), 0.35), alfa=0.7, seed=cislo)
        if kus is not None:
            kus = kus.rotate(-4 if cislo % 2 else 3, expand=True, resample=Image.BICUBIC)
            _poloz(platno, kus, (x0 + x1) / 2 - kus.width / 2, y0 - kus.height / 2)
        d = ImageDraw.Draw(platno)
    if V.get("oblouky") and not ma_media and horni + vys < H - 330 * N:   # retro: duhové oblouky, nikdy pod textem
        cx, cy = (W + 40 * N, H + 40 * N) if cislo % 2 else (-40 * N, H + 40 * N)
        barvy = [B["zvyrazneni"], kk._mix(B["zvyrazneni"], B["pozadi"], 0.45), B["text"], kk._mix(B["text"], B["pozadi"], 0.6)]
        for k, barva in enumerate(barvy):
            r = (330 - k * 56) * N
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=barva)
        r = 106 * N
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=B["pozadi"])
    if V.get("panel") == "poznamka" and karta:
        bila = kk._mix(B["pozadi"], (255, 255, 255), 0.75)
        _stin_karty(platno, karta, 44 * N)
        d = ImageDraw.Draw(platno)
        d.rounded_rectangle(karta, radius=44 * N, fill=bila)
        fh = _f((INTER, "Medium"), 32 * N)
        x0, y0, x1, _ = karta
        barva = B["zvyrazneni"] if kk.kontrast(B["zvyrazneni"], bila) >= 2.4 else B["text"]
        d.text((x0 + 44 * N, y0 + 74 * N), "‹ Poznámky", font=fh, fill=barva, anchor="ls")
        for k in range(3):
            cx = x1 - 60 * N - k * 22 * N
            d.ellipse((cx - 5 * N, y0 + 62 * N, cx + 5 * N, y0 + 72 * N), fill=barva)
        fd = _f((INTER, "Regular"), 24 * N)
        d.text(((x0 + x1) / 2, y0 + 140 * N), _datum_cesky(), font=fd, fill=kk._mix(B["text"], bila, 0.55), anchor="ms")
    if V.get("panel") == "dlazdice":
        M, G = 56 * N, 20 * N
        bila = kk._mix(B["pozadi"], (255, 255, 255), 0.6)
        if B["zem"] == "tmava" or kk.kontrast(B["text"], bila) < 4.5:   # tmavé pozadí se světlým textem: tmavá dlaždice
            bila = kk._mix(B["pozadi"], (255, 255, 255), 0.08)
        hero = (M, horni - 52 * N, W - M, min(H - M, horni + vys + 52 * N))
        d.rounded_rectangle(hero, radius=40 * N, fill=bila)
        volno = hero[1] - G - M
        if not ma_media and volno > 260 * N:            # nad hlavní dlaždicí ještě dvě: číslo slidu a štítek
            lev = (M, M, M + (W - 2 * M - G) * 0.58, hero[1] - G)
            prav = (lev[2] + G, M, W - M, hero[1] - G)
            if cislo % 2 == 0:                         # rytmus: na sudých slidech si dlaždice vymění místo
                prav = (M, M, M + (W - 2 * M - G) * 0.42, hero[1] - G)
                lev = (prav[2] + G, M, W - M, hero[1] - G)
            akc = kk._mix(B["pozadi"], B["zvyrazneni"], 0.55)
            d.rounded_rectangle(lev, radius=40 * N, fill=akc)
            d.rounded_rectangle(prav, radius=40 * N, fill=B["text"])
            fc = _f((ARCHIVO, None), int(min(lev[3] - lev[1], 520 * N) * 0.62))
            tc = B["text"] if kk.kontrast(B["text"], akc) >= kk.kontrast(B["pozadi"], akc) else B["pozadi"]
            d.text((lev[0] + 44 * N, lev[3] - 40 * N), "%02d" % cislo, font=fc, fill=tc, anchor="ls")
            stit = (slide.get("stitek") or s.get("handle") or "").upper()
            if stit:
                fm = _f((SPACEMONO, None), 24 * N)
                _pismena(d, (prav[0] + 36 * N, prav[1] + 64 * N), stit[:18], fm, B["pozadi"], 0.08)
            d.text((prav[2] - 40 * N, prav[3] - 40 * N), "→", font=_f((INTER, "Bold"), 90 * N), fill=B["pozadi"], anchor="rs")
        elif ma_media and volno > 120 * N:
            lev, prav = bento_media(W, H, horni)
            akc = kk._mix(B["pozadi"], B["zvyrazneni"], 0.55)
            d.rounded_rectangle(lev, radius=40 * N, fill=akc)
            d.rounded_rectangle(prav, radius=40 * N, fill=B["text"])
            tc = B["text"] if kk.kontrast(B["text"], akc) >= kk.kontrast(B["pozadi"], akc) else B["pozadi"]
            fc = _f((ARCHIVO, None), int(min((lev[2] - lev[0] - 60 * N) / 1.25, (lev[3] - lev[1]) * 0.62)))
            d.text((lev[0] + 30 * N, lev[3] - 36 * N), "%02d" % cislo, font=fc, fill=tc, anchor="ls")
    if V.get("linka_nad"):
        barva = B["zvyrazneni"] if V.get("linka_barva") and kk.kontrast(B["zvyrazneni"], B["pozadi"]) >= 2 else B["text"]
        d.line((V.get("bok", BOK) * N, horni - 34 * N, V.get("bok", BOK) * N + (220 if V.get("linka_barva") else 140) * N,
                horni - 34 * N), fill=barva, width=(12 if V.get("linka_barva") else 6) * N)


def _carkovane(d, x0, x1, y, barva):
    x = x0
    while x < x1:
        d.line((x, y, min(x1, x + 14 * N), y), fill=barva, width=2 * N)
        x += 24 * N


def _kod(d, box, barva, seed):
    """Čárový kód (jen ozdoba, nic nekóduje)."""
    import random
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    x = x0
    while x < x1:
        w = rnd.choice((1, 1, 2, 3)) * 3 * N
        d.rectangle((x, y0, min(x1, x + w), y1), fill=barva)
        x += w + rnd.choice((1, 2, 2, 3)) * 3 * N


def _po_textu(platno, V, B, slide, horni, vys, W):
    if V.get("linky_vyrok") and slide.get("role") == "vyrok":
        d = ImageDraw.Draw(platno)
        for y in (horni - 40 * N, horni + vys + 24 * N):
            d.line((BOK * N, y, W - BOK * N, y), fill=B["text"], width=2 * N)


# ------------------------------------------------------------------ jeden slide
def nakresli_slide(slide, s, V, cislo, celkem, reel=None, klicove_slovo=None, okno_videa=False, seed=0):
    sirka, vyska = kk.POMERY.get(s.get("pomer"), kk.POMERY["4:5"])
    role = slide.get("role", "bod")
    B = barvy_slidu(s, V, role, cislo, celkem)
    foto = kk._najdi_fotku(reel, slide.get("foto")) if reel else None
    obr = najdi_obrazek(reel, slide.get("obrazek_soubor")) if reel and not foto else None
    ma_media = bool(foto) or bool(obr) or bool(okno_videa)
    bento = V.get("panel") == "dlazdice" and (bool(foto) or bool(okno_videa))
    misto_navic = round((vyska - NAHORE - DOLE) * N * (0.55 if bento else 0.45)) if ma_media else 0
    K, b, vys, upo = rozvrhni(slide, s, V, B, sirka, vyska, cislo, klicove_slovo, misto_navic, seed)
    W, H = sirka * N, vyska * N
    poloha = "dole" if ma_media else V.get("poloha", "stred")
    if role == "hook" and not ma_media and poloha == "nahore" and V.get("pozadi", ("",))[0] != "slunce":
        poloha = "stred"
    horni_cis = NAHORE * N + (30 * N if V.get("cislovani") or V.get("hlavicka") else 0)
    karta = None
    if V.get("panel") in ("poznamka", "uctenka", "papirek"):   # karta přes skoro celý slide, text v ní nahoře
        okraj_x = {"poznamka": 56, "uctenka": 160, "papirek": 100}[V["panel"]]
        okraj_y = {"poznamka": 84, "uctenka": 70, "papirek": 120}[V["panel"]]
        karta = (okraj_x * N, okraj_y * N, sirka * N - okraj_x * N, vyska * N - okraj_y * N)
        horni_cis = karta[1] + {"poznamka": 196, "uctenka": 210, "papirek": 110}[V["panel"]] * N
        poloha = "nahore_pevne" if not ma_media else poloha
    dolni = H - DOLE * N
    if karta:                                         # karta: text končí nad patičkou karty
        dolni = karta[3] - {"uctenka": 175, "poznamka": 60, "papirek": 70}.get(V["panel"], 60) * N
    if poloha == "dole":
        horni = dolni - vys
    elif poloha == "nahore_pevne":
        horni = horni_cis
    elif poloha == "nahore":                          # nahoře, ale krátký text nevisí u horního okraje
        horni = horni_cis + round(max(0, dolni - horni_cis - vys) * 0.22)
    else:
        horni = round(H * 0.5 - vys / 2)
    horni = max(horni_cis, min(horni, dolni - vys))
    platno = pozadi(V, B, W, H, seed, cislo, celkem)
    info = {}
    foto_v_okne = False
    _pred_textem(platno, V, B, slide, cislo, celkem, s, W, H, horni, vys, karta, ma_media)
    if bento:
        _, prav = bento_media(W, H, horni)
        x, y = prav[0] // N, prav[1] // N
        w, h = (prav[2] - prav[0]) // N, (prav[3] - prav[1]) // N
    if bento and foto:
        try:
            from . import karusel_obrazky as ko
            um = ko.umisti(str(foto), w, h, (h, h))
            kk.vloz_okno(platno, ko.vyrizni(str(foto), um, w, h).convert("RGB"), (x, y, w, h), polomer=40)
            upo += [u for u in dict.fromkeys(um.get("upozorneni") or []) if "obličej" not in u]
        except ImportError:
            kk.vloz_okno(platno, ImageOps.fit(ImageOps.exif_transpose(Image.open(foto)).convert("RGB"), (w, h),
                                              Image.LANCZOS, centering=(0.5, 0.3)), (x, y, w, h), polomer=40)
        foto = None
        foto_v_okne = True
    elif bento and okno_videa:
        info["okno"] = (x, y, w, h)
        info["telefon"] = {"stred": (x + w // 2, y + h // 2), "sirka": round(min(w * 0.8, (h - 56) / 2.06)), "uhel": 0.0}
    elif foto:
        y_od = max(0, horni // N - round(vyska * 0.20))
        y_do = max(y_od + 1, horni // N - 24)
        druh_f, img, box, u = kk.foto_na_slide(foto, sirka, vyska, y_od, y_do)
        if druh_f == "plna":
            kk._prechod(img, B["pozadi"], y_od, y_do)
            maska = Image.new("L", (1, vyska), 0)
            for y in range(vyska):
                maska.putpixel((0, y), 0 if y >= y_do else 255)
            platno.paste(img.resize((W, H), Image.LANCZOS), (0, 0), maska.resize((W, H)))
        else:
            if karta:                                   # v kartě (poznámky, účtenka, papírek) okno začíná pod hlavičkou
                x, y, w, h = box
                y2 = karta[1] // N + {"uctenka": 200, "poznamka": 170, "papirek": 70}.get(V.get("panel"), 80)
                box = (x, y2, w, max(200, h - (y2 - y)))
            kk.vloz_okno(platno, img, box)
            foto = None
            foto_v_okne = True
        upo += u
    elif obr:
        top = (NAHORE - 40) * N
        if karta:
            top = karta[1] + {"uctenka": 200, "poznamka": 170, "papirek": 70}.get(V["panel"], 80) * N
        max_h = horni - 60 * N - top
        o = _nacti_obrazek(obr)
        if o is None:
            upo.append("obrázek „%s“ neumím otevřít, pošli ho jako PNG nebo JPG; slide je bez něj" % obr.name)
        else:
            kus = uprav_obrazek(o, V, B, W - 2 * BOK * N, max_h, seed + cislo, slide.get("obrazek_uprava"))
            _poloz(platno, kus, (W - kus.width) / 2, top + (max_h - kus.height) / 2)
    elif okno_videa:
        vy = max(NAHORE - 40, 100)
        vys_o = horni // N - 56 - vy
        sir_o = min(sirka - 2 * BOK, round(vys_o * 0.8))
        info["okno"] = ((sirka - sir_o) // 2, vy, sir_o, vys_o)
        info["telefon"] = {"stred": (sirka // 2, vy + vys_o // 2), "sirka": round(min(sir_o, vys_o / 2.06) * 0.92)}
        if okno_videa != "telefon":
            x, y, w, h = info["okno"]
            ImageDraw.Draw(platno).rounded_rectangle((x * N, y * N, (x + w) * N, (y + h) * N), radius=36 * N,
                                                     fill=B["krabicka"])
    d = ImageDraw.Draw(platno)
    y = horni
    for v, kresli in b.casti:
        kresli(platno, ImageDraw.Draw(platno), y)
        y += v
    _po_textu(platno, V, B, slide, horni, vys, W)
    d = ImageDraw.Draw(platno)
    fch = _f(V["stitek_pismo"] if V["stitek_pismo"][0] in (MONO, SPACEMONO) else V["text"], 24 * N)
    if V.get("cislovani"):
        _pismena(d, (BOK * N, H - 58 * N), "%02d / %02d" % (cislo, celkem), fch, B["tlumeny"], 0.1)
    if s.get("handle") and not foto:                  # přes fotku podpis nedávat
        fh = _f(V["text"], 28 * N)
        if V.get("cislovani"):
            d.text((W - BOK * N, H - 58 * N), s["handle"], font=fh, fill=B["tlumeny"], anchor="rs")
        elif V.get("hlavicka") == "svycar":
            d.text((W - BOK * N, 92 * N), s["handle"], font=_f((SPACEMONO, None), 22 * N), fill=B["text"], anchor="rs")
        elif V.get("hlavicka") or V.get("panel") in ("poznamka", "uctenka"):
            pass                                       # podpis už je v hlavičce (noviny, účtenka) nebo by překážel
        else:
            d.text((W / 2, 70 * N), s["handle"], font=fh, fill=(255, 255, 255) if foto and role == "hook" else B["tlumeny"],
                   anchor="mm")
    if role == "hook" and V.get("obalka_sipka") and not foto and cislo < celkem:
        if not _ozdoba(platno, "sipka", (W - 250 * N, H - 120 * N), (W - 80 * N, H - 150 * N), B["zvyrazneni"], 6 * N,
                       ohnuti=0.35, seed=seed):
            d.line((W - 230 * N, H - 120 * N, W - 90 * N, H - 120 * N), fill=B["zvyrazneni"], width=6 * N)
    if slide.get("foto") and not foto and not foto_v_okne:
        upo.append("fotku „%s“ jsem nenašla, slide je jen s textem" % slide["foto"])
    if slide.get("obrazek_soubor") and not obr and not foto:
        upo.append("obrázek „%s“ jsem nenašla, slide je jen s textem" % slide["obrazek_soubor"])
    if kk.kontrast(B["text"], B["pozadi"]) < 4.5:
        upo.append("text a pozadí jsou si barvou blízko, špatně se to čte")
    return platno.resize((sirka, vyska), Image.LANCZOS), upo, info


# ------------------------------------------------------------------ výběr vzhledu
def nedavne(reel, kolik=3):
    """Vzhledy posledních karuselů ve všech jejích reelech (nejnovější první), ať se nabízí i něco nového."""
    reely = Path(reel).expanduser().parent
    zaznamy = []
    for k in reely.glob("*/VYSTUP/karusel-*/karusel.json"):
        try:
            v = json.loads(k.read_text(encoding="utf-8")).get("vzhled")
        except (OSError, ValueError):
            continue
        if v:
            zaznamy.append((k.stat().st_mtime, v))
    out = []
    for _, v in sorted(zaznamy, reverse=True):
        if v not in out:
            out.append(v)
    return out[:kolik]


def navrhni(reel, kolik=4, vybrat=None):
    """Vzhledy k ukázce: zadané, jinak minulý (když nějaký byl) a pak ty, které poslední dobou nepoužila,
    pokaždé jiný výběr (podle reelu), ať se nenabízí stále stejné čtyři."""
    import random
    if vybrat:
        return [k for k in (najdi(x) for x in vybrat) if k]
    nedav = nedavne(reel)
    pouzite_posledni = nedav[:1]
    ostatni = [k for k in VZHLEDY if k not in nedav]
    random.Random(_seed(Path(reel).expanduser().name, len(nedav))).shuffle(ostatni)
    zbytek = [k for k in nedav if k not in pouzite_posledni]
    return (pouzite_posledni + ostatni + zbytek)[:kolik] if pouzite_posledni else (ostatni + zbytek)[:kolik]


def ukazka_vzhledu(reel, s, klic, scenar):
    """Obálka a jeden obsahový slide ve vzhledu `klic`, vedle sebe (zmenšené). Vrátí Image."""
    sl = scenar.get("slidy") or []
    hook = next((x for x in sl if x.get("role") == "hook"), None) or {"role": "hook", "nadpis": "Tvůj [[karusel]]"}
    bod = next((x for x in sl if x.get("role") in ("bod", "sazky") and x.get("nadpis")), None) or {
        "role": "bod", "stitek": "Krok 1", "nadpis": "Takhle vypadá\n[[obsahový]] slide", "pod": "Menší text pod nadpisem."}
    s2 = dict(s, vzhled=klic)
    a = kk.nakresli_slide(dict(hook, foto=None, video=None), s2, 1, len(sl) or 2, reel, scenar.get("klicove_slovo"))[0]
    b = kk.nakresli_slide(dict(bod, foto=None, video=None), s2, 2, len(sl) or 2, reel, scenar.get("klicove_slovo"))[0]
    w, h = a.size
    plocha = Image.new("RGB", (w * 2 + 40, h), (236, 233, 228))
    plocha.paste(a, (0, 0))
    plocha.paste(b, (w + 40, 0))
    return plocha


def nahled_vzhledu(reel, s, klice, scenar, vystup):
    """Jeden obrázek s očíslovanými vzhledy (obálka + obsahový slide), pod každým číslo a název."""
    kusy = [ukazka_vzhledu(reel, s, k, scenar) for k in klice]
    sir = 1100
    dila = []
    for k, kus in zip(klice, kusy):
        kus = kus.resize((sir, round(kus.height * sir / kus.width)), Image.LANCZOS)
        dila.append((k, kus))
    f = _f((INTER, "Bold"), 44)
    radek = dila[0][1].height + 90
    sloupcu = 2 if len(dila) > 1 else 1
    radku = (len(dila) + sloupcu - 1) // sloupcu
    plocha = Image.new("RGB", (sloupcu * (sir + 60) + 60, radku * (radek + 40) + 40), (246, 244, 240))
    d = ImageDraw.Draw(plocha)
    for i, (k, kus) in enumerate(dila):
        x = 60 + (i % sloupcu) * (sir + 60)
        y = 40 + (i // sloupcu) * (radek + 40)
        plocha.paste(kus, (x, y))
        d.text((x, y + kus.height + 58), "%d · %s" % (i + 1, VZHLEDY[k]["nazev"]), font=f, fill=(40, 36, 38), anchor="ls")
    vystup.parent.mkdir(parents=True, exist_ok=True)
    plocha.save(vystup, quality=88)
    return vystup


def krok_vzhledy(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, vzhledy")
    if not r.is_dir():
        k.cervena("složka reelu %s neexistuje." % r, "pošli cestu ke složce reelu.")
        return k.kod()
    if a.seznam:
        for radek in popis_vzhledu():
            print("  " + radek)
        k.zelena("%d vzhledů." % len(VZHLEDY))
        return k.kod()
    vybrat = [x for x in (a.vybrat or "").split(",") if x.strip()] or None
    nezname = [x for x in (vybrat or []) if not najdi(x)]
    if nezname:
        k.cervena("vzhled %s neznám." % ", ".join(nezname), "vyber z: %s." % ", ".join(VZHLEDY))
        return k.kod()
    klice = navrhni(r, a.kolik, vybrat)
    scenar = projekt.nacti_json(Path(a.scenar).expanduser() if a.scenar else
                                projekt.slozky(r)["pracovni"] / "karusel" / "scenar.json", {}) or {}
    s = kk.nacti_styl(r)
    cil = nahled_vzhledu(r, s, klice, scenar, projekt.slozky(r)["pracovni"] / "karusel" / "vzhledy-ukazka.jpg")
    otevreno = (not a.neotvirat) and kk.otevri(cil)
    for i, kl in enumerate(klice, 1):
        print("  %d · %s (%s): %s" % (i, VZHLEDY[kl]["nazev"], kl, VZHLEDY[kl]["popis"]))
    nedav = nedavne(r, 1)
    k.zelena("ukázka %d vzhledů v jejích barvách (%s)%s." % (len(klice), "otevřená" if otevreno else cil.name,
                                                            ", minule měla %s" % VZHLEDY[nedav[0]]["nazev"] if nedav else ""),
             dalsi="zeptej se jednou otázkou, který vzhled chce (čísla z ukázky, nebo „překvap mě“). Pro tenhle karusel "
                   "zapiš \"vzhled\" do scenar.json; natrvalo karusel barvy --uloz --vzhled <klíč>.")
    return k.kod()


# ------------------------------------------------------------------ screenshoty z reelu a nové
def _pocet(n, jeden, dva, pet):
    return "%d %s" % (n, jeden if n == 1 else (dva if 2 <= n <= 4 else pet))


PRIPONY_OBR = (".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif")


def obrazky_reelu(reel):
    """Obrázky, které studentka nahrála k reelu (PODKLADY-SEM, jen hlavní složka), a nahrávky obrazovky.
    U každého, jestli ho plán reelu použil. Vrátí (obrázky, nahrávky, už připravené pro karusel)."""
    sl = projekt.slozky(Path(reel).expanduser())
    plan = ""
    p = sl["pracovni"] / "plan-strihu.json"
    if p.exists():
        plan = p.read_text(encoding="utf-8", errors="replace")
    obr = [{"jmeno": x.name, "cesta": str(x), "v_reelu": x.name in plan}
           for x in sorted(sl["podklady"].glob("*"))
           if x.is_file() and x.suffix.lower() in PRIPONY_OBR and not x.name.startswith(".")]
    nahr_dir = sl["podklady"] / "NAHRAVKY-OBRAZOVKY"
    nahr = [{"jmeno": x.name, "cesta": str(x)} for x in sorted(nahr_dir.glob("*"))
            if x.is_file() and x.suffix.lower() in (".mp4", ".mov")] if nahr_dir.is_dir() else []
    moje_dir = sl["pracovni"] / "karusel" / "obrazky"
    moje = [x.name for x in sorted(moje_dir.glob("*")) if x.is_file()] if moje_dir.is_dir() else []
    return obr, nahr, moje


def pridej_obrazky(reel, cesty):
    """Zkopíruje nové screenshoty do PRACOVNI/karusel/obrazky/ (nikdy ne do PODKLADY-SEM, ať nejdou do reelu).
    HEIC převede na JPG. Nic nepřepíše. Vrátí (jména, chyby)."""
    cil = projekt.slozky(Path(reel).expanduser())["pracovni"] / "karusel" / "obrazky"
    cil.mkdir(parents=True, exist_ok=True)
    jmena, chyby = [], []
    for c in cesty:
        src = Path(c).expanduser()
        if not src.is_file() or src.suffix.lower() not in PRIPONY_OBR:
            chyby.append("%s není obrázek (PNG, JPG, WEBP, HEIC)." % src.name)
            continue
        try:
            from .karusel_obrazky import _ascii_jmeno
            zaklad = _ascii_jmeno(src.stem) or "screenshot"
        except ImportError:
            zaklad = src.stem
        jmeno = zaklad + (".jpg" if src.suffix.lower() in (".heic", ".heif") else src.suffix.lower())
        dst, i = cil / jmeno, 2
        while dst.exists():
            dst = cil / ("%s-%d%s" % (Path(jmeno).stem, i, Path(jmeno).suffix))
            i += 1
        try:
            if src.suffix.lower() in (".heic", ".heif"):
                from . import karusel_obrazky
                karusel_obrazky.otevri(src).convert("RGB").save(dst, quality=95)
            else:
                with Image.open(src) as im:
                    im.verify()
                dst.write_bytes(src.read_bytes())
        except Exception:  # noqa: BLE001
            chyby.append("obrázek %s neumím otevřít, pošli ho jako PNG nebo JPG." % src.name)
            continue
        jmena.append(dst.name)
    return jmena, chyby


def krok_obrazky(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, screenshoty")
    if not r.is_dir():
        k.cervena("složka reelu %s neexistuje." % r, "pošli cestu ke složce reelu.")
        return k.kod()
    if a.cesty:
        jmena, chyby = pridej_obrazky(r, a.cesty)
        for c in chyby:
            k.info(c)
        if not jmena:
            k.cervena("žádný obrázek se nepřidal.", "pošli screenshoty jako PNG nebo JPG.")
            return k.kod()
        print("Přidané screenshoty (do slidu jako \"obrazek_soubor\"): " + ", ".join(jmena))
        k.zelena("%s přidán%s." % (_pocet(len(jmena), "screenshot", "screenshoty", "screenshotů"), "y" if len(jmena) > 1 else ""),
                 dalsi="přiřaď je ke slidům (\"obrazek_soubor\") a pokračuj dalším krokem dovednosti.")
        return k.kod()
    obr, nahr, moje = obrazky_reelu(r)
    if obr:
        print("Obrázky z reelu (PODKLADY-SEM):")
        for o in obr:
            print("  %s%s" % (o["jmeno"], "  (v reelu použitý)" if o["v_reelu"] else ""))
    if nahr:
        print("Nahrávky obrazovky z reelu (můžou být video slide): " + ", ".join(n["jmeno"] for n in nahr))
    if moje:
        print("Screenshoty pro karusel (PRACOVNI/karusel/obrazky): " + ", ".join(moje))
    k.zelena("z reelu %s a %s, pro karusel %s." % (_pocet(len(obr), "obrázek", "obrázky", "obrázků"),
                                                    _pocet(len(nahr), "nahrávka obrazovky", "nahrávky obrazovky",
                                                           "nahrávek obrazovky"),
                                                    _pocet(len(moje), "screenshot", "screenshoty", "screenshotů")),
             dalsi="zeptej se jednou otázkou: použít stejné screenshoty jako v reelu · mám jiné, pošlu je · bez screenshotů. "
                   "Do slidu je dej jako \"obrazek_soubor\": \"<jméno>\"." if (obr or moje) else
                   "zeptej se, jestli má screenshoty, které chce do karuselu (pošle je, přidej je karusel obrazky).")
    return k.kod()
