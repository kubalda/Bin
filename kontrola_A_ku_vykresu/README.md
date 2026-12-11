# Kontrola A ku výkresu

Webová stránka (`index.html`), která zkontroluje, jestli dokumentace obsahuje všechny pozemky,
po kterých podle výkresu vede kabel.

## Jak to funguje
1. Nahrajete **výkres** (PDF s textovou vrstvou, DXF, TXT, CSV) – program z něj vytáhne čísla pozemků.
2. Seznam pozemků zkontrolujete a případně upravíte (smažete kóty apod.).
3. Nahrajete **dokumentaci** (PDF, DOCX, XLSX, TXT, CSV).
4. Program ukáže, které pozemky z výkresu v dokumentaci **chybí**, a u nalezených ukázku textu.
   Výsledek lze stáhnout jako CSV.

Vše běží jen v prohlížeči, soubory se nikam neodesílají.

## Omezení
- Naskenované PDF (obrázek bez textu) zatím nejde přečíst – bylo by potřeba doplnit OCR.
- Nerozlišuje se katastrální území.
- Formát `.doc` (starý Word) není podporován, je třeba ho uložit jako `.docx` nebo PDF.
