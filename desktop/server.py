"""
Boodschappen-bestelhulp (lokaal op de computer, zie README.md).
Start:  python desktop/server.py (of dubbelklik Boodschappen.cmd)   -> opent http://127.0.0.1:8765 in je browser.
Gegevens (sleutels, instellingen, productkeuzes) staan in %USERPROFILE%\\.foodplanner
"""
import json
import os
import socket
import sys
import threading
import traceback
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import http, load_json, save_json, window_from_config, DAGEN  # noqa: E402
from ah import AH, AHError, LOGIN_URL  # noqa: E402
from picnic import Picnic, PicnicError  # noqa: E402
from matching import count_needed, rank  # noqa: E402

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
ah = AH()
picnic = Picnic()
pool = ThreadPoolExecutor(8)


# ---------------- Sheet ----------------
def read_list():
    cfg = load_json("config.json", {})
    url = cfg.get("sheet_url")
    if not url:
        raise ValueError("Vul eerst de Sheet-URL in bij Instellingen")
    if "docs.google.com" in url or not url.rstrip("/").endswith("/exec"):
        raise ValueError("Dit is niet de Apps Script-link. Vul bij Instellingen de link in die eindigt op /exec "
                         "(staat in de app op je telefoon onder Instellingen).")
    s, _, js, txt = http(url + ("&" if "?" in url else "?") + "action=state", timeout=40)
    if s != 200 or not js or not js.get("ok"):
        raise ValueError(f"Sheet lezen mislukt (HTTP {s})")
    st = js.get("state") or {}
    lst = st.get("shoppingList")
    if lst is None:
        raise ValueError("De Sheet heeft nog geen uitgerekende lijst. Open de app op je telefoon één keer "
                         "(met de nieuwe versie), dan komt hij erin.")
    return [it for it in lst if not it.get("checked")], st.get("updatedAt")


def qty_label(it):
    parts = []
    if it.get("qty") is not None:
        q = it["qty"]
        parts.append(str(int(q)) if float(q).is_integer() else str(q).replace(".", ","))
    parts += it.get("extra") or []
    s = " + ".join(parts)
    return (s + " " + (it.get("unit") or "")).strip()


# ---------------- vergelijken ----------------
def build_shop(shop, it, choices):
    name = it["name"]
    remembered = (choices.get(name) or {}).get(shop)
    try:
        cands = (ah if shop == "ah" else picnic).search(name, 10)
    except (AHError, PicnicError) as e:
        if str(e) == "LOGIN":
            raise
        return {"error": str(e), "cands": [], "sel": None}
    cands = rank(name, cands, it.get("unit") or "")[:6]
    if remembered:
        ids = [c["id"] for c in cands]
        if remembered["id"] not in ids:
            extra = None
            if shop == "ah":
                extra = ah.products([remembered["id"]]).get(remembered["id"])
            else:
                for c in picnic.search(remembered.get("title") or name, 10):
                    if c["id"] == remembered["id"]:
                        extra = c
                        break
            cands.insert(0, extra or dict(remembered, price=None, missing=True))
    for c in cands:
        c["count"], c["sure"] = count_needed(it.get("qty"), it.get("unit") or "", c.get("size"))
    sel = remembered["id"] if remembered else (cands[0]["id"] if cands else None)
    return {"cands": cands, "sel": sel, "remembered": bool(remembered)}


def compare():
    items, updated = read_list()
    cfg = load_json("config.json", {})
    choices = load_json("keuzes.json", {})
    use_picnic = picnic.logged_in()
    win = window_from_config(cfg)

    def slots_ah():
        try:
            return ah.day_slots(cfg.get("postcode", ""), cfg.get("huisnummer", 0), cfg.get("toevoeging", ""), win)
        except (AHError, ValueError) as e:
            return {"error": str(e), "slots": []}

    def slots_pc():
        if not use_picnic:
            return {"error": "LOGIN", "slots": []}
        try:
            return picnic.day_slots(win)
        except PicnicError as e:
            return {"error": str(e), "slots": []}

    f_ah, f_pc = pool.submit(slots_ah), pool.submit(slots_pc)
    jobs = []
    for it in items:
        jobs.append((it, pool.submit(build_shop, "ah", it, choices),
                     pool.submit(build_shop, "picnic", it, choices) if use_picnic else None))
    rows = []
    for it, ja, jp in jobs:
        try:
            pc = jp.result() if jp else {"error": "LOGIN", "cands": [], "sel": None}
        except PicnicError:
            pc = {"error": "LOGIN", "cands": [], "sel": None}
        rows.append({"name": it["name"], "qty": qty_label(it), "cat": it.get("cat") or "",
                     "ah": ja.result(), "picnic": pc})
    return {"items": rows, "updatedAt": updated,
            "slots": {"ah": f_ah.result(), "picnic": f_pc.result()},
            "picnic_min": cfg.get("picnic_min"), "ah_min": cfg.get("ah_min"),
            "window": {"dag": DAGEN[win[0]], "van": "%02d:%02d" % win[1], "tot": "%02d:%02d" % win[2]}}


def save_choices(sel):
    """sel: {naam: {ah: {id,title,size}, picnic: {...}}}"""
    choices = load_json("keuzes.json", {})
    for name, shops in sel.items():
        cur = choices.setdefault(name, {})
        for shop in ("ah", "picnic"):
            c = (shops or {}).get(shop)
            if c and c.get("id"):
                cur[shop] = {"id": c["id"], "title": c.get("title"), "size": c.get("size")}
    save_json("keuzes.json", choices)


# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, obj=None, ctype="application/json", raw=None):
        data = raw if raw is not None else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def _guard(self):
        # alleen verzoeken van deze pagina zelf (geen andere websites die localhost aanroepen)
        origin = self.headers.get("Origin")
        return origin in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, raw=f.read(), ctype="text/html")
        if p.path == "/api/status":
            cfg = load_json("config.json", {})
            return self._send(200, {"ok": True, "config": {k: cfg.get(k) for k in
                                                         ("sheet_url", "postcode", "huisnummer", "toevoeging",
                                                          "picnic_min", "ah_min", "dag", "van", "tot")},
                                    "ah": ah.logged_in(), "picnic": picnic.logged_in(),
                                    "ah_login_url": LOGIN_URL})
        self._send(404, {"ok": False, "error": "niet gevonden"})

    def do_POST(self):
        if not self._guard():
            return self._send(403, {"ok": False, "error": "geweigerd"})
        path = urllib.parse.urlparse(self.path).path
        try:
            b = self._body()
            if path == "/api/config":
                cfg = load_json("config.json", {})
                for k in ("sheet_url", "postcode", "huisnummer", "toevoeging", "picnic_min", "ah_min", "dag", "van", "tot"):
                    if k in b:
                        cfg[k] = b[k]
                save_json("config.json", cfg)
                return self._send(200, {"ok": True})
            if path == "/api/compare":
                return self._send(200, dict(ok=True, **compare()))
            if path == "/api/choices":
                save_choices(b.get("selection") or {})
                return self._send(200, {"ok": True})
            if path == "/api/picnic/login":
                return self._send(200, {"ok": True, "result": picnic.login(b.get("email", ""), b.get("password", ""))})
            if path == "/api/picnic/verify":
                picnic.verify(b.get("code", ""))
                return self._send(200, {"ok": True})
            if path == "/api/picnic/cart":
                return self._send(200, {"ok": True, "cart": picnic.cart()})
            if path == "/api/prepare/picnic":
                save_choices(b.get("selection") or {})
                return self._send(200, {"ok": True, "result": picnic.prepare(b.get("items") or [], b.get("slot_id"))})
            if path == "/api/prepare/ah":
                save_choices(b.get("selection") or {})
                return self._send(200, {"ok": True, "result": ah.put_in_list(b.get("items") or [])})
            if path == "/api/ah/code":
                ah.exchange_code(b.get("code", ""))
                return self._send(200, {"ok": True})
            self._send(404, {"ok": False, "error": "niet gevonden"})
        except PicnicError as e:
            self._send(200, {"ok": False, "error": "Log opnieuw in bij Picnic" if str(e) == "LOGIN" else str(e),
                             "login": "picnic" if str(e) == "LOGIN" else None})
        except (AHError, ValueError) as e:
            self._send(200, {"ok": False, "error": str(e)})
        except Exception as e:  # onverwacht: toon het, zodat we het kunnen oplossen
            traceback.print_exc()
            self._send(200, {"ok": False, "error": f"Onverwachte fout: {e}"})


def already_running():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def main():
    url = f"http://127.0.0.1:{PORT}/"
    if already_running():
        webbrowser.open(url)
        return
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("Boodschappen-hulp draait op", url)
    print("Laat dit venster open; sluit het om te stoppen.")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
