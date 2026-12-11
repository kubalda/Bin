/* Generátor negrafických informací dle DSŽS – logika (stejná pravidla jako ns_generator.py). */
(function (root) {
  const norm = s => String(s ?? '').replace(/\s+/g, ' ').trim().toLowerCase();
  const prazdne = v => v == null || (typeof v === 'string' && !v.trim());

  // hodnota buňky ExcelJS -> prostá hodnota
  function val(v) {
    if (v == null) return null;
    if (v instanceof Date) return v;
    if (typeof v === 'object') {
      if ('result' in v) return val(v.result);
      if (v.richText) return v.richText.map(t => t.text).join('');
      if ('text' in v) return v.text;
      if ('formula' in v || 'sharedFormula' in v) return null;
      return null;
    }
    return v;
  }
  const radek = row => { const a = []; row.eachCell({ includeEmpty: false }, (c, i) => { a[i] = val(c.value); }); return a; };

  const MAPOVANI_HLAVICKA = ['Prvek', 'List DSŽS', 'Skupina elementů DSŽS', 'Typ elementu DSŽS', 'Vzor DSŽS', 'Doplnit CCI',
    'DS_Profese', 'Skupina elementů', 'Shoda', 'Označení položky', 'Typ stavebního výrobku', 'Stavební výrobek', 'Specifikace',
    'Podrobná specifikace', 'Reference ', 'Materiál', 'Poznámka'];
  const D = 'Elementy doplněné dodavatelem', KT = 'Kabelová trasa', SP = 'Silnoproudá technologie', TL = 'Technický list výrobce';
  const NOVY = 'V DSŽS není – doplněno jako element dodavatele podle vzoru';
  const MAPOVANI_VYCHOZI = [
    ['Sloup', D, KT, 'Stožár', '', 'R/RB/EBC', SP, SP, 'přesná', '', 'Sloup', 'Betonový sloup VN', 'Betonový sloup VN', '', TL, 'Beton', 'Elementy doplněné dodavatelem'],
    ['Základ', D, KT, 'Základ', '', 'R/RB/EBC', SP, SP, 'přesná', '', 'Základ', 'Základ sloupu', 'Betonový základ sloupu VN', '', TL, '', 'Elementy doplněné dodavatelem'],
    ['Vodič', D, KT, 'Vodič', '', 'R/RB/EBC', SP, SP, 'přesná', '', 'Vodič', 'Vodič venkovního vedení VN', 'Vodič venkovního vedení VN 22 kV', '', TL, 'AlFe', 'Elementy doplněné dodavatelem'],
    ['Lano', D, KT, 'Lano', '', 'R/RB/EBC', SP, SP, 'přesná', '', 'Lano', 'Lano', 'Lano', '', TL, '', 'Elementy doplněné dodavatelem'],
    ['Konzola', D, KT, 'Konzola', '2.3.a Trakční vedení|Břevno, výložník', 'R/RB/EBC', SP, SP, 'doplněno', '', 'Konzola', 'Konzola sloupu VN', 'Konzola sloupu VN', '', TL, 'Ocel pozinkovaná', NOVY],
    ['Izolátor', D, KT, 'Izolátor', '2.3.a Trakční vedení|Izolační prvek', 'R/RB/EBC', SP, SP, 'doplněno', '', 'Izolátor', 'Izolátor VN', 'Izolátor VN 22 kV', '', TL, '', NOVY],
    ['Odpínač', D, KT, 'Odpínač', '2.3.a Trakční vedení|Odpojovač, odpínač', 'R/RB/EBC', SP, SP, 'doplněno', '', 'Odpínač', 'Úsekový odpínač VN', 'Úsekový odpínač VN 22 kV', '', TL, '', NOVY],
    ['Svodič přepětí', D, KT, 'Svodič přepětí', '2.3.a Trakční vedení|Omezovač přepětí', 'R/RB/EBC', SP, SP, 'doplněno', '', 'Svodič přepětí', 'Svodič přepětí VN', 'Svodič přepětí VN 22 kV', '', TL, '', NOVY],
    ['Kabel', '1.3 Silnoproudá technologie', KT, 'Kabel', '', '', SP, SP, 'přesná', '', 'Kabel', 'Kabel VN 22 kV', '', '', TL, '', ''],
    ['Výkop', '1.3 Silnoproudá technologie', KT, 'Výkop', '', '', SP, SP, 'přesná', '', '', '', 'Výkop kabelové rýhy', '', '', '', ''],
    ['Uzemnění', '1.3 Silnoproudá technologie', SP, 'Uzemnění', '', '', SP, SP, 'přesná', '', 'Uzemnění', 'Uzemnění sloupu', '', '', TL, '', ''],
    ['Zemnič', '2.3.h Vnější uzemnění', 'Vnější uzemnění', 'Zemnič', '', '', SP, SP, 'návrh', '', 'Zemnič', 'Zemnící pásek FeZn', '', '', TL, '', ''],
    ['Rozvaděč', '1.3 Silnoproudá technologie', SP, 'Rozvaděč', '', '', SP, SP, 'přesná', '743E21', 'Rozvaděč', 'Elektrický rozvaděč', 'Nesnadno hořlavý, krytí IP44',
      'Celoplastový kompaktní pilíř s rozpojovací skříní s odnímatelnými dveřmi, pro připojení vodičů do 240 mm²', TL, '', ''],
    ['Chránička', '2.1.d Mosty, propustky, zdi', 'Římsa', 'Chránička', '', '', '2.1.d Mosty, propustky, zdi', 'Mosty, propustky, zdi', 'přesná', '702212',
      'Chránička', 'Korugovaná chránička DN110', 'S vrapovaným vnějším povrchem', 'Dvouvrstvá trubka, vnitřní vrstva je hladká', TL, '', ''],
  ].map(r => Object.fromEntries(MAPOVANI_HLAVICKA.map((h, i) => [h, r[i] ?? ''])));

  const PROJEKT_VYCHOZI = [
    ['Název listu', 'SO191-35-01'], ['Část stavby', 'D191'], ['PS/SO/IO', 'SO1913501'], ['Fáze projektu', 'DSP'],
    ['Reference', ''], ['Klasifikační systém', 'OTSKP'], ['Referenční číslo / název', 'VRT1 SvětláBíteš'], ['Číslo koleje', 1],
    ['Staničení', 77777], ['Staničení začátku', 77777], ['Staničení konce', 77777], ['Evidenční číslo', '-'], ['TUDU', '-'],
    ['Evidenční staničení', 77777], ['Výrobce', 99999], ['Datum výroby', '9999-09-09T00:00:00.000'],
    ['Datum zahájení prací', '9999-09-09T00:00:00.000'], ['Datum dokončení', '9999-09-09T00:00:00.000'], ['Doba trvání', 'REL/NA'],
    ['Datum uvedení do provozu', '9999-09-09T00:00:00.000'], ['Stavební postup / etapa výstavby', 99999], ['Fáze', 'Trvalý stav'],
    ['Způsob stanovení množství', 'Odečet z modelu'], ['DS_DS', 'Železniční stavby 5.0'],
  ];
  const PRVKY_SLOUPCE = ['Prvek', 'Označení / popis', 'Počet', 'Délka', 'Objem', 'Staničení', 'Staničení začátku', 'Staničení konce',
    'Stavební výrobek', 'Specifikace', 'Podrobná specifikace', 'Materiál', 'Beton', 'Označení položky', 'Fáze', 'Poznámka / zdroj'];
  const FAZE = ['Trvalý stav', 'Provizorní stav', 'Demolice', 'Stávající stav'];

  const O = 'OVĚŘIT – odečteno ze situace D.1.2.001';
  const PRVKY_UKAZKA = [
    ['Sloup', 'Demontované betonové sloupy stáv. vedení VN766', 6, '', '', '', '', '', '', '', '', '', '', '', 'Demolice', O + ': 6 sloupů na žluté trase'],
    ['Základ', 'Základy demontovaných sloupů', 6, '', '', '', '', '', '', '', '', '', '', '', 'Demolice', O],
    ['Konzola', 'Konzoly demontovaných sloupů', 6, '', '', '', '', '', '', '', '', '', '', '', 'Demolice', 'OVĚŘIT – typ konzol není v situaci'],
    ['Vodič', 'Vodiče demontovaného úseku (3 fáze)', '', 1230, '', '', '', '', '', '', '', '', '', '', 'Demolice', O + ': cca 410 m trasy × 3 vodiče'],
    ['Sloup', 'Nové sloupy na koncích přeložky', 2, '', '', '', '', '', '', '', '', '', '', '', 'Trvalý stav', O],
    ['Základ', 'Základy nových sloupů', 2, '', '', '', '', '', '', '', '', '', '', '', 'Trvalý stav', O],
    ['Konzola', 'Konzoly nových sloupů', 2, '', '', '', '', '', '', '', '', '', '', '', 'Trvalý stav', 'OVĚŘIT – typ konzol není v situaci'],
    ['Odpínač', 'Úsekový odpínač', 1, '', '', '', '', '', '', '', '', '', '', '', 'Trvalý stav', 'OVĚŘIT – značka u pravého sloupu'],
    ['Kabel', 'Kabelové vedení VN 22 kV v zemi', '', '', '', '', '', '', '', '', '', '', '', '', 'Trvalý stav', 'Délku doplnit z modelu'],
    ['Výkop', 'Kabelová rýha pro kabel VN', '', '', '', '', '', '', '', '', '', '', '', '', 'Trvalý stav', 'Objem doplnit z modelu'],
  ].map(r => Object.fromEntries(PRVKY_SLOUPCE.map((h, i) => [h, r[i] ?? ''])));

  // ---------------------------------------------------------------- DSŽS
  function nactiDSS(wb) {
    const dss = { tridy: [], skupiny: {}, barvy: {} };
    const cb = wb.getWorksheet('Číselník barev'), sv = wb.getWorksheet('Skupiny vlastností');
    if (!cb || !sv) throw new Error('Tohle není soubor DSŽS (chybí listy „Číselník barev“ nebo „Skupiny vlastností“).');
    cb.eachRow((row, n) => { if (n < 3) return; const v = radek(row); if (v[4] != null) dss.barvy[parseInt(v[4])] = `${v[1]},${v[2]},${v[3]}`; });
    sv.eachRow((row, n) => {
      if (n < 3) return; const v = radek(row);
      if (v[1] && v[2] && /^[A-Z]\d+$/.test(String(v[1]).trim())) (dss.skupiny[String(v[1]).trim()] ||= []).push(String(v[2]));
    });
    wb.eachSheet(ws => {
      let hl = false;
      ws.eachRow(row => {
        const v = radek(row);
        if (v[1] === 'Skupina elementů') { hl = true; return; }
        if (!hl || prazdne(v[12])) return;
        dss.tridy.push({
          list: ws.name, skupina: String(v[1] ?? '').trim(), typ: String(v[12]).trim(),
          cci: [6, 7, 8, 9, 10, 11].map(i => v[i] ?? null), sablona: String(v[19] ?? '').trim(), barva: v[21],
          presnost: { DUR: v[23], DSP: v[24], PDPS: v[25], RDS: v[26] },
        });
      });
    });
    if (!dss.tridy.length) throw new Error('V DSŽS jsem nenašel žádné třídy elementů.');
    return dss;
  }

  function najdi(dss, list, skupina, typ) {
    const k = dss.tridy.filter(t => norm(t.typ) === norm(typ) && (!list || norm(t.list) === norm(list)));
    if (skupina) { const p = k.find(t => norm(t.skupina) === norm(skupina)); if (p) return p; }
    return k[0] || null;
  }
  const skupinyZeSablony = s => String(s).split('+').map(x => x.trim()).filter(Boolean);

  function infoZVykresu(nazev) {
    const m = /SO(\d{3})(\d{2})(\d{2})/i.exec(nazev || '');
    if (!m) return null;
    return { 'PS/SO/IO': `SO${m[1]}${m[2]}${m[3]}`, 'Název listu': `SO${m[1]}-${m[2]}-${m[3]}`, 'Část stavby': `D${m[1]}` };
  }

  const cislo = v => (typeof v === 'string' && /^-?\d+([.,]\d+)?$/.test(v.trim())) ? Number(v.trim().replace(',', '.')) : v;

  // ---------------------------------------------------------------- hodnoty
  function hodnota(sk, nazev, prvek, mapa, projekt, trida, faze, barvy) {
    const klic = norm(nazev), p = sk[0];
    if (!prazdne(prvek[klic])) return prvek[klic];
    if (p === 'I' && klic === 'reference') return prazdne(projekt.reference) ? null : projekt.reference;
    for (const [k, v] of Object.entries(mapa)) if (norm(k) === klic && !prazdne(v)) return cislo(v);
    if (p === 'I' && klic === 'označení elementu') return trida.typ;
    if (p === 'I' && klic === 'skupina elementů') return mapa['Skupina elementů'] || trida.skupina;
    if (p === 'Z' && klic === 'textura / barva') return barvy[parseInt(trida.barva)] ?? null;
    if (p === 'Z' && klic === 'třída přesnosti') { const v = trida.presnost[faze]; return v == null || v === '-' ? null : v; }
    if (p === 'M' && klic === 'počet') return 1;
    if (p === 'M' && klic.startsWith('způsob stanovení')) {
      const mira = { 'délky': 'délka', 'plochy': 'plocha', 'objemu': 'objem', 'hmotnosti': 'hmotnost' };
      const z = Object.entries(mira).find(([k]) => klic.includes(k));
      if (klic === 'způsob stanovení počtu' || (z && !prazdne(prvek[z[1]]))) return projekt['způsob stanovení množství'] || 'Odečet z modelu';
      return null;
    }
    if (p === 'F' && klic === 'fáze') return prvek['fáze'] || projekt['fáze'] || 'Trvalý stav';
    if (p === 'I' && klic.startsWith('staničení')) {
      const lin = `+${trida.sablona}+`.includes('+M1+');
      if (lin && klic === 'staničení') return null;
      if (!lin && (klic === 'staničení začátku' || klic === 'staničení konce')) return null;
    }
    return prazdne(projekt[klic]) ? null : projekt[klic];
  }

  // ---------------------------------------------------------------- tabulky prvků
  function sestav(prvkyVstup, projektVstup, mapovani, dss) {
    const projekt = {}; for (const [k, v] of Object.entries(projektVstup)) projekt[norm(k)] = cislo(v);
    const mapy = {}; for (const m of mapovani) if (!prazdne(m.Prvek)) mapy[norm(m.Prvek)] = m;
    const faze = String(projekt['fáze projektu'] || 'DSP').trim().toUpperCase();
    const so = String(projekt['ps/so/io'] || '').trim();
    const zpravy = [], kon = (u, p, t) => zpravy.push({ u, p, t });
    const bloky = [], citace = {}, hlaseno = new Set();

    for (const vstup of prvkyVstup) {
      if (prazdne(vstup.Prvek)) continue;
      let prvek = {}; for (const [k, v] of Object.entries(vstup)) prvek[norm(k)] = cislo(v);
      const jmeno = String(vstup.Prvek).trim(), mapa = mapy[norm(jmeno)];
      if (!mapa) { kon('CHYBA', jmeno, 'prvek není v mapování – přeskočen'); continue; }
      let trida = najdi(dss, mapa['List DSŽS'], mapa['Skupina elementů DSŽS'], mapa['Typ elementu DSŽS']);
      if (!trida && mapa['Vzor DSŽS']) {
        const [vl, vt] = String(mapa['Vzor DSŽS']).split('|').map(s => s.trim());
        const vzor = najdi(dss, vl, null, vt);
        if (vzor) {
          trida = { ...vzor, list: mapa['List DSŽS'], skupina: mapa['Skupina elementů DSŽS'], typ: mapa['Typ elementu DSŽS'],
            cci: [null, null, null, ...vzor.cci.slice(3)] };
          if (!hlaseno.has(jmeno)) kon('INFO', jmeno, `v DSŽS není – doplněn jako „${trida.typ}“ (${D}) podle vzoru ${vzor.list} / ${vzor.typ}`);
        }
      }
      if (!trida) { kon('CHYBA', jmeno, `v DSŽS nenalezen typ „${mapa['Typ elementu DSŽS']}“ – přeskočen`); continue; }
      if (!['přesná', 'doplněno'].includes(norm(mapa.Shoda)) && !hlaseno.has(jmeno))
        kon('OVĚŘIT', jmeno, `přiřazení k DSŽS je jen návrh: ${trida.list} / ${trida.skupina} / ${trida.typ}`);
      if (trida.presnost[faze] === '-' && !hlaseno.has(jmeno)) kon('POZOR', jmeno, `DSŽS tento element pro fázi ${faze} nevyžaduje`);
      const fz = prvek['fáze'] || projekt['fáze'];
      if (fz && !FAZE.map(norm).includes(norm(fz))) kon('POZOR', jmeno, `neobvyklá hodnota Fáze: „${fz}“`);

      const dopl = String(mapa['Doplnit CCI'] || '').split('/').map(s => s.trim()).filter(Boolean);
      const cci = trida.cci.map((v, i) => {
        if ((prazdne(v) || String(v).includes('?')) && i < dopl.length) v = dopl[i];
        if ((prazdne(v) || String(v).includes('?')) && !hlaseno.has(jmeno)) kon('OVĚŘIT', jmeno, `CCI_${i + 1} není v DSŽS určeno`);
        return v;
      });
      hlaseno.add(jmeno);

      const skupiny = skupinyZeSablony(trida.sablona), pocet = prvek['počet'];
      const kusu = typeof pocet === 'number' && pocet > 1 ? Math.round(pocet) : 1;
      if (kusu > 1) prvek = { ...prvek, 'počet': 1 };
      for (let k = 0; k < kusu; k++) {
        citace[jmeno] = (citace[jmeno] || 0) + 1;
        const vl = [];
        for (const sk of skupiny) {
          const def = dss.skupiny[sk];
          if (!def) { kon('CHYBA', jmeno, `skupina vlastností ${sk} není v DSŽS`); continue; }
          for (const n of def) vl.push([sk, n, hodnota(sk, n, prvek, mapa, projekt, trida, faze, dss.barvy)]);
        }
        bloky.push({
          nazev: `${jmeno} ${so}-${String(citace[jmeno]).padStart(2, '0')}`, prvek: jmeno, faze: prvek['fáze'] || projekt['fáze'] || 'Trvalý stav',
          popis: vstup['Označení / popis'] || '', trida, cci, skupiny,
          ds: { DS_DS: projekt.ds_ds || 'Železniční stavby 5.0', DS_Element: trida.typ, DS_GUID: null,
            'DS_Profese': mapa.DS_Profese || trida.list, 'DS_Šablona': trida.sablona },
          vlastnosti: vl,
        });
      }
    }

    if (prazdne(projekt.reference)) kon('DOPLNIT', 'Projekt', 'Reference (odkaz do ProjectWise) – doplní projektant');
    const zast = new Set(['výrobce', 'staničení', 'datum výroby'].map(k => projekt[k]).filter(v => !prazdne(v)).map(String));
    for (const b of bloky) {
      const pr = b.vlastnosti.filter(([sk, n, h]) => prazdne(h) && !(sk === 'I1' && norm(n) === 'reference')).map(x => x[1].trim());
      if (pr.length) kon('DOPLNIT', b.nazev, 'prázdné: ' + pr.join(', '));
      const z = b.vlastnosti.filter(([, , h]) => zast.has(String(h))).map(x => x[1].trim());
      if (z.length) kon('INFO', b.nazev, 'zástupná hodnota: ' + z.join(', '));
    }
    return { bloky, zpravy, nazevListu: String(projekt['název listu'] || '').trim() };
  }

  // ---------------------------------------------------------------- zápis do Excelu
  function zapisList(wb, nazevListu, bloky, prepsat) {
    const exist = wb.getWorksheet(nazevListu);
    if (exist) { if (!prepsat) throw new Error(`List ${nazevListu} už v souboru je. Zaškrtni „Přepsat existující list“.`); wb.removeWorksheet(exist.id); }
    const ws = wb.addWorksheet(nazevListu);
    // šířky sloupců podle vzoru (Datový standard final)
    const sirky = { 2: 36.7, 3: 14.4, 4: 25, 5: 60, 6: 17, 7: 38.7, 8: 22.6, 9: 12, 10: 16, 11: 12, 12: 12 };
    for (const [c, w] of Object.entries(sirky)) ws.getColumn(+c).width = w;
    const tucne = { name: 'Calibri', size: 11, bold: true }, okraj = { left: { style: 'medium' } };
    let r = 2;
    for (const b of bloky) {
      const sl = {}, hl = [b.nazev, 'CCI_Klasifikace', 'DS_Standard'];
      b.skupiny.forEach((sk, i) => { sl[sk] = 5 + i; hl.push(`SŽ_Ž_${sk}`); });
      hl.forEach((h, i) => { const c = ws.getCell(r, 2 + i); c.value = h; c.font = tucne; if (i >= 3) c.alignment = { horizontal: 'center' }; });
      ws.getCell(r, 2).border = okraj; r++;
      b.cci.forEach((v, i) => { ws.getCell(r, 2).value = `CCI_${i + 1}`; ws.getCell(r, 2).border = okraj; ws.getCell(r, 3).value = v ?? null; r++; });
      for (const [k, v] of Object.entries(b.ds)) { ws.getCell(r, 2).value = k; ws.getCell(r, 2).border = okraj; ws.getCell(r, 4).value = v ?? null; r++; }
      for (const [sk, n, h] of b.vlastnosti) {
        ws.getCell(r, 2).value = `SŽ_${sk[0]}_${n}`; ws.getCell(r, 2).border = okraj;
        if (h != null) ws.getCell(r, sl[sk]).value = h;
        r++;
      }
      r++;
    }
    return ws;
  }

  function textKontroly(nazevListu, bloky, zpravy) {
    let t = `Kontrola – list ${nazevListu}, ${bloky.length} tabulek prvků\n\n`;
    for (const u of ['CHYBA', 'OVĚŘIT', 'POZOR', 'DOPLNIT', 'INFO']) for (const z of zpravy) if (z.u === u) t += `[${z.u}] ${z.p}: ${z.t}\n`;
    return t;
  }

  // vstup ve tvaru z Python verze (listy Projekt a Prvky)
  function nactiVstup(wb) {
    const projekt = {}, prvky = [];
    const p = wb.getWorksheet('Projekt'), s = wb.getWorksheet('Prvky');
    if (!p || !s) throw new Error('Vstupní soubor musí mít listy „Projekt“ a „Prvky“.');
    p.eachRow((row, n) => { const v = radek(row); if (n > 1 && v[1] && !String(v[1]).startsWith('#')) projekt[String(v[1]).trim()] = v[2] ?? ''; });
    let hl = null;
    s.eachRow((row, n) => {
      const v = radek(row);
      if (n === 1) { hl = v.map(x => String(x ?? '').trim()); return; }
      if (prazdne(v[1])) return;
      const o = {}; hl.forEach((h, i) => { if (h) o[h] = v[i] ?? ''; }); prvky.push(o);
    });
    return { projekt, prvky };
  }

  // ---------------------------------------------------------------- čtení výkresu Claudem
  function zadaniVykresu(mapovani, popisObrazku) {
    const druhy = mapovani.filter(m => !prazdne(m.Prvek)).map(m => `- ${m.Prvek} (${m['Typ elementu DSŽS']}${m['Stavební výrobek'] ? ', ' + m['Stavební výrobek'] : ''})`).join('\n');
    return `Jsi projektant elektro (přeložky vedení VN/NN pro distributora) a připravuješ podklady pro negrafické informace 3D modelu podle Datového standardu železničních staveb.

Na obrázcích je jeden výkres jednoho stavebního objektu (SO). ${popisObrazku}

Úkol:
1. Z rohového razítka přečti: označení objektu (řada / úsek / řazení, např. SO191 35 01 → "SO1913501"), název objektu, stupeň dokumentace, měřítko, katastrální území a číslo/název přílohy.
2. Z legendy zjisti, čím se na výkresu kreslí nový stav, demontáž a stávající stav (barvy, typy čar, značky).
3. Na výkresu najdi všechny prvky, které patří k TOMUTO SO (popisky SO s jeho číslem, barva/čára dle legendy). Prvky jiných SO ignoruj.
4. Spočítej je a rozliš fázi: "Trvalý stav" (nově budované), "Demolice" (demontáž), "Provizorní stav".
5. Délky liniových prvků (vodiče, kabely) odhadni z měřítka výkresu jen tehdy, když to jde rozumně; u vodičů venkovního vedení vynásob délku trasy počtem vodičů. Když délku neznáš, nech ji prázdnou.
6. Kde si nejsi jistý (typ prvku, počet, kabel vs. venkovní vedení), napiš to do poznámky slovy "OVĚŘIT – …".

Používej JEN tyto druhy prvků (pole "Prvek" musí být přesně jeden z názvů):
${druhy}
Co nejde zařadit, dej do "nezarazeno".

Odpověz POUZE jedním JSON objektem v tomto tvaru:
{"razitko":{"SO":"SO1913501","nazev_objektu":"...","stupen":"DPS","meritko":"1:1000","katastr":"...","priloha":"..."},
 "legenda":"krátce, čím je kreslen nový stav a demontáž",
 "prvky":[{"Prvek":"Sloup","Označení / popis":"...","Počet":2,"Délka":null,"Fáze":"Trvalý stav","Poznámka / zdroj":"..."}],
 "nezarazeno":["..."],
 "shrnuti":"2–3 věty, co přeložka dělá"}`;
  }

  function prevezmiOdpoved(o, mapovani) {
    if (!o || typeof o !== 'object' || !Array.isArray(o.prvky)) throw new Error('Odpověď nemá seznam prvků.');
    const druhy = new Map(mapovani.filter(m => !prazdne(m.Prvek)).map(m => [norm(m.Prvek), m.Prvek]));
    const prvky = [], navic = [];
    for (const p of o.prvky) {
      const d = druhy.get(norm(p && p.Prvek));
      if (!d) { navic.push(String(p && p.Prvek || '?') + (p && p['Označení / popis'] ? ' – ' + p['Označení / popis'] : '')); continue; }
      const f = FAZE.find(x => norm(x) === norm(p['Fáze'])) || '';
      const num = v => (v === null || v === undefined || v === '' || isNaN(Number(v))) ? '' : String(Number(v));
      prvky.push({ 'Prvek': d, 'Označení / popis': String(p['Označení / popis'] ?? ''), 'Počet': num(p['Počet']), 'Délka': num(p['Délka']),
        'Fáze': f, 'Poznámka / zdroj': 'Claude z výkresu' + (p['Poznámka / zdroj'] ? ': ' + String(p['Poznámka / zdroj']) : '') });
    }
    const r = o.razitko || {}, projekt = {};
    const i = infoZVykresu(String(r.SO || '').replace(/\s+/g, ''));
    if (i) Object.assign(projekt, i);
    return { projekt, prvky, nezarazeno: [...navic, ...(Array.isArray(o.nezarazeno) ? o.nezarazeno.map(String) : [])],
      razitko: r, legenda: String(o.legenda || ''), shrnuti: String(o.shrnuti || '') };
  }

  root.NI = { norm, prazdne, nactiDSS, najdi, sestav, zapisList, textKontroly, nactiVstup, infoZVykresu, zadaniVykresu, prevezmiOdpoved,
    MAPOVANI_HLAVICKA, MAPOVANI_VYCHOZI, PROJEKT_VYCHOZI, PRVKY_SLOUPCE, PRVKY_UKAZKA, FAZE };
})(typeof window !== 'undefined' ? window : globalThis);
