"""Reads door lists from spreadsheets and pasted cells, without third-party packages."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from .model import ModelError

LIMIT = 5000
# Entity tricks in a hostile workbook need a DOCTYPE, which office files never have.
DOCTYPE = re.compile(rb"<!DOCTYPE", re.I)

COLUMNS = {
    "ref": ("ref", "reference", "door", "porte", "name", "nom", "n", "no", "num", "numero", "id", "repere", "code"),
    "height": ("doorheight", "height", "h", "hauteur", "haut", "longueur"),
    "width": ("doorwidth", "width", "w", "largeur", "larg", "l"),
    "thickness": ("doordepth", "depth", "thickness", "t", "epaisseur", "ep", "epais", "profondeur"),
    "hand": ("side", "hand", "orientation", "sens", "cote", "main", "ouverture", "gd", "dg"),
    "qty": ("qty", "quantity", "count", "qte", "quantite", "nombre", "nb"),
    "hinge": ("hinge", "hinges", "selectedhinge", "paumelle", "paumelles", "charniere", "charnieres"),
    "hinge_count": ("hingecount", "hingenumber", "nbpaumelles", "nbcharnieres"),
    "lock": ("lock", "selectedlock", "serrure"),
    "lock_height": ("lockheight", "lockxposition", "lockx", "hauteurserrure"),
    "lock_offset": ("lockzposition", "lockz"),
    "handle": ("handle", "barrel", "selectedbarrel", "poignee", "cylindre"),
    "handle_height": ("handleheight", "barrelxposition", "barrelx", "hauteurpoignee"),
    "backset": ("backset", "barrelyposition", "barrely", "axe"),
    "hinge_offset": ("hingezposition", "hingez"),
    **{f"hinge{i}": (f"hinge{i}xposition", f"hinge{i}", f"h{i}") for i in range(1, 11)},
}
LEFT = ("g", "l", "left", "gauche", "gch")
RIGHT = ("d", "r", "right", "droite", "droit", "dte")


def plain(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\(.*?\)|\bmm\b|[^a-z0-9]", "", text)


def parse_xml(data):
    if DOCTYPE.search(data[:4096]):
        raise ModelError("This spreadsheet file is not valid")
    return ET.fromstring(data)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def read(name, data):
    """Rows of text from a file. The type comes from the extension."""
    extension = name.lower().rsplit(".", 1)[-1]
    try:
        if extension in ("xlsx", "xlsm"):
            rows = read_xlsx(data)
        elif extension == "ods":
            rows = read_ods(data)
        elif extension in ("csv", "tsv", "txt"):
            rows = read_text(decode(data))
        elif extension == "xls":
            raise ModelError("Save the old .xls file as .xlsx first, then import it")
        else:
            raise ModelError("Use an .xlsx, .ods or .csv file")
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError) as exc:
        if isinstance(exc, ModelError):
            raise
        raise ModelError(f"{name} could not be read. Is it a real spreadsheet?") from None
    return clean(rows)


def decode(data):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def read_text(text):
    """CSV, semicolon CSV as French Excel writes it, or cells pasted with tabs."""
    head = next((line for line in text.splitlines() if line.strip()), "")
    mark = max("\t;,", key=head.count)
    return [row for row in csv.reader(io.StringIO(text), delimiter=mark)]


def clean(rows):
    rows = [[str(c).strip() for c in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if len(rows) > LIMIT:
        raise ModelError(f"The sheet has more than {LIMIT} rows")
    width = max(map(len, rows), default=0)
    return [row + [""] * (width - len(row)) for row in rows]


def member(archive, name):
    info = archive.getinfo(name)
    if info.file_size > 60_000_000:
        raise ModelError("The spreadsheet is too large")
    return archive.read(info)


def read_xlsx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            for item in parse_xml(member(archive, "xl/sharedStrings.xml")):
                shared.append(
                    "".join(
                        t.text or ""
                        for part in ([item] + [r for r in item if local(r.tag) == "r"])
                        for t in part
                        if local(t.tag) == "t"
                    )
                )
        sheet = first_sheet(archive, names)
        rows = []
        for row in parse_xml(member(archive, sheet)).iter():
            if local(row.tag) != "row":
                continue
            cells = []
            for cell in row:
                if local(cell.tag) != "c":
                    continue
                column = column_index(cell.get("r", ""), len(cells))
                if column >= 200:
                    break
                cells += [""] * (column - len(cells))
                cells.append(cell_text(cell, shared))
            rows.append(cells)
            if len(rows) > LIMIT * 2:
                raise ModelError(f"The sheet has more than {LIMIT} rows")
        return rows


def first_sheet(archive, names):
    """The first tab as the user sees it, which is not always sheet1.xml."""
    try:
        book = parse_xml(member(archive, "xl/workbook.xml"))
        links = parse_xml(member(archive, "xl/_rels/workbook.xml.rels"))
        tab = next(e for e in book.iter() if local(e.tag) == "sheet")
        ident = next(v for k, v in tab.attrib.items() if local(k) == "id")
        target = next(e.get("Target") for e in links if e.get("Id") == ident)
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        if path in names:
            return path
    except (StopIteration, KeyError):
        pass
    return sorted(n for n in names if n.startswith("xl/worksheets/sheet"))[0]


def column_index(ref, default):
    letters = re.match(r"[A-Z]+", ref)
    if not letters:
        return default
    index = 0
    for c in letters[0]:
        index = index * 26 + ord(c) - 64
    return index - 1


def cell_text(cell, shared):
    kind = cell.get("t")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.iter() if local(t.tag) == "t")
    value = next((v.text or "" for v in cell if local(v.tag) == "v"), "")
    if kind == "s":
        return shared[int(value)] if value else ""
    if kind in (None, "n") and value:
        return f"{float(value):.10g}"
    return value


def read_ods(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = parse_xml(member(archive, "content.xml"))
    table = next(e for e in root.iter() if local(e.tag) == "table")

    def attribute(element, name):
        return next((v for k, v in element.attrib.items() if local(k) == name), None)

    rows = []
    for row in table.iter():
        if local(row.tag) != "table-row":
            continue
        cells = []
        for cell in row:
            if local(cell.tag) not in ("table-cell", "covered-table-cell"):
                continue
            number = attribute(cell, "value")
            text = " ".join("".join(p.itertext()) for p in cell if local(p.tag) == "p")
            repeat = int(attribute(cell, "number-columns-repeated") or 1)
            # The last cell usually repeats to the end of the sheet.
            cells += [f"{float(number):.10g}" if number else text] * min(repeat, 200 - len(cells))
        while cells and not cells[-1]:
            cells.pop()
        repeat = int(attribute(row, "number-rows-repeated") or 1)
        if cells:
            rows += [cells] * min(repeat, LIMIT)
        if len(rows) > LIMIT * 2:
            raise ModelError(f"The sheet has more than {LIMIT} rows")
    return rows


def guess(rows):
    """Match header cells to door fields. Returns (mapping by column, whether a header exists)."""
    if not rows:
        return {}, False
    mapping, taken = {}, set()
    for index, cell in enumerate(rows[0]):
        key = plain(cell)
        for name, words in COLUMNS.items():
            if key and key in words and name not in taken:
                mapping[index] = name
                taken.add(name)
                break
    if mapping:
        return mapping, True
    # No header: assume height, width, thickness, then hand and quantity.
    numeric = [i for i, c in enumerate(rows[0]) if amount(c) is not None]
    for index, name in zip(numeric, ("height", "width", "thickness")):
        mapping[index] = name
    for index, cell in enumerate(rows[0]):
        if index not in mapping and "hand" not in taken and hand(cell):
            mapping[index] = "hand"
            taken.add("hand")
    return mapping, False


def amount(text):
    text = re.sub(r"(?i)\s*mm$", "", str(text).strip()).replace("\u202f", "").replace("\u00a0", "")
    text = text.replace(" ", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def hand(text):
    key = plain(text)
    return "left" if key in LEFT else "right" if key in RIGHT else None


def doors(rows, mapping, header, library=()):
    """Turn rows into door records. Rows that cannot be used are reported, not dropped quietly.

    Library is a list of hardware, matched by name.
    """
    names = {(h.kind, plain(h.name)): h.id for h in library}
    result, problems, merged = [], [], {}
    fields = {name: int(column) for column, name in mapping.items() if name}
    if "height" not in fields or "width" not in fields:
        raise ModelError("Choose which columns hold the height and the width")
    for line, row in enumerate(rows[1:] if header else rows, 2 if header else 1):

        def cell(name):
            index = fields.get(name)
            return row[index] if index is not None and index < len(row) else ""

        door, bad = {}, []
        for name in ("height", "width", "thickness", "qty", "hinge_count", "lock_height",
                     "lock_offset", "handle_height", "backset", "hinge_offset"):
            text = cell(name)
            if not text:
                continue
            value = amount(text)
            if value is None:
                bad.append(f"{name.replace('_', ' ')} is \"{text}\"")
            else:
                door[name] = int(value) if name in ("qty", "hinge_count") else value
        if "height" not in door or "width" not in door:
            if not bad:
                bad.append("height or width is empty")
        if cell("hand"):
            side = hand(cell("hand"))
            if side:
                door["hand"] = side
            else:
                bad.append(f"hand is \"{cell('hand')}\"")
        for kind in ("hinge", "lock", "handle"):
            if cell(kind):
                match = names.get((kind, plain(cell(kind))))
                if match:
                    door[kind] = match
                else:
                    bad.append(f"no {kind} called \"{cell(kind)}\"")
        spots = []
        for name in (f"hinge{i}" for i in range(1, 11)):
            if cell(name):
                spots.append(amount(cell(name)))
                if spots[-1] is None:
                    bad.append(f"{name} is \"{cell(name)}\"")
        spots = [s for s in spots if s]
        if spots:
            door["hinge_positions"] = spots
        if bad:
            problems.append(f"Row {line}: {', '.join(bad)}")
            continue
        door["ref"] = cell("ref")
        door.setdefault("qty", 1)
        key = repr(sorted((k, v) for k, v in door.items() if k != "qty"))
        if key in merged:
            merged[key]["qty"] += door["qty"]
        else:
            merged[key] = door
            result.append(door)
    return result, problems
