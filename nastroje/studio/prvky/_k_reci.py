"""Společné pro prvky „k tomu, co říkám“ (11. 12. 2026): najít čas slova věty a načíst písmo s náhradou.

Prvky s Z_PLANU = True dostanou z plánu spec["slova"] (slova věty s časy v reelu) a v z_planu() si podle nich
spočítají, kdy co naskočí. Slovo se hledá podle začátku (prvních 4 písmen bez interpunkce), ať projde i „Claudovi“.
"""
from ..titulky import pismo as _pismo


def koren(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())[:4]


def cas_slova(spec, slovo, vychozi=None):
    """Začátek slova ve větě (sekundy reelu), nebo vychozi (když None, začátek prvku)."""
    cil = koren(slovo)
    for w in spec.get("slova") or []:
        if cil and koren(w["w"]) == cil:
            return float(w["start"])
    return float(spec["od"]) if vychozi is None else float(vychozi)


def pismo(soubor, velikost, varianta=None):
    """Písmo; když varianta v souboru není, vezme se základní řez."""
    try:
        return _pismo(soubor, velikost, varianta)
    except (OSError, ValueError):
        return _pismo(soubor, velikost, None)


def hex_rgb(h):
    h = str(h).lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
