# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from .store import *
from .logs import *
from .bench import *


def record_log(
    project, i, raw, synthetic_source=False, *, allow_repeat=False, repeat_from=None, **kw
):
    log = parse(raw, **kw)
    log["origin"] = "synthetic external-style" if synthetic_source else "user supplied, unverified"
    return _analysis(project, i, log, raw, None, allow_repeat, repeat_from)


def analyze(project, i, j, *, allow_repeat=False, repeat_from=None):
    return _analysis(project, i, project.get(j), None, j, allow_repeat, repeat_from)


def _analysis(project, i, log, raw, existing, allow_repeat, repeat_from):
    d = project.get(i)
    before = compare(d, log)
    after = compare(d, log, before["fit"]["mean"])

    def prepare(first):
        batch = []
        j = existing
        if j is None:
            j = first
            batch.append(("log", log, i, raw))
        comparison = first + len(batch)
        batch.append(("comparison", dict(before, log=j), i, None))
        batch.append(("bias hypothesis", dict(after, log=j, comparison=comparison), i, None))
        return batch

    start = project._group(
        3 if existing is None else 2, prepare, allow_repeat=allow_repeat, repeat_from=repeat_from
    )
    return existing if existing is not None else start, before, after


def matrix(project, ids, s):
    return [(i, *project.simulate(i, s)) for i in ids]


def demo(root):
    root = Path(root)
    # The saved dyno reads fixed run IDs. Appending a second demo would plot the first one.
    check(not (root / "history.json").exists(), "Demo needs a new project. Choose an empty folder.")
    p = Project(root)
    d = stock()
    q = dict(d, cam=SWAP)
    b = p.save("build", q, 0, encode(SWAP))
    t = p.save("tune", tune(q), b)
    results = {}
    for s in SCENARIOS:
        results[s] = []
        for i, j, rows in matrix(p, [0, b, t], s):
            results[s].append(
                dict(
                    revision=i,
                    run=j,
                    trace=sha(rows),
                    peak_kW=max(r["kW"] for r in rows),
                    end=rows[-1],
                )
            )
    folder = p.root / "review" / str(t)
    m = export(folder, p.get(t))
    p.save("proposal", m, t)
    raw = synthetic(p.get(t))
    put(p.root / "synthetic.csv", raw)
    j, before, after = record_log(p, t, raw, True)
    analyze(p, b, j)
    lab = network()
    p.save("network", lab, t)
    p.save("rollback", p.get(b), t)
    summary = dict(
        version=VERSION,
        synthetic=True,
        scenarios=results,
        review=sha(m),
        log=j,
        before=before["held"],
        after=after["held"],
        bias=after["bias"],
    )
    put(root / "reports" / f"{t}.json", json.dumps(summary, indent=2).encode())
    return summary
