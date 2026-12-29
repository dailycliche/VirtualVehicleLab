# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

import argparse
from .workflow import *
def main():
    a=argparse.ArgumentParser(prog='vvl')
    a.add_argument('action',nargs='?',default='gui',choices='gui demo run edit build import-pair import-log compare review approve network history smoke'.split())
    a.add_argument('--project',default='projects/Workshop')
    a.add_argument('--rev',type=int,default=0)
    a.add_argument('--scenario',default='Idle',choices=SCENARIOS)
    a.add_argument('--file',type=Path)
    a.add_argument('--options',type=Path,help='JSON mapping, units, lag, gap and stoich')
    a.add_argument('--log',type=int)
    a.add_argument('--cell',nargs=3,metavar=('TABLE','INDEX','VALUE'))
    a.add_argument('--digest')
    a.add_argument('--xdf',type=Path)
    a.add_argument('--edited',action='store_true')
    x=a.parse_args()
    if x.action in ('gui','smoke'):
        from .gui import launch
        return launch(x.project,x.action=='smoke')
    if x.action=='demo':return demo(x.project)
    if x.action=='network':return network()
    p=Project(x.project);i=x.rev;d=p.get(i)
    if x.action=='history':return p.history
    if x.action=='run':return p.simulate(i,x.scenario)[0]
    if x.action=='edit':
        k,j,v=x.cell
        return p.save('tune',edit(d,k,int(j),float(v)),i)
    if x.action=='import-pair':return take_pair(p,i,x.file.read_bytes(),x.xdf.read_bytes(),x.edited)
    if x.action=='build':
        raw=x.file.read_bytes()
        return p.save('build',validate(json.loads(raw)),i,raw)
    if x.action=='import-log':
        opts=json.loads(x.options.read_bytes()) if x.options else {}
        return record_log(p,i,x.file.read_bytes(),**opts)
    if x.action=='compare':return analyze(p,i,x.log)
    path=p.root/'review'/str(i)
    if x.action=='approve':
        check(x.digest and (path/'review.json').exists(),'Review first')
        check(sha(json.loads((path/'review.json').read_bytes()))==x.digest,'wrong review')
        m=export(path,d,x.digest)
        return p.save('approved synthetic',m,i)
    m=export(path,d);p.save('proposal',m,i)
    return dict(manifest=m,digest=sha(m))
if __name__=='__main__':
    result=main()
    if result is not None:print(json.dumps(result,indent=2))


