#!/usr/bin/env python3
"""Makes app/fonts/Icons.ttf: the few icons of Font Awesome Free that the browser uses.

Only needed after a change to ICONS in app/sdl.py. Needs fonttools and brotli, and the webfonts folder of
the npm package @fortawesome/fontawesome-free. Run: python3 scripts/make_icons.py .../package
"""
import json
import os
import re
import sys

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
source = sys.argv[1]
names = re.search(r'ICONS = \{n: chr\(0xe000 \+ i\) for i, n in enumerate\("""(.*?)"""', open(os.path.join(ROOT, "app/sdl.py")).read(), re.S).group(1).split()
fonts = {k: TTFont(os.path.join(source, "webfonts", "fa-%s.woff2" % k)) for k in ("solid-900", "regular-400")}
known = json.load(open(os.path.join(source, "metadata", "icon-families.json")))
glyphs, widths, codes = {".notdef": TTGlyphPen(None).glyph()}, {".notdef": (512, 0)}, {}
for i, name in enumerate(names):
    font = fonts["regular-400" if name.startswith("o:") else "solid-900"]      # o: the outlined kind
    glyph = font.getBestCmap()[int(known[name.replace("o:", "")]["unicode"], 16)]
    pen, all_glyphs = TTGlyphPen(None), font.getGlyphSet()
    all_glyphs[glyph].draw(Cu2QuPen(pen, 0.5))
    plain = "icon%d" % i
    glyphs[plain], widths[plain], codes[0xe000 + i] = pen.glyph(), (all_glyphs[glyph].width, 0), plain
size = fonts["solid-900"]["head"].unitsPerEm
new = FontBuilder(size, isTTF=True)
new.setupGlyphOrder(list(glyphs))
new.setupCharacterMap(codes)
new.setupGlyf(glyphs)
new.setupHorizontalMetrics({n: (w, new.font["glyf"][n].xMin if hasattr(new.font["glyf"][n], "xMin") else 0) for n, (w, _) in widths.items()})
new.setupHorizontalHeader(ascent=size * 7 // 8, descent=-size // 8)
new.setupNameTable({"familyName": "EddieKBrowser Icons", "styleName": "Regular",        # their name is reserved for the whole font
                    "copyright": "Copyright (c) 2026 Fonticons, Inc. (https://fontawesome.com). A selection of its icons.",
                    "licenseDescription": "SIL Open Font License 1.1"})
new.setupOS2(sTypoAscender=size * 7 // 8, sTypoDescender=-size // 8, usWinAscent=size * 7 // 8, usWinDescent=size // 8)
new.setupPost()
new.font["head"].created = new.font["head"].modified = 0        # same input, same file
new.font.recalcTimestamp = False
new.save(os.path.join(ROOT, "app/fonts/Icons.ttf"))
print("%d icons, %d bytes" % (len(names), os.path.getsize(os.path.join(ROOT, "app/fonts/Icons.ttf"))))
