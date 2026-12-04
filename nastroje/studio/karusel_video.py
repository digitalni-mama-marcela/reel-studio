"""Karusel z reelu, etapa 5: video slidy (4. 12. 2026).

Dva druhy video slidu (koláž přijde později, viz _sloz):
  úryvek   kousek reelu hraje v okně hotového slidu (okno = obdélník, volitelně se zaoblenými rohy)
  telefon  na slidu leží nakreslený telefon a v jeho displeji hraje reel

Slide (pozadí s nadpisem) kreslí karusel_kresba (etapa 2) a sem přijde jako hotový obrázek. Text kreslí náš kód
(Pillow), ffmpeg jen skládá vrstvy (CLAUDE.md). Telefon kreslíme sami (vlastní tvar), žádný cizí obrázek.

Instagram (etapa 0, 3. 12. 2026): slide 1080x1440 (3:4) nebo 1080x1350 (4:5), všechny slidy jednoho karuselu stejně
velké, video nejvýš 60 s. Výstup H.264 yuv420p, 30 snímků/s, CRF 18, AAC 160 kb/s, moov na začátku (faststart).

Po každém renderu kontrola (soubor je, velikost, délka, kodek, zvuk, není černý, faststart). Když neprojde, render se
jednou zopakuje, pak vrátí českou zprávu (žádná výjimka do tváře studentky). Před renderem odhad místa a času (odhad).

Úhel: stupně, kladný = po směru hodinových ručiček (horní konec telefonu se nakloní doprava). Pillow točí opačně, proto -uhel.
Pillow, numpy, ffmpeg studia (v PATH jako u render.py). Python 3.9.
"""
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import kontrola_videa
from .nahrad import nahrad

# ------------------------------------------------------------------ limity a výchozí hodnoty
SLIDE_3_4 = (1080, 1440)            # výchozí (Marcela 3. 12. 2026)
SLIDE_4_5 = (1080, 1350)            # na přání
VELIKOSTI_SLIDU = (SLIDE_3_4, SLIDE_4_5)
NEJDELSI_VIDEO_S = 60.0             # Instagram, video v karuselu (etapa 0)
NEJKRATSI_VIDEO_S = 0.5
FPS = 30
CRF = 18
ZVUK_KBPS = 160
DOZNENI_S = 0.3                     # posledních 0,3 s zvuku se ztlumí
DOBEH_VETY_S = 0.2                  # po posledním slově věty ještě kousek ticha, ať slovo není useknuté

# telefon (poměry k šířce těla, vlastní tvar podle popisu ve PLAN-KARUSEL-Z-REELU, etapa 5)
SUPERSAMPLING = 4                   # kreslí se 4x větší a pak zmenší (hladké hrany)
POMER_VYSKY = 2.06
POLOMER_TELA = 0.16
RAMECEK = 0.03                      # od vnější hrany těla k displeji
LEM = 0.012                         # ocelový lem kolem černého těla
OSTROVEK = (0.30, 0.08)             # ostrůvek kamery (šířka, výška)
OSTROVEK_ODSAZENI = 0.022           # od horní hrany displeje
PRESAH_TLACITEK = 0.012             # o kolik boční tlačítka vyčnívají
PRESAH_VIDEA = 2                    # px: video je o kousek větší než díra v rámu, ať u hrany není mezera
UHEL = 4.0
STIN_PRUHLEDNOST = 0.45
STIN_ROZMAZANI = 0.05               # z šířky telefonu
STIN_POSUN = (0.02, 0.03)           # dolů vpravo, z šířky telefonu

# odhad velikosti a času: OVĚŘENO 4. 12. 2026 na Macu Marcely, reel 1080x1920 (vysledky-testu/2026-12-04_karusel-etapa-5.md):
# úryvek 2,95 Mbit/s a 0,28 až 0,38 s práce na 1 s videa, telefon 1,4 Mbit/s a 0,49 až 0,65 s (včetně kontroly); tady s rezervou
MBIT_S = {"uryvek": 3.5, "telefon": 1.8}     # video + zvuk, Mbit za sekundu slidu
RENDER_NA_S = {"uryvek": 0.40, "telefon": 0.70}   # vteřin práce na vteřinu slidu (Mac s Apple čipem)
POMALY_POCITAC = 3.0                # NEOVĚŘENO: starší notebook nebo Windows bez grafiky, odhad horní hranice
REZERVA_MB = 50


# ------------------------------------------------------------------ drobnosti
def _sude(x):
    x = int(round(x))
    return x if x % 2 == 0 else x + 1


def _cas(s):
    return "%d:%02d" % divmod(int(round(max(0.0, float(s)))), 60)


def _mb(b):
    return b / 1e6


def _obrazek(pozadi):
    """Pozadí slidu jako RGB obrázek (PIL nebo cesta)."""
    if isinstance(pozadi, Image.Image):
        return pozadi.convert("RGB")
    with Image.open(pozadi) as im:
        return im.convert("RGB")


def _zaobleny(velikost, polomer, ss=SUPERSAMPLING):
    """Maska (L) zaobleného obdélníku, kreslená ss-krát větší a zmenšená (hladký okraj)."""
    w, h = velikost
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=max(0, polomer * ss), fill=255)
    return m.resize((w, h), Image.LANCZOS) if ss > 1 else m


# ------------------------------------------------------------------ telefon
def _rozmery(sirka):
    W = _sude(max(60, sirka))
    H = _sude(W * POMER_VYSKY)
    ram = max(2, int(round(W * RAMECEK)))
    pres = max(2, int(round(W * PRESAH_TLACITEK)))
    R = W * POLOMER_TELA
    platno = (W + 2 * pres, H)
    D = _sude(math.ceil(math.hypot(*platno)) + 4)       # čtverec, do kterého se vejde telefon v každém náklonu
    return {"W": W, "H": H, "ram": ram, "pres": pres, "R": R, "platno": platno, "D": D,
            "displej": {"w": W - 2 * ram, "h": H - 2 * ram, "polomer": max(1.0, R - ram), "x": ram, "y": ram}}


def _ocel(w, h):
    """Ocelový přechod (světlo vlevo nahoře, tmavší vpravo dole, odlesk u krajů)."""
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    v = 150 - 45 * (0.6 * x + 0.4 * y) + 40 * np.exp(-((x - 0.06) / 0.05) ** 2) + 25 * np.exp(-((x - 0.95) / 0.04) ** 2)
    v = np.clip(v, 0, 255)
    rgb = np.stack([v, v + 2, v + 7], axis=-1).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgb, "RGB")


def _kresli_4x(r, displej):
    """Rovný telefon ve 4násobné velikosti: (telefon RGBA, rám RGBA s průhlednou dírou místo displeje)."""
    s = SUPERSAMPLING
    W, H, ram, pres, R = r["W"] * s, r["H"] * s, r["ram"] * s, r["pres"] * s, r["R"] * s
    cw, ch = r["platno"][0] * s, r["platno"][1] * s
    x0 = pres                                           # levá hrana těla
    zaklad = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(zaklad)
    ocel = _ocel(cw, ch)
    # boční tlačítka: 3 vlevo (akční, hlasitost nahoru a dolů), 1 vpravo (zapnutí)
    tl = Image.new("L", (cw, ch), 0)
    dt = ImageDraw.Draw(tl)
    tloustka = pres * 2.2
    for (y, delka, vlevo) in ((0.200, 0.040, True), (0.265, 0.075, True), (0.355, 0.075, True), (0.290, 0.110, False)):
        yy, dd = y * H, delka * H
        if vlevo:
            dt.rounded_rectangle((0, yy, tloustka, yy + dd), radius=pres, fill=255)
        else:
            dt.rounded_rectangle((cw - tloustka, yy, cw - 1, yy + dd), radius=pres, fill=255)
    zaklad.paste(ocel, (0, 0), tl)
    # ocelový lem, uvnitř černé tělo
    telo = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(telo).rounded_rectangle((x0, 0, x0 + W - 1, H - 1), radius=R, fill=255)
    zaklad.paste(ocel, (0, 0), telo)
    lem = max(1, int(round(r["W"] * LEM * s)))
    d.rounded_rectangle((x0 + lem, lem, x0 + W - 1 - lem, H - 1 - lem), radius=max(1, R - lem), fill=(10, 10, 12, 255))
    # displej
    dw, dh, dr = r["displej"]["w"] * s, r["displej"]["h"] * s, r["displej"]["polomer"] * s
    dx, dy = x0 + ram, ram
    maska_displeje = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(maska_displeje).rounded_rectangle((dx, dy, dx + dw - 1, dy + dh - 1), radius=dr, fill=255)
    telefon = zaklad.copy()
    if displej is not None:
        obsah = ImageOps.fit(_obrazek(displej), (dw, dh), Image.LANCZOS)
    else:                                               # tmavý displej, jemný přechod
        g = np.linspace(24, 11, dh, dtype=np.float32)[:, None, None] * np.ones((1, dw, 1), np.float32)
        obsah = Image.fromarray(np.concatenate([g, g, g + 3], axis=2).clip(0, 255).astype(np.uint8), "RGB")
    plocha = Image.new("RGB", (cw, ch))
    plocha.paste(obsah, (dx, dy))
    telefon.paste(plocha, (0, 0), maska_displeje)
    rram = zaklad.copy()
    rram.putalpha(ImageChops.multiply(rram.getchannel("A"), ImageOps.invert(maska_displeje)))
    # ostrůvek kamery (na obou vrstvách: zakryje video)
    ow, oh = r["W"] * OSTROVEK[0] * s, r["W"] * OSTROVEK[1] * s
    ox, oy = x0 + (W - ow) / 2, dy + r["W"] * OSTROVEK_ODSAZENI * s
    cocka = oh * 0.28
    cx, cy = ox + ow - oh / 2, oy + oh / 2
    for vrstva in (telefon, rram):
        dv = ImageDraw.Draw(vrstva)
        dv.rounded_rectangle((ox, oy, ox + ow, oy + oh), radius=oh / 2, fill=(0, 0, 0, 255))
        dv.ellipse((cx - cocka, cy - cocka, cx + cocka, cy + cocka), fill=(26, 30, 42, 255))
        dv.ellipse((cx - cocka * 0.35, cy - cocka * 0.55, cx + cocka * 0.05, cy - cocka * 0.15), fill=(70, 80, 105, 255))
    return telefon, rram


def _do_ctverce(obr4, r, uhel):
    """Vloží rovný 4x obrázek doprostřed čtverce D (střed telefonu = střed čtverce), natočí a zmenší na D x D."""
    s, D = SUPERSAMPLING, r["D"]
    ctverec = Image.new("RGBA", (D * s, D * s), (0, 0, 0, 0))
    ctverec.paste(obr4, ((D * s - obr4.width) // 2, (D * s - obr4.height) // 2))
    if uhel:
        ctverec = ctverec.rotate(-uhel, resample=Image.BICUBIC)
    return ctverec.resize((D, D), Image.LANCZOS)


def kresli_telefon(sirka, displej=None, uhel=0.0):
    """Nakreslí telefon široký `sirka` px (tělo bez tlačítek).

    displej: obrázek (PIL nebo cesta), který se ořízne na tvar displeje (nic se nedeformuje); None = tmavý displej.
    uhel: náklon ve stupních (kladný po směru hodinových ručiček).
    Vrátí slovník: telefon (RGBA, celý telefon), ram (RGBA, displej je průhledná díra; ostrůvek a tlačítka zůstávají),
    oba jako čtverec D x D se středem telefonu přesně uprostřed (střed displeje = střed čtverce), dál ctverec (D),
    sirka, vyska (tělo), uhel, displej (w, h, polomer, x, y: rovný displej, x a y od levého horního rohu těla)."""
    r = _rozmery(sirka)
    t4, r4 = _kresli_4x(r, displej)
    return {"telefon": _do_ctverce(t4, r, uhel), "ram": _do_ctverce(r4, r, uhel), "ctverec": r["D"],
            "sirka": r["W"], "vyska": r["H"], "uhel": float(uhel), "displej": dict(r["displej"]), "_displej": displej}


def poloz_telefon(pozadi, telefon, stred, uhel=UHEL):
    """Položí telefon na pozadí slidu: natočí o `uhel`, přidá měkký stín (dolů vpravo) a vloží tak, aby střed telefonu
    byl na `stred` (x, y v px slidu). telefon = slovník z kresli_telefon, nebo jen šířka v px.

    Vrátí (RGB obrázek slidu, geometrie). geometrie: xy (levý horní roh čtverce telefonu na slidu, smí být záporný),
    ctverec (D), stred (skutečný střed telefonu a displeje), uhel, sirka, vyska, displej (w, h, polomer), ram (RGBA
    vrstva rámu ve stejném čtverci, pro video), obrys (x0, y0, x1, y1 telefonu na slidu, pro rozvržení textu)."""
    if not isinstance(telefon, dict):
        telefon = kresli_telefon(int(telefon), None, uhel)
    elif abs(telefon.get("uhel", 0.0) - uhel) > 1e-6:
        telefon = kresli_telefon(telefon["sirka"], telefon.get("_displej"), uhel)
    slide = _obrazek(pozadi).convert("RGBA")
    D = telefon["ctverec"]
    x, y = int(round(stred[0] - D / 2)), int(round(stred[1] - D / 2))
    W = telefon["sirka"]
    # stín: tvar telefonu, černý, 45 %, rozmazaný, posunutý dolů vpravo
    alfa = telefon["telefon"].getchannel("A").point(lambda v: int(v * STIN_PRUHLEDNOST))
    vrstva = Image.new("L", slide.size, 0)
    vrstva.paste(alfa, (x + int(round(W * STIN_POSUN[0])), y + int(round(W * STIN_POSUN[1]))))
    vrstva = vrstva.filter(ImageFilter.GaussianBlur(max(1.0, W * STIN_ROZMAZANI)))
    stin = Image.new("RGBA", slide.size, (0, 0, 0, 0))
    stin.putalpha(vrstva)
    slide = Image.alpha_composite(slide, stin)
    nahore = Image.new("RGBA", slide.size, (0, 0, 0, 0))
    nahore.paste(telefon["telefon"], (x, y))
    slide = Image.alpha_composite(slide, nahore)
    bb = telefon["telefon"].getchannel("A").getbbox() or (0, 0, D, D)
    geo = {"xy": (x, y), "ctverec": D, "stred": (x + D / 2, y + D / 2), "uhel": float(uhel), "sirka": W,
           "vyska": telefon["vyska"], "displej": dict(telefon["displej"]), "ram": telefon["ram"],
           "obrys": (x + bb[0], y + bb[1], x + bb[2], y + bb[3])}
    return slide.convert("RGB"), geo


# ------------------------------------------------------------------ věty
def _vety(vety):
    if isinstance(vety, dict):
        vety = vety.get("vety") or []
    return sorted((v for v in vety or [] if v.get("do") is not None), key=lambda v: v["od"])


def konec_na_vete(vety, od, nejvic=NEJDELSI_VIDEO_S, dobeh=DOBEH_VETY_S):
    """Konec úryvku na konci věty: nejpozdější konec věty, který se od `od` vejde do `nejvic` s (nikdy přes 60 s).
    vety = seznam z karusel.vety_reelu (nebo vety.json). Za posledním slovem se přidá `dobeh`, ale nikdy do další věty.
    Když se nevejde ani první věta, vrátí od + limit (useknutí uprostřed věty je pak nutné)."""
    limit = min(float(nejvic), NEJDELSI_VIDEO_S)
    vs = _vety(vety)
    nejlepsi = None
    for i, v in enumerate(vs):
        if v["do"] <= od + 0.3:
            continue
        konec = v["do"] + dobeh
        if i + 1 < len(vs) and vs[i + 1]["od"] > v["do"]:
            konec = min(konec, vs[i + 1]["od"])
        elif i + 1 < len(vs):
            konec = v["do"]
        if konec - od <= limit + 1e-6:
            nejlepsi = konec
    return round(nejlepsi if nejlepsi is not None else od + limit, 3)


def zacatek_na_vete(vety, t, predstih=0.1):
    """Začátek úryvku na začátku věty: věta, ve které je čas t (nebo první po něm), kousek před prvním slovem."""
    vs = _vety(vety)
    for i, v in enumerate(vs):
        if v["do"] > t:
            zac = v["od"] - predstih
            if i > 0:
                zac = max(zac, vs[i - 1]["do"])
            return round(max(0.0, zac), 3)
    return round(max(0.0, t), 3)


# ------------------------------------------------------------------ odhad místa a času
def odhad(delka_s, druh="telefon", slozka=None):
    """Odhad před renderem: velikost souboru a doba práce, plus volné místo na disku (když je dána složka).
    Vrátí slovník: delka_s, velikost_mb, cas_s (rychlý Mac), cas_s_nejvic (pomalejší počítač, NEOVĚŘENO),
    volne_mb (nebo None), misto_ok, zprava (česky, pro studentku)."""
    delka = max(0.0, min(float(delka_s), NEJDELSI_VIDEO_S))
    druh = druh if druh in MBIT_S else "telefon"
    velikost = delka * MBIT_S[druh] / 8.0
    cas = max(2.0, delka * RENDER_NA_S[druh] + 1.5)
    volne, ok = None, True
    if slozka is not None:
        p = Path(slozka)
        while not p.exists() and p != p.parent:
            p = p.parent
        try:
            volne = _mb(shutil.disk_usage(str(p)).free)
            ok = volne >= 2 * velikost + REZERVA_MB
        except OSError:
            volne = None

    def kdy(s):
        if s < 90:
            return "%d vteřin" % max(5, int(math.ceil(s / 5.0) * 5))
        m = int(math.ceil(s / 60.0))
        return "%d %s" % (m, "minuty" if m < 5 else "minut")

    zprava = "Video slide dlouhý %s: soubor asi %d MB, výroba asi %s (na pomalejším počítači až %s)." % (
        _cas(delka), max(1, int(round(velikost))), kdy(cas), kdy(cas * POMALY_POCITAC))
    if not ok:
        zprava += " Na disku je volných jen %d MB, potřeba je asi %d MB. Uvolni místo a zkus to znovu." % (
            int(volne), int(2 * velikost + REZERVA_MB))
    return {"delka_s": round(delka, 2), "velikost_mb": round(velikost, 1), "cas_s": round(cas, 1),
            "cas_s_nejvic": round(cas * POMALY_POCITAC, 1), "volne_mb": None if volne is None else round(volne),
            "misto_ok": ok, "zprava": zprava}


# ------------------------------------------------------------------ ffmpeg a kontrola
def _spust(args, limit):
    try:
        p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin"] + [str(a) for a in args], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=limit)
        return p.returncode == 0, (p.stderr or "").strip()[-600:]
    except subprocess.TimeoutExpired:
        return False, "vypršel čas"
    except OSError as e:
        return False, str(e)


def _precti(mp4):
    try:
        return kontrola_videa.precti(mp4)
    except (subprocess.CalledProcessError, OSError, ValueError):
        return None


def _snimek(mp4, t, sirka=None):
    """Jeden snímek jako RGB obrázek (ffmpeg ho jen vytáhne, uloží Pillow)."""
    info = _precti(mp4)
    if not info or not info.get("video"):
        return None
    w, h = info["video"]["sirka"], info["video"]["vyska"]
    if sirka:
        w, h = sirka, _sude(h * sirka / float(w))
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", "%.3f" % max(0.0, t), "-i", str(mp4), "-frames:v", "1",
                            "-vf", "scale=%d:%d" % (w, h), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if p.returncode != 0 or len(p.stdout) < w * h * 3:
        return None
    return Image.frombytes("RGB", (w, h), p.stdout[:w * h * 3])


def _faststart(mp4):
    """Je hlavička (moov) před daty (mdat)? Projde jen nejvyšší úroveň souboru."""
    try:
        with open(mp4, "rb") as f:
            velikost = os.fstat(f.fileno()).st_size
            pos = 0
            while pos + 8 <= velikost:
                f.seek(pos)
                hl = f.read(16)
                n, typ = int.from_bytes(hl[:4], "big"), hl[4:8]
                if n == 1:
                    n = int.from_bytes(hl[8:16], "big")
                elif n == 0:
                    n = velikost - pos
                if typ == b"moov":
                    return True
                if typ == b"mdat":
                    return False
                if n < 8:
                    return False
                pos += n
    except OSError:
        pass
    return False


def zkontroluj(mp4, sirka, vyska, delka, zvuk):
    """Kontrola hotového video slidu. Vrátí seznam problémů česky (prázdný = v pořádku)."""
    p = Path(mp4)
    if not p.exists() or p.stat().st_size < 1000:
        return ["soubor nevznikl"]
    info = _precti(p)
    if not info or not info.get("video"):
        return ["soubor nejde přečíst jako video"]
    v, chyby = info["video"], []
    if (v["sirka"], v["vyska"]) != (sirka, vyska):
        chyby.append("video má velikost %dx%d místo %dx%d" % (v["sirka"], v["vyska"], sirka, vyska))
    if v["kodek"] != "h264" or v["pix_fmt"] != "yuv420p":
        chyby.append("video není v obvyklém formátu pro Instagram")
    if abs(info["delka_s"] - delka) > 0.15:
        chyby.append("video má %.2f s místo %.2f s" % (info["delka_s"], delka))
    if info["delka_s"] > NEJDELSI_VIDEO_S + 0.05:
        chyby.append("video je delší než 60 s")
    if zvuk and not info.get("zvuk"):
        chyby.append("chybí zvuk")
    if not _faststart(p):
        chyby.append("video by se na Instagramu spouštělo pomalu")
    cerne = 0
    for t in (delka * 0.25, delka * 0.75):
        s = _snimek(p, t, sirka=96)
        if s is None:
            continue
        a = np.asarray(s.convert("L"), dtype=np.float32)
        if a.mean() < 10 and a.std() < 4:
            cerne += 1
    if cerne == 2:
        chyby.append("video je celé černé")
    return chyby


def _sloz(vystup, pozadi, videa, delka, zvuk_z, sirka, vyska, navrch=(), obrazky=None):
    """Složí video slide z vrstev a po chybě ho jednou zopakuje. Obecné pro úryvek, telefon i budoucí koláž
    (víc videí vedle sebe = víc položek ve `videa`).

    pozadi: cesta k PNG slidu. videa: seznam {soubor, od, retez, x, y}: retez = filtry od vstupu videa k RGBA vrstvě,
    x a y = poloha pro overlay. obrazky: {jméno: PNG} statické obrázky, které řetězec použije jako {jméno} (např. maska
    tvaru). navrch: seznam {png, x, y} statických vrstev nad videem (rám telefonu). zvuk_z: index videa, jehož zvuk se
    použije, nebo None. Vrátí (ok, problémy, pokusů, čas renderu v s)."""
    vystup = Path(vystup)
    vystup.parent.mkdir(parents=True, exist_ok=True)
    docasny = vystup.with_name(vystup.stem + ".rozpracovane.mp4")
    staticky = ["-loop", "1", "-framerate", FPS, "-t", "%.3f" % delka, "-i"]
    args, n = staticky + [pozadi], 1
    for v in videa:
        args += ["-ss", "%.3f" % v["od"], "-t", "%.3f" % delka, "-i", v["soubor"]]
    n += len(videa)
    stitky = {}
    for jmeno, png in (obrazky or {}).items():
        args += staticky + [png]
        stitky[jmeno] = "[%d:v]" % n
        n += 1
    graf, posledni = ["[0:v]format=gbrp,setsar=1[s0]"], "s0"
    for i, v in enumerate(videa, 1):
        graf.append("[%d:v]%s[v%d]" % (i, v["retez"].format(**stitky), i))
        graf.append("[%s][v%d]overlay=x=%s:y=%s:format=gbrp:eof_action=repeat[s%d]" % (posledni, i, v["x"], v["y"], i))
        posledni = "s%d" % i
    for j, vr in enumerate(navrch):
        args += staticky + [vr["png"]]
        graf.append("[%d:v]format=rgba[n%d]" % (n, j))
        graf.append("[%s][n%d]overlay=x=%s:y=%s:format=gbrp[t%d]" % (posledni, j, vr["x"], vr["y"], j))
        posledni, n = "t%d" % j, n + 1
    graf.append("[%s]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[ven]" % posledni)
    args += ["-filter_complex", ";".join(graf), "-map", "[ven]"]
    if zvuk_z is not None:
        st = max(0.0, delka - DOZNENI_S)
        args += ["-map", "%d:a:0" % (zvuk_z + 1), "-af", "afade=t=out:st=%.3f:d=%.3f" % (st, min(DOZNENI_S, delka)),
                 "-c:a", "aac", "-b:a", "%dk" % ZVUK_KBPS, "-ar", "48000"]
    args += ["-t", "%.3f" % delka, "-r", FPS, "-c:v", "libx264", "-preset", "medium", "-crf", CRF, "-pix_fmt", "yuv420p",
             "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
             "-movflags", "+faststart", "-f", "mp4", docasny]
    limit = max(180, int(delka * 20))
    problemy, t0 = [], time.monotonic()
    for pokus in (1, 2):
        ok, chyba = _spust(args, limit)
        if ok:
            problemy = zkontroluj(docasny, sirka, vyska, delka, zvuk_z is not None)
        else:
            posl = chyba.splitlines()[-1][:160] if chyba else ""
            problemy = ["výroba videa skončila chybou" + (" (%s)" % posl if posl else "")]
        if not problemy:
            try:
                nahrad(docasny, vystup)                 # na Windows počká, když starý slide drží přehrávač
                return True, [], pokus, time.monotonic() - t0
            except OSError:
                problemy = ["starý soubor %s má otevřený jiný program, zavři ho" % vystup.name]
    if docasny.exists():
        docasny.unlink()                                # jen náš nepovedený mezivýsledek, ne soubor studentky
    return False, problemy, 2, time.monotonic() - t0


def _priprav(reel_mp4, od, do, pozadi, vystup, druh):
    """Společná příprava: údaje o reelu, délka úryvku (nejvýš 60 s), pozadí, místo na disku.
    Vrátí (podklady, None), nebo (None, výsledek s českou zprávou)."""
    vysl = {"ok": False, "soubor": str(vystup), "druh": druh}
    reel = Path(reel_mp4)
    info = _precti(reel) if reel.exists() else None
    if not info or not info.get("video"):
        vysl["zprava"] = "Video reelu se nenašlo nebo ho nejde přečíst: %s." % reel.name
        return None, vysl
    od = max(0.0, float(od))
    do = min(float(do), info["delka_s"])
    zkraceno = do - od > NEJDELSI_VIDEO_S
    if zkraceno:
        do = od + NEJDELSI_VIDEO_S
    delka = round(do - od, 3)
    if delka < NEJKRATSI_VIDEO_S:
        vysl["zprava"] = "Úryvek je moc krátký (%.1f s). Vyber delší kousek reelu." % max(0.0, delka)
        return None, vysl
    try:
        slide = _obrazek(pozadi)
    except (OSError, ValueError):
        vysl["zprava"] = "Obrázek slidu se nepodařilo otevřít. Nakresli slide znovu."
        return None, vysl
    if slide.width % 2 or slide.height % 2:
        vysl["zprava"] = "Slide má lichou velikost (%dx%d), video potřebuje sudou. Nakresli slide znovu." % slide.size
        return None, vysl
    o = odhad(delka, druh, Path(vystup).parent)
    if not o["misto_ok"]:
        vysl.update({"zprava": o["zprava"], "odhad": o})
        return None, vysl
    return {"info": info, "od": od, "delka": delka, "slide": slide, "odhad": o, "zkraceno": zkraceno}, None


def _vstup_reelu(info):
    """Začátek řetězce reelu: HDR z iPhonu na běžné barvy (stejně jako pracovní kopie), 30 snímků/s."""
    v = info["video"]
    hdr = kontrola_videa.filtr_hdr(v) + "," if v.get("hdr") and kontrola_videa.umi_hdr() else ""
    return hdr + "fps=%d" % FPS


def _vysledek(ok, problemy, pokusu, trvani, vystup, p, zvuk, druh):
    vysl = {"ok": ok, "soubor": str(vystup), "druh": druh, "delka_s": p["delka"], "sirka": p["slide"].width,
            "vyska": p["slide"].height, "zvuk": zvuk, "pokusu": pokusu, "cas_renderu_s": round(trvani, 1),
            "odhad": p["odhad"], "zkraceno_na_60": p["zkraceno"]}
    if ok:
        vysl["velikost_mb"] = round(_mb(Path(vystup).stat().st_size), 1)
        vysl["zprava"] = "Video slide je hotový: %s, %s, %.0f MB%s." % (
            Path(vystup).name, _cas(p["delka"]), max(1.0, vysl["velikost_mb"]),
            ", zkrácený na 60 s (víc Instagram v karuselu nedovolí)" if p["zkraceno"] else "")
    else:
        vysl["problemy"] = problemy
        vysl["zprava"] = ("Video slide se nepodařilo vyrobit ani na druhý pokus (%s). Zkus to prosím znovu. Když to "
                          "nepomůže, pošli hlášení o problému." % "; ".join(problemy))
    return vysl


# ------------------------------------------------------------------ úryvek reelu v okně slidu
def video_uryvek(reel_mp4, od, do, pozadi, okno, vystup, polomer=0, zvuk=True, svisle=0.5):
    """Video slide: úryvek reelu (od, do v s) hraje v okně okno=(x, y, w, h) slidu `pozadi` (obrázek nebo cesta).
    Video se ořízne na tvar okna (nic se nedeformuje), polomer > 0 zaoblí rohy. svisle: kterou část výšky reelu ořez
    nechá, když je okno širší než reel (0 = horní, 0,5 = střed, 1 = dolní; hlava bývá nahoře). Zvuk úryvku (zvuk=True) končí
    ztlumením posledních 0,3 s. Délka nejvýš 60 s. Vrátí slovník: ok, soubor, druh, delka_s, sirka, vyska, zvuk,
    pokusu, cas_renderu_s, velikost_mb, odhad, zkraceno_na_60, zprava (česky); při chybě ok=False, problemy, zprava."""
    p, chyba = _priprav(reel_mp4, od, do, pozadi, vystup, "uryvek")
    if chyba:
        return chyba
    x, y, w, h = (int(round(c)) for c in okno)
    sw, sh = p["slide"].size
    if w < 16 or h < 16 or x < 0 or y < 0 or x + w > sw or y + h > sh:
        return {"ok": False, "soubor": str(vystup), "druh": "uryvek",
                "zprava": "Okno pro video (%d, %d, %dx%d) se nevejde do slidu %dx%d." % (x, y, w, h, sw, sh)}
    polomer = max(0.0, min(float(polomer), min(w, h) / 2.0))
    ma_zvuk = bool(zvuk and p["info"].get("zvuk"))
    svisle = max(0.0, min(1.0, float(svisle)))
    retez = ("%s,scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,crop=%d:%d:(iw-ow)/2:(ih-oh)*%.3f,"
             "setsar=1,format=rgba") % (_vstup_reelu(p["info"]), w, h, w, h, svisle)
    with tempfile.TemporaryDirectory(prefix="karusel-video-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        p["slide"].save(tmp / "pozadi.png")
        obrazky = {}
        if polomer > 0:
            _zaobleny((w, h), polomer).save(tmp / "maska.png")
            obrazky["maska"] = tmp / "maska.png"
            retez += "[vu];{maska}format=gray,scale=%d:%d[mu];[vu][mu]alphamerge" % (w, h)
        ok, problemy, pokusu, trvani = _sloz(vystup, tmp / "pozadi.png",
                                             [{"soubor": reel_mp4, "od": p["od"], "retez": retez, "x": x, "y": y}],
                                             p["delka"], 0 if ma_zvuk else None, sw, sh, obrazky=obrazky)
    vysl = _vysledek(ok, problemy, pokusu, trvani, vystup, p, ma_zvuk, "uryvek")
    vysl["okno"] = (x, y, w, h)
    return vysl


# ------------------------------------------------------------------ telefon s hrajícím reelem
def video_telefon(reel_mp4, od, do, pozadi, stred, sirka_telefonu, uhel, vystup, zvuk=True):
    """Video slide: na pozadí slidu leží telefon (šířka těla sirka_telefonu, střed `stred`, náklon `uhel` ve stupních)
    a v jeho displeji hraje úryvek reelu. Reel se ořízne na tvar displeje, nakreslí 2x větší, natočí o stejný úhel jako
    telefon, zmenší (čisté hrany) a položí přesně do displeje; navrch jde rám telefonu, takže rohy a ostrůvek zakryjí
    okraje videa. Zvuk a výsledek jako video_uryvek, navíc geometrie (z poloz_telefon, bez obrázku rámu)."""
    p, chyba = _priprav(reel_mp4, od, do, pozadi, vystup, "telefon")
    if chyba:
        return chyba
    slide, geo = poloz_telefon(p["slide"], int(sirka_telefonu), stred, uhel)
    sw, sh = slide.size
    D, dis = geo["ctverec"], geo["displej"]
    b = PRESAH_VIDEA
    vw, vh = 2 * (dis["w"] + 2 * b), 2 * (dis["h"] + 2 * b)      # 2x větší, s malým přesahem pod rám
    ma_zvuk = bool(zvuk and p["info"].get("zvuk"))
    # ořez na tvar displeje (2x), zaoblené rohy maskou, natočit uprostřed čtverce 2D, zmenšit na D (= čtverec rámu)
    retez = ("%s,scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,crop=%d:%d,setsar=1,format=rgba[vt];"
             "{maska}format=gray[mt];[vt][mt]alphamerge,format=rgba,"
             "rotate=a=%.8f:ow=%d:oh=%d:c=black@0:bilinear=1,scale=%d:%d:flags=area") % (
        _vstup_reelu(p["info"]), vw, vh, vw, vh, math.radians(uhel), 2 * D, 2 * D, D, D)
    x, y = geo["xy"]
    with tempfile.TemporaryDirectory(prefix="karusel-video-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        slide.save(tmp / "pozadi.png")
        geo["ram"].save(tmp / "ram.png")
        _zaobleny((vw, vh), 2 * (dis["polomer"] + b)).save(tmp / "maska.png")
        ok, problemy, pokusu, trvani = _sloz(vystup, tmp / "pozadi.png",
                                             [{"soubor": reel_mp4, "od": p["od"], "retez": retez, "x": x, "y": y}],
                                             p["delka"], 0 if ma_zvuk else None, sw, sh,
                                             navrch=[{"png": tmp / "ram.png", "x": x, "y": y}],
                                             obrazky={"maska": tmp / "maska.png"})
    vysl = _vysledek(ok, problemy, pokusu, trvani, vystup, p, ma_zvuk, "telefon")
    vysl["geometrie"] = {k: v for k, v in geo.items() if k != "ram"}
    return vysl


# ------------------------------------------------------------------ plakát (statický obrázek do přehledu a náhledu)
def plakat(mp4, vystup_jpg, cas=None):
    """Statický obrázek video slidu (JPG) do přehledu a náhledu. cas = sekunda snímku (výchozí 0,5 s od začátku,
    u kratšího videa polovina). Vrátí slovník: ok, soubor, cas_s, zprava."""
    info = _precti(mp4) if Path(mp4).exists() else None
    if not info or not info.get("video"):
        return {"ok": False, "soubor": str(vystup_jpg), "zprava": "Video slide se nenašel, obrázek k němu nejde udělat."}
    t = min(0.5, info["delka_s"] / 2.0) if cas is None else max(0.0, min(float(cas), info["delka_s"] - 0.05))
    snimek = _snimek(mp4, t)
    if snimek is None:
        return {"ok": False, "soubor": str(vystup_jpg), "zprava": "Z videa se nepodařilo vytáhnout obrázek."}
    Path(vystup_jpg).parent.mkdir(parents=True, exist_ok=True)
    snimek.save(str(vystup_jpg), "JPEG", quality=92, optimize=True)
    return {"ok": True, "soubor": str(vystup_jpg), "cas_s": round(t, 3), "zprava": "Obrázek k video slidu je hotový."}
