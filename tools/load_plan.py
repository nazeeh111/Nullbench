"""Design a disarmed load experiment from complex readings alone.

Inputs contain neither schematic nor fault label. Frequencies have independent
unknown passive ports. Prices cover a fresh, calibrated, paired acquisition.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from fractions import Fraction as Q
from pathlib import Path

from nullbench.model import decimation, decode, digest, require, slug
from tools.load_closure import challenge
from tools.load_geometry import C, Disk, Load, Triple, impedance, predict

ROLES = ("control", "dut")
STEPS = ("open", "a", "b", "check")
HEADER = ["hz", "role", "state", "real", "imag", "radius"]
MILLION = 1_000_000
VERSION = "nullbench-load/1"
LIMIT = 2_000_000


def fields(v, keys):
    require(type(v) is dict and set(v) == set(keys.split()), "expected exactly " + keys)


def integer(v, low, high):
    require(type(v) is int and low <= v <= high, f"integer in [{low}, {high}] required")
    return v


def real(s):
    require(
        type(s) is str and re.fullmatch(r"-?(?:0|[1-9]\d{0,3})(?:\.\d{1,15})?", s, re.ASCII),
        "use plain decimal numbers with at most 15 places",
    )
    return Q(s)


def disk(values):
    x, y, r = map(real, values)
    require(x * x + y * y <= 100 and 0 < r <= Q(1, 10), "invalid complex gain or radius")
    return Disk(C(x, y), r)


def validate(spec):
    fields(
        spec,
        "format unit hz a b check raw_min_ppm raw_max_ppm minimum_ppm low_ohm high_ohm ppm menu recipes timing source_mvpp",
    )
    require(spec["format"] == VERSION, "unknown specification")
    slug(spec["unit"])
    tones = spec["hz"]
    require(
        type(tones) is list
        and 1 <= len(tones) <= 32
        and all(type(t) is int and 100 <= t <= 100000 for t in tones)
        and tones == sorted(set(tones)),
        "expected 1 to 32 distinct increasing integer frequencies at 100 to 100000 Hz",
    )
    for key in ("a", "b", "check"):
        fields(spec[key], "ohm ppm")
        integer(spec[key]["ohm"], 10, 10_000_000)
        integer(spec[key]["ppm"], 0, 50000)
    a, b, c = [Load(**spec[k]) for k in ("a", "b", "check")]
    require(
        a.high < b.low and (c.high < a.low or a.high < c.low and c.high < b.low or b.high < c.low),
        "use disjoint pilot and check intervals with a below b",
    )
    integer(spec["raw_min_ppm"], 0, 9_999_999)
    integer(spec["raw_max_ppm"], spec["raw_min_ppm"] + 1, 10_000_000)
    minimum = integer(spec["minimum_ppm"], 1000, 999999)
    low = integer(spec["low_ohm"], 10, 1_000_000)
    high = integer(spec["high_ohm"], low, 1_000_000)
    ppm = integer(spec["ppm"], 0, 50000)
    require(
        Load(high, ppm).high < min(a.low, b.low, c.low),
        "test loads must be heavier than the observations",
    )
    integer(spec["source_mvpp"], 150, 150)
    timing = spec["timing"]
    fields(timing, "settle_cycles overhead_us transfer_us")
    integer(timing["settle_cycles"], 1, 100)
    integer(timing["overhead_us"], 1, 100_000_000)
    integer(timing["transfer_us"], 1, 10_000_000)
    menu = spec["menu"]
    require(type(menu) is list and 1 <= len(menu) <= 48, "use 1 to 48 priced resistors")
    for m in menu:
        fields(m, "ohm switch_us")
        integer(m["ohm"], low, high)
        integer(m["switch_us"], 0, 1_000_000_000)
    require(len({m["ohm"] for m in menu}) == len(menu), "duplicate load")
    recipes = spec["recipes"]
    require(type(recipes) is list and 1 <= len(recipes) <= 6, "use 1 to 6 capture recipes")
    for r in recipes:
        fields(r, "id guard_ppm records")
        slug(r["id"])
        integer(r["records"], 1, 12)
        integer(r["guard_ppm"], 1, (min(minimum, MILLION - minimum) - 1) // 2)
    require(len({m["id"] for m in recipes}) == len(recipes), "duplicate recipe")
    return spec


def exact_file(root, name):
    root = Path(root)
    path = root / name
    require(
        root.is_dir()
        and not root.is_symlink()
        and path.is_file()
        and not path.is_symlink()
        and path.stat().st_size <= LIMIT,
        "expected a small local file " + name,
    )
    return path.read_text(encoding="utf-8")


def parse(spec, table):
    validate(spec)
    require(type(table) is str and len(table) <= LIMIT, "invalid measurements")
    reader = csv.reader(io.StringIO(table), strict=True)
    require(next(reader, None) == HEADER, "expected " + ",".join(HEADER))
    rows = {}
    for row in reader:
        require(
            len(row) == len(HEADER) and re.fullmatch(r"[1-9][0-9]{2,5}", row[0]), "invalid reading"
        )
        h, role, state = row[:3]
        key = int(h), role, state
        require(
            int(h) in spec["hz"] and role in ROLES and state in STEPS and key not in rows,
            "repeated or unknown reading",
        )
        rows[key] = disk(row[3:])
    require(len(rows) == len(spec["hz"]) * len(ROLES) * len(STEPS), "missing measurements")
    return Case(spec, rows)


def load(root):
    return parse(decode(exact_file(root, "spec.json")), exact_file(root, "readings.csv"))


def table(rows):
    result = io.StringIO()
    out = csv.writer(result, lineterminator="\n")
    out.writerow(HEADER)
    out.writerows(rows)
    return result.getvalue()


@dataclass
class Case:
    spec: dict
    readings: dict

    def identity(self):
        cells = [
            [*k, str(d.value.x), str(d.value.y), str(d.radius)]
            for k, d in sorted(self.readings.items())
        ]
        return digest([self.spec, cells])

    def triple(self, h, role):
        return Triple(
            Load(**self.spec["a"]),
            Load(**self.spec["b"]),
            tuple(self.readings[h, role, k] for k in STEPS[:3]),
        )

    def check(self, h, role):
        return Load(**self.spec["check"]), self.readings[h, role, "check"]

    def legacy(self):
        lo = Q(self.spec["raw_min_ppm"], MILLION)
        hi = Q(self.spec["raw_max_ppm"], MILLION)
        rows = []
        for (h, role, state), d in sorted(self.readings.items()):
            if state == "check":
                continue
            v, r = d.value.sq(), d.radius
            good = (not lo or v >= (lo + r) ** 2) and hi >= r and v <= (hi - r) ** 2
            bad = (lo > r and v < (lo - r) ** 2) or v > (hi + r) ** 2
            rows.append(
                dict(
                    hz=h,
                    role=role,
                    state=state,
                    decision="pass" if good else "fail" if bad else "uncertain",
                )
            )
        return rows


def target(spec, recipe, role):
    g = recipe["guard_ppm"] * 2
    return Q(spec["minimum_ppm"] + (g if role == "control" else -g), MILLION)


def timing(spec, h, recipe, m):
    # Six acquisition blocks: open, loaded, open on each of two units.
    info = spec["timing"]
    settle = (info["settle_cycles"] * MILLION + h - 1) // h
    buffers = (2 * 16384 * decimation(h) + 124) // 125
    block = info["overhead_us"] + recipe["records"] * (settle + info["transfer_us"] + buffers)
    return dict(block_us=block, switch_us=m["switch_us"], cost_us=m["switch_us"] + 6 * block)


def joint(bd, proof, load, reading):
    """Does the *same* price witness also fit the check reading at some allowed c?"""
    m = bd.witness(proof)
    z = impedance(bd.a, bd.b, m)
    # |e * c + f|^2 <= u^2 |c+Z|^2 is a quadratic in real c.
    e = m[0] - reading.value
    f = e * z - (m[0] - m[1]) * (bd.a + z)
    u = reading.radius
    alpha = e.sq() - u * u
    beta = (e * f.conj()).x - u * u * z.x
    choices = [load.low, load.high]
    if alpha > 0:
        choices.append(min(load.high, max(load.low, -beta / alpha)))
    return any(reading.holds(predict(bd.a, m, z, c)) for c in choices)


def diagnostic(case, h, role):
    t = case.triple(h, role)
    if t.reason:
        return dict(status="unresolved", why=t.reason)
    z, r = t.ball
    result = challenge(t, *case.check(h, role))
    return dict(**result, z_ohm=z.pair(), radius_ohm=float(r))


class Line:
    """All purchases at a tone with one recipe, with a shared certificate cache."""

    def __init__(self, case, h, recipe):
        self.case = case
        self.h = h
        self.recipe = recipe
        self.spec = case.spec
        self.table = {}
        self.triples = {}
        for role in ROLES:
            options = {}
            for omit in STEPS[1:]:
                i, j = sorted(
                    (k for k in STEPS[1:] if k != omit), key=lambda k: self.spec[k]["ohm"]
                )
                t = Triple(
                    Load(**self.spec[i]),
                    Load(**self.spec[j]),
                    tuple(case.readings[h, role, state] for state in ("open", i, j)),
                )
                if not t.reason:
                    options[omit] = t
            self.triples[role] = {
                k: options[k] for k in sorted(options, key=lambda k: options[k].ball[1])
            }

    def omitted(self, role, key):
        return Load(**self.spec[key]), self.case.readings[self.h, role, key]

    def boundary(self, role, r, omit):
        return self.triples[role][omit].test(
            role, Load(r, self.spec["ppm"]), target(self.spec, self.recipe, role)
        )

    def point(self, role, r):
        key = role, r
        if key not in self.table:
            best = None
            # Every subset contains the full feasible set. One successful
            # bound is sufficient, but a blocker must fit the omitted row.
            for omit in self.triples[role]:
                bd = self.boundary(role, r, omit)
                proof = dict(**bd.solve(), omit=omit)
                state = bd.check(proof)
                if state == "blocked":
                    proof["joint"] = joint(bd, proof, *self.omitted(role, omit))
                if state == "proved" or proof.get("joint"):
                    best = proof
                    break
                if best is None or state == "blocked":
                    best = proof
            require(best is not None, "insufficient pilot data")
            self.table[key] = best
        return self.table[key]

    def extreme(self, role):
        """Find the weakest DUT rejection or strongest permitted control load.

        A blocker extends to the outside by monotonicity. The interval itself
        is covered by the successful endpoint. An unresolved point cannot
        provide either certificate.
        """
        lo, hi = self.spec["low_ohm"], self.spec["high_ohm"]
        inside, outside = (lo - 1, hi + 1) if role == "dut" else (hi + 1, lo - 1)
        while abs(inside - outside) > 1:
            m = (inside + outside) // 2
            decision = self.point(role, m)["status"]
            if decision == "proved":
                inside = m
            elif decision == "blocked":
                outside = m
            else:
                return dict(status="unresolved", at=m)
        bound = {}
        if lo <= inside <= hi:
            bound["inside"] = dict(ohm=inside, proof=self.point(role, inside))
        if lo <= outside <= hi:
            bound["outside"] = dict(ohm=outside, proof=self.point(role, outside))
        joint_fit = "outside" not in bound or bound["outside"]["proof"]["joint"]
        return dict(status="full" if joint_fit else "partial", **bound)

    def row(self, m):
        r = m["ohm"]
        proofs = {role: self.point(role, r) for role in ROLES}
        joint_block = any(v.get("joint") for v in proofs.values())
        status = (
            "proved"
            if all(v["status"] == "proved" for v in proofs.values())
            else "blocked"
            if joint_block
            else "unresolved"
        )
        return dict(
            hz=self.h,
            recipe=self.recipe["id"],
            ohm=r,
            status=status,
            proofs=proofs,
            **timing(self.spec, self.h, self.recipe, m),
        )

    def interval(self):
        c = self.extreme("control")
        d = self.extreme("dut")
        lo = c.get("inside", {}).get("ohm")
        hi = d.get("inside", {}).get("ohm")
        valid = lo is not None and hi is not None and lo <= hi
        return dict(
            hz=self.h,
            recipe=self.recipe["id"],
            control=c,
            dut=d,
            band_ohm=[lo, hi] if valid else None,
        )


def order(row):
    return (row["cost_us"], -row["ohm"], row["hz"], row["recipe"])


def summarize(rows):
    leader = next((i for i, row in enumerate(rows) if row["status"] == "proved"), None)

    def floor(blocked):
        return next((r["cost_us"] for r in rows if r["status"] not in blocked), None)

    return dict(
        index=leader,
        floor_us=floor({"blocked"}),
        ceiling_us=rows[leader]["cost_us"] if leader is not None else None,
    )


def plan(case, *, frontiers=True, diagnostic_only=False):
    spec = validate(case.spec)
    legacy = [] if diagnostic_only else case.legacy()
    diag = [
        dict(hz=h, role=role, **diagnostic(case, h, role)) for h in spec["hz"] for role in ROLES
    ]
    result = dict(
        format="nullbench-load-plan/1",
        case=case.identity(),
        legacy=legacy,
        diagnostics=diag,
        intervals=[],
        offers=[],
        price=None,
        action=None,
    )
    if any(v["decision"] != "pass" for v in legacy):
        return dict(**result, status="legacy-hold")
    if any(v["status"] == "incompatible" for v in diag):
        return dict(**result, status="fixture-hold")
    unknown = {v["hz"] for v in diag if v["status"] != "compatible"}
    for h in spec["hz"]:
        for recipe in spec["recipes"]:
            if h in unknown:
                result["offers"].extend(
                    dict(
                        hz=h,
                        recipe=recipe["id"],
                        ohm=m["ohm"],
                        status="unresolved",
                        proofs={},
                        **timing(spec, h, recipe, m),
                    )
                    for m in spec["menu"]
                )
            else:
                line = Line(case, h, recipe)
                result["offers"].extend(line.row(m) for m in spec["menu"])
                if frontiers:
                    result["intervals"].append(line.interval())
    rows = result["offers"]
    rows.sort(key=order)
    price = result["price"] = summarize(rows)
    if price["index"] is not None:
        row = rows[price["index"]]
        action = {k: row[k] for k in ("hz", "recipe", "ohm", "cost_us")}
        action["minimum_proved"] = price["floor_us"] == price["ceiling_us"] and not unknown
        result["action"] = action
        return dict(**result, status="ready")
    return dict(**result, status="no-separation" if price["floor_us"] is None else "unresolved")


def validate_evidence(case, report, *, frontiers=True, diagnostic_only=False):
    """Audit price and endpoint certificates directly, without rerunning optimization."""
    spec = validate(case.spec)
    require(
        report["format"] == "nullbench-load-plan/1"
        and report["case"] == case.identity()
        and report["legacy"] == ([] if diagnostic_only else case.legacy()),
        "different case or acceptance history",
    )
    diag = [
        dict(hz=h, role=role, **diagnostic(case, h, role)) for h in spec["hz"] for role in ROLES
    ]
    require(report["diagnostics"] == diag, "different check reading")
    old_hold = any(v["decision"] != "pass" for v in report["legacy"])
    if old_hold or any(v["status"] == "incompatible" for v in diag):
        require(
            report == plan(case, frontiers=frontiers, diagnostic_only=diagnostic_only),
            "invalid hold",
        )
        return
    unknown = {v["hz"] for v in diag if v["status"] != "compatible"}
    lines = {(h, r["id"]): Line(case, h, r) for h in spec["hz"] for r in spec["recipes"]}
    menu = {m["ohm"]: m for m in spec["menu"]}
    remaining = {(h, k, r) for h, k in lines for r in menu}
    rows = report["offers"]
    require(sorted(rows, key=order) == rows, "incorrect price order")

    def check(line, r, role, item):
        bd = line.boundary(role, r, item["omit"])
        status = bd.check(item)
        require(status == "blocked" or "joint" not in item, "unsupported counterexample")
        if status == "blocked":
            require(
                item["joint"] is joint(bd, item, *line.omitted(role, item["omit"])),
                "different fourth reading",
            )
        line.table[role, r] = item
        return status

    for row in rows:
        h, k, r = row["hz"], row["recipe"], row["ohm"]
        require((h, k, r) in remaining, "duplicate or unpriced purchase")
        remaining.remove((h, k, r))
        line = lines[h, k]
        if h in unknown:
            require(
                row
                == dict(
                    hz=h,
                    recipe=k,
                    ohm=r,
                    status="unresolved",
                    proofs={},
                    **timing(spec, h, line.recipe, menu[r]),
                ),
                "unsupported purchase",
            )
        else:
            for v in ROLES:
                check(line, r, v, row["proofs"][v])
            require(row == line.row(menu[r]), "invalid offer")
    require(
        not remaining and report["price"] == summarize(rows), "missing offer or incorrect price"
    )
    i = report["price"]["index"]
    if i is None:
        status = "no-separation" if report["price"]["floor_us"] is None else "unresolved"
        require(
            report["status"] == status and report["action"] is None, "unexpected recommendation"
        )
    else:
        row = rows[i]
        selected = {k: row[k] for k in ("hz", "recipe", "ohm", "cost_us")}
        selected["minimum_proved"] = report["price"]["floor_us"] == row["cost_us"] and not unknown
        require(
            report["status"] == "ready" and report["action"] == selected, "incorrect recommendation"
        )
    pending = {key for key in lines if key[0] not in unknown and frontiers}
    lo, hi = spec["low_ohm"], spec["high_ohm"]
    for interval in report["intervals"]:
        key = interval["hz"], interval["recipe"]
        require(key in pending, "extra load interval")
        pending.remove(key)
        line = lines[key]
        ends = {}
        for role in ROLES:
            e = interval[role]
            if e["status"] == "unresolved":
                require(
                    lo <= e["at"] <= hi and line.point(role, e["at"])["status"] == "unresolved",
                    "false abstention",
                )
                continue
            x, y = (lo - 1, hi + 1) if role == "dut" else (hi + 1, lo - 1)
            if "inside" in e:
                v = e["inside"]
                x = v["ohm"]
                require(
                    lo <= x <= hi and check(line, x, role, v["proof"]) == "proved", "invalid inside"
                )
                ends[role] = x
            if "outside" in e:
                v = e["outside"]
                y = v["ohm"]
                require(
                    lo <= y <= hi and check(line, y, role, v["proof"]) == "blocked",
                    "invalid outside",
                )
            full = "outside" not in e or e["outside"]["proof"]["joint"]
            require(
                e["status"] == ("full" if full else "partial")
                and y - x == (1 if role == "dut" else -1),
                "invalid endpoint proof",
            )
        band = (
            [ends["control"], ends["dut"]]
            if len(ends) == 2 and ends["control"] <= ends["dut"]
            else None
        )
        require(interval["band_ohm"] == band, "different feasible band")
    require(not pending, "missing interval")
