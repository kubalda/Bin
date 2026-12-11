# Trafostanice – sestav si ji

Webová stránka (jeden soubor `index.html`): konfigurátor trafostanice ve stylu výběru postavy ve hře.
Začíná se **prázdným listem**, vybere se typ stanice a pak se šipkami ◀ ▶ navolí jednotlivé prvky
z katalogu. Z vybraných prvků se hned kreslí **2D technický výkres** s pozicemi, kótami,
výškovými značkami, rozpiskou a razítkem.

Publikovaná verze: https://claude.ai/artifact/Hhe3acuCnzTzSLJt4pDZiP (lze otevřít i lokálně dvojklikem na `index.html`).

## Typy stanic

| Sekce | Typ | Stav |
|---|---|---|
| Trafostanice (DTS) | Jednosloupová (sloup JB) | hotovo |
| Trafostanice (DTS) | Stožárová (příhradový stožár) | připravuje se |
| Trafostanice (DTS) | Kiosková | rozpracováno |
| Úsekový odpínač (ÚO) | Jednosloupový | připravuje se |
| Úsekový odpínač (ÚO) | Na stožáru | připravuje se |

Každý prvek lze měnit šipkami ◀ ▶ nebo rozkliknout a vybrat ze seznamu.

## Prvky jednosloupové DTS

- **Nosná konstrukce:** sloup JB (A0201.201A), základ podle zeminy (EGÚ Brno – Základy TS 2013/2023).
- **Vedení VN:** konzola (rovinná, Pařát III, Pařát BirdSafe, Delta V), vodiče AlFe (A206.001N), kabelový přívod VN.
- **Trafostanice:** pojistkové spodky a pojistky VVT-D3 (B520, B505 – proud podle výkonu trafa), transformátor
  50–400 kVA (hermetický / s konzervátorem), omezovače přepětí, rozváděč NN (B504) a jeho montáž,
  kabelové vývody NN, ochranná trubka.
- **Uzemnění a označení:** uzemnění, stupačky, tabulky.

**Kiosková trafostanice (rozpracováno):** betonový skelet, rozváděč VN (B503: RM AirSet, 8DJH24, Fluofix GC 36,
SafePlus, 8DJH modulární), kabelový přívod VN, transformátor 160–1000 kVA, rozváděč NN SVS-B / SVS-P, zemnič aj.

## Výkres

Pohled zepředu, zprava, zezadu, zleva, půdorys, vlastní směr (azimut) nebo list se třemi pohledy
(evropské promítání). Volby: pozice a rozpiska, kóty, podzemní části, vnitřek kiosku, barevně.
Formát A3 / A4, export PNG (150 / 300 dpi) nebo SVG.

Rozměry a katalogové listy jsou v repozitáři `kubalda/zdroj-SB` (složky `katalogove-listy/` a `egu-brno/`).
