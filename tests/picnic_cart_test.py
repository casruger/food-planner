"""
Picnic mandje-test: voegt 1 product toe, kiest een bezorgmoment, en zet daarna alles terug.
Er wordt NIETS besteld of afgerekend.

Draai zelf:
    python tests/picnic_cart_test.py

Je login en sms-code typ je zelf in. De sleutel (token) wordt bewaard in
%USERPROFILE%\\.foodplanner\\picnic.json zodat je de volgende keer geen sms nodig hebt.
Uitslag (zonder wachtwoord/token): tests/picnic_cart_result.json
"""
import datetime
import getpass
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

BASE = "https://storefront-prod.nl.picnicinternational.com/api/15"
AMS = ZoneInfo("Europe/Amsterdam")
HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.expanduser("~"), ".foodplanner", "picnic.json")
TEST_PRODUCT = "s1115349"  # Gele uien 3 stuks (uit de vorige test)

state = {"token": None, "did": secrets.token_hex(8).upper()}
result = {"steps": []}


def log(step, **info):
    result["steps"].append({"step": step, **info})
    print(f"[{step}]", json.dumps(info, ensure_ascii=False)[:500])


def load_store():
    try:
        with open(STORE, encoding="utf-8") as f:
            state.update(json.load(f))
    except (OSError, ValueError):
        pass


def save_store():
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump({"token": state["token"], "did": state["did"]}, f)


def call(path, body=None, picnic_headers=True, method=None):
    h = {"User-Agent": "okhttp/4.9.0", "Content-Type": "application/json; charset=UTF-8"}
    if picnic_headers:
        h["x-picnic-agent"] = "30100;1.206.1-#15408"
        h["x-picnic-did"] = state["did"]
    if state["token"]:
        h["x-picnic-auth"] = state["token"]
    data = json.dumps(body).encode() if body is not None else None
    m = method or ("POST" if body is not None else "GET")
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=m)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, headers, raw = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        status, headers, raw = e.code, e.headers, e.read()
    tok = headers.get("x-picnic-auth")
    if tok:
        state["token"] = tok
    try:
        js = json.loads(raw) if raw else None
    except ValueError:
        js = {"_raw": raw[:300].decode("utf-8", "replace")}
    return status, js


def err(js):
    return js.get("error") if isinstance(js, dict) else None


def login():
    load_store()
    if state["token"]:
        s, js = call("/cart")
        if s == 200:
            log("bewaarde_sleutel", werkt=True)
            return True
        log("bewaarde_sleutel", werkt=False, http=s)
        state["token"] = None
    email = input("Picnic e-mail: ").strip()
    pw = getpass.getpass("Picnic wachtwoord (onzichtbaar): ")
    s, js = call("/user/login", {"key": email, "secret": hashlib.md5(pw.encode()).hexdigest(), "client_id": 30100})
    twofa = bool(isinstance(js, dict) and js.get("second_factor_authentication_required"))
    log("login", http=s, tweestaps=twofa, fout=err(js))
    if s != 200:
        return False
    if twofa:
        s, js = call("/user/2fa/generate", {"channel": "SMS"})
        log("sms_aangevraagd", http=s, fout=err(js))
        s, js = call("/user/2fa/verify", {"otp": input("SMS-code: ").strip()})
        log("sms_verify", http=s, fout=err(js))
        if s not in (200, 204):
            return False
    save_store()
    return True


def cart_summary(js):
    items = {}
    for line in (js or {}).get("items", []) or []:
        for art in line.get("items", []) or []:
            items[art.get("id")] = items.get(art.get("id"), 0) + sum(
                d.get("quantity", 0) for d in art.get("decorators", []) if d.get("type") == "QUANTITY") or 1
    sel = (js or {}).get("selected_slot") or {}
    return {
        "total_count": (js or {}).get("total_count"),
        "total_price_cent": (js or {}).get("total_price"),
        "checkout_total_cent": (js or {}).get("checkout_total_price"),
        "selected_slot": sel.get("slot_id"),
        "selected_state": sel.get("state"),
    }


def slot_label(slots, sid):
    for s in slots:
        if s.get("slot_id") == sid:
            a = datetime.datetime.fromisoformat(s["window_start"]).astimezone(AMS)
            b = datetime.datetime.fromisoformat(s["window_end"]).astimezone(AMS)
            return a.strftime("%a %d-%m %H:%M") + "-" + b.strftime("%H:%M")
    return sid


def main():
    if not login():
        return

    # 1. Begintoestand
    s, cart0 = call("/cart")
    before = cart_summary(cart0)
    s, ds = call("/cart/delivery_slots", picnic_headers=False)
    slots = (ds or {}).get("delivery_slots", [])
    prev_slot = ((ds or {}).get("selected_slot") or {}).get("slot_id")
    before["selected_slot_label"] = slot_label(slots, prev_slot) if prev_slot else None
    log("begin", **before)
    result["cart_keys"] = sorted((cart0 or {}).keys())
    result["selected_slot_obj"] = (ds or {}).get("selected_slot")

    # 2. Product toevoegen
    s, js = call("/cart/add_product", {"product_id": TEST_PRODUCT, "count": 1})
    after_add = cart_summary(js) if s == 200 else None
    log("product_toegevoegd", http=s, fout=err(js), na=after_add)

    # 3. Bezorgmoment kiezen: eerste vrije op eerstvolgende maandag 08-17
    today = datetime.datetime.now(AMS).date()
    mon = today + datetime.timedelta(days=(7 - today.weekday()) % 7 or 7)
    pick = None
    for sl in slots:
        a = datetime.datetime.fromisoformat(sl["window_start"]).astimezone(AMS)
        b = datetime.datetime.fromisoformat(sl["window_end"]).astimezone(AMS)
        if a.date() == mon and a.hour >= 8 and (b.hour, b.minute) <= (17, 0) and sl.get("is_available") \
                and sl.get("slot_id") != prev_slot:
            pick = sl["slot_id"]
            break
    if pick:
        s, js = call("/cart/set_delivery_slot", {"slot_id": pick})
        sel = cart_summary(js) if s == 200 else None
        log("moment_gekozen", gekozen=slot_label(slots, pick), http=s, fout=err(js),
            selected_na=(sel or {}).get("selected_slot") == pick, state=(sel or {}).get("selected_state"))
        # check via delivery_slots
        s2, ds2 = call("/cart/delivery_slots", picnic_headers=False)
        log("moment_controle", http=s2, selected=((ds2 or {}).get("selected_slot") or {}))
    else:
        log("moment_gekozen", fout="geen vrij moment op maandag 08-17 gevonden")

    # 4. Terugzetten
    s, js = call("/cart/remove_product", {"product_id": TEST_PRODUCT, "count": 1})
    log("product_verwijderd", http=s, fout=err(js))
    if pick:
        if prev_slot:
            s, js = call("/cart/set_delivery_slot", {"slot_id": prev_slot})
            log("moment_teruggezet", naar=before["selected_slot_label"], http=s, fout=err(js))
        else:
            log("moment_teruggezet", opmerking="er was vooraf geen moment gekozen; kiezen ongedaan maken niet mogelijk")

    s, cart1 = call("/cart")
    after = cart_summary(cart1)
    s, ds3 = call("/cart/delivery_slots", picnic_headers=False)
    after["selected_slot_label"] = slot_label(slots, after["selected_slot"]) if after["selected_slot"] else None
    log("eind", **after,
        zelfde_aantal=after["total_count"] == before["total_count"],
        zelfde_prijs=after["total_price_cent"] == before["total_price_cent"],
        zelfde_moment=after["selected_slot"] == before["selected_slot"])


if __name__ == "__main__":
    try:
        main()
    finally:
        out = os.path.join(HERE, "picnic_cart_result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print("\nUitslag opgeslagen in", out)
