# Generátor negrafických informací (DSŽS) – nástřel

Vyplní tabulky negrafických informací pro jedno SO ve tvaru souboru
„Datový standard final“ podle „02 Datový standard železničních staveb“.

## Soubory

| Soubor | Co to je |
|---|---|
| `ns_generator.py` | program |
| `mapovani_prvku.csv` | náš prvek (Sloup, Konzola, Vodič…) → třída v DSŽS + výchozí texty a kód OTSKP. Upravuje se v Excelu (oddělovač `;`). |
| `vstup_sablona.xlsx` | prázdný vstup: list **Projekt** (hodnoty společné pro SO) a **Prvky** (soupis prvků z výkresu) |
| `podklady/` | DSŽS, Datový standard final, výkresy (není v gitu) |
| `vystup/` | výsledky (není v gitu) |

## Postup

```bash
python3 ns_generator.py sablona vystup/vstup_SO1913501.xlsx --vykres podklady/SO1913501_D12_001.pdf
```
Vyplní se list Prvky (jeden řádek = jeden druh prvku, `Počet` > 1 se rozdělí na samostatné tabulky).
Sloupec s názvem vlastnosti DSŽS (např. `Beton`, `Materiál`, `Délka`) přepíše výchozí hodnotu.

```bash
python3 ns_generator.py generuj --vstup vystup/vstup_SO1913501.xlsx --vykres podklady/SO1913501_D12_001.pdf
```
Výsledek: `vystup/Datovy_standard_final_<SO>.xlsx` (kopie souboru s novým listem) a `…_kontrola.txt`.

## Odkud se berou hodnoty

1. řádek prvku v soupisu
2. `mapovani_prvku.csv`
3. DSŽS: CCI klasifikace, šablona vlastností, barva (číselník barev), třída přesnosti pro fázi projektu
4. list Projekt (část stavby, SO, fáze, reference, zástupné hodnoty 99999 / 77777 / 9999-09-09)

Liniové prvky (šablona s M1) dostanou staničení začátku a konce, ostatní jen staničení.
