# dwg2web

Převede 3D výkres AutoCAD (DWG) na webovou 3D vizualizaci: glTF (`.glb`) a jeden
samostatný HTML soubor s prohlížečem three.js.

```bash
python dwg2web.py model.dwg -o vystup/
```

Výstup ve `vystup/`:

| soubor | obsah |
|---|---|
| `model.html` | prohlížeč (GLB je vložený uvnitř, stačí otevřít dvojklikem) |
| `model.glb` | glTF 2.0, uzel = vrstva, materiál = barva |
| `model.report.json` | co se načetlo a co ne |

Prohlížeč umí otáčení, posun, zoom ke kurzoru, zapínání a vypínání vrstev
(s vyhledáváním), stíny, hrany, podlahu s mřížkou a tlačítka **Pohled shora**,
**Izometrie** a **Celý model** (klávesy T / I / F). Three.js se načítá z CDN
jsdelivr, takže prohlížeč potřebuje internet.

## Co se načítá

| DXF/DWG entita | zpracování |
|---|---|
| 3DFACE, SOLID, TRACE | plochy (SOLID/TRACE s tloušťkou jako hranol) |
| MESH | polygonová síť |
| POLYLINE polyface / polymesh | polygonová síť |
| 3DSOLID, REGION, BODY, *SURFACE | ACIS (SAT/SAB): roviny, válce, kužely, koule, anuloidy |
| LINE, ARC, CIRCLE, LWPOLYLINE, 2D POLYLINE s tloušťkou | vysunuté stěny (kružnice jako uzavřený válec) |
| čáry a křivky bez tloušťky | drátový model (`--no-lines` je vypne) |
| INSERT, MINSERT | rekurzivně včetně transformací, vnoření, zrcadlení a barvy BYBLOCK |
| ACAD_PROXY_ENTITY | proxy grafika, pokud ji soubor obsahuje |

Barvy: true color → ACI → BYLAYER (barva vrstvy) → BYBLOCK (barva vkládajícího
bloku). Entity na vrstvě „0“ uvnitř bloku přebírají vrstvu bloku. Vypnuté a
zmrazené vrstvy jsou v prohlížeči na začátku skryté.

Texty, kóty, šrafy, body a podobné 2D anotace se přeskakují a v reportu jsou
uvedené zvlášť.

## Jak to funguje

1. **DWG → DXF** přes `dwg2dxf` z LibreDWG. Když chybí, program zkusí
   `apt-get`/`dnf`/`brew`; když to nejde, stáhne
   [LibreDWG 0.13.3](https://github.com/LibreDWG/libredwg/releases/tag/0.13.3)
   z GitHubu a sestaví ho do `~/.local/share/dwg2web/` (potřebuje překladač C a make).
   Jinou cestu k `dwg2dxf` lze zadat proměnnou `DWG2DXF`.
2. **ACIS tělesa.** LibreDWG data těles ve všech verzích do DXF nezapisuje, proto:
   * DWG 2013 a 2018 (AC1027/AC1032): `dwg_acds.py` čte SAB přímo ze sekce
     `AcDb:AcDsPrototype_1b` souboru DWG (dešifrování hlavičky R2004, LZ77,
     datové segmenty AcDs);
   * DWG 2004–2010: SAB z `dwgread -O JSON`;
   * R13–2000: SAT z DXF (opravuje zalomené záznamy a starý formát ACIS 1.x).
3. **Teselace** (`acis_tess.py`). ezdxf umí jen rovinné stěny, proto se
   zakřivené plochy převádí do parametrického prostoru (u,v), triangulují se
   (earcut s otvory a vnitřní mřížkou) a pak se zjemňují Delaunayovým
   prohazováním a bisekcí hran. Nepodporované plochy (spline-surface) se
   aproximují rovinou a v reportu jsou označené.
4. **Odolnost.** Opravuje chyby, které LibreDWG zapisuje do DXF (chybějící SEQEND,
   zalomené texty), a objekty daleko od modelu (chybná data) ignoruje při
   nastavení kamery.

## Program pro Windows (bez instalace)

Samostatný program `dwg2web.exe` sestavuje GitHub Actions (workflow *dwg2web – Windows program*):
v repozitáři **Releases → dwg2web – program pro Windows** stáhněte `dwg2web-windows.zip`,
rozbalte a spusťte `dwg2web\dwg2web.exe`. Otevře se okno programu; výkres (DWG/DXF) do něj
přetáhněte nebo vyberte – program sám pozná 2D trasu vedení (→ 3D vedení, jen projektovaná
část) nebo 3D výkres (→ 3D model). Výsledek se zobrazí hned v okně a uloží do
`Dokumenty\dwg2web-vystupy\<výkres>\` (HTML lze poslat komukoli – funguje i bez internetu).
Nic se neinstaluje (LibreDWG i three.js jsou součástí), výkres se nikam neodesílá.
Potřebuje Windows 10/11 (WebView2 je jejich součástí).

Bez Windows verze: `python app.py` (okno přes `pywebview`, jinak stránka v prohlížeči),
převod bez okna: `python app.py --cli výkres.dwg -o složka`.

## trasa3d – 3D vedení z 2D výkresu trasy

`trasa3d.py` postaví 3D model venkovního vedení VN z běžného půdorysného výkresu
(koordinační situace ČEZ Distribuce), který sám žádnou 3D geometrii nemá:

```bash
python trasa3d.py Test.dwg -o vystup/
```

Z výkresu čte:

* podpěrné body – bloky na vrstvách `PB 22 kV`, `PB 35 kV`, `Stanice vn`,
* popisky – číslo (SJZ), `10,5 m/3 kN`, typ konzoly, vodič (`Popiskový text - …`),
* projektové texty – `Nový PB č. 16 / 10,5 m/15 kN`, `Souřadnice nového PB č. N X= Y=`,
  vybavení PB (Pařát III kotevní, rovinná odbočná, ONZ + úsekový odpínač, trafostanice),
* rozpětí – polylinie `Vedení … kV venkovní` a čáry kreslené z PB do PB (nová odbočka).

Značení PB podle KL A0201.201A: typ `JB l/F` z popisku (`10,5 m/20 kN`), barevné čelo vrcholu
podle vrcholové síly (3 kN černá, 6 zelená, 10 červená, 12 žlutá, 15 modrá, 20 růžová,
25 žlutá/červená), krycí hlavice, štítek 4,0 m od paty; rozměry d1/d2 a hloubka založení
podle výrobce (Sloupárna Majdalena / ELV Produkt – z textu výkresu, nebo `--vyrobce M|E`).

K projektovaným PB se přidá i **kabelové vedení NN** (polylinie na vrstvě `Vedení nn kabelové`
nebo s typem čáry `Silnop*`, uložení 0,7 m), **skříň v pilíři** (SS 100–300 dle KL A411.003F:
pilíř 320×220×1815 mm, 1200 mm nad terénem) a **uzemnění** – ekvipotenciální kruhy FeZn 30x4
podle kružnic ve výkresu (vnitřní v hloubce 0,5 m, vnější 1,0 m), svod se zkušební svorkou 1,8 m.

Model obsahuje jen vedení a jeho součásti: betonové sloupy JB, konzoly (rovinná lehká/těžká,
Pařát III, odbočná, pro koncovky), podpěrné izolátory a kotevní řetězce, vodiče s průvěsem,
úsekové odpínače, kabelové svody a sloupové trafostanice BTS. Rozměry podle katalogových listů
ČEZ Distribuce (A0201.201A, A202.022I, A202.023J, B500.001F, A206.001N). Průvěs se počítá
z hmotnosti vodiče při vodorovném napětí 25 MPa, terén je rovný (0,00).

Modelují se jen **projektované (nové) PB** a rozpětí mezi nimi; vodiče do stávající sítě
jsou naznačeny jen prvními 12 m. Přepínač `--stavajici` vymodeluje i stávající PB.
Když výkres obsahuje více kopií trasy, vybere se část s projektovanými (novými) PB;
`--vse` vymodeluje všechny. Prohlížeč ukazuje u sloupů popisky (číslo, typ, nový/stávající).
Údaje, které ve výkresu chybí (např. výška „Nezjištěno“), se doplní výchozími hodnotami
a vypíšou v poznámce.

## Parametry

```
python dwg2web.py VSTUP.dwg|VSTUP.dxf [-o ADRESAR] [--no-lines] [--no-embed]
                  [--no-install] [--keep-dxf]
```

* `--no-embed`: GLB se nevloží do HTML (HTML pak musí běžet přes HTTP server)
* `--keep-dxf`: ponechá převedený DXF ve výstupním adresáři
* `--no-install`: neinstaluje LibreDWG automaticky

## Testy

`tests/make_test_model.py` vygeneruje testovací 3D výkres se všemi
podporovanými typy (ACIS válec, kužel, koule, polokoule, anuloid, kvádr s
otvorem, MESH, polyface, polymesh, vysunuté křivky, vnořené, otočené a
zrcadlené bloky, MINSERT, vypnutá vrstva):

```bash
python tests/make_test_model.py test_3d.dxf
python dwg2web.py test_3d.dxf -o vystup/
```

## Závislosti

Python 3.9+, `ezdxf` ≥ 1.1 a `numpy` (chybějící se doinstalují automaticky),
LibreDWG (`dwg2dxf`, `dwgread`).

## Webová verze (běží v prohlížeči)

`web/` obsahuje stránku, která převádí výkres celý v prohlížeči – bez instalace a bez serveru:
DWG → DXF dělá LibreDWG zkompilovaná do WebAssembly (`@mlightcad/libredwg-web`),
3D model staví stejný Python kód (`trasa3d.py`, `dwg2web.py`) v Pyodide.

    python tools/build_web.py VYSTUP      # stáhne libredwg-web a ezdxf, složí stránku do VYSTUP

Výsledek (index.html, worker.js, viewer.html, libredwg-web.js/.wasm, pylib.json) stačí nahrát
na libovolný statický hosting. Pyodide i numpy jsou přibalené (bez archivů ZIP/WHL, které stránky v Claude
nepustí: knihovna Pythonu a balíčky jako JSON, binární moduly jako .wasm) – stránka nic nestahuje z cizích serverů.

## 3D model do ZWCADu / AutoCADu (DXF → DWG)

Ke každému modelu se zapíše i `*_vedeni3d.dxf` (resp. `*_3d.dxf`): 3D síťové plochy (POLYFACE) po
vrstvách s barvami, popisky jako MTEXT, jednotky metry, **v souřadnicích původního výkresu** –
připojený jako externí reference nebo vložený do 2D výkresu sedí přesně na trasu.
V ZWCADu stačí DXF otevřít a *Uložit jako → DWG*. (`--no-dxf` zápis vypne.)
V programu pro Windows je tlačítko „Otevřít 3D v ZWCADu“, ve webové verzi „Stáhnout 3D pro ZWCAD“
(DXF zabalený v ZIPu).

