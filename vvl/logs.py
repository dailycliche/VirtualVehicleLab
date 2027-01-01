# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from .model import *
import io, csv, statistics

MAP = {
    "time": "Time",
    "rpm": "Engine",
    "map": "Pressure",
    "wb": "Wideband",
    "iat": "IAT",
    "trim": "Trim",
}
UNITS = {"time": "ms", "map": "kPa", "wb": "lambda", "iat": "C", "rpm": "rpm", "trim": "%"}


def synthetic(d):
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(MAP.values())
    prior = [None, None]
    for i in range(242):
        r = 800 + (i % 40) * 120
        p = 30 + 12 * (i // 40)
        value = point(d, r, p)["wideband"] + 0.024 + 0.002 * math.sin(i)
        prior.append(round(value, 6))
        wb = prior.pop(0)
        if 85 <= i <= 91:
            continue
        w.writerow([i * 50, r, p, wb if i % 3 else None, 25, 0])
    return f.getvalue().encode()


def parse(data, mapping=MAP, units=UNITS, lag=100, gap=150, stoich=14.7):
    check(
        0 < len(data) <= 12_000_000 and 0 <= lag <= 5000 and 0 < gap <= 2000 and 8 <= stoich <= 20,
        "input or timing bounds",
    )
    check(
        set(mapping) <= set(MAP)
        and {"time", "rpm", "map", "wb"} <= set(mapping)
        and len(set(mapping.values())) == len(mapping),
        "mapping",
    )
    for k, u in UNITS.items():
        check(
            units[k]
            in {
                "time": ["ms", "s"],
                "map": ["kPa", "psi_abs"],
                "iat": ["C", "F"],
                "wb": ["lambda", "AFR"],
            }.get(k, [u]),
            "unsupported unit " + k,
        )
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    names = reader.fieldnames or []
    check(
        len(set(names)) == len(names)
        and all(mapping[k] in names for k in ["time", "rpm", "map", "wb"]),
        "Required time, rpm, absolute MAP and wideband columns",
    )

    def convert(k, v):
        if v is None or not v.strip():
            return None
        x = float(v)
        check(math.isfinite(x), "nonfinite")
        u = units[k]
        return {"s": x * 1000, "F": (x - 32) / 1.8, "psi_abs": x * 6.894757, "AFR": x / stoich}.get(
            u, x
        )

    channels = {k: [] for k in mapping}
    last = -1
    gaps = []
    for i, row in enumerate(reader):
        check(i < 100000 and None not in row, "row limit or malformed")
        values = {k: convert(k, row.get(v)) for k, v in mapping.items()}
        check(values["time"] is not None and math.isfinite(values["time"]), "invalid timestamp")
        t = round(values["time"])
        check(t > last, "timestamps must increase in ms")
        if last >= 0 and t - last > gap:
            gaps.append([last, t])
        last = t
        for k, x in values.items():
            if x is not None:
                channels[k].append((t, x))

    def aligned(k, t):
        a = channels.get(k, [])
        j = bisect_right(a, (t, math.inf))
        if not j:
            return None
        left, x = a[j - 1]
        if left == t:
            return x
        if j == len(a) or a[j][0] - left > gap:
            return None
        return mix(x, a[j][1], (t - left) / (a[j][0] - left))

    rows = []
    skipped = 0
    # All channel times and gap endpoints are sorted by the import loop.
    # Only the most recent endpoint <= t can separate at from t.
    passed = 0
    for t, y in channels["wb"]:
        while passed < len(gaps) and gaps[passed][1] <= t:
            passed += 1
        at = t - lag
        r, p, temp, trim = [aligned(k, at) for k in ("rpm", "map", "iat", "trim")]
        if r is None or p is None or (passed and at < gaps[passed - 1][1]):
            skipped += 1
            continue
        check(
            300 <= r <= 7000
            and 10 <= p <= 105
            and 0.4 <= y <= 2
            and (temp is None or -50 <= temp <= 100)
            and (trim is None or -50 <= trim <= 50),
            "channel out of range",
        )
        rows.append(
            dict(ms=at, rpm=r, kPa=p, iat=temp, trim=trim, wb=y, holdout=(len(rows) % 5 == 4))
        )
    check(rows, "no aligned operating points")
    return dict(
        schema="csv/1",
        source=sha(data),
        mapping=dict(mapping),
        units=dict(units),
        lag_ms=lag,
        gap_ms=gap,
        stoich=stoich,
        gaps=gaps,
        skipped=skipped,
        rows=rows,
    )


def stats(a):
    return dict(
        n=len(a),
        mean=statistics.fmean(a) if a else None,
        se=statistics.stdev(a) / math.sqrt(len(a)) if len(a) > 1 else None,
        rmse=math.sqrt(statistics.fmean(x * x for x in a)) if a else None,
    )


def compare(d, log, bias=0):
    return _score(d, log, bias)


def _score(d, log, bias, *, fresh=None):
    # Only the current verification pass can supply these predictions.
    if fresh is not None:
        check(len(fresh) == len(log["rows"]), "Prediction length")
    validate(d)
    grid = {f"{r}/{p}": [] for p in LOAD for r in RPM}
    fit = []
    test = []
    rows = []
    for pos, row in enumerate(log["rows"]):
        r, p = row["rpm"], row["kPa"]
        if fresh is None:
            temp = row["iat"] if row["iat"] is not None else d["hardware"]["ambient_C"]
            predicted = point(d, r, p, temp, (row["trim"] or 0) / 100)["wideband"]
        else:
            predicted = fresh[pos]["model"]
        residual = row["wb"] - predicted - bias
        key = f"{min(RPM, key=lambda v: abs(r - v))}/{min(LOAD, key=lambda v: abs(p - v))}"
        (test if row["holdout"] else fit).append(residual)
        if not row["holdout"]:
            grid[key].append(residual)
        rows.append(
            dict(ms=row["ms"], model=predicted, residual=residual, held=row["holdout"], cell=key)
        )
    return dict(
        schema="residual/1",
        input=log["source"],
        revision=sha(d),
        bias=bias,
        fit=stats(fit),
        held=stats(test),
        grid={k: stats(v) for k, v in grid.items()},
        samples=rows,
        missing={k: sum(r[k] is None for r in log["rows"]) for k in ("iat", "trim")},
        assumptions="IAT defaults to ambient, trim to zero. Replay forces RPM, MAP, available IAT and trim only. Bias is a sensor hypothesis.",
    )
