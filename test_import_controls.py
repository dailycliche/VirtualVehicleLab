# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from vvl import logs
from vvl.store import Project


class ImportControls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "working"
        self.csv = self.root / "input.csv"
        self.csv.write_text(
            "Time,Engine,Pressure,Wideband,IAT,Trim\n"
            + "".join(f"{i * 20},1800,53,1,20,0\n" for i in range(20))
        )
        self.options = self.root / "settings.json"

    def cli(self, *args, ok=True):
        p = subprocess.run(
            [sys.executable, "-B", "-m", "vvl", *args, "--project", str(self.project)],
            capture_output=True,
            timeout=20,
        )
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)

    def test_cli_rejects_control_keys_before_creation(self):
        for data in [
            '{"allow_repeat":true}',
            '{"synthetic_source":true}',
            '{"repeat_from":"x"}',
            '{"lag":10,"lag":0}',
            '{"mapping":{"time":"Time","time":"Seconds"}}',
            '{"units":null}',
            '{"gap":false}',
            '{"lag":-1}',
            '{"stoich":NaN}',
            "null",
            "{",
            '{"lag":1e400}',
        ]:
            with self.subTest(data=data):
                self.options.write_text(data)
                self.cli(
                    "import-log", "--file", str(self.csv), "--options", str(self.options), ok=False
                )
                self.assertFalse(self.project.exists())

    def test_argument_conflicts_are_nonwriting(self):
        self.cli("import-log", "--file", str(self.csv), "--edited", ok=False)
        self.cli("compare", "--options", str(self.options), ok=False)
        self.cli("import-log", "--file", str(self.csv), "--repeat-from", "1:" + "1" * 64, ok=False)
        self.cli("import-log", ok=False)
        self.assertFalse(self.project.exists())
        p = Project(self.project)
        token = p.repeat_anchor()
        old = p.index.read_bytes()
        for values in [(token, "bad"), ("bad", token), (token, token)]:
            self.cli(
                "import-log",
                "--file",
                str(self.csv),
                "--repeat-from",
                values[0],
                "--repeat-from",
                values[1],
                ok=False,
            )
            self.assertEqual(old, p.index.read_bytes())

    def test_valid_settings_and_retries(self):
        self.options.write_text(
            json.dumps(dict(lag=20, gap=150, stoich=14.7, mapping=logs.MAP, units=logs.UNITS))
        )
        args = ["import-log", "--file", str(self.csv), "--options", str(self.options)]
        self.assertEqual(self.cli(*args)[0], 1)
        self.assertEqual(self.cli(*args)[0], 1)
        token = self.cli("repeat-anchor")
        for _ in range(2):
            self.assertEqual(self.cli(*args, "--repeat-from", token)[0], 4)
        q = Project(self.project)
        self.assertEqual(len(q.history), 7)
        v = q.get_current(4)
        self.assertEqual(len(v["rows"]), 19)
        self.assertEqual(v["origin"], "user supplied, unverified")

    def test_multiple_breaks(self):
        data = b"Time,Engine,Pressure,Wideband\n" + b"".join(
            f"{t},900,60,1\n".encode() for t in [0, 20, 40, 60, 220, 240, 260, 440, 460, 480]
        )
        self.assertEqual(
            [i["ms"] for i in logs.parse(data, lag=20, gap=50)["rows"]],
            [0, 20, 40, 220, 240, 440, 460],
        )
        self.assertEqual(logs.parse(data, lag=0, gap=50)["skipped"], 0)
        with self.assertRaises(ValueError):
            logs.parse(data, lag=220, gap=50)
