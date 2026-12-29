# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from .store import *
from .logs import *
from .bench import *
def record_log(project,i,raw,synthetic_source=False,**kw):
    log=parse(raw,**kw)
    log['origin']='synthetic external-style' if synthetic_source else 'user supplied, unverified'
    j=project.save('log',log,i,raw)
    return analyze(project,i,j)
def analyze(project,i,j):
    d=project.get(i);log=project.get(j)
    before=compare(d,log)
    first=project.save('comparison',dict(before,log=j),i)
    after=compare(d,log,before['fit']['mean'])
    project.save('bias hypothesis',dict(after,log=j,comparison=first),i)
    return j,before,after
def matrix(project,ids,s):
    return [(i,*project.simulate(i,s)) for i in ids]
def demo(root):
    root=Path(root)
    p=Project(root)
    d=stock();q=dict(d,cam=SWAP)
    b=p.save('build',q,0,encode(SWAP))
    t=p.save('tune',tune(q),b)
    results={}
    for s in SCENARIOS:
        results[s]=[]
        for i,j,rows in matrix(p,[0,b,t],s):
            results[s].append(dict(revision=i,run=j,trace=sha(rows),peak_kW=max(r['kW'] for r in rows),end=rows[-1]))
    folder=p.root/'review'/str(t)
    m=export(folder,p.get(t))
    p.save('proposal',m,t)
    raw=synthetic(p.get(t))
    put(p.root/'synthetic.csv',raw)
    j,before,after=record_log(p,t,raw,True)
    analyze(p,b,j)
    lab=network()
    p.save('network',lab,t)
    p.save('rollback',p.get(b),t)
    summary=dict(version=VERSION,synthetic=True,scenarios=results,review=sha(m),log=j,
        before=before['held'],after=after['held'],bias=after['bias'])
    put(root/'reports'/f'{t}.json',json.dumps(summary,indent=2).encode())
    return summary

