"""
AH mandje-test: wisselt de inlogcode om voor een sleutel, voegt 1 product toe en zet het terug.
Er wordt NIETS besteld.

Gebruik:
    python tests/ah_cart_test.py <code>     (code van login.ah.nl, eenmalig)
    python tests/ah_cart_test.py            (gebruikt bewaarde sleutel)

Sleutels worden bewaard in %USERPROFILE%\\.foodplanner\\ah.json (niet in de repo, niet geprint).
Uitslag: tests/ah_cart_result.json
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.ah.nl"
UA = "Appie/9.28 (iPhone17,3; iPhone; CPU OS 26_1 like Mac OS X)"
HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.expanduser("~"), ".foodplanner", "ah.json")
TEST_PRODUCT = 525847  # AH Gele uien 3 stuks

tok = {}
order_id = None
result = {"steps": []}


def log(step, **info):
    result["steps"].append({"step": step, **info})
    print(f"[{step}]", json.dumps(info, ensure_ascii=False)[:600])


def save():
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(tok, f)


def call(path, body=None, method=None, auth=True):
    h = {"User-Agent": UA, "x-client-name": "appie-ios", "x-client-version": "9.28",
         "x-application": "AHWEBSHOP", "Accept": "application/json", "Content-Type": "application/json"}
    if auth and tok.get("access_token"):
        h["Authorization"] = "Bearer " + tok["access_token"]
    if order_id:
        h["appie-current-order-id"] = str(order_id)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, headers=h, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        js = json.loads(raw) if raw else None
    except ValueError:
        js = {"_raw": raw[:300].decode("utf-8", "replace")}
    return status, js


def set_tokens(js):
    tok.update({"access_token": js["access_token"], "refresh_token": js["refresh_token"],
                "member_id": js.get("member_id"), "expires_at": time.time() + js.get("expires_in", 0)})
    save()


def login(code):
    global tok
    if code:
        s, js = call("/mobile-auth/v1/auth/token", {"clientId": "appie-ios", "code": code}, auth=False)
        ok = s == 200 and isinstance(js, dict) and "access_token" in js
        log("code_omwisselen", http=s, ok=ok, geldig_sec=(js or {}).get("expires_in") if ok else None,
            fout=None if ok else js)
        if ok:
            set_tokens(js)
        return ok
    try:
        tok = json.load(open(STORE, encoding="utf-8"))
    except (OSError, ValueError):
        log("bewaarde_sleutel", fout="geen sleutel bewaard; geef een code mee")
        return False
    if time.time() > tok.get("expires_at", 0) - 60:
        s, js = call("/mobile-auth/v1/auth/token/refresh",
                     {"clientId": "appie-ios", "refreshToken": tok.get("refresh_token")}, auth=False)
        ok = s == 200 and isinstance(js, dict) and "access_token" in js
        log("sleutel_vernieuwen", http=s, ok=ok)
        if ok:
            set_tokens(js)
        return ok
    log("bewaarde_sleutel", ok=True)
    return True


def summary():
    s, js = call("/mobile-services/order/v1/summaries/active?sortBy=DEFAULT")
    if s != 200 or not isinstance(js, dict):
        return s, None, js
    qty = 0
    for p in js.get("orderedProducts", []) or []:
        if (p.get("product") or {}).get("webshopId") == TEST_PRODUCT:
            qty = p.get("quantity") or p.get("amount") or 0
    di = js.get("deliveryInformation") or {}
    return s, {
        "order_id": js.get("id"), "state": js.get("state"),
        "aantal_regels": len(js.get("orderedProducts", []) or []),
        "totaal": (js.get("totalPrice") or {}).get("priceTotalPayable"),
        "test_product_aantal": qty,
        "bezorging": {k: di.get(k) for k in ("deliveryDate", "deliveryStartTime", "deliveryEndTime")},
        "keys": sorted(js.keys()),
        "totalPrice_keys": sorted((js.get("totalPrice") or {}).keys()),
    }, js


def set_qty(q):
    body = {"items": [{"productId": TEST_PRODUCT, "quantity": q, "originCode": "PRD",
                       "description": "", "strikethrough": False}]}
    return call("/mobile-services/order/v1/items?sortBy=DEFAULT", body, method="PUT")


def main():
    global order_id
    if not login(sys.argv[1] if len(sys.argv) > 1 else None):
        return
    s, before, raw = summary()
    log("begin", http=s, **(before or {"fout": raw}))
    if not before:
        return
    order_id = before["order_id"]
    q0 = before["test_product_aantal"]

    s, js = set_qty(q0 + 1)
    log("product_toegevoegd", http=s, fout=None if s == 200 else js)
    s, mid, _ = summary()
    log("na_toevoegen", http=s, totaal=(mid or {}).get("totaal"),
        test_product_aantal=(mid or {}).get("test_product_aantal"),
        aantal_regels=(mid or {}).get("aantal_regels"))

    s, js = set_qty(q0)
    log("product_teruggezet", http=s, fout=None if s == 200 else js)
    s, after, _ = summary()
    log("eind", http=s, totaal=(after or {}).get("totaal"),
        test_product_aantal=(after or {}).get("test_product_aantal"),
        aantal_regels=(after or {}).get("aantal_regels"),
        zelfde=(after or {}).get("totaal") == before["totaal"]
        and (after or {}).get("aantal_regels") == before["aantal_regels"])


if __name__ == "__main__":
    try:
        main()
    finally:
        with open(os.path.join(HERE, "ah_cart_result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
