# Trafostanice – výkres z podkladu

Webová stránka (jeden soubor `index.html`), která z výkresu trafostanice vytvoří **2D technický výkres**
stanice z vybraného pohledu – s pozicemi, kótami, výškovými značkami, rozpiskou a razítkem.

Publikovaná verze: https://claude.ai/artifact/Hhe3acuCnzTzSLJt4pDZiP (lze otevřít i lokálně dvojklikem na `index.html`).

## Jak se používá

1. **Výkres** – přetáhnout DXF, PDF nebo obrázek (PNG/JPG). Z DXF a PDF se přečtou texty
   a rozpoznají součásti (typ stanice, výkon trafa, sloup JB, konzola, pojistky, omezovače,
   rozváděče, kabely, uzemnění, tabulky…). Obrázek nebo sken přečte tlačítko
   „Rozpoznat výkres pomocí Claude“ (jen v publikované verzi). DWG je potřeba uložit jako DXF.
2. **Parametry a součásti** – zkontrolovat a případně opravit.
3. **Pohled** – zepředu, zprava, zezadu, zleva, půdorys, vlastní směr (azimut) nebo list se třemi
   pohledy (evropské promítání). Volby: pozice a rozpiska, kóty, podzemní části, vnitřek kiosku, barevně.
4. **Export** – PNG (A3/A4, 150/300 dpi) nebo SVG.

## Typy stanic

* **Sloupová trafostanice BTS** na betonovém sloupu JB (B500.001F, A0201.201A): konzola rovinná / Pařát III,
  kotevní izolátory, přívod venkovním vedením nebo kabelem, úsekový odpínač, pojistkové spodky
  a pojistky VN (B520, B505 – proud podle výkonu trafa), transformátor na konzole (vývody VN ≥ 5,0 m),
  omezovače přepětí, rozváděč NN (B504), ochranná trubka, kabelové vývody, uzemnění (kruhy FeZn),
  stupačky, tabulky, **základ hranolový podle zeminy** (EGÚ Brno – Základy TS 2013/2023).
* **Kiosková trafostanice**: skelet s dveřmi VN / trafo / NN, rozváděč VN podle KL B503
  (RM AirSet, 8DJH24, Fluofix GC 36, SafePlus, 8DJH modulární), transformátor, rozváděč NN SVS-B/P,
  kabely VN a NN, obvodový zemnič, větrání, osvětlení.

Rozměry a katalogové listy jsou v repozitáři `kubalda/zdroj-SB` (složky `katalogove-listy/` a `egu-brno/`).
