"""A second policy for discrete measured frequency tables.

This policy was written after seeing the first RF replay. Do not treat that
archive as its holdout. Only forward measurements enter this selector.
"""
from __future__ import annotations

from math import log
from .agent import propose


def choose(menu,bins,observations,step):
    seen={x.tone.hz for x in observations}
    available=sorted(set(bins)-seen)
    if not available:
        return None
    edges=[h for b in menu.bands for h in (b.lo,b.hi) if h not in seen]
    if edges and step<4:
        return max(edges)
    # Admit a model proposal far from prior work on every other step.
    if step%2==0:
        proposal=propose(menu,tuple(observations),8-step,step)
        if proposal:
            b=menu.band(proposal.hz)
            h=min(available,key=lambda x:(abs(proposal.hz-x),x))
            if b.lo<=h<=b.hi and min(abs(h-x) for x in seen)>=0.08*(b.hi-b.lo):
                return h
    def threat(x):
        b=menu.band(x.tone.hz)
        v=max(1e-15,abs(x.z))
        distance=min(abs(log(v/max(1e-15,b.minimum))),abs(log(v/b.maximum)))
        return 0.20+1/(1+distance)
    def priority(h):
        b=menu.band(h)
        nearby=sorted((abs(h-x.tone.hz),x.tone.hz,x) for x in observations if b.lo<=x.tone.hz<=b.hi)
        if not nearby:
            return 2
        spacing=nearby[0][0]/max(1,b.hi-b.lo)
        return spacing**.55 * (threat(nearby[0][2])+.5*threat(nearby[min(1,len(nearby)-1)][2]))
    return max(available,key=lambda h:(priority(h),h))
