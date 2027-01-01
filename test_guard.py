# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import json, os, sys, tempfile, subprocess, unittest
from pathlib import Path
from unittest.mock import patch
from vvl.workflow import Project, record_log, analyze, take_pair, stock, pack, xdf, tune
from vvl.store import _publication


def sample(x=33):
    return b"Time,Engine,Pressure,Wideband,IAT,Trim\n" + b"".join(
        f"{n * 50},1300,{x},1,25,0\n".encode() for n in range(10)
    )


class Interrupted(BaseException):
    pass


class Publication(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)

    def project(self, n="p"):
        return Project(self.root / n)

    def test_anchored_retry_both_sides(self):
        funcs = [
            lambda p, **kw: record_log(p, 0, sample(), True, **kw),
            lambda p, **kw: take_pair(p, 0, pack(tune(stock())), xdf(), True, **kw),
            lambda p, **kw: analyze(p, 0, 1, **kw),
        ]
        for n, fn in enumerate(funcs):
            for after in (False, True):
                with self.subTest(n=n, after=after):
                    name = str(n) + str(after)
                    p = self.project(name)
                    if n == 2:
                        record_log(p, 0, sample(), True)
                    fn(p)
                    anchor = p.repeat_anchor()
                    length = len(p.history)
                    real = os.replace

                    def fail(a, b):
                        if after:
                            real(a, b)
                        raise Interrupted

                    with patch.object(os, "replace", side_effect=fail):
                        with self.assertRaises(Interrupted):
                            fn(p, repeat_from=anchor)
                    q = self.project(name)
                    width = [3, 2, 2][n]
                    self.assertEqual(len(q.history), length + after * width)
                    first = fn(q, repeat_from=anchor)
                    self.assertEqual(len(q.history), length + width)
                    self.assertEqual(fn(q, repeat_from=anchor), first)
                    self.assertEqual(len(q.history), length + width)
                    fn(q, repeat_from=q.repeat_anchor())
                    self.assertEqual(len(q.history), length + 2 * width)
                    with self.assertRaises(ValueError):
                        fn(q, repeat_from=anchor)
                    self.assertEqual(self.project(name).history, q.history)

    def test_conflicting_retry(self):
        p = self.project()
        tok = p.repeat_anchor()
        record_log(p, 0, sample(), True, repeat_from=tok)
        old = p.index.read_bytes()
        for arg in (tok, "", 1, False, "3:" + "0" * 64, "1:" + "1" * 64):
            with self.assertRaises(ValueError):
                record_log(p, 0, sample(50), True, repeat_from=arg)
        with self.assertRaises(ValueError):
            record_log(p, 0, sample(), True, allow_repeat=True, repeat_from=tok)
        self.assertEqual(old, p.index.read_bytes())

    def test_current_reads(self):
        p = self.project()
        record_log(p, 0, sample(), True)
        idx = take_pair(p, 0, pack(tune(stock())), xdf(), True)
        for key, targets in [
            (p.history[1]["source"], (1, 2, 3)),
            (p.get(idx + 1)["xdf"], (idx, idx + 1)),
            (p.history[2]["object"], (2, 3)),
            (p.history[0]["object"], (1, 2, 3, idx, idx + 1)),
        ]:
            target = p.root / "objects" / key
            spare = target.with_suffix(".missing")
            target.rename(spare)
            try:
                for i in targets:
                    with self.assertRaises(ValueError):
                        p.get(i)
            finally:
                spare.rename(target)
        self.assertEqual(p.get(3), self.project().get(3))

    def test_writer_serialization(self):
        p = self.project()
        q = self.project()
        real = os.replace
        attempted = []

        def contender(a, b):
            with self.assertRaisesRegex(ValueError, "publication lock"):
                take_pair(q, 0, pack(tune(stock())), xdf(), True)
            attempted.append(True)
            real(a, b)

        with patch.object(os, "replace", side_effect=contender):
            record_log(p, 0, sample(), True)
        self.assertEqual(attempted, [True])
        self.assertEqual(self.project().history, p.history)
        self.assertEqual(q.get(0), stock())
        with self.assertRaises(ValueError):
            q.get_current(0)
        with self.assertRaises(ValueError):
            q.save("rollback", stock(), 0)

    def test_second_process(self):
        p = self.project()
        code = """from vvl.store import Project,stock
import sys
p=Project(sys.argv[1])
try:p.save('rollback',stock(),0)
except ValueError as exc:
    if 'publication lock' not in str(exc): raise
    print('refused')
else:print('committed')
"""

        def call():
            return subprocess.check_output(
                [sys.executable, "-B", "-c", code, str(p.root)], text=True, timeout=12
            ).strip()

        with _publication(p.root):
            self.assertEqual(call(), "refused")
        self.assertEqual(call(), "committed")
        self.assertEqual(len(self.project().history), 2)

    def test_cli_anchor(self):
        p = self.project()
        log = self.root / "data.csv"
        log.write_bytes(sample())

        def call(*args):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-B", "-m", "vvl", *args, "--project", str(p.root)], timeout=12
                )
            )

        call("import-log", "--file", str(log))
        token = call("repeat-anchor")
        for _ in range(2):
            call("import-log", "--file", str(log), "--repeat-from", token)
        self.assertEqual(len(self.project().history), 7)
