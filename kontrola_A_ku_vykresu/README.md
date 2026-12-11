# Kontrola A ku výkresu

Samostatná webová stránka, která zkontroluje, jestli dokumentace (např. „A – Průvodní list“)
obsahuje všechny pozemky, po kterých podle výkresu vede kabel. Běží celá v prohlížeči,
soubory se nikam neodesílají. Potřebuje jen připojení k internetu (načítá knihovny pro PDF, Word, Excel a OCR).

## Spuštění
- **Z GitHubu:** otevřete
  https://htmlpreview.github.io/?https://github.com/kubalda/Bin/blob/claude/inspiring-maxwell-3jgjdz/kontrola_A_ku_vykresu/index.html
- **Trvalá adresa (GitHub Pages):** v nastavení repozitáře *Settings → Pages* zvolte větev a složku `/ (root)`;
  stránka pak bude na `https://kubalda.github.io/Bin/kontrola_A_ku_vykresu/`.
- **Lokálně:** stáhněte složku a otevřete `index.html` v prohlížeči (Chrome, Edge, Firefox).

## Jak to funguje
1. Nahrajete **výkres** (PDF, DXF, TXT, CSV).
   - PDF s textem / DXF: čísla pozemků se přečtou přímo.
   - PDF bez textu (výkres „vytištěný“ do PDF, písmo převedené na křivky): čísla pozemků se přečtou
     pomocí **OCR** (`ocr.js`) – stránka se vykreslí, ponechá se jen černá barva, najdou se samostatně
     stojící popisky, srovnají se vodorovně a přečtou Tesseractem. Trvá to zhruba 10–30 s.
2. Nahrajete **dokumentaci** (PDF, DOCX, XLSX, TXT, CSV).
3. Klepnete na **Zkontrolovat dokumentaci**. Program ukáže, které pozemky z výkresu v dokumentaci chybí,
   a u nalezených ukázku textu. Výsledek lze stáhnout jako CSV.
4. U OCR se zobrazí **náhled výkresu** s rámečky: zelená = v dokumentaci, červená = chybí.
   Kliknutím na rámeček číslo vyřadíte (např. pozemek, přes který kabel nejde).

## Omezení
- Výkres obsahuje čísla všech pozemků v okolí, ne jen těch na trase – na náhledu je potřeba posoudit,
  které červené pozemky leží na trase kabelu.
- OCR nemusí přečíst všechny popisky (hlavně ty, které se dotýkají čar) a CAD písmo plete „1“ a „/“
  (program pak vybere čtení, které se vyskytuje v dokumentaci). Chybějící čísla lze dopsat do seznamu ručně.
- Nerozlišuje se katastrální území. Starý formát `.doc` není podporován (uložte jako `.docx` nebo PDF).
