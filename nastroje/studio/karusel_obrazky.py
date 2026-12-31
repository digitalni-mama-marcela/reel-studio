"""Karusel z reelu, etapa 3: fotky z telefonu. Spuštění: STUDIO karusel fotky --reel <složka> <fotka nebo složka>...

  priprav_fotky  zkopíruje fotky do PRACOVNI/karusel/fotky/ (NIKDY do PODKLADY-SEM: studio ji prohledává i do podsložek
                 a fotky by se dostaly do reelu, zjištěno 3. 12. 2026). Otočí je podle EXIF, HEIC a HEIF převede na JPG
                 vlastním ffmpegem studia, nejdelší stranu zmenší na 2400 px. Originály se jen čtou. Existující kopie se
                 nikdy nepřepíše (nová kopie dostane nové jméno), stejná fotka podruhé se nekopíruje.
                 Ke každé fotce: rozměr, obličej (stejná kaskáda OpenCV jako poloha.py), ostrost a světlo.
                 Záznamy uloží do PRACOVNI/karusel/fotky.json.
  serad          pořadí do karuselu: obálka = nejlepší fotka s obličejem a volným místem pro nadpis, pak podle skóre.
                 Pořadí, které určila studentka (pole „poradi“), se drží.
  umisti         ořez fotky na slide (1080 × 1440 nebo 1080 × 1350) tak, aby obličej nebyl v pásu textu
                 (text je ve studiu dole a na střed): ořez na celou plochu, posun a když je potřeba přiblížení
                 (bez deformace, nejvýš 1,5×). Když to nejde, vrátí nejlepší ořez a upozornění, nikdy nespadne.
  vyrizni        hotový obrázek slidu (RGB) podle umístění.

Claude fotky klientek nevidí (CLAUDE.md): výběr, pořadí i umístění dělá jen tento kód. Do PRACOVNI/stav.json nic
nezapisuje (přehled průběhu střihu zůstává, jak byl). Hranice skóre a pásu textu jsou NÁVRH, doladit podle prvních fotek.
"""
import argparse
import hashlib
import io
import math
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from . import projekt
from .hlaseni import Krok

SLOZKA = "karusel"                      # PRACOVNI/karusel
SLOZKA_FOTEK = "fotky"                  # PRACOVNI/karusel/fotky
SOUBOR_ZAZNAMU = "fotky.json"           # PRACOVNI/karusel/fotky.json
NEJDELSI_STRANA = 2400
KVALITA_JPG = 92
NEJVIC_PRIBLIZENI = 1.5                 # proti ořezu na celou plochu
NEJVIC_ZVETSENI = 1.5                   # pixel fotky nejvýš 1,5× větší na slidu
MEKKA_OD = 1.2                          # od tohoto zvětšení upozornit, že fotka bude měkká (NÁVRH)
SLIDE_VYCHOZI = (1080, 1440)            # 3:4, rozhodnutí 3 (etapa 0)
PODIL_PASU = 0.40                       # NÁVRH: text dole zabere nejvýš spodních 40 % slidu
KROK_PRIBLIZENI = 0.02
PRIPONY = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp", ".gif"}
PRIPONY_FFMPEG = {".heic", ".heif"}
DETEKCE_STRANA = 960                    # obličej se hledá na zmenšenině (rychlost)
MERENI_STRANA = 1000                    # ostrost a světlo se měří na zmenšenině (srovnatelné mezi fotkami)


# ------------------------------------------------------------------ pomocné
def _pocet(n, jedna, dve, pet):
    return "%d %s" % (n, jedna if n == 1 else (dve if 2 <= n <= 4 else pet))


def _ascii_jmeno(stem):
    """Jméno kopie bez diakritiky a mezer (názvy souborů bez diakritiky, CLAUDE.md)."""
    bez = "".join(c for c in unicodedata.normalize("NFKD", stem) if not unicodedata.combining(c))
    bez = re.sub(r"[^A-Za-z0-9_-]+", "-", bez).strip("-_")[:60]
    return bez or "fotka"


def _otisk(cesta):
    h = hashlib.sha1()
    with open(cesta, "rb") as f:
        for kus in iter(lambda: f.read(1 << 20), b""):
            h.update(kus)
    return h.hexdigest()


def slozky(reel):
    """(PRACOVNI/karusel, PRACOVNI/karusel/fotky)."""
    k = projekt.slozky(Path(reel))["pracovni"] / SLOZKA
    return k, k / SLOZKA_FOTEK


def nacti_zaznamy(reel):
    """Všechny připravené fotky reelu (obsah fotky.json), nebo prázdný seznam."""
    d = projekt.nacti_json(slozky(reel)[0] / SOUBOR_ZAZNAMU, {}) or {}
    return list(d.get("fotky") or [])


def _box(b):
    """Obličej jako (x, y, w, h) ze slovníku nebo n-tice."""
    if isinstance(b, dict):
        return float(b["x"]), float(b["y"]), float(b["w"]), float(b["h"])
    x, y, w, h = b
    return float(x), float(y), float(w), float(h)


# ------------------------------------------------------------------ otevření fotky
class NejdeOtevrit(Exception):
    pass


def _z_ffmpeg(cesta):
    """HEIC, HEIF a vše, co Pillow neotevře: dekóduje vlastní ffmpeg studia (otočí podle metadat sám) do PNG v paměti."""
    from PIL import Image
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(cesta), "-frames:v", "1",
                            "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise NejdeOtevrit("ffmpeg: %s" % e)
    if r.returncode != 0 or not r.stdout:
        raise NejdeOtevrit("ffmpeg: %s" % r.stderr.decode("utf-8", "replace")[-200:])
    obraz = Image.open(io.BytesIO(r.stdout))
    obraz.load()
    # Starší ffmpeg (před 7.1) neskládá HEIC z dlaždic a vrátí jen jednu dlaždici 512 × 512. To by byl useknutý kus fotky.
    if max(obraz.size) <= 512:
        try:
            p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                                str(cesta)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=60)
            if p.stdout.split().count("video") > 1:
                raise NejdeOtevrit("ffmpeg vrátil jen dlaždici HEIC")
        except (OSError, subprocess.SubprocessError):
            pass
    return obraz


def _do_srgb(obraz):
    """Barvy s vloženým profilem (iPhone: Display P3) převede na sRGB, ať jsou všechny slidy ve stejném prostoru."""
    icc = obraz.info.get("icc_profile")
    if not icc:
        return obraz
    try:
        from PIL import ImageCms
        zdroj = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        out = ImageCms.profileToProfile(obraz, zdroj, ImageCms.createProfile("sRGB"), outputMode="RGB")
        out.info.pop("icc_profile", None)
        return out
    except Exception:  # noqa: BLE001  (vadný profil: barvy zůstanou, jak jsou)
        return obraz


def otevri(cesta):
    """Fotka jako obrázek RGB, otočená podle EXIF, v sRGB. Když ji nejde otevřít, vyhodí NejdeOtevrit."""
    from PIL import Image, ImageOps
    cesta = Path(cesta)
    obraz = None
    if cesta.suffix.lower() not in PRIPONY_FFMPEG:
        try:
            obraz = Image.open(cesta)
            obraz.draft("RGB", (NEJDELSI_STRANA, NEJDELSI_STRANA))
            obraz.load()
            obraz = ImageOps.exif_transpose(obraz)
        except Image.DecompressionBombError as e:
            raise NejdeOtevrit(str(e))
        except Exception:  # noqa: BLE001  (Pillow ji nezná: zkusí ffmpeg)
            obraz = None
    if obraz is None:
        obraz = _z_ffmpeg(cesta)
    try:
        obraz.seek(0)               # GIF a podobné: první snímek
    except (AttributeError, EOFError, ValueError):
        pass
    icc = obraz.info.get("icc_profile")
    if obraz.mode in ("RGBA", "LA", "PA") or (obraz.mode == "P" and "transparency" in obraz.info):
        rgba = obraz.convert("RGBA")
        pod = Image.new("RGB", rgba.size, (255, 255, 255))
        pod.paste(rgba, mask=rgba.getchannel("A"))
        obraz = pod
    elif obraz.mode != "RGB":
        obraz = obraz.convert("RGB")
    if icc:
        obraz.info["icc_profile"] = icc
    return _do_srgb(obraz)


# ------------------------------------------------------------------ obličej, ostrost, světlo
def najdi_obliceje(obraz):
    """Obličeje na fotce (obrázek PIL RGB) jako seznam (x, y, w, h) v pixelech fotky, největší první.
    Stejná kaskáda a nastavení jako poloha.py, obrázek se předává knihovně jako pole (cesty s diakritikou, nativni.py).
    Drží se jen obličeje aspoň v 60 % velikosti největšího (méně omylů na vzorech v pozadí)."""
    import cv2
    import numpy as np

    from .nativni import kaskada_obliceje

    w, h = obraz.size
    m = min(1.0, DETEKCE_STRANA / float(max(w, h)))
    male = obraz.resize((max(1, int(round(w * m))), max(1, int(round(h * m))))) if m < 1 else obraz
    sede = np.asarray(male.convert("L"))
    nejmensi = max(24, int(min(sede.shape) * 0.06))
    nalez = kaskada_obliceje().detectMultiScale(sede, scaleFactor=1.1, minNeighbors=6, minSize=(nejmensi, nejmensi))
    boxy = sorted(([float(v) / m for v in b] for b in nalez), key=lambda b: -b[2] * b[3])
    if not boxy:
        return []
    # Aspoň 60 % největšího: potisk trička nebo ruka u pusy vychází kolem 55 % (fotka Marcely 5. 12. 2026).
    return [tuple(int(round(v)) for v in b) for b in boxy if b[2] >= 0.6 * boxy[0][2]]


def zmer_kvalitu(obraz):
    """Ostrost (rozptyl Laplaceova filtru na zmenšenině), jas 0 až 255 a skóre 0 až 1 (NÁVRH: 65 % ostrost, 35 % světlo)."""
    import cv2
    import numpy as np

    w, h = obraz.size
    m = min(1.0, MERENI_STRANA / float(max(w, h)))
    male = obraz.resize((max(1, int(round(w * m))), max(1, int(round(h * m))))) if m < 1 else obraz
    sede = np.asarray(male.convert("L"))
    ostrost = float(cv2.Laplacian(sede, cv2.CV_64F).var())
    jas = float(sede.mean())
    krajni = float((sede >= 250).mean() + (sede <= 8).mean())
    body_ostrost = min(1.0, max(0.0, (math.log10(max(ostrost, 1.0)) - 1.0) / (math.log10(400.0) - 1.0)))
    body_svetlo = max(0.0, 1.0 - abs(jas - 120.0) / 120.0 - 2.0 * krajni)
    return {"ostrost": round(ostrost, 1), "jas": round(jas, 1), "skore": round(0.65 * body_ostrost + 0.35 * body_svetlo, 3)}


def ostrost_slovy(z):
    o, j = z.get("ostrost") or 0, z.get("jas") or 0
    ostra = "ostrá" if o >= 100 else ("trochu měkká" if o >= 30 else "rozmazaná")
    svetlo = "tmavá" if j < 60 else ("hodně světlá" if j > 200 else "dobré světlo")
    return "%s, %s" % (ostra, svetlo)


# ------------------------------------------------------------------ příprava fotek
def _soubory(cesty):
    """Rozbalí složky (jen jejich obrázky, ne podsložky) a zachová pořadí."""
    out = []
    for c in cesty:
        p = Path(c).expanduser()
        if p.is_dir():
            out.extend(sorted((x for x in p.iterdir() if x.is_file() and x.suffix.lower() in PRIPONY
                               and not x.name.startswith(".")), key=lambda x: x.name.lower()))
        else:
            out.append(p)
    return out


def _volne_jmeno(slozka, stem):
    jmeno = stem + ".jpg"
    n = 2
    while (slozka / jmeno).exists():
        jmeno = "%s-%d.jpg" % (stem, n)
        n += 1
    return jmeno


def priprav_fotky(reel, cesty, chyby=None):
    """Zkopíruje fotky do PRACOVNI/karusel/fotky/ a vrátí jeden záznam na každou fotku, kterou šlo otevřít
    (ve stejném pořadí, jak přišly). Fotku, kterou nejde otevřít, přeskočí a českou větu přidá do seznamu chyby.

    Záznam: {"cislo", "jmeno", "cesta", "original", "otisk", "sirka", "vyska", "oblicej": {"x","y","w","h"} nebo None,
             "obliceje": [...], "ostrost", "jas", "skore"}. Souřadnice obličeje jsou v pixelech kopie.
    Všechny záznamy reelu (i z dřívějška) jsou v PRACOVNI/karusel/fotky.json.
    """
    chyby = chyby if chyby is not None else []
    kar, cil = slozky(reel)
    cil.mkdir(parents=True, exist_ok=True)
    vsechny = nacti_zaznamy(reel)
    podle_otisku = {z.get("otisk"): z for z in vsechny if z.get("otisk") and (cil / z.get("jmeno", "")).is_file()}
    cislo = max([int(z.get("cislo") or 0) for z in vsechny] + [0])
    vysledek = []
    for p in _soubory(cesty):
        if not p.is_file():
            chyby.append("fotku %s nevidím (cesta neexistuje), zkontroluj, kde leží." % p.name)
            continue
        try:
            otisk = _otisk(p)
        except OSError:
            chyby.append("fotku %s neumím otevřít, pošli ji jako JPG." % p.name)
            continue
        if otisk in podle_otisku:
            z = podle_otisku[otisk]
            if z not in vysledek:
                vysledek.append(z)
            continue
        try:
            obraz = otevri(p)
        except Exception:  # noqa: BLE001  (vadný soubor, neznámý formát, chybí ffmpeg)
            chyby.append("fotku %s neumím otevřít, pošli ji jako JPG." % p.name)
            continue
        from PIL import Image
        if max(obraz.size) > NEJDELSI_STRANA:
            m = NEJDELSI_STRANA / float(max(obraz.size))
            obraz = obraz.resize((max(1, int(round(obraz.width * m))), max(1, int(round(obraz.height * m)))),
                                 Image.LANCZOS)
        jmeno = _volne_jmeno(cil, _ascii_jmeno(p.stem))
        obraz.save(cil / jmeno, "JPEG", quality=KVALITA_JPG, optimize=True)
        try:
            boxy = najdi_obliceje(obraz)
        except Exception:  # noqa: BLE001  (bez OpenCV nebo kaskády: fotka se použije bez hlídání obličeje)
            boxy = []
            chyby.append("u fotky %s se nepodařilo najít obličej, text se umístí bez ohledu na něj." % p.name)
        cislo += 1
        obliceje = [{"x": b[0], "y": b[1], "w": b[2], "h": b[3]} for b in boxy]
        z = {"cislo": cislo, "jmeno": jmeno, "cesta": str(cil / jmeno), "original": str(p), "otisk": otisk,
             "sirka": obraz.width, "vyska": obraz.height, "oblicej": obliceje[0] if obliceje else None,
             "obliceje": obliceje}
        z.update(zmer_kvalitu(obraz))
        vsechny.append(z)
        podle_otisku[otisk] = z
        vysledek.append(z)
    projekt.uloz_json(kar / SOUBOR_ZAZNAMU, {"verze": 1, "fotky": vsechny})
    return vysledek


# ------------------------------------------------------------------ umístění na slide
def vychozi_pas(vyska):
    """Pás textu dole (NÁVRH): spodních PODIL_PASU slidu."""
    return (int(round(vyska * (1 - PODIL_PASU))), int(vyska))


def _chranene(boxy, W, H):
    """Obdélník, který text nesmí zakrýt (obličej s vlasy, bradou a krkem, poloha.rozsireny), oříznutý na fotku."""
    from .poloha import rozsireny
    if not boxy:
        return None
    r = [rozsireny({"x": x, "y": y, "w": w, "h": h}) for x, y, w, h in (_box(b) for b in boxy)]
    x0, y0 = max(0.0, min(b[0] for b in r)), max(0.0, min(b[1] for b in r))
    x1, y1 = min(float(W), max(b[2] for b in r)), min(float(H), max(b[3] for b in r))
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def _prekryv(fy0, fy1, cy, S, pas):
    """Kolik řádků slidu má chráněný obdélník v pásu textu."""
    a, b = (fy0 - cy) * S, (fy1 - cy) * S
    return max(0.0, min(b, pas[1]) - max(a, pas[0]))


def rozvrh(W, H, boxy, sirka, vyska, pas_textu):
    """Čistý výpočet umístění (bez otevření fotky). W × H fotka, boxy obličeje (x, y, w, h) v pixelech fotky.
    Vrátí slovník jako umisti()."""
    W, H, sirka, vyska = float(W), float(H), int(sirka), int(vyska)
    s0 = max(sirka / W, vyska / H)                       # ořez na celou plochu
    z_max = max(1.0, min(NEJVIC_PRIBLIZENI, NEJVIC_ZVETSENI / s0))
    F = _chranene(boxy, W, H)
    pas = None
    if pas_textu:
        p0, p1 = max(0.0, float(pas_textu[0])), min(float(vyska), float(pas_textu[1]))
        pas = (p0, p1) if p1 > p0 else None
    upo = []

    def ven(z, cx, cy, v_pasu, nouzove=False):
        S = s0 * z
        cw, ch = sirka / S, vyska / S
        crop = (int(round(cx)), int(round(cy)), int(round(cx + cw)), int(round(cy + ch)))
        crop = (max(0, crop[0]), max(0, crop[1]), min(int(W), crop[2]), min(int(H), crop[3]))
        if S > MEKKA_OD:
            upo.append("fotka je menší než slide (%d × %d px), na slidu bude trochu měkká." % (W, H))
        na_slidu = None
        if F:
            na_slidu = tuple(int(round(v)) for v in ((F[0] - cx) * S, (F[1] - cy) * S, (F[2] - cx) * S, (F[3] - cy) * S))
        return {"crop": crop, "obliceje_v_pasu": bool(v_pasu), "upozorneni": upo, "priblizeni": round(z, 3),
                "oblicej_na_slidu": na_slidu, "nouzove": bool(nouzove)}

    def stred_x(S):
        cw = sirka / S
        fx = (F[0] + F[2]) / 2.0 if F else W / 2.0
        return min(max(0.0, fx - cw / 2.0), W - cw)

    if not F:
        S = s0
        return ven(1.0, stred_x(S), (H - vyska / S) / 2.0, False)
    if not pas:
        S = s0
        ch = vyska / S
        cy = min(max(0.0, (F[1] + F[3]) / 2.0 - 0.38 * vyska / S), H - ch)
        return ven(1.0, stred_x(S), cy, False)

    # zóny, kam se obličej smí dát: nad pásem a pod pásem, větší první (text studia je dole, takže hlavně nad ním)
    zony = sorted([z for z in ((0.0, pas[0]), (pas[1], float(vyska))) if z[1] - z[0] > 1], key=lambda z: -(z[1] - z[0]))
    kroku = int(round((z_max - 1.0) / KROK_PRIBLIZENI))
    for i in range(kroku + 1):
        z = min(z_max, 1.0 + i * KROK_PRIBLIZENI)
        S = s0 * z
        ch = vyska / S
        for zt, zb in zony:
            lo = max(0.0, F[3] - zb / S)                     # spodek obličeje nejvýš na spodní hraně zóny
            hi = min(H - ch, F[1] - zt / S)                  # vršek obličeje nejvýš na horní hraně zóny
            if lo <= hi + 1e-6:
                cil = zt + 0.45 * (zb - zt)                  # střed obličeje kousek nad středem zóny
                cy = min(max(lo, (F[1] + F[3]) / 2.0 - cil / S), max(lo, hi))
                return ven(z, stred_x(S), cy, False)

    # nejde to: nejmenší překryv s pásem (obličej co nejvýš, nebo co nejníž), přednost menší přiblížení.
    # Samotný obličej (bez vlasů a krku) musí zůstat celý na slidu, jinak by ořez obličej prostě uřízl.
    jadro_y0 = max(0.0, min(_box(b)[1] for b in boxy))
    jadro_y1 = min(H, max(_box(b)[1] + _box(b)[3] for b in boxy))
    nej = None
    for i in range(kroku + 1):
        z = min(z_max, 1.0 + i * KROK_PRIBLIZENI)
        S = s0 * z
        ch = vyska / S
        lo, hi = max(0.0, jadro_y1 - ch), min(H - ch, jadro_y0)
        if lo > hi + 1e-6:
            continue
        for cy in (hi, lo):
            p = _prekryv(F[1], F[3], cy, S, pas)
            if nej is None or p < nej[0] - 0.5:
                nej = (p, z, cy)
    if nej is None:                                          # obličej větší než slide: aspoň jeho střed na střed
        ch = vyska / s0
        cy = min(max(0.0, (jadro_y0 + jadro_y1) / 2.0 - ch / 2.0), H - ch)
        nej = (_prekryv(F[1], F[3], cy, s0, pas), 1.0, cy)
    p, z, cy = nej
    nejvetsi_zona = max([b - a for a, b in zony] or [0.0])
    if (F[3] - F[1]) * s0 > nejvetsi_zona:
        upo.append("obličej je na fotce moc velký (focená zblízka), text dole by ho zakryl. Lepší je fotka "
                   "z větší dálky, kde je pod bradou volné místo.")
    else:
        upo.append("obličej je na fotce moc nízko, text dole by ho zakryl. Lepší je fotka, kde je pod bradou "
                   "volné místo (třeba víc z dálky nebo s víc prostoru dole).")
    return ven(z, stred_x(s0 * z), cy, p > 0.5, nouzove=True)


def umisti(cesta, sirka, vyska, pas_textu, obliceje=None):
    """Ořez fotky na slide sirka × vyska tak, aby obličej nebyl v pásu textu pas_textu=(y0, y1) (řádky slidu).
    obliceje: seznam obličejů (x, y, w, h) nebo slovníků v pixelech fotky (ze záznamu priprav_fotky);
    None = najít je teď. Vrátí {"crop": (x0, y0, x1, y1) v pixelech fotky, "obliceje_v_pasu": bool,
    "upozorneni": [české věty], "priblizeni": float, "oblicej_na_slidu": (x0, y0, x1, y1) nebo None,
    "nouzove": True, když se obličej z pásu dostat nedal a ořez je jen nejlepší možný}. Nikdy nespadne
    kvůli obličeji: když umístění nejde, vrátí nejlepší ořez a upozornění."""
    obraz = otevri(cesta)
    if obliceje is None:
        try:
            obliceje = najdi_obliceje(obraz)
        except Exception:  # noqa: BLE001
            obliceje = []
    v = rozvrh(obraz.width, obraz.height, obliceje, sirka, vyska, pas_textu)
    jmeno = Path(cesta).name
    v["upozorneni"] = ["%s: %s" % (jmeno, u) for u in v["upozorneni"]]
    return v


def vyrizni(cesta, umisteni, sirka, vyska):
    """Hotový obrázek slidu (PIL, RGB, sirka × vyska) podle umisti()."""
    from PIL import Image
    obraz = otevri(cesta)
    x0, y0, x1, y1 = umisteni["crop"]
    return obraz.resize((int(sirka), int(vyska)), Image.LANCZOS, box=(x0, y0, x1, y1)).convert("RGB")


# ------------------------------------------------------------------ pořadí
def _ma_misto(z, sirka=SLIDE_VYCHOZI[0], vyska=SLIDE_VYCHOZI[1]):
    """Vejde se nadpis dole bez obličeje v textu (posunem nebo přiblížením)? Měkkost malé fotky se tu nepočítá."""
    if not z.get("obliceje") and not z.get("oblicej"):
        return False
    if not z.get("sirka") or not z.get("vyska"):
        return False
    boxy = z.get("obliceje") or [z["oblicej"]]
    v = rozvrh(z["sirka"], z["vyska"], boxy, sirka, vyska, vychozi_pas(vyska))
    return not v["obliceje_v_pasu"] and not v["nouzove"]


def serad(zaznamy):
    """Pořadí fotek v karuselu. Obálka = fotka s obličejem a místem pro nadpis s nejlepším skóre (když žádná nemá
    místo, nejlepší s obličejem, jinak nejlepší vůbec), pak ostatní podle skóre. Fotka s polem „poradi“ (1 = první)
    stojí na místě, které určila studentka; ostatní vyplní volná místa. Vstup se nemění, vrátí nový seznam."""
    zaznamy = list(zaznamy)
    pevne, volne = [], []
    for i, z in enumerate(zaznamy):
        try:
            n = int(z.get("poradi"))
        except (TypeError, ValueError):
            n = None
        (pevne if n and n > 0 else volne).append((n, i, z))

    def skore(t):
        return (-(float(t[2].get("skore") or 0.0)), t[1])

    volne.sort(key=skore)
    if volne and not any(n == 1 for n, _, _ in pevne):
        kand = ([t for t in volne if _ma_misto(t[2])] or [t for t in volne if t[2].get("oblicej") or t[2].get("obliceje")]
                or volne)
        obalka = min(kand, key=skore)
        volne.remove(obalka)
        volne.insert(0, obalka)
    misto = [None] * len(zaznamy)
    for n, i, z in sorted(pevne, key=lambda t: (t[0], t[1])):
        k = min(n, len(zaznamy)) - 1
        while k < len(misto) and misto[k] is not None:
            k += 1
        if k >= len(misto):                                  # obsazeno až do konce: první volné odzadu
            k = max(j for j, m in enumerate(misto) if m is None)
        misto[k] = z
    it = iter(t[2] for t in volne)
    return [m if m is not None else next(it) for m in misto]


# ------------------------------------------------------------------ příkaz
def krok_fotky(a):
    r = Path(a.reel).expanduser()
    k = Krok("Karusel, fotky")              # bez zápisu do stav.json (přehled průběhu střihu zůstává, jak byl)
    if not r.is_dir():
        k.cervena("složka reelu %s neexistuje." % r, "pošli cestu ke složce reelu (ta, ve které je PODKLADY-SEM).")
        return k.kod()
    if not a.cesty:
        k.cervena("nepřišla žádná fotka.", "pošli cesty k fotkám nebo ke složce s fotkami.")
        return k.kod()
    chyby = []
    zaznamy = priprav_fotky(r, a.cesty, chyby)
    for c in chyby:
        k.info(c[0].upper() + c[1:])
    if not zaznamy:
        k.cervena("žádnou fotku se nepodařilo připravit.", "pošli fotky jako JPG (na iPhonu Sdílet > Uložit do Souborů, "
                  "nebo v Nastavení > Fotoaparát > Formáty zvolit Nejkompatibilnější).")
        return k.kod()
    print("Připravené fotky (jméno · rozměr · obličej · ostrost a světlo):")
    for z in zaznamy:
        print("  %-28s %d × %d  %s  %s" % (z["jmeno"], z["sirka"], z["vyska"],
                                          "obličej ano" if z.get("oblicej") else "bez obličeje", ostrost_slovy(z)))
    poradi = serad(nacti_zaznamy(r))
    print("Navržené pořadí (první je obálka): %s" % ", ".join(z["jmeno"] for z in poradi))
    kar, cil = slozky(r)
    k.zelena("%s v PRACOVNI/%s/%s (originály zůstaly, kde byly)%s." % (
        _pocet(len(zaznamy), "fotka připravená", "fotky připravené", "fotek připravených"), SLOZKA, SLOZKA_FOTEK,
        (", %s" % _pocet(len(chyby), "upozornění", "upozornění", "upozornění")) if chyby else ""),
        dalsi="fotky se použijí na slidy karuselu; pořadí se dá změnit polem „poradi“ v PRACOVNI/%s/%s." % (
            SLOZKA, SOUBOR_ZAZNAMU))
    return k.kod()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="STUDIO karusel", description="Karusel z reelu: fotky z telefonu")
    sub = p.add_subparsers(dest="krok", required=True)
    f = sub.add_parser("fotky", help="zkopíruje fotky do PRACOVNI/karusel/fotky, otočí, převede HEIC, najde obličej")
    f.add_argument("--reel", required=True)
    f.add_argument("cesty", nargs="*", help="fotky nebo složky s fotkami")
    f.set_defaults(f=krok_fotky)
    a = p.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
