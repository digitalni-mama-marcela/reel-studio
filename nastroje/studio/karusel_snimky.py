"""Karusel z reelu, etapa 4: snímky z videa. Spuštění: STUDIO karusel snimky|snimek --reel <složka> (napojení dělá karusel.py)

  snimky   studio samo vybere nejlepší chvíle reelu (ostré, s tváří, mezi slovy, kdy je pusa zavřená, dobře osvětlené),
           aspoň 2 s od sebe, a uloží je v plném rozlišení. Snímky, které si zákaznice uložila sama, zůstanou a mají přednost.
  snimek   jeden snímek v daném čase reelu (0:12 nebo 12.5), ten, který si vybrala sama (vlastni: true).

Odkud: vždy z ORIGINÁLU v PODKLADY-SEM (plné rozlišení, bez titulků), ne z pracovní kopie 1080x1920 a ne z hotového reelu.
Čas v reelu -> klip a čas v klipu přes PRACOVNI/casova-osa.json (karusel._zdroj, stejná osa jako MP4). Pracovní kopie
(video-pripravene.mp4) má stejné hodiny jako originál (ffmpeg obojí počítá od začátku souboru), takže čas z osy platí
i pro originál. ffmpeg hledá snímek podle času, ne podle pořadí snímku: sedí to i u proměnné snímkovosti z telefonu.
HDR z iPhonu se převede stejně jako pracovní kopie (kontrola_videa.filtr_hdr). Otočení podle údaje v souboru dělá ffmpeg sám.

Výběr (jen kód, CLAUDE.md: snímky z videa klientek Claude nevidí):
  kandidáti = pauzy mezi slovy (z časů slov v ose, pusa zavřená) + pravidelně každou 1 s tam, kde pauza není;
  u každého se projde okolí ±0,3 s (malé šedé snímky, 15 za sekundu) a vezme se nejostřejší (ostrost v místě tváře);
  body: ostrost, tvář (poloha.py: stejná kaskáda), oči (kaskáda očí OpenCV, NEOVĚŘENO jak spolehlivě), světlo, pauza;
  vítězové aspoň 2 s od sebe (v reelu i v originálu) a teprve ti se vytáhnou v plném rozlišení.

Výsledky: PRACOVNI/karusel/fotky/snimek-<mm>m<ss>s.jpg (existující soubor se nikdy nepřepíše, nový dostane -2, -3…)
a PRACOVNI/karusel/snimky.json. Nikdy do PODKLADY-SEM: tu studio prochází i do podsložek a snímky by se dostaly do reelu.
Nezapisuje do PRACOVNI/stav.json, nic ve střihu ani ve vzhledu reelu nemění. Nic se nemaže.
"""
import argparse
import io
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from . import projekt
from .hlaseni import Krok
from .karusel import SLOZKA, _cas, _zdroj, vety_reelu
from .nahrad import nahrad

SLOZKA_FOTEK = "fotky"              # PRACOVNI/karusel/fotky (stejná složka jako fotky z telefonu v etapě 3)
SOUBOR = "snimky.json"              # PRACOVNI/karusel/snimky.json
POCET = 8
ROZESTUP_S = 2.0                    # vybrané snímky aspoň 2 s od sebe
OKOLI_S = 0.3                       # z okolí ±0,3 s se bere nejostřejší snímek
VZORKU_ZA_S = 15                    # malé snímky pro hodnocení (15 za sekundu stačí na ±0,3 s)
MALA_SIRKA = 360                    # šířka malých snímků pro hodnocení (výška podle videa)
KROK_S = 1.0                        # pravidelní kandidáti mezi pauzami
PAUZA_MIN_S = 0.15                  # kratší mezera mezi slovy není pauza (pusa se nestihne zavřít)
PAUZA_PLNA_S = 0.5                  # od téhle délky má pauza plné body
OKRAJ_USEKU_S = 0.05                # nebrat snímek přímo na střihu
KUS_S = 10.0                        # nejdelší kus videa dekódovaný najednou (paměť)
JAKOST_JPG = 95
MIN_SIRKA = 1080                    # užší originál dá měkké snímky
JAS_OD, JAS_DO, JAS_PAD = 70, 190, 50     # průměrný jas, mimo rozmezí body klesají (o JAS_PAD na nulu)
ROZPTYL_BODY = 0.15                 # o kolik bodů smí být snímek z jiné části reelu horší než nejlepší
VAHY = {"ostrost": 0.25, "ostrost_celek": 0.10, "tvar": 0.25, "jas": 0.15, "pauza": 0.15, "oci": 0.10}   # NÁVRH 4. 12. 2026
PRIPONY_JPG = (".jpg", ".jpeg")
_INFO, _KASKADY = {}, {}


class ChybaSnimku(Exception):
    """Srozumitelná chyba pro zákaznici: co se stalo (text) a co udělat (udelej)."""

    def __init__(self, text, udelej):
        super().__init__(text)
        self.text, self.udelej = text, udelej


# ------------------------------------------------------------------ čas, cesty, soubory
def precti_cas(text):
    """„0:12“, „1:02,5“, „12.5“, „12,5“ -> sekundy. Jinak ValueError."""
    t = str(text).strip().replace(",", ".")
    m = re.match(r"^(?:(\d+):)?(\d+(?:\.\d+)?)$", t)
    if not m:
        raise ValueError("čas %r neznám" % text)
    minuty, sekundy = m.group(1), float(m.group(2))
    if minuty is not None and sekundy >= 60:
        raise ValueError("čas %r neznám" % text)
    return (int(minuty) * 60 if minuty else 0) + sekundy


def jmeno_snimku(cas_reel):
    m, s = divmod(int(max(0.0, float(cas_reel))), 60)
    return "snimek-%02dm%02ds.jpg" % (m, s)


def slozka_karuselu(reel):
    return projekt.slozky(reel)["pracovni"] / SLOZKA


def slozka_fotek(reel):
    return slozka_karuselu(reel) / SLOZKA_FOTEK


def _uvnitr(cesta, slozka):
    try:
        Path(cesta).resolve().relative_to(Path(slozka).resolve())
        return True
    except ValueError:
        return False


def _osa(reel):
    soubor = projekt.slozky(reel)["pracovni"] / "casova-osa.json"
    return json.loads(soubor.read_text(encoding="utf-8")) if soubor.exists() else None


def _original(reel, klipy, osa, k):
    """Soubor, ze kterého se bere snímek klipu k: (cesta, je to pracovní kopie?). Přednost má originál v PODKLADY-SEM
    TOHOTO reelu (i když se složka reelu přesunula a klipy.json má starou cestu). (None, False), když není nic."""
    podklady = projekt.slozky(reel)["podklady"]
    zaznam = klipy[k] if k < len(klipy) else {}
    cesty = [zaznam.get("original"), zaznam.get("pouzit")]
    if k < len(osa.get("klipy") or []):
        cesty.append(osa["klipy"][k])
    for i, c in enumerate(cesty):
        if not c:
            continue
        p = Path(c)
        casti = p.parts
        if "PODKLADY-SEM" in casti:
            j = len(casti) - 1 - casti[::-1].index("PODKLADY-SEM")
            mistni = podklady.joinpath(*casti[j + 1:])
            if mistni.is_file():
                return mistni, False
        if p.is_file():
            return p, (i > 0 and not _uvnitr(p, podklady))
    return None, False


def _info(cesta):
    """Údaje o videu (rozměr po otočení, HDR) z kontrola_videa.precti, jednou na soubor."""
    from . import kontrola_videa
    try:
        st = Path(cesta).stat()
        klic = (str(cesta), st.st_size, st.st_mtime)
    except OSError:
        klic = (str(cesta), None, None)
    if klic not in _INFO:
        try:
            v = kontrola_videa.precti(cesta).get("video")
        except Exception:  # noqa: BLE001  (ffprobe soubor nepřečetl)
            v = None
        if not v:
            raise ChybaSnimku("video %s nejde přečíst." % Path(cesta).name,
                              "zkontroluj, že je video v PODKLADY-SEM celé (dostažené), a zkus to znovu.")
        _INFO[klic] = v
    return _INFO[klic]


def _barvy(v):
    """Převod HDR na běžné barvy jako u pracovní kopie (prázdný řetězec u běžného videa)."""
    from . import kontrola_videa
    if not v.get("hdr"):
        return ""
    if not kontrola_videa.umi_hdr():
        raise ChybaSnimku("video je v HDR (barvy z iPhonu) a bez převodu by snímky měly vybledlé barvy.",
                          "spusť přípravu studia (STUDIO priprava), stáhne ffmpeg, který HDR převést umí. Pak to zkus znovu.")
    return kontrola_videa.filtr_hdr(v)


def _snimek_plny(cesta, t, v):
    """Jeden snímek v plném rozlišení v čase t (s) jako obrázek Pillow RGB. Hledá se podle času (proměnná snímkovost)."""
    import subprocess

    from PIL import Image
    vf = ",".join(x for x in (_barvy(v), "format=bgr24") if x)
    posledni = ""
    for posun in (0.0, 0.05, 0.15, 0.3):            # na úplném konci klipu snímek není: o kousek dřív
        cas = max(0.0, t - posun)
        p = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", "%.3f" % cas, "-i", str(cesta), "-map", "0:v:0",
                            "-frames:v", "1", "-an", "-vf", vf, "-c:v", "bmp", "-f", "image2pipe", "-"],
                           capture_output=True)
        if p.returncode == 0 and p.stdout:
            obr = Image.open(io.BytesIO(p.stdout))
            obr.load()
            return obr.convert("RGB"), round(cas, 3)
        posledni = (p.stderr or b"").decode("utf-8", "replace").strip()[-200:]
    raise ChybaSnimku("snímek z videa %s v čase %s se nepodařilo přečíst (%s)." % (Path(cesta).name, _cas(t), posledni or "prázdné"),
                      "zkontroluj, že je video v PODKLADY-SEM celé, a zkus to znovu.")


def _zapis_novy(data, cil):
    """Zapíše bajty do nového souboru. Když soubor existuje, vezme další volné jméno (-2, -3…). Nic nepřepíše."""
    cil = Path(cil)
    cil.parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        kandidat = cil if n == 1 else cil.with_name("%s-%d%s" % (cil.stem, n, cil.suffix))
        try:
            with open(str(kandidat), "xb") as f:
                f.write(data)
            return kandidat
        except FileExistsError:
            n += 1


def _cil(reel, vystup, cas_reel):
    vystup = Path(vystup)
    cil = vystup if vystup.suffix.lower() in PRIPONY_JPG else vystup / jmeno_snimku(cas_reel)
    if _uvnitr(cil, projekt.slozky(reel)["podklady"]):
        raise ValueError("snímky nesmí do PODKLADY-SEM (studio by je vzalo do reelu): %s" % cil)
    return cil


# ------------------------------------------------------------------ jeden snímek
def vytahni(reel, cas_reel, vystup):
    """Snímek v čase cas_reel (s) hotového reelu, v plném rozlišení z originálu, uložený jako JPG (jakost 95).
    vystup = složka (jméno snimek-<mm>m<ss>s.jpg) nebo cesta k .jpg; existující soubor se nepřepíše (přibude -2…).
    Vrátí {cas_reel, original, cas_zdroj, klip, sirka, vyska, cesta, z_pracovni_kopie}. Chyby jako ChybaSnimku."""
    reel = Path(reel)
    osa = _osa(reel)
    if osa is None:
        raise ChybaSnimku("reel ještě nemá hotový střih.", "nejdřív dokonči reel (aspoň krok nahled), pak udělej karusel.")
    cas_reel = float(cas_reel)
    k, t = _zdroj(osa.get("useky", []), cas_reel)
    if k is None:
        raise ChybaSnimku("čas %s v reelu není (reel má %s)." % (_cas(cas_reel), _cas(osa.get("delka") or 0)),
                          "vyber čas mezi 0:00 a koncem reelu.")
    klipy = projekt.nacti_json(projekt.slozky(reel)["pracovni"] / "klipy.json", []) or []
    orig, z_kopie = _original(reel, klipy, osa, k)
    if orig is None:
        raise ChybaSnimku("původní video ke klipu %d už ve složce PODKLADY-SEM není." % (k + 1),
                          "vrať video do PODKLADY-SEM (stejný soubor jako při střihu), pak to zkus znovu.")
    cil = _cil(reel, vystup, cas_reel)
    obr, t_skutecny = _snimek_plny(orig, t, _info(orig))
    buf = io.BytesIO()
    obr.save(buf, "JPEG", quality=JAKOST_JPG, optimize=True)
    cesta = _zapis_novy(buf.getvalue(), cil)
    return {"cas_reel": round(cas_reel, 3), "original": str(orig), "cas_zdroj": t_skutecny, "klip": k,
            "sirka": obr.width, "vyska": obr.height, "cesta": str(cesta), "z_pracovni_kopie": bool(z_kopie)}


# ------------------------------------------------------------------ snimky.json
def nacti_snimky(reel):
    """PRACOVNI/karusel/snimky.json. Když se složka reelu přesunula, cesta k fotce se opraví na fotky/ tohohle reelu."""
    data = projekt.nacti_json(slozka_karuselu(reel) / SOUBOR, None) or {}
    data.setdefault("verze", 1)
    data.setdefault("snimky", [])
    for z in data["snimky"]:
        c = Path(z.get("cesta") or "")
        mistni = slozka_fotek(reel) / c.name
        if c.name and not c.is_file() and mistni.is_file():
            z["cesta"] = str(mistni)
    return data


def cas_v_reelu(useky, klip, cas_zdroj):
    """Opačný směr k karusel._zdroj: čas v klipu -> čas v reelu (první výskyt), None když ta chvíle ve střihu není."""
    for u in sorted(useky, key=lambda x: x["vystup_od"]):
        if u["klip"] == klip and u["od"] - 1e-3 <= cas_zdroj <= u["od"] + u["delka"] + 1e-3:
            return round(u["vystup_od"] + (cas_zdroj - u["od"]), 3)
    return None


def _uloz_snimky(reel, data):
    cil = slozka_karuselu(reel) / SOUBOR
    cil.parent.mkdir(parents=True, exist_ok=True)
    tmp = cil.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    nahrad(tmp, cil)


def serad(snimky):
    """Vlastní snímky zákaznice první (obálka úplně první, pak podle času v reelu), pak automatické podle bodů."""
    vlastni = sorted((z for z in snimky if z.get("vlastni")), key=lambda z: (not z.get("obalka"), z.get("cas_reel", 0)))
    auto = sorted((z for z in snimky if not z.get("vlastni")), key=lambda z: -(z.get("body") or 0))
    return vlastni + auto


def _veta_v_case(slova, t):
    """Id věty, která v čase t zní (nebo nejbližší)."""
    nejlepsi, vzdal = None, None
    for w in slova:
        d = 0.0 if w["start"] <= t <= w["end"] else min(abs(w["start"] - t), abs(w["end"] - t))
        if vzdal is None or d < vzdal:
            nejlepsi, vzdal = w.get("veta"), d
    return nejlepsi


def uloz_snimek(reel, cas_reel, obalka=False, vlastni=True):
    """Snímek, který si zákaznice vybrala sama (editor, tlačítko Ulož snímek, nebo chat „ulož snímek v 0:12“).
    Uloží ho do PRACOVNI/karusel/fotky a přidá do snimky.json s vlastni: true. obalka=True ho udělá obálkou
    (jiným vlastním snímkům se obálka zruší). Vrátí záznam."""
    reel = Path(reel)
    zaznam = vytahni(reel, cas_reel, slozka_fotek(reel))
    osa = _osa(reel) or {}
    zaznam.update({"vlastni": bool(vlastni), "obalka": bool(obalka), "veta": _veta_v_case(osa.get("slova", []), float(cas_reel)),
                   "kdy": datetime.now().isoformat(timespec="seconds")})
    data = nacti_snimky(reel)
    if obalka:
        for z in data["snimky"]:
            z["obalka"] = False
    data["snimky"] = serad(data["snimky"] + [zaznam])
    _uloz_snimky(reel, data)
    return zaznam


# ------------------------------------------------------------------ automatický výběr
def _useky_s_okraji(useky):
    return [(i, u["vystup_od"] + OKRAJ_USEKU_S, u["vystup_od"] + u["delka"] - OKRAJ_USEKU_S) for i, u in enumerate(useky)
            if u["delka"] > 2 * OKRAJ_USEKU_S]


def casy_kandidatu(slova, useky, delka):
    """Kandidáti v čase reelu: {t, od, do, usek, pauza}. od–do je okolí, ve kterém se hledá nejostřejší snímek
    (nikdy přes střih). pauza 0 až 1 podle délky mezery mezi slovy, 0 = pravidelný kandidát uprostřed řeči."""
    slova = sorted(slova, key=lambda w: w["start"])
    meze = _useky_s_okraji(useky)
    mezery = []
    if slova:
        mezery.append((0.0, slova[0]["start"]))
        mezery += [(a["end"], b["start"]) for a, b in zip(slova, slova[1:])]
        mezery.append((slova[-1]["end"], float(delka)))
    out = []
    for a, b in mezery:
        if b - a < PAUZA_MIN_S:
            continue
        kusy = [(i, max(a, u0), min(b, u1)) for i, u0, u1 in meze if min(b, u1) - max(a, u0) >= 0.06]
        if not kusy:
            continue
        i, k0, k1 = max(kusy, key=lambda x: x[2] - x[1])        # pauza přes střih: delší kus v jednom úseku
        t = (k0 + k1) / 2
        out.append({"t": round(t, 3), "od": round(max(k0, t - OKOLI_S), 3), "do": round(min(k1, t + OKOLI_S), 3),
                    "usek": i, "pauza": round(min(1.0, (b - a) / PAUZA_PLNA_S), 3)})
    pauzy = [c["t"] for c in out]
    t = KROK_S / 2
    while t < delka:
        if all(abs(t - p) > KROK_S / 2 for p in pauzy):
            for i, u0, u1 in meze:
                if u0 <= t <= u1:
                    out.append({"t": round(t, 3), "od": round(max(u0, t - OKOLI_S), 3), "do": round(min(u1, t + OKOLI_S), 3),
                                "usek": i, "pauza": 0.0})
                    break
        t += KROK_S
    return sorted(out, key=lambda c: c["t"])


def _kaskady():
    if not _KASKADY:
        import cv2

        from .nativni import _kaskada_z_pameti, kaskada_obliceje
        _KASKADY["tvar"] = kaskada_obliceje()
        _KASKADY["oci"] = _kaskada_z_pameti(cv2, Path(cv2.data.haarcascades) / "haarcascade_eye.xml")
    return _KASKADY["tvar"], _KASKADY["oci"]


def _tvar(g):
    """Největší obličej na malém šedém snímku (x, y, w, h), nebo None."""
    kaskada, _ = _kaskady()
    n = kaskada.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(int(g.shape[1] * 0.10),) * 2)
    return tuple(int(x) for x in max(n, key=lambda b: b[2] * b[3])) if len(n) else None


def _oci(g, box):
    """Kolik očí (0 až 2) kaskáda najde v horní části obličeje. Zavřené oči kaskáda obvykle nenajde (NEOVĚŘENO)."""
    import cv2
    _, kaskada = _kaskady()
    if kaskada is None or box is None:
        return 0
    x, y, w, h = box
    vyrez = g[y + int(h * 0.15):y + int(h * 0.6), x:x + w]
    if vyrez.size == 0:
        return 0
    vyrez = cv2.resize(vyrez, (vyrez.shape[1] * 2, vyrez.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
    n = kaskada.detectMultiScale(vyrez, scaleFactor=1.1, minNeighbors=5, minSize=(int(w * 2 * 0.12),) * 2,
                                 maxSize=(int(w * 2 * 0.45),) * 2)
    return min(2, len(n))


def _ostrost(g, box):
    import cv2
    if box is not None:
        x, y, w, h = box
        g = g[max(0, y - h // 6):y + h + h // 6, max(0, x - w // 6):x + w + w // 6]
    return float(cv2.Laplacian(g, cv2.CV_64F).var()) if g.size else 0.0


def _body_jasu(jas):
    if JAS_OD <= jas <= JAS_DO:
        return 1.0
    mimo = (JAS_OD - jas) if jas < JAS_OD else (jas - JAS_DO)
    return max(0.0, 1.0 - mimo / JAS_PAD)


def _male_snimky(cesta, v, od, delka):
    """Malé šedé snímky (VZORKU_ZA_S za sekundu) od času od (s) v originálu. Vrátí (časy v klipu, pole snímků)."""
    from .zabery import _dekoduj
    w, h = MALA_SIRKA, int(round(MALA_SIRKA * v["vyska"] / v["sirka"] / 2)) * 2
    barvy = _barvy(v)
    vf = "fps=%d,scale=%d:%d:flags=area%s" % (VZORKU_ZA_S, w, h, ("," + barvy) if barvy else "")
    pole = _dekoduj(cesta, vf, w, h, od=od, delka=delka, kanaly=1)
    return [od + j / VZORKU_ZA_S for j in range(len(pole))], pole


def _ohodnot(reel, osa, klipy, kandidati, hlaseni=None):
    """Projde okolí každého kandidáta na malých snímcích. Vrátí kandidáty s vybraným časem a měřením."""
    useky = osa["useky"]
    podle_useku = {}
    for c in kandidati:
        podle_useku.setdefault(c["usek"], []).append(c)
    hotove = []
    for i in sorted(podle_useku):
        u, cs = useky[i], podle_useku[i]
        orig, _ = _original(reel, klipy, osa, u["klip"])
        if orig is None:
            continue
        v = _info(orig)
        zdroj = lambda x: u["od"] + (x - u["vystup_od"])          # noqa: E731  (čas v reelu -> čas v klipu)
        od, do = zdroj(min(c["od"] for c in cs)), zdroj(max(c["do"] for c in cs))
        casy, snimky = [], []
        kus = od
        while kus < do - 1e-3:                                    # po kusech, ať se nedrží v paměti celé minuty videa
            d = min(KUS_S, do - kus) + 1.0 / VZORKU_ZA_S
            c_, s_ = _male_snimky(orig, v, kus, d)
            casy += c_
            snimky += list(s_)
            kus += KUS_S
        if not snimky:
            continue
        for c in cs:
            z0, z1 = zdroj(c["od"]) - 1e-3, zdroj(c["do"]) + 1e-3
            okno = [(t, g) for t, g in zip(casy, snimky) if z0 <= t <= z1]
            if not okno:
                stred = zdroj(c["t"])
                okno = [min(zip(casy, snimky), key=lambda x: abs(x[0] - stred))]
            box = _tvar(okno[len(okno) // 2][1])
            ostrosti = [_ostrost(g, box) + _ostrost(g, None) for _, g in okno]     # tvář i celý snímek (rozmazaná ruka)
            j = max(range(len(okno)), key=lambda n: ostrosti[n])
            t_zdroj, g = okno[j]
            box_j = _tvar(g) or box
            hotove.append(dict(c, cas_reel=round(u["vystup_od"] + (t_zdroj - u["od"]), 3), cas_zdroj=round(t_zdroj, 3),
                               klip=u["klip"], original=str(orig), ostrost=round(_ostrost(g, box_j), 1),
                               ostrost_celek=round(_ostrost(g, None), 1),
                               tvar=box_j is not None, oci=_oci(g, box_j), jas=round(float(g.mean()), 1)))
        if hlaseni:
            hlaseni("úsek %d z %d" % (i + 1, len(useky)))
    return hotove


def _body(hodnocene):
    """Body 0 až 1 pro každého kandidáta (VAHY). Ostrost se měří proti nejostřejším snímkům tohohle reelu."""
    if not hodnocene:
        return

    def strop(klic):
        rada = sorted(c[klic] for c in hodnocene)
        return rada[int(0.9 * (len(rada) - 1))] or 1.0

    s_tvar, s_celek = strop("ostrost"), strop("ostrost_celek")
    for c in hodnocene:
        c["body"] = round(VAHY["ostrost"] * min(1.0, c["ostrost"] / s_tvar)
                          + VAHY["ostrost_celek"] * min(1.0, c["ostrost_celek"] / s_celek)
                          + VAHY["tvar"] * (1.0 if c["tvar"] else 0.0) + VAHY["jas"] * _body_jasu(c["jas"])
                          + VAHY["pauza"] * c["pauza"] + VAHY["oci"] * (c["oci"] / 2.0 if c["tvar"] else 0.0), 3)


def _daleko(c, vybrane):
    for z in vybrane:
        if abs(c["cas_reel"] - z["cas_reel"]) < ROZESTUP_S:
            return False
        if z.get("original") == c["original"] and abs(c["cas_zdroj"] - (z.get("cas_zdroj") or -99)) < ROZESTUP_S:
            return False         # stejná chvíle originálu dvakrát v reelu (třeba hook na začátku)
    return True


def vyber(hodnocene, pocet, uz_vybrane=(), delka=None):
    """Nejlepší kandidáti podle bodů, aspoň ROZESTUP_S od sebe i od už vybraných (vlastních) snímků.
    S délkou reelu se nejdřív vezme nejlepší snímek z každé části reelu (pocet stejných dílů), pokud nemá o víc než
    ROZPTYL_BODY méně bodů než nejlepší snímek vůbec: karusel pak nemá všechny fotky z jedné minuty. Zbytek podle bodů."""
    if pocet <= 0 or not hodnocene:
        return []
    vybrane, pevne = [], list(uz_vybrane)
    podle_bodu = sorted(hodnocene, key=lambda x: -x["body"])
    if delka and pocet > 1:
        prah = podle_bodu[0]["body"] - ROZPTYL_BODY
        for d in range(pocet):
            a, b = delka * d / pocet, delka * (d + 1) / pocet
            for c in podle_bodu:
                if a <= c["cas_reel"] < b and c["body"] >= prah and _daleko(c, pevne + vybrane):
                    vybrane.append(c)
                    break
    for c in podle_bodu:
        if len(vybrane) >= pocet:
            break
        if not any(c is v for v in vybrane) and _daleko(c, pevne + vybrane):
            vybrane.append(c)
    return sorted(vybrane[:pocet], key=lambda x: -x["body"])


def mekke(reel):
    """Upozornění, když je originál užší než 1080 (snímky budou měkké). Seznam vět, jedna na každé rozlišení."""
    osa = _osa(reel)
    if not osa:
        return []
    klipy = projekt.nacti_json(projekt.slozky(reel)["pracovni"] / "klipy.json", []) or []
    rozmery = []
    for k in sorted({u["klip"] for u in osa.get("useky", [])}):
        orig, _ = _original(reel, klipy, osa, k)
        if orig is None:
            continue
        try:
            v = _info(orig)
        except ChybaSnimku:
            continue
        if min(v["sirka"], v["vyska"]) < MIN_SIRKA and (v["sirka"], v["vyska"]) not in rozmery:
            rozmery.append((v["sirka"], v["vyska"]))
    return ["Video je v nižším rozlišení (%d × %d), snímky z něj budou měkké. Lepší jsou fotky z telefonu." % r for r in rozmery]


def kandidati(reel, pocet=POCET, hlaseni=None):
    """Automatický výběr snímků. Vlastní snímky zákaznice (vlastni: true) zůstanou a mají přednost; automatických
    přibude tolik, aby jich bylo celkem pocet (aspoň ROZESTUP_S od sebe i od vlastních). Vrátí seznam záznamů v pořadí
    (vlastní, pak automatické podle bodů) a uloží ho do PRACOVNI/karusel/snimky.json. Soubory jen přibývají.
    Záznam: {cas_reel, original, cas_zdroj, klip, sirka, vyska, cesta, z_pracovni_kopie, vlastni, obalka, veta,
    body, ostrost, ostrost_celek, tvar, oci, jas, pauza}."""
    zacatek = time.time()
    reel = Path(reel)
    osa = _osa(reel)
    if osa is None:
        raise ChybaSnimku("reel ještě nemá hotový střih.", "nejdřív dokonči reel (aspoň krok nahled), pak udělej karusel.")
    klipy = projekt.nacti_json(projekt.slozky(reel)["pracovni"] / "klipy.json", []) or []
    data = nacti_snimky(reel)
    vlastni = [z for z in data["snimky"] if z.get("vlastni") and Path(z.get("cesta", "")).is_file()]
    for z in vlastni:          # střih se mohl od uložení změnit: čas v reelu podle chvíle v originálu
        t = cas_v_reelu(osa.get("useky", []), z.get("klip"), z.get("cas_zdroj") or 0)
        z["mimo_strih"] = t is None
        if t is not None:
            z["cas_reel"] = t
    stare = [z for z in data["snimky"] if not z.get("vlastni") and Path(z.get("cesta", "")).is_file()]
    chybi = [k for k in sorted({u["klip"] for u in osa.get("useky", [])}) if _original(reel, klipy, osa, k)[0] is None]
    if chybi and len(chybi) == len({u["klip"] for u in osa.get("useky", [])}):
        raise ChybaSnimku("původní videa už ve složce PODKLADY-SEM nejsou.",
                          "vrať videa do PODKLADY-SEM (stejné soubory jako při střihu), pak to zkus znovu.")
    upozorneni = mekke(reel)
    if chybi:
        upozorneni.append("Video %s už ve složce PODKLADY-SEM není, z té části reelu snímky nejsou." %
                          ", ".join(str(k + 1) for k in chybi))
    if any(_original(reel, klipy, osa, k)[1] for k in sorted({u["klip"] for u in osa.get("useky", [])})):
        upozorneni.append("Část snímků je z pracovní kopie (původní video ve složce není), budou menší.")

    hodnocene = _ohodnot(reel, osa, klipy, casy_kandidatu(osa.get("slova", []), osa.get("useky", []),
                                                         osa.get("delka") or 0), hlaseni)
    _body(hodnocene)
    vybrane = vyber(hodnocene, max(0, pocet - len(vlastni)), vlastni, osa.get("delka"))
    slozka = slozka_fotek(reel)
    nove = []
    for c in vybrane:
        stary = next((z for z in stare if z.get("original") == c["original"]
                      and abs((z.get("cas_zdroj") or -99) - c["cas_zdroj"]) < 0.02), None)
        if stary:                                  # stejný snímek z minula: soubor se použije znovu
            zaznam = dict(stary, cas_reel=c["cas_reel"])
        else:
            zaznam = vytahni(reel, c["cas_reel"], slozka)
        zaznam.update({"vlastni": False, "obalka": False, "veta": _veta_v_case(osa.get("slova", []), c["cas_reel"])})
        zaznam.update({x: c[x] for x in ("body", "ostrost", "ostrost_celek", "tvar", "oci", "jas", "pauza")})
        nove.append(zaznam)
    seznam = serad(vlastni + nove)
    data.update({"verze": 1, "kdy": datetime.now().isoformat(timespec="seconds"), "trvani_s": round(time.time() - zacatek, 1),
                 "kandidatu": len(hodnocene), "upozorneni": upozorneni, "snimky": seznam})
    _uloz_snimky(reel, data)
    return seznam


# ------------------------------------------------------------------ příkazy
def _relativne(reel, cesta):
    try:
        return str(Path(cesta).resolve().relative_to(Path(reel).resolve()))
    except ValueError:
        return str(cesta)


def _texty_vet(reel):
    try:
        return {v["id"]: v["text"] for v in (vety_reelu(reel) or [])}
    except Exception:  # noqa: BLE001  (text věty je jen pro čtení, výběr nezastaví)
        return {}


def _radek(reel, z, texty):
    znacky = []
    if z.get("obalka"):
        znacky.append("obálka")
    if z.get("vlastni"):
        znacky.append("tvůj výběr")
    text = texty.get(z.get("veta"), "")
    if len(text) > 70:
        text = text[:67].rstrip() + "…"
    return "  %s  %s%s%s" % (_cas(z["cas_reel"]), Path(z["cesta"]).name, ("  (%s)" % ", ".join(znacky)) if znacky else "",
                             ("  „%s“" % text) if text else "")


def _pocet_snimku(n):
    return "%d %s" % (n, "snímek" if n == 1 else ("snímky" if 2 <= n <= 4 else "snímků"))


def _reel_nebo_chyba(k, cesta):
    r = Path(cesta).expanduser()
    if not r.is_dir():
        k.cervena("složka reelu %s neexistuje." % r, "pošli cestu ke složce reelu (ta, ve které je PODKLADY-SEM).")
        return None
    return r


def krok_snimky(a):
    k = Krok("Karusel, snímky z videa")
    r = _reel_nebo_chyba(k, a.reel)
    if r is None:
        return k.kod()
    if _osa(r) is None:
        k.cervena("reel ještě nemá hotový střih.", "nejdřív dokonči reel (aspoň krok nahled), pak udělej karusel.")
        return k.kod()
    print("Procházím video a hledám ostré chvíle s tváří. U minutového reelu to trvá asi 15 až 30 vteřin "
          "(na starším počítači déle).")
    sys.stdout.flush()
    zacatek = time.time()
    try:
        seznam = kandidati(r, a.pocet)
    except ChybaSnimku as e:
        k.cervena(e.text, e.udelej)
        return k.kod()
    data = nacti_snimky(r)
    for u in data.get("upozorneni", []):
        k.info(u)
    if not seznam:
        k.cervena("ve videu není žádná chvíle vhodná na snímek.", "vyber snímky sama v editoru, nebo nahraj fotky z telefonu.")
        return k.kod()
    texty = _texty_vet(r)
    print("Snímky (čas v reelu · soubor · co v tu chvíli říkáš):")
    for z in seznam:
        print(_radek(r, z, texty))
    vlastnich = sum(1 for z in seznam if z.get("vlastni"))
    k.zelena("%s za %d s%s, uložené v %s." % (
        _pocet_snimku(len(seznam)), round(time.time() - zacatek), (" (z toho tvoje: %d)" % vlastnich) if vlastnich else "",
        _relativne(r, slozka_fotek(r))),
        dalsi="přiřaď snímky ke slidům podle věty, ve které padly (PRACOVNI/%s/%s)." % (SLOZKA, SOUBOR))
    return k.kod()


def krok_snimek(a):
    k = Krok("Karusel, snímek z videa")
    r = _reel_nebo_chyba(k, a.reel)
    if r is None:
        return k.kod()
    try:
        cas = precti_cas(a.cas)
    except ValueError:
        k.cervena("čas %s neznám." % a.cas, "napiš čas v reelu jako 0:12 nebo 12,5.")
        return k.kod()
    try:
        z = uloz_snimek(r, cas, obalka=a.obalka)
    except ChybaSnimku as e:
        k.cervena(e.text, e.udelej)
        return k.kod()
    if min(z["sirka"], z["vyska"]) < MIN_SIRKA:
        k.info("Video je v nižším rozlišení (%d × %d), snímek bude měkký. Lepší jsou fotky z telefonu." % (z["sirka"], z["vyska"]))
    print(_radek(r, z, _texty_vet(r)))
    k.zelena("snímek v %s uložený (%d × %d%s): %s." % (_cas(cas), z["sirka"], z["vyska"], ", obálka" if a.obalka else "",
                                                       _relativne(r, z["cesta"])),
             dalsi="další snímek, nebo karusel snimky (studio doplní další chvíle samo, tvoje snímky mají přednost).")
    return k.kod()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="STUDIO karusel", description="Karusel z reelu: snímky z videa")
    sub = p.add_subparsers(dest="krok", required=True)
    s = sub.add_parser("snimky", help="studio samo vybere nejlepší chvíle reelu a uloží je jako fotky")
    s.add_argument("--reel", required=True)
    s.add_argument("--pocet", type=int, default=POCET, help="kolik snímků celkem (i s tvými), výchozí %d" % POCET)
    s.set_defaults(f=krok_snimky)
    j = sub.add_parser("snimek", help="jeden snímek v daném čase reelu (0:12 nebo 12,5)")
    j.add_argument("--reel", required=True)
    j.add_argument("--cas", required=True)
    j.add_argument("--obalka", action="store_true", help="tenhle snímek bude obálka karuselu")
    j.set_defaults(f=krok_snimek)
    a = p.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
