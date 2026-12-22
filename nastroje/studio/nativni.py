"""Soubory pro nativní knihovny (OpenCV, TFLite) v cestě s diakritikou.

Proč to je: na Windows čtou tyhle knihovny cestu k souboru starou funkcí fopen, která cestu čte v kódové stránce
Windows, ne v UTF-8. Cesta se znakem jako „č“ (C:\\Users\\Žofka\\...) se pak nenajde a knihovna buď mlčky vrátí prázdný
výsledek (cv2.CascadeClassifier, cv2.imwrite), nebo spadne. Python diakritiku v cestě umí všude, proto soubory čteme a
zapisujeme my a knihovně předáváme obsah, ne cestu.

Pravidlo pro celé studio: žádné volání cv2.imwrite, cv2.imread, cv2.VideoCapture, cv2.CascadeClassifier, cv2.dnn ani
Interpreter(model_path=...) s cestou mimo tenhle soubor. Hlídá to test_nativni.py.
"""
import os
import shutil
import tempfile
from pathlib import Path

NAZEV_KASKADY = "haarcascade_frontalface_default.xml"


def _jen_ascii(text):
    return all(ord(z) < 128 for z in str(text))


def _kaskada_z_pameti(cv2, soubor):
    """Načte kaskádu z obsahu souboru (cesta se knihovně vůbec nepředává). Vrátí kaskádu, nebo None."""
    try:
        fs = cv2.FileStorage(Path(soubor).read_text(encoding="utf-8"), cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY)
        k = cv2.CascadeClassifier()
        if fs.isOpened() and k.read(fs.getFirstTopLevelNode()) and not k.empty():
            return k
    except Exception:  # noqa: BLE001
        pass
    return None


def _kaskada_z_kopie(cv2, soubor):
    """Poslední záchrana: soubor se zkopíruje do složky bez diakritiky (veřejná složka Windows) a načte odtud."""
    nazev = Path(soubor).name
    kandidati = [os.environ.get("PUBLIC"), os.environ.get("ProgramData"),
                 (os.environ.get("SystemDrive") or "C:") + os.sep, tempfile.gettempdir()]
    for zaklad in kandidati:
        if not zaklad or not _jen_ascii(zaklad) or not os.path.isdir(zaklad):
            continue
        try:
            slozka = tempfile.mkdtemp(prefix="reel-studio-", dir=zaklad)
        except OSError:
            continue
        try:
            kopie = os.path.join(slozka, nazev)
            shutil.copyfile(str(soubor), kopie)
            k = cv2.CascadeClassifier(kopie)
            if not k.empty():
                return k
        except OSError:
            pass
        finally:
            shutil.rmtree(slozka, ignore_errors=True)
    return None


def kaskada_obliceje(nazev=NAZEV_KASKADY):
    """Kaskáda pro hledání obličeje (OpenCV Haar), načtená i tehdy, když je cesta k ní s diakritikou.
    nazev = jiná kaskáda z OpenCV, třeba „haarcascade_eye.xml“ (otevřené oči u návrhu obalu, 22. 12. 2026).

    Nejdřív obyčejně přes cestu (tak to funguje všude, kde je cesta v pořádku), pak z obsahu souboru, nakonec přes kopii
    v cestě bez diakritiky. Když nejde nic, spadne srozumitelně a hned, ne až při hledání (cv2.error "!empty()").
    """
    import cv2
    soubor = Path(cv2.data.haarcascades) / nazev
    k = cv2.CascadeClassifier(str(soubor))
    if not k.empty():
        return k
    k = _kaskada_z_pameti(cv2, soubor) or _kaskada_z_kopie(cv2, soubor)
    if k is None:
        raise RuntimeError("Nepodařilo se načíst soubor pro hledání obličeje (%s). Nejspíš kvůli znakům v cestě. "
                           "Pošli to Marcele i s tímto řádkem." % soubor)
    return k


def zapis_obrazek(cesta, obraz_bgr, parametry=None):
    """Uloží obrázek (pole BGR jako v OpenCV) na cestu s libovolnými znaky. Formát podle koncovky souboru.

    Na rozdíl od cv2.imwrite nevrací tiché False: když se obrázek nepodaří zakódovat nebo zapsat, vyhodí chybu.
    """
    import cv2
    cesta = Path(cesta)
    ok, data = cv2.imencode(cesta.suffix or ".png", obraz_bgr, list(parametry or []))
    if not ok:
        raise RuntimeError("Obrázek %s se nepodařilo zakódovat." % cesta.name)
    cesta.write_bytes(data.tobytes())


def model_bajty(cesta):
    """Obsah souboru s modelem pro Interpreter(model_content=...), ať se cesta knihovně nepředává."""
    return Path(cesta).read_bytes()
