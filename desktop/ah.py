"""Albert Heijn via de (onofficiële) app-API. Werkt alleen vanaf een gewone internetverbinding, niet vanaf Google."""
import threading
import time
import urllib.parse

from common import http, load_json, save_json, to_local, next_weekday, in_window
from matching import parse_size

API = "https://api.ah.nl"
UA = "Appie/9.28 (iPhone17,3; iPhone; CPU OS 26_1 like Mac OS X)"
CLIENT = "appie-ios"
LOGIN_URL = "https://login.ah.nl/login?client_id=appie-ios&response_type=code&redirect_uri=appie://login-exit"


class AHError(Exception):
    pass


class AH:
    def __init__(self):
        self._lock = threading.Lock()
        self._anon = None
        self._anon_exp = 0

    # ---------- tokens ----------
    def _headers(self, token):
        h = {"User-Agent": UA, "x-client-name": CLIENT, "x-client-version": "9.28",
             "x-application": "AHWEBSHOP", "Accept": "application/json", "Content-Type": "application/json"}
        if token:
            h["Authorization"] = "Bearer " + token
        return h

    def _call(self, path, body=None, method=None, token=None):
        return http(API + path, body, self._headers(token), method)

    def anon_token(self):
        with self._lock:
            if not self._anon or time.time() > self._anon_exp - 300:
                s, _, js, txt = self._call("/mobile-auth/v1/auth/token/anonymous", {"clientId": CLIENT})
                if s != 200 or not js:
                    raise AHError(f"AH anoniem inloggen mislukt (HTTP {s})")
                self._anon = js["access_token"]
                self._anon_exp = time.time() + js.get("expires_in", 3600)
            return self._anon

    def _store(self, js):
        save_json("ah.json", {"access_token": js["access_token"], "refresh_token": js["refresh_token"],
                              "member_id": js.get("member_id"),
                              "expires_at": time.time() + js.get("expires_in", 0)})

    def member_token(self):
        """Token van jouw eigen account, of None als je (opnieuw) moet inloggen."""
        with self._lock:
            tok = load_json("ah.json", {})
            if not tok.get("access_token"):
                return None
            if time.time() < tok.get("expires_at", 0) - 120:
                return tok["access_token"]
            s, _, js, _ = self._call("/mobile-auth/v1/auth/token/refresh",
                                     {"clientId": CLIENT, "refreshToken": tok.get("refresh_token")})
            if s == 200 and js and js.get("access_token"):
                self._store(js)
                return js["access_token"]
            return None

    def exchange_code(self, code):
        s, _, js, txt = self._call("/mobile-auth/v1/auth/token", {"clientId": CLIENT, "code": code})
        if s != 200 or not js or "access_token" not in js:
            raise AHError(f"AH-inlogcode werkte niet (HTTP {s})")
        self._store(js)

    def logged_in(self):
        return self.member_token() is not None

    # ---------- producten ----------
    @staticmethod
    def _price_and_promo(p):
        """Prijs per verpakking + eventuele korting die van het aantal afhangt (berekend op de pagina)."""
        base = p.get("priceBeforeBonus") or p.get("currentPrice")
        price, promo = p.get("currentPrice") or base, None
        lab = (p.get("discountLabels") or [{}])[0] if p.get("isBonus") else {}
        code = lab.get("code")
        if code == "DISCOUNT_WEIGHT" and lab.get("price") and lab.get("count"):
            size = parse_size(p.get("salesUnitSize"))          # '100 gram voor 2.39' -> naar het pakgewicht
            if size and size[1] == "g":
                price = round(lab["price"] * size[0] / lab["count"], 2)
        elif code == "DISCOUNT_X_FOR_Y" and lab.get("count") and lab.get("price"):
            price, promo = base, {"type": "xfory", "n": lab["count"], "p": lab["price"]}
        elif code == "DISCOUNT_ONE_HALF_PRICE":
            price, promo = base, {"type": "half", "n": lab.get("count") or 2}
        elif code == "DISCOUNT_X_PLUS_Y_FREE" and lab.get("count") and lab.get("freeCount"):
            price, promo = base, {"type": "free", "n": lab["count"], "f": lab["freeCount"]}
        if promo:
            promo["text"] = lab.get("defaultDescription") or p.get("bonusMechanism") or ""
        return price, promo

    @staticmethod
    def _product(p):
        price, promo = AH._price_and_promo(p)
        img = (p.get("images") or [{}])[0].get("url") if p.get("images") else None
        return {
            "id": p.get("webshopId"), "title": p.get("title"), "size": p.get("salesUnitSize") or "",
            "price": price, "promo": promo, "was": p.get("priceBeforeBonus") if p.get("currentPrice") else None,
            "bonus": bool(p.get("isBonus")), "bonusText": p.get("bonusMechanism") or "",
            "orderable": p.get("isOrderable", True) and p.get("availableOnline", True),
            "sponsored": bool(p.get("isSponsored")), "previous": bool(p.get("isPreviouslyBought")),
            "img": img,
        }

    def search(self, query, size=10):
        tok = self.member_token() or self.anon_token()   # met jouw account weet AH wat je eerder kocht
        q = urllib.parse.urlencode({"query": query, "size": size, "sortOn": "RELEVANCE"})
        s, _, js, _ = self._call("/mobile-services/product/search/v2?" + q, token=tok)
        if s != 200 or not js:
            raise AHError(f"AH zoeken mislukt (HTTP {s})")
        return [self._product(p) for p in js.get("products", [])]

    def products(self, ids):
        if not ids:
            return {}
        q = "&".join("ids=" + str(i) for i in ids) + "&sortOn=INPUT_PRODUCT_IDS"
        s, _, js, _ = self._call("/mobile-services/product/search/v2/products?" + q, token=self.anon_token())
        lst = js if isinstance(js, list) else (js or {}).get("products", [])
        return {p.get("webshopId"): self._product(p) for p in lst or []}

    # ---------- bezorgmomenten ----------
    def day_slots(self, postcode, huisnummer, toevoeging="", window=(0, (8, 0), (17, 0))):
        tok = self.anon_token()
        a = {"postalCode": postcode.replace(" ", "").upper(), "houseNumber": int(huisnummer), "countryCode": "NLD"}
        if toevoeging:
            a["houseNumberExtra"] = toevoeging
        s, _, js, _ = self._call("/graphql", {
            "query": "query Addr($a: AddressPartialInput!){ addressSearch(address:$a){ isValid isDeliveryAvailable "
                     "address{ street houseNumber houseNumberExtra postalCode city countryCode } } }",
            "variables": {"a": a}}, token=tok)
        res = ((js or {}).get("data") or {}).get("addressSearch")
        if not res or not res.get("address"):
            raise AHError("AH kent dit adres niet")
        if not res.get("isDeliveryAvailable"):
            raise AHError("AH bezorgt niet op dit adres")
        addr = {k: v for k, v in res["address"].items() if v is not None}
        s, _, js, _ = self._call("/graphql", {
            "query": "query Slots($a: MemberAddressInput!){ orderDeliverySlots(address:$a){ date isFullyBooked "
                     "slots{ startTime endTime isFullyBooked serviceCharge{ price{ amount } } } } }",
            "variables": {"a": addr}}, token=tok)
        days = ((js or {}).get("data") or {}).get("orderDeliverySlots")
        if days is None:
            raise AHError(f"AH bezorgmomenten ophalen mislukt (HTTP {s})")
        mon = next_weekday(window[0])
        out = []
        for d in days:
            for sl in d.get("slots") or []:
                a_, b_ = to_local(sl["startTime"]), to_local(sl["endTime"])
                if not in_window(a_, b_, mon, window[1], window[2]):
                    continue
                fee = ((sl.get("serviceCharge") or {}).get("price") or {}).get("amount")
                out.append({"label": a_.strftime("%H:%M") + "–" + b_.strftime("%H:%M"),
                            "free": not sl.get("isFullyBooked"), "fee": fee})
        return {"day": str(mon), "slots": out}

    # ---------- Mijn lijst ----------
    def put_in_list(self, items):
        """items: [{id, count, title}]. Zet het aantal van deze producten in 'Mijn lijst'."""
        tok = self.member_token()
        if not tok:
            raise AHError("Log eerst in bij AH")
        merged = {}   # zelfde product voor 2 ingrediënten (bv. 'ui' per stuk en per zak): optellen
        for it in items:
            pid = int(it["id"])
            if pid in merged:
                merged[pid]["count"] += int(it["count"])
            else:
                merged[pid] = {"title": it.get("title") or "", "count": int(it["count"])}
        body = {"items": [{"description": m["title"], "strikeThrough": False, "originCode": "PRD",
                           "productId": pid, "type": "SHOPPABLE", "searchTerm": "",
                           "quantity": m["count"]} for pid, m in merged.items()]}
        s, _, js, txt = self._call("/mobile-services/shoppinglist/v2/items", body, method="PATCH", token=tok)
        if s not in (200, 204):
            raise AHError(f"AH 'Mijn lijst' bijwerken mislukt (HTTP {s}): {txt[:200]}")
        s, _, js, _ = self._call("/mobile-services/shoppinglist/v2/items", token=tok)
        return {"regels": len((js or {}).get("items", []))}
