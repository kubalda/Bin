#!/usr/bin/env python3
"""Sestaví offline prohlížeč: kód z viewer_template.html + three.js 0.170.0 -> viewer_bundle.js.

Potřebuje Node.js:  npm install three@0.170.0 esbuild@0.24.0   (v libovolném adresáři NODE_DIR)
Spuštění:           python tools/build_viewer.py NODE_DIR
dwg2web pak vkládá viewer_bundle.js přímo do HTML (funguje bez internetu).
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
node_dir = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
tpl = (ROOT / "viewer_template.html").read_text(encoding="utf-8")
m = re.search(r'<script type="module">\n(.*?)</script>', tpl, re.S)
src = m.group(1).replace("from 'three/addons/", "from 'three/examples/jsm/")
with tempfile.TemporaryDirectory(dir=node_dir) as tmp:
    entry = Path(tmp) / "viewer.js"
    entry.write_text(src, encoding="utf-8")
    out = Path(tmp) / "bundle.js"
    subprocess.check_call([str(node_dir / "node_modules" / ".bin" / "esbuild"), str(entry), "--bundle",
                           "--format=esm", "--minify", "--target=es2022", "--legal-comments=none",
                           f"--outfile={out}"], cwd=node_dir)
    js = out.read_text(encoding="utf-8").replace("</script", "<\\/script")
(ROOT / "viewer_bundle.js").write_text(js, encoding="utf-8")
print(f"viewer_bundle.js: {len(js) / 1024:.0f} kB")
