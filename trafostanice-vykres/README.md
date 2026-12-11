# Trafostanice – sestav si ji

Webová stránka (jeden soubor `index.html`): konfigurátor trafostanice ve stylu výběru postavy ve hře.
Začíná se **prázdným listem**, vybere se typ stanice a pak se šipkami ◀ ▶ navolí jednotlivé prvky
z katalogu. Z vybraných prvků se hned kreslí **2D technický výkres** s pozicemi, kótami,
výškovými značkami, rozpiskou a razítkem.

Publikovaná verze: https://claude.ai/artifact/Hhe3acuCnzTzSLJt4pDZiP (lze otevřít i lokálně dvojklikem na `index.html`).

## Prvky k výběru

**Sloupová trafostanice BTS:** sloup JB (A0201.201A), základ podle zeminy (EGÚ Brno – Základy TS 2013/2023),
konzola VN (rovinná, Pařát III, Pařát BirdSafe, Delta V), vodiče AlFe (A206.001N) nebo kabelový přívod VN,
úsekový odpínač, pojistkové spodky a pojistky VVT-D3 (B520, B505 – proud podle výkonu trafa),
transformátor 50–400 kVA (hermetický / s konzervátorem), omezovače přepětí, rozváděč NN (B504) na sloupu
nebo na podstavci, kabelové vývody NN, ochranná trubka, uzemnění, stupačky, tabulky.

**Kiosková trafostanice:** betonový skelet, rozváděč VN (B503: RM AirSet, 8DJH24, Fluofix GC 36, SafePlus,
8DJH modulární) s volbou počtu polí, kabelový přívod VN, transformátor 160–1000 kVA, omezovače přepětí,
rozváděč NN SVS-B / SVS-P, kabelové vývody NN, obvodový zemnič, větrání, osvětlení, tabulky.

## Výkres

Pohled zepředu, zprava, zezadu, zleva, půdorys, vlastní směr (azimut) nebo list se třemi pohledy
(evropské promítání). Volby: pozice a rozpiska, kóty, podzemní části, vnitřek kiosku, barevně.
Formát A3 / A4, export PNG (150 / 300 dpi) nebo SVG.

Rozměry a katalogové listy jsou v repozitáři `kubalda/zdroj-SB` (složky `katalogove-listy/` a `egu-brno/`).
