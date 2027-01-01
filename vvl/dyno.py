# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

"""Read-only RPM-domain view of the synthetic engine's crank outputs."""

import math
from bisect import bisect_left
from .model import sha, check

MODE = "HP + lb-ft / RPM"
KW_PER_HP = 0.7456998715822702
NM_PER_LBFT = 1.3558179483314004
COLORS = ("#61baff", "#ffac49", "#43f5bc")
MUTED = "#95adbd"
WHITE = "#edf7ff"
BG = "#0c151e"


def imperial(row):
    return row["kW"] / KW_PER_HP, row["torque_Nm"] / NM_PER_LBFT


def saved_series(project, ids=(6, 7, 8)):
    result = []
    for expected, i in enumerate(ids):
        check(0 <= i < len(project.history), "Missing saved run")
        entry = project.history[i]
        check(entry["kind"] == "run" and entry["parent"] == expected, "Unexpected dyno revision")
        record = project.get(i)
        m, rows = record["manifest"], record["rows"]
        check(
            m["schema"] == "run/1"
            and m["scenario"] == "Dyno"
            and m["mode"] == "synthetic"
            and m["OS"] == "LAB1"
            and not m["faults"],
            "Need clean LAB1 dyno runs",
        )
        check(
            m["trace"] == sha(rows) and m["config"] == sha(project.get(expected)),
            "Run digest mismatch",
        )
        check(
            len(rows) == 320
            and all(
                r["ms"] == j * 50
                and r["rpm"] == 1000 + 15.625 * j
                and abs(r["torque_Nm"] * r["rpm"] * math.pi / 30000 - r["kW"]) < 0.000002
                for j, r in enumerate(rows)
            ),
            "Inconsistent stock example grid or units",
        )
        result.append((expected, i, rows))
    return result


class Dyno:
    def __init__(self, canvas):
        self.c = canvas
        self.source = None
        self.active = False
        self.left = 80
        canvas.bind("<Button-1>", self.click)
        canvas.bind("<Left>", lambda e: self.step(-1))
        canvas.bind("<Right>", lambda e: self.step(1))
        canvas.bind("<space>", lambda e: self.freeze())
        for i in range(3):
            canvas.bind(str(i + 1), lambda e, j=i: self.toggle(j))

    def set_data(self, series, names):
        self.source = series
        self.names = names
        self.rpm = [r["rpm"] for r in series[0][2]]
        check(
            len(self.rpm) > 1
            and all(b > a for a, b in zip(self.rpm, self.rpm[1:]))
            and all([r["rpm"] for r in rows] == self.rpm for _, _, rows in series),
            "Dyno RPM grids differ",
        )
        self.data = [[imperial(r) for r in rows] for _, _, rows in series]
        self.hidden = set()
        self.fixed = False
        self.index = min(range(len(self.rpm)), key=lambda i: abs(self.rpm[i] - 4500))

    def text(self, x, y, s, color=WHITE, size=13, anchor="w", mono=False, tag="base"):
        return self.c.create_text(
            x,
            y,
            text=s,
            anchor=anchor,
            fill=color,
            font=("Consolas" if mono else "Segoe UI", -size, "bold"),
            tags=(tag,),
        )

    def x(self, r):
        return self.left + (self.right - self.left) * (r - self.start) / (self.end - self.start)

    def y(self, k, value):
        y, lo, hi = self.scales[k]
        return y + self.plot_h * (hi - value) / (hi - lo)

    def draw(self):
        c = self.c
        w, h = c.winfo_width(), c.winfo_height()
        if w < 250 or h < 200:
            return
        c.delete("all")
        self.right = w - 27
        self.start, self.end = self.rpm[0], math.ceil(self.rpm[-1] / 500) * 500
        self.cards = []
        self.scales = []
        c.create_rectangle(0, 0, w, h, fill=BG, outline="")
        self.text(12, 16, "DYNO   /   CRANK OUTPUT", WHITE, 15)
        self.text(232, 16, "SIM", COLORS[2], 12)
        endband = w - 340
        for x in range(281, endband, 8):
            c.create_polygon(x, 20, x + 4, 10, x + 9, 10, x + 5, 20, fill="#283c49")
        self.text(
            w - 12,
            16,
            "HIGHEST SAMPLED    /    @ RPM"
            + (
                "    /    Δ VS R0"
                if len(self.data) > 1
                and (w - 16) / len(self.data) - 8 >= 325
                and self.source[0][0] == 0
                else ""
            ),
            MUTED,
            12,
            "e",
        )
        cw = (w - 16) / len(self.data)
        for j, values in enumerate(self.data):
            left = 8 + cw * j
            right = left + cw - 8
            self.cards.append((left, right))
            color = COLORS[j] if j not in self.hidden else "#758693"
            c.create_polygon(
                left,
                33,
                right,
                33,
                right,
                100,
                right - 11,
                111,
                left,
                111,
                fill="#182b3a" if j not in self.hidden else "#121e29",
            )
            c.create_polygon(left, 33, left + 6, 33, left + 6, 92, left, 102, fill=color)
            self.text(left + 16, 49, self.names[j].upper(), color, 14)
            c.create_line(
                right - 99, 49, right - 55, 49, fill=color, width=3, dash=(9, 5) if j == 2 else ()
            )
            self.text(right - 14, 49, "OFF" if j in self.hidden else "ON", color, 12, "e", True)
            for k, unit in enumerate(["hp", "lb-ft"]):
                best = max(range(len(values)), key=lambda i: values[i][k])
                self.text(
                    left + 16,
                    73 + 23 * k,
                    f"{values[best][k]:6.2f}",
                    WHITE if j not in self.hidden else MUTED,
                    21,
                    mono=True,
                )
                self.text(left + 99, 74 + 23 * k, unit, color, 14, mono=True)
                self.text(left + 161, 74 + 23 * k, f"@ {self.rpm[best]:,.0f}", MUTED, 15, mono=True)
                if j and right - left >= 325 and self.source[0][0] == 0:
                    delta = values[best][k] - max(p[k] for p in self.data[0])
                    self.text(right - 16, 74 + 23 * k, f"{delta:+.1f}", color, 14, "e", True)
        self.plot_h = (h - 213) / 2
        if self.plot_h < 20:
            return
        for k, unit in enumerate(("HP", "LB-FT")):
            top = 154 + (self.plot_h + 20) * k
            points = [p[k] for a in self.data for p in a]
            tick = next(
                (
                    n
                    for n in [5, 10, 20, 25, 50, 75, 100, 150, 200, 250, 500]
                    if n * 4 >= max(points) - min(points)
                ),
                500,
            )
            lo = math.floor((min(points) - 0.04 * tick) / tick) * tick
            hi = math.ceil((max(points) + 0.04 * tick) / tick) * tick
            self.scales.append((top, lo, hi))
            bottom = top + self.plot_h
            c.create_rectangle(self.left, top, self.right, bottom, fill="#111f2c", outline="")
            self.text(11, (top + bottom) / 2, unit, "#b9cedd", 12)
            for v in range(lo, hi + 1, tick):
                y = self.y(k, v)
                c.create_line(self.left, y, self.right, y, fill="#293d4c")
                self.text(self.left - 7, y, str(v), MUTED, 12, "e", True)
            for rpm in range(int(self.start), int(self.end) + 1, 250):
                x = self.x(rpm)
                c.create_line(x, top, x, bottom, fill="#2a4150" if rpm % 500 == 0 else "#192e3e")
                if k and rpm % 500 == 0:
                    self.text(x, bottom + 14, f"{rpm:,}", MUTED, 13, "center", True)
            for j, values in enumerate(self.data):
                if j in self.hidden:
                    continue
                coords = [(self.x(r), self.y(k, p[k])) for r, p in zip(self.rpm, values)]
                width = 4 if j == 1 else 2
                c.create_line(
                    *coords,
                    fill=COLORS[j],
                    width=width,
                    dash=(9, 5) if j == 2 else (),
                    tags=("curve",),
                )
        self.text(11, h - 25, "RPM", MUTED, 12)
        self.readout()

    def readout(self):
        if not self.active or len(self.scales) != 2:
            return
        c = self.c
        c.delete("probe")
        r = self.rpm[self.index]
        x = self.x(r)
        endband = c.winfo_width() - 340
        for pos in range(
            281, 281 + int((endband - 281) * (r - self.start) / (self.end - self.start)), 8
        ):
            c.create_polygon(
                pos, 20, pos + 4, 10, pos + 9, 10, pos + 5, 20, fill=COLORS[2], tags="probe"
            )
        self.text(12, 132, f"{r:,.1f} RPM", WHITE, 16, mono=True, tag="probe")
        self.text(157, 132, "PINNED" if self.fixed else "LIVE", COLORS[2], 11, tag="probe")
        c.create_line(
            x, 151, x, self.scales[1][0] + self.plot_h, fill="#bcd2df", dash=(3, 3), tags="probe"
        )
        for j, values in enumerate(self.data):
            if j in self.hidden:
                continue
            a, b = values[self.index]
            self.text(
                220 + j * (self.right - 200) / len(self.data),
                132,
                f"{a:.2f} hp  {b:.2f} lb-ft",
                COLORS[j],
                14,
                mono=True,
                tag="probe",
            )
            for k, v in enumerate((a, b)):
                y = self.y(k, v)
                radius = 6 - j
                c.create_oval(
                    x - radius,
                    y - radius,
                    x + radius,
                    y + radius,
                    fill=BG,
                    outline=COLORS[j],
                    width=2,
                    tags="probe",
                )
        if len(self.data) == 3 and not self.hidden.intersection((1, 2)):
            diff = [a - b for a, b in zip(self.data[2][self.index], self.data[1][self.index])]
            self.text(
                self.right,
                c.winfo_height() - 8,
                f"R{self.source[2][0]} − R{self.source[1][0]}     {diff[0]:+.2f} hp    {diff[1]:+.2f} lb-ft",
                COLORS[2],
                13,
                "e",
                True,
                "probe",
            )

    def motion(self, e):
        if not self.active or len(self.scales) != 2:
            return
        self.c.config(cursor="hand2" if 33 <= e.y <= 111 else "crosshair")
        if self.fixed or e.y < 147:
            return
        r = self.start + (self.end - self.start) * (e.x - self.left) / (self.right - self.left)
        i = min(len(self.rpm) - 1, bisect_left(self.rpm, r))
        if i and r - self.rpm[i - 1] < self.rpm[i] - r:
            i -= 1
        self.index = i
        self.readout()

    def click(self, e):
        if not self.active:
            return
        self.c.focus_set()
        if 33 <= e.y <= 111:
            for j, (left, right) in enumerate(self.cards):
                if left <= e.x <= right:
                    self.toggle(j)
        elif e.y >= 147:
            self.motion(e)
            self.freeze()

    def toggle(self, j):
        if not self.active or j >= len(self.data):
            return
        if j in self.hidden:
            self.hidden.remove(j)
        elif len(self.hidden) < len(self.data) - 1:
            self.hidden.add(j)
        self.draw()

    def step(self, n):
        if not self.active:
            return
        self.fixed = True
        self.index = max(0, min(len(self.rpm) - 1, self.index + n))
        self.readout()

    def freeze(self):
        if self.active:
            self.fixed = not self.fixed
            self.readout()
