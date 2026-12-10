"""Verpakkingsgrootte lezen, aantal stuks uitrekenen, voorstel kiezen."""
import math
import re

_NUM = r"(\d+(?:[.,]\d+)?)"
_UNITS = [
    (r"kg|kilo|kilogram", "g", 1000), (r"g|gr|gram", "g", 1),
    (r"ml|milliliter", "ml", 1), (r"cl|centiliter", "ml", 10), (r"l|ltr|liter", "ml", 1000),
    (r"stuks|stuk|st", "stuk", 1),
]


def _num(s):
    return float(s.replace(",", "."))


def parse_size(text):
    """'1,5 l' -> (1500, 'ml'); '4 x 100 g' -> (400, 'g'); '3 stuks' -> (3, 'stuk'); 'per stuk' -> (1, 'stuk')."""
    t = (text or "").lower().replace("ca.", "").strip()
    if not t:
        return None
    if re.search(r"\bper stuk\b", t):
        return (1, "stuk")
    for pat, base, mult in _UNITS:
        m = re.search(r"(\d+)\s*x\s*" + _NUM + r"\s*(?:" + pat + r")\b", t)
        if m:
            return (int(m.group(1)) * _num(m.group(2)) * mult, base)
    for pat, base, mult in _UNITS:
        m = re.search(_NUM + r"\s*(?:" + pat + r")\b", t)
        if m:
            return (_num(m.group(1)) * mult, base)
    m = re.match(r"(\d+)\s*[a-zà-ÿ]", t)      # '6 eieren', '2 bollen'
    if m:
        return (int(m.group(1)), "stuk")
    return None


_NEED = {"g": ("g", 1), "kg": ("g", 1000), "ml": ("ml", 1), "l": ("ml", 1000), "stuk": ("stuk", 1), "": ("stuk", 1)}


_PACKS = {"zak", "zakje", "fles", "flesje", "pak", "pakje", "bakje", "blik", "blikje", "pot", "potje",
          "doos", "doosje", "bus", "tube", "net", "bol", "bos", "krop", "rol", "kuipje", "beker", "stronk"}


def _pack_unit(unit):
    u = (unit or "").lower().strip()
    cands = [u] + [u[:-len(s)] for s in ("s", "en", "sen", "ten", "nen") if u.endswith(s)]
    return any(c in _PACKS for c in cands)


def count_needed(qty, unit, size_text):
    """Hoeveel verpakkingen nodig zijn, en of dat zeker is."""
    if qty is not None and _pack_unit(unit):
        return max(1, math.ceil(qty - 1e-9)), True   # '2 zakjes' = 2 verpakkingen
    if qty is None or unit not in _NEED:
        return 1, False         # bv. '2 eetlepels', 'snufje', 'blik' zonder getal: 1 verpakking
    nb, mult = _NEED[unit]
    need = qty * mult
    pkg = parse_size(size_text)
    if not pkg:
        if nb == "stuk" and qty and float(qty).is_integer():
            return max(1, int(qty)), False     # losse producten zonder maat: per stuk
        return 1, False
    if pkg[1] != nb or pkg[0] <= 0:
        return 1, False                        # bv. 3 uien vs. zak van 1 kg
    return max(1, math.ceil(need / pkg[0] - 1e-9)), True


def _words(s):
    return [w for w in re.findall(r"[a-zà-ÿ]+", (s or "").lower()) if len(w) > 1]


def rank(name, cands, unit=None):
    """Beste voorstel eerst: bestelbaar, eerder gekocht, maat past, naam past, geen advertentie."""
    want = _words(name)
    need_base = _NEED.get(unit or "", (None,))[0] if unit is not None else None

    def score(ic):
        i, c = ic
        title = (c.get("title") or "").lower()
        hit = sum(1 for w in want if w in title or (w.endswith("en") and w[:-2] in title))
        pkg = parse_size(c.get("size"))
        return (
            0 if c.get("orderable", True) else 1,
            0 if c.get("previous") else 1,
            0 if (need_base is None or (pkg and pkg[1] == need_base)) else 1,
            -hit,
            1 if c.get("sponsored") else 0,
            i,
        )
    return [c for _, c in sorted(enumerate(cands), key=score)]
