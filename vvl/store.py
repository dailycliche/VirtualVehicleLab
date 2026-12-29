# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from pathlib import Path
from .model import *
from .signals import contract
import os,tempfile,re,struct,zlib,xml.etree.ElementTree as ET

def put(path,b):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        check(path.read_bytes()==b,'Refusing overwrite '+str(path))
        return
    with path.open('xb') as f:f.write(b)

class Project:
    def __init__(self,path):
        self.root=Path(path)
        self.root.mkdir(parents=True,exist_ok=True)
        self.index=self.root/'history.json'
        if not self.index.exists():
            check(not any(self.root.iterdir()),'Choose empty project directory')
            self.history=[]
            self.save('stock',stock(),None)
        else:
            self.history=json.loads(self.index.read_bytes())
            check(self.history and self.get(0)==stock(),'stock identity')
            for i,h in enumerate(self.history):
                check(h['parent'] is None if i==0 else type(h['parent'])==int and 0<=h['parent']<i,'history lineage')
                self.get(i)
    def blob(self,b):
        key=sha(b)
        put(self.root/'objects'/key,b)
        return key
    def read(self,key):
        check(re.fullmatch('[a-f0-9]{64}',key),'bad digest')
        b=(self.root/'objects'/key).read_bytes()
        check(sha(b)==key,'object integrity')
        return b
    def save(self,kind,obj,parent,source=None):
        if kind in ('stock','build','tune','rollback'):validate(obj)
        if self.history:check(type(parent)==int and 0<=parent<len(self.history),'bad parent')
        entry=dict(version=VERSION,kind=kind,parent=parent,object=self.blob(encode(obj)),source=self.blob(source) if source is not None else None)
        old=self.history
        if old:check(json.loads(self.index.read_bytes())==old,'Project changed. Reopen first.')
        new=old+[entry]
        with tempfile.NamedTemporaryFile(dir=self.root,delete=False) as f:f.write(encode(new))
        os.replace(f.name,self.index)
        self.history=new
        return len(old)
    def get(self,i):
        e=self.history[i]
        check(e['version']==VERSION,'version')
        if e['source']:self.read(e['source'])
        check(e['kind'] in {'stock','build','tune','rollback','run','comparison','log','bias hypothesis','network','proposal','approved synthetic','ISA','import receipt'},'entry schema')
        return json.loads(self.read(e['object']))
    def simulate(self,i,s):
        d=self.get(i)
        traffic=[]
        rows=run(d,s,traffic=traffic)
        signals,faults=contract(s,rows,50)
        manifest=dict(schema='run/1',scenario=s,step_ms=50,limit_ms=SCENARIOS[s]*1000,
            mode='synthetic',OS='LAB1',segment='fixture',adapter=VERSION,initial='fresh',
            config=sha(d),trace=sha(rows),controls=['scenario','dt'],signals=signals,faults=faults)
        return self.save('run',dict(manifest=manifest,rows=rows,traffic=traffic),i),rows

def cells(d):
    offset=8
    for k in sorted(d['tables']):
        t=d['tables'][k]
        for i,x in enumerate(t['raw']):
            yield k,i,offset,x,round(x*t['scale'],6)
            offset+=2

def definition():
    root=ET.Element('VVL_DEFINITION',os='LAB1',layout='1',encoding='uint16-le')
    for k,t in sorted(stock()['tables'].items()):
        ET.SubElement(root,'table',name=k,offset=str(next(o for n,_,o,_,_ in cells(stock()) if k==n)),
            **{n:str(x) for n,x in t.items() if n!='raw'})
    return ET.tostring(root)
def pack(d):
    validate(d)
    b=b'LAB1SIM!'+b''.join(struct.pack('<H',x) for _,_,_,x,_ in cells(d))
    return b+struct.pack('<I',zlib.crc32(b))
def unpack(b,xml,original=True):
    check(xml==definition(),'Unapproved layout, axes or scaling')
    check(len(b)==len(pack(stock())) and b[:8]==b'LAB1SIM!' and int.from_bytes(b[-4:],'little')==zlib.crc32(b[:-4]),'identity / CRC')
    if original:check(sha(b)==sha(pack(stock())),'unapproved base')
    q=stock()
    for k,i,o,_,_ in cells(q):q['tables'][k]['raw'][i]=int.from_bytes(b[o:o+2],'little')
    return validate(q)
def proposal(d):
    a=pack(stock());b=pack(d)
    changes=[]
    for (k,i,o,x,v),(_,_,_,y,w) in zip(cells(stock()),cells(d)):
        if x!=y:changes.append(dict(table=k,index=i,offset=o,old=x,new=y,before=v,after=w,unit=d['tables'][k]['unit']))
    return dict(schema='review/1',OS='LAB1',layout=sha(definition()),xdf=sha(xdf()),original=sha(a),candidate=sha(b),
        revision=sha(d),changes=changes,crc_before=a[-4:].hex(),crc_after=b[-4:].hex())
def export(folder,d,review=None):
    folder=Path(folder); m=proposal(d)
    a=pack(stock());b=pack(d)
    put(folder/'LAB1.xdf',xdf());put(folder/'stock.bin',a);put(folder/'layout.xml',definition())
    put(folder/'review.json',json.dumps(m,indent=2).encode())
    lines=['LAB1 synthetic only | Manual editor review | No vehicle use','Offset   Table [index]   Raw   Physical']
    for x in m['changes']:
        lines.append('{offset:04X}   {table}[{index}]   {old} -> {new}   {before} -> {after} {unit}'.format(**x))
    put(folder/'changes.txt','\n'.join(lines).encode())
    if review is None:return m
    check(review==sha(m) and m['changes'],'Review digest mismatch or no changes')
    import_pair((folder/'stock.bin').read_bytes(),(folder/'LAB1.xdf').read_bytes())
    unpack((folder/'stock.bin').read_bytes(),(folder/'layout.xml').read_bytes())
    allowed=set(range(len(a)-4,len(a)))
    restored=bytearray(b)
    for x in m['changes']:
        o=x['offset'];allowed.update([o,o+1]);restored[o:o+2]=x['old'].to_bytes(2,'little')
    restored[-4:]=bytes.fromhex(m['crc_before'])
    check(bytes(restored)==a and all(i in allowed for i,(u,v) in enumerate(zip(a,b)) if u!=v),'restore / allowlist')
    check(unpack(b,definition(),False)['tables']==d['tables'],'decode mismatch')
    dest=folder/'candidate.bin'
    put(dest,b)
    check(unpack(dest.read_bytes(),definition(),False)['tables']==d['tables'],'disk verification')
    put(folder/'restored.bin',bytes(restored))
    put(folder/'approval.json',encode(dict(review=review,verified=True)))
    return m



def xdf():
    """LAB1-only scalar XDF. Axes appear in titles and in the companion layout."""
    root=ET.Element('XDFFORMAT',version='1.60')
    add=ET.SubElement
    header=add(root,'XDFHEADER')
    add(header,'fileversion').text='1'
    add(header,'deftitle').text='VVL LAB1 offline scalar fixture only'
    add(header,'BASEOFFSET',offset='0',subtract='0')
    add(header,'DEFAULTS',datasizeinbits='16',sigdigits='3',outputtype='1',signed='0',lsbfirst='1',float='0')
    add(header,'REGION',type='0xFFFFFFFF',startaddress='0x0',size=hex(len(pack(stock()))),regionflags='0x0',name='LAB1',desc='Synthetic')
    d=stock()
    for k,i,o,_,_ in cells(d):
        t=d['tables'][k]
        node=add(root,'XDFCONSTANT',uniqueid=hex(o),flags='0x0')
        coordinate=f'{LOAD[i//7]} kPa {RPM[i%7]} rpm' if t['y'] else f'{LOAD[i]} kPa'
        add(node,'title').text=f'LAB1 {k} {coordinate}'
        add(node,'EMBEDDEDDATA',mmedaddress=hex(o),mmedelementsizebits='16',mmedmajorstridebits='0',mmedminorstridebits='0',mmedtypeflags='0x02')
        for field,value in dict(units=t['unit'],decimalpl=3,minimum=t['min'],maximum=t['max'],datatype=0,unittype=0).items():
            add(node,field).text=str(value)
        add(node,'DALINK',index='0')
        add(add(node,'MATH',equation='X*'+str(t['scale'])),'VAR',id='X')
    ET.indent(root)
    return ET.tostring(root)
def import_pair(b,xml,edited=False):
    check(xml==xdf(),'Unverified XDF identity or spans')
    stock_bytes=pack(stock())
    unpack(stock_bytes,definition())
    check(len(b)==len(stock_bytes) and b[:8]==stock_bytes[:8],'OS or length')
    if not edited:check(b==stock_bytes,'wrong original')
    check(b[-4:]==stock_bytes[-4:] or int.from_bytes(b[-4:],'little')==zlib.crc32(b[:-4]),'foreign checksum')
    d=stock();occupied=set()
    for node,(k,i,o,_,_) in zip(ET.fromstring(xml).findall('XDFCONSTANT'),cells(d),strict=True):
        address=int(node.find('EMBEDDEDDATA').get('mmedaddress'),16)
        check(address==o and not {o,o+1}&occupied and 8<=o<len(b)-5,'overlap or span')
        occupied.update([o,o+1])
        d['tables'][k]['raw'][i]=int.from_bytes(b[o:o+2],'little')
    check(pack(validate(d))[:-4]==b[:-4],'round trip')
    return d
def take_pair(project,i,b,xml,edited):
    d=import_pair(b,xml,edited)
    check(sha(xml)==sha(xdf()),'XDF identity')
    project.blob(xml)
    q=dict(project.get(i),tables=d['tables'])
    j=project.save('tune',q,i,b)
    project.save('import receipt',dict(xdf=sha(xml),image=sha(b),edited=edited,crc_recomputed_in_memory=True),j)
    return j


