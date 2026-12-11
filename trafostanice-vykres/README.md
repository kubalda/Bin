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

## Kontrola podle katalogových listů

Program nabízí jen prvky, které spolu podle katalogových listů mohou být. Nevhodné volby se v nabídce
nezobrazí. Jsou jen v sbaleném červeném řádku „Nejde s touto sestavou“ i s důvodem a číslem KL.
Když změníš nadřazenou volbu, navazující prvky se samy upraví a program vypíše, co a proč změnil.

| Volba | Pravidlo | Zdroj |
|---|---|---|
| Napětí sítě → pojistkový spodek | 10 a 22 kV: PS-S 25/100+OP, 35 kV: V-LO 3545/S2A | B520.001E, B520.003E |
| Napětí + výkon trafa → pojistky | proud VVT-D3 se doplní z tabulky přiřazení, 35 kV bez 50 kVA | B505.002F, B505.003F |
| Pojistkový spodek → omezovače | omezovače přepětí jsou součástí spodku, samostatné se nenabízejí | B520.001E, B520.003E |
| Výkon trafa → rozváděč NN | RST 04P1 50–100 kVA, SVS-U 100–400, SVS-B 06 100–630, SVS-B 10 250–630, SVS-P 06 100–400, SVS-P 10 250–630 | B504 |
| Rozváděč NN → umístění | RST 04P1 jen na dřík, SVS-P do okna příhradové TS nebo na podstavec | B504.001D, B504.009D |
| Sloup | jen sloupy, pro které jsou spočtené základy TS | EGÚ Brno – Základy TS |
| Konzola | sloupová TS má rovinnou konzolu VN | B500.001F |
| Napětí → rozváděč VN (kiosk) | 25 kV rozváděče pro 10/22 kV, 38,5 kV pro 35 kV | B503 |
| Napětí → kabel VN | 22-AXEKVCEY jen do 22 kV | – |

Barvy ve výkresu podle fotografií v KL: šedé silikonové izolátory a pozinkovaný rám spodků (B520),
bílé patrony pojistek ETI s kovovými konci (B505), rozváděče VN podle výrobce (B503), rozváděč NN
světle šedý s červenou výstražnou nálepkou (B504). Transformátor, sloup a kiosk zatím nemají KL.

## Výkres

Pohled zepředu, zprava, zezadu, zleva, půdorys, vlastní směr (azimut) nebo list se třemi pohledy
(evropské promítání). Volby: pozice a rozpiska, kóty, podzemní části, vnitřek kiosku, barevně.
Formát A3 / A4, export PNG (150 / 300 dpi) nebo SVG.

Rozměry a katalogové listy jsou v repozitáři `kubalda/zdroj-SB` (složky `katalogove-listy/` a `egu-brno/`).
