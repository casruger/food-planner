"""Gedeelde hulpjes: opslag in %USERPROFILE%\\.foodplanner, HTTP, tijd in Amsterdam."""
import datetime
import json
import os
import urllib.error
import urllib.request

STORE_DIR = os.path.join(os.path.expanduser("~"), ".foodplanner")

try:
    from zoneinfo import ZoneInfo
    AMS = ZoneInfo("Europe/Amsterdam")
except Exception:  # geen tzdata: zelf rekenen met de EU-zomertijdregel
    AMS = None


def load_json(name, default):
    try:
        with open(os.path.join(STORE_DIR, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(name, data):
    os.makedirs(STORE_DIR, exist_ok=True)
    path = os.path.join(STORE_DIR, name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def http(url, body=None, headers=None, method=None, timeout=30):
    """Geeft (status, headers, json-of-None, ruwe-tekst)."""
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers or {},
                                 method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, hdrs, raw = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        status, hdrs, raw = e.code, e.headers, e.read()
    text = raw.decode("utf-8", "replace")
    try:
        js = json.loads(text) if text else None
    except ValueError:
        js = None
    return status, hdrs, js, text


def _last_sunday(year, month):
    d = datetime.date(year, month + 1, 1) - datetime.timedelta(days=1) if month < 12 else datetime.date(year, 12, 31)
    return d - datetime.timedelta(days=(d.weekday() + 1) % 7)


def to_local(iso):
    dt = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if AMS:
        return dt.astimezone(AMS)
    utc = dt.astimezone(datetime.timezone.utc)
    y = utc.year
    start = datetime.datetime.combine(_last_sunday(y, 3), datetime.time(1), datetime.timezone.utc)
    end = datetime.datetime.combine(_last_sunday(y, 10), datetime.time(1), datetime.timezone.utc)
    off = 2 if start <= utc < end else 1
    return utc.astimezone(datetime.timezone(datetime.timedelta(hours=off)))


def now_local():
    return to_local(datetime.datetime.now(datetime.timezone.utc).isoformat())


def next_monday():
    today = now_local().date()
    return today + datetime.timedelta(days=(7 - today.weekday()) % 7 or 7)


def in_window(a, b, day, start_h=8, end_h=17):
    """a, b: lokale datetimes. True als het hele moment op `day` tussen start_h en end_h valt."""
    return a.date() == day and a.hour >= start_h and (b.hour, b.minute) <= (end_h, 0) and b.date() == day
