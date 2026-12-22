"""Karusel z reelu, etapa 2: slidy ve značce. Kreslí náš kód (Pillow, dvojnásobná velikost a zmenšení), žádný prohlížeč.

  barvy      paleta karuselu: uložená zákaznicí (NASTAVENI/karusel-styl.json), jinak předvyplněná z reelu (vzhled
             reelu, jeho barvy a písma). Nakreslí vzorek, ať si vybere: nechat, změnit, jiná paleta.
  nakresli   ze schváleného textu (PRACOVNI/karusel/scenar.json) nakreslí slidy do nové složky VYSTUP/karusel-<n>/
             (slide-01.jpg …, popisek.txt, pred-zverejnenim.txt, prehled.jpg, karusel.json). Nic nepřepisuje:
             každé kreslení je nová verze, s --slidy se překreslí jen vybrané a ostatní se převezmou z minulé verze.

Pravidla rozvržení (Marcela 26. 11.): text dole a na střed. Nadpis se zmenšuje, dokud se nevejde, nejvýš na čitelnou
hranici, pak upozornění „moc textu“. Barvy karuselu jsou v samostatném souboru, takže změna stylu reelu je nepřepíše.
"""
import json
import shutil
import sys
import webbrowser
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageStat

from . import projekt, styl, titulky
from .hlaseni import Krok

POMERY = {"3:4": (1080, 1440), "4:5": (1080, 1350)}   # 4:5 výchozí (Marcela 4. 12.: její sdílené karusely i s videem), 3:4 na přání
N = 2                                                  # kreslí se ve dvojnásobku a zmenší (ostré hrany písma)
BOK, DOLE, NAHORE = 96, 120, 150                       # okraje slidu v px (NÁVRH, doladit podle prvních karuselů)
NADPIS = {"hook": 112, "vyrok": 100, "jine": 88}        # výchozí velikost nadpisu
MIN_NADPIS = {"hook": 60, "vyrok": 54, "jine": 48}     # pod tím už to není čitelné na telefonu (NÁVRH)
NADPIS_JEN_TEXT = 12                                   # slide bez obrázku má víc místa, nadpis o kus větší
POD, POD_MIN = 42, 32
CISLO = 230
SOUBOR_STYLU = "karusel-styl.json"
VYCHOZI = {"pozadi": "#FBF6EF", "text": "#2E2A2C", "zvyrazneni": "#D48BA0", "pismo_nadpis": "Playfair Display",
           "pismo_text": "Montserrat", "handle": "", "pomer": "4:5", "vzhled": "editorial"}
KLICE = tuple(VYCHOZI)


# ------------------------------------------------------------------ barvy
def _rgb(h):
    return tuple(styl.hex_na_rgb(h)) if isinstance(h, str) else tuple(h[:3])


def _hex(rgb):
    return styl.rgb_na_hex(tuple(int(c) for c in rgb[:3])).upper()


def _mix(a, b, t):
    """Barva mezi a a b (t = 0 je a, 1 je b)."""
    return tuple(round(x + (y - x) * t) for x, y in zip(_rgb(a), _rgb(b)))


def _jas(rgb):
    c = [x / 255 for x in _rgb(rgb)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def kontrast(a, b):
    la, lb = sorted((_jas(a), _jas(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def soubor_stylu(reel):
    return Path(reel).expanduser().parent / "NASTAVENI" / SOUBOR_STYLU


def _jmeno_pisma(soubor):
    for jmeno, d in titulky.PISMA_NA_VYBER.items():
        if soubor in (d["nadpis"][0], d["titulky"][0]):
            return jmeno
    return None


def styl_z_reelu(reel):
    """Paleta předvyplněná z reelu: barvy a písma vzhledu, který reel má (jinak vzhled Barvy značky)."""
    r = Path(reel).expanduser()
    vz = projekt.nacti_json(projekt.slozky(r)["pracovni"] / "vzhled.json", {}) or {}
    s = styl.nacti(r) or styl.nacti_posledni(r)
    nazev = vz.get("vzhled") or s.get("vzhled") or "marcela"
    st = titulky.STYLY.get(nazev) or titulky.STYLY["marcela"]
    hook, mini = st.get("hook", {}), st.get("mini", {})
    podklad = hook.get("podklad") or mini.get("podklad")
    text = tuple(hook.get("barva") or (46, 42, 44))
    if podklad:
        pozadi = tuple(podklad[:3])
    else:                                   # vzhled bez karty (bílé písmo na videu): tmavé pozadí, světlý text
        pozadi = (26, 24, 26) if _jas(text) > 0.5 else (251, 246, 239)
    if kontrast(text, pozadi) < 4.5:
        text = (255, 255, 255) if _jas(pozadi) < 0.4 else (34, 30, 32)
    zv = hook.get("marker") or mini.get("marker") or st.get("vsuvka", {}).get("akcent")
    zv = tuple(zv[:3]) if zv and (len(zv) < 4 or zv[3] > 0) else None
    if s.get("barva"):
        zv = _rgb(s["barva"])
    nadpis = s.get("pismo_nadpisu") or _jmeno_pisma(hook.get("pismo", "")) or VYCHOZI["pismo_nadpis"]
    telo = (s.get("pismo_titulku") or _jmeno_pisma(mini.get("pismo", "")) or _jmeno_pisma(st.get("titulky", {}).get("pismo", ""))
            or VYCHOZI["pismo_text"])
    return {"pozadi": _hex(pozadi), "text": _hex(text), "zvyrazneni": _hex(zv or _rgb(VYCHOZI["zvyrazneni"])),
            "pismo_nadpis": nadpis if nadpis in titulky.PISMA_NA_VYBER else VYCHOZI["pismo_nadpis"],
            "pismo_text": telo if telo in titulky.PISMA_NA_VYBER else VYCHOZI["pismo_text"],
            "handle": "", "pomer": "4:5", "vzhled": "editorial", "_zdroj": "reel (vzhled %s)" % nazev}


def nacti_styl(reel):
    """Paleta karuselu: uložená zákaznicí, jinak předvyplněná z reelu. Klíč _ulozeno říká, která to je."""
    ulozeny = projekt.nacti_json(soubor_stylu(reel), None)
    if ulozeny:
        s = dict(VYCHOZI)
        s.update({k: v for k, v in ulozeny.items() if k in KLICE and v not in (None, "")})
        s["_ulozeno"] = True
        s["_zdroj"] = "uložená paleta"
        return s
    s = styl_z_reelu(reel)
    s["_ulozeno"] = False
    return s


def oprav_styl(zmeny):
    """Zkontroluje změny palety. Vrátí (platné změny, chyby česky)."""
    platne, chyby = {}, []
    for k, v in zmeny.items():
        if v is None:
            continue
        if k in ("pozadi", "text", "zvyrazneni"):
            h = v.strip()
            h = h if h.startswith("#") else "#" + h
            try:
                styl.hex_na_rgb(h)
                platne[k] = h.upper()
            except Exception:  # noqa: BLE001
                chyby.append("barva „%s“ není kód barvy (třeba #D48BA0)." % v)
        elif k in ("pismo_nadpis", "pismo_text"):
            najdi = {j.lower(): j for j in titulky.PISMA_NA_VYBER}
            if v.strip().lower() in najdi:
                platne[k] = najdi[v.strip().lower()]
            else:
                chyby.append("písmo „%s“ studio nemá (má: %s)." % (v, ", ".join(titulky.PISMA_NA_VYBER)))
        elif k == "pomer":
            if v in POMERY:
                platne[k] = v
            else:
                chyby.append("formát „%s“ neznám (3:4 nebo 4:5)." % v)
        elif k == "handle":
            platne[k] = v.strip()
        elif k == "vzhled":
            from . import karusel_vzhledy
            klic = karusel_vzhledy.najdi(v)
            if klic:
                platne[k] = klic
            else:
                chyby.append("vzhled „%s“ neznám (je: %s)." % (v, ", ".join(karusel_vzhledy.nazvy())))
    return platne, chyby


def uloz_styl(reel, zmeny):
    """Uloží paletu karuselu do NASTAVENI/karusel-styl.json (výchozí = současná paleta + změny). Neznámé klíče nechá být."""
    cesta = soubor_stylu(reel)
    stary = projekt.nacti_json(cesta, {}) or {}
    zaklad = {k: v for k, v in nacti_styl(reel).items() if k in KLICE}
    novy = dict(stary)
    novy.update(zaklad)
    novy.update(zmeny)
    novy["kdy"] = datetime.now().isoformat(timespec="seconds")
    projekt.uloz_json(cesta, novy)
    return cesta


# ------------------------------------------------------------------ písmo a text
@lru_cache(maxsize=64)
def _font(jmeno, druh, velikost):
    d = titulky.PISMA_NA_VYBER.get(jmeno) or titulky.PISMA_NA_VYBER[VYCHOZI["pismo_text"]]
    soubor, var = d[druh]
    return titulky.pismo(soubor, int(velikost), var)


def _useky(radek):
    """Řádek nadpisu na slova (text, druh, nalepeno): druh n obyčejné, z zvýrazněné [[…]], t tiché ((…)).
    nalepeno = bez mezery za předchozím slovem (tečka nebo uvozovka hned za zvýrazněním)."""
    znaky, i = [], 0
    while i < len(radek):
        for zac, kon, druh in (("[[", "]]", "z"), ("((", "))", "t")):
            if radek.startswith(zac, i):
                j = radek.find(kon, i + 2)
                if j > 0:
                    znaky += [(c, druh) for c in radek[i + 2:j]]
                    i = j + 2
                    break
        else:
            znaky.append((radek[i], "n"))
            i += 1
    out, cur, druh, lep, mezera = [], "", None, False, True
    for c, d in znaky:
        if c.isspace():
            if cur:
                out.append((cur, druh, lep))
                cur = ""
            mezera = True
            continue
        if cur and d != druh:
            out.append((cur, druh, lep))
            cur, mezera = "", False
        if not cur:
            druh, lep = d, (not mezera) and bool(out)
        cur += c
        mezera = False
    if cur:
        out.append((cur, druh, lep))
    return out


def _fo(font, w):
    """Písmo slova: jedno pro všechna, nebo funkce podle slova (tichá slova menším písmem)."""
    return font(w) if callable(font) else font


def _pozice(r, font):
    """x každého slova řádku od 0 a celková šířka (mezera jen tam, kde slovo není nalepené)."""
    xs, x = [], 0.0
    for k, w in enumerate(r):
        if k and not w[2]:
            x += _fo(font, w).getlength(" ")
        elif k and r[k - 1][1] == "z" and w[1] != "z":     # tečka hned za zvýrazněním: kousek za barevný proužek
            x += _fo(font, r[k - 1]).size * 0.18
        xs.append(x)
        x += _fo(font, w).getlength(w[0])
    return xs, x


def _zalom(slova, font, max_sirka, vyvazit=True):
    """Slova do řádků do šířky (nalepené slovo se nikdy neodtrhne). Vrátí (řádky, nejširší slovo se vejde)."""
    radky, rad, vejde = [], [], True
    for w in slova:
        if _fo(font, w).getlength(w[0]) > max_sirka:
            vejde = False
        if rad and _pozice(rad + [w], font)[1] > max_sirka:
            if not w[2]:
                radky.append(rad)
                rad = [(w[0], w[1], False)]
            elif len(rad) > 1:                     # nalepené slovo jde na nový řádek i se slovem před ním
                pred = rad.pop()
                radky.append(rad)
                rad = [(pred[0], pred[1], False), w]
            else:
                rad.append(w)
        else:
            rad.append(w)
    if rad:
        radky.append(rad)
    for k in range(len(radky) - 1):                # česká typografie: jednopísmenné slovo (a, i, k, s, v, z, o, u)
        r = radky[k]                               # nezůstane na konci řádku, jde s dalším slovem
        if len(r) > 1 and len(r[-1][0]) == 1 and r[-1][0].lower() in "aikosuvz" and not r[-1][2]:
            w = r.pop()
            radky[k + 1] = [(w[0], w[1], False)] + [(x[0], x[1], x[2]) if i else (x[0], x[1], False)
                                                   for i, x in enumerate(radky[k + 1])]
    if vyvazit and len(radky) > 1:              # stejně řádků, ale vyrovnaných (žádné osamělé slovo na konci)
        sirka = max_sirka
        while sirka > max_sirka * 0.55:
            zkus = _zalom(slova, font, sirka * 0.95, vyvazit=False)[0]
            if len(zkus) != len(radky):
                break
            radky, sirka = zkus, sirka * 0.95
    return radky, vejde


class _Blok:
    """Svislý sloupec řádků (nadpis, štítek, text pod, krabička k uložení). Měří se před kreslením."""

    def __init__(self):
        self.casti = []          # (výška, kreslicí funkce(draw, y, sirka))

    def pridej(self, vyska, kresli):
        self.casti.append((vyska, kresli))

    def vyska(self):
        return sum(v for v, _ in self.casti)


def _nadpis(blok, text, font_n, font_t, s, barvy, max_sirka, sirka_slidu, vejde):
    """Nadpis: řádky z \n, zalomené do šířky. Tichá slova ((…)) menším tlumeným písmem na stejné účaří."""
    def font(w):
        return font_t if w[1] == "t" else font_n
    radky_out = []
    for radek in (text or "").split("\n"):
        us = _useky(radek)
        if not us:
            continue
        rr, ok = _zalom(us, font, max_sirka)
        if len(rr) > 1 and len({w[1] == "t" for w in us}) > 1:
            # nevejde se na jeden řádek: zalomit nejdřív tam, kde se střídá tiché a silné písmo
            rr, behy = [], []
            for w in us:
                if behy and (behy[-1][-1][1] == "t") == (w[1] == "t"):
                    behy[-1].append(w)
                else:
                    behy.append([(w[0], w[1], False)])
            for beh in behy:
                r2, ok2 = _zalom(beh, font, max_sirka)
                rr += r2
                ok = ok and ok2
        vejde[0] = vejde[0] and ok
        radky_out += rr
    for r in radky_out:
        ticho = all(w[1] == "t" for w in r)
        vel = (font_t if ticho else font_n).size

        def kresli(d, y, r=r, vel=vel):
            xs, sirka = _pozice(r, font)
            x = (sirka_slidu - sirka) / 2
            zakl = y + vel * 0.92
            i = 0
            while i < len(r):                          # proužek za souvislou řadou zvýrazněných slov
                if r[i][1] == "z":
                    j = i
                    while j + 1 < len(r) and r[j + 1][1] == "z":
                        j += 1
                    p = vel * 0.12
                    d.rounded_rectangle((x + xs[i] - p, zakl - vel * 0.80, x + xs[j] + font(r[j]).getlength(r[j][0]) + p,
                                         zakl + vel * 0.17), radius=vel * 0.14, fill=barvy["zvyrazneni"])
                    i = j + 1
                else:
                    i += 1
            for w, xx in zip(r, xs):
                barva = barvy["text_na_zv"] if w[1] == "z" else (barvy["tlumeny"] if w[1] == "t" else barvy["text"])
                d.text((x + xx, zakl), w[0], font=font(w), fill=barva, anchor="ls")
        blok.pridej(round(vel * (1.2 if ticho else 1.1)), kresli)


def _odstavec(blok, text, font, barva, max_sirka, sirka_slidu, vejde, zvyraznit=None, barvy=None, radek=1.32):
    slova = [(w, "z" if zvyraznit and w.strip(".,!?:;„“\"").upper() == zvyraznit.upper() else "n", False)
             for w in text.split()]
    rr, ok = _zalom(slova, font, max_sirka)
    vejde[0] = vejde[0] and ok
    vel = font.size
    for r in rr:
        def kresli(d, y, r=r):
            xs, sirka = _pozice(r, font)
            x0 = (sirka_slidu - sirka) / 2
            zakl = y + vel * 1.0
            for (w, druh, _), xx in zip(r, xs):
                x = x0 + xx
                if druh == "z" and barvy:
                    p = vel * 0.18
                    d.rounded_rectangle((x - p, zakl - vel * 0.86, x + font.getlength(w) + p, zakl + vel * 0.24),
                                        radius=vel * 0.2, fill=barvy["zvyrazneni"])
                    d.text((x, zakl), w, font=font, fill=barvy["text_na_zv"], anchor="ls")
                else:
                    d.text((x, zakl), w, font=font, fill=barva, anchor="ls")
        blok.pridej(round(vel * radek), kresli)


def _mezera(blok, px):
    blok.pridej(px, lambda d, y: None)


def tlumena(text, pozadi, t=0.38, aspon=3.0):
    """Tlumená barva textu, ale pořád čitelná (kontrast aspoň `aspon`)."""
    while t > 0.05 and kontrast(_mix(text, pozadi, t), pozadi) < aspon:
        t -= 0.05
    return _mix(text, pozadi, max(0.0, t))


def _barvy(s):
    pozadi, text, zv = _rgb(s["pozadi"]), _rgb(s["text"]), _rgb(s["zvyrazneni"])
    na_zv = text if kontrast(text, zv) >= kontrast(pozadi, zv) else pozadi
    return {"pozadi": pozadi, "text": text, "zvyrazneni": zv, "text_na_zv": na_zv, "tlumeny": tlumena(text, pozadi),
            "pod": _mix(text, pozadi, 0.18), "krabicka": _mix(pozadi, text, 0.06), "linka": _mix(pozadi, text, 0.16)}


def rozvrhni(slide, s, sirka, vyska, klicove_slovo=None, ma_obraz=False):
    """Změří a připraví text slidu. Vrátí dict: blok (kreslení), vyska bloku, horni (y začátku textu),
    upozorneni. Text dole a na střed; nadpis se zmenšuje do čitelné hranice."""
    barvy = _barvy(s)
    role = slide.get("role", "bod")
    druh = "hook" if role == "hook" else ("vyrok" if role == "vyrok" else "jine")
    max_s = (sirka - 2 * BOK) * N
    misto = (vyska - DOLE - NAHORE) * N * (0.55 if ma_obraz else 1.0)
    vel = NADPIS[druh] + (NADPIS_JEN_TEXT if not ma_obraz and druh != "hook" else 0)
    upo = []
    while True:
        vejde = [True]
        b = _Blok()
        if slide.get("stitek"):
            fs = _font(s["pismo_text"], "nadpis", 26 * N)
            t = slide["stitek"].upper()
            sir = fs.getlength(t) + 2 * 22 * N

            def pilulka(d, y, t=t, fs=fs, sir=sir):
                x0 = (sirka * N - sir) / 2
                d.rounded_rectangle((x0, y, x0 + sir, y + 52 * N), radius=26 * N, fill=barvy["zvyrazneni"])
                d.text((sirka * N / 2, y + 26 * N), t, font=fs, fill=barvy["text_na_zv"], anchor="mm")
            b.pridej(52 * N, pilulka)
            _mezera(b, 30 * N)
        if slide.get("cislo"):
            fc = _font(s["pismo_nadpis"], "nadpis", round(CISLO * vel / NADPIS[druh]) * N)

            def cislo(d, y, t=str(slide["cislo"]), fc=fc):
                v = fc.size
                w = fc.getlength(t)
                x0 = (sirka * N - w) / 2
                zakl = y + v * 0.9
                d.rectangle((x0 - v * 0.06, zakl - v * 0.30, x0 + w + v * 0.06, zakl + v * 0.04), fill=barvy["zvyrazneni"])
                d.text((x0, zakl), t, font=fc, fill=barvy["text"], anchor="ls")
            b.pridej(round(fc.size * 1.05), cislo)
            if fc.getlength(str(slide["cislo"])) > max_s:
                vejde[0] = False
        fn = _font(s["pismo_nadpis"], "nadpis", vel * N)
        ft = _font(s["pismo_nadpis"], "titulky", max(34, round(vel * 0.52)) * N)
        _nadpis(b, slide.get("nadpis", ""), fn, ft, s, barvy, max_s, sirka * N, vejde)
        if slide.get("pod"):
            _mezera(b, 34 * N)
            vp = max(POD_MIN, round(POD * min(1.08, vel / NADPIS[druh] + 0.15)))
            fp = _font(s["pismo_text"], "titulky", vp * N)
            zv = klicove_slovo if role == "vyzva" else None
            _odstavec(b, slide["pod"], fp, barvy["pod"], max_s, sirka * N, vejde, zvyraznit=zv, barvy=barvy)
        ku = slide.get("k_ulozeni")
        if isinstance(ku, dict) and ku.get("text"):
            _mezera(b, 44 * N)
            fl = _font(s["pismo_text"], "nadpis", 22 * N)
            fk = _font(s["pismo_text"], "titulky", 32 * N)
            pad = 34 * N
            rr, ok = _zalom([(w, "n", False) for w in ku["text"].split()], fk, max_s - 2 * pad)
            vejde[0] = vejde[0] and ok
            vys = pad * 2 + 40 * N + round(len(rr) * fk.size * 1.34)

            def krabicka(d, y, rr=rr, fk=fk, fl=fl, pad=pad, vys=vys, stitek=(ku.get("stitek") or "Ulož si").upper()):
                x0, x1 = BOK * N, sirka * N - BOK * N
                d.rounded_rectangle((x0, y, x1, y + vys), radius=28 * N, fill=barvy["krabicka"], outline=barvy["linka"],
                                    width=2 * N)
                d.text((x0 + pad, y + pad), stitek, font=fl, fill=barvy["tlumeny"], anchor="lt")
                yy = y + pad + 40 * N
                for r in rr:
                    d.text((x0 + pad, yy + fk.size), " ".join(w[0] for w in r), font=fk, fill=barvy["text"], anchor="ls")
                    yy += round(fk.size * 1.34)
            b.pridej(vys, krabicka)
        if (b.vyska() <= misto and vejde[0]) or vel <= MIN_NADPIS[druh]:
            break
        vel = max(MIN_NADPIS[druh], round(vel * 0.93))
    if b.vyska() > misto or not vejde[0]:
        upo.append("moc textu, rozděl ho na dva slidy nebo zkrať")
    vys = b.vyska()
    if ma_obraz or role == "hook":
        horni = vyska * N - DOLE * N - vys
    else:                                   # jen text: střed bloku kousek pod polovinou, nikdy pod spodní okraj
        horni = min(vyska * N - DOLE * N - vys, round(vyska * N * 0.56 - vys / 2))
    horni = max(NAHORE * N, horni)
    return {"blok": b, "vyska": vys, "horni": horni, "upozorneni": upo, "velikost": vel, "barvy": barvy}


# ------------------------------------------------------------------ obrázky na slidu
def _najdi_fotku(reel, jmeno):
    if not jmeno:
        return None
    p = Path(str(jmeno)).expanduser()
    if p.is_absolute():
        return p if p.is_file() else None
    c = projekt.slozky(Path(reel).expanduser())["pracovni"] / "karusel" / "fotky" / str(jmeno)
    return c if c.is_file() else None


def _orez(cesta, sirka, vyska, pas_textu):
    """Fotka oříznutá na slide tak, aby tvář nebyla v pásu textu (modul obrázků, jinak střed s posunem nahoru)."""
    try:
        from . import karusel_obrazky
        um = karusel_obrazky.umisti(str(cesta), sirka, vyska, pas_textu)
        return karusel_obrazky.vyrizni(str(cesta), um, sirka, vyska).convert("RGB"), list(um.get("upozorneni") or [])
    except ImportError:
        pass
    im = ImageOps.exif_transpose(Image.open(cesta)).convert("RGB")
    return ImageOps.fit(im, (sirka, vyska), Image.LANCZOS, centering=(0.5, 0.3)), []


def foto_na_slide(cesta, sirka, vyska, y_od, y_do):
    """Fotka nebo snímek na slide. Když se tvář vejde nad text, přes celý slide („plna“, s přechodem do pozadí).
    Když ne (mluvící video zblízka), do zaobleného okna nad textem s tváří uprostřed („okno“), bez varování.
    Vrátí (druh, obrázek, box okna nebo None, upozornění)."""
    try:
        from . import karusel_obrazky as ko
    except ImportError:
        img, upo = _orez(cesta, sirka, vyska, (y_od, vyska))
        return "plna", img, None, upo
    um = ko.umisti(str(cesta), sirka, vyska, (y_od, vyska))
    upo = list(um.get("upozorneni") or [])
    if not um.get("obliceje_v_pasu") and not um.get("nouzove"):
        return "plna", ko.vyrizni(str(cesta), um, sirka, vyska).convert("RGB"), None, upo
    x, y = BOK, max(70, NAHORE - 60)
    w, h = sirka - 2 * BOK, max(240, y_do - 30 - y)
    um2 = ko.umisti(str(cesta), w, h, (h, h))
    img = ko.vyrizni(str(cesta), um2, w, h).convert("RGB")
    upo = [u for u in dict.fromkeys(um2.get("upozorneni") or []) if "obličej" not in u]
    return "okno", img, (x, y, w, h), upo


def vloz_okno(platno, img, box, polomer=36):
    """Obrázek do zaobleného okna na plátně (plátno ve dvojnásobné velikosti, box v px slidu)."""
    x, y, w, h = box
    o = img.resize((w * N, h * N), Image.LANCZOS)
    m = Image.new("L", o.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, o.width - 1, o.height - 1), radius=polomer * N, fill=255)
    platno.paste(o, (x * N, y * N), m)


def _prechod(img, barva, y_od, y_do):
    """Plynulý přechod fotky do barvy pozadí pod textem (y_od průhledně, od y_do plná barva)."""
    w, h = img.size
    maska = Image.new("L", (1, h), 0)
    for y in range(h):
        if y >= y_do:
            a = 255
        elif y <= y_od:
            a = 0
        else:
            t = (y - y_od) / max(1, y_do - y_od)
            a = round(255 * t * t * (3 - 2 * t))
        maska.putpixel((0, y), a)
    img.paste(Image.new("RGB", (w, h), barva), (0, 0), maska.resize((w, h)))


# ------------------------------------------------------------------ jeden slide
NOVE_BLOKY = ("seznam", "srovnani", "obrazek_soubor", "citat")


def nakresli_slide(slide, s, cislo, celkem, reel=None, klicove_slovo=None, okno_videa=False):
    """Nakreslí jeden slide. Vrátí (Image RGB v cílové velikosti, upozornění, info o místě pro video).
    Jiný vzhled než editorial (nebo slide se seznamem, srovnáním, citátem či screenshotem) kreslí karusel_vzhledy."""
    vz = s.get("vzhled") or "editorial"
    if vz != "editorial" or any(slide.get(k) for k in NOVE_BLOKY):
        from . import karusel_vzhledy as kv
        V = kv.VZHLEDY.get(vz) if vz != "editorial" else None
        if V is None or vz == "editorial":
            V = kv.editorial_jako_vzhled(s)
        return kv.nakresli_slide(slide, s, V, cislo, celkem, reel, klicove_slovo, okno_videa, seed=s.get("_seed", 0))
    sirka, vyska = POMERY.get(s.get("pomer"), POMERY["4:5"])
    foto = _najdi_fotku(reel, slide.get("foto")) if reel else None
    ma_obraz = bool(foto) or okno_videa
    r = rozvrhni(slide, s, sirka, vyska, klicove_slovo, ma_obraz)
    barvy = r["barvy"]
    upo = list(r["upozorneni"])
    platno = Image.new("RGB", (sirka * N, vyska * N), barvy["pozadi"])
    info = {}
    foto_v_okne = False
    horni = r["horni"] // N
    if foto:
        y_od = max(0, horni - round(vyska * 0.20))
        y_do = max(y_od + 1, horni - 24)
        druh, obr, box, u = foto_na_slide(foto, sirka, vyska, y_od, y_do)
        if druh == "plna":
            _prechod(obr, barvy["pozadi"], y_od, y_do)
            platno = obr.resize((sirka * N, vyska * N), Image.LANCZOS)
        else:
            vloz_okno(platno, obr, box)
            foto = None                                 # podpis a barvy jako u slidu bez fotky přes celý slide
            foto_v_okne = True
        upo += u
    elif okno_videa:
        vy = max(NAHORE - 40, 100)
        vys_o = horni - 56 - vy
        sir_o = min(sirka - 2 * BOK, round(vys_o * 0.8))
        info["okno"] = ((sirka - sir_o) // 2, vy, sir_o, vys_o)
        info["telefon"] = {"stred": (sirka // 2, vy + vys_o // 2), "sirka": round(min(sir_o, vys_o / 2.06) * 0.92)}
        x, y, w, h = info["okno"]
        if okno_videa != "telefon":            # podklad okna pro úryvek (telefon si kreslí tělo sám)
            ImageDraw.Draw(platno).rounded_rectangle((x * N, y * N, (x + w) * N, (y + h) * N), radius=36 * N,
                                                     fill=barvy["krabicka"])
    d = ImageDraw.Draw(platno)
    y = r["horni"]
    for v, kresli in r["blok"].casti:
        kresli(d, y)
        y += v
    if s.get("handle"):
        fh = _font(s["pismo_text"], "titulky", 30 * N)
        barva = (255, 255, 255) if foto and slide.get("role") == "hook" else barvy["tlumeny"]
        d.text((sirka * N / 2, 64 * N), s["handle"], font=fh, fill=barva, anchor="mm")
    img = platno.resize((sirka, vyska), Image.LANCZOS)
    if slide.get("foto") and not foto and not foto_v_okne:
        upo.append("fotku „%s“ jsem nenašla, slide je jen s textem" % slide["foto"])
    return img, upo, info


def zkontroluj_obrazek(cesta, sirka, vyska):
    """Soubor existuje, má správnou velikost a není prázdný ani černý. Vrátí text chyby nebo None."""
    p = Path(cesta)
    if not p.exists() or p.stat().st_size < 1000:
        return "soubor chybí"
    with Image.open(p) as im:
        if im.size != (sirka, vyska):
            return "má velikost %dx%d místo %dx%d" % (im.size + (sirka, vyska))
        st = ImageStat.Stat(im.convert("L"))
        if st.stddev[0] < 2.0:
            return "je prázdný"
    return None


def prehled(cesty, vystup, sirka, vyska, sloupcu=4):
    """Mřížka všech slidů v jednom obrázku."""
    w, h, m = 270, round(270 * vyska / sirka), 16
    rad = (len(cesty) + sloupcu - 1) // sloupcu
    plocha = Image.new("RGB", (sloupcu * (w + m) + m, rad * (h + m) + m), (236, 233, 228))
    for i, c in enumerate(cesty):
        with Image.open(c) as im:
            plocha.paste(im.convert("RGB").resize((w, h), Image.LANCZOS), (m + (i % sloupcu) * (w + m), m + (i // sloupcu) * (h + m)))
    plocha.save(vystup, quality=90)


def _pred_zverejnenim(reel, klicove_slovo, pocet, ma_video, pomer="4:5"):
    try:
        from . import karusel_pamet
        nast = Path(reel).expanduser().parent / "NASTAVENI"
        return karusel_pamet.pred_zverejnenim(klicove_slovo, karusel_pamet.nacti(nast), pocet, ma_video, pomer=pomer)
    except (ImportError, ValueError):      # poškozená paměť klíčových slov kreslení nezastaví
        pass
    r = ["Před zveřejněním", "",
         "1. Nahraj slidy v tomhle pořadí: slide-01 až slide-%02d (soubory jsou seřazené)." % pocet,
         "2. Při nahrávání nech tvar „Originál“, ať Instagram nic neořízne.",
         "3. Popisek je v souboru popisek.txt."]
    if klicove_slovo:
        r.append("4. Klíčové slovo je %s. Zkontroluj, že na něj máš nastavenou automatickou zprávu (třeba v ManyChatu)."
                 % klicove_slovo)
    return "\n".join(r) + "\n"


# ------------------------------------------------------------------ celý karusel
def nakresli(reel, scenar, s=None, slidy=None, kresli_video=None):
    """Nakreslí karusel do nové složky VYSTUP/karusel-<n>/. slidy = čísla slidů k překreslení (ostatní z minulé verze).
    kresli_video(slide, obraz_pozadi, info, vystup_mp4) -> (ok, text) pro video slidy (etapa 5).
    Vrátí dict: slozka, soubory, upozorneni (seznam (číslo slidu, text)), chyby."""
    r = Path(reel).expanduser()
    s = dict(s or nacti_styl(r))
    if scenar.get("vzhled"):
        s["vzhled"] = scenar["vzhled"]
    hook = next((x.get("nadpis", "") for x in scenar.get("slidy") or [] if x.get("role") == "hook"), "")
    s["_seed"] = sum(ord(c) * (i + 1) for i, c in enumerate(hook)) % 100000
    sirka, vyska = POMERY.get(s.get("pomer"), POMERY["4:5"])
    vystup = projekt.slozky(r)["vystup"]
    vystup.mkdir(parents=True, exist_ok=True)
    n = projekt.dalsi_cislo(vystup, "karusel", "")
    minula = vystup / ("karusel-%d" % (n - 1)) if n > 1 else None
    cil = vystup / ("karusel-%d" % n)
    cil.mkdir()
    sl = scenar.get("slidy") or []
    slovo = scenar.get("klicove_slovo")
    upo, chyby, zaznamy = [], [], []
    stary = projekt.nacti_json(minula / "karusel.json", {}) if minula and slidy else {}
    stare = {z["cislo"]: z for z in (stary or {}).get("slidy", [])}
    for i, slide in enumerate(sl, 1):
        zaklad = "slide-%02d" % i
        if slidy and i not in slidy and i in stare and (minula / stare[i]["soubor"]).exists():
            z = dict(stare[i])
            for k in ("soubor", "plakat"):
                if z.get(k):
                    shutil.copy2(minula / z[k], cil / z[k])
            zaznamy.append(z)
            continue
        video = slide.get("video") if isinstance(slide.get("video"), dict) else None
        img, u, info = nakresli_slide(slide, s, i, len(sl), r, slovo,
                                      okno_videa=(video.get("druh") or "uryvek") if video else False)
        upo += [(i, t) for t in u]
        jpg = cil / (zaklad + ".jpg")
        img.save(jpg, quality=95, subsampling=0)
        chyba = zkontroluj_obrazek(jpg, sirka, vyska)
        if chyba:                                   # jedno překreslení, pak červeně
            img.save(jpg, quality=95, subsampling=0)
            chyba = zkontroluj_obrazek(jpg, sirka, vyska)
        if chyba:
            chyby.append("slide %d %s" % (i, chyba))
            continue
        z = {"cislo": i, "soubor": jpg.name, "plakat": None, "druh": "obrazek"}
        if video and kresli_video:
            mp4 = cil / (zaklad + ".mp4")
            ok, text = kresli_video(slide, jpg, info, mp4)
            if ok:
                z = {"cislo": i, "soubor": mp4.name, "plakat": jpg.name, "druh": "video"}
            else:
                upo.append((i, text or "video se nepovedlo, slide zůstal jako obrázek"))
        elif video:
            upo.append((i, "video se tentokrát nekreslilo, slide je obrázek"))
        zaznamy.append(z)
    obrazky = [cil / (z["plakat"] or z["soubor"]) for z in zaznamy]
    if obrazky:
        prehled(obrazky, cil / "prehled.jpg", sirka, vyska)
    (cil / "popisek.txt").write_text((scenar.get("popisek") or "").strip() + "\n", encoding="utf-8")
    ma_video = any(z["druh"] == "video" for z in zaznamy)
    (cil / "pred-zverejnenim.txt").write_text(_pred_zverejnenim(r, slovo, len(zaznamy), ma_video, s.get("pomer", "4:5")), encoding="utf-8")
    projekt.uloz_json(cil / "karusel.json", {"verze": 1, "pomer": s.get("pomer", "4:5"), "sirka": sirka, "vyska": vyska,
                                             "slidy": zaznamy, "klicove_slovo": slovo,
                                             "vzhled": s.get("vzhled") or "editorial",
                                             "styl": {k: s[k] for k in KLICE if k in s},
                                             "prekresleno": sorted(slidy) if slidy else None,
                                             "kdy": datetime.now().isoformat(timespec="seconds")})
    return {"slozka": cil, "soubory": [cil / z["soubor"] for z in zaznamy], "upozorneni": upo, "chyby": chyby}


# ------------------------------------------------------------------ kroky
def vzorek_barev(reel, s, vystup):
    """Ukázka palety: obálka s nadpisem z textu karuselu (nebo názvem reelu) a jeden obsahový slide vedle sebe."""
    scen = projekt.nacti_json(projekt.slozky(reel)["pracovni"] / "karusel" / "scenar.json", {}) or {}
    sl = scen.get("slidy") or []
    hook = next((x for x in sl if x.get("role") == "hook"), None) or {"role": "hook", "nadpis": "Tvoje barvy\n[[karuselu]]"}
    bod = next((x for x in sl if x.get("role") in ("bod", "sazky")), None) or {
        "role": "bod", "stitek": "Krok 1", "nadpis": "Takhle vypadá\n[[obsahový]] slide", "pod": "Menší text pod nadpisem."}
    a = nakresli_slide(dict(hook, foto=None), s, 1, 2)[0]
    b = nakresli_slide(dict(bod, foto=None), s, 2, 2)[0]
    w, h = a.size
    plocha = Image.new("RGB", (w * 2 + 60, h + 40), (236, 233, 228))
    plocha.paste(a, (20, 20))
    plocha.paste(b, (w + 40, 20))
    plocha = plocha.resize((plocha.width // 2, plocha.height // 2), Image.LANCZOS)
    vystup.parent.mkdir(parents=True, exist_ok=True)
    plocha.save(vystup, quality=90)
    return vystup


def _popis_palety(s):
    return ("vzhled %s, pozadí %s, text %s, zvýraznění %s, nadpisy %s, text %s, formát %s%s"
            % (s.get("vzhled") or "editorial", s["pozadi"], s["text"], s["zvyrazneni"], s["pismo_nadpis"], s["pismo_text"],
               s.get("pomer", "4:5"), ", podpis %s" % s["handle"] if s.get("handle") else ""))


def krok_barvy(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, barvy")
    if not r.is_dir():
        k.cervena("složka reelu %s neexistuje." % r, "pošli cestu ke složce reelu.")
        return k.kod()
    zmeny = {"pozadi": a.pozadi, "text": a.text, "zvyrazneni": a.zvyrazneni, "pismo_nadpis": a.pismo_nadpis,
             "pismo_text": a.pismo_text, "handle": a.handle, "pomer": a.pomer, "vzhled": getattr(a, "vzhled", None)}
    platne, chyby = oprav_styl(zmeny)
    if chyby:
        k.cervena(" ".join(chyby), "oprav hodnotu a spusť znovu.")
        return k.kod()
    s = nacti_styl(r)
    s.update(platne)
    if platne and not a.uloz:
        s["_zdroj"] = "návrh se změnami, zatím neuložený"
    if kontrast(s["text"], s["pozadi"]) < 4.5:
        k.info("text a pozadí jsou si barvou blízko, na telefonu se to bude špatně číst (kontrast %.1f, chce to aspoň 4,5)."
               % kontrast(s["text"], s["pozadi"]))
    cesta = uloz_styl(r, platne) if a.uloz else None
    vzorek = vzorek_barev(r, s, projekt.slozky(r)["pracovni"] / "karusel" / "barvy-vzorek.jpg")
    otevreno = (not a.neotvirat) and otevri(vzorek)
    ukazka = "vzorek je otevřený" if otevreno else "vzorek je v PRACOVNI/karusel/%s" % vzorek.name
    print("Paleta karuselu (%s): %s" % (s.get("_zdroj", ""), _popis_palety(s)))
    if cesta:
        k.zelena("paleta uložená, platí pro všechny další karusely.", dalsi="pokračuj dalším krokem dovednosti (vzhled).")
    elif platne:
        k.zelena("%s, změny zatím NEJSOU uložené." % ukazka,
                 dalsi="když se jí líbí, spusť totéž s --uloz a pokračuj dalším krokem dovednosti (vzhled).")
    elif s.get("_ulozeno"):
        k.zelena(ukazka + ".", dalsi="zeptej se: „Stejné barvy jako minule?“ (ano · změnit). Ano = další krok dovednosti (vzhled).")
    else:
        k.zelena("%s (barvy z reelu)." % ukazka,
                 dalsi="zeptej se jednou otázkou: nechat tyhle barvy · změnit (napíše nebo pošle barvy) · použít jinou "
                       "paletu (screenshot, web, kódy barev). Volbu ulož: karusel barvy --uloz (+ změny).")
    return k.kod()


def otevri(cesta):
    """Otevře obrázek nebo složku u zákaznice: Windows přes Průzkumníka/výchozí prohlížeč fotek (os.startfile,
    funguje i s háčky v cestě), Mac příkazem open, jinde v prohlížeči. Vrátí True, když se to podařilo."""
    import os
    import subprocess
    cesta = Path(cesta).resolve()
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(cesta))                  # noqa: S606  (jen otevření souboru v systému)
            return True
        if sys.platform == "darwin":
            return subprocess.run(["open", str(cesta)], timeout=30).returncode == 0
        return bool(webbrowser.open(cesta.as_uri()))
    except Exception:  # noqa: BLE001
        return False


def krok_slozka(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, složka")
    vystup = projekt.slozky(r)["vystup"]
    verze = sorted((p for p in vystup.glob("karusel-*") if p.is_dir() and p.name[8:].isdigit()),
                   key=lambda p: int(p.name[8:])) if vystup.exists() else []
    if not verze:
        k.cervena("karusel ještě není nakreslený.", "nejdřív karusel nakresli.")
        return k.kod()
    cil = verze[-1]
    ok = a.neotvirat or otevri(cil)
    k.zelena("%s %s (nejnovější verze)." % ("složka" if a.neotvirat else "otevřená složka", cil.name),
             data={"slozka": str(cil)}, dalsi=None if ok else "složku jsem otevřít nemohla, řekni jí cestu: %s" % cil)
    return k.kod()


def _cisla_slidu(text):
    if not text:
        return None
    out = set()
    for cast in str(text).replace(" ", "").split(","):
        if "-" in cast:
            a, b = cast.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif cast:
            out.add(int(cast))
    return out


def video_slide(reel):
    """Kreslič video slidů pro nakresli (etapa 5, studio/karusel_video.py): úryvek hotového reelu v okně slidu, nebo
    telefon, ve kterém reel hraje. Začátek i konec na hranici vět, nejvýš 60 s. Plakát = snímek z videa."""
    from . import karusel, karusel_video as kv
    reel = Path(reel).expanduser()
    mp4 = karusel.posledni_reel(reel)
    vety = karusel.vety_reelu(reel) or []

    def kresli(slide, jpg, info, vystup):
        v = slide["video"]
        zdroj = mp4
        if v.get("soubor"):
            # Jiné video než hotový reel (třeba surový záznam „před“ nebo jiná verze reelu). Cesta celá, nebo vůči
            # složce reelu. Časy jsou v tom souboru, bez zarovnání na věty (věty platí jen pro hotový reel).
            zdroj = Path(str(v["soubor"])).expanduser()
            if not zdroj.is_absolute():
                zdroj = reel / zdroj
            if not zdroj.is_file():
                return False, "video %s se nenašlo, slide zůstal jako obrázek" % zdroj.name
            try:
                od = float(v.get("od") or 0)
                do = float(v["do"]) if v.get("do") is not None else od + 15.0
            except (TypeError, ValueError):
                return False, "čas videa nerozumím (od, do v sekundách), slide zůstal jako obrázek"
            if do <= od:
                return False, "konec videa je před začátkem, slide zůstal jako obrázek"
        elif not mp4:
            return False, "reel ještě není vyrenderovaný (VYSTUP/reel-<n>.mp4), slide zůstal jako obrázek"
        else:
            try:
                od = kv.zacatek_na_vete(vety, float(v.get("od") or 0)) if vety else float(v.get("od") or 0)
                do = float(v["do"]) if v.get("do") is not None else kv.konec_na_vete(vety, od)
            except (TypeError, ValueError):
                return False, "čas videa nerozumím (od, do v sekundách), slide zůstal jako obrázek"
        do = min(do, od + kv.NEJDELSI_VIDEO_S)
        if v.get("druh") == "telefon":
            t = info["telefon"]
            vys = kv.video_telefon(str(zdroj), od, do, str(jpg), t["stred"], t["sirka"], t.get("uhel", kv.UHEL), str(vystup),
                                   zvuk=v.get("zvuk", True))
        else:
            vys = kv.video_uryvek(str(zdroj), od, do, str(jpg), info["okno"], str(vystup), polomer=36,
                                  zvuk=v.get("zvuk", True))
        if not vys.get("ok"):
            return False, vys.get("zprava") or "video se nepovedlo, slide zůstal jako obrázek"
        kv.plakat(str(vystup), str(jpg), cas=min(1.0, (do - od) / 2))
        return True, None
    return kresli


def krok_nakresli(a, kresli_video=None):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, kreslení slidů")
    soubor = Path(a.scenar).expanduser() if a.scenar else projekt.slozky(r)["pracovni"] / "karusel" / "scenar.json"
    if not soubor.exists():
        k.cervena("text slidů ještě není.", "napiš ho a nech schválit (karusel text, karusel kontrola).")
        return k.kod()
    try:
        scenar = json.loads(soubor.read_text(encoding="utf-8"))
    except ValueError as e:
        k.cervena("text slidů nejde přečíst (%s)." % str(e)[:80], "oprav scenar.json.")
        return k.kod()
    try:
        slidy = _cisla_slidu(a.slidy)
    except ValueError:
        k.cervena("čísla slidů „%s“ nerozumím." % a.slidy, "napiš je třeba takhle: 3 nebo 2,5 nebo 2-4.")
        return k.kod()
    s = nacti_styl(r)
    if not s.get("_ulozeno"):
        k.info("barvy karuselu ještě nejsou uložené, beru barvy z reelu (karusel barvy je ukáže a uloží).")
    videa = [x for i, x in enumerate(scenar.get("slidy") or [], 1)
             if isinstance(x.get("video"), dict) and (not slidy or i in slidy)]
    if videa and kresli_video is None:
        kresli_video = video_slide(r)
        try:
            from . import karusel_video as kv
            delka = sum(min(kv.NEJDELSI_VIDEO_S, float(x["video"].get("do") or 30) - float(x["video"].get("od") or 0))
                        for x in videa)
            k.info(kv.odhad(delka, "telefon", projekt.slozky(r)["vystup"])["zprava"])
        except (ValueError, TypeError, KeyError):
            pass
    v = nakresli(r, scenar, s, slidy, kresli_video)
    for i, t in v["upozorneni"]:
        k.info("slide %d: %s" % (i, t))
    if v["chyby"]:
        k.cervena(", ".join(v["chyby"]) + ".", "spusť karusel nakresli znovu; když to nepomůže, pošli Marcele zprávu.")
        return k.kod()
    k.zelena("%d slidů v %s (%s). Tahle složka je nejnovější verze, starší karusel-<n> jsou předchozí pokusy."
             % (len(v["soubory"]), v["slozka"].name, "jen překreslené " + a.slidy if slidy else "celý karusel"),
             dalsi="otevři náhled (karusel nahled) a zeptej se, co změnit.", data={"slozka": str(v["slozka"])})
    return k.kod()
