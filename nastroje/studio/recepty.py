"""Recepty: tvar schváleného reelu uložený tak, aby ho šlo zopakovat s jiným videem a jinými texty (Marcela 22. 12. 2026).

Recept je „kód“ reelu: délka, jaký úsek videa vybrat, kolik vrstev má nadpis, jaká písma, velikosti, barvy, kde stojí,
kdy který řádek naskočí, oválek PS, co natočit a jakou hudbu přidat. Neobsahuje slova ani jméno autorky předlohy.
Recepty jedou ve dvou složkách: balicek/recepty (dodává studio všem) a Reely/RECEPTY (vlastní recepty zákaznice).
Vlastní recept se stejným jménem má přednost.

Všechno měří místní program (ffmpeg, numpy, OpenCV), Claude snímky klientek nevidí. Funguje na Macu i Windows:
žádná cesta se nepředává OpenCV (nativni.py), ffmpeg dostává cestu jako argument (Python ji předá v UTF-8).
"""
import json
import re
import subprocess
import time
import unicodedata
from pathlib import Path

import numpy as np

from .cesty import BALICEK

SIRKA, VYSKA = 1080, 1920
HORNI_OKRAJ, DOLNI_OKRAJ = 220, 450      # bezpečné pásmo reelu (Marcela 18. 10. 2026)

# ---------------------------------------------------------------- čísla číslovkou

# Číslo v nadpisu lidi zastaví víc než slovo (Marcela 21. 12. 2026: „pět“ → „5“). Jen 2 až 20: „jedna“ bývá
# zájmeno („jedna z nich“), proto zůstává slovem. Tvary pro češtinu i slovenštinu.
CISLOVKY = {
    "dva": 2, "dvě": 2, "dvou": 2, "dvěma": 2, "dve": 2, "dvoch": 2,
    "tři": 3, "tří": 3, "třech": 3, "třem": 3, "tri": 3, "troch": 3,
    "čtyři": 4, "čtyř": 4, "čtyřech": 4, "štyri": 4, "štyroch": 4,
    "pět": 5, "pěti": 5, "päť": 5, "piatich": 5,
    "šest": 6, "šesti": 6, "šesť": 6, "šiestich": 6,
    "sedm": 7, "sedmi": 7, "sedem": 7, "siedmich": 7,
    "osm": 8, "osmi": 8, "osem": 8, "ôsmich": 8,
    "devět": 9, "devíti": 9, "deväť": 9, "deviatich": 9,
    "deset": 10, "deseti": 10, "desať": 10, "desiatich": 10,
    "jedenáct": 11, "dvanáct": 12, "třináct": 13, "čtrnáct": 14, "patnáct": 15,
    "šestnáct": 16, "sedmnáct": 17, "osmnáct": 18, "devatenáct": 19, "dvacet": 20,
}
_VZOR_CISLOVEK = re.compile(r"(?<![\w])(%s)(?![\w])" % "|".join(sorted(CISLOVKY, key=len, reverse=True)), re.IGNORECASE)


def cislovky(text):
    """„Tady je pět věcí“ → „Tady je 5 věcí“. Ostatní text beze změny."""
    if not text:
        return text
    return _VZOR_CISLOVEK.sub(lambda m: str(CISLOVKY[m.group(1).lower()]), text)


# ---------------------------------------------------------------- jména a složky

def slug(nazev):
    t = unicodedata.normalize("NFKD", str(nazev)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "recept"


def slozky(reely):
    """Kde se recepty hledají: nejdřív vlastní (Reely/RECEPTY), pak dodané se studiem (balicek/recepty)."""
    out = []
    if reely:
        out.append(Path(reely) / "RECEPTY")
    out.append(BALICEK / "recepty")
    return out


def seznam(reely=None):
    """Všechny recepty (vlastní přepíše dodaný se stejným slug). Vrátí seznam slovníků s klíčem "_soubor"."""
    nalez = {}
    for sl in reversed(slozky(reely)):
        if not sl.is_dir():
            continue
        for f in sorted(sl.glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(r, dict) and r.get("bloky"):
                r["_soubor"] = str(f)
                nalez[r.get("slug") or f.stem] = r
    return sorted(nalez.values(), key=lambda r: r.get("nazev", ""))


def nacti(reely, jmeno):
    """Recept podle slug nebo názvu („Velký nadpis přes b-roll“, „velky-nadpis-pres-broll“). Nenalezen = None."""
    cil = slug(jmeno)
    for r in seznam(reely):
        if cil in (r.get("slug"), slug(r.get("nazev", ""))) or any(cil == slug(x) for x in r.get("prezdivky", [])):
            return r
    return None


def uloz(reely, recept):
    """Uloží recept do Reely/RECEPTY/<slug>.json a čitelný popis .md. Vrátí cestu k JSON."""
    sl = Path(reely) / "RECEPTY"
    sl.mkdir(parents=True, exist_ok=True)
    recept = {k: v for k, v in recept.items() if not k.startswith("_")}
    recept.setdefault("slug", slug(recept.get("nazev", "recept")))
    recept.setdefault("kdy", time.strftime("%Y-%m-%d"))
    cesta = sl / (recept["slug"] + ".json")
    cesta.write_text(json.dumps(recept, ensure_ascii=False, indent=1), encoding="utf-8")
    (sl / (recept["slug"] + ".md")).write_text(popis(recept), encoding="utf-8")
    return cesta


def popis(recept):
    """Čitelný návod k receptu pro zákaznici (co natočit, jaké texty, jaká hudba)."""
    md = ["# Recept: %s" % recept.get("nazev", recept.get("slug")), ""]
    if recept.get("popis"):
        md += [recept["popis"], ""]
    md += ["Délka reelu: %.1f s, jeden záběr bez střihu." % float(recept.get("delka", 8)), ""]
    if recept.get("natoceni"):
        md += ["## Co natočit", "", recept["natoceni"], ""]
    md += ["## Texty", ""]
    for t in recept.get("texty", []):
        md.append("- **%s**: %s%s" % (t.get("nazev", t["role"]), t.get("popis", ""),
                                       (" Příklad: „%s“." % t["priklad"]) if t.get("priklad") else ""))
    md.append("")
    if recept.get("hudba"):
        h = recept["hudba"]
        md += ["## Hudba", "", "%s%s" % (h.get("nazev", ""), (" (%s)" % h["poznamka"]) if h.get("poznamka") else ""), ""]
    md += ["## Příkaz", "", "`STUDIO broll --reel \"<složka>\" --recept %s --nadpis \"%s\"%s`" % (
        recept.get("slug"), " / ".join(t.get("priklad", t["role"]) for t in recept.get("texty", []) if t["role"] != "ps"),
        (" --ps \"%s\"" % next((t.get("priklad", "PS") for t in recept.get("texty", []) if t["role"] == "ps"), "PS"))
        if any(t["role"] == "ps" for t in recept.get("texty", [])) else ""), ""]
    return "\n".join(md)


# ---------------------------------------------------------------- měření videa

def _snimky(cesta, fps, sirka, vyska, od=None, do=None, barevne=False):
    """Snímky videa jako pole numpy (šedé nebo RGB), zmenšené. ffmpeg otáčí podle metadat sám."""
    args = ["ffmpeg", "-v", "error"]
    if od is not None:
        args += ["-ss", "%.3f" % od]
    args += ["-i", str(cesta)]
    if do is not None and od is not None:
        args += ["-t", "%.3f" % max(0.1, do - od)]
    args += ["-vf", "fps=%s,scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (fps, sirka, vyska, sirka, vyska),
             "-pix_fmt", "rgb24" if barevne else "gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(args, check=True, capture_output=True).stdout
    kan = 3 if barevne else 1
    n = len(raw) // (sirka * vyska * kan)
    pole = np.frombuffer(raw[:n * sirka * vyska * kan], dtype=np.uint8)
    return pole.reshape((n, vyska, sirka, kan) if barevne else (n, vyska, sirka))


def pohyb(cesta, fps=10):
    """Pohyb v obraze po 1/fps s: (rozdíly sousedních snímků, indexy střihů). Rozdíl = průměrná změna jasu 0 až 255."""
    sn = _snimky(cesta, fps, 36, 64).astype(np.int16)
    if len(sn) < 2:
        return np.zeros(0), []
    roz = np.abs(np.diff(sn, axis=0)).mean(axis=(1, 2))
    med = float(np.median(roz)) if len(roz) else 0.0
    strihy = [i + 1 for i, v in enumerate(roz) if v > max(25.0, 6 * med + 4)]
    return roz, strihy


def vyber_usek(cesta, delka, styl_pohybu="klidny", fps=10, rozdily=None, strihy=None, delka_videa=None):
    """Najde nejlepší souvislý úsek dané délky: bez střihu, ne hned po začátku nebo po střihu (natahování ruky
    k telefonu, Marcela 21. 12. 2026), bez prudkých pohybů, s pohybem jako v předloze (klidný nebo živý).
    Vrátí (od v s, popis). Krátké video = od 0."""
    if rozdily is None:
        rozdily, strihy = pohyb(cesta, fps)
    rozdily = np.asarray(rozdily, dtype=float)
    strihy = list(strihy or [])
    n = len(rozdily) + 1                              # počet snímků
    okno = int(round(delka * fps))
    if delka_videa is None:
        delka_videa = n / fps
    if okno >= n - 1:
        return 0.0, "video je krátké, beru ho od začátku"
    cil = float(np.percentile(rozdily, 70 if styl_pohybu == "zivy" else 40))
    med = float(np.median(rozdily)) + 0.5
    preskocit = int(0.8 * fps)
    hranice = [0] + strihy + [n]                      # záběry mezi střihy: [hranice[i], hranice[i+1])
    nej = None
    for a, b in zip(hranice[:-1], hranice[1:]):
        zacatek = a + preskocit                       # po začátku i po střihu se první chvíle přeskočí
        konec = b - int(0.3 * fps)
        for s in range(zacatek, konec - okno + 1):
            w = rozdily[s:s + okno - 1]
            if len(w) == 0:
                continue
            spicka = float(w.max()) / med
            prvni = float(rozdily[s:s + fps].mean()) if s + fps <= len(rozdily) else float(w.mean())
            skore = abs(float(w.mean()) - cil) / (cil + 1.0)
            skore += 0.5 * max(0.0, spicka - 3.0) / 3.0                    # prudký pohyb uprostřed
            skore += 0.6 * max(0.0, prvni / (cil + 1.0) - 1.8)             # začátek s velkým pohybem
            if nej is None or skore < nej[0]:
                nej = (skore, s)
    if nej is None:
        # žádný záběr není dost dlouhý: nejdelší úsek bez střihu, od začátku záběru
        a, b = max(zip(hranice[:-1], hranice[1:]), key=lambda x: x[1] - x[0])
        return round(a / fps, 2), "žádný záběr bez střihu není dost dlouhý, beru nejdelší"
    od = round(nej[1] / fps, 2)
    return od, "úsek %.1f až %.1f s: bez střihu, %s pohyb, bez prudkého začátku" % (
        od, od + delka, "živý" if styl_pohybu == "zivy" else "klidný")


def jas_v_obdelniku(cesta, od, do, obdelnik, fps=2):
    """Průměrný jas (0 až 255) pozadí v obdélníku (x0, y0, x1, y1 v pixelech reelu 1080x1920) během úseku."""
    sn = _snimky(cesta, fps, 270, 480, od, do)
    if not len(sn):
        return None
    x0, y0, x1, y1 = [int(round(v / 4)) for v in obdelnik]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(270, max(x0 + 1, x1)), min(480, max(y0 + 1, y1))
    return float(sn[:, y0:y1, x0:x1].mean())


def _hsv(rgb):
    """RGB (0 až 255, pole N×3) → H (0 až 360), S, V (0 až 1)."""
    x = rgb.astype(np.float32) / 255.0
    mx, mn = x.max(axis=1), x.min(axis=1)
    d = mx - mn
    h = np.zeros(len(x), dtype=np.float32)
    nz = d > 1e-6
    r, g, b = x[:, 0], x[:, 1], x[:, 2]
    i = nz & (mx == r)
    h[i] = (60 * ((g[i] - b[i]) / d[i])) % 360
    i = nz & (mx == g) & ~(mx == r)
    h[i] = 60 * ((b[i] - r[i]) / d[i]) + 120
    i = nz & (mx == b) & ~(mx == r) & ~(mx == g)
    h[i] = 60 * ((r[i] - g[i]) / d[i]) + 240
    s = np.where(mx > 0, d / np.maximum(mx, 1e-6), 0)
    return h, s, mx


def _rgb_z_hsv(h, s, v):
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360.0, s, v)
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def barva_z_videa(cesta, od, do):
    """Barva písma, která k videu ladí a zároveň vystoupí (Marcela 21. 12. 2026: kobaltová z modrého hrnku na bílém
    tričku, růžová i švestková dřív zapadly). Postup designéra: převládající výrazné tóny videa (pleť, dřevo, džíny)
    → doplňková barva na barevném kruhu. Když ta barva ve videu někde je (hrnek, obraz), vezme se přesně její odstín.
    Pak se ztmaví, aby byla čitelná na světlém pozadí. Vrátí ((r, g, b), popis) nebo (None, důvod)."""
    sn = _snimky(cesta, 1, 180, 320, od, do, barevne=True)
    if not len(sn):
        return None, "video se nepodařilo přečíst"
    px = sn.reshape(-1, 3)
    h, s, v = _hsv(px)
    ok = (s > 0.25) & (v > 0.12) & (v < 0.9)
    if ok.sum() < 50:
        return None, "ve videu nejsou výrazné barvy"
    hh = h[ok]
    vaha = s[ok]
    # převládající odstín (průměr na kruhu, vážený sytostí)
    uhel = np.deg2rad(hh)
    prevlada = float(np.rad2deg(np.arctan2((np.sin(uhel) * vaha).sum(), (np.cos(uhel) * vaha).sum()))) % 360
    doplnek = (prevlada + 180) % 360
    biny = (hh // 15).astype(int) % 24
    vahy = np.bincount(biny, minlength=24) / float(len(px))
    kandidati = []
    for bi in range(24):
        stred = bi * 15 + 7.5
        vzd = min(abs(stred - doplnek), 360 - abs(stred - doplnek))
        if vahy[bi] >= 0.0003 and vzd <= 40:
            kandidati.append((vahy[bi], bi))
    if kandidati:
        _, bi = max(kandidati)
        vyber = biny == bi
        odstin = float(np.median(hh[vyber]))
        zdroj = "ve videu je (%.2f %% obrazu)" % (vahy[bi] * 100)
    else:
        odstin, zdroj = doplnek, "ve videu není, doplňková k převládajícím tónům"
    jas_v = 0.58
    barva = _rgb_z_hsv(odstin, 0.75, jas_v)
    while 0.2126 * barva[0] + 0.7152 * barva[1] + 0.0722 * barva[2] > 85 and jas_v > 0.25:
        jas_v -= 0.03                       # světlý odstín (tyrkysová, žlutá) by na světlém pozadí nebyl čitelný
        barva = _rgb_z_hsv(odstin, 0.75, jas_v)
    return barva, "barva #%02X%02X%02X, odstín %d°: %s (převládá odstín %d°)" % (barva + (int(odstin), zdroj, int(prevlada)))


def navrhni_obal(mp4, slozka_vystupu, jmeno, krok=0.2):
    """Návrh obalu z hotového reelu (Marcela 21. 12. 2026: titulní stránka z videa, bez grimasy): snímek, kde je vidět
    obličej zepředu a obě oči (otevřené), ostrý a bez pohybu. Uloží <jmeno>-obal.jpg. Vrátí (čas v s, popis)."""
    import cv2
    from .nativni import kaskada_obliceje, zapis_obrazek
    sn = _snimky(mp4, 1.0 / krok, 540, 960)
    if not len(sn):
        return None, "video se nepodařilo přečíst"
    obl, oci = kaskada_obliceje(), kaskada_obliceje("haarcascade_eye.xml")
    nej = None
    for i, s in enumerate(sn):
        skore = float(cv2.Laplacian(s, cv2.CV_64F).var()) / 400.0       # ostrost
        if 0 < i < len(sn) - 1:
            skore -= float(np.abs(sn[i + 1].astype(np.int16) - sn[i - 1]).mean()) / 4.0   # pohyb rozmaže obličej
        f = obl.detectMultiScale(s, 1.1, 5, minSize=(60, 60))
        duvod = "bez obličeje"
        if len(f):
            x, y, w, h = max(f, key=lambda r: r[2] * r[3])
            horni = s[y:y + int(h * 0.55), x:x + w]
            e = oci.detectMultiScale(horni, 1.1, 6, minSize=(max(8, w // 10), max(8, w // 10)))
            skore += 3.0 + min(len(e), 2) * 2.0 + (w * h) / 40000.0
            duvod = "obličej, %s" % ("obě oči otevřené" if len(e) >= 2 else ("jedno oko" if len(e) == 1 else "oči nenalezené"))
        if nej is None or skore > nej[0]:
            nej = (skore, i, duvod)
    t = round(nej[1] * krok, 2)
    cesta = Path(slozka_vystupu) / ("%s-obal.jpg" % jmeno)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.3f" % t, "-i", str(mp4), "-frames:v", "1", "-f", "image2pipe",
                          "-vcodec", "mjpeg", "-q:v", "2", "-"], check=True, capture_output=True).stdout
    obr = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if obr is not None:
        zapis_obrazek(cesta, obr, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return t, "%s (%.2f s). Soubor: %s" % (nej[2], t, cesta)


# ---------------------------------------------------------------- nadpis podle receptu

def _barva(x, vychozi=(255, 255, 255)):
    if x is None:
        return vychozi
    if isinstance(x, (list, tuple)):
        return tuple(int(v) for v in x[:3])
    t = str(x).strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", t):
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))
    raise ValueError("barva %s není kód #RRGGBB" % x)


def styl_bloku(blok, velikost, barva=None):
    """Slovník stylu pro efekty.py (stejné klíče jako mini nadpisy ve vzhledech)."""
    ovalek = bool(blok.get("ovalek"))
    b = _barva(barva) if barva is not None else _barva(blok.get("barva"), (10, 10, 10) if ovalek else (255, 255, 255))
    st = {"pismo": blok["pismo"], "varianta": blok.get("varianta"), "velikost": velikost, "barva": b,
          "barva_zvyrazneni": b, "marker": (0, 0, 0, 0), "radek": float(blok.get("radek", 1.08)), "max_sirka": SIRKA - 120,
          "podklad": None, "podklad_pad": tuple(blok.get("pad", (6, 2))), "podklad_radius": 0, "stin": 0, "za_hlavou": False}
    if ovalek:
        pad_x = int(round(velikost * 0.55))
        pad_y = int(round(velikost * 0.32))
        st.update({"podklad": _barva(blok.get("podklad"), (255, 255, 255)) + (255,), "podklad_pad": (pad_x, pad_y),
                   "podklad_radius": int(round(velikost * 0.45))})
    if blok.get("stin"):
        st.update({"stin": int(blok.get("stin_rozmaz", 10)), "stin_sila": float(blok.get("stin_sila", 0.6)),
                   "stin_posun": int(blok.get("stin_posun", 4))})
    return st


def _presne_radku(slova, font, n):
    """Slova na přesně n řádků s co nejkratším nejdelším řádkem (nadpis „na 3 řádky“ jako v předloze)."""
    n = max(1, min(n, len(slova)))
    from functools import lru_cache

    @lru_cache(maxsize=None)
    def nej(i, zbyva):
        if zbyva == 1:
            return font.getlength(" ".join(slova[i:])), (len(slova) - i,)
        lepsi = None
        for j in range(i + 1, len(slova) - zbyva + 2):
            w = font.getlength(" ".join(slova[i:j]))
            zb, poc = nej(j, zbyva - 1)
            m = max(w, zb)
            if lepsi is None or m < lepsi[0]:
                lepsi = (m, (j - i,) + poc)
        return lepsi

    radky, i = [], 0
    for p in nej(0, n)[1]:
        radky.append(" ".join(slova[i:i + p]))
        i += p
    return radky


def _zalom(text, font, max_sirka, max_radku, presne=None):
    """Text na nejvýš max_radku vyvážených řádků (lomítko = vlastní zalomení); presne = přesně tolik řádků."""
    if "\n" in text:
        return [r.strip() for r in text.split("\n") if r.strip()]
    slova = text.split()
    if presne and len(slova) >= presne:
        return _presne_radku(slova, font, int(presne))
    if max_radku <= 1 or font.getlength(text) <= max_sirka or len(slova) < 2:
        return [text]
    from .titulky import rozdel
    pocty = rozdel([font.getlength(w) for w in slova], font.getlength(" "), max_sirka)
    if len(pocty) > max_radku:
        # nevejde se: vyvážené rozdělení na max_radku řádků podle délky
        celk = font.getlength(text)
        pocty, akt, i = [], [], 0
        for w in slova:
            akt.append(w)
            if font.getlength(" ".join(akt)) >= celk / max_radku and len(pocty) < max_radku - 1:
                pocty.append(len(akt))
                akt = []
        if akt:
            pocty.append(len(akt))
    radky, i = [], 0
    for p in pocty:
        radky.append(" ".join(slova[i:i + p]))
        i += p
    return radky


def texty_z_zadani(recept, nadpis, ps=None):
    """Rozdělí zadaný nadpis („Je mi 36 / Tady je 5 věcí… / (A možná…)“) na role receptu. PS zvlášť nebo jako další díl."""
    role = [t["role"] for t in recept.get("texty", [])]
    bez_ps = [r for r in role if r != "ps"]
    dily = [x.strip() for x in (nadpis or "").split(" / ")] if " / " in (nadpis or "") else \
           [x.strip() for x in (nadpis or "").split("/")]
    dily = [d for d in dily if d]
    texty = {}
    for r, d in zip(bez_ps, dily):
        texty[r] = d.replace(" | ", "\n").replace("|", "\n")      # svislá čára = vlastní zalomení řádku
    if "ps" in role:
        if ps:
            texty["ps"] = ps.strip()
        elif len(dily) > len(bez_ps):
            texty["ps"] = dily[len(bez_ps)]
    return texty


def nadpis_podle_receptu(recept, texty, delka, barva=None, cisla=True):
    """Bloky nadpisu (mini nadpisy pro osu) a jejich styly podle receptu.
    Vrátí (bloky, styly {jméno stylu: styl}, upozornění). Bloky stojí pod sebou, střed skupiny v recept["stred_y"]."""
    from . import efekty
    from .titulky import pismo
    upoz, bloky, styly = [], [], {}
    velky_px = None
    for i, b in enumerate(recept["bloky"]):
        text = texty.get(b["role"])
        if not text:
            if b.get("povinny"):
                upoz.append("chybí text „%s“ (%s)" % (b["role"], b.get("popis", "")))
            continue
        if cisla:
            text = cislovky(text)
        max_sirka = float(b.get("max_sirka", 0.86)) * SIRKA
        if b.get("sirka"):
            # velikost tak, aby nejširší řádek měl sirka × šířku obrazu (velký nadpis jako v předloze)
            v = int(b.get("max_velikost", 320))
            while v > 40:
                f = pismo(b["pismo"], v, b.get("varianta"))
                radky = _zalom(text, f, max_sirka, int(b.get("max_radku", 1)), b.get("radku"))
                if max(f.getlength(r) for r in radky) <= float(b["sirka"]) * SIRKA:
                    break
                v -= 2
        else:
            zaklad = velky_px or int(b.get("velikost", 60))
            v = int(round(zaklad * float(b.get("pomer", 1.0)))) if velky_px and b.get("pomer") else int(b.get("velikost", 60))
            while v > 24:
                f = pismo(b["pismo"], v, b.get("varianta"))
                radky = _zalom(text, f, max_sirka, int(b.get("max_radku", 2)), b.get("radku"))
                if max(f.getlength(r) for r in radky) <= max_sirka and len(radky) <= int(b.get("max_radku", 2)):
                    break
                v -= 2
        if velky_px is None:
            velky_px = v
        jmeno = "recept_%d" % i
        styly[jmeno] = styl_bloku(b, v, barva if (barva is not None and not b.get("ovalek")) else None)
        od = float(b.get("od", 0.0))
        m = {"text": "\n".join(radky), "styl": jmeno, "efekt": "zadny", "od": round(od, 2), "do": round(delka, 2),
             "veta": None, "velikost": v, "velikost_zadana": v, "y": 0, "za_hlavou": False, "recept": b["role"]}
        if od <= 0:
            m["staticky"] = True
        bloky.append(m)
    # pod sebe, střed skupiny ve stred_y, celé v bezpečném pásmu
    vysky = [efekty.velikost_bloku(m, styly[m["styl"]])[1] for m in bloky]
    mezery = [float(recept["bloky"][int(m["styl"].split("_")[1])].get("mezera", 0.0)) * VYSKA if j else 0.0
              for j, m in enumerate(bloky)]
    celkem = sum(vysky) + sum(mezery)
    y = float(recept.get("stred_y", 0.55)) * VYSKA - celkem / 2
    y = min(max(y, HORNI_OKRAJ), VYSKA - DOLNI_OKRAJ - celkem)
    if y < HORNI_OKRAJ:
        upoz.append("nadpis je vysoký, nevejde se celý do bezpečného pásma; zkrať text")
        y = HORNI_OKRAJ
    for m, vb, mz in zip(bloky, vysky, mezery):
        y += mz
        m["y"] = m["pevne_y"] = int(round(y))
        y += vb
    return bloky, styly, upoz


def zadani_pro_recept(recept_puvodni, bloky, styly, delka, pohyb_styl, nazev, popis_textu=None):
    """Z vykresleného b-rollu udělá nový recept (krok recept --uloz)."""
    nove = []
    puv = {b["role"]: b for b in (recept_puvodni or {}).get("bloky", [])}
    velky = None
    for m in bloky:
        st = styly[m["styl"]]
        b = dict(puv.get(m["recept"], {}))
        b.update({"role": m["recept"], "pismo": st["pismo"], "varianta": st.get("varianta"),
                  "barva": "#%02X%02X%02X" % tuple(st["barva"][:3]), "od": m["od"]})
        if velky is None:
            velky = m["velikost"]
        elif not b.get("sirka"):
            b["pomer"] = round(m["velikost"] / float(velky), 3)
        if st.get("stin"):
            b.update({"stin": True, "stin_rozmaz": st["stin"], "stin_sila": st.get("stin_sila", 0.6), "stin_posun": st.get("stin_posun", 4)})
        nove.append(b)
    r = {"nazev": nazev, "slug": slug(nazev), "typ": "broll", "verze": 1, "delka": round(delka, 2), "pohyb": pohyb_styl,
         "bloky": nove}
    if recept_puvodni:
        for k in ("stred_y", "texty", "natoceni", "hudba", "popis"):
            if k in recept_puvodni:
                r[k] = recept_puvodni[k]
    if popis_textu:
        r["popis"] = popis_textu
    return r
