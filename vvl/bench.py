# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from .model import *
import heapq, re


def panel(raw, pins=()):
    check(sha(raw) in pins, "unreleased record")
    obj = json.loads(raw)
    check(isinstance(obj, dict), "packet must be an object")
    images = obj.get("images")
    check(isinstance(images, list) and all(isinstance(x, str) for x in images), "image list")
    check(len(images) == len(set(images)) >= 2, "duplicate or missing images")
    check(set(obj) == set("images original candidate claims registry findings".split()), "packet")
    check(
        all(isinstance(obj[k], list) for k in ["images", "claims", "findings"])
        and isinstance(obj["registry"], dict),
        "packet types",
    )
    for h in [obj["original"], obj["candidate"], *obj["images"]]:
        check(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h), "digest")
    return obj


class Bus:
    def __init__(self):
        self.reset()

    def reset(self):
        self.queue = []
        self.last = {}
        self.events = []
        self.seq = 0
        self.now = 0

    def send(
        self, key, x, at, producer, consumer, unit, ttl, delay=0, source="script", forced=True
    ):
        check(
            type(at) == type(delay) == type(ttl) == int
            and at >= self.now
            and delay >= 0
            and ttl > 0
            and math.isfinite(x)
            and self.seq < 20000,
            "bus limit",
        )
        check(at + delay <= 3600000, "delivery after maximum bus time")
        s = dict(
            schema="signal/1",
            name=key,
            raw=x,
            unit=unit,
            scale=1,
            offset=0,
            encoding="number",
            producer=producer,
            consumer=consumer,
            ms=at,
            source=source,
            forced=forced,
            ttl=ttl,
            valid_range=None,
        )
        heapq.heappush(self.queue, (at + delay, self.seq, s))
        self.seq += 1

    def step(self, t):
        check(type(t) == int and self.now <= t <= 3600000, "time limit")
        while self.queue and self.queue[0][0] <= t:
            when, i, s = heapq.heappop(self.queue)
            key = (s["consumer"], s["name"])
            state = (
                "late"
                if when - s["ms"] > s["ttl"]
                else "older"
                if self.last.get(key, {}).get("ms", -1) > s["ms"]
                else "valid"
            )
            if state == "valid":
                self.last[key] = s
            self.events.append(dict(s, delivery=when, seq=i, state=state, age=when - s["ms"]))
        self.now = t

    def receive(self, node, key):
        s = self.last.get((node, key))
        if not s:
            return None, "missing"
        return (s["raw"], "valid") if self.now - s["ms"] <= s["ttl"] else (None, "stale")

    def snapshot(self):
        return deepcopy(self.__dict__)

    def restore(self, s):
        self.__dict__ = deepcopy(s)


def replay(events):
    b = Bus()
    for s in sorted(events, key=lambda x: x["seq"]):
        b.send(
            s["name"],
            s["raw"],
            s["ms"],
            s["producer"],
            s["consumer"],
            s["unit"],
            s["ttl"],
            s["delivery"] - s["ms"],
            "playback",
            True,
        )
    b.step(max(s["delivery"] for s in events))
    return b.events


class Gateway:
    def __init__(self, routes):
        self.routes = dict(routes)

    def forward(self, bus, t, source, key):
        check((source, key) in self.routes, "unsupported route")
        check(type(t) is int and t == bus.now, "step bus to forwarding time first")
        value, state = bus.receive(source, key)
        if state != "valid":
            return state
        record = bus.last[source, key]
        target, name, delay = self.routes[source, key]
        # Propagate only the remaining lifetime.
        ttl = record["ttl"] - (t - record["ms"])
        if ttl <= 0:
            return "stale"
        bus.send(
            name,
            value,
            t,
            "gateway",
            target,
            record["unit"],
            ttl,
            delay,
            record["source"],
            record["forced"],
        )
        return "sent"


def network(delay=500):
    check(type(delay) == int and 100 <= delay <= 2000, "lamp delay")
    b = Bus()
    rows = []
    expires = -1
    door = None
    lamp = False
    volts = 12.6
    gear = 1
    gateway = Gateway({("TCM", "rpm"): ("cluster", "tach", 50)})
    switches = {
        100: 1,
        300: 0,
        500: 1,
        700: 0,
        1000: 0,
        1300: 0,
        1600: 0,
        1900: 0,
        2200: 0,
        2500: 0,
        2800: 0,
    }
    for t in range(0, 3601, 50):
        ignition = 200 <= t < 2000
        aux = 900 <= t < 1200
        if t in switches:
            b.send("door", switches[t], t, "switch", "BCM", "bool", 350)
        if t % 100 == 0 and t < 2500:
            b.send(
                "rpm",
                800 + 2 * t,
                t,
                "ECM",
                "TCM",
                "rpm",
                150,
                200 if t == 800 else 0,
                "synthetic ramp",
                True,
            )
        b.step(t)
        rpm, quality = b.receive("TCM", "rpm")
        if t % 100 == 0:
            gateway.forward(b, t, "TCM", "rpm")
        tach, tach_state = b.receive("cluster", "tach")
        if t % 200 == 0:
            if rpm and rpm > 3400:
                gear = 2
            b.send("gear", gear, t, "TCM", "ECM", "index", 250, 50, "synthetic", False)
        observed, _ = b.receive("ECM", "gear")
        current, state = b.receive("BCM", "door")
        if current == 1:
            expires = -1
        elif current == 0 and door == 1:
            expires = t + delay
        command = bool(current or (current == 0 and t < expires))
        door = current
        relay = ignition or 2000 <= t < 2400
        fan = ignition and t >= 600
        trailer = aux and relay
        amps = 0.15 + relay * 4 + aux * 3 + lamp * 1.2 + fan * 5 + trailer * 1.5
        volts = 14.1 if ignition else volts - (amps * 0.05 / 3600 / 55) * 1.2
        rows.append(
            dict(
                ms=t,
                tach=tach,
                tach_state=tach_state,
                fan=fan,
                trailer=trailer,
                door=door,
                state=state,
                command=command,
                lamp=lamp,
                aux=aux,
                relay=relay,
                ignition=ignition,
                amps=round(amps, 3),
                volts=round(volts, 5),
                rpm=rpm,
                rpm_state=quality,
                gear_seen=observed,
            )
        )
        lamp = command and volts > 10
    return dict(rows=rows, events=b.events)
