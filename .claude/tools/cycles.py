#!/usr/bin/env python3
"""cycles.py : groups of recipes that need each other in a circle, so none of them can be built first"""
import glob,os,sys,tomllib
sys.setrecursionlimit(20000); R=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..')
D={}
for f in glob.glob(R+'/*/pkg.toml'):
    t=tomllib.load(open(f,'rb')); D[t['name']]=(set(t.get('deps',[])),set(t.get('makedeps',[])))
idx={}; low={}; st=[]; on=set(); out=[]
def go(v):
    idx[v]=low[v]=len(idx); st.append(v); on.add(v)
    for w in sorted(D[v][0]|D[v][1]):
        if w not in D: continue
        if w not in idx: go(w); low[v]=min(low[v],low[w])
        elif w in on: low[v]=min(low[v],idx[w])
    if low[v]==idx[v]:
        g=[]
        while True:
            w=st.pop(); on.discard(w); g.append(w)
            if w==v: break
        if len(g)>1 or v in D[v][0]|D[v][1]: out.append(sorted(g))
for v in sorted(D):
    if v not in idx: go(v)
for g in sorted(out,key=len):
    print(f'circle of {len(g)}:',' '.join(g))
    for v in g: print('  ',v,'->',' '.join(sorted(x+('' if x in D[v][0] else ' (to build)') for x in (D[v][0]|D[v][1])&set(g))))
print(len(out),'circles in',len(D),'recipes')
