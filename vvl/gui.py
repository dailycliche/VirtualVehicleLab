# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from .workflow import *
from .dyno import Dyno, MODE, saved_series

BG = "#101921"
PANEL = "#192833"
FG = "#e5eef3"
DIM = "#9eb5c5"
MINT = "#58e2be"
GOLD = "#ffb76b"
BLUE = "#73baff"


def label(parent, text, **kw):
    w = tk.Label(
        parent,
        text=text,
        bg=BG,
        fg=kw.pop("fg", FG),
        font=("Segoe UI", kw.pop("size", 10), kw.pop("weight", "normal")),
        **kw,
    )
    w.pack(side="left", padx=6, pady=4)
    return w


def bar(parent, side="top"):
    f = tk.Frame(parent, bg=BG)
    f.pack(side=side, fill="x", pady=3)
    return f


def button(f, title, fn, accent=False):
    w = tk.Button(
        f,
        text=title,
        command=fn,
        bg=MINT if accent else "#294050",
        fg=BG if accent else FG,
        relief="flat",
        font=("Segoe UI", 10, "bold"),
        padx=12,
        pady=5,
        cursor="hand2",
    )
    w.pack(side="left", padx=4)
    return w


def combo(f, values, width=16, fn=None):
    w = ttk.Combobox(
        f, values=values, width=width, state="readonly", font=("Segoe UI", -13, "bold")
    )
    w.current(0)
    w.pack(side="left", padx=5)
    if fn:
        w.bind("<<ComboboxSelected>>", lambda e: fn())
    return w


def area(p, height=12):
    w = ScrolledText(
        p,
        bg=PANEL,
        fg=FG,
        font=("Consolas", 10),
        relief="flat",
        padx=12,
        pady=10,
        height=height,
        insertbackground=MINT,
    )
    w.pack(fill="both", expand=True, pady=5)
    return w


def show(w, s):
    w.configure(state="normal")
    w.delete("1.0", "end")
    w.insert("end", s)
    w.configure(state="disabled")


def entry(p, w=9):
    return tk.Entry(
        p, width=w, bg=PANEL, fg=FG, insertbackground=MINT, relief="flat", font=("Consolas", 11)
    )


def setval(w, x):
    w.delete(0, "end")
    w.insert(0, str(x))


class App:
    def __init__(self, root, path):
        self.root = root
        self.p = Project(path)
        root.title("Virtual Vehicle Lab   /   Offline workbench")
        root.geometry("1200x830")
        root.minsize(950, 650)
        root.configure(bg=BG)
        root.report_callback_exception = lambda t, v, b: messagebox.showerror(
            "Action stopped", str(v)
        )
        st = ttk.Style()
        st.theme_use("default")
        st.configure(
            "TCombobox",
            borderwidth=0,
            padding=6,
            arrowsize=16,
            arrowcolor=MINT,
            background="#233949",
        )
        st.map(
            "TCombobox",
            fieldbackground=[("readonly", "#172b39")],
            foreground=[("readonly", FG)],
            selectbackground=[("readonly", "#172b39")],
            selectforeground=[("readonly", FG)],
        )
        root.option_add("*TCombobox*Listbox.background", PANEL)
        root.option_add("*TCombobox*Listbox.foreground", FG)
        root.option_add("*TCombobox*Listbox.selectBackground", "#285567")
        st.layout(
            "TNotebook.Tab",
            [
                (
                    "Notebook.padding",
                    {"sticky": "nswe", "children": [("Notebook.label", {"sticky": "nswe"})]},
                )
            ],
        )
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure(
            "TNotebook.Tab",
            background=BG,
            foreground=DIM,
            padding=(15, 9),
            font=("Segoe UI", 10, "bold"),
        )
        st.map(
            "TNotebook.Tab",
            background=[("selected", "#1b3544"), ("active", "#1a2b38")],
            foreground=[("selected", MINT), ("active", FG)],
        )
        st.configure(
            "Treeview",
            background=PANEL,
            fieldbackground=PANEL,
            foreground=FG,
            rowheight=25,
            borderwidth=0,
        )
        top = bar(root)
        badge = tk.Canvas(top, width=130, height=42, highlightthickness=0, bg=BG)
        badge.pack(side="left", padx=(16, 2))
        for j, col in enumerate(("#207467", "#30bba2", MINT)):
            x = 2 + 11 * j
            badge.create_polygon(x, 34, x + 11, 8, x + 19, 8, x + 8, 34, fill=col)
        badge.create_text(81, 20, text="VVL", fill=FG, font=("Segoe UI", -29, "bold italic"))
        label(top, "VIRTUAL VEHICLE LAB", weight="bold", fg=DIM)
        button(top, "Open / new", self.open)
        self.rev = combo(top, ["0"], 20, self.choose)
        button(top, "Undo", self.undo)
        button(top, "Save copy", self.rollback)
        self.status = label(bar(root, "bottom"), "", fg=MINT)
        self.book = ttk.Notebook(root)
        self.book.pack(fill="both", expand=True, padx=16, pady=8)
        tabs = []
        for name in [
            "Compare",
            "Build & cam",
            "Calibration",
            "Logs",
            "Network & BCM",
            "Evidence",
            "History",
        ]:
            tab = tk.Frame(self.book, bg=BG, padx=6, pady=8)
            self.book.add(tab, text=name)
            tabs.append(tab)
        main, build, cal, logs, net, evidence, hist = tabs
        f = bar(main)
        self.sc = combo(f, ["Dyno"] + [s for s in SCENARIOS if s != "Dyno"])
        self.metric = combo(
            f,
            [
                MODE,
                "wideband",
                "target",
                "rpm",
                "map_kPa",
                "VE",
                "trim_pct",
                "kW",
                "torque_Nm",
                "air_mg",
                "maf_g_s",
                "spark",
                "km_h",
                "gear",
                "slip_rpm",
                "ATF_C",
                "accel",
                "wheel_kW",
                "clutch_fill",
                "converter_heat",
                "reduce",
            ],
            18,
            self.plot,
        )
        button(f, "Run comparison", self.simulate, True)
        button(f, "New cam test", self.example)
        self.restore_button = button(f, "Saved dyno", self.restore)
        self.sc.bind("<<ComboboxSelected>>", self.scenario_changed)
        self.legend = label(bar(main), "")
        self.gauges = label(bar(main), "", size=15, weight="bold", fg=MINT)
        self.chart = tk.Canvas(main, bg=PANEL, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.dyno = Dyno(self.chart)
        self.chart.bind("<Configure>", lambda e: self.plot())
        self.chart.bind("<Motion>", self.cursor)
        self.hint = label(bar(main), "", fg=DIM)
        f = bar(build)
        label(f, "LQ9-style  •  317 heads    /    gearbox")
        self.box = combo(f, list(BOX), 10)
        button(f, "Load cam example", self.swap)
        button(f, "Save build", self.build, True)
        label(
            bar(build),
            "Durations at 0.050 in tappet lift   /   crank degrees   /   valve lift in inches   /   naturally aspirated",
            fg=DIM,
        )
        grid = bar(build)
        self.fields = {}
        for i, (k, (_, lo, hi)) in enumerate({**CAM, **FIELDS}.items()):
            row = i % 9
            col = i // 9 * 3
            tk.Label(grid, text=k, bg=BG, fg=MINT if k in CAM else FG, font=("Segoe UI", 10)).grid(
                row=row, column=col, sticky="w", pady=6, padx=7
            )
            w = entry(grid, 7)
            w.grid(row=row, column=col + 1)
            self.fields[k] = w
            tk.Label(grid, text=f"{lo}–{hi}", bg=BG, fg=DIM).grid(row=row, column=col + 2, padx=7)
        self.events = label(bar(build), "", fg=GOLD)
        label(
            bar(build),
            "Cam events are calculated for symmetric lobes. Save the build before comparing. Head and tract factors are relative to stock.",
            fg=DIM,
        )
        f = bar(cal)
        self.table = combo(f, list(stock()["tables"]), 12, self.populate)
        self.value = entry(f)
        self.value.pack(side="left", padx=4)
        button(f, "Save cell", self.cell, True)
        button(f, "Fit VE + idle", self.fit)
        button(f, "Review diff", self.review)
        button(f, "Approve LAB1 BIN", self.approve)
        button(f, "Import pair", self.pair)
        self.bounds = label(bar(cal), "")
        cols = ["Index", "RPM", "MAP kPa", "Raw", "Physical", "Stock", "Delta"]
        panel = bar(cal)
        self.tree = ttk.Treeview(panel, columns=cols, show="headings", height=8)
        for col in cols:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=90, anchor="center")
        scroll = ttk.Scrollbar(panel, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="x", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.pick)
        self.diff = area(cal, 6)
        f = bar(logs)
        button(f, "Synthetic log", self.generate, True)
        button(f, "Import CSV", self.csv)
        self.loglist = combo(f, ["None"], 10)
        button(f, "Replay on revision", self.replay)
        label(
            bar(logs),
            "CSV mapping and units  •  edit JSON below before importing. Missing IAT uses ambient and missing trim uses zero.",
            fg=DIM,
        )
        self.opts = tk.Text(
            logs,
            height=4,
            bg=PANEL,
            fg=FG,
            insertbackground=MINT,
            font=("Consolas", 10),
            wrap="word",
        )
        self.opts.pack(fill="x")
        self.opts.insert(
            "end", json.dumps(dict(mapping=MAP, units=UNITS, lag=100, gap=150, stoich=14.7))
        )
        self.heat = tk.Canvas(logs, height=203, bg=PANEL, highlightthickness=0)
        self.heat.pack(fill="x", pady=6)
        self.summary = area(logs, 6)
        f = bar(net)
        label(f, "Courtesy delay  /  ms")
        self.delay = entry(f)
        setval(self.delay, 500)
        self.delay.pack(side="left")
        button(f, "Run scripted network", self.net, True)
        self.body = area(net)
        f = bar(evidence)
        button(f, "Coverage", self.cover)
        self.info = area(evidence)
        f = bar(hist)
        button(f, "Refresh history", self.history)
        self.record = entry(f, 6)
        self.record.pack(side="left")
        button(f, "View ID", self.inspect)
        button(f, "Plot run", self.past)
        label(f, "Enter an ID to view its report or plot a saved run.")
        self.timeline = area(hist)
        self.series = []
        self.load(self.ids()[-1])
        self.cover()
        self.history()
        self.book.bind(
            "<<NotebookTabChanged>>",
            lambda e: self.history() if self.book.index("current") == 6 else None,
        )
        self.preview()

    def ids(self):
        return [
            i
            for i, h in enumerate(self.p.history)
            if h["kind"] in ("stock", "tune", "build", "rollback")
        ]

    def open(self):
        path = filedialog.askdirectory()
        if path:
            self.p = Project(path)
            self.load(self.ids()[-1])
            self.preview()
            self.history()
            for w in (self.body, self.summary):
                show(w, "")
            self.heat.delete("all")

    def note(self, msg):
        self.status.config(text=f"   {self.p.root.name}    /    r{self.i}     •     " + msg)

    def load(self, i):
        self.i = i
        self.d = self.p.get(i)
        self.rev.config(values=[f"{j}   {self.p.history[j]['kind']}" for j in self.ids()])
        self.rev.current(self.ids().index(i))
        self.logs()
        self.box.set(self.d["box"])
        for k, x in {**self.d["hardware"], **self.d["cam"]}.items():
            setval(self.fields[k], x)
        self.showevents(self.d["cam"])
        self.populate()
        self.note("Saved revision loaded")
        show(
            self.diff,
            "Select a cell to edit its physical value. Scroll for more rows. Review diff compares the full tune with stock.",
        )
        self.dyno.active = False
        self.dyno.source = None
        self.chart.config(cursor="")
        self.series = []
        self.heat.delete("all")
        show(self.summary, "Select a log to replay against this revision.")
        self.chart.delete("all")
        self.legend.config(text="Run comparison to refresh")
        self.gauges.config(text="")
        self.hint.config(text="Run comparison to plot the selected revision.")

    def choose(self):
        self.load(int(self.rev.get().split()[0]))

    def undo(self):
        if self.i:
            self.load(self.p.history[self.i]["parent"])

    def rollback(self):
        self.load(self.p.save("rollback", self.d, self.i))

    def showevents(self, c):
        self.events.config(text="   ".join(f"{k}  {v:g}°" for k, v in events(c).items()))

    def swap(self):
        for k, v in SWAP.items():
            setval(self.fields[k], v)
        self.showevents(SWAP)
        self.note("Example loaded into form • save build to commit")

    def build(self):
        q = deepcopy(self.d)
        q["box"] = self.box.get()
        for name in ["hardware", "cam"]:
            q[name] = {k: float(self.fields[k].get()) for k in q[name]}
        q["events"] = {}
        self.load(self.p.save("build", q, self.i, encode(q)))

    def fit(self):
        self.load(self.p.save("tune", tune(self.d), self.i))

    def example(self):
        self.load(0)
        self.swap()
        self.build()
        self.fit()
        self.simulate()

    def has_example(self):
        return (
            len(self.p.history) > 8
            and self.p.get(1) == dict(stock(), cam=SWAP)
            and self.p.get(2) == tune(dict(stock(), cam=SWAP))
            and all(
                self.p.history[i]["kind"] == "run"
                and self.p.history[i]["parent"] == i - 6
                and self.p.get(i)["manifest"]["scenario"] == "Dyno"
                for i in (6, 7, 8)
            )
        )

    def restore(self):
        series = saved_series(self.p)
        self.load(2)
        self.series = series
        self.sc.set("Dyno")
        self.metric.set(MODE)
        self.plotted = "Dyno"
        self.plot()
        self.note(
            "Saved runs 6, 7 and 8 show simulated power and torque at the crankshaft."
        )

    def scenario_changed(self, *_):
        if self.sc.get() == "Dyno":
            self.metric.set(MODE)
        elif self.metric.get() == MODE:
            self.metric.set("wideband")
        if not self.series:
            return
        self.series = [(i, None, run(self.p.get(i), self.sc.get())) for i, _, _ in self.series]
        self.plotted = self.sc.get()
        self.plot()
        self.note("Preview only. Run a comparison to save these traces.")

    def preview(self):
        self.restore_button.config(state="normal" if self.has_example() else "disabled")
        if self.has_example():
            return self.restore()
        self.sc.set("Dyno")
        self.metric.set(MODE)
        self.series = [(self.i, None, run(self.d, self.sc.get()))]
        self.plotted = self.sc.get()
        self.plot()

    def simulate(self):
        i = self.i
        while i and self.p.history[i]["kind"] == "tune":
            i = self.p.history[i]["parent"]
        base = self.p.get(i)
        if base["tables"] != stock()["tables"]:
            i = self.p.save("build", dict(base, tables=stock()["tables"]), i)
        self.series = matrix(self.p, list(dict.fromkeys([0, i, self.i])), self.sc.get())
        self.plotted = self.sc.get()
        self.plot()
        self.note("Runs saved to history")
        self.history()

    def instrument_names(self):
        names = []
        for i, _, _ in self.series:
            d = self.p.get(i)
            if d == stock():
                name = "Stock"
            elif d == dict(stock(), cam=SWAP):
                name = "Cam swap"
            elif d == tune(dict(stock(), cam=SWAP)):
                name = "Cam + tune"
            else:
                name = self.p.history[i]["kind"]
            names.append(f"R{i}   /   {name}")
        return names

    def plot(self):
        c = self.chart
        c.delete("all")
        if not self.series:
            return
        if self.metric.get() == MODE and self.plotted != "Dyno":
            self.metric.set("wideband")
            self.note("HP and lb-ft vs RPM require Dyno. Select Dyno in the first menu.")
        self.dyno.active = self.metric.get() == MODE
        if self.dyno.active:
            for widget in (self.legend, self.gauges):
                widget.master.pack_forget()
            self.hint.config(
                text="Click a card to toggle visibility.     /     Click a plot to pin RPM, then use ← and →.     /     Values at the crank."
            )
            if self.dyno.source is not self.series:
                self.dyno.set_data(self.series, self.instrument_names())
            self.dyno.draw()
            return
        c.config(cursor="")
        for widget in (self.legend, self.gauges):
            if not widget.master.winfo_manager():
                widget.master.pack(side="top", fill="x", pady=3, before=c)
        self.hint.config(text="Move across the plot for time samples. Power is at the crank.")
        key = self.metric.get()
        w = c.winfo_width() - 38
        h = c.winfo_height() - 48
        self.legend.config(
            text=self.plotted
            + "    /    "
            + key
            + "     "
            + "       ".join(
                f"{color}   r{i}  {self.p.history[i]['kind']}"
                for (i, _, _), color in zip(self.series, ["Blue", "Orange", "Green"])
            )
        )
        values = [r[key] for _, _, a in self.series for r in a if r[key] is not None]
        if not values:
            self.gauges.config(text="")
            c.create_text(
                300, 80, text="No signal in this scenario. Choose a driving scenario.", fill=FG
            )
            return
        lo = min(values)
        hi = max(values)
        span = max(hi - lo, 0.001)
        lo -= span * 0.1
        hi += span * 0.1
        for j in range(6):
            y = 20 + (h - 20) * j / 5
            x = 80 + (w - 80) * j / 5
            c.create_line(80, y, w, y, fill="#334754")
            c.create_text(68, y, text=f"{mix(hi, lo, j / 5):.4g}", anchor="e", fill=DIM)
            c.create_text(x, h + 22, text=f"{SCENARIOS[self.plotted] * j / 5:g} s", fill=DIM)
        for (_, _, rows), color in zip(self.series, [BLUE, GOLD, MINT]):
            c.create_line(
                *[
                    (80 + (w - 80) * j / (len(rows) - 1), 20 + (h - 20) * (hi - r[key]) / (hi - lo))
                    for j, r in enumerate(rows)
                ],
                width=2,
                fill=color,
            )
        self.cursor()

    def cursor(self, e=None):
        if self.dyno.active:
            return self.dyno.motion(e) if e else None
        if not self.series:
            return
        rows = self.series[-1][2]
        idx = (
            round(clip((e.x - 80) / max(1, self.chart.winfo_width() - 118), 0, 1) * (len(rows) - 1))
            if e
            else -1
        )
        a = rows[idx]
        self.gauges.config(
            text=f"r{self.series[-1][0]}    {a['ms'] / 1000:.2f} s      {a['rpm']:.0f} rpm     {a['map_kPa']:.1f} kPa      λ {a['wideband']:.3f}     {a['torque_Nm']:.1f} Nm     {a['kW']:.1f} kW"
        )

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        k = self.table.get()
        t = self.d["tables"][k]
        self.bounds.config(
            text=f"{t['unit']}    /    {t['min']} to {t['max']}    /    raw × {t['scale']}    /    clamped linear interpolation per axis"
        )
        for j, x in enumerate(t["raw"]):
            y = stock()["tables"][k]["raw"][j]
            self.tree.insert(
                "",
                "end",
                iid=str(j),
                values=(
                    j,
                    RPM[j % 7] if t["y"] else "–",
                    LOAD[j // 7 if t["y"] else j],
                    x,
                    round(x * t["scale"], 4),
                    round(y * t["scale"], 4),
                    round((x - y) * t["scale"], 4),
                ),
            )
        self.tree.selection_set("0")
        self.pick()

    def pick(self, *_):
        if self.tree.selection():
            setval(self.value, self.tree.item(self.tree.selection()[0], "values")[4])

    def cell(self):
        q = edit(self.d, self.table.get(), int(self.tree.selection()[0]), float(self.value.get()))
        self.load(self.p.save("tune", q, self.i))

    def review(self):
        folder = self.p.root / "review" / str(self.i)
        m = export(folder, self.d)
        self.p.save("proposal", m, self.i)
        show(self.diff, (folder / "changes.txt").read_text() + "\nReview digest  " + sha(m))
        self.reviewed = (self.p.root, self.i, sha(m))
        self.note("Review the full diff before approving")

    def pair(self):
        path = filedialog.askopenfilename(title="LAB1 BIN only", filetypes=[("LAB1 BIN", "*.bin")])
        if not path:
            return
        xml = filedialog.askopenfilename(
            title="Matching original LAB1 XDF", filetypes=[("LAB1 XDF", "*.xdf")]
        )
        if not xml:
            return
        b = Path(path).read_bytes()
        edited = b != pack(stock())
        if edited and not messagebox.askyesno(
            "Edited LAB1", "Import as unverified edits for review?"
        ):
            return
        self.load(take_pair(self.p, self.i, b, Path(xml).read_bytes(), edited))
        self.review()

    def approve(self):
        m = proposal(self.d)
        check(
            getattr(self, "reviewed", None) == (self.p.root, self.i, sha(m)),
            "Review this revision first",
        )
        folder = self.p.root / "review" / str(self.i)
        check(json.loads((folder / "review.json").read_bytes()) == m, "review changed")
        if messagebox.askyesno(
            "LAB1 only",
            f"Confirm {len(m['changes'])} synthetic edits?\nThis export is only for the LAB1 example.",
        ):
            export(folder, self.d, sha(m))
            self.p.save("approved synthetic", m, self.i)
            self.note("Verified candidate and restoration in " + str(folder))

    def logs(self):
        self.loglist.config(
            values=[str(i) for i, h in enumerate(self.p.history) if h["kind"] == "log"] or ["None"]
        )
        self.loglist.current(len(self.loglist["values"]) - 1)

    def generate(self):
        self.paint(*record_log(self.p, self.i, synthetic(self.d), True))

    def csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if path:
            self.paint(
                *record_log(
                    self.p,
                    self.i,
                    Path(path).read_bytes(),
                    **json.loads(self.opts.get("1.0", "end")),
                )
            )

    def replay(self):
        check(self.loglist.get() != "None", "Import a log first")
        self.paint(*analyze(self.p, self.i, int(self.loglist.get())))

    def paint(self, j, a, b):
        self.logs()
        self.loglist.set(str(j))
        c = self.heat
        c.delete("all")
        c.create_text(70, 18, text="kPa / rpm", fill=DIM)
        for col, r in enumerate(RPM):
            x = 130 + col * 108
            c.create_text(x + 52, 18, text=r, fill=FG)
            for row, p in enumerate(LOAD):
                y = 34 + row * 41
                if col == 0:
                    c.create_text(70, y + 19, text=p, fill=FG)
                v = a["grid"][f"{r}/{p}"]
                n = v["n"]
                avg = v["mean"]
                color = (
                    "#304451"
                    if not n
                    else "#913f32"
                    if avg > 0.03
                    else "#246456"
                    if avg >= 0
                    else "#295589"
                )
                c.create_rectangle(x, y, x + 104, y + 38, fill=color, width=0)
                c.create_text(x + 52, y + 19, text=f"{avg:+.4f}  ×{n}" if n else "—", fill=FG)
        log = self.p.get(j)

        def fmt(x):
            return f"{x:.6f}" if x is not None else "unavailable"

        show(
            self.summary,
            f"""r{self.i}    /    log {j}    /    {log["origin"]}    /    λ residual = CSV − model    /    mean × fit count
Fit {a["fit"]["n"]}    offset {fmt(a["fit"]["mean"])}    SE {fmt(a["fit"]["se"])}    missing {a["missing"]}
Held {a["held"]["n"]}    RMSE {fmt(a["held"]["rmse"])} → {fmt(b["held"]["rmse"])} with fitted sensor offset
Gaps {len(log["gaps"])}    skipped {log["skipped"]}    grey = uncovered    blue = negative    red > +0.03
Check sensor delay and scale, ambient conditions, hardware, model assumptions and calibration separately.
The constant bias is one hypothesis. No tune changes were applied.""",
        )

    def net(self):
        lab = network(int(self.delay.get()))
        self.p.save("network", lab, self.i)
        lines = [
            "SYNTHETIC    BCM input → command → lamp     /     ECM → TCM → ECM",
            "ms     door   quality   cmd lamp   aux  key relay   amps   volts   rpm   status   gear  tach   fan trailer",
        ]
        for a in lab["rows"]:
            lines.append(
                "{ms:4}   {door!s:6} {state:8}  {command:1}    {lamp:1}     {aux:1}    {ignition:1}   {relay:1}      {amps:4.2f}  {volts:6.3f}  {rpm!s:5} {rpm_state:8} {gear_seen!s:5} {tach!s:6} {fan:1}    {trailer:1}".format(
                    **a
                )
            )
        show(self.body, "\n".join(lines))

    def cover(self):
        show(
            self.info,
            "Reading the results\n\n"
            "Choose the same scenario for each revision. Open History to inspect a saved run.\n"
            "LAB1 is a fictional file format. The lab runs a model on this computer and never connects to a vehicle.",
        )

    def inspect(self):
        i = int(self.record.get())
        check(0 <= i < len(self.p.history), "Unknown ID")
        d = self.p.get(i)
        show(self.timeline, json.dumps(dict(entry=self.p.history[i], record=d), indent=2)[:350000])

    def past(self):
        i = int(self.record.get())
        check(0 <= i < len(self.p.history) and self.p.history[i]["kind"] == "run", "Enter a run ID")
        d = self.p.get(i)
        self.load(self.p.history[i]["parent"])
        self.series = [(self.i, i, d["rows"])]
        self.plotted = d["manifest"]["scenario"]
        self.sc.set(self.plotted)
        self.metric.set(MODE if self.plotted == "Dyno" else "wideband")
        self.book.select(0)
        self.plot()
        self.note(f"Saved run {i}")

    def history(self):
        lines = ["ID    Parent   Type                    Object digest        Detail"]
        for i, h in enumerate(self.p.history):
            d = self.p.get(i)
            detail = d.get("manifest", {}).get("scenario", "") or d.get("origin", "")
            if "cam" in d:
                detail = f"{d['box']}  {d['cam']['int_deg']} / {d['cam']['ex_deg']}   {len(proposal(d)['changes'])} tune edits"
            lines.append(
                f"{i:<5} {str(h['parent']):8} {h['kind']:23} {h['object'][:16]}     {detail}"
            )
        show(self.timeline, "\n".join(lines))


def launch(path, smoke=False):
    root = tk.Tk()
    if smoke:
        root.geometry("1140x780+0+0")
        root.attributes("-alpha", 0.0)
    app = App(root, path)
    if smoke:
        errors = []
        root.report_callback_exception = lambda t, v, b: errors.append(str(v))
        root.update()
        app.example()
        app.review()
        app.generate()
        app.net()
        dimensions = []
        for tab in range(7):
            app.book.select(tab)
            root.update()
            frame = app.book.nametowidget(app.book.select())
            dimensions.append(
                [
                    frame.winfo_reqwidth(),
                    frame.winfo_reqheight(),
                    frame.winfo_width(),
                    frame.winfo_height(),
                ]
            )
        app.book.select(0)
        root.update()
        check(len(app.chart.find_all()) >= 21, "plotted traces")
        app.table.set("spark")
        app.populate()
        setval(app.value, 22)
        app.cell()
        check(app.d["tables"]["spark"]["raw"][0] == 220, "cell")
        app.undo()
        app.replay()
        app.history()
        root.update()
        check(not errors and Project(path).get(app.i) == app.d, "GUI callbacks " + str(errors))
        root.destroy()
        return dict(smoke="pass", revision=app.i, dimensions=dimensions)
    root.mainloop()
