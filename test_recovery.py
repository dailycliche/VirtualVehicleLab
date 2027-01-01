# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

"""Local generated LAB1 data only. Deliberate damage stays in fresh temp directories."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from copy import deepcopy

from vvl import logs
from vvl.model import encode, sha, stock, tune
from vvl.workflow import Project, record_log, analyze, take_pair, pack, xdf


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "work"
        self.raw = logs.synthetic(stock())

    def pair(self, project):
        return take_pair(project, 0, pack(tune(stock())), xdf(), True)

    def log(self, project):
        return record_log(project, 0, self.raw, True)

    def unchanged(self, project, expected):
        self.assertEqual(project.history, expected)
        self.assertEqual(Project(project.root).history, expected)
        self.assertEqual(project.index.read_bytes(), encode(expected))
        for obj in (project.root / "objects").iterdir():
            self.assertEqual(obj.name, sha(obj.read_bytes()))
        self.assertFalse(list(project.root.rglob(".vvl-*")))

    def interrupt(self, module, fn, hit):
        original = getattr(module, fn)
        calls = 0

        def failing(*args, **kw):
            nonlocal calls
            calls += 1
            if calls == hit:
                raise OSError("synthetic " + fn + " interruption")
            return original(*args, **kw)

        return patch.object(module, fn, failing)

    def test_creation_publication_and_retry(self):
        for exists in (False, True):
            faults = [("link", 1), ("link", 2), ("fsync", 1), ("fsync", 2)]
            if exists:
                faults.extend([("link", 3), ("link", 4)])
            elif os.name == "nt":
                faults.append(("rename", 1))
            for fn, idx in faults:
                with self.subTest(exists=exists, fn=fn, hit=idx):
                    path = self.root / (str(exists) + fn + str(idx))
                    if exists:
                        path.mkdir()
                    with self.interrupt(os, fn, idx), self.assertRaises(OSError):
                        Project(path)
                    self.assertFalse(path.exists() and list(path.iterdir()))
                    if os.name == "nt":
                        self.assertEqual(path.exists(), exists)
                    self.assertFalse(list(self.root.glob(".vvl-create-*")))
                    p = Project(path)
                    self.assertEqual(p.get(0), stock())
                    self.unchanged(p, p.history)

    def test_preexisting_unknown_project_is_not_repaired(self):
        self.path.mkdir()
        marker = self.path / "unrecognized"
        marker.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            Project(self.path)
        self.assertEqual(list(self.path.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")
        index = self.path / "history.json"
        for contents in [b"{}", b"[]", b"{", b"[null]", b'[{"version":0,"version":1}]']:
            index.write_bytes(contents)
            with self.assertRaises(ValueError):
                Project(self.path)
            self.assertEqual(index.read_bytes(), contents)

    def test_unknown_digest_collision_preserved(self):
        p = Project(self.path)
        e = deepcopy(p.history)
        key = sha(b"complete")
        file = p.root / "objects" / key
        file.write_bytes(b"part")
        with self.assertRaises(ValueError):
            p.blob(b"complete")
        self.assertEqual(file.read_bytes(), b"part")
        self.assertEqual(Project(self.path).history, e)

    def test_short_write_holds_and_same_bytes_retry(self):
        p = Project(self.path)
        saved = deepcopy(p.history)
        real = Path.open

        def partial(path, mode="r", *args, **kwargs):
            stream = real(path, mode, *args, **kwargs)
            if mode == "wb" and path.name.startswith(".vvl-"):
                write = stream.write
                stream.write = lambda b: write(b[:2])
            return stream

        with patch.object(Path, "open", partial), self.assertRaises(ValueError):
            p.blob(b"retry me")
        self.unchanged(p, saved)
        self.assertFalse((p.root / "objects" / sha(b"retry me")).exists())
        self.assertEqual(p.read(p.blob(b"retry me")), b"retry me")

    def test_fault_matrix(self):
        for name, op, kinds in [
            ("pair", self.pair, ["tune", "import receipt"]),
            ("log", self.log, ["log", "comparison", "bias hypothesis"]),
        ]:
            for fn, count in [("link", 4), ("fsync", 5), ("replace", 1)]:
                for idx in range(1, count + 1):
                    with self.subTest(action=name, fn=fn, hit=idx):
                        p = Project(self.root / (name + fn + str(idx)))
                        p.save("build", stock(), 0)
                        baseline = deepcopy(p.history)
                        with self.interrupt(os, fn, idx), self.assertRaises(OSError):
                            op(p)
                        self.unchanged(p, baseline)
                        op(p)
                        reopened = Project(p.root)
                        self.assertEqual([r["kind"] for r in reopened.history[2:]], kinds)
                        self.assertEqual(reopened.history, p.history)
                        k = reopened.save("rollback", stock(), 1)
                        self.assertEqual(Project(p.root).get(k), stock())

    def test_single_replacement_per_batch_and_after_commit_signal(self):
        p = Project(self.path)
        real = os.replace

        def late(src, dst):
            real(src, dst)
            raise OSError("after replace")

        for fn in [self.pair, self.log]:
            with patch.object(os, "replace", side_effect=late) as replacement:
                fn(p)
                self.assertEqual(replacement.call_count, 1)
            self.unchanged(p, p.history)
        self.assertEqual(len(p.history), 6)

    def test_stale_writer_cannot_replace_history(self):
        a = Project(self.path)
        b = Project(self.path)
        self.pair(a)
        with self.assertRaises(ValueError):
            self.log(b)
        self.unchanged(a, a.history)

    def test_log_identity_rechecked_on_save(self):
        p = Project(self.path)
        original = logs.parse(self.raw)
        for mode in (
            "digest",
            "row",
            "timing",
            "unit",
            "attachment",
            "cached",
            "missing",
            "boolean",
        ):
            log = deepcopy(original)
            source = self.raw
            if mode == "digest":
                log["source"] = "0" * 64
            if mode == "row":
                log["rows"][0]["rpm"] += 1
            if mode == "timing":
                log["lag_ms"] = 0
            if mode == "unit":
                log["units"]["map"] = "psi_abs"
            if mode == "attachment":
                source = self.raw + b"\n"
            if mode == "cached":
                log["rows"][0]["holdout"] = int(log["rows"][0]["holdout"])
            if mode == "missing":
                source = None
            if mode == "boolean":
                log["lag_ms"] = True
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                p.save("log", log, 0, source)
        self.unchanged(p, p.history[:1])

    def test_derived_reference_checks_and_cross_revision(self):
        p = Project(self.path)
        self.pair(p)
        j, _, _ = self.log(p)
        analyze(p, 1, j)
        old = deepcopy(p.history)
        for i, key, val, parent in [
            (4, "log", -1, 0),
            (4, "log", True, 0),
            (4, "log", 1, 0),
            (4, "log", 999, 0),
            (4, "revision", "wrong", 0),
            (4, "bias", 1, 0),
            (5, "comparison", -1, 0),
            (5, "comparison", 99, 0),
            (5, "comparison", 3, 0),
            (5, "comparison", 6, 0),
            (5, "log", 1, 0),
            (5, "comparison", 4, 1),
        ]:
            data = p.get(i)
            data[key] = val
            with self.subTest(i=i, key=key, value=val), self.assertRaises(ValueError):
                p.save(p.history[i]["kind"], data, parent)
        for bad in [-1, True, 3, 4]:
            with self.assertRaises(ValueError):
                p.save("build", stock(), bad)
        self.unchanged(p, old)

    def test_reopen_refuses_tampering_without_rewriting(self):
        p = Project(self.path)
        self.pair(p)
        self.log(p)
        base = deepcopy(p.history)
        for mode in [
            "definition",
            "image",
            "xml",
            "derived",
            "parent",
            "orphan",
            "forward",
            "version",
            "kind",
            "float",
            "raw",
        ]:
            h = deepcopy(base)
            if mode == "definition":
                r = p.get(2)
                r["xdf"] = "0" * 64
                h[2]["object"] = p.blob(encode(r))
            if mode == "image":
                h[1]["source"] = p.blob(pack(stock()))
            if mode == "xml":
                r = p.get(2)
                r["xdf"] = p.blob(b"<x/>")
                h[2]["object"] = p.blob(encode(r))
            if mode == "derived":
                r = p.get(4)
                r["samples"][0]["residual"] += 1
                h[4]["object"] = p.blob(encode(r))
            if mode == "parent":
                h[4]["parent"] = 3
            if mode == "orphan":
                h = h[:2]
            if mode == "forward":
                r = p.get(5)
                r["comparison"] = 5
                h[5]["object"] = p.blob(encode(r))
            if mode == "version":
                h[1]["version"] = "future"
            if mode == "kind":
                h[1]["kind"] = "unknown"
            if mode == "float":
                h[3]["parent"] = 0.0
            if mode == "raw":
                h[3]["source"] = p.blob(self.raw + b"\n")
            data = encode(h)
            p.index.write_bytes(data)
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                Project(self.path)
            self.assertEqual(p.index.read_bytes(), data)
        p.index.write_bytes(encode(base))
        self.unchanged(p, base)

    def test_missing_receipt_definition(self):
        p = Project(self.path)
        self.pair(p)
        xml = p.root / "objects" / sha(xdf())
        xml.unlink()
        with self.assertRaises(ValueError):
            Project(self.path)
        self.assertFalse(xml.exists())

    def test_valid_custom_log(self):
        p = Project(self.path)
        data = b"t,r,p,w\n" + b"".join(f"{i / 10},1400,10,14.7\n".encode() for i in range(24))
        opts = dict(
            mapping=dict(time="t", rpm="r", map="p", wb="w"),
            units=dict(logs.UNITS, time="s", map="psi_abs", wb="AFR"),
            lag=100,
            gap=200,
        )
        j, before, after = record_log(p, 0, data, **opts)
        q = Project(self.path)
        self.assertEqual(q.get(j + 1), dict(before, log=j))
        self.assertEqual(q.get(j + 2), dict(after, log=j, comparison=j + 1))
        self.assertEqual(q.get(j)["rows"], logs.parse(data, **opts)["rows"])

    def test_lost_ack_and_explicit_new_group(self):
        p = Project(self.path)
        first = self.pair(p)
        self.assertEqual(self.pair(Project(self.path)), first)
        self.assertEqual(len(Project(self.path).history), 3)
        self.assertEqual(take_pair(p, 0, pack(tune(stock())), xdf(), True, allow_repeat=True), 3)
        j = self.log(p)[0]
        self.assertEqual(self.log(Project(self.path))[0], j)
        self.assertEqual(len(Project(self.path).history), j + 3)
        self.assertEqual(record_log(p, 0, self.raw, True, allow_repeat=True)[0], j + 3)
        # Same data, different revision is a different analysis.
        prev = len(p.history)
        analyze(p, first, j)
        self.assertEqual(len(p.history), prev + 2)
        analyze(p, first, j)
        self.assertEqual(len(p.history), prev + 2)
        analyze(p, first, j, allow_repeat=True)
        self.assertEqual(len(p.history), prev + 4)

    def test_missing_objects_during_session(self):
        for label in ["definition", "log source", "prior record", "comparison"]:
            p = Project(self.root / label)
            self.pair(p)
            j = self.log(p)[0]
            key = {
                "definition": sha(xdf()),
                "log source": sha(self.raw),
                "prior record": p.history[1]["object"],
                "comparison": p.history[j + 1]["object"],
            }[label]
            path = p.root / "objects" / key
            path.unlink()
            old = p.index.read_bytes()
            for fn in [
                lambda: self.log(p),
                lambda: self.pair(p),
                lambda: p.save("build", stock(), 0),
            ]:
                with self.assertRaises(ValueError):
                    fn()
                self.assertFalse(path.exists())
                self.assertEqual(p.index.read_bytes(), old)

    def test_distinct_retries(self):
        p = Project(self.path)
        j = self.log(p)[0]
        self.assertEqual(record_log(p, 0, self.raw, True, lag=50)[0], j + 3)
        self.assertEqual(record_log(p, 0, self.raw, False, lag=50)[0], j + 6)
        self.assertEqual(record_log(p, 0, self.raw + b"\n", False, lag=50)[0], j + 9)
        self.unchanged(p, p.history)
