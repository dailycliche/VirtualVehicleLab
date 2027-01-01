# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import unittest, tempfile
from types import SimpleNamespace
from vvl.gui import *
from vvl.dyno import imperial


class DynoReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.p = Project(self.path)
        q = dict(stock(), cam=SWAP)
        self.p.save("build", q, 0)
        self.p.save("tune", tune(q), 1)
        for s in ["Idle", "Dyno"]:
            matrix(self.p, [0, 1, 2], s)

    def test_outputs(self):
        series = saved_series(self.p)
        for (_, _, rows), peak in zip(
            series, [(317.87, 351.11), (356.54, 374.25), (358.85, 374.61)]
        ):
            for row in rows:
                hp, tq = imperial(row)
                self.assertAlmostEqual(hp, tq * row["rpm"] * (2 * math.pi) / 33000, delta=0.000002)
            self.assertEqual(
                tuple(round(max(imperial(r)[k] for r in rows), 2) for k in (0, 1)), peak
            )
            self.assertEqual(rows[-1]["rpm"], 5984.375)

    def test_misassigned_run(self):
        self.p.history[6]["parent"] = 1
        with self.assertRaises(ValueError):
            saved_series(self.p)
        self.p.history[6]["parent"] = 0
        with self.assertRaises(ValueError):
            saved_series(self.p, [3, 4, 5])
        record = self.p.get(6)
        record["rows"][2]["rpm"] = 900
        record["manifest"]["trace"] = sha(record["rows"])
        self.p.history[6]["object"] = self.p.blob(encode(record))
        with self.assertRaises(ValueError):
            saved_series(self.p)

    def test_invalid_packets(self):
        a, b = sha(b"A"), sha(b"B")
        for invalid in [[a, b, a], [a, {}], None, a, [1, 2], []]:
            raw = encode(
                dict(images=invalid, original=a, candidate=b, claims=[], registry={}, findings=[])
            )
            with self.assertRaises(ValueError):
                panel(raw, [sha(raw)])
        for val in [[], None, 1, "test"]:
            raw = encode(val)
            with self.assertRaises(ValueError):
                panel(raw, [sha(raw)])

    def test_ui(self):
        before = self.p.index.read_bytes()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0)
        errors = []
        a = App(root, self.path)
        root.report_callback_exception = lambda t, v, b: errors.append(str(v))
        root.update()
        c = a.chart
        d = a.dyno
        self.assertEqual([r[1] for r in a.series], [6, 7, 8])
        self.assertEqual(len(c.find_withtag("curve")), 6)
        self.assertEqual(a.metric.get(), MODE)
        for width, height in [(950, 650), (1200, 830)]:
            root.geometry(f"{width}x{height}")
            root.update()
            for item in c.find_all():
                if c.type(item) == "text":
                    left, top, right, bottom = c.bbox(item)
                    self.assertTrue(
                        left >= 0
                        and right <= c.winfo_width()
                        and top >= 0
                        and bottom <= c.winfo_height() + 2,
                        (c.itemcget(item, "text"), c.bbox(item)),
                    )
        c.event_generate("<Button-1>", x=40, y=52)
        self.assertEqual(len(c.find_withtag("curve")), 4)
        d.toggle(0)
        self.assertEqual(len(c.find_withtag("curve")), 6)
        c.event_generate("<Button-1>", x=int(d.x(3000)), y=210)
        self.assertTrue(d.fixed)
        self.assertEqual(d.rpm[d.index], 3000)
        d.step(1)
        self.assertEqual(d.rpm[d.index], 3015.625)
        d.freeze()
        d.motion(SimpleNamespace(x=100000, y=280))
        self.assertEqual(d.index, 319)
        a.sc.set("Idle")
        a.scenario_changed()
        root.update()
        self.assertFalse(d.active)
        a.restore()
        root.update()
        self.assertEqual(len(c.find_withtag("curve")), 6)
        self.assertEqual(before, self.p.index.read_bytes())
        self.assertFalse(errors, errors)
