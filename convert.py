"""Beszállítói árlista -> webshop importfájl.

Használat:  python3 convert.py [bemeneti_arlista.csv] [kimeneti_mappa]
Alapból:    input/supplier_pricelist.csv  ->  output/webshop_import.csv, output/ellenorizendo.csv
Sikeres feldolgozás után a bemeneti fájl átkerül a mellette lévő "feldolgozott" mappába
(időbélyeggel a nevében), így ugyanaz a fájl nem kerül kétszer feldolgozásra.
"""
import csv
import math
import re
import shutil
import sys
from datetime import datetime
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

EUR_HUF = Decimal("395")
VAT = Decimal("1.27")

# --- Fordítótáblák -----------------------------------------------------------
# Ami nincs benne a táblában, az az "ellenőrizendő" listába kerül (nem találgatunk).
PRODUCT_NAMES = {
    "Classic Canvas Low": "klasszikus alacsony szárú vászoncipő",
    "Skate Pro Mid": "Skate Pro középmagas szárú gördeszkás cipő",
    "Platform Low": "alacsony szárú platformcipő",
    "Hi-Top Suede": "magas szárú velúrcipő",
    "Slip-On Checkerboard": "sakktáblamintás belebújós cipő",
    "Daypack 24L": "hátizsák 24 l",
    'Laptop Sleeve 15"': "laptoptok 15 colos",
    "Crew Sock 3-Pack": "zokni (3 pár)",
    "Beanie Knit": "kötött sapka",
    "Logo Tee": "logós póló",
}
GENDER_PREFIX = {"Men": "Férfi ", "Women": "Női ", "Unisex": ""}
COLOURS = {
    "Black/White": "Fekete/fehér",
    "Black": "Fekete",
    "White": "Fehér",
    "Navy": "Sötétkék",
    "Grey": "Szürke",
    "Burgundy": "Bordó",
}
# US -> EU cipőméret (elterjedt sportcipő-mérettáblázat). A beszállító saját
# táblázata eltérhet – élesítés előtt egyeztetendő, itt egy helyen cserélhető.
US_TO_EU = {
    "Men": {"7": "40", "7.5": "40.5", "8": "41", "8.5": "42", "9": "42.5",
            "9.5": "43", "10": "44", "10.5": "44.5", "11": "45"},
    "Women": {"6": "36.5", "6.5": "37.5", "7": "38", "7.5": "38.5", "8": "39"},
}
APPAREL_SIZES = {"S/M", "L/XL", "S", "M", "L", "XL"}


def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def gross_huf(net_eur: Decimal) -> int:
    """Nettó EUR -> bruttó Ft, felfelé kerekítve a következő ...990-re."""
    gross = net_eur * EUR_HUF * VAT
    return int(math.ceil((gross + 10) / 1000)) * 1000 - 10


def parse_price(raw: str):
    raw = raw.strip()
    # Tizedesvessző elfogadva (8,20), de csak egyértelmű, 2 tizedesjegyes alakban.
    if re.fullmatch(r"\d+,\d{2}", raw):
        raw = raw.replace(",", ".")
    if not re.fullmatch(r"\d+\.\d{2}", raw):
        return None, f"Az ár formátuma nem egyértelmű ('{raw}'); pl. 4590 lehet 45.90 elírása is"
    try:
        p = Decimal(raw)
    except InvalidOperation:
        return None, f"Érvénytelen ár: '{raw}'"
    if p <= 0:
        return None, f"Nulla vagy negatív ár ({raw} EUR)"
    return p, None


def convert_size(raw: str, gender: str):
    raw = raw.strip()
    if raw == "OS":
        return "Egy méret", None
    if raw in APPAREL_SIZES:
        return raw, None
    m = re.fullmatch(r"(US|UK|EU)\s*(\d+(?:\.5)?)", raw)
    if not m:
        return None, f"Ismeretlen méretformátum: '{raw}'"
    system, num = m.groups()
    if system == "EU":
        return num, None
    if system == "UK":
        return None, (f"UK méret ({raw}) a többi US méretű sor között – adathiba lehet, "
                      "és a UK->EU átváltás márkánként eltér")
    if gender == "Unisex":
        return None, f"Unisex terméknél nem egyértelmű, hogy a {raw} férfi vagy női US méret"
    eu = US_TO_EU.get(gender, {}).get(num)
    if eu is None:
        return None, f"Nincs US->EU átváltás: {gender} {raw}"
    return eu.replace(".", ","), None   # magyar tizedesvessző: 42,5


def main():
    base = Path(__file__).resolve().parent   # a szkript mappája, így bárhonnan futtatható
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else base / "input" / "supplier_pricelist.csv"
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else base / "output"

    if not src.exists():
        print(f"Nincs feldolgozandó fájl: {src}")
        print(f"(A korábban feldolgozott fájlok itt vannak: {src.parent / 'feldolgozott'})")
        sys.exit(1)

    with src.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        header = reader.fieldnames or []   # még nyitott fájlnál kell kiolvasni
        rows = list(reader)

    # Hibás vagy üres fájlnál leállunk, mielőtt bármit kiírnánk vagy áthelyeznénk:
    # így nem íródik felül az előző jó import, és a bemenet a helyén marad.
    required = ["Supplier SKU", "Style Name", "Colour", "Gender", "Size", "Net Price (EUR)", "Qty"]
    missing = [c for c in required if c not in header]
    if missing:
        print(f"HIBA: a fájlból hiányzó oszlop(ok): {', '.join(missing)} ({src})")
        print("Semmi nem lett kiírva vagy áthelyezve.")
        sys.exit(1)
    if not rows:
        print(f"HIBA: a fájlban nincs adatsor ({src}). Semmi nem lett kiírva vagy áthelyezve.")
        sys.exit(1)

    products = {}   # handle -> {"title":..., "variants":[...]}  (beszúrási sorrend)
    review = []
    seen = {}       # SKU -> teljes sor (duplikátumszűréshez)

    for line_no, r in enumerate(rows, start=2):
        r = {k: (v or "").strip() for k, v in r.items()}
        sku = r["Supplier SKU"]
        problems = []

        if sku in seen:
            if seen[sku] == r:
                review.append([line_no, sku, r["Style Name"],
                               "Teljesen azonos duplikált sor – csak egyszer került az importba (készlet nem lett összeadva)"])
            else:
                review.append([line_no, sku, r["Style Name"],
                               "Ismétlődő SKU eltérő adatokkal – kimaradt"])
            continue
        seen[sku] = r

        style, gender = r["Style Name"], r["Gender"]
        name = PRODUCT_NAMES.get(style)
        if name is None:
            problems.append(f"Nincs magyar terméknév: '{style}'")
        if gender not in GENDER_PREFIX:
            problems.append(f"Ismeretlen nem: '{gender}'")
        colour = COLOURS.get(r["Colour"])
        if colour is None:
            problems.append(f"Nincs magyar színnév: '{r['Colour']}'")

        size, err = convert_size(r["Size"], gender)
        if err:
            problems.append(err)
        price, err = parse_price(r["Net Price (EUR)"])
        if err:
            problems.append(err)
        qty = r["Qty"]
        if not qty.isdigit():
            problems.append(f"Hiányzó vagy érvénytelen készlet: '{qty}'")

        if problems:
            review.append([line_no, sku, style, "; ".join(problems)])
            continue

        title = GENDER_PREFIX[gender] + name
        title = title[0].upper() + title[1:]   # a nevek kisbetűvel tárolva (kivéve a "Skate Pro" márkanevet)
        handle = slugify(title)
        prod = products.setdefault(handle, {"title": title, "variants": []})
        prod["variants"].append([colour, size, sku, gross_huf(price), int(qty)])

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "webshop_import.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Handle", "Title", "Option1 Name", "Option1 Value", "Option2 Name",
                    "Option2 Value", "Variant SKU", "Variant Price", "Variant Inventory Qty"])
        for handle, p in products.items():
            for i, (colour, size, sku, price, qty) in enumerate(p["variants"]):
                w.writerow([handle, p["title"] if i == 0 else "", "Szín", colour,
                            "Méret", size, sku, price, qty])

    with (out_dir / "ellenorizendo.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Forrássor", "Supplier SKU", "Style Name", "Indoklás"])
        w.writerows(review)

    # Csak a kimenetek sikeres kiírása UTÁN helyezzük át a bemenetet, így hiba esetén
    # az eredeti fájl a helyén marad. Az időbélyeg miatt a korábbiak nem íródnak felül.
    done_dir = src.parent / "feldolgozott"
    done_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    target = done_dir / f"{src.stem}_{stamp}{src.suffix}"
    n = 2
    while target.exists():   # ugyanabban a másodpercben is egyedi név, sosem ír felül
        target = done_dir / f"{src.stem}_{stamp}_{n}{src.suffix}"
        n += 1
    try:
        shutil.move(str(src), str(target))
        moved = f"A bemeneti fájl áthelyezve: {target}"
    except OSError as e:   # pl. Excelben nyitva van (Windows zárolja)
        moved = f"FIGYELEM: a bemeneti fájlt nem sikerült áthelyezni ({e}); helyezd át kézzel."

    n_var = sum(len(p["variants"]) for p in products.values())
    print(f"{len(rows)} forrássor -> {len(products)} termék, {n_var} változat; "
          f"{len(review)} ellenőrizendő tétel")
    print(moved)


if __name__ == "__main__":
    main()
