"""Náhled karuselu (etapa 6): místní stránka, kde zákaznice listuje slidy jako na Instagramu.

Spuštění: STUDIO karusel nahled --reel <složka> [--verze n] [--neotvirat]
Bere složku <reel>/VYSTUP/karusel-<n>/ (výchozí nejnovější, která má karusel.json):
  karusel.json   {"verze":1, "pomer":"3:4", "sirka":1080, "vyska":1440,
                  "slidy":[{"cislo":1, "soubor":"slide-01.jpg", "plakat":null, "druh":"obrazek"},
                           {"cislo":2, "soubor":"slide-02.mp4", "plakat":"slide-02.jpg", "druh":"video"}],
                  "klicove_slovo":"STUDIO"}
  slide-NN.jpg / slide-NN.mp4 (+ plakát), popisek.txt, pred-zverejnenim.txt, prehled.jpg

Server poslouchá jen na tomhle počítači (127.0.0.1) a vydá jen soubory slidů z karuselu (seznam z karusel.json, nic
jiného ze složky) a písma studia. Videa umí po kouscích (Range), aby v Safari šlo přetáčet. Nic nezapisuje: ani do reelu,
ani do PRACOVNI/stav.json. Příkaz běží, dokud je stránka otevřená (po zavření ještě chvíli, kdyby ji znovu načetla).
Jen standardní knihovna, Python 3.9.
"""
import argparse
import json
import mimetypes
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .cesty import PISMA
from .hlaseni import Krok

STRANKA_SOUBOR = Path(__file__).with_name("karusel_nahled.html")
LIMIT_S = 2 * 3600                  # nejdéle tak dlouho příkaz běží
PO_ZAVRENI_S = 30                   # po zavření stránky ještě tak dlouho počká, kdyby ji znovu načetla
BEZ_ZIVOTA_S = 120                  # stránka se ozývá každých 20 s; když mlčí tak dlouho, je zavřená
BLOK = 256 * 1024
VZOR_VERZE = re.compile(r"^karusel-(\d+)$")
DRUHY = ("obrazek", "video")
TYPY = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".mp4": "video/mp4",
        ".mov": "video/quicktime", ".ttf": "font/ttf", ".otf": "font/otf", ".woff2": "font/woff2"}


class ChybaKaruselu(Exception):
    """Karusel nejde ukázat. Text je česky pro hlášení, udelej je další krok."""

    def __init__(self, text, udelej):
        super().__init__(text)
        self.text, self.udelej = text, udelej


# ------------------------------------------------------------------ verze a data
def verze_karuselu(reel):
    """Všechny verze karuselu v reelu: [(n, složka)] seřazené od nejstarší. Jen složky karusel-<číslo> s karusel.json."""
    vystup = Path(reel) / "VYSTUP"
    out = []
    if vystup.is_dir():
        for p in vystup.iterdir():
            m = VZOR_VERZE.match(p.name)
            if m and p.is_dir() and (p / "karusel.json").is_file():
                out.append((int(m.group(1)), p))
    return sorted(out)


def najdi_verzi(reel, verze=None):
    """Složka karuselu: zadaná verze, jinak nejnovější (nejvyšší číslo). Vyhodí ChybaKaruselu."""
    vse = verze_karuselu(reel)
    if not vse:
        raise ChybaKaruselu("karusel v tomhle reelu ještě není nakreslený.",
                            "nejdřív nakresli slidy (STUDIO karusel nakresli --reel \"%s\")." % reel)
    if verze is None:
        return vse[-1]
    for n, p in vse:
        if n == int(verze):
            return n, p
    raise ChybaKaruselu("verze %d karuselu neexistuje (jsou: %s)." % (int(verze), ", ".join(str(n) for n, _ in vse)),
                        "spusť náhled bez --verze (nejnovější), nebo s číslem, které existuje.")


def _bezpecne_jmeno(jmeno):
    """Jméno souboru přímo ve složce karuselu: žádné lomítko, žádné „..“, nic skrytého."""
    return (isinstance(jmeno, str) and jmeno and "/" not in jmeno and "\\" not in jmeno and jmeno not in (".", "..")
            and not jmeno.startswith(".") and ":" not in jmeno and "\x00" not in jmeno)


def _cele(x, vychozi):
    try:
        return int(x)
    except (TypeError, ValueError):
        return vychozi


def nacti_karusel(slozka, n=None):
    """Data pro stránku: tvar, slidy s adresami, popisek, klíčové slovo, chybějící soubory. Vyhodí ChybaKaruselu."""
    slozka = Path(slozka)
    try:
        k = json.loads((slozka / "karusel.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise ChybaKaruselu("popis karuselu (karusel.json) nejde přečíst: %s." % str(e)[:80],
                            "nakresli karusel znovu (nová verze), tahle zůstane, jak je.")
    if not isinstance(k, dict) or not isinstance(k.get("slidy"), list) or not k["slidy"]:
        raise ChybaKaruselu("popis karuselu (karusel.json) nemá žádné slidy.", "nakresli karusel znovu (nová verze).")
    try:
        sirka, vyska = int(k.get("sirka") or 1080), int(k.get("vyska") or 1440)
    except (TypeError, ValueError):
        sirka, vyska = 1080, 1440
    if sirka <= 0 or vyska <= 0:
        sirka, vyska = 1080, 1440
    slidy, povolene, chybi = [], set(), []
    for i, s in enumerate(sorted((x for x in k["slidy"] if isinstance(x, dict)), key=lambda x: _cele(x.get("cislo"), 0)), 1):
        cislo = _cele(s.get("cislo"), i) or i
        druh = s.get("druh") if s.get("druh") in DRUHY else ("video" if str(s.get("soubor", "")).lower().endswith((".mp4", ".mov")) else "obrazek")
        soubor = s.get("soubor") if _bezpecne_jmeno(s.get("soubor")) else None
        plakat = s.get("plakat") if _bezpecne_jmeno(s.get("plakat")) else None
        ok = bool(soubor) and (slozka / soubor).is_file()
        if ok:
            povolene.add(soubor)
        else:
            chybi.append(cislo)
        if plakat and (slozka / plakat).is_file():
            povolene.add(plakat)
        else:
            plakat = None
        slidy.append({"cislo": cislo, "druh": druh, "src": ("/soubor/" + soubor) if ok else None,
                      "plakat": ("/soubor/" + plakat) if plakat else None})
    popisek = ""
    if (slozka / "popisek.txt").is_file():
        try:
            popisek = (slozka / "popisek.txt").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            popisek = ""
    if (slozka / "prehled.jpg").is_file():
        povolene.add("prehled.jpg")
    if n is None:
        m = VZOR_VERZE.match(slozka.name)
        n = int(m.group(1)) if m else None
    return {"verze": n, "pomer": str(k.get("pomer") or "%d:%d" % (sirka, vyska)), "sirka": sirka, "vyska": vyska,
            "slidy": slidy, "popisek": popisek, "klicove_slovo": str(k.get("klicove_slovo") or ""), "chybi": chybi,
            "_povolene": sorted(povolene)}


def stranka(data, nazev):
    """HTML stránky náhledu s daty vloženými jako JSON."""
    html = STRANKA_SOUBOR.read_text(encoding="utf-8")
    verejna = {k: v for k, v in data.items() if not k.startswith("_")}
    verejna["nazev"] = nazev
    return (html.replace("__NAZEV__", nazev.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
            .replace("__DATA__", json.dumps(verejna, ensure_ascii=False).replace("</", "<\\/")))


# ------------------------------------------------------------------ server
def _rozsah(hlavicka, velikost):
    """Hlavička Range -> (od, do) včetně, None = celý soubor, False = nesplnitelné (416). Bere jen první rozsah."""
    if not hlavicka:
        return None
    h = hlavicka.strip()
    if not h.lower().startswith("bytes="):
        return None
    prvni = h[6:].split(",")[0].strip()
    a, pomlcka, b = prvni.partition("-")
    a, b = a.strip(), b.strip()
    if not pomlcka or (not a and not b) or (a and not a.isdigit()) or (b and not b.isdigit()):
        return None                                   # nečitelná hlavička: pošle se celý soubor (podle RFC 9110)
    if velikost == 0:
        return False
    if not a:                                         # posledních b bajtů
        delka = int(b)
        if delka == 0:
            return False
        return max(0, velikost - delka), velikost - 1
    od = int(a)
    do = min(int(b), velikost - 1) if b else velikost - 1
    if od >= velikost or od > do:
        return False
    return od, do


class _Handler(BaseHTTPRequestHandler):
    server_version = "ReelStudioKarusel/1"

    def log_message(self, fmt, *args):
        pass

    def _posli(self, kod, telo, typ="application/json; charset=utf-8", hlavicky=None, bez_tela=False):
        self.send_response(kod)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(telo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (hlavicky or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not bez_tela:
            try:
                self.wfile.write(telo)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _cesta(self):
        return urlsplit(self.path).path

    def _najdi_soubor(self):
        """Cesta k povolenému souboru, nebo None. /soubor/<jméno ze seznamu>, /pisma/<písmo studia>."""
        cesta = self._cesta()
        s = self.server
        for predpona, slozka, povolene in (("/soubor/", s.slozka, s.povolene), ("/pisma/", s.pisma, None)):
            if not cesta.startswith(predpona) or slozka is None:
                continue
            jmeno = unquote(cesta[len(predpona):])
            if not _bezpecne_jmeno(jmeno):
                return None
            if povolene is not None and jmeno not in povolene:
                return None
            if povolene is None and Path(jmeno).suffix.lower() not in (".ttf", ".otf", ".woff2"):
                return None
            soubor = slozka / jmeno
            try:
                if soubor.resolve().parent != slozka.resolve() or not soubor.is_file():
                    return None
            except OSError:
                return None
            return soubor
        return None

    def do_HEAD(self):
        self._get(bez_tela=True)

    def do_GET(self):
        self._get(bez_tela=False)

    def _get(self, bez_tela):
        s = self.server
        s.zivot = time.time()
        cesta = self._cesta()
        if cesta in ("/", "/index.html", "/nahled.html"):
            s.zavreno_v = None
            self._posli(200, s.html.encode("utf-8"), "text/html; charset=utf-8", bez_tela=bez_tela)
            return
        if cesta == "/zije":
            s.zavreno_v = None
            self._posli(200, b'{"ok":true}', bez_tela=bez_tela)
            return
        soubor = self._najdi_soubor()
        if soubor is None:
            self._posli(404, b'{"chyba":"neni"}', bez_tela=bez_tela)
            return
        self._soubor(soubor, bez_tela)

    def _soubor(self, soubor, bez_tela):
        try:
            velikost = soubor.stat().st_size
        except OSError:
            self._posli(404, b'{"chyba":"neni"}', bez_tela=bez_tela)
            return
        typ = TYPY.get(soubor.suffix.lower()) or mimetypes.guess_type(soubor.name)[0] or "application/octet-stream"
        r = _rozsah(self.headers.get("Range"), velikost)
        if r is False:
            self._posli(416, b"", "text/plain", {"Content-Range": "bytes */%d" % velikost, "Accept-Ranges": "bytes"},
                        bez_tela=bez_tela)
            return
        od, do = r if r else (0, velikost - 1)
        delka = max(0, do - od + 1)
        self.send_response(206 if r else 200)
        self.send_header("Content-Type", typ)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(delka))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if r:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (od, do, velikost))
        self.end_headers()
        if bez_tela or delka == 0:
            return
        try:
            with open(str(soubor), "rb") as f:
                f.seek(od)
                zbyva = delka
                while zbyva > 0:
                    blok = f.read(min(BLOK, zbyva))
                    if not blok:
                        break
                    self.wfile.write(blok)
                    zbyva -= len(blok)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        s = self.server
        delka = int(self.headers.get("Content-Length", 0) or 0)
        if delka:
            self.rfile.read(min(delka, 4096))
        cesta = self._cesta()
        if cesta == "/zavreno":
            s.zavreno_v = time.time()
            self._posli(200, b'{"ok":true}')
        elif cesta == "/zije":
            s.zivot, s.zavreno_v = time.time(), None
            self._posli(200, b'{"ok":true}')
        else:
            self._posli(404, b'{"chyba":"neni"}')


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, slozka, html, povolene, port=0, pisma=None):
        super().__init__(("127.0.0.1", port), _Handler)
        self.slozka = Path(slozka)
        self.html = html
        self.povolene = set(povolene)
        self.pisma = Path(pisma) if pisma is not None else (PISMA if PISMA.is_dir() else None)
        self.zavreno_v, self.zivot = None, None

    @property
    def adresa(self):
        return "http://127.0.0.1:%d/" % self.server_address[1]

    def zavrena(self, ted=None):
        """Je stránka zavřená? (po zavření uplynulo PO_ZAVRENI_S, nebo se dlouho neozvala)"""
        ted = ted or time.time()
        if self.zavreno_v and ted - self.zavreno_v > PO_ZAVRENI_S:
            return True
        return bool(self.zivot and ted - self.zivot > BEZ_ZIVOTA_S)


def _nazev_reelu(reel):
    try:
        stav = json.loads((Path(reel) / "PRACOVNI" / "stav.json").read_text(encoding="utf-8"))
        return stav.get("nazev") or Path(reel).name
    except (OSError, ValueError):
        return Path(reel).name


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["nahled"]:
        argv = argv[1:]
    p = argparse.ArgumentParser(prog="STUDIO karusel nahled", description="Náhled karuselu v prohlížeči")
    p.add_argument("--reel", required=True)
    p.add_argument("--verze", type=int, help="číslo verze karuselu (výchozí nejnovější)")
    p.add_argument("--neotvirat", "--bez-prohlizece", dest="neotvirat", action="store_true",
                   help="neotvírat prohlížeč (Claude stránku otevře sám)")
    p.add_argument("--port", type=int, default=0, help="port serveru (0 = náhodný volný)")
    p.add_argument("--cekat", type=int, default=LIMIT_S, help="nejdéle kolik sekund náhled běží")
    a = p.parse_args(argv)
    reel = Path(a.reel).expanduser()
    k = Krok("Karusel, náhled")
    if not reel.is_dir():
        k.cervena("složka reelu %s neexistuje." % reel, "zkontroluj cestu ke složce reelu.")
        return k.kod()
    try:
        n, slozka = najdi_verzi(reel, a.verze)
        data = nacti_karusel(slozka, n)
    except ChybaKaruselu as e:
        k.cervena(e.text, e.udelej)
        return k.kod()
    if len(data["chybi"]) == len(data["slidy"]):
        k.cervena("ve složce %s nejsou soubory slidů." % slozka.name, "nakresli karusel znovu (nová verze).")
        return k.kod()
    server = Server(slozka, stranka(data, _nazev_reelu(reel)), data["_povolene"], a.port)
    vlakno = threading.Thread(target=server.serve_forever, daemon=True)
    vlakno.start()
    print("STATUS karusel-nahled READY %s" % server.adresa, flush=True)
    if data["chybi"]:
        k.info("Chybí soubor u slidu %s, v náhledu je místo něj prázdné pole." % ", ".join(str(c) for c in data["chybi"]))
    k.info("Náhled karuselu (verze %s, %d slidů) běží na %s, jen na tomhle počítači. Příkaz skončí sám, až se stránka zavře."
           % (n, len(data["slidy"]), server.adresa))
    if not a.neotvirat:
        try:
            webbrowser.open(server.adresa)
        except Exception:  # noqa: BLE001  (bez prohlížeče náhled běží dál, adresa je ve výpisu)
            pass
    zacatek = time.time()
    try:
        while time.time() - zacatek < a.cekat and not server.zavrena():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    k.zelena("náhled zavřený (verze %s, %d slidů, složka %s)." % (n, len(data["slidy"]), slozka),
             "zeptej se, jestli chce něco změnit (stačí číslo slidu a co s ním), nebo je karusel hotový.")
    return k.kod()


if __name__ == "__main__":
    sys.exit(main())
