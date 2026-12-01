"""Přejmenování souboru přes jiný soubor, které na Windows chvíli počká, když ho někdo drží.

Proč: čerstvě zapsaný soubor na Windows často chvíli drží antivirus, indexování nebo náhled. os.replace pak spadne s
chybou 5 nebo 32 a krok skončí, i když by za vteřinu šlo všechno. Tady se zkouší znovu (asi 8 s, s rostoucí pauzou) a chyba
se vyhodí, až když soubor pořád drží.
"""
import os
import time

CEKANI_S = 8.0
KODY_ZAMKU = (5, 32, 33)          # WinError: přístup odepřen, soubor používá jiný proces, část souboru je zamčená


def _je_zamek(e):
    return isinstance(e, PermissionError) or getattr(e, "winerror", None) in KODY_ZAMKU


def nahrad(zdroj, cil, cekani_s=None):
    """Totéž co os.replace(zdroj, cil), na Windows s krátkým čekáním na zamčený soubor."""
    konec = time.time() + (CEKANI_S if cekani_s is None else cekani_s)
    pauza = 0.05
    while True:
        try:
            os.replace(str(zdroj), str(cil))
            return
        except OSError as e:
            if not _je_zamek(e) or time.time() >= konec:
                raise
            time.sleep(pauza)
            pauza = min(pauza * 2, 1.0)
