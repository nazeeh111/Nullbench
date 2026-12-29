"""Budgeted black-box decisions. Intentionally has no circuit or oracle argument."""
from __future__ import annotations

import cmath
import math
import random
from dataclasses import asdict, dataclass
from functools import lru_cache

from .model import Spec, Tone, decision, require, solve

POLICIES=("rational","edges","log_grid","random")
MAX_CALLS=8
BUDGET_US=3_000_000


@dataclass(frozen=True)
class Reading:
    tone: Tone
    real: float
    imag: float
    guard: float

    @property
    def z(self):
        return complex(self.real,self.imag)

    def verdict(self,spec):
        return decision(spec.band(self.tone.hz),abs(self.z),self.guard)

    def message(self,spec):
        return dict(**asdict(self),gain=abs(self.z),verdict=self.verdict(spec),
                    cost_us=spec.cost(self.tone))


def _horner(coefs,z):
    v=0
    for a in reversed(coefs):
        v=v*z+a
    return v


def _model(readings,scale):
    """Identify a stable numerical representation from complex transfer samples.

    The bilinear change of variables maps the frequency axis to the unit
    circle. Fit real coefficients by solving both quadratures together.
    Prediction is a search hint only. It can never grade a submission.
    """
    by_hz={}
    for x in readings:
        h=x.tone.hz
        if h not in by_hz or x.guard<by_hz[h].guard:
            by_hz[h]=x
    if len(by_hz)<2:
        return None
    obs=[((1j*h-scale)/(1j*h+scale),x.z) for h,x in by_hz.items()]
    best=None
    for n in range(1,min(len(obs)-1,5)+1):
        rows=[]
        rhs=[]
        for z,y in obs:
            row=[z**k for k in range(n+1)]
            row.extend(-y*row[k] for k in range(1,n+1))
            rows.extend([[v.real for v in row],[v.imag for v in row]])
            rhs.extend([y.real,y.imag])
        cols=list(zip(*rows))
        def dot(a,b):
            return math.fsum(v*w for v,w in zip(a,b))
        scores=[dot(col,rhs) for col in cols]
        gram=[[dot(a,b)+(1e-13 if i==j else 0) for j,b in enumerate(cols)] for i,a in enumerate(cols)]
        try:
            params=solve(gram,scores)
            num=params[:n+1]
            den=[1.0]+params[n+1:]
            err=math.sqrt(sum(abs(_horner(num,z)/_horner(den,z)-y)**2 for z,y in obs)/len(obs))
        except (ValueError,ZeroDivisionError):
            continue
        score=err+0.00018*n
        if best is None or score<best[0]:
            best=(score,num,den)
    if best is None:
        return None
    def gain(h):
        z=(1j*h-scale)/(1j*h+scale)
        denom=_horner(best[2],z)
        return abs(_horner(best[1],z)/denom) if abs(denom)>1e-10 else 1e4
    return gain


@lru_cache(maxsize=128)
def catalogue(spec):
    grid=set()
    for b in spec.bands:
        for i in range(161):
            grid.add(round(b.lo*(b.hi/b.lo)**(i/160)))
    return tuple(sorted(grid))


def _gaps(spec,seen):
    for b in spec.bands:
        samples=sorted({b.lo,b.hi}|{h for h in seen if b.lo<=h<=b.hi})
        for a,c in zip(samples,samples[1:]):
            if c-a>=2:
                yield math.log(c/a),round(math.sqrt(a*c))


def propose(spec:Spec,readings,remaining_us,step,policy="rational",seed=0):
    """Return one legal, previously unpurchased tone or None."""
    require(policy in POLICIES,"unknown baseline")
    taken={x.tone for x in readings}
    seen={t.hz for t in taken}
    standard=min(spec.recipes,key=lambda r:(r.records,r.name))
    def affordable(t):
        return t not in taken and spec.cost(t)<=remaining_us

    def quick(hz):
        return Tone(hz,standard.name)

    def fallback():
        for h in reversed(catalogue(spec)):
            if h not in seen and affordable(quick(h)):
                return quick(h)
        return None

    if policy=="random":
        rng=random.Random(1_000_003*seed+step)
        for _ in range(100):
            b=rng.choice(spec.bands)
            h=round(math.exp(rng.uniform(math.log(b.lo),math.log(b.hi))))
            if h not in seen and affordable(quick(h)):
                return quick(h)
        return fallback()
    if policy=="log_grid":
        # Round robin across bands. No access to previous gains.
        for i in range(MAX_CALLS):
            b=spec.bands[i%len(spec.bands)]
            n=(MAX_CALLS+len(spec.bands)-1-i%len(spec.bands))//len(spec.bands)
            h=round(b.lo*(b.hi/b.lo)**((i//len(spec.bands)+0.5)/n))
            if h not in seen and affordable(quick(h)):
                return quick(h)
        return fallback()

    # A more precise acquisition of a previously ambiguous observation.
    follow=[]
    for x in readings:
        if x.verdict(spec)=="uncertain":
            for r in spec.recipes:
                t=Tone(x.tone.hz,r.name)
                if r.guard<x.guard and affordable(t):
                    follow.append(t)
    if follow:
        return min(follow,key=spec.key)
    if policy=="rational":
        model=_model(readings,math.sqrt(spec.bands[0].lo*spec.bands[-1].hi))
        if model:
            # Prefer high clearance per second. Refine a predicted extremum
            # below the spacing of the exploratory grid.
            target=None
            for b in spec.bands:
                def risk(h):
                    g=model(h)
                    return max(b.minimum-g,g-b.maximum)
                grid=[h for h in catalogue(spec) if b.lo<=h<=b.hi]
                peaks=sorted(range(len(grid)),key=lambda j:risk(grid[j]),reverse=True)[:3]
                for j in peaks:
                    left=grid[max(0,j-1)]
                    right=grid[min(len(grid)-1,j+1)]
                    while right-left>6:
                        k=(right-left)//3
                        if risk(left+k)>risk(right-k):
                            right-=k
                        else:
                            left+=k
                    for h in {grid[j],*range(left,right+1)}:
                        g=risk(h)
                        for r in spec.recipes:
                            t=Tone(h,r.name)
                            if g<=r.guard or not affordable(t):
                                continue
                            score=min(0.15,g-r.guard)/spec.cost(t)
                            if target is None or score>target[0]:
                                target=(score,t)
            if target:
                return target[1]
    edge_tones=[quick(h) for b in spec.bands for h in (b.lo,b.hi)
                if h not in seen and affordable(quick(h))]
    if edge_tones:
        return min(edge_tones,key=spec.key)
    for _,h in sorted(_gaps(spec,seen),reverse=True):
        if h not in seen and affordable(quick(h)):
            return quick(h)
    return fallback()


class Session:
    """The same transition rules drive a hidden simulator and an instrument."""
    def __init__(self,spec,measure,max_calls=MAX_CALLS,budget=BUDGET_US):
        self.spec=spec
        self._measure=measure
        self.max_calls=max_calls
        self.budget=budget
        self.readings=[]
        self.spent=0
        self.outcome="open"
        for t in spec.legacy:
            self._acquire(t)
        if any(x.verdict(spec)!="pass" for x in self.readings):
            self.outcome="legacy_blocked"

    def _acquire(self,t):
        x=self._measure(t)
        require(isinstance(x,Reading) and x.tone==t,"measurement returned wrong setting")
        require(math.isfinite(abs(x.z)) and self.spec.recipe(t.recipe).guard<=x.guard<=1,"invalid measurement or uncertainty")
        self.readings.append(x)
        return x

    @property
    def turn(self):
        return len(self.readings)-len(self.spec.legacy)

    def step(self,t):
        require(self.outcome=="open","session closed")
        if t is None:
            self.outcome="abstained"
            return
        charge=self.spec.cost(t)
        require(t not in {r.tone for r in self.readings},"repeated purchase")
        require(charge+self.spent<=self.budget and self.turn<self.max_calls,"out of budget")
        self.spent+=charge
        try:
            x=self._acquire(t)
        except BaseException:
            self.outcome="instrument_error"
            raise
        if x.verdict(self.spec)=="fail":
            self.outcome="witness"
        elif self.turn==self.max_calls or self.spent==self.budget:
            self.outcome="exhausted"

    def state(self):
        return {"format":"nullbench-agent/1","bands":[asdict(b) for b in self.spec.bands],
                "recipes":[asdict(r) for r in self.spec.recipes],
                "cost_terms":{k:getattr(self.spec,k) for k in ("fixed_us","transfer_us","settle_cycles")},
                "outcome":self.outcome,"calls_left":self.max_calls-self.turn,"remaining_us":self.budget-self.spent,
                "legacy_count":len(self.spec.legacy),"observations":[x.message(self.spec) for x in self.readings]}

    def run(self,policy="rational",seed=0):
        while self.outcome=="open":
            self.step(propose(self.spec,tuple(self.readings),self.budget-self.spent,self.turn,policy,seed))
        return self.state()
