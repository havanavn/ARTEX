"""Minimal .xlsx reader built on the standard library.

An .xlsx file is a zip of XML parts, so reading one needs no third-party
package. That matters here: this machine's Python is externally managed
(PEP 668), so `pip install openpyxl` is refused, and a venv would need network
access through the corporate tunnel. Stdlib keeps the importer dependency-free.

Only what a flat data sheet needs is implemented: shared strings, inline
strings, and plain cell values. Formulas resolve to their cached value.
"""

import re
import zipfile
from xml.etree import ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
CELL_RE = re.compile(r"^([A-Z]+)(\d+)$")


def _col_index(ref):
    """'A'->0, 'B'->1, ... 'AA'->26. Cells can be sparse, so we need the index."""
    m = CELL_RE.match(ref or "")
    if not m:
        return None
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _text(el):
    return "".join(el.itertext()).strip() if el is not None else ""


def _shared_strings(zf):
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    # <si> may hold one <t> or several <r><t> runs; itertext joins both.
    return [_text(si) for si in root.findall(f"{NS}si")]


def _sheet_paths(zf):
    names = [n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
    return sorted(names, key=lambda n: int(re.sub(r"\D", "", n) or 0))


def sheet_names(path):
    with zipfile.ZipFile(path) as zf:
        try:
            root = ET.fromstring(zf.read("xl/workbook.xml"))
        except KeyError:
            return []
        return [s.get("name", "") for s in root.iter(f"{NS}sheet")]


def rows(path, sheet=None):
    """Yield each row as a list of trimmed strings, padded to the widest cell."""
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        paths = _sheet_paths(zf)
        if not paths:
            return
        target = paths[0]
        if sheet is not None:
            names = sheet_names(path)
            if sheet in names:
                idx = names.index(sheet)
                if idx < len(paths):
                    target = paths[idx]
        root = ET.fromstring(zf.read(target))
        for row in root.iter(f"{NS}row"):
            cells = {}
            for c in row.findall(f"{NS}c"):
                i = _col_index(c.get("r"))
                if i is None:
                    continue
                t = c.get("t")
                if t == "s":
                    v = c.find(f"{NS}v")
                    try:
                        cells[i] = shared[int(v.text)] if v is not None else ""
                    except (ValueError, IndexError):
                        cells[i] = ""
                elif t == "inlineStr":
                    cells[i] = _text(c.find(f"{NS}is"))
                else:
                    v = c.find(f"{NS}v")
                    cells[i] = (v.text or "").strip() if v is not None else ""
            if not cells:
                continue
            width = max(cells) + 1
            yield [cells.get(i, "") for i in range(width)]
