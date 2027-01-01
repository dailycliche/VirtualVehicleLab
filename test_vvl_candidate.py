# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import unittest, tempfile
from pathlib import Path
from vvl import logs
from vvl.store import Project


class ImportAndHistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.p = Project(self.path)
        self.raw = b"Time,Engine,Pressure,Wideband,IAT,Trim\n" + b"".join(
            f"{i * 50},1400,12,1,22,0\n".encode() for i in range(10)
        )
        for source in [logs.MAP, logs.UNITS]:
            self.addCleanup(source.update, source.copy())

    def state(self):
        return {
            str(p.relative_to(self.path)): p.read_bytes()
            for p in self.path.rglob("*")
            if p.is_file()
        }

    def test_returned_units(self):
        old = logs.parse(self.raw, lag=0)
        old["units"]["map"] = "psi_abs"
        new = logs.parse(self.raw, lag=0)
        self.assertEqual([x["kPa"] for x in new["rows"]], [12.0] * 10)
        self.assertEqual(new["units"]["map"], "kPa")

    def test_returned_mapping(self):
        old = logs.parse(self.raw, lag=0)
        old["mapping"]["map"] = "Missing"
        self.assertEqual(logs.parse(self.raw, lag=0)["mapping"]["map"], "Pressure")

    def test_caller_mutation(self):
        mapping = logs.MAP.copy()
        units = logs.UNITS.copy()
        a = logs.parse(self.raw, mapping, units, lag=0)
        mapping["map"] = "Absent"
        units["map"] = "psi_abs"
        self.p.save("log", a, 0, self.raw)
        b = Project(self.path).get(1)
        self.assertEqual(
            (b["units"]["map"], b["mapping"]["map"], b["rows"][0]["kPa"]), ("kPa", "Pressure", 12)
        )

    def test_blank_time(self):
        with self.assertRaises(ValueError):
            logs.parse(self.raw.replace(b"\n0,", b"\n,", 1))

    def test_overflow_time(self):
        with self.assertRaises(ValueError):
            logs.parse(self.raw.replace(b"\n0,", b"\n1e307,", 1), units=dict(logs.UNITS, time="s"))

    def test_failed_save_preserves_history(self):
        self.p.save("log", logs.parse(self.raw), 0, self.raw)
        previous = self.state()
        for bad in ("invalid", None, [], True):
            with self.assertRaises(ValueError):
                self.p.save(bad, {"fake": 4}, 1, b"bad")
            self.assertEqual(self.state(), previous)
            self.assertEqual(Project(self.path).history, self.p.history)
        self.p.save("log", logs.parse(self.raw), 1, self.raw)
        self.assertEqual(len(Project(self.path).history), 3)
