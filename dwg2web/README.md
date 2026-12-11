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
