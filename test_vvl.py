# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import unittest, tempfile, subprocess, sys
from vvl.workflow import *
from vvl.signals import contract


class Cases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.d = stock()
        self.q = dict(stock(), cam=SWAP)
        self.t = tune(self.q)

    def rejects(self, f, *a):
        with self.assertRaises(ValueError):
            f(*a)

    def test_reproducible(self):
        for s in SCENARIOS:
            rows = run(stock(), s)
            self.assertEqual(len({sha(rows), sha(run(stock(), s)), sha(run(stock(), s))}), 1)
            self.assertFalse(contract(s, rows, 50)[1])

    def test_cam(self):
        self.assertEqual(sha(self.d["tables"]), sha(self.q["tables"]))
        self.assertEqual(self.q["cam"], self.t["cam"])
        self.assertTrue(filling(self.d, 700, 32) > filling(self.q, 700, 32))
        self.assertTrue(filling(self.d, 5200, 98) < filling(self.q, 5200, 98))
        self.assertLess(abs(run(self.t, "Idle")[-1]["trim_pct"]), 0.2)
        self.assertLess(run(self.q, "Idle")[-1]["trim_pct"], -5)
        self.assertEqual(events(SWAP)["IVO_BTDC"], 4)

    def test_identity(self):
        for d in [
            dict(stock(), box="CVT"),
            dict(stock(), reference="seat"),
            dict(stock(), boost=5),
            dict(stock(), events={"IVO_BTDC": 40}),
            dict(stock(), schema=2),
        ]:
            self.rejects(validate, d)
        self.rejects(run, self.d, "boost")
        self.rejects(run, self.d, "Idle", 0)
        self.rejects(edit, self.d, "VE", -1, 88)
        self.rejects(edit, self.d, "VE", 0, float("nan"))
        self.d["tables"]["VE"]["x"] = list(reversed(RPM))
        self.rejects(validate, self.d)

    def test_physics(self):
        h = self.d["hardware"]
        self.assertAlmostEqual(shaft(math.pi * 0.78, h), 60 * 3.73)
        self.assertAlmostEqual(road(0, h), 2150 * 9.81 * 0.014)
        self.assertAlmostEqual(road(20, h) - road(0, h), 252)
        self.assertAlmostEqual(lookup(BASE, 37.5, 800), 66)
        self.assertAlmostEqual(charge(self.d, 3000, 100, 25)[0], 0.9 * 75000000 / (287 * 298.15))
        self.assertAlmostEqual(point(self.d, 3000, 100)["wideband"], 0.88)
        self.assertAlmostEqual(shaft(1000 * math.pi * 0.78 / (60 * 3.73), h) * 2, 2000)

    def test_drive(self):
        for box in BOX:
            a = run(dict(self.d, box=box), "Acceleration")
            self.assertGreater(max(x["gear"] for x in a), 2)
            self.assertTrue(any(x["gear"] != x["gear_cmd"] for x in a))
            self.assertAlmostEqual(
                a[-1]["input_rpm"], a[-1]["output_rpm"] * BOX[box][a[-1]["gear"] - 1], places=4
            )
        self.assertTrue(run(self.d, "Cruise")[0]["lock"])
        self.assertIsNone(run(self.d, "Idle")[0]["gear"])
        self.assertLess(run(self.d, "Decel")[-1]["km_h"], 93.6)

    def test_coupled(self):
        traffic = []
        rows = run(self.d, "Acceleration", traffic=traffic)
        self.assertTrue(any(r["reduce"] for r in rows))
        self.assertTrue(any(0 < r["clutch_fill"] < 1 for r in rows))
        self.assertTrue(all(r["wheel_kW"] <= r["kW"] + 0.001 for r in rows if r["kW"] >= 0))
        self.assertTrue(all(r["converter_heat"] >= 0 for r in rows))
        self.assertTrue(all(m["delivery"] > m["ms"] for m in traffic))
        self.assertIsNone(rows[0]["torque_seen"])
        self.assertEqual(rows[1]["torque_seen"], rows[0]["torque_Nm"])
        stock_peak = max(r["kW"] for r in run(self.d, "Dyno"))
        self.assertGreater(max(r["kW"] for r in run(self.t, "Dyno")), stock_peak)

    def test_dt(self):
        a = [run(self.d, "Acceleration", dt)[-1]["km_h"] for dt in (25, 50, 100)]
        self.assertLess(max(a) - min(a), 3)

    def test_revision(self):
        p = Project(self.root)
        i = p.save("build", self.q, 0)
        j = p.save("tune", self.t, i)
        k = p.save("rollback", p.get(i), j)
        self.assertEqual(Project(self.root).get(k), self.q)
        self.assertEqual(p.get(0), stock())
        p.get(0)["cam"]["int_deg"] = 240
        self.assertEqual(p.get(0), stock())
        (self.root / "objects" / p.history[j]["object"]).write_bytes(b"corrupt")
        self.rejects(Project, self.root)

    def test_export(self):
        m = export(self.root, self.t)
        self.assertFalse((self.root / "candidate.bin").exists())
        self.rejects(export, self.root, self.t, "yes")
        export(self.root, self.t, sha(m))
        a, b = [(self.root / f).read_bytes() for f in ["stock.bin", "candidate.bin"]]
        self.assertEqual(a, (self.root / "restored.bin").read_bytes())
        self.assertEqual(import_pair(b, xdf(), True)["tables"], self.t["tables"])
        allowed = {o for c in m["changes"] for o in [c["offset"], c["offset"] + 1]}
        self.assertTrue(all(i in allowed for i, (x, y) in enumerate(zip(a[:-4], b)) if x != y))
        self.rejects(import_pair, b, xdf())
        self.rejects(import_pair, b"BAD!" + b[4:], xdf(), True)
        self.rejects(import_pair, a, xdf().replace(b'0xa"', b'0x8"'))
        self.rejects(import_pair, a, xdf().replace(b"0x02", b"0x00"))
        self.rejects(unpack, b, definition() + b" ")
        self.rejects(unpack, a[:-4] + bytes(4), definition())

    def test_edited_pair(self):
        b = bytearray(pack(self.d))
        b[16:18] = (700).to_bytes(2, "little")
        p = Project(self.root)
        i = take_pair(p, 0, bytes(b), xdf(), True)
        self.assertEqual(p.get(i)["tables"]["VE"]["raw"][0], 700)
        b[16:18] = bytes(2)
        self.rejects(import_pair, bytes(b), xdf(), True)

    def test_log(self):
        raw = synthetic(self.t)
        log = parse(raw)
        self.assertEqual(len(log["gaps"]), 1)
        a = compare(self.t, log)
        self.assertEqual(a["held"]["n"], 30)
        self.assertAlmostEqual(a["fit"]["mean"], 0.024, places=4)
        b = compare(self.t, log, a["fit"]["mean"])
        self.assertLess(b["held"]["rmse"], 0.002)
        self.assertGreater(compare(self.q, log)["held"]["rmse"], a["held"]["rmse"])
        self.assertTrue(any(v["n"] == 0 for v in a["grid"].values()))
        for r in log["rows"]:
            if r["holdout"]:
                r["wb"] += 0.1
        self.assertEqual(compare(self.t, log)["fit"], a["fit"])

    def test_units(self):
        raw = b"t,r,p,y\n0,1000,10,\n0.05,,,14.7\n0.1,2000,12,"
        a = parse(
            raw,
            dict(time="t", rpm="r", map="p", wb="y"),
            dict(UNITS, time="s", map="psi_abs", wb="AFR"),
            0,
        )
        row = a["rows"][0]
        self.assertEqual(row["rpm"], 1500)
        self.assertAlmostEqual(row["kPa"], 11 * 6.894757)
        self.assertEqual(row["wb"], 1)
        self.assertIsNone(row["trim"])
        self.rejects(parse, b"hello")
        self.rejects(parse, synthetic(self.d), MAP, dict(UNITS, map="psi"))
        self.rejects(parse, b"Time,Pressure,Engine,Wideband\n1,55,800,1\n1,50,800,1")

    def test_events(self):
        b = Bus()
        self.assertEqual(b.receive("ECM", "gear"), (None, "missing"))
        for v in (1, 2):
            b.send("gear", v, 10, "TCM", "ECM", "index", 50)
        state = b.snapshot()
        b.step(10)
        self.assertEqual(b.receive("ECM", "gear"), (2, "valid"))
        b.step(61)
        self.assertEqual(b.receive("ECM", "gear"), (None, "stale"))
        self.rejects(b.step, 9)
        b.restore(state)
        b.step(10)
        self.assertEqual(b.receive("ECM", "gear")[0], 2)
        b.reset()
        self.assertFalse(b.events)

    def test_body(self):
        lab = network()
        r = {x["ms"]: x for x in lab["rows"]}
        self.assertEqual(r[0]["state"], "missing")
        self.assertFalse(r[100]["lamp"])
        self.assertTrue(r[150]["lamp"])
        self.assertTrue(all(r[t]["command"] for t in range(100, 1200, 50)))
        self.assertFalse(r[1200]["command"])
        self.assertFalse(r[1250]["lamp"])
        self.assertTrue(r[900]["aux"])
        self.assertEqual(r[3200]["state"], "stale")
        self.assertEqual(r[2200]["gear_seen"], 2)
        self.assertEqual(r[150]["tach"], 1000)
        self.assertTrue(r[900]["trailer"] and r[900]["fan"])
        self.assertEqual(r[3200]["tach_state"], "stale")
        self.assertTrue(any(e["state"] == "late" for e in lab["events"]))
        self.assertEqual(
            [e["raw"] for e in replay(lab["events"])], [e["raw"] for e in lab["events"]]
        )

    def test_release(self):
        r = encode(
            dict(
                images=[sha(b"a"), sha(b"b")],
                original=sha(b""),
                candidate=sha(b""),
                claims=[],
                registry={},
                findings=[],
            )
        )
        self.rejects(panel, r)
        self.assertEqual(panel(r, [sha(r)])["claims"], [])
        bad = encode(dict(images=[]))
        self.rejects(panel, bad, [sha(bad)])

    def test_demo_preserves_existing_project(self):
        project = Project(self.root)
        project.save("build", self.q, 0, encode(SWAP))

        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        with self.assertRaisesRegex(ValueError, "Demo needs a new project"):
            demo(self.root)
        self.assertEqual(snapshot(), before)

    def test_cli(self):
        cmd = [sys.executable, "-B", "-m", "vvl", "demo", "--project", str(self.root)]
        report = json.loads(subprocess.check_output(cmd, timeout=40))
        self.assertEqual(len(report["scenarios"]), 8)
        self.assertEqual(Project(self.root).get(2), self.t)

    def test_gui(self):
        result = json.loads(
            subprocess.check_output(
                [sys.executable, "-B", "-m", "vvl", "smoke", "--project", str(self.root)],
                timeout=35,
            )
        )
        self.assertEqual(result["smoke"], "pass")
        for w, h, x, y in result["dimensions"]:
            self.assertTrue(w <= x and h <= y)


if __name__ == "__main__":
    unittest.main()
