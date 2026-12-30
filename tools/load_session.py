"""Combine fixed-frequency, model-conditional and one-new-frequency measurements."""

from __future__ import annotations

from nullbench.model import digest, require
from tools.load_bench import _compile, compile_program
from tools.load_plan import ROLES, STEPS, parse, plan, validate_evidence
from tools.load_scout import suggest
from tools.load_seek import seek


def next_step(case, report, domain):
    """No automatic extrapolation after a failed validation experiment."""
    if report["status"] not in {"unresolved", "no-separation"} or domain is None:
        return None, None
    forecast = seek(case, domain)
    if forecast["action"] or forecast["status"] in {"legacy-hold", "fixture-hold"}:
        return forecast, None
    choice = suggest(case, domain)
    if choice:
        choice.update(
            case=case.identity(),
            roles=list(ROLES),
            states=list(STEPS),
            requested_phasors=len(ROLES) * len(STEPS),
            armed=False,
        )
        choice["id"] = digest(choice)
    return forecast, choice


def update(case, domain, source, *, frontiers=True):
    """Accept only the exact requested new tone. Keep its checks out of the prior suite."""
    before = plan(case, frontiers=frontiers)
    forecast, choice = next_step(case, before, domain)
    require(choice is not None, "no additional measurements requested")
    extra = parse({**case.spec, "hz": [choice["hz"]]}, source)
    # This new frequency was never an acceptance point. Only the original
    # readings are subject to the legacy raw mask. Still check the fixture.
    result = plan(extra, frontiers=frontiers, diagnostic_only=True)
    validate_evidence(extra, result, frontiers=frontiers, diagnostic_only=True)
    record = dict(before=case.identity(), request=choice, step=extra.identity(), result=result)
    return record, extra


def session(case, domain=None, supplement=None):
    report = plan(case)
    forecast, choice = next_step(case, report, domain)
    program = compile_program(case, report, domain)
    result = dict(
        report=report, forecast=forecast, request=choice, measurement=None, program=program
    )
    if supplement is not None:
        step, _ = update(case, domain, supplement)
        result["measurement"] = step
        if step["result"]["action"]:
            result["program"] = _compile(
                case, step["result"]["action"], "measured-follow-up", digest(step)
            )
    return result
