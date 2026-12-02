# Beszállítói árlista → webshop import

## Fájlok
- `convert.py` – az átalakító (Python 3, csak beépített modulok)
- `input/` – a kapott bemeneti fájlok (`supplier_pricelist.csv`, `webshop_import_minta.csv`)
- `output/webshop_import.csv` – a feltölthető importfájl (9 termék, 20 változat)
- `output/ellenorizendo.csv` – a kézi ellenőrzést igénylő sorok (7 tétel), indoklással

Futtatás: `python3 convert.py` (alapból az `input/supplier_pricelist.csv`-t olvassa, és az `output/` mappába ír)

Sikeres feldolgozás után a program a beolvasott árlistát áthelyezi az `input/feldolgozott/` mappába, időbélyeggel a nevében (pl. `supplier_pricelist_2026-12-02_221950.csv`).
Így ugyanaz a fájl nem kerül kétszer feldolgozásra, és a korábbi árlisták megmaradnak.
Az áthelyezés csak a kimenetek kiírása után történik, így hiba esetén az eredeti fájl a helyén marad.
Új árlista feldolgozásához tedd be az `input/` mappába `supplier_pricelist.csv` néven, vagy add meg az útvonalát: `python3 convert.py <fájl.csv>`.

## Hogyan készült
A szkript soronként validálja a beszállítói adatokat (név, szín, méret, ár, készlet).
Ha egy sort nem lehet biztosan átalakítani, az az `ellenorizendo.csv`-be kerül, és nem kerül az importba.
A fordítások, a színnevek és a US→EU mérettáblázat a fájl elején lévő szótárakban vannak.
Ha valamelyikből hiányzik egy érték, a szkript nem találgat, hanem a sort ellenőrzésre küldi.
Az ár számítása: nettó EUR × 395 × 1,27, Decimal-lal számolva, majd felkerekítve a következő …990-re.
A változatokat a magyar terméknévből képzett `Handle` szerint csoportosítja, és a `Title` mezőt csak az első sorba írja, a mintának megfelelően.
Az egy méretben kapható termékeknél a méret „Egy méret” lesz, szintén a minta szerint.
Készült a Claude Code segítségével (Claude Opus 5.5): a kódot, a fordításokat és a validálási szabályokat vele írtam meg, a kimenetet pedig kézzel ellenőriztem.

## Döntések ott, ahol a feladat nem volt egyértelmű
A 990-re kerekítést mindig felfelé végeztem (pl. 11 287 Ft → 11 990 Ft), hogy az eladási ár ne essen a kiszámított bruttó ár alá.
Mivel a beszállító nem adott mérettáblázatot, a US→EU átváltáshoz egy elterjedt sportcipő-táblázatot használtam, nemenként külön (pl. férfi US 9 = 42,5, női US 7 = 38).
Ezt élesítés előtt egyeztetni kell a beszállítóval, ezért a táblázat a kódban egy helyen cserélhető.
Az unisex cipőknél nem derül ki, hogy a US méret férfi vagy női, ezért ezek ellenőrzésre kerültek.
Szintén ellenőrzésre került a US méretű sorok közé keveredett UK méret, a 0,00-s és a „4590” formátumú ár, valamint a hiányzó készlet.
A „8,20” tizedesvesszős árat egyértelműnek tekintettem, és elfogadtam.
A teljesen azonos duplikált sort csak egyszer importáltam, a készletét nem adtam össze, de jeleztem az ellenőrizendő listában.
A terméknevek elé „Férfi”/„Női” előtagot tettem, mert a méretezés nemfüggő; a „Skate Pro” márkajellegű modellnevet nem fordítottam le.
