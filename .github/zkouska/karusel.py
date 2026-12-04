"""Zkouška karuselu z reelu na čistém počítači (Windows i Mac), jak ho dělá Claude podle dovednosti karusel.

Spuštění: <python studia> karusel.py "<složka hotového reelu>" "<výstupní složka>" <příkaz STUDIO...>
Projde kroky text, kontrola, barvy, vzhledy, obrazky (screenshot s diakritikou v názvu), snimky, nakresli (všechny
vzhledy, video slide úryvek i telefon), náhled (stránka, obrázek a video po kouscích přes localhost) a složka.
Každý krok musí skončit zeleně (kód 0) a výstupy musí mít správnou velikost. Výsledky (přehledy) jdou do výstupní složky.
"""
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

for proud in (sys.stdout, sys.stderr):          # konzole na Windows není UTF-8 (cp1252): čeština by výpis shodila
    proud.reconfigure(encoding="utf-8", errors="replace")
R, OUT, STUDIO = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
OUT.mkdir(parents=True, exist_ok=True)
CHYBY = []


def beh(*argv, ocekavam=0):
    p = subprocess.run(STUDIO + list(argv), capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("$ karusel", " ".join(str(a) for a in argv[:3]), "->", p.returncode)
    print((p.stdout + p.stderr)[-1500:])
    if p.returncode != ocekavam:
        CHYBY.append("%s skončil %d" % (" ".join(str(a) for a in argv[:2]), p.returncode))
    return p.stdout + p.stderr


def over(podminka, co):
    if not podminka:
        CHYBY.append(co)
        print("CHYBA:", co)


def velikost_jpg(p):
    from PIL import Image
    with Image.open(p) as im:
        return im.size


vystup = beh("karusel", "text", "--reel", str(R))
vety = json.loads((R / "PRACOVNI" / "karusel" / "vety.json").read_text(encoding="utf-8"))["vety"]
over(len(vety) >= 2, "méně než 2 věty ve střihu")

# screenshot s diakritikou a mezerou v názvu (jako od zákaznice)
from PIL import Image, ImageDraw  # noqa: E402
shot = OUT / "Snímek obrazovky ěščř.png"
im = Image.new("RGB", (900, 1600), (242, 242, 247))
ImageDraw.Draw(im).rounded_rectangle((60, 200, 840, 320), radius=40, fill=(47, 91, 234))
im.save(shot)
vystup = beh("karusel", "obrazky", "--reel", str(R), str(shot))
jmena = re.findall(r"obrazek_soubor\"\): (.+)", vystup)
jmeno = jmena[0].strip().split(",")[0].strip() if jmena else None
over(jmeno is not None, "screenshot se nepřidal")

scenar = {"verze": 1, "jazyk": "cs", "klicove_slovo": "SABLONA", "slidy": [
    {"role": "hook", "nadpis": "Zkouška ((karuselu)) na [[Windows]]", "pod": "Přejeď a uvidíš.", "zdroj_vety": [vety[0]["id"]]},
    {"role": "bod", "stitek": "Krok 1", "nadpis": "Screenshot [[ěščřžýáíé]]", "obrazek_soubor": jmeno},
    {"role": "bod", "nadpis": "Seznam", "seznam": {"styl": "fajfky", "polozky": ["jedna", "dvě", "tři"]}},
    {"role": "sazky", "nadpis": "Dřív a teď", "srovnani": {"pred": "hodina", "po": "deset minut"}},
    {"role": "dukaz", "nadpis": "Kousek reelu", "video": {"druh": "uryvek", "od": vety[0]["od"], "do": vety[0]["do"]}},
    {"role": "bod", "nadpis": "Telefon s reelem", "video": {"druh": "telefon", "od": vety[0]["od"], "do": vety[0]["do"]}},
    {"role": "vyzva", "nadpis": "Chceš to taky?", "pod": "Napiš mi do komentáře SABLONA a pošlu ti ji."}],
    "popisek": "Zkouška. Napiš SABLONA."}
(R / "PRACOVNI" / "karusel" / "scenar.json").write_text(json.dumps(scenar, ensure_ascii=False), encoding="utf-8")
beh("karusel", "kontrola", "--reel", str(R))
beh("karusel", "barvy", "--reel", str(R), "--neotvirat")
beh("karusel", "barvy", "--reel", str(R), "--uloz", "--handle", "@zkouska", "--neotvirat")
beh("karusel", "vzhledy", "--reel", str(R), "--kolik", "4", "--neotvirat")
over((R / "PRACOVNI" / "karusel" / "vzhledy-ukazka.jpg").exists(), "chybí ukázka vzhledů")
beh("karusel", "snimky", "--reel", str(R), "--pocet", "2")
beh("karusel", "pamet", "--reel", str(R), "--slovo", "SABLONA", "--dm", "Ahoj, tady je šablona.")

# celý karusel ve všech vzhledech (bez videa), pak jeden s videem
vzhledy = re.findall(r"\((\w+)\):", beh("karusel", "vzhledy", "--reel", str(R), "--seznam"))
sc_bez = dict(scenar, slidy=[s for s in scenar["slidy"] if "video" not in s])
for vz in vzhledy:
    (R / "PRACOVNI" / "karusel" / "scenar.json").write_text(json.dumps(dict(sc_bez, vzhled=vz), ensure_ascii=False),
                                                         encoding="utf-8")
    beh("karusel", "nakresli", "--reel", str(R))
(R / "PRACOVNI" / "karusel" / "scenar.json").write_text(json.dumps(dict(scenar, vzhled="papir"), ensure_ascii=False),
                                                     encoding="utf-8")
t0 = time.time()
beh("karusel", "nakresli", "--reel", str(R))
print("kreslení s videem: %.1f s" % (time.time() - t0))
verze = sorted((p for p in (R / "VYSTUP").glob("karusel-*") if p.name[8:].isdigit()), key=lambda p: int(p.name[8:]))
cil = verze[-1]
k = json.loads((cil / "karusel.json").read_text(encoding="utf-8"))
over([z["druh"] for z in k["slidy"]].count("video") == 2, "video slidy nevznikly: %s" % [z["druh"] for z in k["slidy"]])
for z in k["slidy"]:
    over((cil / z["soubor"]).exists(), "chybí %s" % z["soubor"])
    if z["soubor"].endswith(".jpg"):
        over(velikost_jpg(cil / z["soubor"]) == (1080, 1350), "špatná velikost %s" % z["soubor"])
beh("karusel", "nakresli", "--reel", str(R), "--slidy", "2")

# náhled: stránka, obrázek a video po kouscích (Range), pak se sám vypne
p = subprocess.Popen(STUDIO + ["karusel", "nahled", "--reel", str(R), "--neotvirat", "--cekat", "20"],
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
adresa = None
for _ in range(60):
    radek = p.stdout.readline()
    print(radek.rstrip())
    m = re.search(r"READY (http://127\.0\.0\.1:\d+/)", radek)
    if m:
        adresa = m.group(1)
        break
over(adresa is not None, "náhled nenaběhl")
if adresa:
    with urllib.request.urlopen(adresa, timeout=20) as r:
        over(r.status == 200 and "slide" in r.read().decode("utf-8", "replace").lower(), "stránka náhledu")
    video = next(z["soubor"] for z in k["slidy"] if z["druh"] == "video")
    req = urllib.request.Request(adresa + "soubor/" + video, headers={"Range": "bytes=0-99"})
    with urllib.request.urlopen(req, timeout=20) as r:
        over(r.status == 206 and len(r.read()) == 100, "video po kouscích (Range)")
p.kill()
beh("karusel", "slozka", "--reel", str(R), "--neotvirat")

for v in verze:
    if (v / "prehled.jpg").exists():
        shutil.copy2(v / "prehled.jpg", OUT / ("%s-prehled.jpg" % v.name))
print("\n".join(CHYBY) if CHYBY else "KARUSEL OK")
sys.exit(1 if CHYBY else 0)
