# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from pathlib import Path
from .model import *
from .signals import contract
import csv, os, tempfile, re, struct, zlib, xml.etree.ElementTree as ET


from contextlib import contextmanager


@contextmanager
def _publication(root):
    # Keep this file. Deleting it could let two writers lock different files for the same project.
    with (root / "history.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            release = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            release = lambda: fcntl.flock(lock, fcntl.LOCK_UN)
        try:
            acquire()
        except OSError as error:
            raise ValueError(
                "Cannot acquire the project publication lock. Close other writers and reopen the project."
            ) from error
        try:
            yield
        finally:
            release()


def _verified(path, data):
    check(
        path.stat().st_size == len(data) and path.read_bytes() == data,
        "Incomplete or conflicting file: " + str(path),
    )


def _temporary(path, data):
    """Return a closed, flushed and read-back file on the destination volume."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".vvl-", delete=False) as f:
        temp = Path(f.name)
    try:
        with temp.open("wb") as stream:
            check(stream.write(data) == len(data), "Incomplete write")
            stream.flush()
            os.fsync(stream.fileno())
        _verified(temp, data)
        return temp
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def put(path, b):
    """Publish immutable bytes without replacing any existing file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _verified(path, b)
        return
    temp = _temporary(path, b)
    try:
        try:
            os.link(temp, path)
        except FileExistsError:
            pass
        _verified(path, b)
    finally:
        temp.unlink(missing_ok=True)


REVISIONS = frozenset(("stock", "build", "tune", "rollback"))
ENTRY_KINDS = REVISIONS | {
    "run",
    "comparison",
    "log",
    "bias hypothesis",
    "network",
    "proposal",
    "approved synthetic",
    "import receipt",
}
FIELDS_ENTRY = {"version", "kind", "parent", "object", "source"}


def _decode(data):
    def unique(pairs):
        obj = dict(pairs)
        check(len(obj) == len(pairs), "Duplicate JSON key")
        return obj

    return json.loads(data, object_pairs_hook=unique)


def _ref(entries, index, end, kinds):
    check(type(index) is int and 0 <= index < end, "Invalid history reference")
    entry = entries[index]
    check(entry["kind"] in kinds, "Wrong history reference kind")
    return entry


def _run_record(d, scenario):
    traffic = []
    rows = run(d, scenario, traffic=traffic)
    signals, faults = contract(scenario, rows, 50)
    manifest = dict(
        schema="run/1",
        scenario=scenario,
        step_ms=50,
        limit_ms=SCENARIOS[scenario] * 1000,
        mode="synthetic",
        OS="LAB1",
        segment="fixture",
        adapter=VERSION,
        initial="fresh",
        config=sha(d),
        trace=sha(rows),
        controls=["scenario", "dt"],
        signals=signals,
        faults=faults,
    )
    return dict(manifest=manifest, rows=rows, traffic=traffic)


def _validate(entries, start, read):
    from .logs import parse, compare, _score

    # Retain only the immediately preceding recomputed comparison.
    previous = None

    def fetch(ref, kinds):
        return _decode(read(_ref(entries, ref, i, kinds)["object"]))

    try:
        for i in range(start, len(entries)):
            e = entries[i]
            check(
                type(e) is dict and set(e) == FIELDS_ENTRY and e["version"] == VERSION,
                "Unsupported project history. Open it with the original VVL version.",
            )
            k, parent = e["kind"], e["parent"]
            check(type(k) is str and k in ENTRY_KINDS, "Unknown record kind")
            check((i == 0) == (k == "stock"), "Invalid stock position")
            obj = _decode(read(e["object"]))
            check(type(obj) is dict, "Expected a record")
            raw = read(e["source"]) if e["source"] is not None else None
            if k == "stock":
                check(
                    parent is None and raw is None and encode(obj) == encode(stock()),
                    "Stock identity",
                )
                continue
            if k == "log":
                prev = _ref(entries, parent, i, REVISIONS | {"log"})
                if prev["kind"] == "log":
                    check(
                        e["object"] == prev["object"] and e["source"] == prev["source"],
                        "Only an identical prior log can be reattached",
                    )
                check(
                    raw is not None and type(obj["mapping"]) is dict and type(obj["units"]) is dict,
                    "Missing log input or settings",
                )
                check(
                    all(
                        type(obj[key]) in (int, float) and math.isfinite(obj[key])
                        for key in ("lag_ms", "gap_ms", "stoich")
                    ),
                    "Log timing or stoichiometry",
                )
                expected = parse(
                    raw,
                    mapping=obj["mapping"],
                    units=obj["units"],
                    lag=obj["lag_ms"],
                    gap=obj["gap_ms"],
                    stoich=obj["stoich"],
                )
                if "origin" in obj:
                    check(
                        obj["origin"] in ("synthetic external-style", "user supplied, unverified"),
                        "Unknown log origin",
                    )
                    expected["origin"] = obj["origin"]
                check(encode(obj) == encode(expected), "Log does not reproduce from its source")
                continue
            if k == "import receipt":
                check(
                    raw is None and parent == i - 1 and type(obj["edited"]) is bool,
                    "Import order or mode",
                )
                tune_entry = _ref(entries, parent, i, {"tune"})
                check(tune_entry["source"] is not None, "Missing tune image")
                image = read(tune_entry["source"])
                xml = read(obj["xdf"])
                derived = import_pair(image, xml, obj["edited"])
                expected = dict(
                    xdf=sha(xml),
                    image=sha(image),
                    edited=obj["edited"],
                    crc_recomputed_in_memory=True,
                )
                check(encode(obj) == encode(expected), "Import receipt mismatch")
                base = fetch(tune_entry["parent"], REVISIONS)
                check(
                    encode(dict(base, tables=derived["tables"])) == encode(fetch(parent, {"tune"})),
                    "Imported tune mismatch",
                )
                continue
            revision = fetch(parent, REVISIONS)
            if k in REVISIONS:
                validate(obj)
                if k == "build" and raw is not None:
                    source = encode(_decode(raw))
                    check(source in (encode(obj), encode(obj["cam"])), "Build input mismatch")
                if k == "rollback":
                    check(
                        raw is None
                        and any(
                            r["kind"] in REVISIONS
                            and encode(_decode(read(r["object"]))) == encode(obj)
                            for r in entries[:i]
                        ),
                        "Unknown rollback revision",
                    )
                if k == "tune" and raw is not None:
                    check(
                        i + 1 < len(entries)
                        and entries[i + 1]["kind"] == "import receipt"
                        and entries[i + 1]["parent"] == i,
                        "Missing paired receipt",
                    )
                continue
            check(raw is None, "Unexpected source attachment")
            if k in ("comparison", "bias hypothesis"):
                j = obj["log"]
                log = fetch(j, {"log"})
                if (
                    k == "bias hypothesis"
                    and previous is not None
                    and previous[:3] == (i - 1, parent, j)
                ):
                    before = previous[3]
                else:
                    before = compare(revision, log)
                expected = dict(before, log=j)
                if k == "bias hypothesis":
                    first = obj["comparison"]
                    prior = _ref(entries, first, i, {"comparison"})
                    check(
                        prior["parent"] == parent
                        and encode(fetch(first, {"comparison"})) == encode(expected),
                        "Comparison mismatch",
                    )
                    corrected = _score(
                        revision, log, before["fit"]["mean"], fresh=before["samples"]
                    )
                    expected = dict(corrected, log=j, comparison=first)
                check(encode(obj) == encode(expected), "Inconsistent derived log result")
                previous = (i, parent, j, before) if k == "comparison" else None
            elif k == "run":
                scenario = obj["manifest"]["scenario"]
                check(
                    scenario in SCENARIOS
                    and encode(_run_record(revision, scenario)) == encode(obj),
                    "Run does not reproduce",
                )
            elif k in ("proposal", "approved synthetic"):
                check(encode(proposal(revision)) == encode(obj), "Proposal mismatch")
            # Legacy network reports are opaque. Never execute a saved report.
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
        csv.Error,
        RecursionError,
    ) as exc:
        raise ValueError("Malformed history or attachment") from exc


def _install_empty(stage, root):
    """Legacy callers provide an existing empty directory. Publish its index last."""
    check(not any(root.iterdir()), "Choose empty project directory")
    objects = root / "objects"
    objects.mkdir()
    (original,) = (stage / "objects").iterdir()
    target = objects / original.name
    try:
        os.link(original, target)
        os.link(stage / "history.json", root / "history.json")
    except BaseException:
        if (root / "history.json").exists() and (root / "history.json").samefile(
            stage / "history.json"
        ):
            return
        if target.exists() and target.samefile(original):
            target.unlink()
        if not any(objects.iterdir()):
            objects.rmdir()
        raise


def _initialize(root):
    root.parent.mkdir(parents=True, exist_ok=True)
    existed = root.exists()
    if existed:
        check(root.is_dir() and not any(root.iterdir()), "Choose empty project directory")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".vvl-create-") as folder:
        stage = Path(folder) / "new"
        b = encode(stock())
        key = sha(b)
        put(stage / "objects" / key, b)
        initial = [dict(version=VERSION, kind="stock", parent=None, object=key, source=None)]
        put(stage / "history.json", encode(initial))
        if not existed and os.name == "nt":
            os.rename(stage, root)  # Windows refuses an existing destination.
        else:
            if not existed:
                root.mkdir()
            _install_empty(stage, root)


class Project:
    """Single local writer. Only history.json commits a new batch."""

    def __init__(self, path):
        self.root = Path(path)
        self.index = self.root / "history.json"
        if not self.index.exists():
            _initialize(self.root)
        data = self.index.read_bytes()
        entries = _decode(data)
        check(type(entries) is list and entries, "Missing project history")
        _validate(entries, 0, self.read)
        self.history = entries
        self._index_bytes = data
        self._snapshot = encode(entries)

    def blob(self, b):
        check(type(b) is bytes, "Expected object bytes")
        key = sha(b)
        put(self.root / "objects" / key, b)
        return key

    def read(self, key):
        check(type(key) is str and re.fullmatch("[a-f0-9]{64}", key), "bad digest")
        try:
            b = (self.root / "objects" / key).read_bytes()
        except FileNotFoundError as exc:
            raise ValueError("Missing referenced object " + key) from exc
        check(sha(b) == key, "object integrity")
        return b

    def _current(self):
        check(
            encode(self.history) == self._snapshot and self.index.read_bytes() == self._index_bytes,
            "Project changed. Reopen first.",
        )

    def _check_objects(self):
        # An already open project may have lost a linked file. Never recreate
        # that evidence from incoming bytes or append over the damaged history.
        self._current()
        seen = set()
        for entry in self.history:
            for name in ("object", "source"):
                key = entry[name]
                if key is not None and key not in seen:
                    self.read(key)
                    seen.add(key)
            if entry["kind"] == "import receipt":
                self.read(_decode(self.read(entry["object"]))["xdf"])

    def repeat_anchor(self):
        """Save this pre-operation value with an intentional repeat until acknowledged."""
        self._current()
        return f"{len(self.history)}:{sha(self._snapshot)}"

    def _group(self, count, prepare, attachments=(), *, allow_repeat=False, repeat_from=None):
        """Default to immediate-tail reuse. An anchor binds a repeat to its starting history."""
        check(type(allow_repeat) is bool, "Expected a boolean repeat policy")
        if repeat_from is not None:
            check(
                not allow_repeat
                and type(repeat_from) is str
                and re.fullmatch(r"[1-9][0-9]{0,15}:[a-f0-9]{64}", repeat_from),
                "Invalid or conflicting repeat policy",
            )
            self._current()
            position, expected = repeat_from.split(":")
            first = int(position)
            check(
                first <= len(self.history) and sha(encode(self.history[:first])) == expected,
                "Repeat does not match this project history",
            )
            if first == len(self.history):
                return self._commit(prepare(first), attachments)
            check(first + count == len(self.history), "History advanced beyond this request")
        if not allow_repeat and len(self.history) > count:
            first = len(self.history) - count
            prior = prepare(first)
            if all(
                entry["kind"] == kind
                and type(parent) is int
                and entry["parent"] == parent
                and entry["object"] == sha(encode(obj))
                and entry["source"] == (sha(source) if source is not None else None)
                for entry, (kind, obj, parent, source) in zip(
                    self.history[first:], prior, strict=True
                )
            ):
                self._check_objects()
                return first
        check(repeat_from is None, "Repeat conflicts with committed operation")
        return self._commit(prepare(len(self.history)), attachments)

    def _commit(self, records, attachments=()):
        self._check_objects()
        entries = self.history.copy()
        start = len(entries)
        pending = {}

        def stage(data):
            check(type(data) is bytes, "Expected source bytes")
            key = sha(data)
            pending[key] = data
            return key

        for data in attachments:
            stage(data)
        for kind, obj, parent, source in records:
            check(type(kind) is str and kind in ENTRY_KINDS, "entry schema")
            entries.append(
                dict(
                    version=VERSION,
                    kind=kind,
                    parent=parent,
                    object=stage(encode(obj)),
                    source=stage(source) if source is not None else None,
                )
            )
        check(len(entries) > start, "Empty transaction")

        def read(key):
            return pending[key] if type(key) is str and key in pending else self.read(key)

        _validate(entries, start, read)
        index = encode(entries)
        for data in pending.values():
            self.blob(data)
        temp = _temporary(self.index, index)
        try:
            with _publication(self.root):
                self._current()
                try:
                    os.replace(temp, self.index)
                except OSError:
                    if self.index.read_bytes() != index:
                        raise
                self.history = entries
                self._index_bytes = self._snapshot = index
        finally:
            temp.unlink(missing_ok=True)
        return start

    def save(self, kind, obj, parent, source=None):
        return self._commit([(kind, obj, parent, source)])

    def get(self, i):
        """Return only records whose supporting objects still match the open snapshot."""
        check(encode(self.history) == self._snapshot, "History changed in memory")
        _ref(self.history, i, len(self.history), ENTRY_KINDS)
        todo = [i]
        visited = set()
        while todo:
            j = todo.pop()
            if j in visited:
                continue
            visited.add(j)
            entry = _ref(self.history, j, len(self.history), ENTRY_KINDS)
            data = _decode(self.read(entry["object"]))
            if j == i:
                result = data
            if entry["source"] is not None:
                self.read(entry["source"])
            if entry["parent"] is not None:
                todo.append(entry["parent"])
            kind = entry["kind"]
            if kind in ("comparison", "bias hypothesis"):
                todo.append(data["log"])
            if kind == "bias hypothesis":
                todo.append(data["comparison"])
            if kind == "import receipt":
                self.read(data["xdf"])
            if kind == "tune" and entry["source"] is not None:
                todo.append(j + 1)
        check(encode(self.history) == self._snapshot, "History changed in memory")
        return result

    def get_current(self, i):
        # Require both a current index and intact supporting objects.
        self._current()
        result = self.get(i)
        self._current()
        return result

    def simulate(self, i, s):
        result = _run_record(self.get(i), s)
        return self.save("run", result, i), result["rows"]


def cells(d):
    offset = 8
    for k in sorted(d["tables"]):
        t = d["tables"][k]
        for i, x in enumerate(t["raw"]):
            yield k, i, offset, x, round(x * t["scale"], 6)
            offset += 2


def definition():
    root = ET.Element("VVL_DEFINITION", os="LAB1", layout="1", encoding="uint16-le")
    for k, t in sorted(stock()["tables"].items()):
        ET.SubElement(
            root,
            "table",
            name=k,
            offset=str(next(o for n, _, o, _, _ in cells(stock()) if k == n)),
            **{n: str(x) for n, x in t.items() if n != "raw"},
        )
    return ET.tostring(root)


def pack(d):
    validate(d)
    b = b"LAB1SIM!" + b"".join(struct.pack("<H", x) for _, _, _, x, _ in cells(d))
    return b + struct.pack("<I", zlib.crc32(b))


def unpack(b, xml, original=True):
    check(xml == definition(), "Unapproved layout, axes or scaling")
    check(
        len(b) == len(pack(stock()))
        and b[:8] == b"LAB1SIM!"
        and int.from_bytes(b[-4:], "little") == zlib.crc32(b[:-4]),
        "identity / CRC",
    )
    if original:
        check(sha(b) == sha(pack(stock())), "unapproved base")
    q = stock()
    for k, i, o, _, _ in cells(q):
        q["tables"][k]["raw"][i] = int.from_bytes(b[o : o + 2], "little")
    return validate(q)


def proposal(d):
    a = pack(stock())
    b = pack(d)
    changes = []
    for (k, i, o, x, v), (_, _, _, y, w) in zip(cells(stock()), cells(d)):
        if x != y:
            changes.append(
                dict(
                    table=k,
                    index=i,
                    offset=o,
                    old=x,
                    new=y,
                    before=v,
                    after=w,
                    unit=d["tables"][k]["unit"],
                )
            )
    return dict(
        schema="review/1",
        OS="LAB1",
        layout=sha(definition()),
        xdf=sha(xdf()),
        original=sha(a),
        candidate=sha(b),
        revision=sha(d),
        changes=changes,
        crc_before=a[-4:].hex(),
        crc_after=b[-4:].hex(),
    )


def export(folder, d, review=None):
    folder = Path(folder)
    m = proposal(d)
    a = pack(stock())
    b = pack(d)
    put(folder / "LAB1.xdf", xdf())
    put(folder / "stock.bin", a)
    put(folder / "layout.xml", definition())
    put(folder / "review.json", json.dumps(m, indent=2).encode())
    lines = [
        "LAB1 synthetic only | Manual editor review | No vehicle use",
        "Offset   Table [index]   Raw   Physical",
    ]
    for x in m["changes"]:
        lines.append(
            "{offset:04X}   {table}[{index}]   {old} -> {new}   {before} -> {after} {unit}".format(
                **x
            )
        )
    put(folder / "changes.txt", "\n".join(lines).encode())
    if review is None:
        return m
    check(review == sha(m) and m["changes"], "Review digest mismatch or no changes")
    import_pair((folder / "stock.bin").read_bytes(), (folder / "LAB1.xdf").read_bytes())
    unpack((folder / "stock.bin").read_bytes(), (folder / "layout.xml").read_bytes())
    allowed = set(range(len(a) - 4, len(a)))
    restored = bytearray(b)
    for x in m["changes"]:
        o = x["offset"]
        allowed.update([o, o + 1])
        restored[o : o + 2] = x["old"].to_bytes(2, "little")
    restored[-4:] = bytes.fromhex(m["crc_before"])
    check(
        bytes(restored) == a and all(i in allowed for i, (u, v) in enumerate(zip(a, b)) if u != v),
        "restore / allowlist",
    )
    check(unpack(b, definition(), False)["tables"] == d["tables"], "decode mismatch")
    dest = folder / "candidate.bin"
    put(dest, b)
    check(
        unpack(dest.read_bytes(), definition(), False)["tables"] == d["tables"], "disk verification"
    )
    put(folder / "restored.bin", bytes(restored))
    put(folder / "approval.json", encode(dict(review=review, verified=True)))
    return m


def xdf():
    """LAB1-only scalar XDF. Axes appear in titles and in the companion layout."""
    root = ET.Element("XDFFORMAT", version="1.60")
    add = ET.SubElement
    header = add(root, "XDFHEADER")
    add(header, "fileversion").text = "1"
    add(header, "deftitle").text = "VVL LAB1 offline scalar fixture only"
    add(header, "BASEOFFSET", offset="0", subtract="0")
    add(
        header,
        "DEFAULTS",
        datasizeinbits="16",
        sigdigits="3",
        outputtype="1",
        signed="0",
        lsbfirst="1",
        float="0",
    )
    add(
        header,
        "REGION",
        type="0xFFFFFFFF",
        startaddress="0x0",
        size=hex(len(pack(stock()))),
        regionflags="0x0",
        name="LAB1",
        desc="Synthetic",
    )
    d = stock()
    for k, i, o, _, _ in cells(d):
        t = d["tables"][k]
        node = add(root, "XDFCONSTANT", uniqueid=hex(o), flags="0x0")
        coordinate = f"{LOAD[i // 7]} kPa {RPM[i % 7]} rpm" if t["y"] else f"{LOAD[i]} kPa"
        add(node, "title").text = f"LAB1 {k} {coordinate}"
        add(
            node,
            "EMBEDDEDDATA",
            mmedaddress=hex(o),
            mmedelementsizebits="16",
            mmedmajorstridebits="0",
            mmedminorstridebits="0",
            mmedtypeflags="0x02",
        )
        for field, value in dict(
            units=t["unit"], decimalpl=3, minimum=t["min"], maximum=t["max"], datatype=0, unittype=0
        ).items():
            add(node, field).text = str(value)
        add(node, "DALINK", index="0")
        add(add(node, "MATH", equation="X*" + str(t["scale"])), "VAR", id="X")
    ET.indent(root)
    return ET.tostring(root)


def import_pair(b, xml, edited=False):
    check(xml == xdf(), "Unverified XDF identity or spans")
    stock_bytes = pack(stock())
    unpack(stock_bytes, definition())
    check(len(b) == len(stock_bytes) and b[:8] == stock_bytes[:8], "OS or length")
    if not edited:
        check(b == stock_bytes, "wrong original")
    check(
        b[-4:] == stock_bytes[-4:] or int.from_bytes(b[-4:], "little") == zlib.crc32(b[:-4]),
        "foreign checksum",
    )
    d = stock()
    occupied = set()
    for node, (k, i, o, _, _) in zip(
        ET.fromstring(xml).findall("XDFCONSTANT"), cells(d), strict=True
    ):
        address = int(node.find("EMBEDDEDDATA").get("mmedaddress"), 16)
        check(address == o and not {o, o + 1} & occupied and 8 <= o < len(b) - 5, "overlap or span")
        occupied.update([o, o + 1])
        d["tables"][k]["raw"][i] = int.from_bytes(b[o : o + 2], "little")
    check(pack(validate(d))[:-4] == b[:-4], "round trip")
    return d


def take_pair(project, i, b, xml, edited, *, allow_repeat=False, repeat_from=None):
    check(type(edited) is bool, "Expected a boolean edit mode")
    d = import_pair(b, xml, edited)
    check(sha(xml) == sha(xdf()), "XDF identity")
    q = dict(project.get(i), tables=d["tables"])
    receipt = dict(xdf=sha(xml), image=sha(b), edited=edited, crc_recomputed_in_memory=True)

    def prepare(first):
        return [("tune", q, i, b), ("import receipt", receipt, first, None)]

    return project._group(2, prepare, (xml,), allow_repeat=allow_repeat, repeat_from=repeat_from)
