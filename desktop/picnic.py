"""Picnic via de (onofficiële) app-API."""
import hashlib
import secrets
import threading
import time
import urllib.parse

from common import http, load_json, save_json, to_local, next_weekday, in_window

BASE = "https://storefront-prod.nl.picnicinternational.com/api/15"
AGENT = "30100;1.206.1-#15408"


class PicnicError(Exception):
    pass


class Picnic:
    def __init__(self):
        self._lock = threading.Lock()
        st = load_json("picnic.json", {})
        self.token = st.get("token")
        self.did = st.get("did") or secrets.token_hex(8).upper()
        self._checked_at, self._checked_ok = 0, False

    def _save(self):
        save_json("picnic.json", {"token": self.token, "did": self.did})
        self._checked_at = 0

    def _call(self, path, body=None, picnic_headers=True, method=None):
        h = {"User-Agent": "okhttp/4.9.0", "Content-Type": "application/json; charset=UTF-8"}
        if picnic_headers:
            h["x-picnic-agent"] = AGENT
            h["x-picnic-did"] = self.did
        if self.token:
            h["x-picnic-auth"] = self.token
        s, hdrs, js, txt = http(BASE + path, body, h, method)
        new = hdrs.get("x-picnic-auth") if hdrs else None
        if new and new != self.token:
            with self._lock:
                self.token = new
                self._save()
        if s == 401 and path not in ("/user/login",):
            raise PicnicError("LOGIN")
        return s, js

    # ---------- inloggen ----------
    def logged_in(self):
        if not self.token:
            return False
        if time.time() - self._checked_at < 60:
            return self._checked_ok
        try:
            s, _ = self._call("/cart")
            ok = s == 200
        except PicnicError:
            ok = False
        self._checked_at, self._checked_ok = time.time(), ok
        return ok

    def login(self, email, password):
        self.token = None
        s, js = self._call("/user/login", {"key": email, "secret": hashlib.md5(password.encode()).hexdigest(),
                                           "client_id": 30100})
        if s != 200:
            msg = ((js or {}).get("error") or {}).get("message") or f"HTTP {s}"
            raise PicnicError("Inloggen mislukt: " + msg)
        if js and js.get("second_factor_authentication_required"):
            s, js = self._call("/user/2fa/generate", {"channel": "SMS"})
            if s not in (200, 204):
                raise PicnicError(f"Sms aanvragen mislukt (HTTP {s})")
            return "sms"
        self._save()
        return "ok"

    def verify(self, code):
        s, js = self._call("/user/2fa/verify", {"otp": code.strip()})
        if s not in (200, 204):
            msg = ((js or {}).get("error") or {}).get("message") or f"HTTP {s}"
            raise PicnicError("Sms-code klopt niet: " + msg)
        self._save()

    # ---------- producten ----------
    @staticmethod
    def _tiles(node, out, seen):
        if isinstance(node, dict):
            su = node.get("sellingUnit")
            if isinstance(su, dict) and su.get("name") and su.get("id") not in seen:
                seen.add(su.get("id"))
                price = su.get("display_price")
                out.append({"id": su.get("id"), "title": su.get("name"), "size": su.get("unit_quantity") or "",
                            "price": price / 100 if isinstance(price, (int, float)) else None,
                            "img": ("https://storefront-prod.nl.picnicinternational.com/static/images/"
                                    + su["image_id"] + "/small.png") if su.get("image_id") else None})
            for v in node.values():
                Picnic._tiles(v, out, seen)
        elif isinstance(node, list):
            for v in node:
                Picnic._tiles(v, out, seen)

    def search(self, query, size=10):
        s, js = self._call("/pages/search-page-results?search_term=" + urllib.parse.quote(query))
        if s != 200:
            raise PicnicError(f"Picnic zoeken mislukt (HTTP {s})")
        out = []
        self._tiles(js, out, set())
        return out[:size]

    # ---------- bezorgmomenten ----------
    def day_slots(self, window=(0, (8, 0), (17, 0))):
        s, js = self._call("/cart/delivery_slots", picnic_headers=False)
        if s != 200:
            raise PicnicError(f"Picnic bezorgmomenten ophalen mislukt (HTTP {s})")
        mon = next_weekday(window[0])
        out = []
        for sl in (js or {}).get("delivery_slots", []):
            a, b = to_local(sl["window_start"]), to_local(sl["window_end"])
            if in_window(a, b, mon, window[1], window[2]):
                out.append({"id": sl["slot_id"], "label": a.strftime("%H:%M") + "–" + b.strftime("%H:%M"),
                            "free": bool(sl.get("is_available")), "fee": 0})
        return {"day": str(mon), "slots": out}

    # ---------- mandje ----------
    def cart(self):
        s, js = self._call("/cart")
        if s != 200:
            raise PicnicError(f"Picnic mandje lezen mislukt (HTTP {s})")
        fees = [f for f in (js.get("fees") or []) if f.get("type") != "SALDO"]
        return {"count": js.get("total_count") or 0, "total": (js.get("total_price") or 0) / 100,
                "checkout_total": (js.get("checkout_total_price") or 0) / 100,
                "fees": [{"name": f.get("name"), "amount": (f.get("amount") or 0) / 100} for f in fees],
                "slot": (js.get("selected_slot") or {}).get("slot_id")}

    def prepare(self, items, slot_id):
        """Mandje leegmaken, items erin, moment kiezen. items: [{id, count}]."""
        s, _ = self._call("/cart/clear", b"", method="POST")
        if s != 200:
            raise PicnicError(f"Mandje leegmaken mislukt (HTTP {s})")
        merged = {}   # zelfde product voor 2 ingrediënten: optellen
        for it in items:
            if it["id"] in merged:
                merged[it["id"]]["count"] = int(merged[it["id"]]["count"]) + int(it["count"])
            else:
                merged[it["id"]] = dict(it)
        items = list(merged.values())
        failed = []
        for it in items:
            s, js = self._call("/cart/add_product", {"product_id": it["id"], "count": int(it["count"])})
            if s != 200:
                failed.append(it.get("title") or it["id"])
        slot_ok = None
        if slot_id:
            s, _ = self._call("/cart/set_delivery_slot", {"slot_id": slot_id})
            slot_ok = s == 200
        return {"failed": failed, "slot_ok": slot_ok, "cart": self.cart()}
