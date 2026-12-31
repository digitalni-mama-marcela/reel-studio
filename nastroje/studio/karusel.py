"""Karusel z reelu. Spuštění: STUDIO karusel <krok> --reel <složka>

  text       věty, které zůstaly v hotovém střihu: číslo věty, čas v reelu, čas v původním videu, klíčové slovo výzvy.
             Uloží PRACOVNI/karusel/vety.json (ze kterého pozdější kroky berou snímky a úryvky videa).
  kontrola   přečte PRACOVNI/karusel/scenar.json (text slidů, který napsal Claude), zkontroluje ho a vypíše
             ho obyčejnou řečí tak, jak se ukáže zákaznici ke schválení. Upozorňuje, nic neblokuje.
  barvy      paleta karuselu (z reelu, nebo uložená), vzorek a uložení volby (studio/karusel_kresba.py)
  nakresli   slidy ve značce do nové složky VYSTUP/karusel-<n>/ (studio/karusel_kresba.py)

Nic ve střihu ani ve vzhledu reelu nemění a nezapisuje do PRACOVNI/stav.json (přehled průběhu střihu zůstává, jak byl).
Pravidla psaní: skills/karusel/pravidla-textu.md. Jen standardní knihovna.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from . import projekt, zadani
from .hlaseni import Krok

SLOZKA = "karusel"                  # PRACOVNI/karusel
NEJVIC_SLIDU = 20                   # Instagram: nejvýš 20 fotek a videí v příspěvku (etapa 0, 3. 12. 2026)
OBVYKLE_SLIDU = 10
ROLE = ("hook", "sazky", "bod", "dukaz", "vyrok", "vyzva")
NAZEV_ROLE = {"hook": "obálka", "sazky": "proč na tom záleží", "bod": None, "dukaz": "důkaz", "vyrok": None, "vyzva": "poslední"}
# hranice čitelnosti (NÁVRH 3. 12. 2026, doladit podle prvních karuselů): slide se čte asi dvě vteřiny
SLOV_NADPIS_HOOK = 10
SLOV_NADPIS = 12
SLOV_SLIDE = 35
ZNAKU_K_ULOZENI = 150
ZNAKU_POPISEK = 2200                # Instagram
HASHTAGU = 30                       # Instagram
TRI_TECKY = 3
POMLCKY = ("—", "–")
SLOVA_CISEL = {                     # čísla slovy v přepisu (cs, sk) -> číslice, ať kontrola čísel nehlásí planě
    "nula": 0, "jedna": 1, "jeden": 1, "jedno": 1, "dva": 2, "dvě": 2, "dve": 2, "tři": 3, "tri": 3, "čtyři": 4, "štyri": 4,
    "pět": 5, "päť": 5, "šest": 6, "šesť": 6, "sedm": 7, "sedem": 7, "osm": 8, "osem": 8, "devět": 9, "deväť": 9,
    "deset": 10, "desať": 10, "jedenáct": 11, "dvanáct": 12, "patnáct": 15, "dvacet": 20, "dvadsať": 20, "třicet": 30,
    "tridsať": 30, "čtyřicet": 40, "padesát": 50, "päťdesiat": 50, "sto": 100, "tisíc": 1000,
    # skloňované tvary („za jednu hodinu“, „ve dvou“, „po pěti minutách“)
    "jednu": 1, "jednou": 1, "jednoho": 1, "jedné": 1, "jednom": 1, "jednu": 1, "dvou": 2, "dvěma": 2, "třech": 3,
    "třemi": 3, "čtyřech": 4, "čtyřmi": 4, "pěti": 5, "šesti": 6, "sedmi": 7, "osmi": 8, "devíti": 9, "deseti": 10,
    "dvaceti": 20, "třiceti": 30, "padesáti": 50, "stovku": 100, "tisíce": 1000, "jednu": 1,
}


# ------------------------------------------------------------------ věty z hotového střihu
def _cas(s):
    s = max(0.0, float(s))
    return "%d:%02d" % (int(s // 60), int(s % 60))


def _zdroj(useky, t):
    """Čas t v hotovém reelu -> (číslo klipu od 0, čas v klipu). Úsek, do kterého t padne (na hraně ten pozdější)."""
    hit = None
    for u in useky:
        if u["vystup_od"] - 1e-3 <= t <= u["vystup_od"] + u["delka"] + 1e-3:
            hit = u
            if t < u["vystup_od"] + u["delka"] - 1e-3:
                break
    if hit is None:
        return None, None
    return hit["klip"], round(hit["od"] + (t - hit["vystup_od"]), 3)


def vety_reelu(reel):
    """Věty, které zůstaly ve střihu, v pořadí reelu. Každá: id, text, od a do v reelu, klip, originál, od a do v klipu.
    Zdroj pravdy je PRACOVNI/casova-osa.json (stejná osa jako MP4). None, když osa ještě není."""
    s = projekt.slozky(reel)
    osa_soubor = s["pracovni"] / "casova-osa.json"
    if not osa_soubor.exists():
        return None
    osa = json.loads(osa_soubor.read_text(encoding="utf-8"))
    klipy = projekt.nacti_json(s["pracovni"] / "klipy.json", []) or []
    vety, posledni = [], None
    for w in sorted(osa.get("slova", []), key=lambda x: x["start"]):
        if posledni is None or w["veta"] != posledni["id"]:
            posledni = {"id": w["veta"], "slova": []}
            vety.append(posledni)
        posledni["slova"].append(w)
    out = []
    for v in vety:
        sl = v["slova"]
        od, do = sl[0]["start"], sl[-1]["end"]
        k1, z_od = _zdroj(osa.get("useky", []), od)
        k2, z_do = _zdroj(osa.get("useky", []), do)
        klip = k1 if k1 is not None else k2
        orig = None
        if klip is not None and klip < len(klipy):
            orig = klipy[klip].get("original") or klipy[klip].get("pouzit")
        out.append({"id": v["id"], "text": " ".join(x["w"] for x in sl).strip(), "od": round(od, 3), "do": round(do, 3),
                    "klip": klip, "original": orig, "zdroj_od": z_od, "zdroj_do": z_do if k2 == klip else None})
    return out


def posledni_reel(reel):
    """Nejnovější hotové video reelu ve VYSTUP (reel-<n>.mp4), nebo None."""
    vystup = projekt.slozky(reel)["vystup"]
    if not vystup.is_dir():
        return None
    reely = [p for p in vystup.glob("reel-*.mp4") if re.match(r"^reel-\d+\.mp4$", p.name)]
    return max(reely, key=lambda p: int(re.findall(r"\d+", p.name)[0])) if reely else None


def krok_text(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, text z reelu")
    if not r.is_dir():
        k.cervena("složka reelu %s neexistuje." % r, "pošli cestu ke složce reelu (ta, ve které je PODKLADY-SEM).")
        return k.kod()
    vety = vety_reelu(r)
    if vety is None:
        k.cervena("reel ještě nemá hotový střih.", "nejdřív dokonči reel (aspoň krok nahled), pak udělej karusel.")
        return k.kod()
    if not vety:
        k.cervena("ve střihu nezůstala žádná věta.", "zkontroluj střih reelu v editoru přepisu.")
        return k.kod()
    jazyk = projekt.jazyk_reelu(r)
    slovo = zadani.slovo_vyzvy(vety)
    mp4 = posledni_reel(r)
    data = {"verze": 1, "reel": str(r), "jazyk": jazyk, "klicove_slovo": slovo, "video": str(mp4) if mp4 else None,
            "delka_s": round(vety[-1]["do"], 2), "vety": vety}
    cil = projekt.slozky(r)["pracovni"] / SLOZKA
    cil.mkdir(parents=True, exist_ok=True)
    projekt.uloz_json(cil / "vety.json", data)
    print("Věty z hotového střihu (číslo · čas v reelu · text):")
    for v in vety:
        print("  %-7s %s–%s  %s" % (v["id"], _cas(v["od"]), _cas(v["do"]), v["text"]))
    print("Klíčové slovo výzvy z reelu: %s" % (slovo or "žádné (reel nemá výzvu „napiš mi do komentáře…“)"))
    k.zelena("%d vět, %s, jazyk %s, uloženo do PRACOVNI/%s/vety.json." % (len(vety), _cas(vety[-1]["do"]), jazyk, SLOZKA),
             dalsi="napiš text slidů podle skills/karusel/pravidla-textu.md do PRACOVNI/%s/scenar.json a spusť karusel kontrola." % SLOZKA)
    return k.kod()


# ------------------------------------------------------------------ kontrola textu slidů
def _bez_znacek(t):
    return re.sub(r"\[\[|\]\]|\(\(|\)\)|\*\*|~~|`", "", t or "")


def _slova(t):
    return [w for w in re.split(r"\s+", _bez_znacek(t).strip()) if re.search(r"\w", w)]


def _texty_slidu(sl):
    """Všechen text slidu, který se čte (bez popisu obrázku a odkazů na věty)."""
    out = [sl.get(x) or "" for x in ("stitek", "nadpis", "pod", "cislo")]
    ku = sl.get("k_ulozeni") or {}
    if isinstance(ku, dict):
        out += [ku.get("stitek") or "", ku.get("text") or ""]
    elif isinstance(ku, str):
        out.append(ku)
    return [t for t in out if t]


def _cislo(c):
    v = float(c.replace(",", "."))
    return str(int(v)) if v.is_integer() else str(v)


def _cisla(t):
    """Čísla v textu jako řetězce („20 000“ i „20000“ -> 20000, „1,5“ -> 1.5)."""
    t = re.sub("(?<=\\d)[ \u00a0\u202f](?=\\d{3}\\b)", "", t or "")      # oddělovač tisíců
    return {_cislo(c) for c in re.findall(r"\d+(?:[.,]\d+)?", t)}


def cisla_prepisu(vety):
    """Čísla, která v reelu zazněla (číslicemi i slovy)."""
    out = set()
    for v in vety:
        out |= _cisla(v["text"])
        for w in re.findall(r"\w+", v["text"].lower()):
            if w in SLOVA_CISEL:
                out.add(str(SLOVA_CISEL[w]))
    tisice = {str(int(c) * 1000) for c in out if c.isdigit()}      # „20 tisíc“ -> 20000
    return out | tisice


def _hashtagy(t):
    return re.findall(r"(?<!\w)#\w+", t or "")


def zkontroluj(scenar, vety=None, klicove_slovo=None, vzory_hlidanych=None):
    """Vrátí (chyby, upozorneni). Chyby = text nejde použít (rozbitý tvar). Upozornění = doporučení podle pravidel."""
    chyby, upo = [], []
    slidy = scenar.get("slidy") if isinstance(scenar, dict) else None
    if not isinstance(slidy, list) or not slidy:
        return ["scenar.json nemá žádné slidy (pole „slidy“)."], []
    for i, sl in enumerate(slidy, 1):
        if not isinstance(sl, dict):
            chyby.append("slide %d není slovník." % i)
        elif sl.get("role") not in ROLE:
            chyby.append("slide %d: role musí být jedna z %s." % (i, ", ".join(ROLE)))
        elif not (sl.get("nadpis") or "").strip() and sl.get("role") != "dukaz":
            chyby.append("slide %d: chybí nadpis." % i)
        elif sl.get("role") == "dukaz" and not ((sl.get("nadpis") or "").strip() or (sl.get("cislo") or "").strip()):
            chyby.append("slide %d (důkaz): chybí číslo nebo nadpis." % i)
    if chyby:
        return chyby, upo

    n = len(slidy)
    if n > NEJVIC_SLIDU:
        upo.append("%d slidů: Instagram vezme nejvýš %d. Zkrať." % (n, NEJVIC_SLIDU))
    elif n > OBVYKLE_SLIDU:
        upo.append("%d slidů: obvykle stačí 5 až 10. Krátký karusel se dočte, dlouhý ne." % n)
    if n < 3:
        upo.append("jen %d slidy: hook, aspoň jeden bod a výzva." % n)
    if slidy[0]["role"] != "hook":
        upo.append("první slide není hook (obálka).")
    vyzvy = [i for i, s in enumerate(slidy, 1) if s["role"] == "vyzva"]
    if len(vyzvy) != 1:
        upo.append("výzva má být jen jedna, na posledním slidu (teď %d)." % len(vyzvy))
    elif vyzvy[0] != n:
        upo.append("výzva je na slidu %d, patří na poslední slide." % vyzvy[0])

    vsechny_texty, bez_stitku = [], []          # číslo ve štítku (KROK 2, Věta 1) je jen pořadí, čísla se nekontroluje
    for i, sl in enumerate(slidy, 1):
        texty = _texty_slidu(sl)
        vsechny_texty += texty
        bez_stitku += [t for t in texty if t is not sl.get("stitek")]
        nadpis = sl.get("nadpis") or ""
        mez = SLOV_NADPIS_HOOK if sl["role"] == "hook" else SLOV_NADPIS
        if len(_slova(nadpis)) > mez:
            upo.append("slide %d: nadpis má %d slov (do %d se přečte na první pohled). Zkrať ho." % (i, len(_slova(nadpis)), mez))
        ku = sl.get("k_ulozeni") or {}
        ku_text = ku.get("text", "") if isinstance(ku, dict) else str(ku)
        celkem = sum(len(_slova(t)) for t in texty) - len(_slova(ku_text))
        if celkem > SLOV_SLIDE:
            upo.append("slide %d: %d slov je moc na jeden slide (do %d). Rozděl ho, nebo škrtej." % (i, celkem, SLOV_SLIDE))
        if len(ku_text) > ZNAKU_K_ULOZENI:
            upo.append("slide %d: věc k uložení má %d znaků (do %d). Delší patří do materiálu přes klíčové slovo." % (i, len(ku_text), ZNAKU_K_ULOZENI))
        if sl["role"] == "hook" and nadpis.count("[[") > 1:
            upo.append("slide 1: víc zvýraznění v nadpisu. Nech jedno, ať vynikne.")
        if nadpis.count("[[") != nadpis.count("]]") or nadpis.count("((") != nadpis.count("))"):
            upo.append("slide %d: neuzavřená značka [[ ]] nebo (( )) v nadpisu." % i)
        if any(p in t for t in texty for p in POMLCKY):
            upo.append("slide %d: dlouhá pomlčka. Na slidech jen tečky a čárky." % i)
        if any(_hashtagy(t) for t in texty):
            upo.append("slide %d: hashtag na slidu. Hashtagy patří jen do popisku." % i)
        if vety is not None:
            znama = {v["id"] for v in vety}
            nezname = [x for x in (sl.get("zdroj_vety") or []) if x not in znama]
            if nezname:
                upo.append("slide %d: věty %s ve střihu nejsou." % (i, ", ".join(nezname)))

    nadpisy = [re.sub(r"\W+", " ", _bez_znacek(s.get("nadpis") or "").lower()).strip() for s in slidy]
    for i, a_ in enumerate(nadpisy):
        if a_ and a_ in nadpisy[:i]:
            upo.append("slide %d má stejný nadpis jako slide %d. Spoj je, nebo jeden vyhoď." % (i + 1, nadpisy.index(a_) + 1))
    tecky = sum(1 for t in vsechny_texty if t.rstrip().endswith(("...", "…")))
    if tecky > TRI_TECKY:
        upo.append("%d řádků končí třemi tečkami. Jen tam, kde to další slide splatí." % tecky)

    if vety is not None:
        znama = cisla_prepisu(vety)
        cizi = sorted({c for t in bez_stitku for c in _cisla(_bez_znacek(t))} - znama, key=lambda x: float(x))
        if cizi:
            upo.append("čísla %s v reelu nezazněla. Nic nevymýšlej: ověř je u zákaznice, nebo je vyhoď." % ", ".join(cizi))

    if vzory_hlidanych:
        from .hlidana_slova import je_hlidane
        hl = sorted({w for t in vsechny_texty + [scenar.get("popisek") or ""] for w in _slova(t) if je_hlidane(w, vzory_hlidanych)})
        if hl:
            upo.append("hlídané slovo %s: zkontroluj, jestli ho přepis nespletl." % ", ".join(hl))

    slovo = (scenar.get("klicove_slovo") or "").strip()
    if klicove_slovo and slovo and slovo.lower() != klicove_slovo.lower():
        upo.append("v reelu je klíčové slovo %s, v karuselu %s. Ať vedou ke stejné věci, nech stejné (nebo se zeptej)." % (klicove_slovo, slovo))
    slovo = slovo or klicove_slovo
    posledni = slidy[-1]
    if slovo and slidy[-1]["role"] == "vyzva" and slovo.lower() not in " ".join(_texty_slidu(posledni)).lower():
        upo.append("klíčové slovo %s není na posledním slidu." % slovo)

    popisek = (scenar.get("popisek") or "").strip()
    if not popisek:
        upo.append("chybí popisek pod příspěvek.")
    else:
        if len(popisek) > ZNAKU_POPISEK:
            upo.append("popisek má %d znaků, Instagram vezme %d." % (len(popisek), ZNAKU_POPISEK))
        if len(_hashtagy(popisek)) > HASHTAGU:
            upo.append("popisek má %d hashtagů, Instagram vezme %d." % (len(_hashtagy(popisek)), HASHTAGU))
        if any(p in popisek for p in POMLCKY):
            upo.append("v popisku je dlouhá pomlčka.")
        if slovo and slovo.lower() not in popisek.lower():
            upo.append("klíčové slovo %s není v popisku." % slovo)
        hook = {re.sub(r"\W", "", w.lower()) for w in _slova(slidy[0].get("nadpis"))} - {""}
        prvni = {re.sub(r"\W", "", w.lower()) for w in _slova(popisek.splitlines()[0])} - {""}
        if hook and prvni and len(hook & prvni) >= 0.7 * len(hook):
            upo.append("popisek začíná stejně jako hook. Má ho doplnit, ne opakovat.")
    return chyby, upo


def _citelne(t):
    """Značky pro čtení v chatu: [[slovo]] -> **slovo** (v chatu tučně = zvýrazněné), ((tiše)) -> tiše, \\n -> „ / “."""
    t = (t or "").replace("**", "").replace("~~", "").replace("`", "")
    t = t.replace("[[", "**").replace("]]", "**").replace("((", "").replace("))", "")
    return " / ".join(x.strip() for x in t.split("\n") if x.strip())


def citelna_podoba(scenar, klicove_slovo=None):
    """Text karuselu obyčejnou řečí, jak se ukáže ke schválení."""
    slidy, radky = scenar.get("slidy", []), []
    slovo = (scenar.get("klicove_slovo") or klicove_slovo or "").strip()
    for i, sl in enumerate(slidy, 1):
        role = "poslední" if i == len(slidy) else NAZEV_ROLE.get(sl.get("role"))
        radky.append("Slide %d%s" % (i, " (%s)" % role if role else ""))
        if sl.get("stitek"):
            radky.append("  Štítek: %s" % _citelne(sl["stitek"]))
        if sl.get("cislo"):
            radky.append("  Velké číslo: %s" % _citelne(sl["cislo"]))
        if sl.get("nadpis"):
            radky.append("  Velké: %s" % _citelne(sl["nadpis"]))
        if sl.get("role") == "vyzva" and slovo:
            radky.append("  Klíčové slovo: %s" % slovo)
        if sl.get("pod"):
            radky.append("  Pod tím: %s" % _citelne(sl["pod"]))
        ku = sl.get("k_ulozeni")
        if ku:
            if isinstance(ku, dict):
                radky.append("  %s: %s" % (ku.get("stitek") or "Ulož si", _citelne(ku.get("text"))))
            else:
                radky.append("  Ulož si: %s" % _citelne(str(ku)))
        sez = sl.get("seznam")
        if isinstance(sez, dict):
            znak = {"fajfky": "✓", "kroky": None, "krizky": "✗"}.get(sez.get("styl"), "•")
            for k, pol in enumerate(sez.get("polozky") or [], 1):
                radky.append("    %s %s" % (znak or "%d." % k, _citelne(str(pol))))
        sr = sl.get("srovnani")
        if isinstance(sr, dict):
            st = sr.get("stitky") or ["Dřív", "Teď"]
            radky.append("  %s: %s" % (st[0], _citelne(sr.get("pred", ""))))
            radky.append("  %s: %s" % (st[1], _citelne(sr.get("po", ""))))
        if sl.get("foto"):
            radky.append("  Fotka: %s" % sl["foto"])
        if sl.get("obrazek_soubor"):
            radky.append("  Screenshot: %s" % sl["obrazek_soubor"])
        v = sl.get("video")
        if isinstance(v, dict):
            co = "telefon, ve kterém hraje reel" if v.get("druh") == "telefon" else "kousek reelu"
            if v.get("soubor"):
                co = "kousek videa %s" % Path(str(v["soubor"])).name
            radky.append("  Video: %s (%s–%s)" % (co, _cas(float(v.get("od") or 0)),
                                                   _cas(float(v["do"])) if v.get("do") is not None else "konec věty"))
        if sl.get("obrazek") and not (sl.get("foto") or sl.get("obrazek_soubor") or v):
            radky.append("  Obrázek: %s" % sl["obrazek"])
        radky.append("")
    if scenar.get("popisek"):
        radky.append("Popisek:")
        radky += ["  " + x for x in scenar["popisek"].strip().splitlines()]
    return "\n".join(radky).rstrip()


def krok_kontrola(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, kontrola textu")
    slozka = projekt.slozky(r)["pracovni"] / SLOZKA
    soubor = Path(a.scenar).expanduser() if a.scenar else slozka / "scenar.json"
    if not soubor.exists():
        k.cervena("text slidů ještě není (%s)." % soubor.name, "napiš ho podle skills/karusel/pravidla-textu.md.")
        return k.kod()
    try:
        scenar = json.loads(soubor.read_text(encoding="utf-8"))
    except ValueError as e:
        k.cervena("scenar.json nejde přečíst (%s)." % str(e)[:80], "oprav zápis JSON a spusť kontrolu znovu.")
        return k.kod()
    data = projekt.nacti_json(slozka / "vety.json") or {}
    vety = data.get("vety")
    if vety is None:
        vety = vety_reelu(r)
    try:
        vzory = projekt.vzory_hlidanych(r, data.get("jazyk"))
    except Exception:  # noqa: BLE001  (chybějící seznam hlídaných slov kontrolu nezastaví)
        vzory = None
    chyby, upo = zkontroluj(scenar, vety, data.get("klicove_slovo"), vzory)
    if not chyby:                                     # vejde se text do slidu? (stejné měření jako kreslení)
        try:
            from . import karusel_kresba as kk, karusel_vzhledy as kvz
            s = kk.nacti_styl(r)
            if scenar.get("vzhled"):
                s["vzhled"] = scenar["vzhled"]
            sl = scenar.get("slidy") or []
            for i, x in enumerate(sl, 1):
                if isinstance(x, dict) and kvz.moc_textu(x, s, i, len(sl), scenar.get("klicove_slovo")):
                    upo.append("slide %d: moc textu na jeden slide, zkrať ho nebo rozděl na dva" % i)
        except Exception:  # noqa: BLE001  (měření nikdy nezastaví kontrolu textu)
            pass
    if chyby:
        k.cervena(" ".join(chyby), "oprav scenar.json a spusť kontrolu znovu.")
        return k.kod()
    print(citelna_podoba(scenar, data.get("klicove_slovo")))
    print()
    for u in upo:
        k.info(u)
    ukaz = "ukaž text zákaznici obyčejnou řečí, jak je vypsaný, a počkej na její ano. Nic nekresli dřív."
    k.zelena("%d slidů%s." % (len(scenar["slidy"]), ", %d upozornění" % len(upo) if upo else ", bez upozornění"),
             dalsi=("oprav, co upozornění hlásí (nebo vysvětli, proč ne), pak " + ukaz) if upo else ukaz)
    return k.kod()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["nahled"]:            # náhled v prohlížeči (studio/karusel_nahled.py)
        from . import karusel_nahled
        return karusel_nahled.main(argv[1:])
    if argv[:1] == ["fotky"]:             # fotky z telefonu (studio/karusel_obrazky.py)
        from . import karusel_obrazky
        return karusel_obrazky.main(argv)
    if argv[:1] in (["snimky"], ["snimek"]):   # snímky z videa (studio/karusel_snimky.py)
        from . import karusel_snimky
        return karusel_snimky.main(argv)
    if argv[:1] == ["pamet"]:             # klíčová slova, zprávy, odkazy (studio/karusel_pamet.py)
        from . import karusel_pamet
        return karusel_pamet.main(argv[1:])
    p = argparse.ArgumentParser(prog="STUDIO karusel", description="Karusel z reelu")
    sub = p.add_subparsers(dest="krok", required=True)
    t = sub.add_parser("text", help="věty z hotového střihu s časy a klíčovým slovem")
    t.add_argument("--reel", required=True)
    t.set_defaults(f=krok_text)
    ko = sub.add_parser("kontrola", help="zkontroluje text slidů a vypíše ho ke schválení")
    ko.add_argument("--reel", required=True)
    ko.add_argument("--scenar", help="jiný soubor s textem slidů (výchozí PRACOVNI/karusel/scenar.json)")
    ko.set_defaults(f=krok_kontrola)
    from . import karusel_kresba as kr
    b = sub.add_parser("barvy", help="paleta karuselu: z reelu nebo uložená, vzorek, uložení volby")
    b.add_argument("--reel", required=True)
    b.add_argument("--uloz", action="store_true", help="uložit paletu (se změnami) pro všechny další karusely")
    for volba in ("pozadi", "text", "zvyrazneni", "pismo-nadpis", "pismo-text", "handle", "pomer", "vzhled"):
        b.add_argument("--" + volba)
    b.add_argument("--neotvirat", action="store_true")
    b.set_defaults(f=kr.krok_barvy)
    from . import karusel_vzhledy as kvz
    vz = sub.add_parser("vzhledy", help="ukázka vzhledů karuselu v jejích barvách (obálka + obsahový slide)")
    vz.add_argument("--reel", required=True)
    vz.add_argument("--kolik", type=int, default=4)
    vz.add_argument("--vybrat", help="jen tyhle vzhledy (klíče oddělené čárkou)")
    vz.add_argument("--scenar")
    vz.add_argument("--seznam", action="store_true", help="vypsat všechny vzhledy s popisem")
    vz.add_argument("--neotvirat", action="store_true")
    vz.set_defaults(f=kvz.krok_vzhledy)
    ob = sub.add_parser("obrazky", help="screenshoty z reelu a přidání nových pro karusel")
    ob.add_argument("--reel", required=True)
    ob.add_argument("cesty", nargs="*", help="nové screenshoty (zkopírují se do PRACOVNI/karusel/obrazky)")
    ob.add_argument("--neotvirat", action="store_true", help=argparse.SUPPRESS)
    ob.set_defaults(f=kvz.krok_obrazky)
    for jm, pop in (("fotky", "fotky z telefonu do karuselu (otočí, převede HEIC, najde tvář)"),
                    ("snimky", "studio samo vybere nejlepší momenty z videa"),
                    ("snimek", "jeden moment z videa v daném čase (--cas 0:12)"),
                    ("pamet", "klíčová slova, text zprávy a odkaz"), ("nahled", "listovací náhled karuselu")):
        sub.add_parser(jm, help=pop, add_help=False)      # jen do nápovědy; spouští je vlastní moduly výš
    sl = sub.add_parser("slozka", help="otevře nejnovější složku karuselu (Finder / Průzkumník)")
    sl.add_argument("--reel", required=True)
    sl.add_argument("--neotvirat", action="store_true")
    sl.set_defaults(f=kr.krok_slozka)
    n = sub.add_parser("nakresli", help="nakreslí slidy do nové složky VYSTUP/karusel-<n>")
    n.add_argument("--reel", required=True)
    n.add_argument("--scenar", help="jiný soubor s textem slidů")
    n.add_argument("--slidy", help="jen tyhle slidy (3 nebo 2,5 nebo 2-4), ostatní z minulé verze")
    n.set_defaults(f=kr.krok_nakresli)
    a = p.parse_args(argv)
    return a.f(a)
