"""Paměť karuselů (etapa 6): klíčová slova s textem zprávy (DM) a odkazem, nástroj na zprávy (ManyChat), co lidé dostanou.

Soubor: <Reely>/NASTAVENI/karusel-pamet.json (vedle nastavení reelů; aktualizace studia na něj nesahá, D18).
Tvar:
  {"verze": 1, "dm_nastroj": "ManyChat",
   "slova": {"STUDIO": {"dm_text": "…", "odkaz": "", "freebie": "", "zmeneno": "2026-12-04T10:00:00",
                        "drive": [{"dm_text": "…", "odkaz": "…", "freebie": "…", "zmeneno": "…"}]}}}

Pravidla:
- Nic se nevymýšlí. Co zákaznice neřekla, zůstává prázdné (odkaz, cena, text zprávy) a v pred-zverejnenim.txt je mezera
  k doplnění.
- Nic se nemaže. Prázdná hodnota starou nepřepíše; změněná hodnota odejde do „drive“. Neznámé klíče zůstávají.
- Zápis bezpečně: dočasný soubor a přejmenování. Poškozený soubor se nikdy nepřepíše (krok skončí červeně).

Spuštění: STUDIO karusel pamet --reel <složka> --slovo X --dm "…" [--odkaz URL] [--freebie "…"] [--nastroj ManyChat]
          STUDIO karusel pamet --reel <složka> --ukaz
Jen standardní knihovna, Python 3.9.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from .hlaseni import Krok
from .nahrad import nahrad

SOUBOR = "karusel-pamet.json"
VERZE = 1
NEJVIC_DRIVE = 20                    # kolik starších verzí jednoho slova si pamatovat


class PametPoskozena(ValueError):
    """Soubor paměti nejde přečíst. Nepřepisuje se, aby se nic neztratilo."""


def slozka_nastaveni(reel):
    """NASTAVENI zákaznice: vedle složek reelů (<Reely>/NASTAVENI), stejně jako projekt.py."""
    return Path(reel).expanduser().parent / "NASTAVENI"


def _soubor(nastaveni):
    return Path(nastaveni) / SOUBOR


def normalizuj_slovo(slovo):
    """Klíčové slovo tak, jak se píše do komentáře: bez mezer na krajích, velkými písmeny."""
    return re.sub(r"\s+", " ", str(slovo or "")).strip().upper()


def _prazdna():
    return {"verze": VERZE, "dm_nastroj": "", "slova": {}}


def nacti(nastaveni):
    """Celá paměť. Když soubor není, prázdná paměť. Poškozený soubor vyhodí PametPoskozena (a zůstane, jak je)."""
    cesta = _soubor(nastaveni)
    if not cesta.exists():
        return _prazdna()
    try:
        data = json.loads(cesta.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise PametPoskozena("paměť karuselů (%s) nejde přečíst: %s" % (cesta, str(e)[:80]))
    if not isinstance(data, dict) or not isinstance(data.get("slova", {}), dict):
        raise PametPoskozena("paměť karuselů (%s) má neznámý tvar" % cesta)
    data.setdefault("verze", VERZE)
    data.setdefault("dm_nastroj", "")
    data.setdefault("slova", {})
    return data


def _zapis(nastaveni, data):
    cesta = _soubor(nastaveni)
    cesta.parent.mkdir(parents=True, exist_ok=True)
    tmp = cesta.with_name(cesta.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    nahrad(tmp, cesta)
    return cesta


def _cisty_text(t):
    return str(t).strip() if t is not None else ""


def zkontroluj_odkaz(odkaz):
    """Odkaz tak, jak ho zákaznice napsala (nic se nedoplňuje). Mezera uvnitř = to není odkaz (ValueError)."""
    o = _cisty_text(odkaz)
    if o and re.search(r"\s", o):
        raise ValueError("odkaz „%s“ obsahuje mezeru, to nebude odkaz" % o)
    return o


def _najdi(slova, slovo):
    """Klíč v paměti pro slovo, bez ohledu na velikost písmen (starší ručně psané klíče)."""
    n = normalizuj_slovo(slovo)
    for k in slova:
        if normalizuj_slovo(k) == n:
            return k
    return None


def uloz_slovo(nastaveni, slovo, dm_text, odkaz=None, freebie=None):
    """Zapamatuje klíčové slovo s textem zprávy, odkazem a tím, co lidé dostanou. None nebo prázdné = beze změny.
    Starší hodnoty se při změně uloží do „drive“. Vrátí záznam slova."""
    n = normalizuj_slovo(slovo)
    if not n:
        raise ValueError("chybí klíčové slovo")
    odkaz = zkontroluj_odkaz(odkaz)
    data = nacti(nastaveni)
    slova = data["slova"]
    klic = _najdi(slova, n) or n
    stary = slova.get(klic) if isinstance(slova.get(klic), dict) else {}
    novy = dict(stary)
    zmena = False
    for pole, hodnota in (("dm_text", _cisty_text(dm_text)), ("odkaz", odkaz), ("freebie", _cisty_text(freebie))):
        if hodnota and hodnota != stary.get(pole, ""):
            novy[pole] = hodnota
            zmena = True
        novy.setdefault(pole, "")
    if zmena and any(stary.get(p) for p in ("dm_text", "odkaz", "freebie")):
        drive = list(stary.get("drive", []))
        drive.append({p: stary.get(p, "") for p in ("dm_text", "odkaz", "freebie", "zmeneno")})
        novy["drive"] = drive[-NEJVIC_DRIVE:]
    if zmena or klic not in slova:
        novy["zmeneno"] = datetime.now().isoformat(timespec="seconds")
        if klic != n:                       # sjednotit klíč na velká písmena, nic neztratit
            slova.pop(klic, None)
        slova[n] = novy
        _zapis(nastaveni, data)
    return dict(novy, slovo=n)


def uloz_nastroj(nastaveni, nastroj):
    """Zapamatuje nástroj na automatické zprávy (ManyChat …). Prázdný = beze změny."""
    t = _cisty_text(nastroj)
    data = nacti(nastaveni)
    if t and t != data.get("dm_nastroj"):
        data["dm_nastroj"] = t
        _zapis(nastaveni, data)
    return data.get("dm_nastroj", "")


def pro_slovo(nastaveni, slovo):
    """Co studio ví o klíčovém slově: {slovo, dm_text, odkaz, freebie, dm_nastroj}, nebo None, když ho nezná."""
    data = nacti(nastaveni)
    klic = _najdi(data["slova"], slovo) if normalizuj_slovo(slovo) else None
    if klic is None or not isinstance(data["slova"].get(klic), dict):
        return None
    z = data["slova"][klic]
    return {"slovo": normalizuj_slovo(klic), "dm_text": z.get("dm_text", ""), "odkaz": z.get("odkaz", ""),
            "freebie": z.get("freebie", ""), "dm_nastroj": data.get("dm_nastroj", "")}


# ------------------------------------------------------------------ pred-zverejnenim.txt
MEZERA = "________"


def _slide_n(n):
    return "slide-%02d" % n


def pred_zverejnenim(klicove_slovo, pamet, pocet_slidu, ma_video, pomer="4:5"):
    """Text souboru pred-zverejnenim.txt: pořadí nahrání, tvar Originál, klíčové slovo, text zprávy (nebo mezera
    k doplnění) a co nastavit v nástroji na zprávy. pamet = výsledek nacti() (nebo None). Nic nevymýšlí."""
    pamet = pamet or _prazdna()
    slovo = normalizuj_slovo(klicove_slovo)
    zaznam = {}
    if slovo:
        klic = _najdi(pamet.get("slova", {}) or {}, slovo)
        if klic is not None and isinstance(pamet["slova"].get(klic), dict):
            zaznam = pamet["slova"][klic]
    nastroj = _cisty_text(pamet.get("dm_nastroj"))
    n = max(0, int(pocet_slidu or 0))
    r = []
    r.append("PŘED ZVEŘEJNĚNÍM KARUSELU")
    r.append("")
    r.append("1. Pořadí")
    if n:
        kolik = "1 slide" if n == 1 else ("%d slidy" % n if 2 <= n <= 4 else "%d slidů" % n)
        rozsah = _slide_n(1) if n == 1 else "%s až %s" % (_slide_n(1), _slide_n(n))
        r.append("   Karusel má %s: %s. Na Instagramu na ně klepej postupně od %s, v tomhle pořadí je Instagram"
                 % (kolik, rozsah, _slide_n(1)))
        r.append("   zveřejní.")
    else:
        r.append("   Na Instagramu klepej na slidy postupně od slide-01, v tomhle pořadí je Instagram zveřejní.")
    if ma_video:
        r.append("   Slide s videem je soubor .mp4. Obrázek se stejným číslem vedle něj je jen jeho náhled, ten nenahrávej.")
    r.append("   Soubor prehled.jpg je jen přehled všech slidů pro tebe, ten taky nenahrávej.")
    r.append("")
    r.append("2. Tvar")
    if pomer == "3:4":
        r.append("   Při nahrávání nech tvar Originál, ne čtverec ani 4:5. Slidy jsou ve tvaru 3:4 a Instagram dá všem slidům")
        r.append("   tvar prvního.")
    else:
        r.append("   Slidy jsou ve tvaru %s. Při nahrávání nech tvar Originál, ne čtverec. Instagram dá všem slidům tvar prvního."
                 % pomer)
    r.append("")
    r.append("3. Popisek")
    r.append("   Je v souboru popisek.txt. Zkopíruj ho celý do pole pro popisek (v náhledu karuselu na to je tlačítko).")
    r.append("")
    if not slovo:
        r.append("4. Klíčové slovo")
        r.append("   Tenhle karusel klíčové slovo nemá, automatickou zprávu tedy nastavovat nemusíš.")
        return "\n".join(r) + "\n"
    dm = _cisty_text(zaznam.get("dm_text"))
    odkaz = _cisty_text(zaznam.get("odkaz"))
    freebie = _cisty_text(zaznam.get("freebie"))
    r.append("4. Klíčové slovo: %s" % slovo)
    r.append("   Lidé ho napíšou do komentáře a dostanou od tebe zprávu.")
    if freebie:
        r.append("   Co dostanou: %s" % freebie)
    r.append("")
    r.append("5. Text zprávy")
    if dm:
        r += ["   " + x for x in dm.splitlines()]
    else:
        r.append("   %s  (doplň, co lidem pošleš. Napiš to Claudovi a příště si to studio pamatuje.)" % MEZERA)
    r.append("   Odkaz: %s" % (odkaz if odkaz else "%s  (doplň odkaz; studio ho nikdy nevymýšlí)" % MEZERA))
    r.append("")
    kde = nastroj or "ManyChat"
    r.append("6. Co nastavit v %s%s" % (kde, "" if nastroj else " (nebo v nástroji, kterým posíláš automatické zprávy)"))
    r.append("   - Spouštěč: komentář pod příspěvkem.")
    r.append("   - Příspěvek: tenhle karusel. Vybereš ho, až bude zveřejněný.")
    r.append("   - Klíčové slovo v komentáři: %s" % slovo)
    r.append("   - Odpověď do zpráv: text z bodu 5 s odkazem.")
    r.append("   Po zveřejnění si to vyzkoušej: napiš pod karusel z jiného účtu %s a podívej se, jestli zpráva přišla." % slovo)
    return "\n".join(r) + "\n"


# ------------------------------------------------------------------ příkaz
def _vypis(data):
    radky = ["Nástroj na zprávy: %s" % (data.get("dm_nastroj") or "zatím neznám")]
    if not data["slova"]:
        radky.append("Klíčová slova: zatím žádná.")
    for k in sorted(data["slova"]):
        z = data["slova"][k] if isinstance(data["slova"][k], dict) else {}
        radky.append("%s" % normalizuj_slovo(k))
        radky.append("  zpráva: %s" % (_cisty_text(z.get("dm_text")) or "chybí"))
        radky.append("  odkaz: %s" % (_cisty_text(z.get("odkaz")) or "chybí"))
        if z.get("freebie"):
            radky.append("  co dostanou: %s" % z["freebie"])
    return "\n".join(radky)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["pamet"]:
        argv = argv[1:]
    p = argparse.ArgumentParser(prog="STUDIO karusel pamet", description="Paměť karuselů: klíčová slova, zprávy, odkazy")
    kde = p.add_mutually_exclusive_group(required=True)
    kde.add_argument("--reel", help="složka reelu (paměť je ve složce NASTAVENI vedle ní)")
    kde.add_argument("--nastaveni", help="přímo složka NASTAVENI")
    p.add_argument("--slovo", help="klíčové slovo (do komentáře)")
    p.add_argument("--dm", help="text zprávy, kterou lidé dostanou")
    p.add_argument("--odkaz", help="odkaz ve zprávě (jen ten, který zákaznice napsala)")
    p.add_argument("--freebie", help="co za klíčové slovo dostanou (jejími slovy)")
    p.add_argument("--nastroj", help="nástroj na automatické zprávy, třeba ManyChat")
    p.add_argument("--ukaz", action="store_true", help="vypsat, co si studio pamatuje")
    a = p.parse_args(argv)
    nastaveni = Path(a.nastaveni).expanduser() if a.nastaveni else slozka_nastaveni(a.reel)
    k = Krok("Karusel, paměť")
    try:
        if a.ukaz:
            data = nacti(nastaveni)
            print(_vypis(data))
            n = len(data["slova"])
            k.zelena("%d %s v paměti." % (n, "klíčové slovo" if n == 1 else ("klíčová slova" if 2 <= n <= 4 else "klíčových slov")))
            return k.kod()
        if not (a.slovo or a.nastroj):
            k.cervena("nemám co zapsat.", "zadej --slovo s --dm (a případně --odkaz), nebo --nastroj, nebo --ukaz.")
            return k.kod()
        if a.nastroj:
            uloz_nastroj(nastaveni, a.nastroj)
        if a.slovo:
            z = uloz_slovo(nastaveni, a.slovo, a.dm, a.odkaz, a.freebie)
            chybi = [x for x, pole in (("text zprávy", "dm_text"), ("odkaz", "odkaz")) if not z.get(pole)]
            k.zelena("zapamatováno: %s%s." % (z["slovo"], (" (chybí %s, v návodu zůstane mezera)" % " a ".join(chybi)) if chybi else ""),
                     "platí pro každý další karusel s tímhle slovem.")
        else:
            k.zelena("zapamatováno: nástroj na zprávy %s." % a.nastroj.strip())
    except PametPoskozena as e:
        k.cervena("%s. Nic se nepřepsalo." % e, "soubor oprav nebo přejmenuj (nic se nemaže) a spusť krok znovu.")
    except ValueError as e:
        k.cervena("%s." % e, "zadej to znovu tak, jak to zákaznice napsala.")
    return k.kod()


if __name__ == "__main__":
    sys.exit(main())
