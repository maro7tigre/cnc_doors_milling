"""Files, sheets and the local server."""

import base64
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import zipfile

from doorwizard import sheet
from doorwizard.app import App
from doorwizard.model import Door, ModelError, dump
from doorwizard.server import ACTIONS, make_server
from doorwizard.store import Store


def door(**values):
    return dump(Door(hinge="concealed-111", lock="mortise-235", **values))


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = App(Store(self.root / "data"))


class ExportTests(Folder):
    def setUp(self):
        super().setUp()
        self.machine = {**self.app.state()["machine"], "output": str(self.root / "out")}

    def job(self, *doors):
        return self.app.save_job(dict(id="j1", name="Villa n°3 / étage", doors=list(doors)))

    def test_needs_a_confirmed_machine(self):
        self.app.save_machine(self.machine)
        self.job(door())
        with self.assertRaisesRegex(ModelError, "Confirm"):
            self.app.export("j1")
        self.assertFalse((self.root / "out").exists())

    def test_writes_good_doors_and_reports_the_rest(self):
        self.app.save_machine({**self.machine, "confirmed": True})
        self.job(door(ref="../P1"), door(thickness=20), door(hand="left"))
        result = self.app.export("j1")
        self.assertEqual([f["name"] for f in result["files"]], ["01_P1_2100x900x40_right.ngc", "03_2100x900x40_left.ngc"])
        self.assertEqual([s["label"] for s in result["skipped"]], ["Door 2"])
        self.assertIn("breaks out", result["skipped"][0]["why"])
        folder = Path(result["folder"])
        self.assertEqual(folder.parent, self.root / "out")
        text = (folder / "01_P1_2100x900x40_right.ngc").read_bytes()
        self.assertTrue(text.isascii())
        self.assertNotIn(b"\r", text)

    def test_right_and_left_for_every_door(self):
        self.app.save_machine({**self.machine, "confirmed": True})
        self.app.save_job(dict(id="j1", name="Pair", doors=[door(hand="left")], both=True))
        result = self.app.export("j1")
        self.assertEqual([f["name"] for f in result["files"]], ["01_2100x900x40_right.ngc", "01_2100x900x40_left.ngc"])
        right, left = ((Path(result["folder"]) / f["name"]).read_text().splitlines() for f in result["files"])
        self.assertIn("G54", right)
        self.assertIn("G55", left)
        self.assertEqual(self.app.job("j1")["doors"][0]["hand"], "left")

    def test_never_overwrites_someone_elses_file(self):
        self.app.save_machine({**self.machine, "confirmed": True})
        self.job(door())
        path = Path(self.app.export("j1")["folder"]) / "01_2100x900x40_right.ngc"
        self.assertEqual(len(self.app.export("j1")["files"]), 1)
        path.write_text("(my own program)\nM2\n")
        result = self.app.export("j1")
        self.assertEqual(result["files"], [])
        self.assertIn("not made by this app", result["skipped"][0]["why"])
        self.assertEqual(path.read_text(), "(my own program)\nM2\n")


class StoreTests(Folder):
    def test_library_survives_a_restart(self):
        item = self.app.state()["library"][0]
        item.pop("placeholders")
        self.app.save_hardware({**item, "name": "Renamed"})
        again = App(Store(self.root / "data"))
        self.assertEqual(again.state()["library"][0]["name"], "Renamed")

    def test_deleted_jobs_go_to_the_trash(self):
        self.app.save_job(dict(id="j1", name="One", doors=[]))
        self.app.delete_job("j1")
        self.assertEqual(self.app.state()["jobs"], [])
        self.assertEqual(len(list((self.root / "data/trash").iterdir())), 1)

    def test_a_broken_job_does_not_hide_the_others(self):
        self.app.save_job(dict(id="j1", name="One", doors=[]))
        (self.root / "data/jobs/j2.json").write_text("{half")
        jobs = self.app.state()["jobs"]
        self.assertEqual([j.get("broken", False) for j in jobs], [False, True])

    def test_job_names_cannot_leave_the_folder(self):
        for bad in ("../x", "a/b", "", "x" * 60):
            with self.assertRaises(ModelError):
                self.app.job(bad)

    def test_bad_values_are_refused(self):
        for bad in ({"height": "tall"}, {"height": float("nan")}, {"height": -5}, {"hand": "up"}):
            with self.assertRaises(ModelError):
                self.app.program({**door(), **bad})


def workbook(rows):
    """Smallest xlsx Excel would also open, with shared strings and gaps in a row."""
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    strings, cells = [], []
    for r, row in enumerate(rows, 1):
        line = ""
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if value is None:
                continue
            if isinstance(value, str):
                strings.append(value)
                line += f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
            else:
                line += f'<c r="{ref}"><v>{value}</v></c>'
        cells.append(f'<row r="{r}">{line}</row>')
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">{"".join(f"<si><t>{s}</t></si>" for s in strings)}</sst>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{main}"><sheetData>{"".join(cells)}</sheetData></worksheet>')
    return data.getvalue()


class SheetTests(Folder):
    rows = [["N°", "Hauteur", "Largeur", "Épaisseur", "Sens", "Qté"], ["P1", 2100, 900, 40, "D", 2], ["P2", 2040, 830, None, "G", 1]]

    def check(self, rows):
        mapping, header = sheet.guess(rows)
        self.assertTrue(header)
        doors = self.app.sheet_doors(rows, mapping, header, door(thickness=45))["doors"]
        self.assertEqual(
            [(d["ref"], d["height"], d["width"], d["thickness"], d["hand"], d["qty"]) for d in doors],
            [("P1", 2100, 900, 40, "right", 2), ("P2", 2040, 830, 45, "left", 1)],
        )
        self.assertEqual({d["hinge"] for d in doors}, {"concealed-111"})

    def test_xlsx(self):
        self.check(sheet.read("order.xlsx", workbook(self.rows)))

    def test_pasted_and_french_csv(self):
        text = "\n".join("\t".join("" if v is None else str(v) for v in r) for r in self.rows)
        self.check(sheet.read_text(text))
        self.check(sheet.read("order.csv", text.replace("\t", ";").encode("cp1252")))

    def test_units_and_problem_rows(self):
        rows = [["Height", "Width"], ["2100 mm", "90,5"], ["oops", "900"], ["2100", ""]]
        mapping, header = sheet.guess(rows)
        result = self.app.sheet_doors(rows, mapping, header, door())
        self.assertGreaterEqual(len(result["problems"]), 1)
        self.assertTrue(any("oops" in p for p in result["problems"]))

    def test_not_a_sheet(self):
        for name, data in (("a.xlsx", b"PK\x03\x04junk"), ("a.xls", b"\xd0\xcf\x11\xe0old"), ("a.csv", b"")):
            with self.assertRaises(ModelError):
                self.app.read_sheet(name, base64.b64encode(data).decode())


class ServerTests(Folder):
    def setUp(self):
        super().setUp()
        self.server = make_server(self.app, 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, **headers):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        response = connection.getresponse()
        return response.status, response.read()

    def test_only_this_app_can_ask(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.ask("POST", "/api/state", "{}", X_Door_Wizard="1")[0], 200)
        self.assertEqual(self.ask("POST", "/api/state", "{}")[0], 403)
        self.assertEqual(self.ask("POST", "/api/state", "{}", X_Door_Wizard="1", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("GET", "/", Host="evil.example:8420")[0], 403)

    def test_only_listed_actions_and_files(self):
        for action in ("store", "cache", "__init__", "inspect", "with_params"):
            self.assertNotIn(action, ACTIONS)
            self.assertEqual(self.ask("POST", f"/api/{action}", "{}", X_Door_Wizard="1")[0], 404)
        self.assertEqual(self.ask("GET", "/")[0], 200)
        for path in ("/../server.py", "/..%2fserver.py", "/%2e%2e/%2e%2e/main.py", "/js"):
            self.assertEqual(self.ask("GET", path)[0], 404)

    def test_problems_arrive_as_text(self):
        status, body = self.ask("POST", "/api/job", json.dumps({"id": "none"}), X_Door_Wizard="1")
        self.assertEqual((status, json.loads(body)["error"]), (400, "This job no longer exists"))


if __name__ == "__main__":
    unittest.main()
