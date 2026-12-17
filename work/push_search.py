from pathlib import Path
import mujoco
import numpy as np
from srtp_lekiwi.simulation import Simulation
s = Simulation(Path(__file__).resolve().parent / 'local-evidence' / 'push_search')
s.step(.5)
m,d=s.model,s.data
tip=m.geom('fixed_jaw_pad_1').id
print('settled base', d.xpos[s.base])
probe=mujoco.MjData(m); probe.qpos[:]=d.qpos
rng=np.random.default_rng(0)
best=1e9; result=None
for i in range(25000):
    q=np.array([0.,*rng.uniform(-1.6,1.6,3),0.,0.])
    probe.qpos[s.arm_qpos]=q
    mujoco.mj_forward(m,probe)
    p=probe.geom_xpos[tip]
    cost=np.linalg.norm(p-np.array([.32,0,-.045]))
    if cost<best:
        best=cost;result=q.copy()
print('solution',np.degrees(result),'cost',best)
d.qpos[s.arm_qpos]=result;d.qvel[:]=0;mujoco.mj_forward(m,d)
print('tip',d.geom_xpos[tip]);print('contacts',[(m.body(m.geom_bodyid[c.geom1]).name,m.body(m.geom_bodyid[c.geom2]).name,c.dist)for c in d.contact])
objadr=m.jnt_qposadr[m.body_jntadr[s.object]]
d.qpos[objadr:objadr+3]=d.geom_xpos[tip]+[.085,0,-.015]
d.qpos[objadr+2]=-.059
mujoco.mj_forward(m,d)
action=np.r_[np.degrees(result),.04,0,0]
s.send_action(action)
start=d.xpos[s.object].copy();counts={}
for i in range(150):
    s.step(1/30)
    for c in d.contact:
        if s.object_geom in (c.geom1,c.geom2):
            other=c.geom2 if c.geom1==s.object_geom else c.geom1
            name=m.body(m.geom_bodyid[other]).name
            counts[name]=counts.get(name,0)+1
print('final',d.xpos[s.object], 'delta',d.xpos[s.object]-start,'counts',counts, 'base',d.xpos[s.base], 'q',np.degrees(d.qpos[s.arm_qpos]))
