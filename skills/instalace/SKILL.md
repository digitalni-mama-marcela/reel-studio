---
name: instalace
description: Jednorázová příprava počítače pro Claude Reel Studio na Macu i Windows (složka Reely mimo iCloud a OneDrive, vlastní uv, Python, knihovny a ffmpeg studia, model přepisu). Použij při prvním spuštění, při „nainstaluj studio“, „připrav mi to“ nebo když spouštěč hlásí, že má běžet instalace.
---

# Instalace studia (jen jednou)

Zákaznice nikdy neotevřela terminál. Mluv s ní jejím jazykem (česky, nebo slovensky podle její první zprávy;
hlášky studia jsou česky, převeď je), tykej, krátké věty. Ptej se po jedné otázce a nabídni
volby. Odborná slova (Python, uv, ffmpeg) jí neříkej, řekni „nástroje pro střih“.

Zákaznice nic neinstaluje sama. Studio si všechno, co potřebuje, stáhne samo do své složky prostředí
(Mac: `~/Library/Application Support/ClaudeReelStudio`, Windows: `%USERPROFILE%\.claude-reel-studio`).
Nechce to heslo, práva správce, Homebrew ani winget a nic se neinstaluje do systému. (Jediná výjimka: Windows se zapnutým Smart App Control, tam si studio pro její uživatelský účet stáhne podepsaný Python (obyčejný ZIP od Python Software Foundation) do složky prostředí studia, taky bez hesla a bez instalátoru.)

## Bezpečnost počítače (platí vždy, bez výjimky)
Studentky mají na počítačích data svých klientů a ochrany mají zapnuté právem. Proto:
- **Nikdy nevypínej ochranu Windows a nikdy zákaznici nenavrhuj, ať ji vypne.** Týká se to Smart App Control
  (česky „Inteligentní řízení aplikací“), Microsoft Defenderu, firewallu i antiviru. Ani „jen na chvíli“, ani
  „když to nejde jinak“.
- **Neotevírej aplikaci Zabezpečení Windows** a nezapínej kvůli tomu ovládání počítače (computer use, okno
  „Zapnout ovládání počítače?“). K instalaci studia nic z toho není potřeba.
- **Studio si s ochranou Windows poradí samo:** místo vlastního Pythonu použije podepsaný Python od Python Software Foundation
  a starší, hodně stahované verze knihoven. Spouštěč to dělá sám a bez ptaní. Řádek
  `STATUS sac: Smart App Control is ON …` není chyba, je to jen zpráva pro tebe.
- Kdyby krok i potom skončil 🔴, nic nevypínej, jen to řekni klidně (věta níž v části „Co dělat, když něco
  selže“). Text diagnostiky ukaž zákaznici rovnou v odpovědi a nech ji zkopírovat ho do e-mailu Marcele: krok ho vypíše
  mezi řádky `----- diagnostika -----` (u Pythonu jsou to řádky `LOG …`). **Nehledej s ní soubory a neposílej ji
  za nimi:** aplikace Claude neotevře soubor mimo složku svého sezení (viděla by jen „This file is outside this
  session's folders“). Soubor `diagnostika-windows.txt` je jen záloha.

## Čekání vždy předem (platí pro celou instalaci i střih)
Zákaznice nesmí mít pocit, že se nic neděje. Před každým krokem, který trvá déle než minutu, jí řekni jednou krátkou
větou, co se děje, kolik to stahuje a jak dlouho to asi bude. U delšího čekání ji pusť od počítače:
„Teď se stahují nástroje pro střih, asi 300 MB. Trvá to pár minut, klidně si udělej kafe.“
Pak krok proveď bez dalších otázek.

| Krok | Kolik a jak dlouho (podle internetu a počítače) |
|---|---|
| první nástroje (kontrola počítače, poprvé) | asi 40 MB, asi minuta |
| Windows se zapnutým Smart App Control: místo toho podepsaný Python (ZIP od Python Software Foundation) | asi 15 MB, asi minuta |
| knihovny studia a ffmpeg (příprava) | asi 300 MB (Windows 360 MB), pár minut |
| model přepisu řeči | asi 1,6 GB, stahuje se na pozadí, nečeká se |
| přepis | asi polovina délky videa |
| náhled a hotový reel | asi minuta na minutu reelu |

Když spouštěč nebo krok napíše, že se stahování nedokončilo a zkouší to znovu (anglicky `STATUS …: the download did
not finish, trying again (attempt 2 of 3)`, česky „⏳ Stahování se nedokončilo, zkouším znovu“), řekni jí:
„Stahování se zaseklo, zkouším to znovu sama (2. pokus ze 3). Nic nemusíš dělat.“ Teprve když skončí 🔴, řeš chybu.

## 0. Který počítač (nejdřív, jednou)
Zjisti systém z prostředí Claude Code (platforma darwin = Mac, win32 = Windows). Podle toho celou dobu používej
jeden z těchto spouštěčů. Dál v dovednostech mu říkáme `STUDIO`:

- **Mac:**
  ```
  sh "${CLAUDE_PLUGIN_ROOT}/nastroje/spust.sh" <krok> ...
  ```
- **Windows:**
  ```
  powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/nastroje/spust.ps1" <krok> ...
  ```

Nikdy nespouštěj `python3`, `python` ani `py` napřímo. Na Macu bez vývojářských nástrojů Applu otevře `python3`
okno „nainstalovat nástroje pro vývojáře“, na Windows je `python3` jen odkaz do Microsoft Storu.

Pravidla pro příkazy, aby fungovaly v zsh na Macu i v Git Bash a PowerShellu na Windows:
- cesty celé, v dvojitých uvozovkách a s lomítky `/` (i na Windows: `"C:/Users/jana/Reely"`);
- jeden příkaz na jedno volání, bez `&&`, bez `cd`, bez `~` uvnitř uvozovek;
- když tvůj nástroj na Windows běží v PowerShellu (ne v Git Bash), napiš před cestu v uvozovkách `&`:
  `& powershell -NoProfile -ExecutionPolicy Bypass -File "…/spust.ps1" priprava`;
- v textu pro parametry (`--veta`, `--hook`, `--kod` …) nepoužívej rovné uvozovky `"`. Na Windows je PowerShell
  5.1 rozbije. Místo nich piš české „ “.

Spouštěč vypisuje anglické řádky `STATUS …` (ty jsou pro tebe) a pak české řádky ✅ nebo 🔴 (ty jsou pro
zákaznici). Řádek `STATUS … MISSING (…)` a na konci `NOT READY` znamená, že krok nejde dokončit. Důvod je
v závorce.

## 0b. Automatické aktualizace: HNED, ještě než se začne cokoli stahovat
Claude Code u pluginů od jiných autorů aktualizace samo nezapíná. Zapni je teď, před krokem 1. Kdyby se instalace na
některém dalším kroku zastavila (třeba kvůli ochraně Windows), oprava studia by se k zákaznici jinak vůbec nedostala
(OVĚŘENO 4. 12. 2026: studentka čtyřikrát uvízla na kroku 1, ke kroku 4b se nikdy nedostala, plugin se jí neaktualizoval
a zůstala na staré verzi, zatímco oprava už byla venku). Dělá se to BEZ Pythonu, úpravou souboru nastavení Claude Code:

1. Najdi složku nastavení Claude Code: `CLAUDE_CONFIG_DIR`, když je v prostředí nastavená, jinak `.claude` v domovské složce
   zákaznice (Mac `~/.claude`, Windows `C:/Users/<jméno>/.claude`). Je v ní soubor `plugins/known_marketplaces.json`,
   který tam zapsala instalace pluginu.
2. Z `plugins/known_marketplaces.json` přečti u katalogu `digitalni-mama-marcela` objekt `source`. Opiš ho přesně
   z toho souboru, nic z paměti.
3. Otevři `settings.json` ve stejné složce. Když neexistuje, vytvoř ho jako `{}`. Když existuje, udělej vedle něj
   zálohu `settings.json.zaloha-studio` (kopie). Když ho nejde přečíst jako JSON, nic neměň a pokračuj krokem 1.
4. Přidej JEN tohle, všechno ostatní nech přesně, jak je (příklad, `source` dosaď z kroku 2):
   ```json
   {
     "extraKnownMarketplaces": {
       "digitalni-mama-marcela": {
         "source": { "source": "github", "repo": "digitalni-mama-marcela/reel-studio" },
         "autoUpdate": true
       }
     }
   }
   ```
   Když `extraKnownMarketplaces` v souboru už je, přidej do něj jen klíč `digitalni-mama-marcela` (ostatní katalogy nech).
   Když tam `digitalni-mama-marcela` už je, nastav u něj jen `"autoUpdate": true` a `source` nech.
5. Řekni jí jednou větou: „Automatické aktualizace jsou zapnuté, nové opravy a styly ti budou chodit samy.“
   Claude Code se zákaznice může zeptat, jestli smí upravit soubor nastavení. Řekni jí to předem jednou větou: „Claude se
   tě zeptá, jestli smí upravit svoje nastavení. Stačí potvrdit.“

Když cokoli z toho nevyjde nebo to zákaznice nepotvrdí, instalaci NEZASTAVUJ a nic jí nevysvětluj: pokračuj krokem 1.
Krok 4b to zkusí znovu (příkazem `STUDIO aktualizace`, který udělá totéž a je bezpečný i podruhé).

## 1. Kontrola počítače (stáhne jen uv a Python, asi 40 MB)
```
STUDIO kontrola --slozka "<Reely nebo domovská složka>"
```
Poprvé si spouštěč stáhne uv a Python 3.12 (asi 40 MB, asi minutu). Řekni to předem jednou větou:
„Teď si studio stáhne první nástroje, asi minutu.“
Když má Windows zapnutou ochranu Smart App Control, spouštěč uv nepoužije a stáhne podepsaný Python jako obyčejný
ZIP od Python Software Foundation (asi 15 MB, jen pro její uživatelský účet, bez instalátoru, bez hesla a bez práv
správce, před použitím ověří kontrolní součet i podpis). Nejde-li ZIP, zkusí instalátor z python.org (asi 27 MB).
Řekni jí pak jednou větou: „Máš zapnutou ochranu Smart App Control. Je to dobře, nech ji zapnutou. Studio si s ní
poradí samo, stáhne si jeden podepsaný program, asi minutu.“ V kontrole je k tomu řádek ℹ️.
Výstup je česky: ✅, ℹ️ nebo 🔴 u každé položky a u červené věta „Co dál“. Předej zákaznici jen červené
položky. Že ffmpeg zatím chybí (ℹ️), je v pořádku, stáhne se v kroku 4.

## 2. Složka Reely
Zeptej se: „Kam mám dát složku Reely? Nabízím domovskou složku (doporučeno), nebo mi řekni jinou.“
Nikdy Plocha, Dokumenty, iCloud, OneDrive, Dropbox (kontrola počítače to pozná a řekne). Na Windows bývají
Plocha a Dokumenty v OneDrivu, takže tam vždycky domovská složka (`C:/Users/<jméno>/Reely`).
Založ ji a zkopíruj do ní výchozí nastavení: `<Reely>/NASTAVENI` z `${CLAUDE_PLUGIN_ROOT}/NASTAVENI`.

## 3. (dřív Homebrew a winget) Už není potřeba
Studio si nástroje pro střih stáhne samo v kroku 4. Nic neinstaluj přes Homebrew ani winget, ani když to
někde v počítači najdeš. Jediná výjimka je krok 4, když tam 🔴 výslovně řekne „Udělej: winget …“.

## 4. Prostředí studia a nástroje pro střih
```
STUDIO priprava
```
Stáhne do složky prostředí knihovny studia (asi 250 MB) a ffmpeg, program na práci s videem
(Mac asi 55 MB, Windows asi 115 MB). Pak vyzkouší, že všechno jde načíst. Poprvé to trvá pár minut podle
internetu, řekni to předem.
Pokračuj, až poslední řádek je „✅ Příprava prostředí: hotovo.“ Při 🔴 jí řekni větu za „Udělej:“, a když tam
není, spusť krok jednou znovu. Když skončí stejně, pošli Marcele celý výpis.
Hned po zelené přípravě pusť stahování modelu přepisu na pozadí, ať první střih nečeká:
```
STUDIO model --na-pozadi
```
Krok se vrátí hned a model (asi 1,6 GB) se stahuje sám dál, i když zákaznice pokračuje dalšími kroky.
Řekni jí jednou větou: „Na pozadí se teď stahuje nástroj na přepis řeči, asi 1,6 GB. Můžeme pokračovat.“
Ať do konce stahování nezavírá počítač víkem. Kdyby se stahování přerušilo, přepis si model dotáhne sám
(co už se stáhlo, zůstává). Jak je to daleko: `STUDIO model --stav`.
Model pro text za hlavou (selfie_segmenter.tflite, 250 kB, Apache 2.0) je v `${CLAUDE_PLUGIN_ROOT}/modely/`.
Na Macu s procesorem Intel ho studio použít neumí (knihovna pro něj neexistuje): text kreslí před osobu a řekne to.

Co dělat, když něco selže:
- **Windows, „Knihovny studia nejdou načíst“ a chyba s DLL:** chybí knihovna Microsoft Visual C++. Zákaznice
  vloží do PowerShellu řádek, který krok vypíše za „Udělej:“, pak Claude úplně zavře (i z oznamovací oblasti
  vedle hodin), znovu otevře a ty spustíš `STUDIO priprava` znovu.
- **Windows, „nejde spustit“ / „Application Control policy has blocked this file“ / „Zásady řízení aplikací
  zablokovaly soubor“ / Smart App Control:** Windows zablokoval stažený program nebo knihovnu. Spouštěč i krok
  priprava s tím umí pracovat sami (podepsaný Python, starší verze knihoven, starší ffmpeg) a při přípravě řeknou,
  co zkouší. **Nic nevypínej a Zabezpečení Windows neotevírej.** Spusť krok jednou znovu. Když to skončí 🔴
  i potom, řekni jí: „Tohle se mi na tvém počítači nepovedlo kvůli ochraně Windows. Nic vypínat nebudeme, data
  tvých klientů jsou důležitější než studio. Zkopíruj prosím text níž a pošli ho Marcele, ať se na to podívá.“
  A pod větu dej do bloku kódu text diagnostiky, který krok vypsal (řádky mezi `----- diagnostika -----` a
  `----- konec diagnostiky -----`). Jsou v něm údaje o počítači a o chybě, žádná videa. Žádný soubor nehledej.
- **Windows, `STATUS python … MISSING`** (podepsaný Python se nepodařilo získat): spouštěč zkusil obě cesty (ZIP
  a instalátor z python.org) a vypsal řádky `LOG …`. Spusť krok jednou znovu (třeba byl jen výpadek internetu).
  Když skončí stejně, nic dalšího nezkoušej, žádné opravy ručně. Nic neopravuj v registru ani ve složce `Package Cache`, nic neodinstalovávej a nic nevypínej. Řekni stejnou větu
  jako výš a pod ni dej řádky `STATUS …` a `LOG …` z výstupu do bloku kódu.
- **„no internet“ nebo stahování se nedokončilo:** spouštěč to zkusí sám třikrát. Pak ať zkontroluje připojení
  a ty krok spusť znovu. Co už se stáhlo, zůstává.
- Program nainstalovaný za běhu Claude najde, až když Claude úplně zavře a znovu otevře.

## 4b. Automatické aktualizace studia
Claude Code u pluginů od jiných autorů aktualizace samo nezapíná. Zapni je za zákaznici, ať jí nové styly,
písma a efekty chodí samy:
```
STUDIO aktualizace
```
Řekni jí jednou větou: „Automatické aktualizace jsou zapnuté, nové styly ti budou chodit samy.“
Když krok skončí 🔴, řekni jí větu za „Udělej:“.
Když jsi je už zapnula v kroku 0b, krok jen potvrdí „už jsou zapnuté“ a nic nového jí neříkej.

## 4c. Zvuk
```
STUDIO cink zkouska
```
Zeptej se: „Slyšela jsi dva zvuky?“ Studio pak zahraje zvuk, když na ni čeká, a když dokončí delší práci.

## 5. Zkouška
Řekni: „Hotovo. Chceš to hned vyzkoušet na svém videu?“ a předej dovednosti `novy-reel`.

## 6. Chrome rozšíření Claude (volitelné, jen pro reely z Instagramu)
Když zákaznice pošle odkaz na cizí reel („udělej to podle tohohle“), nejdřív ho otevři vestavěným prohlížečem
aplikace Claude: veřejný reel jde bez přihlášení (OVĚŘENO 3. 11. 2026 na Macu Marcely; u cookies zvol „Odmítnout
volitelné“). Když Instagram chce přihlášení, nebo je reel soukromý, nabídni zálohu: rozšíření Claude pro Chrome
(odkaz dá Marcela v lekci; v obchodě Chrome má být vydavatel Anthropic) a přihlášení na Instagram v jejím Chromu.
Nikdy nechtěj heslo a nikdy se nepřihlašuj za ni. Třetí možnost: pošle snímky obrazovky reelu.
Claude Code jen v Terminálu bez aplikace vestavěný prohlížeč nemá (NEOVĚŘENO): tam rovnou rozšíření nebo snímky.
