# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import json, sys, unittest, subprocess, tempfile
from pathlib import Path
from vvl import model, signals
from vvl.store import Project, xdf, pack


class AxisAndClock(unittest.TestCase):
    def test_legacy_identity(self):
        self.assertEqual(
            model.sha(model.stock()),
            "e2930ef44639000ed173a6611f8fca4492ed8a7467fdccb6ef9262c1decddf70",
        )

    def test_axis_isolation(self):
        old = model.stock()
        reference = model.sha(old)
        q = model.stock()
        q["tables"]["VE"]["x"][0] += 10
        q["tables"]["VE"]["y"][0] += 5
        self.assertEqual(q["tables"]["spark"]["x"][0], 25)
        self.assertEqual(reference, model.sha(old))
        self.assertEqual(reference, model.sha(model.stock()))
        with self.assertRaises(ValueError):
            model.validate(q)

    def test_trace_shape(self):
        rows = model.run(model.stock(), "Idle")
        for bad in (
            [],
            rows[:-1],
            rows[1:],
            rows + [dict(rows[-1], ms=len(rows) * 50)],
            [dict(rows[0], ms=False)] + rows[1:],
        ):
            with self.assertRaises(ValueError):
                signals.contract("Idle", bad, 50)
        for scenario, dt in [("Idle", 50.0), ("unknown", 50), ("Idle", 0)]:
            with self.assertRaises(ValueError):
                signals.contract(scenario, rows, dt)

    def test_missing_sample(self):
        for name in model.SCENARIOS:
            data = model.run(model.stock(), name)
            self.assertEqual(signals.contract(name, data, 50)[1], [])
            for value in (None, "900", False, float("nan")):
                damaged = [dict(data[0], rpm=value)] + data[1:]
                self.assertEqual(signals.contract(name, damaged, 50)[1][0][:2], [0, "rpm"])


class ActionIntent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.p = self.base / "work"
        self.source = self.base / "log.csv"
        self.source.write_text(
            "Time,Engine,Pressure,Wideband\n" + "".join(f"{i * 20},1400,45,1\n" for i in range(20))
        )
        self.opts = self.base / "settings.json"
        self.opts.write_text("{}")

    def call(self, *args, ok=False):
        t = subprocess.run(
            [sys.executable, "-B", "-m", "vvl", *map(str, args), "--project", str(self.p)],
            capture_output=True,
            timeout=25,
        )
        if not ok:
            self.assertNotEqual(t.returncode, 0, args)
            self.assertNotIn(b"Traceback", t.stderr)
        else:
            self.assertEqual(t.returncode, 0, t.stderr)
            return json.loads(t.stdout)

    def test_rejected_initial_import(self):
        for data in (
            dict(
                units=dict(time="ms", map="unsupported", wb="lambda", iat="C", rpm="rpm", trim="%")
            ),
            dict(mapping=dict(time="Time", map="Absent", wb="Wideband", rpm="Engine")),
        ):
            self.opts.write_text(json.dumps(data))
            self.call("import-log", "--file", self.source, "--options", self.opts)
            self.assertFalse(self.p.exists())
        for args in [
            ("import-log", "--file", self.source, "--rev", "1"),
            ("import-log", "--file", self.base / "missing"),
            ("import-pair", "--file", self.source, "--xdf", self.opts),
            ("compare", "--log", 0),
            ("edit", "--cell", "wrong", "0", "5"),
            ("build", "--file", self.opts),
            ("repeat-anchor",),
        ]:
            self.call(*args)
            self.assertFalse(self.p.exists())

    def test_reject_ambiguous_and_unused(self):
        args = ["import-log", "--file", self.source]
        for extras in [
            ("--file", self.source),
            ("--rev", 0, "--rev", 0),
            ("--log", 0),
            ("--options", self.opts, "--options", self.opts),
            ("--project", self.base / "other"),
            ("--scen", "Idle"),
            ("--scenario", "Idle"),
        ]:
            self.call(*args, *extras)
            self.assertFalse(self.p.exists())
        self.assertEqual(self.call(*args, ok=True)[0], 1)
        saved = Project(self.p)
        token = saved.repeat_anchor()
        self.call(*args, "--repeat-from", token, "--file", self.source)
        self.call("compare", "--log", 3)
        self.call("compare", "--log", 1, "--rev", 2)
        self.assertEqual(saved.history, Project(self.p).history)

    def test_pair_and_tune(self):
        b = self.base / "example.bin"
        x = self.base / "example.xdf"
        b.write_bytes(pack(model.stock()))
        x.write_bytes(xdf())
        self.call("import-pair", "--file", b, "--xdf", x, "--edited", "--edited")
        self.assertFalse(self.p.exists())
        self.assertEqual(self.call("import-pair", "--file", b, "--xdf", x, ok=True), 1)
        self.assertEqual(self.call("edit", "--rev", 1, "--cell", "VE", 0, 56.4, ok=True), 3)
        self.assertEqual(Project(self.p).get_current(3)["tables"]["VE"]["raw"][0], 564)
