"""Spouštěč studia. Jen standardní knihovna, běží na Pythonu 3.9 i novějším, na Macu i Windows.

Zákaznice ho nespouští napřímo. Claude volá spouštěč pro její systém. Ten si sám stáhne uv a Python 3.12
a pak spustí tenhle soubor:
  Mac:     sh "<plugin>/nastroje/spust.sh" <krok> ...
  Windows: powershell -NoProfile -ExecutionPolicy Bypass -File "<plugin>/nastroje/spust.ps1" <krok> ...

Co dělá:
  1. najde (nebo založí) prostředí studia MIMO složku Reely a mimo iCloud a OneDrive:
       Mac:     ~/Library/Application Support/ClaudeReelStudio
       Windows: %USERPROFILE%\\.claude-reel-studio (ne AppData, viz slozka_dat)
     V něm je uv, Python 3.12, knihovny (venv podle pozadavky.txt), ffmpeg a modely přepisu (HF_HOME).
     Nic se neinstaluje do systému a nechce to heslo ani práva správce.
  2. spustí krok studia: python -m studio <krok> ...  (kód je vedle tohoto souboru ve složce studio/)

Windows se Smart App Control (Inteligentní řízení aplikací):
  Ta ochrana pouští jen podepsané programy a ty, které zná cloud Microsoftu. Vlastní Python z uv a čerstvé verze
  knihoven nezná, takže je zablokuje. Studio ji NIKDY nevypíná. Spouštěč spust.ps1 pak místo uv použije podepsaný
  Python z python.org (jen pro jejího uživatele, bez hesla) a nastaví REEL_STUDIO_PODEPSANY_PYTHON. Tenhle soubor
  v tom případě založí prostředí přes `python -m venv` a pip, z pozadavky-sac-a.txt (knihovny staré aspoň půl roku),
  když ani ty Windows nepustí, z pozadavky-sac-b.txt (staré aspoň čtrnáct měsíců), a stahuje starší ffmpeg.
  Když nic nepomůže, zapíše diagnostika-windows.txt, kterou zákaznice pošle Marcele.

Kroky navíc (běží bez prostředí studia):
  priprava     připraví prostředí a ffmpeg, vyzkouší knihovny, vypíše zelenou nebo červenou
  kontrola     kontrola počítače (stejné parametry jako studio/kontrola_pocitace.py)
  aktualizace  zapne automatické aktualizace pluginu (aktualizace.py)
  cink         zvuk (studio/cink.py)
  knihovna     knihovna stylů v prohlížeči (studio/knihovna.py), uložení výběru použije styl v reelu sám
  model        stáhne model přepisu (asi 1,6 GB). --na-pozadi: stahuje dál sám, Claude hned pokračuje.
               --stav: jen řekne, jestli je stažený, nebo se stahuje.
  kde          vypíše cesty
Proměnná REEL_STUDIO_DATA přepíše složku s prostředím (pro zkoušky).
"""
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

TADY = Path(__file__).resolve().parent
POZADAVKY = TADY / "pozadavky.txt"
JE_WINDOWS = platform.system() == "Windows"
JE_MAC = platform.system() == "Darwin"
# Na Windows vždycky x64: přepis (ctranslate2) a maska (ai-edge-litert) nemají sestavení pro Windows na ARM.
PYTHON_VERZE = os.environ.get("REEL_STUDIO_PYTHON") or ("cpython-3.12-windows-x86_64-none" if JE_WINDOWS else "3.12")
HLAVICKA = {"User-Agent": "ReelStudio-DigitalniMamaMarcela/1.0"}

# Vlastní ffmpeg studia: pevné verze, kontrolní součty SHA-256 (OVĚŘENO 11. 11. 2026 ze zdrojů níž).
# Mac: sestavení Martina Riedla (odkaz z ffmpeg.org/download), podepsané a notarizované, s libx264 a HEVC.
# Windows: sestavení gyan.dev „essentials“ (odkaz z ffmpeg.org/download), zrcadlo na GitHubu GyanD/codexffmpeg.
FFMPEG_VERZE = "9.0.2"
_RIEDL = "https://ffmpeg.martin-riedl.de/download/macos/"
FFMPEG_ZDROJE = {
    "mac-arm64": [
        (_RIEDL + "arm64/1789931890_9.0.2/ffmpeg.zip",
         "c8ed4c4e6978a03c485edbfe4e0a5dc2380f8a30bba5150531b31b094492d924", {"ffmpeg": "ffmpeg"}),
        (_RIEDL + "arm64/1789931890_9.0.2/ffprobe.zip",
         "fcbe839537485eaee7a7a8bc5cbc0f90d53617e80943e8a5b2e31cb851197ea6", {"ffprobe": "ffprobe"}),
    ],
    "mac-x86_64": [
        (_RIEDL + "amd64/1789931006_9.0.2/ffmpeg.zip",
         "7c6b4125b191cbf773832dc51f424cf2b6bb7da43007d1e066f95909e47cacd4", {"ffmpeg": "ffmpeg"}),
        (_RIEDL + "amd64/1789931006_9.0.2/ffprobe.zip",
         "2322438ed2f6319a691291b247d09c69dcaa3a982460d1f269a7e1af335cfdfd", {"ffprobe": "ffprobe"}),
    ],
    "windows-x64": [
        ("https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-essentials_build.zip",
         "60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba",
         {"bin/ffmpeg.exe": "ffmpeg.exe", "bin/ffprobe.exe": "ffprobe.exe"}),
    ],
}
# Smart App Control: starší sestavení ffmpeg, která už vidělo hodně počítačů (cloud Microsoftu zná jejich otisk).
# Stejný zdroj a kontrolní součty jako výše (součet dává GitHub u každé přílohy vydání, 9.0.2 se shoduje s tím
# výše). Pořadí: nejdřív starší, nejnovější až nakonec. Jestli je Smart App Control pustí, NEOVĚŘENO (30. 11. 2026).
FFMPEG_SAC_VERZE = [
    ("8.1.1", "6f58ce889f59c311410f7d2b18895b33c03456463486f3b1ebc93d97a0f54541"),   # vydáno 4. 5. 2026
    ("8.0.1", "e2aaeaa0fdbc397d4794828086424d4aaa2102cef1fb6874f6ffd29c0b88b673"),   # vydáno 20. 11. 2025
]


def ffmpeg_sac_zdroje():
    """[(verze, [(url, součet, soubory)])] pro Windows: starší sestavení, na konec to hlavní."""
    vysledek = []
    for verze, soucet in FFMPEG_SAC_VERZE:
        url = "https://github.com/GyanD/codexffmpeg/releases/download/%s/ffmpeg-%s-essentials_build.zip" % (verze, verze)
        vysledek.append((verze, [(url, soucet, {"bin/ffmpeg.exe": "ffmpeg.exe", "bin/ffprobe.exe": "ffprobe.exe"})]))
    vysledek.append((FFMPEG_VERZE, FFMPEG_ZDROJE["windows-x64"]))
    return vysledek


# Ukázková videa knihovny stylů (Marcela 20. 11. 2026). Nejsou v pluginu, aby aktualizace zůstaly malé (ZIP pluginu
# 2,5 MB). Stáhnou se jednou do složky studia; nová sada = nová "verze" tady, staré se nechají být.
UKAZKY = {"verze": "1", "velikost": "asi 21 MB",
          "url": "https://github.com/digitalni-mama-marcela/reel-studio/releases/download/ukazky-1/ukazky-1.zip",
          "sha256": "d32eed06fb1c34571330f47fc0a043bebae9ce3dc282cb72bb925574adb45c69"}

VELIKOST_FFMPEG = {"mac-arm64": "asi 55 MB", "mac-x86_64": "asi 60 MB", "windows-x64": "asi 115 MB"}

# Knihovny, které musí jít načíst, jinak studio nepoběží (maska je volitelná, viz pozadavky.txt).
ZKOUSKA_KNIHOVEN = "import numpy, PIL, cv2, av, ctranslate2, faster_whisper; print('ok')"

MODEL_PREPISU = "turbo"            # stejný jako studio/prepis.py VYCHOZI_MODEL
# Stáhne model do HF_HOME (prostředí studia). Stejnou cestou si ho pak najde přepis, takže se nestahuje dvakrát.
# Když se stahování přeruší, další spuštění naváže (huggingface_hub si drží rozpracované soubory).
STAHNI_MODEL = ("import sys; from faster_whisper.utils import download_model; "
                "download_model(sys.argv[1]); print('MODEL OK')")
JE_MODEL = ("import os, sys; from faster_whisper.utils import download_model; "
            "p = download_model(sys.argv[1], local_files_only=True); "
            "sys.exit(0 if os.path.isfile(os.path.join(p, 'model.bin')) else 1)")


def slozka_dat():
    env = os.environ.get("REEL_STUDIO_DATA")
    if env:
        return Path(env)
    if JE_WINDOWS:
        # ne AppData: aplikace Claude na Windows je balíček (MSIX) a zápisy do AppData Windows potichu přesměruje
        # do AppData\Local\Packages\Claude_...\LocalCache (OVĚŘENO na notebooku Marcely 12. 11. 2026), viz spust.ps1
        return Path(os.environ.get("USERPROFILE") or str(Path.home())) / ".claude-reel-studio"
    if JE_MAC:
        return Path.home() / "Library" / "Application Support" / "ClaudeReelStudio"
    return Path.home() / ".claude-reel-studio"


def exe(nazev):
    return nazev + ".exe" if JE_WINDOWS else nazev


def python_ve_venv(venv):
    if JE_WINDOWS:
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def najdi_uv():
    """Nejdřív vlastní uv studia (ze spouštěče), pak uv v počítači."""
    kandidati = [os.environ.get("REEL_STUDIO_UV"), str(slozka_dat() / "uv" / exe("uv")), shutil.which("uv")]
    kandidati += [str(p) for p in (Path.home() / ".local" / "bin" / exe("uv"), Path("/opt/homebrew/bin/uv"),
                                   Path("/usr/local/bin/uv"))]
    for k in kandidati:
        if k and Path(k).is_file():
            return k
    return None


def uv_prostredi():
    """uv drží Python i mezipaměť ve složce studia a bere jen Python, který si stáhl sám."""
    env = dict(os.environ)
    data = slozka_dat()
    env.setdefault("UV_PYTHON_INSTALL_DIR", str(data / "python"))
    env.setdefault("UV_CACHE_DIR", str(data / "uv-cache"))
    env.setdefault("UV_PYTHON_PREFERENCE", "only-managed")
    env.setdefault("UV_NO_CONFIG", "1")
    return env


PODEPSANY_PYTHON_ENV = "REEL_STUDIO_PODEPSANY_PYTHON"   # nastaví spust.ps1, když jede přes podepsaný Python
SADY_SAC = ("a", "b")                                    # pozadavky-sac-a.txt (půl roku staré), -b (čtrnáct měsíců)
KNIHOVNY_SAC = ["numpy", "PIL", "cv2", "av", "ctranslate2", "tokenizers", "onnxruntime", "faster_whisper"]
KNIHOVNY_SAC_NEPOVINNE = ["ai_edge_litert"]              # text za hlavou: bez ní studio kreslí text před osobu
ZKOUSKA_SAC = ("import importlib, json, sys\n"
               "r = {}\n"
               "for m in sys.argv[1:]:\n"
               "    try:\n"
               "        importlib.import_module(m)\n"
               "    except Exception as e:\n"
               "        r[m] = type(e).__name__ + ': ' + str(e)\n"
               "print('ZKOUSKA-KNIHOVEN ' + json.dumps(r))")


def podepsany_python():
    """Cesta k podepsanému Pythonu z python.org, který zvolil spouštěč, nebo None (běžná cesta přes uv)."""
    return os.environ.get(PODEPSANY_PYTHON_ENV) or None


def rezim_sac():
    return podepsany_python() is not None


def sada_sac():
    """Která sada knihoven se právě zkouší: 'a', nebo 'b' (záloha, když Windows zablokoval i sadu A)."""
    try:
        sada = (slozka_dat() / "sac-sada.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return SADY_SAC[0]
    return sada if sada in SADY_SAC else SADY_SAC[0]


def dalsi_sada_sac():
    """Další sada knihoven, nebo None, když už je zkoušená poslední."""
    i = SADY_SAC.index(sada_sac())
    return SADY_SAC[i + 1] if i + 1 < len(SADY_SAC) else None


def zapis_sadu_sac(sada):
    slozka_dat().mkdir(parents=True, exist_ok=True)
    (slozka_dat() / "sac-sada.txt").write_text(sada, encoding="utf-8")


def pozadavky_soubor():
    if rezim_sac():
        return TADY / ("pozadavky-sac-%s.txt" % sada_sac())
    return POZADAVKY


def otisk_pozadavku():
    # Prostředí ze Smart App Control sady se po změně sady nebo cesty přestaví samo (jiná značka)
    return hashlib.sha256(pozadavky_soubor().read_bytes()).hexdigest()[:16] + ("-sac" if rezim_sac() else "")


def _nahrad(zdroj, cil, cekani_s=8.0):
    """os.replace, který na Windows chvíli počká, když čerstvý soubor drží antivirus nebo indexování (chyba 5 nebo 32).
    Totéž dělá studio/nahrad.py, start.py ale musí být samostatný."""
    konec = time.time() + cekani_s
    pauza = 0.05
    while True:
        try:
            os.replace(str(zdroj), str(cil))
            return
        except OSError as e:
            if not (isinstance(e, PermissionError) or getattr(e, "winerror", None) in (5, 32, 33)) or time.time() >= konec:
                raise
            time.sleep(pauza)
            pauza = min(pauza * 2, 1.0)


class ZamekPripravy:
    """Jedna příprava prostředí najednou. Když první instalace trvá déle, než Claude čeká na příkaz, Claude ji spustí
    znovu a dvě instalace do stejné složky si prostředí rozbijí. Druhá tedy počká, až první skončí. Zámek je soubor
    priprava.zamek, který živá příprava každých 10 s obnovuje; starší než minutu je opuštěný a převezme se."""

    def __init__(self, cekani_s=1200, zije_s=60, krok_s=3.0):
        self.cekani_s, self.zije_s, self.krok_s = cekani_s, zije_s, krok_s
        self.cesta = None
        self.vlastni = False
        self._konec = threading.Event()

    def __enter__(self):
        self.cesta = slozka_dat() / "priprava.zamek"
        try:
            self.cesta.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return self
        zacatek, vypsano = time.time(), False
        while True:
            try:
                os.close(os.open(str(self.cesta), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                self.vlastni = True
                break
            except FileExistsError:
                try:
                    stari = time.time() - self.cesta.stat().st_mtime
                except OSError:
                    continue                       # zámek mezitím zmizel, zkusí se znovu
                if stari > self.zije_s:
                    try:
                        self.cesta.unlink()        # opuštěný zámek po spadlé přípravě
                    except OSError:
                        pass
                    continue
                if time.time() - zacatek > self.cekani_s:
                    break                          # čekání má konec: jede se i bez zámku, ať nic nevisí věčně
                if not vypsano:
                    print("⏳ Jiná příprava studia právě běží (první instalace trvá několik minut). Počkám, až skončí.",
                          flush=True)
                    vypsano = True
                time.sleep(self.krok_s)
            except OSError:
                break                              # složku nejde zapsat: zámek se přeskočí, příprava si poradí sama
        if self.vlastni:
            threading.Thread(target=self._obnovuj, daemon=True).start()
        return self

    def _obnovuj(self):
        while not self._konec.wait(10):
            try:
                os.utime(str(self.cesta))
            except OSError:
                pass

    def __exit__(self, *_):
        self._konec.set()
        if self.vlastni:
            try:
                self.cesta.unlink()
            except OSError:
                pass
        return False


def drz_bdely():
    """Počítač se při dlouhé práci (přepis, stahování modelu, render) neuspí. Bez toho se práce na notebooku, od kterého
    zákaznice odešla, přeruší. Jen co se dá, nikdy nespadne a nic nevypisuje."""
    try:
        if JE_WINDOWS:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        elif platform.system() == "Darwin" and shutil.which("caffeinate"):
            subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


def spust_tiche(cmd, env=None, limit=None):
    try:
        v = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                           timeout=limit)
        return v.returncode, (v.stdout or "") + (v.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)


def posledni_radek(text):
    radky = [r for r in (text or "").strip().splitlines() if r.strip()]
    return (radky[-1] if radky else "bez hlášky")[:300]


def priprav_venv(tise=False):
    """Založí prostředí, když chybí nebo se změnily požadavky. Vrátí (python, zpráva, ok)."""
    data = slozka_dat()
    venv = data / "venv"
    znacka = data / "venv-pozadavky.txt"
    py = python_ve_venv(venv)
    if py.exists() and znacka.exists() and znacka.read_text(encoding="utf-8").strip() == otisk_pozadavku():
        return py, "Prostředí studia je připravené (%s)." % data, True
    if rezim_sac():
        return priprav_venv_podepsany(py, venv, znacka, tise)
    uv = najdi_uv()
    if not uv:
        return None, "Chybí nástroj uv. Spouštěč (spust.sh nebo spust.ps1) si ho stáhne sám.", False
    data.mkdir(parents=True, exist_ok=True)
    if not tise:
        print("⏳ Připravuju prostředí studia do %s (poprvé pár minut, stahují se knihovny)." % data, flush=True)
    env = uv_prostredi()
    kroky = [[uv, "venv", "--clear", "--python", PYTHON_VERZE, str(venv)],
             [uv, "pip", "install", "--python", str(py), "-r", str(POZADAVKY)]]
    for cmd in kroky:
        kod, vystup = spust_tiche(cmd, env=env)
        if kod != 0:
            return None, "Příprava prostředí selhala: %s" % posledni_radek(vystup), False
    znacka.write_text(otisk_pozadavku(), encoding="utf-8")
    return py, "Prostředí studia je připravené (%s)." % data, True


def priprav_venv_podepsany(py, venv, znacka, tise=False):
    """Smart App Control: prostředí z podepsaného Pythonu (python -m venv) a pip, bez uv. Jen hotová sestavení
    (--only-binary), nic se nepřekládá. Seznam knihoven je zamčený a úplný (pozadavky-sac-*.txt), proto --no-deps."""
    data = slozka_dat()
    soubor = pozadavky_soubor()
    if not soubor.is_file():
        return None, "Chybí seznam knihoven %s." % soubor.name, False
    if not tise:
        print("⏳ Připravuju prostředí studia do %s (poprvé pár minut, stahují se knihovny, sada %s)." %
              (data, sada_sac().upper()), flush=True)
    env = dict(os.environ)
    env["PIP_CONFIG_FILE"] = os.devnull        # žádné cizí nastavení pipu
    env["PIP_NO_INPUT"] = "1"
    env["PYTHONUTF8"] = "1"
    kroky = [[podepsany_python(), "-m", "venv", "--clear", str(venv)],
             [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", ":all:",
              "--no-deps", "-r", str(soubor)]]
    for cmd in kroky:
        kod, vystup = spust_tiche(cmd, env=env)
        if kod != 0:
            return None, "Příprava prostředí selhala: %s" % posledni_radek(vystup), False
    znacka.write_text(otisk_pozadavku(), encoding="utf-8")
    return py, "Prostředí studia je připravené (%s)." % data, True


# ---------------------------------------------------------------- ffmpeg

def druh_pocitace():
    if JE_WINDOWS:
        return "windows-x64"
    if JE_MAC:
        arm = platform.machine().lower() in ("arm64", "aarch64")
        if not arm:   # Python pod Rosettou hlásí x86_64, čip je ale Apple
            arm = spust_tiche(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"])[1].strip() == "1"
        return "mac-arm64" if arm else "mac-x86_64"
    return None


def slozka_ffmpeg():
    return slozka_dat() / "ffmpeg"


def vlastni_ffmpeg():
    d = slozka_ffmpeg()
    return d / exe("ffmpeg"), d / exe("ffprobe")


def ffmpeg_jede(ffmpeg, ffprobe):
    """Spustí se oba programy? (Filtry a kodéry posuzuje ffmpeg_umi a kontrola počítače.)"""
    for p in (ffmpeg, ffprobe):
        if not p or not Path(p).is_file():
            return False
        kod, _ = spust_tiche([str(p), "-hide_banner", "-version"], limit=30)
        if kod != 0:
            return False
    return True


def ffmpeg_umi(ffmpeg, hdr=True):
    """Má tenhle ffmpeg všechno, co studio potřebuje? Stejná pravidla jako kontrola počítače.
    hdr=False: stačí bez převodu HDR (zscale, tonemap)."""
    if str(TADY) not in sys.path:
        sys.path.insert(0, str(TADY))
    try:
        from studio import kontrola_pocitace as k
    except Exception:  # noqa: BLE001
        return False
    filtry = spust_tiche([ffmpeg, "-hide_banner", "-filters"], limit=30)[1]
    dekodery = spust_tiche([ffmpeg, "-hide_banner", "-decoders"], limit=30)[1]
    kodery = spust_tiche([ffmpeg, "-hide_banner", "-encoders"], limit=30)[1]
    # zscale a tonemap převádí HDR z iPhonu (kontrola_videa.umi_hdr). ffmpeg z Homebrew je nemá (OVĚŘENO 24. 11. 2026),
    # tak si studio stáhne vlastní, jinak by HDR video skončilo červeně a příprava by nepomohla.
    navic = ["zscale", "tonemap"] if hdr else []
    return (all(k.ma_polozku(filtry, f) for f in k.POTREBNE_FILTRY + navic)
            and k.ma_polozku(dekodery, "hevc") and any(k.ma_polozku(kodery, x) for x in k.KODERY_H264))


def stahni(url, cil, pokusu=3):
    """Stáhne soubor. Nejdřív Python, když to nejde (třeba certifikáty), systémový curl. Vrátí True/False."""
    for pokus in range(1, pokusu + 1):
        try:
            pozadavek = urllib.request.Request(url, headers=HLAVICKA)
            with urllib.request.urlopen(pozadavek, timeout=60) as r, open(cil, "wb") as f:
                shutil.copyfileobj(r, f, 1024 * 1024)
            return True
        except Exception:  # noqa: BLE001
            curl = shutil.which("curl")
            if curl:
                kod, _ = spust_tiche([curl, "-fsSL", "--connect-timeout", "20", "--speed-limit", "1024",
                                      "--speed-time", "45", "-A", HLAVICKA["User-Agent"], "-o", str(cil), url])
                if kod == 0:
                    return True
        if pokus < pokusu:
            print("⏳ Stahování se nedokončilo, zkouším znovu (%d. pokus ze %d)." % (pokus + 1, pokusu), flush=True)
            time.sleep(3)
    return False


def sha256(soubor):
    h = hashlib.sha256()
    with open(soubor, "rb") as f:
        for kus in iter(lambda: f.read(1024 * 1024), b""):
            h.update(kus)
    return h.hexdigest()


def stahni_ffmpeg(druh, zdroje=None, verze=None):
    """Stáhne vlastní ffmpeg a ffprobe do složky studia. Vrátí (ok, zpráva).
    zdroje a verze: jiné sestavení než výchozí (Smart App Control zkouší starší)."""
    cil = slozka_ffmpeg()
    docasna = slozka_dat() / "ffmpeg.stahovani"
    verze = verze or FFMPEG_VERZE
    shutil.rmtree(docasna, ignore_errors=True)
    docasna.mkdir(parents=True, exist_ok=True)
    try:
        for i, (url, soucet, soubory) in enumerate(zdroje or FFMPEG_ZDROJE[druh]):
            archiv = docasna / ("balik-%d.zip" % i)
            if not stahni(url, archiv):
                return False, "ffmpeg se nepodařilo stáhnout (internet nebo server nedostupný)."
            if sha256(archiv) != soucet:
                return False, "Stažený ffmpeg neprošel kontrolním součtem, nepoužila jsem ho."
            with zipfile.ZipFile(archiv) as z:
                for clen in z.namelist():
                    for konec, jmeno in soubory.items():
                        if clen == konec or clen.endswith("/" + konec):
                            with z.open(clen) as zdroj, open(docasna / jmeno, "wb") as vystup:
                                shutil.copyfileobj(zdroj, vystup, 1024 * 1024)
            archiv.unlink()
        cil.mkdir(parents=True, exist_ok=True)
        for jmeno in (exe("ffmpeg"), exe("ffprobe")):
            zdroj = docasna / jmeno
            if not zdroj.exists():
                return False, "Ve staženém balíku chybí %s." % jmeno
            if not JE_WINDOWS:
                zdroj.chmod(zdroj.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            _nahrad(zdroj, cil / jmeno)
    finally:
        shutil.rmtree(docasna, ignore_errors=True)
    if not ffmpeg_jede_po_stazeni():
        return False, ("Stažený ffmpeg %s nejde spustit. Na Windows ho mohl zablokovat antivirus nebo "
                       "Smart App Control." % verze)
    return True, "ffmpeg %s je připravený (vlastní kopie studia)." % verze


# Čerstvě stažený program Windows nebo antivirus chvíli kontroluje a první spuštění může selhat, i když za pár
# vteřin půjde (OVĚŘENO na snímcích studentky 30. 11. 2026: stažený Python napoprvé nešel spustit, potom ano).
# Než se řekne „zablokováno“, počká se a zkusí to ještě. Skutečně zablokovaný soubor to jen o pár vteřin zdrží.
POKUSY_PO_STAZENI = 4
CEKANI_PO_STAZENI_S = 4.0


def ffmpeg_jede_po_stazeni():
    for pokus in range(POKUSY_PO_STAZENI):
        if ffmpeg_jede(*vlastni_ffmpeg()):
            return True
        if pokus < POKUSY_PO_STAZENI - 1:
            time.sleep(CEKANI_PO_STAZENI_S)
    return False


def stahni_ffmpeg_sac(druh, tise=False):
    """Smart App Control: ffmpeg.exe není podepsaný, projde jen sestavení, které zná cloud Microsoftu. Zkouší
    starší sestavení, každé musí jít spustit a umět všechno, co studio potřebuje. Vrátí (ok, zpráva)."""
    zpravy = []
    for verze, zdroje in ffmpeg_sac_zdroje():
        if not tise and zpravy:
            print("⏳ Windows tohle sestavení ffmpeg nepustil, zkouším starší (%s)." % verze, flush=True)
        ok, zprava = stahni_ffmpeg(druh, zdroje, verze)
        if ok and ffmpeg_umi(str(vlastni_ffmpeg()[0])):
            return True, zprava
        if ok:
            zprava = "ffmpeg %s běží, ale chybí mu něco, co studio potřebuje." % verze
        zpravy.append(zprava)
        shutil.rmtree(slozka_ffmpeg(), ignore_errors=True)
    if any("nejde spustit" in z for z in zpravy):
        return False, ("Windows nepustil žádné z ověřených sestavení ffmpeg (Smart App Control). Nic nevypínej. " +
                       zpravy[-1])
    return False, zpravy[-1]     # jiný důvod (třeba internet): řekne ho zpráva sama


def priprav_ffmpeg(tise=False):
    """Vlastní kopie studia, nebo ffmpeg z počítače, když umí všechno potřebné, jinak ho stáhne.
    Vrátí (ok, zpráva)."""
    if ffmpeg_jede(*vlastni_ffmpeg()):
        return True, "ffmpeg je připravený (vlastní kopie studia)."
    systemovy, systemovy_probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ffmpeg_jede(systemovy, systemovy_probe) and ffmpeg_umi(systemovy):
        return True, "ffmpeg je připravený (%s)." % systemovy
    druh = druh_pocitace()
    if druh not in FFMPEG_ZDROJE:
        return False, "Pro tenhle systém studio ffmpeg stáhnout neumí."
    if not tise:
        print("⏳ Stahuju ffmpeg, program na práci s videem (%s, jednou)." % VELIKOST_FFMPEG[druh], flush=True)
    if rezim_sac() and druh == "windows-x64":
        ok, zprava = stahni_ffmpeg_sac(druh, tise)
    else:
        ok, zprava = stahni_ffmpeg(druh)
    # Stažení se nepovedlo, ale ffmpeg v počítači umí všechno kromě HDR: studio jede s ním dál
    # a jen HDR video skončí červeně s radou spustit přípravu znovu (kontrola_videa.umi_hdr).
    if not ok and ffmpeg_jede(systemovy, systemovy_probe) and ffmpeg_umi(systemovy, hdr=False):
        return True, "ffmpeg je připravený (%s), jen HDR video z iPhonu zatím nepřevede: %s" % (systemovy, zprava)
    return ok, zprava


def slozka_ukazek():
    return slozka_dat() / "ukazky" / UKAZKY["verze"]


def priprav_ukazky(tise=False):
    """Stáhne ukázková videa knihovny stylů (jednou). Vrátí (ok, zpráva). Chyba nevadí: knihovna jde i bez videí."""
    cil = slozka_ukazek()
    if (cil / ".hotovo").is_file():
        return True, "Ukázky knihovny stylů jsou připravené."
    if not tise:
        print("⏳ Stahuju ukázky pro knihovnu stylů (%s, jednou)." % UKAZKY["velikost"], flush=True)
    docasna = cil.with_name(cil.name + ".stahovani")
    shutil.rmtree(docasna, ignore_errors=True)
    docasna.mkdir(parents=True, exist_ok=True)
    try:
        archiv = docasna / "ukazky.zip"
        if not stahni(UKAZKY["url"], archiv):
            return False, "Ukázky knihovny se nepodařilo stáhnout. Knihovna půjde i bez nich, zkusím to příště znovu."
        if sha256(archiv) != UKAZKY["sha256"]:
            return False, "Stažené ukázky neprošly kontrolním součtem, nepoužila jsem je. Zkusím to příště znovu."
        with zipfile.ZipFile(archiv) as z:
            for clen in z.namelist():
                jmeno = Path(clen).name
                if jmeno and not clen.endswith("/"):
                    with z.open(clen) as zdroj, open(docasna / jmeno, "wb") as vystup:
                        shutil.copyfileobj(zdroj, vystup, 1024 * 1024)
        archiv.unlink()
        (docasna / ".hotovo").write_text(UKAZKY["sha256"], encoding="utf-8")
        shutil.rmtree(cil, ignore_errors=True)
        _nahrad(docasna, cil)
        return True, "Ukázky knihovny stylů jsou připravené."
    except (OSError, zipfile.BadZipFile) as e:
        return False, "Ukázky knihovny se nepodařilo rozbalit (%s). Zkusím to příště znovu." % e
    finally:
        shutil.rmtree(docasna, ignore_errors=True)


def prostredi():
    env = dict(os.environ)
    data = slozka_dat()
    env.setdefault("HF_HOME", str(data / "modely"))           # modely přepisu mimo Reely (D3)
    env.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")           # stahování modelu nic dalšího neposílá
    if rezim_sac():
        # Rychlé stahování modelu (hf_xet) je nativní knihovna navíc, kterou by Smart App Control mohl zablokovat
        # (a pak by stahování 1,6 GB spadlo). Obyčejné stahování po HTTP stačí.
        env.setdefault("HF_HUB_DISABLE_XET", "1")
    env["PYTHONPATH"] = str(TADY) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"                                   # soubory i výstup ffmpegu v UTF-8 (jména s háčky, např. C:\Users\Žofka)
    env["REEL_STUDIO_DATA"] = str(data)
    if (slozka_ukazek() / ".hotovo").is_file():
        env["REEL_STUDIO_UKAZKY"] = str(slozka_ukazek())
    if vlastni_ffmpeg()[0].exists():                          # vlastní ffmpeg má přednost před systémovým
        env["PATH"] = str(slozka_ffmpeg()) + os.pathsep + env.get("PATH", "")
    return env


VADNE_KNIHOVNY = {}      # poslední zkouška pod Smart App Control: {knihovna: chyba}, pro diagnostiku


PREDPONA_ZKOUSKY = "ZKOUSKA-KNIHOVEN "


def vc_runtime_chybi():
    """Windows: chybí Microsoft Visual C++ (msvcp140.dll)? Tím se pozná, že knihovnu nezablokoval Smart App Control,
    jen chybí tohle. NEOVĚŘENO na čistém Windows 11: tipujeme podle souboru, nic podle toho nemažeme ani neblokujeme."""
    if not JE_WINDOWS:
        return False
    koren = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or "C:\\Windows"
    return not (Path(koren) / "System32" / "msvcp140.dll").is_file()


RADA_VC = (" Udělej: v PowerShellu spusť `winget install --id Microsoft.VCRedist.2015+.x64 -e`, "
           "pak Claude úplně zavři, znovu otevři a spusť přípravu znovu.")


def vadne_knihovny_sac(py):
    """Smart App Control: každá knihovna se zkouší zvlášť, ať je vidět všechno, co Windows nepustil.
    Vrátí ({povinná knihovna: chyba}, {nepovinná knihovna: chyba})."""
    kod, vystup = spust_tiche([str(py), "-c", ZKOUSKA_SAC] + KNIHOVNY_SAC + KNIHOVNY_SAC_NEPOVINNE,
                              env=prostredi(), limit=300)
    # Výsledek je na řádku s předponou: knihovny občas vypisují varování i po něm (OVĚŘENO na Macu: av a cv2
    # společně vypíšou objc varování), poslední řádek výstupu proto nestačí.
    radek = next((r for r in reversed((vystup or "").splitlines()) if r.startswith(PREDPONA_ZKOUSKY)), None)
    try:
        vsechny = json.loads(radek[len(PREDPONA_ZKOUSKY):])
    except (TypeError, ValueError):
        # Python se ani nespustil nebo spadl: všechno povinné je podezřelé
        return {m: "Python se nespustil: " + posledni_radek(vystup) for m in KNIHOVNY_SAC}, {}
    povinne = {m: t for m, t in vsechny.items() if m in KNIHOVNY_SAC}
    nepovinne = {m: t for m, t in vsechny.items() if m in KNIHOVNY_SAC_NEPOVINNE}
    return povinne, nepovinne


def zkus_knihovny(py):
    """Jdou knihovny opravdu načíst? Na Windows tady vyjde najevo chybějící knihovna Visual C++."""
    if rezim_sac():
        povinne, nepovinne = vadne_knihovny_sac(py)
        VADNE_KNIHOVNY.clear()
        VADNE_KNIHOVNY.update(povinne)
        VADNE_KNIHOVNY.update(nepovinne)
        if not povinne:
            if nepovinne:
                return True, ("Knihovny studia jdou načíst. Jen text za hlavou nepůjde (Windows ho blokuje), "
                              "studio ho kreslí před osobu.")
            return True, "Knihovny studia jdou načíst."
        prvni = povinne[sorted(povinne)[0]]
        zprava = "Knihovny studia nejdou načíst (%s): %s." % (", ".join(sorted(povinne)), prvni[:200])
        return False, zprava + (RADA_VC if vc_runtime_chybi() else "")
    kod, vystup = spust_tiche([str(py), "-c", ZKOUSKA_KNIHOVEN], env=prostredi(), limit=300)
    if kod == 0:
        return True, "Knihovny studia jdou načíst."
    rada = ""
    if JE_WINDOWS and "dll" in vystup.lower():
        rada = RADA_VC
    return False, "Knihovny studia nejdou načíst: %s.%s" % (posledni_radek(vystup), rada)


# Návratové kódy procesu, který spadl uvnitř nativní knihovny (Windows: přístup do paměti, přetečení zásobníku, fail-fast;
# Mac a Linux: signály SIGSEGV, SIGILL, SIGABRT, SIGBUS a jejich tvar přes shell)
KODY_PADU_KNIHOVNY = {3221225477, 3221225725, 3221226505, -1073741819, -1073741571, -1073740791,
                      -4, -6, -8, -11, 132, 134, 136, 138, 139}
PREDPONA_FUNKCI = "ZKOUSKA-FUNKCI "
SELHANE_FUNKCE = []      # poslední zkouška funkcí: [(zkouška, detail)], pro diagnostiku


def zkus_funkce(py):
    """Zkouška skutečných funkcí (studio/kontrola_funkci.py): najde se obličej, uloží obrázek a zakóduje video v cestě
    s diakritikou, načte se písmo a model masky. Knihovny totiž jdou načíst, i když první skutečná práce se souborem
    spadne. Vrátí (ok, zpráva). Nikdy nic nevypíná ani neblokuje, jen řekne, co nepůjde."""
    SELHANE_FUNKCE.clear()
    kod, vystup = spust_tiche([str(py), "-m", "studio.kontrola_funkci"], env=prostredi(), limit=300)
    radek = next((r for r in reversed((vystup or "").splitlines()) if r.startswith(PREDPONA_FUNKCI)), None)
    try:
        vysledky = json.loads(radek[len(PREDPONA_FUNKCI):])
    except (TypeError, ValueError):
        SELHANE_FUNKCE.append(("zkouška funkcí se nespustila", posledni_radek(vystup)))
        return False, "Zkouška funkcí se nespustila: %s." % posledni_radek(vystup)
    for v in vysledky:
        if not v.get("ok"):
            SELHANE_FUNKCE.append((v.get("zkouska", "?"), v.get("detail", "")))
    if not SELHANE_FUNKCE:
        return True, "Zkouška funkcí: vše v pořádku (%s)." % ", ".join(v["zkouska"] for v in vysledky)
    return False, "Zkouška funkcí: nepovedlo se %s." % "; ".join("%s (%s)" % (n, d[:160]) for n, d in SELHANE_FUNKCE)


def priprav(tise=False):
    """Prostředí + ffmpeg. Vrátí (python nebo None, [(ok, zpráva)], ok). Jedna příprava najednou (ZamekPripravy)."""
    with ZamekPripravy():
        return _priprav(tise)


def _priprav(tise=False):
    py, zprava, ok = priprav_venv(tise)
    zpravy = [(ok, zprava)]
    if not ok:
        return None, zpravy, False
    ff_ok, ff_zprava = priprav_ffmpeg(tise)
    zpravy.append((ff_ok, ff_zprava))
    return (py if ff_ok else None), zpravy, ff_ok


def vypis_zpravy(zpravy):
    for dilci_ok, zprava in zpravy:
        print(("✅ " if dilci_ok else "🔴 ") + zprava)


def zapis_diagnostiku(zpravy):
    """Soubor pro Marcelu, když příprava na Windows nevyšla: co je za počítač, jaký je Smart App Control, co a proč
    selhalo. Jsou v něm cesty z počítače (třeba jméno uživatele), žádná videa. Vrátí cestu, nebo None."""
    try:
        from studio import kontrola_pocitace as k
        sac = k.stav_smart_app_control()
    except Exception:  # noqa: BLE001
        sac = "nezjištěno"
    try:
        verze = (TADY / "VERZE.txt").read_text(encoding="utf-8").strip()
    except OSError:
        verze = "neznámá"
    radky = ["Diagnostika Claude Reel Studio (%s)" % time.strftime("%Y-%m-%d %H:%M"),
             "Verze: %s" % verze,
             "Systém: %s, %s" % (platform.platform(), platform.version()),
             "Procesor: %s (%s)" % (platform.processor() or "neznámý", platform.machine()),
             "Smart App Control: %s" % sac,
             "Podepsaný Python ze spouštěče: %s" % (podepsany_python() or "ne"),
             "Python, který jede: %s (%s)" % (sys.executable, sys.version.split()[0]),
             "Sada knihoven: %s" % (sada_sac() if rezim_sac() else "běžná"),
             "Chybí Visual C++ (msvcp140.dll): %s" % ("ano" if vc_runtime_chybi() else "ne"),
             "", "Zprávy přípravy:"]
    radky += ["%s %s" % ("OK " if o else "CHYBA", z) for o, z in zpravy]
    if SELHANE_FUNKCE:
        radky += ["", "Zkoušky funkcí, které selhaly:"] + ["%s: %s" % (n, d[:400]) for n, d in SELHANE_FUNKCE]
    if VADNE_KNIHOVNY:
        radky += ["", "Knihovny, které nejdou načíst:"] + ["%s: %s" % (m, t[:400]) for m, t in sorted(VADNE_KNIHOVNY.items())]
    try:
        cil = slozka_dat() / ("diagnostika-windows.txt" if (JE_WINDOWS or rezim_sac()) else "diagnostika.txt")
        cil.parent.mkdir(parents=True, exist_ok=True)
        cil.write_text("\n".join(radky) + "\n", encoding="utf-8")
        return cil
    except OSError:
        return None


def vypis_diagnostiku(cil):
    """Obsah diagnostiky se vypíše rovnou do výstupu. Aplikace Claude neotevře soubor mimo složku svého sezení (zákaznice
    to 1. 12. 2026 zkusila a viděla jen "This file is outside this session's folders"), takže soubor poslat nemůže.
    Claude text ukáže v odpovědi a zákaznice ho zkopíruje do e-mailu Marcele. Žádná videa v něm nejsou."""
    if not cil:
        return
    try:
        radky = Path(cil).read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    print("STATUS diagnostika: the lines between the two markers are what Marcela needs. Show them to the customer in your "
          "reply, in a code block, and tell her to copy them into her e-mail to Marcela. Do not ask her to find the file %s: "
          "the Claude app cannot open files outside its own folder." % Path(cil).name, flush=True)
    print("----- diagnostika -----")
    for r in radky[:80]:
        print(r[:300])
    print("----- konec diagnostiky -----", flush=True)


def priprava_krok():
    """Krok priprava: prostředí, ffmpeg a zkouška knihoven. Se Smart App Control, když Windows zablokuje soubory
    některé knihovny, se jednou zkusí starší sada knihoven (SADY_SAC). Nikdy se nic nevypíná."""
    py, zpravy, ok = priprav()
    vypis_zpravy(zpravy)
    while ok:
        k_ok, k_zprava = zkus_knihovny(py)
        print(("✅ " if k_ok else "🔴 ") + k_zprava)
        zpravy.append((k_ok, k_zprava))
        if k_ok:
            break
        ok = False
        dalsi = dalsi_sada_sac() if rezim_sac() else None
        if not dalsi or vc_runtime_chybi():
            break
        print("⏳ Windows nepouští některé nové soubory knihoven (ochrana Smart App Control). Nic vypínat "
              "nemusíš, zkouším starší, hodně rozšířené verze (sada %s)." % dalsi.upper(), flush=True)
        zapis_sadu_sac(dalsi)
        py, zpravy, ok = priprav()
        vypis_zpravy(zpravy)
    if ok:
        f_ok, f_zprava = zkus_funkce(py)
        print(("✅ " if f_ok else "⚠️ ") + f_zprava)
        if not f_ok:
            cil = zapis_diagnostiku(zpravy + [(False, f_zprava)])
            print("⚠️ Některý krok reelu na tomhle počítači nejspíš spadne. Nic nevypínej a nic v zabezpečení neměň. "
                  "Udělej: pošli Marcele soubor %s (údaje o počítači a o chybě, žádná videa); ostatní věci studia "
                  "jedou dál." % (cil or "diagnostika ze složky prostředí studia"))
            vypis_diagnostiku(cil)
        u_ok, u_zprava = priprav_ukazky()
        print(("✅ " if u_ok else "ℹ️ ") + u_zprava)
        print("✅ Příprava prostředí: hotovo.")
        return 0
    if rezim_sac():
        cil = zapis_diagnostiku(zpravy)
        print("🔴 Příprava se nepovedla. Nic nevypínej a nic v zabezpečení Windows neměň, i kdyby to bylo kvůli "
              "ochraně Smart App Control: studio s ní umí pracovat. Udělej: spusť přípravu ještě jednou. Když skončí "
              "stejně, pošli Marcele soubor %s (jsou v něm údaje o počítači a o chybě, žádná videa)." %
              (cil or "diagnostika-windows.txt ze složky prostředí studia"))
        vypis_diagnostiku(cil)
    elif not any("Udělej:" in z for _, z in zpravy):
        print("🔴 Příprava prostředí se nepovedla. Udělej: spusť přípravu znovu. Když to skončí stejně, "
              "pošli Marcele tenhle výpis.")
    return 1


def model_stav(py, nazev):
    """'hotovo', 'stahuje' (běží stahování na pozadí) nebo 'chybi'."""
    zamek = slozka_dat() / "modely" / "stahovani.pid"
    try:
        if bezi(int(zamek.read_text().strip())):
            return "stahuje"
    except (OSError, ValueError):
        pass
    kod, _ = spust_tiche([str(py), "-c", JE_MODEL, nazev], env=prostredi(), limit=120)
    return "hotovo" if kod == 0 else "chybi"


def bezi(pid):
    if JE_WINDOWS:
        kod, vystup = spust_tiche(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], limit=30)
        return kod == 0 and str(pid) in vystup
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def model(py, argv):
    """Krok model: stáhne model přepisu dopředu, aby první přepis nečekal."""
    nazev = MODEL_PREPISU
    if "--model" in argv and argv.index("--model") + 1 < len(argv):
        nazev = argv[argv.index("--model") + 1]
    stav = model_stav(py, nazev)
    print("STATUS model %s: %s" % (nazev, stav), flush=True)
    if stav == "hotovo":
        print("✅ Model přepisu je stažený.")
        return 0
    if stav == "stahuje":
        print("⏳ Model přepisu se pořád stahuje na pozadí. Přepis na něj případně počká.")
        return 0
    if "--stav" in argv:
        print("ℹ️ Model přepisu zatím stažený není. Stáhne se při prvním přepisu (asi 1,6 GB).")
        return 0
    slozka = slozka_dat() / "modely"
    slozka.mkdir(parents=True, exist_ok=True)
    if "--na-pozadi" in argv:
        log = open(slozka / "stahovani.log", "w", encoding="utf-8")
        volby = {}
        if JE_WINDOWS:   # bez okna a nezávisle na Claudovi, aby stahování běželo dál
            volby["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED, NEW_GROUP, NO_WINDOW
        else:
            volby["start_new_session"] = True
        proc = subprocess.Popen([str(py), "-c", STAHNI_MODEL, nazev], env=prostredi(), stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, close_fds=True, **volby)
        (slozka / "stahovani.pid").write_text(str(proc.pid))
        print("⏳ Model přepisu (asi 1,6 GB) se stahuje na pozadí. Můžeš normálně pokračovat.")
        return 0
    print("⏳ Stahuju model přepisu (asi 1,6 GB, jednou). Podle internetu to trvá pár minut.", flush=True)
    kod = subprocess.call([str(py), "-c", STAHNI_MODEL, nazev], env=prostredi())
    if kod == 0:
        print("✅ Model přepisu je stažený.")
        return 0
    print("🔴 Model přepisu se nestáhl. Udělej: zkontroluj internet a spusť krok znovu, co už se stáhlo, zůstává.")
    return 1


def spust_modul(nazev, argv):
    """Spustí skript, který běží jen na standardní knihovně, v tomhle Pythonu (kontrola, aktualizace, cink)."""
    os.environ.update({k: v for k, v in prostredi().items() if k in ("PATH", "REEL_STUDIO_DATA", "HF_HOME")})
    uv = najdi_uv()
    if uv:   # kontrola počítače hledá uv v PATH
        os.environ["PATH"] = str(Path(uv).parent) + os.pathsep + os.environ.get("PATH", "")
    if str(TADY) not in sys.path:
        sys.path.insert(0, str(TADY))
    if nazev == "aktualizace":
        import aktualizace as modul
    elif nazev == "kontrola":
        from studio import kontrola_pocitace as modul
    else:
        from studio import cink as modul
    return modul.main(argv)


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "kde":
        ff = vlastni_ffmpeg()[0]
        print("Nástroje: %s\nProstředí a modely: %s\nuv: %s\nffmpeg: %s" % (
            TADY, slozka_dat(), najdi_uv() or "nenalezeno",
            ff if ff.exists() else (shutil.which("ffmpeg") or "nenalezeno")))
        return 0
    drz_bdely()
    if argv[0] in ("kontrola", "aktualizace", "cink"):
        return spust_modul(argv[0], argv[1:])
    if argv[0] == "priprava":
        return priprava_krok()
    py, zpravy, ok = priprav()
    if not ok:
        print("🔴 Studio nejde spustit: " + " ".join(z for o, z in zpravy if not o) +
              " Udělej: spusť nejdřív instalaci.")
        return 1
    if argv[0] == "model":
        return model(py, argv[1:])
    if argv[0] == "knihovna":
        u_ok, u_zprava = priprav_ukazky()
        if not u_ok:
            print("ℹ️ " + u_zprava, flush=True)
    cmd = [str(py), "-m", "studio"] + argv
    kod = subprocess.call(cmd, env=prostredi())   # pracovní složka zůstává, relativní cesty zákaznice platí
    if kod in KODY_PADU_KNIHOVNY:
        cil = zapis_diagnostiku([(False, "Krok %s spadl uvnitř knihovny, kód %s." % (argv[0], kod))])
        print("🔴 Krok %s spadl uvnitř knihovny (kód %s), ne kvůli tvému videu. Nic nevypínej a nic v zabezpečení neměň. "
              "Udělej: spusť ten krok ještě jednou. Když to dopadne stejně, pošli Marcele soubor %s (jsou v něm údaje o "
              "počítači, žádná videa)." % (argv[0], kod, cil or "diagnostika ze složky prostředí studia"))
        vypis_diagnostiku(cil)
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
