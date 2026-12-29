"""Development fixtures. Component values are in SI units, all networks include load."""
from pathlib import Path
from nullbench.model import save
from nullbench.design import synthesize

SPECS=Path("bench/specs")
def contract(name,title,bands,legacy):
    return dict(name=name,title=title,
                bands=[dict(label=label,lo=lo,hi=hi,minimum=a,maximum=b) for label,lo,hi,a,b in bands],
                legacy=[dict(hz=h,recipe="quick") for h in legacy],
                recipes=[dict(name="quick",guard=0.012,records=2),dict(name="fine",guard=0.004,records=6)],
                settle_cycles=80,fixed_us=20000,transfer_us=30000)

def load():
    return [["R99","out","0",1e6],["C99","out","0",40e-12]]

def space(spec,net,replace,changes):
    return dict(format="nullbench-space/1",spec=spec,reference=net+load(),replace=replace,changes=changes)

def development():
    yield space(contract("ridge","Damped shunt trap",[("audio",1000,42000,0.93,1.04)],[1000,8000,32000,42000]),
           [["R1","in","out",33],["R2","out","0",22000],
            ["L1","out","n1",0.010],["C1","n1","n2",6.8e-9],["R3","n2","0",4700]],
           {"C1":[4.7e-9,5.6e-9,6.2e-9,7.5e-9,8.2e-9,10e-9],
            "R3":[39,100,220,390,430,680],"R1":[47,1000]},2)
    yield space(contract("sense","RC sensor low-pass",[("signal",100,4000,0.85,1.025),("noise",55000,80000,0,0.2)],[250,1500,80000]),
          [["R1","in","out",1800],["C1","out","0",10e-9],["R2","out","0",100000]],
          {"C1":[4.7e-9,6.8e-9,8.2e-9,12e-9,15e-9,18e-9,22e-9],
           "R1":[1200,1600,2200,2700]},2)
    yield space(contract("coupling","AC coupling stage",[("low",100,350,0,0.21),("signal",4000,28000,0.84,1.02)],[100,10000,28000]),
           [["C1","in","a",22e-9],["R1","a","out",100],["R2","out","0",3900]],
           {"C1":[10e-9,12e-9,15e-9,18e-9,27e-9,33e-9,47e-9],
            "R2":[2200,3000,4700]},2)
    yield space(contract("snubber","Damped LC input",[("sense",500,25000,0.81,1.07)],[500,2500]),
           [["R1","in","a",390],["L1","a","out",1e-3],
            ["R2","out","0",22000],["C1","out","0",10e-9]],
           {"C1":[4.7e-9,15e-9,22e-9,33e-9,47e-9],"R1":[33,68,120,180,220,270,470]},2)

if __name__=="__main__":
    for d in development():
        name=d["spec"]["name"]
        save(SPECS/"development"/(name+".json"),d)
        if name=="ridge":
            save("examples/ridge.json",synthesize(d))
