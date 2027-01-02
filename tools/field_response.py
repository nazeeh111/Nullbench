"""Qualified return analysis with explicit recurrence and trigger assumptions."""

from __future__ import annotations

from copy import deepcopy

from nullbench.model import digest, require
from tools import field_motion as m
from tools import field_next as designer
from tools.field_source import sha


def evaluate(raw, lane, answers, periodic=False, clock=None):
    require(type(periodic) is bool and type(answers) is list, "expected ordered follow-up list")
    require(
        clock is None or (type(clock) is int and 0 <= clock <= 24), "clock radius must be 0 to 24"
    )
    require(not (periodic and clock is not None), "check each additional assumption separately")
    data = m.parse(raw)
    base = m.analyze(data, lane)
    pair = base["pair"]
    js = base["steps"][-1]["positions"]
    now = deepcopy(base["steps"][-1])
    result = dict(
        **base,
        source=sha(raw),
        competing=m.witness(data, base),
        decision=now,
        condition="single period",
        follow=None,
    )
    if "supplemental" in base and not base["supplemental"]["settled"]:
        require(not answers, "contradiction in supplied words")
        result.update(
            action="hold",
            decision=base["supplemental"],
            reason="extra bytes contradict the initial result",
        )
        return result
    if base["action"] != "hold":
        require(not answers, "no further reading requested")
        return result
    if now["unsupported"] or now["unresolved_controls"] or not now["shifts"]:
        require(not answers, "inadequate references or pulse mismatch")
        return dict(result, reason="check the signal model and trigger references")
    if any(r["status"] == "unresolved" and "minimum" not in r for r in now["result"]):
        require(not answers, "unresolved class")
        return dict(result, reason="check a possible change of signal class first")
    if len(js) != 6:
        require(not answers, "first supply all six byte positions")
        return result
    rows = {k: m.changes(*[[data[i, j][k - 8] for j in range(6)] for i in (0, 1)]) for k in m.LANES}
    if clock is not None:
        require(not answers, "trigger analysis takes no repeat")
        permitted = [g for g in now["shifts"] if abs(g) <= clock]
        if not permitted:
            return dict(result, reason="supplied clock bound contradicts the controls", clock=clock)
        for r in now["result"]:
            k = r["lane"]
            if rows[k][0] != "active":
                continue
            options = sorted((abs(m.wrap(d - g)), d, g) for d in rows[k][1] for g in permitted)
            low, high = options[0], options[-1]
            r.update(
                minimum=low[0],
                maximum=high[0],
                closest=list(low[1:]),
                furthest=list(high[1:]),
                status="moves"
                if low[0] > m.RADIUS
                else "within-band"
                if high[0] <= m.RADIUS
                else "unresolved",
            )
        now["shifts"] = permitted
        now["settled"] = all(r["status"] != "unresolved" for r in now["result"])
        return dict(
            result,
            condition="qualified trigger radius about zero",
            clock=clock,
            action="review" if now["settled"] else "hold",
        )
    for k in pair:
        state, deltas = rows[k]
        if state == "active" and all(
            len({abs(m.wrap(d - g)) > m.RADIUS for g in now["shifts"]}) == 2 for d in deltas
        ):
            require(not answers, "a pulse read cannot resolve clock ambiguity")
            return dict(
                result, reason="even exact target edges cannot settle this pair with these controls"
            )
    if not periodic:
        require(not answers, "qualify exact repetition before supplying later words")
        return dict(
            result, reason="check the trigger bound or independently qualify exact recurrence"
        )
    extra = designer.follow(data, base, answers)
    require(extra is not None, "no eligible extension")
    return dict(
        result,
        condition="exact pulse recurrence",
        follow=extra,
        answers=digest(answers),
        decision=extra["decision"],
        action={"request": "request", "resolved": "review"}.get(extra["status"], "hold"),
    )
