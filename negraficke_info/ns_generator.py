#!/usr/bin/env python3
"""
Generátor negrafických informací (NI) pro 3D model podle Datového standardu
železničních staveb (DSŽS) – nástřel.

Co dělá:
  1. Načte DSŽS (02_Datový standard železničních staveb.xlsx):
     - třídy elementů (CCI klasifikace, šablona vlastností, barva, třída přesnosti),
     - skupiny vlastností (I1, I2, S1, S2, E1, Z1, M1, ... a jejich vlastnosti).
  2. Načte mapování „náš prvek“ -> „třída v DSŽS“ (mapovani_prvku.csv).
  3. Načte vstupní soupis prvků jednoho SO (vstup_SOxxxxxxx.xlsx, listy Projekt a Prvky).
  4. Pro každý prvek vytvoří tabulku NI ve stejném tvaru jako „Datový standard final“
     a vloží ji jako list SOxxx-xx-xx do kopie tohoto souboru.
  5. Vypíše kontrolu: prázdné vlastnosti, zástupné hodnoty, mapování „návrh“ atd.

Použití:
  python ns_generator.py sablona  vstup_SO.xlsx [--vykres SO1913501_D12_001.pdf]
  python ns_generator.py generuj  --vstup vstup_SO.xlsx [--dss ...] [--cil ...] [--vystup ...]
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from copy import copy
from dataclasses import dataclass, field, replace
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side

ZDE = Path(__file__).resolve().parent
VYCHOZI_DSS = ZDE / "podklady" / "02_Datovy_standard_zeleznicnich_staveb_2022-03.xlsx"
VYCHOZI_CIL = ZDE / "podklady" / "Datovy_standard_final.xlsx"
VYCHOZI_MAPOVANI = ZDE / "mapovani_prvku.csv"

PISMENA_SKUPIN = "ISEZMF"  # pořadí skupin vlastností v šabloně
FAZE_POVOLENE = {"trvalý stav", "provizorní stav", "demolice", "stávající stav"}


def norm(s) -> str:
    """Normalizace textu pro porovnávání (mezery, velikost písmen)."""
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def prazdne(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


# --------------------------------------------------------------------------- DSŽS
@dataclass
class TridaElementu:
    list_dss: str
    skupina: str
    typ: str
    cci: list
    sablona: str
    index_barvy: object
    presnost: dict  # fáze -> třída přesnosti


@dataclass
class DSS:
    tridy: list = field(default_factory=list)
    skupiny_vlastnosti: dict = field(default_factory=dict)  # "I1" -> [(název, datový typ, jednotka)]
    barvy: dict = field(default_factory=dict)  # číslo -> "R,G,B"

    def najdi(self, list_dss, skupina, typ):
        kandidati = [t for t in self.tridy if norm(t.typ) == norm(typ)
                     and (not list_dss or norm(t.list_dss) == norm(list_dss))]
        if skupina:
            presne = [t for t in kandidati if norm(t.skupina) == norm(skupina)]
            if presne:
                return presne[0]
        return kandidati[0] if kandidati else None


def nacti_dss(cesta: Path) -> DSS:
    wb = openpyxl.load_workbook(cesta, data_only=True)
    dss = DSS()

    for r in wb["Číselník barev"].iter_rows(min_row=3, values_only=True):
        if r[3] is not None:
            dss.barvy[int(r[3])] = f"{r[0]},{r[1]},{r[2]}"

    for r in wb["Skupiny vlastností"].iter_rows(min_row=3, values_only=True):
        kod, nazev = r[0], r[1]
        if kod and nazev and re.fullmatch(r"[A-Z]\d+", str(kod).strip()):
            dss.skupiny_vlastnosti.setdefault(str(kod).strip(), []).append((nazev, r[2], r[3]))

    for ws in wb.worksheets:
        hlavicka = None
        for r in ws.iter_rows(values_only=True):
            if r and r[0] == "Skupina elementů":
                hlavicka = r
                continue
            if hlavicka is None or len(r) < 24 or not r[11]:
                continue
            dss.tridy.append(TridaElementu(
                list_dss=ws.title,
                skupina=str(r[0] or "").strip(),
                typ=str(r[11]).strip(),
                cci=list(r[5:11]),
                sablona=str(r[18] or "").strip(),
                index_barvy=r[20],
                presnost={"DUR": r[22], "DSP": r[23], "PDPS": r[24], "RDS": r[25]},
            ))
    return dss


def skupiny_ze_sablony(sablona: str) -> list[str]:
    """'+I1+I2+S2+E1+Z1+M4+F1+' -> ['I1','I2','S2','E1','Z1','M4','F1']"""
    return [s for s in sablona.split("+") if s.strip()]


# --------------------------------------------------------------------------- mapování
def nacti_mapovani(cesta: Path) -> dict:
    with open(cesta, encoding="utf-8-sig", newline="") as f:
        radky = list(csv.DictReader(f, delimiter=";"))
    for r in radky:
        for k, v in r.items():
            if isinstance(v, str) and re.fullmatch(r"\d+", v.strip()):
                r[k] = int(v)  # čísla (např. OTSKP 702212) jako číslo, ne text
    return {norm(r["Prvek"]): r for r in radky if r.get("Prvek")}


# --------------------------------------------------------------------------- vstup
def nacti_vstup(cesta: Path):
    wb = openpyxl.load_workbook(cesta, data_only=True)
    projekt = {}
    for r in wb["Projekt"].iter_rows(min_row=2, values_only=True):
        if r and r[0] and not str(r[0]).startswith("#"):
            projekt[norm(r[0])] = r[1]
    ws = wb["Prvky"]
    radky = list(ws.iter_rows(values_only=True))
    hlav = [str(h).strip() if h else "" for h in radky[0]]
    prvky = []
    for r in radky[1:]:
        if not r or prazdne(r[0]):
            continue
        prvky.append({norm(h): v for h, v in zip(hlav, r) if h})
    return projekt, prvky


def info_z_vykresu(cesta: str | None) -> dict:
    """Z názvu výkresu (např. SO1913501_D12_001.pdf) vytáhne SO a navrhne název listu."""
    if not cesta:
        return {}
    m = re.search(r"SO(\d{3})(\d{2})(\d{2})", Path(cesta).name, re.I)
    if not m:
        return {}
    a, b, c = m.groups()
    return {"ps/so/io": f"SO{a}{b}{c}", "název listu": f"SO{a}-{b}-{c}", "část stavby": f"D{a}"}


# --------------------------------------------------------------------------- generování
@dataclass
class Blok:
    nazev: str
    trida: TridaElementu
    cci: list
    ds: dict
    vlastnosti: list  # (skupina, název vlastnosti, hodnota)


class Kontrola:
    def __init__(self):
        self.zpravy = []

    def __call__(self, uroven, prvek, text):
        self.zpravy.append((uroven, prvek, text))


def hodnota_vlastnosti(skupina, nazev, prvek, mapa, projekt, trida, faze_projektu, barvy):
    """Vrátí (hodnota, zdroj). Pořadí: soupis prvku > mapování > výpočet > projekt."""
    klic = norm(nazev)
    pismeno = skupina[0]

    if not prazdne(prvek.get(klic)):
        return prvek[klic], "soupis"
    if pismeno == "I" and klic == "reference":
        # I1 Reference = odkaz na složku výkresů (ProjectWise) – jen z listu Projekt
        v = projekt.get("reference")
        return (v, "projekt") if not prazdne(v) else (None, "")
    if not prazdne(mapa.get(nazev)) or not prazdne(mapa.get(nazev.strip())):
        return mapa.get(nazev) or mapa.get(nazev.strip()), "mapování"
    for k, v in mapa.items():
        if norm(k) == klic and not prazdne(v):
            return v, "mapování"

    # vypočtené hodnoty
    if pismeno == "I" and klic == "označení elementu":
        return trida.typ, "DSŽS"
    if pismeno == "I" and klic == "skupina elementů":
        return mapa.get("Skupina elementů") or trida.skupina, "mapování"
    if pismeno == "Z" and klic == "textura / barva":
        try:
            return barvy[int(trida.index_barvy)], "DSŽS"
        except (TypeError, ValueError, KeyError):
            return None, ""
    if pismeno == "Z" and klic == "třída přesnosti":
        v = trida.presnost.get(faze_projektu)
        return (v, "DSŽS") if v not in (None, "-") else (None, "")
    if pismeno == "M" and klic == "počet":
        return 1, "výpočet"
    if pismeno == "M" and klic.startswith("způsob stanovení"):
        mira = {"délky": "délka", "plochy": "plocha", "objemu": "objem", "hmotnosti": "hmotnost"}
        zaklad = next((v for k, v in mira.items() if k in klic), None)
        if klic == "způsob stanovení počtu" or (zaklad and not prazdne(prvek.get(zaklad))):
            return projekt.get("způsob stanovení množství", "Odečet z modelu"), "projekt"
        return None, ""
    if pismeno == "F" and klic == "fáze":
        return prvek.get("fáze") or projekt.get("fáze") or "Trvalý stav", "projekt"

    if pismeno == "I" and klic.startswith("staničení"):
        liniovy = "+M1+" in f"+{trida.sablona}+"
        if liniovy and klic == "staničení":
            return None, ""
        if not liniovy and klic in ("staničení začátku", "staničení konce"):
            return None, ""

    if klic in projekt and not prazdne(projekt[klic]):
        return projekt[klic], "projekt"
    return None, ""


def sestav_bloky(prvky, projekt, mapovani, dss: DSS, kontrola: Kontrola):
    faze = str(projekt.get("fáze projektu") or "DSP").strip().upper()
    so = str(projekt.get("ps/so/io") or "").strip()
    bloky, citace, hlaseno = [], {}, set()

    for prvek in prvky:
        jmeno = str(prvek.get("prvek")).strip()
        mapa = mapovani.get(norm(jmeno))
        if not mapa:
            kontrola("CHYBA", jmeno, "prvek není v mapovani_prvku.csv – přeskočen")
            continue
        trida = dss.najdi(mapa["List DSŽS"], mapa["Skupina elementů DSŽS"], mapa["Typ elementu DSŽS"])
        if not trida and mapa.get("Vzor DSŽS"):
            # prvek, který v DSŽS není: doplní se jako element dodavatele podle vzoru
            vzor_list, _, vzor_typ = str(mapa["Vzor DSŽS"]).partition("|")
            vzor = dss.najdi(vzor_list.strip(), None, vzor_typ.strip())
            if vzor:
                trida = replace(vzor, list_dss=mapa["List DSŽS"], skupina=mapa["Skupina elementů DSŽS"],
                                typ=mapa["Typ elementu DSŽS"], cci=[None, None, None] + list(vzor.cci[3:]))
                if jmeno not in hlaseno:
                    kontrola("INFO", jmeno, f"v DSŽS není – doplněn jako „{trida.typ}“ "
                                            f"(Elementy doplněné dodavatelem) podle vzoru {vzor.list_dss} / {vzor.typ}")
        if not trida:
            kontrola("CHYBA", jmeno, f"v DSŽS nenalezen typ „{mapa['Typ elementu DSŽS']}“ – přeskočen")
            continue
        if norm(mapa.get("Shoda")) not in ("přesná", "doplněno") and jmeno not in hlaseno:
            kontrola("OVĚŘIT", jmeno, f"přiřazení k DSŽS je jen návrh: {trida.list_dss} / {trida.skupina} / "
                                      f"{trida.typ}. {mapa.get('Poznámka') or ''}".strip())
        hlaseno.add(jmeno)
        if trida.presnost.get(faze) == "-":
            kontrola("POZOR", jmeno, f"DSŽS pro fázi {faze} tento element nevyžaduje (přesnost „-“)")

        fz = prvek.get("fáze") or projekt.get("fáze")
        if fz and norm(fz) not in FAZE_POVOLENE:
            kontrola("POZOR", jmeno, f"neobvyklá hodnota Fáze: „{fz}“")

        # CCI – doplnění prázdných / '?' hodnot z mapování
        doplnek = [x.strip() for x in str(mapa.get("Doplnit CCI") or "").split("/") if x.strip()]
        cci = []
        for i, v in enumerate(trida.cci):
            if (prazdne(v) or "?" in str(v)) and i < len(doplnek):
                v = doplnek[i]
            if prazdne(v) or "?" in str(v):
                kontrola("OVĚŘIT", jmeno, f"CCI_{i + 1} není v DSŽS určeno")
            cci.append(v)

        skupiny = skupiny_ze_sablony(trida.sablona)
        pocet = prvek.get("počet")
        # každý kus = samostatný prvek modelu = samostatná tabulka (jako v Datovém standardu final)
        rozdelit = isinstance(pocet, (int, float)) and pocet > 1
        kusu = int(pocet) if rozdelit else 1

        if rozdelit:
            prvek = {**prvek, "počet": 1}
        for _ in range(kusu):
            citace[jmeno] = citace.get(jmeno, 0) + 1
            nazev_bloku = f"{jmeno} {so}-{citace[jmeno]:02d}"
            vlastnosti = []
            for sk in skupiny:
                definice = dss.skupiny_vlastnosti.get(sk)
                if not definice:
                    kontrola("CHYBA", jmeno, f"skupina vlastností {sk} není v DSŽS")
                    continue
                for nazev, _typ, _jedn in definice:
                    hodnota, _zdroj = hodnota_vlastnosti(sk, nazev, prvek, mapa, projekt, trida,
                                                         faze, dss.barvy)
                    vlastnosti.append((sk, nazev, hodnota))
            ds = {
                "DS_DS": projekt.get("ds_ds") or "Železniční stavby 5.0",
                "DS_Element": trida.typ,
                "DS_GUID": None,
                "DS_Profese": mapa.get("DS_Profese") or trida.list_dss,
                "DS_Šablona": trida.sablona,
            }
            bloky.append(Blok(nazev_bloku, trida, cci, ds, vlastnosti))
    return bloky


# --------------------------------------------------------------------------- zápis
TENKA = Side(style="medium")


def zapis_list(wb, nazev_listu, bloky, sirky_sloupcu):
    if nazev_listu in wb.sheetnames:
        del wb[nazev_listu]
    ws = wb.create_sheet(nazev_listu)
    for k, w in sirky_sloupcu.items():
        ws.column_dimensions[k].width = w
    tucne = Font(name="Calibri", size=11, bold=True)
    okraj = Border(left=TENKA)

    radek = 2
    for b in bloky:
        sloupce = {}
        hlavicka = [b.nazev, "CCI_Klasifikace", "DS_Standard"]
        for i, sk in enumerate(skupiny_ze_sablony(b.trida.sablona)):
            sloupce[sk] = 5 + i
            hlavicka.append(f"SŽ_Ž_{sk}")
        for i, h in enumerate(hlavicka):
            c = ws.cell(radek, 2 + i, h)
            c.font = tucne
            if i >= 3:
                c.alignment = Alignment(horizontal="center")
        ws.cell(radek, 2).border = okraj
        radek += 1
        for i, v in enumerate(b.cci, 1):
            ws.cell(radek, 2, f"CCI_{i}").border = okraj
            ws.cell(radek, 3, v)
            radek += 1
        for k, v in b.ds.items():
            ws.cell(radek, 2, k).border = okraj
            ws.cell(radek, 4, v)
            radek += 1
        for sk, nazev, hodnota in b.vlastnosti:
            ws.cell(radek, 2, f"SŽ_{sk[0]}_{nazev}").border = okraj
            if hodnota is not None:
                ws.cell(radek, sloupce[sk], hodnota)
            radek += 1
        radek += 1  # prázdný řádek mezi bloky
    return ws


def kontrola_hodnot(bloky, projekt, kontrola: Kontrola):
    zastupne = {str(projekt.get(k)) for k in ("výrobce", "staničení", "datum výroby") if projekt.get(k)}
    if prazdne(projekt.get("reference")):
        kontrola("DOPLNIT", "Projekt", "Reference (odkaz do ProjectWise) – doplní projektant do listu Projekt")
    for b in bloky:
        prazdna = [n.strip() for sk, n, h in b.vlastnosti if prazdne(h) and not (sk == "I1" and norm(n) == "reference")]
        if prazdna:
            kontrola("DOPLNIT", b.nazev, "prázdné: " + ", ".join(prazdna))
        zast = [n.strip() for _sk, n, h in b.vlastnosti if str(h) in zastupne]
        if zast:
            kontrola("INFO", b.nazev, "zástupná hodnota: " + ", ".join(zast))


# --------------------------------------------------------------------------- šablona vstupu
PROJEKT_VYCHOZI = [
    ("# Klíče odpovídají názvům vlastností v DSŽS. Hodnota se použije pro všechny prvky, pokud ji prvek nemá vlastní.", None),
    ("Název listu", "SO191-35-01"),
    ("Část stavby", "D191"),
    ("PS/SO/IO", "SO1913501"),
    ("Fáze projektu", "DSP"),
    ("Reference", ""),
    ("Klasifikační systém", "OTSKP"),
    ("Referenční číslo / název", "VRT1 SvětláBíteš"),
    ("Číslo koleje", 1),
    ("Staničení", 77777),
    ("Staničení začátku", 77777),
    ("Staničení konce", 77777),
    ("Evidenční číslo", "-"),
    ("TUDU", "-"),
    ("Evidenční staničení", 77777),
    ("Výrobce", 99999),
    ("Datum výroby", "9999-09-09T00:00:00.000"),
    ("Datum zahájení prací", "9999-09-09T00:00:00.000"),
    ("Datum dokončení", "9999-09-09T00:00:00.000"),
    ("Doba trvání", "REL/NA"),
    ("Datum uvedení do provozu", "9999-09-09T00:00:00.000"),
    ("Stavební postup / etapa výstavby", 99999),
    ("Fáze", "Trvalý stav"),
    ("Způsob stanovení množství", "Odečet z modelu"),
    ("DS_DS", "Železniční stavby 5.0"),
]
PRVKY_SLOUPCE = ["Prvek", "Označení / popis", "Počet", "Délka", "Objem", "Staničení",
                 "Staničení začátku", "Staničení konce", "Stavební výrobek", "Specifikace",
                 "Podrobná specifikace", "Materiál", "Beton", "Označení položky", "Fáze", "Poznámka / zdroj"]


def vytvor_sablonu(cesta: Path, vykres: str | None, prvky=None, projekt_prepis=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Projekt"
    ws.append(["Vlastnost", "Hodnota"])
    z_vykresu = info_z_vykresu(vykres)
    prepis = {norm(k): v for k, v in (projekt_prepis or {}).items()}
    for k, v in PROJEKT_VYCHOZI:
        v = prepis.get(norm(k), z_vykresu.get(norm(k), v))
        ws.append([k, v])
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 60
    ws2 = wb.create_sheet("Prvky")
    ws2.append(PRVKY_SLOUPCE)
    for r in prvky or []:
        ws2.append([r.get(s) for s in PRVKY_SLOUPCE])
    for i, s in enumerate(PRVKY_SLOUPCE, 1):
        ws2.cell(1, i).font = Font(bold=True)
        ws2.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(12, len(s) + 2)
    ws2.column_dimensions["B"].width = 34
    ws2.column_dimensions["P"].width = 60
    ws2.freeze_panes = "A2"
    wb.save(cesta)


# --------------------------------------------------------------------------- CLI
def generuj(args):
    dss = nacti_dss(Path(args.dss))
    mapovani = nacti_mapovani(Path(args.mapovani))
    projekt, prvky = nacti_vstup(Path(args.vstup))
    for k, v in info_z_vykresu(args.vykres).items():
        projekt.setdefault(k, v)

    kontrola = Kontrola()
    bloky = sestav_bloky(prvky, projekt, mapovani, dss, kontrola)
    kontrola_hodnot(bloky, projekt, kontrola)

    if args.cil:
        wb = openpyxl.load_workbook(args.cil)
    else:  # nový soubor ve tvaru vzoru „Datový standard final“
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
    sirky = {"B": 36.7, "C": 14.4, "D": 25, "E": 60, "F": 17, "G": 38.7, "H": 22.6, "I": 12, "J": 16, "K": 12, "L": 12}
    nazev_listu = str(projekt.get("název listu") or "").strip()
    if not nazev_listu:
        sys.exit("Ve vstupu chybí „Název listu“ (např. SO191-35-01).")
    if nazev_listu in wb.sheetnames and not args.prepsat:
        sys.exit(f"List {nazev_listu} už v cílovém souboru je. Použij --prepsat.")
    zapis_list(wb, nazev_listu, bloky, sirky)

    vystup = Path(args.vystup or ZDE / "vystup" / f"Datovy_standard_{nazev_listu}.xlsx")
    vystup.parent.mkdir(parents=True, exist_ok=True)
    wb.save(vystup)

    zprava = vystup.with_name(vystup.stem + "_kontrola.txt")
    with open(zprava, "w", encoding="utf-8") as f:
        f.write(f"Kontrola – list {nazev_listu}, {len(bloky)} tabulek prvků\n\n")
        for uroven in ("CHYBA", "OVĚŘIT", "POZOR", "DOPLNIT", "INFO"):
            for u, prvek, text in kontrola.zpravy:
                if u == uroven:
                    f.write(f"[{u}] {prvek}: {text}\n")
    print(f"Hotovo: {vystup}")
    print(f"Kontrola: {zprava}")
    souhrn = {}
    for u, *_ in kontrola.zpravy:
        souhrn[u] = souhrn.get(u, 0) + 1
    print(f"Tabulek: {len(bloky)}; zprávy: {souhrn}")


def main():
    p = argparse.ArgumentParser(description="Generátor negrafických informací dle DSŽS")
    sub = p.add_subparsers(dest="prikaz", required=True)

    s = sub.add_parser("sablona", help="vytvoří prázdný vstupní soupis prvků")
    s.add_argument("cesta")
    s.add_argument("--vykres", help="výkres SO – z názvu se doplní SO a název listu")

    g = sub.add_parser("generuj", help="vyplní NI a vloží list do Datového standardu final")
    g.add_argument("--vstup", required=True)
    g.add_argument("--dss", default=str(VYCHOZI_DSS))
    g.add_argument("--cil", help="volitelně: přidat list do existujícího souboru; jinak vznikne nový soubor")
    g.add_argument("--mapovani", default=str(VYCHOZI_MAPOVANI))
    g.add_argument("--vykres")
    g.add_argument("--vystup")
    g.add_argument("--prepsat", action="store_true", help="přepsat existující list stejného SO")

    a = p.parse_args()
    if a.prikaz == "sablona":
        vytvor_sablonu(Path(a.cesta), a.vykres)
        print(f"Šablona vytvořena: {a.cesta}")
    else:
        generuj(a)


if __name__ == "__main__":
    main()
