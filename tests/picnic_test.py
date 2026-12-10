"""
Picnic-test (alleen lezen, verandert niets aan je mandje of bestelling).

Draai dit zelf in een terminal:
    python tests/picnic_test.py

Je typt je Picnic e-mail en wachtwoord hier zelf in (wachtwoord blijft onzichtbaar).
Vraagt Picnic om een sms-code, dan typ je die ook hier in.
Het script schrijft een uitslag naar tests/picnic_result.json, ZONDER wachtwoord of token.
"""
import datetime
import getpass
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

BASE = "https://storefront-prod.nl.picnicinternational.com/api/15"
AMS = ZoneInfo("Europe/Amsterdam")
HERE = os.path.dirname(os.path.abspath(__file__))
DEVICE_ID = secrets.token_hex(8).upper()
TOKEN = None
result = {"steps": []}


def log(step, **info):
    result["steps"].append({"step": step, **info})
    print(f"[{step}]", json.dumps(info, ensure_ascii=False)[:400])


def call(path, body=None, picnic_headers=True):
    global TOKEN
    h = {"User-Agent": "okhttp/4.9.0", "Content-Type": "application/json; charset=UTF-8"}
    if picnic_headers:
        h["x-picnic-agent"] = "30100;1.206.1-#15408"
        h["x-picnic-did"] = DEVICE_ID
    if TOKEN:
        h["x-picnic-auth"] = TOKEN
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=h, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, headers, raw = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        status, headers, raw = e.code, e.headers, e.read()
    new_tok = headers.get("x-picnic-auth")
    if new_tok:
        TOKEN = new_tok
    try:
        js = json.loads(raw) if raw else None
    except ValueError:
        js = {"_raw": raw[:300].decode("utf-8", "replace")}
    return status, js


def find_tiles(node, out):
    """Zoek recursief naar producttegels (sellingUnit) in de PML-pagina."""
    if isinstance(node, dict):
        su = node.get("sellingUnit")
        if isinstance(su, dict) and su.get("name"):
            out.append({
                "id": su.get("id"),
                "name": su.get("name"),
                "unit": su.get("unit_quantity"),
                "price_cents": su.get("display_price"),
            })
        for v in node.values():
            find_tiles(v, out)
    elif isinstance(node, list):
        for v in node:
            find_tiles(v, out)


def next_monday(today):
    d = (7 - today.weekday()) % 7 or 7
    return today + datetime.timedelta(days=d)


def main():
    email = input("Picnic e-mail: ").strip()
    pw = getpass.getpass("Picnic wachtwoord (onzichtbaar): ")
    status, js = call("/user/login", {"key": email, "secret": hashlib.md5(pw.encode()).hexdigest(), "client_id": 30100})
    needs_2fa = bool(js and js.get("second_factor_authentication_required"))
    log("login", http=status, token_ontvangen=bool(TOKEN), tweestaps_nodig=needs_2fa,
        fout=(js or {}).get("error"))
    if status != 200 and not needs_2fa:
        return

    if needs_2fa:
        status, js = call("/user/2fa/generate", {"channel": "SMS"})
        log("2fa_sms_aangevraagd", http=status, fout=(js or {}).get("error") if isinstance(js, dict) else None)
        code = input("SMS-code van Picnic: ").strip()
        status, js = call("/user/2fa/verify", {"otp": code})
        log("2fa_verify", http=status, token_ontvangen=bool(TOKEN),
            fout=(js or {}).get("error") if isinstance(js, dict) else None)
        if status not in (200, 204):
            return

    # Bezorgmomenten
    status, js = call("/cart/delivery_slots", picnic_headers=False)
    slots = (js or {}).get("delivery_slots", []) if isinstance(js, dict) else []
    mon = next_monday(datetime.datetime.now(AMS).date())
    monday = []
    for s in slots:
        a = datetime.datetime.fromisoformat(s["window_start"]).astimezone(AMS)
        b = datetime.datetime.fromisoformat(s["window_end"]).astimezone(AMS)
        if a.date() != mon:
            continue
        monday.append({
            "van": a.strftime("%H:%M"), "tot": b.strftime("%H:%M"),
            "beschikbaar": s.get("is_available"),
            "binnen_8_17": a.hour >= 8 and (b.hour, b.minute) <= (17, 0),
            "min_bestelbedrag_cent": s.get("minimum_order_value"),
            "reden_niet": s.get("unavailability_reason"),
        })
    log("bezorgmomenten", http=status, totaal=len(slots), maandag=str(mon),
        dagen=sorted({s["window_start"][:10] for s in slots}),
        velden=sorted(slots[0].keys()) if slots else None)
    result["maandag_slots"] = monday
    for m in monday:
        print("   ", m)

    # Product zoeken (prijzen)
    for term in ["halfvolle melk", "kipfilet", "uien"]:
        status, js = call("/pages/search-page-results?search_term=" + urllib.parse.quote(term))
        tiles = []
        find_tiles(js, tiles)
        log("zoeken", term=term, http=status, gevonden=len(tiles), top3=tiles[:3])

    # Mandje alleen lezen (totaal), niets toevoegen
    status, js = call("/cart")
    if isinstance(js, dict):
        log("mandje_lezen", http=status, total_price_cent=js.get("total_price"), items=len(js.get("items", [])))


if __name__ == "__main__":
    try:
        main()
    finally:
        out = os.path.join(HERE, "picnic_result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print("\nUitslag opgeslagen in", out, "(zonder wachtwoord/token).")
