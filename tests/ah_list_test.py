"""AH 'Mijn lijst'-test: 1 product toevoegen en terugzetten. Gebruikt bewaarde sleutel uit ah_cart_test.py."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ah_cart_test as A

P = A.TEST_PRODUCT
res = {"steps": []}
def log(step, **i):
    res["steps"].append({"step": step, **i}); print(f"[{step}]", json.dumps(i, ensure_ascii=False)[:700])

def items():
    s, js = A.call("/mobile-services/shoppinglist/v2/items")
    lst = (js or {}).get("items", []) if isinstance(js, dict) else []
    q = 0
    for it in lst:
        if ((it.get("productDetails") or {}).get("product") or {}).get("webshopId") == P or it.get("productId") == P:
            q = it.get("quantity") or 0
    return s, lst, q, js

def patch(q):
    body = {"items": [{"description": "", "strikeThrough": False, "originCode": "PRD", "productId": P,
                       "type": "SHOPPABLE", "searchTerm": "", "quantity": q}]}
    return A.call("/mobile-services/shoppinglist/v2/items", body, method="PATCH")

if not A.login(None): sys.exit()
s, lst, q0, raw = items()
log("begin", http=s, regels=len(lst), uien_aantal=q0, keys=sorted(raw.keys()) if isinstance(raw, dict) else raw,
    voorbeeld_keys=sorted(lst[0].keys()) if lst else None)
s, js = patch(q0 + 1); log("toegevoegd", http=s, fout=None if s in (200, 204) else js)
s, lst, q1, _ = items(); log("na_toevoegen", http=s, regels=len(lst), uien_aantal=q1)
s, js = patch(q0); log("teruggezet", http=s, fout=None if s in (200, 204) else js)
s, lst, q2, _ = items(); log("eind", http=s, regels=len(lst), uien_aantal=q2, zelfde=q2 == q0)
# kijken of er een prijs/totaal endpoint is voor de lijst via GraphQL
s, js = A.call("/graphql", {"query": "query { basket { summary { price { totalPrice { amount } } } } }"})
log("basket_graphql", http=s, antwoord=json.dumps(js)[:400])
json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ah_list_result.json"), "w"), indent=1)
