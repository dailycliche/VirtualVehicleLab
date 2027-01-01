# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

"""Fictional SI plant and independently editable controller."""

import math, json, hashlib
from copy import deepcopy
from bisect import bisect_right
from . import VERSION as VERSION


def encode(x):
    return json.dumps(x, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def sha(x):
    return hashlib.sha256(x if isinstance(x, bytes) else encode(x)).hexdigest()


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def clip(v, a, b):
    return max(a, min(v, b))


def bracket(axis, x):
    i = clip(bisect_right(axis, x) - 1, 0, len(axis) - 2)
    return i, clip((x - axis[i]) / (axis[i + 1] - axis[i]), 0, 1)


def mix(a, b, f):
    return a + (b - a) * f


RPM = [600, 1000, 2000, 3000, 4000, 5000, 6000]
LOAD = [25, 50, 75, 100]
BOX = {
    "4L80E": [2.48, 1.48, 1, 0.75],
    "4L60E": [3.06, 1.63, 1, 0.7],
    "6L80": [4.03, 2.36, 1.53, 1.15, 0.85, 0.67],
    "6L90": [4.03, 2.36, 1.53, 1.15, 0.85, 0.67],
}
FIELDS = {
    "liters": (6, 4, 8),
    "head_flow_factor": (1, 0.7, 1.3),
    "compression": (10, 8, 13),
    "intake_factor": (1, 0.7, 1.3),
    "exhaust_factor": (1, 0.7, 1.3),
    "stoich": (14.7, 9, 16),
    "injector_g_s": (4, 1, 15),
    "axle": (3.73, 2, 6),
    "tire_mm": (780, 500, 1100),
    "stall_rpm": (2100, 1300, 4000),
    "mass_kg": (2150, 1200, 4000),
    "grade_pct": (0, -8, 8),
    "CdA_m2": (1.05, 0.4, 2),
    "rolling": (0.014, 0.005, 0.03),
    "ambient_C": (25, -20, 45),
    "map_bias_kPa": (0, -10, 10),
    "maf_bias_pct": (0, -20, 20),
    "inertia_kgm2": (0.32, 0.1, 1),
}
CAM = {
    "int_deg": (196, 170, 260),
    "ex_deg": (207, 175, 270),
    "int_in": (0.467, 0.35, 0.7),
    "ex_in": (0.479, 0.35, 0.7),
    "LSA_deg": (116, 104, 124),
    "ICL_deg": (112, 98, 125),
}
SWAP = dict(zip(CAM, [224, 230, 0.580, 0.590, 112, 108]))


def defaults(fields):
    return {k: v[0] for k, v in fields.items()}


def table(unit, scale, lo, hi, values, axis="kPa"):
    return dict(
        unit=unit,
        scale=scale,
        min=lo,
        max=hi,
        axis=axis,
        x=list(RPM if axis == "rpm" else LOAD),
        y=list(LOAD) if axis == "rpm" else [],
        raw=[round(v / scale) for v in values],
    )


def stock():
    return dict(
        schema="vvl/1",
        vehicle="Fictional LQ9-style • 317 • V8",
        box="4L80E",
        hardware=defaults(FIELDS),
        cam=defaults(CAM),
        reference="0.050 in tappet",
        events={},
        tables=dict(
            VE=table(
                "%",
                0.1,
                30,
                125,
                [v + j * 3 for j in range(4) for v in [62, 67, 75, 81, 85, 82, 73]],
                "rpm",
            ),
            MAF=table("factor", 0.001, 0.7, 1.3, [1] * 4),
            idle=table("rpm", 1, 550, 1150, [670] * 4),
            fuel=table("lambda", 0.001, 0.75, 1.2, [1, 1, 0.96, 0.88]),
            spark=table("deg", 0.1, 0, 45, [24, 25, 23, 19]),
            torque=table("Nm", 1, 120, 850, [500, 520, 550, 560]),
            shift=table("rpm", 1, 1600, 6100, [1800, 2400, 3700, 5200]),
            injector=table("g/s", 0.001, 1, 15, [4] * 4),
        ),
    )


def events(c):
    i, e, _, _, lsa, icl = [c[k] for k in CAM]
    ec = 2 * lsa - icl
    return dict(
        IVO_BTDC=i / 2 - icl,
        IVC_ABDC=i / 2 + icl - 180,
        EVO_BBDC=e / 2 + ec - 180,
        EVC_ATDC=e / 2 - ec,
    )


def validate(d):
    ref = stock()
    check(
        d.keys() == ref.keys()
        and all(d[k] == ref[k] for k in ("schema", "vehicle", "reference"))
        and d["box"] in BOX,
        "Unsupported profile, duration reference or feature",
    )
    for name, bounds in [("hardware", FIELDS), ("cam", CAM)]:
        check(d[name].keys() == bounds.keys(), name + " schema")
        for k, (_, lo, hi) in bounds.items():
            x = d[name][k]
            check(type(x) in (int, float) and lo <= x <= hi, f"{k} outside {lo} to {hi}")
    check(isinstance(d["events"], dict), "events schema")
    for k, v in d["events"].items():
        check(
            k in events(d["cam"]) and abs(events(d["cam"])[k] - v) <= 1,
            "Asymmetric or inconsistent valve events",
        )
    check(d["tables"].keys() == ref["tables"].keys(), "table set")
    for k, t in d["tables"].items():
        base = ref["tables"][k]
        check(dict(t, raw=base["raw"]) == base and len(t["raw"]) == len(base["raw"]), k + " layout")
        for x in t["raw"]:
            check(type(x) == int and t["min"] <= x * t["scale"] <= t["max"], k + " bounds")
    return d


def lookup(t, p, r):
    a = t["raw"]
    j, g = bracket(LOAD, p)
    if not t["y"]:
        return mix(a[j], a[j + 1], g) * t["scale"]
    i, f = bracket(RPM, r)
    n = j * len(RPM) + i

    def row(k):
        return mix(a[k], a[k + 1], f)

    return mix(row(n), row(n + len(RPM)), g) * t["scale"]


def edit(d, name, i, x):
    q = deepcopy(d)
    t = q["tables"][name]
    check(0 <= i < len(t["raw"]) and t["min"] <= x <= t["max"], "cell range")
    t["raw"][i] = round(x / t["scale"])
    return validate(q)


BASE = stock()["tables"]["VE"]


def filling(d, r, p):
    h, c = d["hardware"], d["cam"]
    ev = events(c)
    base = events(defaults(CAM))
    overlap = ev["IVO_BTDC"] + ev["EVC_ATDC"] - base["IVO_BTDC"] - base["EVC_ATDC"]
    high = clip((r - 1000) / 4500, 0, 1)
    lift = (c["int_in"] / 0.467 + c["ex_in"] / 0.479) / 2 - 1
    reversion = overlap * 0.003 * (1 - high) ** 2 * (1.25 - 0.006 * p)
    closing = (ev["IVC_ABDC"] - base["IVC_ABDC"]) * 0.002 * (1 - high)
    gain = high * (0.36 * lift + 0.001 * (c["int_deg"] - 196))
    flow = (h["head_flow_factor"] * h["intake_factor"] * h["exhaust_factor"]) ** 0.55
    return clip(lookup(BASE, p, r) * flow * (1 + gain - reversion - closing), 25, 130)


def tune(d):
    q = deepcopy(d)
    q["tables"]["VE"]["raw"] = [
        round(10 * clip(filling(d, r, p), 30, 125)) for p in LOAD for r in RPM
    ]
    q["tables"]["idle"]["raw"] = [800] * 4
    return validate(q)


SCENARIOS = {
    "Idle": 12,
    "Dyno": 16,
    "Load": 12,
    "Acceleration": 22,
    "Cold start": 18,
    "Hot restart": 8,
    "Cruise": 15,
    "Decel": 10,
}


def shaft(v, h):
    return v * 60 * h["axle"] / (math.pi * h["tire_mm"] / 1000)


def road(v, h):
    return (
        h["mass_kg"] * 9.81 * (h["rolling"] + h["grade_pct"] / 100)
        + 0.5 * 1.2 * h["CdA_m2"] * v * v
    )


def charge(d, r, p, temp):
    # A four-stroke cylinder draws air once every two revolutions. Mass is in mg per cylinder.
    density = p * 1000 / (287 * (273.15 + temp))
    potential = density * d["hardware"]["liters"] * 1000 / 8
    return potential * filling(d, r, p) / 100, potential


def ecu(d, r, p, maf, potential, trim):
    h = d["hardware"]
    sensed = clip(p + h["map_bias_kPa"], 10, 110)
    t = {k: lookup(v, sensed, r) for k, v in d["tables"].items()}
    air = 0.75 * potential * sensed / p * t["VE"] / 100 + 0.25 * maf * t["MAF"] * 120000 / (8 * r)
    t["pulse_ms"] = min(102000 / r, air * (1 + trim) / (h["stoich"] * t["fuel"] * t["injector"]))
    return t


def point(d, r, p, temp=25, trim=0, cut=1):
    h = d["hardware"]
    air, cap = charge(d, r, p, temp)
    maf = air * 8 * r / 120000 * (1 + h["maf_bias_pct"] / 100)
    t = ecu(d, r, p, maf, cap, trim)
    lam = air / (h["stoich"] * h["injector_g_s"] * t["pulse_ms"])
    efficiency = clip(
        1 - 0.001 * (t["spark"] - (29 - 0.09 * p)) ** 2 - 1.7 * (lam - 0.9) ** 2, 0.3, 1
    )
    gross = (
        air
        * (0.81 - 0.0022 * max(0, p - 30) - 0.000016 * max(0, r - 3000))
        * efficiency
        * (h["compression"] / 10) ** 0.35
    )
    tq = min(t["torque"], gross) * cut - (22 + 0.005 * r + 0.19 * (100 - p))
    return dict(
        rpm=r,
        map_kPa=p,
        maf_g_s=maf,
        air_mg=air,
        target=t["fuel"],
        wideband=lam,
        trim_pct=trim * 100,
        spark=t["spark"],
        torque_Nm=tq,
        kW=tq * r * math.pi / 30000,
        idle_cmd=t["idle"],
        shift_cmd=t["shift"],
        pulse_ms=t["pulse_ms"],
        iat_C=temp,
        VE=filling(d, r, p),
    )


def run(d, scenario, dt=50, traffic=None):
    from .bench import Bus

    bus = Bus()
    validate(d)
    check(scenario in SCENARIOS and dt in (25, 50, 100), "scenario / step")
    h = d["hardware"]
    ratios = BOX[d["box"]]
    out = []
    duration = SCENARIOS[scenario] * 1000
    v = {"Cruise": 23, "Decel": 26}.get(scenario, 0)
    drive = scenario in ("Acceleration", "Cruise", "Decel")
    start = scenario in ("Cold start", "Hot restart")
    gear = len(ratios) if v else 1
    requested = gear
    remaining = 0
    pressure = 0
    cut = False
    engaged = 0
    r = 250 if start else 700
    p = 32
    trim = 0
    integral = 0
    temp = h["ambient_C"]
    coolant = temp if scenario == "Cold start" else 92
    oil = 75
    step = dt / 1000
    for ms in range(0, duration, dt):
        frac = ms / duration
        speed = shaft(v, h)
        turbine = speed * ratios[gear - 1]
        pedal = 0
        throttle = 0
        locked = False
        if scenario == "Dyno":
            r = 1000 + 5000 * frac
            p = 98
            pedal = 100
            throttle = 100
        elif scenario == "Load":
            r = 2400
            p = 25 + 75 * frac
            pedal = 100 * frac
            throttle = pedal
        elif drive:
            pedal = (
                96
                if scenario == "Acceleration"
                else (clip(24 + 40 * (23 - v), 0, 70) if scenario == "Cruise" else 0)
            )
            bus.step(ms)
            torque_request, quality = bus.receive("ECM", "reduce")
            cut = bool(torque_request)
            throttle = pedal * (0.72 if cut else 1)
            locked = gear >= 3 and pedal < 55 and turbine > 1100 and not remaining
            r = max(680, turbine if locked else math.hypot(turbine, h["stall_rpm"] * pedal / 100))
        else:
            cmd = lookup(d["tables"]["idle"], p, r)
            err = cmd - r
            integral = clip(integral + err * step * 0.04, -12, 20)
            throttle = clip(5 + 0.012 * err + integral * 0.3, 0, 20)
        a = point(d, r, p, temp, trim, 0.58 if cut else 1)
        if drive:
            bus.send("rpm", r, ms, "ECM", "TCM", "rpm", 150, 25, "synthetic", False)
            bus.send("torque", a["torque_Nm"], ms, "ECM", "TCM", "Nm", 150, 25, "synthetic", False)
        rpm_seen, _ = bus.receive("TCM", "rpm")
        tq_seen, _ = bus.receive("TCM", "torque")
        slip = max(0, r - turbine) if drive else None
        mult = 1 + 0.78 * slip / r if drive else 1
        force = (
            a["torque_Nm"] * mult * ratios[gear - 1] * h["axle"] * 0.89 / (h["tire_mm"] / 2000)
            if drive
            else 0
        )
        acc = (
            (min(force, 0.78 * h["mass_kg"] * 9.81) - road(v, h))
            / (
                h["mass_kg"]
                + h["inertia_kgm2"] * (ratios[gear - 1] * h["axle"] * 2000 / h["tire_mm"]) ** 2
            )
            if drive
            else None
        )
        if (
            drive
            and not remaining
            and ms % 100 == 0
            and rpm_seen is not None
            and bus.last["TCM", "rpm"]["ms"] >= engaged
        ):
            if rpm_seen > a["shift_cmd"] and gear < len(ratios) and turbine > r * 0.6:
                requested = gear + 1
            elif gear > 1 and rpm_seen < 1100 and pedal > 30:
                requested = gear - 1
            if requested != gear:
                remaining = 1
                pressure = 0
        if drive and ms % 100 == 0:
            bus.send(
                "reduce",
                int(bool(remaining)),
                ms,
                "TCM",
                "ECM",
                "bool",
                150,
                25,
                "synthetic",
                False,
            )
        wheel_kw = force * v / 1000 if drive else None
        loss_kw = max(0, a["torque_Nm"] * (r - mult * turbine) * math.pi / 30000) if drive else None
        a.update(
            clutch_fill=pressure if drive else None,
            reduce=cut if drive else None,
            torque_seen=tq_seen,
            converter_heat=loss_kw,
            wheel_kW=wheel_kw,
        )
        a.update(
            ms=ms,
            pedal_pct=pedal,
            throttle_pct=throttle,
            coolant_C=coolant,
            gear=gear if drive else None,
            gear_cmd=requested if drive else None,
            output_rpm=speed if drive else None,
            input_rpm=turbine if drive else None,
            slip_rpm=slip,
            lock=locked if drive else None,
            ATF_C=oil if drive else None,
            km_h=v * 3.6 if drive else None,
            accel=acc,
        )
        out.append({k: round(x, 6) if isinstance(x, float) else x for k, x in a.items()})
        if p < 65:
            trim = clip(trim + step * 0.75 * (a["wideband"] / a["target"] - 1), -0.2, 0.2)
        if drive:
            v = max(0, v + acc * step)
            p += min(1, step / 0.18) * (15 + throttle * 0.86 - p)
            oil += step * (loss_kw / 85 - (oil - 75) * 0.01)
            if remaining:
                fill_time = 0.28 + 0.00012 * abs(tq_seen or 0) + 0.001 * max(0, 75 - oil)
                pressure = min(1, pressure + step / fill_time)
                if pressure >= 1:
                    gear = requested
                    engaged = ms + dt + 300  # inhibit shift decisions during manifold recovery
                    remaining = 0
        elif scenario not in ("Load", "Dyno"):
            p += min(1, step / 0.2) * (18 + throttle * 2.6 - p)
            load = 58 + 0.095 * (r - 670) + 0.18 * (92 - coolant)
            r = clip(
                r + step * (a["torque_Nm"] - load) * 30 / math.pi / (h["inertia_kgm2"] + 0.55),
                400,
                1800,
            )
        coolant += (94 - coolant) * step / 160
    if traffic is not None:
        traffic.extend(bus.events)
    return out
