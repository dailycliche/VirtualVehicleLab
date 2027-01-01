# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import argparse
from .workflow import *


def _unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate build property")
    return obj


def main():
    seen = set()

    class Once(argparse.Action):
        def __call__(self, parser, namespace, values, option_string=None):
            if self.dest in seen:
                parser.error(f"duplicate option: {option_string}")
            seen.add(self.dest)
            setattr(namespace, self.dest, values)

    a = argparse.ArgumentParser(prog="vvl", allow_abbrev=False)
    a.add_argument(
        "action",
        nargs="?",
        default="gui",
        choices="gui demo run edit build import-pair import-log compare review approve network history repeat-anchor smoke".split(),
    )
    a.add_argument("--project", action=Once, default="projects/Workshop")
    a.add_argument("--rev", action=Once, type=int, default=0)
    a.add_argument("--scenario", action=Once, default="Idle", choices=SCENARIOS)
    a.add_argument("--file", action=Once, type=Path)
    a.add_argument(
        "--options", action=Once, type=Path, help="JSON mapping, units, lag, gap and stoich"
    )
    a.add_argument("--log", action=Once, type=int)
    a.add_argument("--cell", action=Once, nargs=3, metavar=("TABLE", "INDEX", "VALUE"))
    a.add_argument("--digest", action=Once)
    a.add_argument("--xdf", action=Once, type=Path)
    a.add_argument("--edited", action="count", default=0)
    a.add_argument(
        "--repeat-from",
        action="append",
        help="Use the pre-operation repeat-anchor for this import and retries",
    )
    x = a.parse_args()
    if x.edited > 1:
        a.error("duplicate --edited")
    x.edited = bool(x.edited)
    allowed = {
        "import-log": {"rev", "file", "options"},
        "import-pair": {"rev", "file", "xdf"},
        "edit": {"rev", "cell"},
        "build": {"rev", "file"},
        "run": {"rev", "scenario"},
        "compare": {"rev", "log"},
        "review": {"rev"},
        "approve": {"rev", "digest"},
    }
    unused = seen - {"project"} - allowed.get(x.action, set())
    if unused:
        a.error("unrelated option for " + x.action + ": " + ", ".join(sorted(unused)))
    if x.rev < 0 or (x.log is not None and x.log < 0):
        a.error("a revision or log index cannot be negative")
    if x.action == "edit" and x.cell is None:
        a.error("--cell is required")
    if x.action == "approve" and not x.digest:
        a.error("--digest is required")
    if x.repeat_from is not None:
        if len(x.repeat_from) != 1:
            a.error("provide --repeat-from exactly once")
        x.repeat_from = x.repeat_from[0]
        if not (Path(x.project) / "history.json").is_file():
            a.error("repeat requires an existing project history")
    if x.edited and x.action != "import-pair":
        a.error("--edited is only valid for import-pair")
    if x.repeat_from is not None and x.action not in ("import-log", "import-pair", "compare"):
        a.error("--repeat-from is only valid for an import or comparison")
    if x.action in ("import-pair", "import-log", "build") and x.file is None:
        a.error("--file is required")
    if x.action == "import-pair" and x.xdf is None:
        a.error("--xdf is required")
    if x.action == "compare" and x.log is None:
        a.error("--log is required")
    opts = {}
    if x.options is not None:
        if x.action != "import-log":
            a.error("--options is only valid for import-log")

        def unique_pairs(pairs):
            d = dict(pairs)
            if len(d) != len(pairs):
                a.error("duplicate measurement option")
            return d

        try:
            opts = json.loads(x.options.read_bytes(), object_pairs_hook=unique_pairs)
        except (OSError, ValueError) as exc:
            a.error(f"cannot read measurement settings: {exc}")
        if type(opts) is not dict or set(opts) - {"mapping", "units", "lag", "gap", "stoich"}:
            a.error("expected measurement settings only")
        for key, low, high in [("lag", 0, 5000), ("gap", 0, 2000), ("stoich", 8, 20)]:
            if key in opts:
                v = opts[key]
                if type(v) not in (int, float) or not low <= v <= high or (key == "gap" and v == 0):
                    a.error(f"invalid measurement setting: {key}")
        for key in ("mapping", "units"):
            if key in opts:
                fields = opts[key]
                if not isinstance(fields, dict) or any(
                    not isinstance(v, str) or not v.strip() for v in fields.values()
                ):
                    a.error(f"expected nonempty names in {key}")
        if "mapping" in opts:
            names = opts["mapping"]
            if not {"time", "map", "rpm", "wb"} <= set(names) <= set(MAP) or len(
                set(names.values())
            ) != len(names):
                a.error("invalid measurement mapping")
        if "units" in opts and set(opts["units"]) != set(UNITS):
            a.error("incomplete or unknown measurement units")
    if x.action in ("gui", "smoke"):
        from .gui import launch

        return launch(x.project, x.action == "smoke")
    if x.action == "demo":
        return demo(x.project)
    if x.action == "network":
        return network()
    # Read each input once. Refuse predictable errors before creating a new project.
    fresh = not (Path(x.project) / "history.json").is_file()
    if fresh and (x.rev != 0 or x.action in ("compare", "approve", "repeat-anchor")):
        a.error("operation requires existing project history")
    if x.action in ("import-log", "import-pair", "build"):
        data = x.file.read_bytes()
    if x.action == "import-log" and fresh:
        parse(data, **opts)
    if x.action == "import-pair":
        definition_bytes = x.xdf.read_bytes()
        if fresh:
            import_pair(data, definition_bytes, x.edited)
    if x.action == "build":
        try:
            build = validate(json.loads(data, object_pairs_hook=_unique))
        except (TypeError, KeyError, AttributeError, OverflowError) as exc:
            a.error(f"invalid build: {exc}")
    if x.action == "edit":
        name, cell, value = x.cell
        if name not in stock()["tables"]:
            a.error("unknown table")
        cell, value = int(cell), float(value)
        if fresh:
            edit(stock(), name, cell, value)
    p = Project(x.project)
    i = x.rev
    if i >= len(p.history) or p.history[i]["kind"] not in REVISIONS:
        a.error("choose an existing configuration revision")
    d = p.get_current(i)
    if x.action == "history":
        return p.history
    if x.action == "repeat-anchor":
        return p.repeat_anchor()
    if x.action == "run":
        return p.simulate(i, x.scenario)[0]
    if x.action == "edit":
        return p.save("tune", edit(d, name, cell, value), i)
    if x.action == "import-pair":
        return take_pair(p, i, data, definition_bytes, x.edited, repeat_from=x.repeat_from)
    if x.action == "build":
        return p.save("build", build, i, data)
    if x.action == "import-log":
        if x.repeat_from is not None:
            check("repeat_from" not in opts, "repeat anchor specified twice")
            opts["repeat_from"] = x.repeat_from
        return record_log(p, i, data, **opts)
    if x.action == "compare":
        if x.log >= len(p.history) or p.history[x.log]["kind"] != "log":
            a.error("choose an existing log entry")
        return analyze(p, i, x.log, repeat_from=x.repeat_from)
    path = p.root / "review" / str(i)
    if x.action == "approve":
        check(x.digest and (path / "review.json").exists(), "Review first")
        check(sha(json.loads((path / "review.json").read_bytes())) == x.digest, "wrong review")
        m = export(path, d, x.digest)
        return p.save("approved synthetic", m, i)
    m = export(path, d)
    p.save("proposal", m, i)
    return dict(manifest=m, digest=sha(m))


if __name__ == "__main__":
    try:
        result = main()
    except (ValueError, OSError) as exc:
        raise SystemExit(f"vvl: {exc}") from None
    if result is not None:
        print(json.dumps(result, indent=2))
