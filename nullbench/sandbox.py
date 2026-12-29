"""Local, deterministic evaluation environment. No execution of agent code."""
from __future__ import annotations

import cmath
import random
from .agent import Reading, Session
from .model import digest, voltage


def oracle(s,net,noise_seed=None):
    """Use a bounded synthetic capture error common to all compared policies."""
    def measure(t):
        z=voltage(net,t.hz)
        guard=s.recipe(t.recipe).guard
        if noise_seed is not None:
            # Same setting on the same build yields the same acquisition.
            # Offset is bounded in the complex plane by 0.35 of the guard.
            seed=int(digest([net,noise_seed,t.to_dict()])[:16],16)
            rng=random.Random(seed)
            z+=cmath.rect(rng.uniform(0,0.35*guard),rng.uniform(-3.14159,3.14159))
        return Reading(t,z.real,z.imag,guard)
    return measure


def trial(s,net,policy,seed=0,noise=False):
    experiment=Session(s,oracle(s,net,seed if noise else None))
    experiment.run(policy,seed)
    record=dict(outcome=experiment.outcome,calls=experiment.turn,spent_us=experiment.spent,
                path=[r.tone.to_dict() for r in experiment.readings[len(s.legacy):]])
    if experiment.outcome=="witness":
        x=experiment.readings[-1]
        record.update(proposal=x.message(s))
    return record
