"""
Wordt door Windows gestart als de browser na het AH-inloggen naar appie://login-exit?code=... gaat
(eenmalig gekoppeld via setup.ps1). Wisselt de code om voor een sleutel en opent de bestelhulp weer.
"""
import os
import sys
import urllib.parse
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ah import AH  # noqa: E402

PAGE = "http://127.0.0.1:8765/"


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else ""
    code = (urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("code") or [""])[0]
    try:
        if not code:
            raise ValueError("geen code")
        AH().exchange_code(code)
        webbrowser.open(PAGE + "?ah=ok")
    except Exception:
        webbrowser.open(PAGE + "?ah=fout")


if __name__ == "__main__":
    main()
