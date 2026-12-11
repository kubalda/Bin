#!/usr/bin/env python3
"""Syntetický 2D výkres trasy VN 22 kV pro test trasa3d (stávající PB 1–3, nové PB 4, 5T a odbočka)."""
import sys
from pathlib import Path

import ezdxf

out = Path(sys.argv[1] if len(sys.argv) > 1 else "trasa_test.dxf")
doc = ezdxf.new("R2013", setup=True)
doc.header["$INSUNITS"] = 6
msp = doc.modelspace()
blk = doc.blocks.new("PB_SYMBOL")
blk.add_circle((0, 0), 0.8)
for name in ("PB 22 kV", "Vedení 22 kV venkovní", "Stanice vn", "Úsečník bez dálkového ovládání - pozice",
             "Popiskový text - PB vn - nenatírané - SJZ", "Popiskový text - Konzole - Typ",
             "Popiskový text - PB vn - nenatírané - Výška_Tahové namáhání", "Popiskový text - Vedení vn venkovní"):
    doc.layers.add(name)
X0, Y0 = -565000.0, -1094000.0
poles = {"1": (0, 0), "2": (90, 5), "3": (170, -10), "4": (250, 0), "5T": (250, -45)}
labels = {"1": ("10,5 m/10 kN", "Rovinná těžká"), "2": ("10,5 m/3 kN", "Rovinná lehká"),
          "3": ("10,5 m/3 kN", "Rovinná lehká")}
for num, (x, y) in poles.items():
    p = (X0 + x, Y0 + y)
    msp.add_blockref("PB_SYMBOL", p, dxfattribs={"layer": "PB 22 kV"})
    if num in labels:
        h, k = labels[num]
        msp.add_text(num, dxfattribs={"layer": "Popiskový text - PB vn - nenatírané - SJZ", "height": 1.2}).set_placement((p[0] + 4, p[1] - 2))
        msp.add_text(h, dxfattribs={"layer": "Popiskový text - PB vn - nenatírané - Výška_Tahové namáhání", "height": 1.2}).set_placement((p[0] + 4, p[1]))
        msp.add_text(k, dxfattribs={"layer": "Popiskový text - Konzole - Typ", "height": 1.2}).set_placement((p[0] + 4, p[1] - 4))
    else:
        msp.add_mtext(f"Souřadnice nového PB č. {num}\\PX={p[0]:.4f}\\PY={p[1]:.4f}",
                      dxfattribs={"insert": (p[0] + 6, p[1] + 10), "char_height": 1.0})
msp.add_mtext("Nový PB č. 4\\P10,5 m/15 kN", dxfattribs={"insert": (X0 + 254, Y0 + 4), "char_height": 1.0})
msp.add_mtext("Nový betonový sloup (JB) č. 4, JB 10,5 m/15 kN:\\PKonzola Pařát III lehká kotevní na JB Ø 180-250 mm:\\P"
              "Konzola rovinná odbočná 1000 mm na JB o Ø 220-250 mm:", dxfattribs={"insert": (X0 + 260, Y0 + 30), "char_height": 1.0})
msp.add_mtext("Podpěrný bod: JB 10,5 m/20 kN, č. 5T\\PUmístění: X= %.4f; Y= %.4f\\P"
              "- transformátor 22/0,4 kV - 250 kVA\\PNová jednosloupová distribuční trafostanice 22/0,4 kV:\\PNázev: TEST FARMA"
              % (X0 + 250, Y0 - 45), dxfattribs={"insert": (X0 + 270, Y0 - 40), "char_height": 1.0})
msp.add_blockref("PB_SYMBOL", (X0 + 250, Y0 - 45), dxfattribs={"layer": "Stanice vn"})
msp.add_lwpolyline([(X0 + x, Y0 + y) for x, y in (poles["1"], poles["2"], poles["3"], poles["4"])],
                   dxfattribs={"layer": "Vedení 22 kV venkovní"})
msp.add_line((X0 + 250, Y0), (X0 + 250, Y0 - 45), dxfattribs={"color": 1})
msp.add_mtext("Nové venkovní vedení VN 22 kV\\P3x AlFe 42-AL1/7-ST1A [45 m]", dxfattribs={"insert": (X0 + 253, Y0 - 20), "char_height": 1.0})
msp.add_text("AlFe 3x35", dxfattribs={"layer": "Popiskový text - Vedení vn venkovní", "height": 1.2}).set_placement((X0 + 45, Y0 + 5))
doc.saveas(out)
print(out)
