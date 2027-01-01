# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import unittest
from vvl.bench import Bus, Gateway


class ClockContract(unittest.TestCase):
    def test_horizon(self):
        b = Bus()
        for at, lag in [(3600001, 0), (3600000, 1), (3599999, 2)]:
            before = b.snapshot()
            with self.assertRaises(ValueError):
                b.send("a", 0, at, "a", "p", "U", 4, lag)
            self.assertEqual(before, b.snapshot())
        b.send("a", 0, 3599999, "a", "p", "U", 4, 1)
        b.step(3600000)
        self.assertEqual((0, "valid"), b.receive("p", "a"))

    def test_sample_clock(self):
        b = Bus()
        g = Gateway({("p", "a"): ("q", "a", 1)})
        for populated in (False, True):
            if populated:
                b.send("a", 0, 10, "a", "p", "U", 10)
                b.send("a", 73, 12, "a", "p", "U", 10)
            b.step(10)
            for t in [9, 11, 13, None, 10.0, "10", True]:
                before = b.snapshot()
                with self.assertRaises(ValueError):
                    g.forward(b, t, "p", "a")
                self.assertEqual(before, b.snapshot())
        b.step(13)
        self.assertEqual("sent", g.forward(b, 13, "p", "a"))
        b.step(14)
        self.assertEqual((73, "valid"), b.receive("q", "a"))
        b.step(23)
        self.assertEqual((None, "stale"), b.receive("q", "a"))
