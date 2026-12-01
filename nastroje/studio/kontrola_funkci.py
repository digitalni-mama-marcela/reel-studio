"""Zkouška skutečných funkcí při instalaci: umí studio na TOMHLE počítači opravdu pracovat se soubory?

Proč: knihovny jdou načíst a instalace vypadá zeleně, ale první skutečná práce se souborem spadne (cesta s diakritikou,
zamčený soubor, chybějící písmo). Tak to bylo u Smart App Control i u uživatelské složky C:\\Users\\Žofka. Tahle zkouška
dělá v malém totéž, co reel: najde obličej, uloží obrázek do složky s diakritikou, vykreslí písmo s háčky, zakóduje
krátké video přes ffmpeg a načte model masky. Trvá pár sekund a neposílá nic ven.

Spuštění (dělá to příprava sama): python -m studio.kontrola_funkci
Poslední řádek výstupu je `ZKOUSKA-FUNKCI ` a JSON se seznamem zkoušek: [{"zkouska", "ok", "detail"}].
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PREDPONA = "ZKOUSKA-FUNKCI "
TEXT_S_HACKY = "Příliš žluťoučký kůň úpěl ďábelské ódy"
SLOZKA_S_DIAKRITIKOU = "zkouška ěščřžýáíé"


def _slozka_dat():
    return Path(os.environ.get("REEL_STUDIO_DATA") or tempfile.gettempdir())


def zkouska_obliceje():
    import numpy as np
    from .nativni import kaskada_obliceje
    kaskada = kaskada_obliceje()
    kaskada.detectMultiScale(np.zeros((160, 160), np.uint8), scaleFactor=1.1, minNeighbors=6)
    return "hledání obličeje se načetlo"


def zkouska_obrazku(slozka):
    import cv2
    import numpy as np
    from PIL import Image
    from .nativni import zapis_obrazek
    obraz = np.zeros((24, 32, 3), np.uint8)
    obraz[:, :, 1] = 180
    cil = slozka / "obrázek ěščř.png"
    zapis_obrazek(cil, obraz)
    zpet = cv2.imdecode(np.frombuffer(cil.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if zpet is None or zpet.shape != obraz.shape:
        raise RuntimeError("obrázek se zapsal, ale nejde přečíst zpět")
    pil = slozka / "pillow ěščř.png"
    Image.new("RGB", (8, 8), (10, 20, 30)).save(pil)
    with Image.open(pil) as im:
        im.load()
    return "obrázky se ukládají a čtou i v cestě s diakritikou"


def zkouska_pisma():
    from PIL import Image, ImageDraw, ImageFont
    from .cesty import PISMA
    pisma = sorted(p for p in Path(PISMA).glob("*") if p.suffix.lower() in (".ttf", ".otf"))
    if not pisma:
        return "žádná písma ve složce pluginu, přeskočeno"
    font = ImageFont.truetype(str(pisma[0]), 32)
    ImageDraw.Draw(Image.new("RGB", (900, 60))).text((4, 4), TEXT_S_HACKY, font=font, fill=(255, 255, 255))
    return "písmo %s se načetlo a vykreslilo text s háčky" % pisma[0].name


def zkouska_ffmpeg(slozka):
    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    if not ff or not fp:
        raise RuntimeError("ffmpeg nebo ffprobe nejsou v PATH")
    video = slozka / "video ěščř.mp4"
    r = subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x284:rate=30", "-t", "0.4",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)],
                       capture_output=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0 or not video.is_file():
        raise RuntimeError("ffmpeg nezakódoval krátké video: %s" % (r.stderr or "").strip()[-200:])
    r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError("ffprobe nepřečetl krátké video: %s" % (r.stderr or "").strip()[-200:])
    return "ffmpeg zakóduje a přečte video v cestě s diakritikou"


def zkouska_masky():
    from . import maska
    chyba = maska.chyba_dostupnosti()
    if chyba:
        return "přeskočeno: %s" % chyba
    maska.nacti_model()
    return "model masky se načetl"


def zkousky():
    """Všechny zkoušky. Vrátí [{"zkouska", "ok", "detail"}]. Jedna selhaná zkouška nezastaví ostatní."""
    vysledky = []
    pracovni = Path(tempfile.mkdtemp(prefix="zkouska-", dir=str(_slozka_dat()))) / SLOZKA_S_DIAKRITIKOU
    try:
        pracovni.mkdir(parents=True)
        kroky = [("hledání obličeje", zkouska_obliceje),
                 ("obrázky v cestě s diakritikou", lambda: zkouska_obrazku(pracovni)),
                 ("písma s háčky", zkouska_pisma),
                 ("ffmpeg v cestě s diakritikou", lambda: zkouska_ffmpeg(pracovni)),
                 ("model masky", zkouska_masky)]
        for nazev, fn in kroky:
            try:
                vysledky.append({"zkouska": nazev, "ok": True, "detail": fn()})
            except Exception as e:  # noqa: BLE001
                vysledky.append({"zkouska": nazev, "ok": False, "detail": "%s: %s" % (type(e).__name__, str(e)[:300])})
    except OSError as e:
        vysledky.append({"zkouska": "pracovní složka", "ok": False, "detail": "%s: %s" % (type(e).__name__, str(e)[:300])})
    finally:
        shutil.rmtree(str(pracovni.parent), ignore_errors=True)
    return vysledky


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(PREDPONA + json.dumps(zkousky(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
