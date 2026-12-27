"""Independent synthetic electronics contract; not an OEM or measured factory."""
import csv,io,json
from pathlib import Path
from industrial_twin.universal_requirements import FIELDS
ROOT=Path(__file__).resolve().parents[1]

def requirements():
    rows={k:[] for k in FIELDS}
    def add(k,*values):
        assert len(values)==len(FIELDS[k].split()),(k,values)
        rows[k].append(values)
    for pid,name,w,d,workers in [('pcb','PCB fabrication',42,28,10),('smt','Surface mount assembly',48,30,14),('case','Enclosure fabrication',36,24,8),('power','Power module manufacturing',32,24,8),('final','Final electronics assembly',44,30,14),('qa','System test and packing',38,26,10),('dc','Distribution center',32,22,5)]:
        add('plants',pid,name,workers,16,w,d)
    for mid,name in [('laminate','PCB laminate blank'),('copper','Copper process kit'),('etched','Etched board'),('drilled','Drilled board'),('pcb','Finished bare PCB'),('components','SMT component kit'),('paste','Solder paste dose'),('printed','Paste printed PCB'),('placed','Populated PCB'),('reflowed','Reflowed PCBA'),('pcba','Inspected PCBA'),('sheet','Aluminium blank'),('formed','Formed enclosure'),('case','Finished enclosure'),('powerkit','Power parts kit'),('powerpre','Assembled power module'),('power','Tested power module'),('fasteners','Final assembly kit'),('unit','Assembled controller'),('tested','Tested controller'),('carton','Packaging kit'),('packed','Packed controller')]:add('materials',mid,name)
    stock={('pcb','laminate'):160,('pcb','copper'):160,('smt','components'):160,('smt','paste'):160,('case','sheet'):160,('power','powerkit'):160,('final','fasteners'):160,('qa','carton'):160}
    declared=set()
    def store(p,m):
        if (p,m) not in declared:
            declared.add((p,m));add('storage',p,m,'main',240,stock.get((p,m),0))
    def op(s,p,kind,out,ins,minutes,slots,workers,kw,dims,reject=0):
        store(p,out)
        add('operations',s,s.replace('-',' ').title(),p,kind,out,'main',minutes,slots,workers,kw,False,reject,'','',*dims)
        for m,n in ins.items():store(p,m);add('recipe',s,m,'main',n)
    op('etch','pcb','pcb_etch','etched',{'laminate':1,'copper':1},12,2,1,5,(3,2,2))
    op('drill','pcb','pcb_drill','drilled',{'etched':1},8,2,1,3,(2,2,2))
    op('board-inspect','pcb','aoi','pcb',{'drilled':1},5,2,1,1,(2,1.5,2),1)
    op('paste-print','smt','smt_printer','printed',{'pcb':1,'paste':1},5,2,1,2,(2,2,2))
    op('pick-place','smt','smt_placer','placed',{'printed':1,'components':1},8,3,1,4,(3,2,2))
    op('reflow','smt','reflow_oven','reflowed',{'placed':1},10,2,1,10,(5,2,2))
    op('pcba-inspect','smt','aoi','pcba',{'reflowed':1},5,2,1,2,(2,1.5,2),2)
    op('form-case','case','press_brake','formed',{'sheet':1},10,2,1,4,(3,2,2))
    op('finish-case','case','cnc','case',{'formed':1},12,2,1,4,(3,3,2),1)
    op('build-power','power','bench','powerpre',{'powerkit':1},12,2,1,1,(2,2,1.5))
    op('test-power','power','electronics_tester','power',{'powerpre':1},8,2,1,2,(2,2,2),1)
    op('join-controller','final','bench','unit',{'pcba':1,'case':1,'power':1,'fasteners':1},15,3,2,2,(3,2,2))
    op('functional-test','qa','electronics_tester','tested',{'unit':1},10,3,1,3,(2,2,2),3)
    op('pack-controller','qa','packaging_cell','packed',{'tested':1,'carton':1},5,2,1,1,(3,2,2))
    for a,b,m in [('pcb','smt','pcb'),('smt','final','pcba'),('case','final','case'),('power','final','power'),('final','qa','unit'),('qa','dc','packed')]:
        store(a,m);store(b,m);add('routes',f'{a}-{b}',f'{a} to {b}',a,'main',b,'main',m,30,30,20,2,12)
    for i,(p,m) in enumerate(stock):add('suppliers',f'supply-{i+1}',f'{m} supply',p,m,'main',120,120,50,160,8 if m not in ('components','powerkit') else 24)
    add('demand','retail','dc','packed','main',50)
    sheets={}
    for k,header in FIELDS.items():
        f=io.StringIO();w=csv.writer(f,delimiter='\t',lineterminator='\n');w.writerow(header.split());w.writerows(rows[k]);sheets[k]=f.getvalue()
    settings=dict(name='Electronics controller manufacturing — synthetic reference',days=5,seed=197,electricity_eur_kwh=.22,labor_eur_hour=32,traceability=True,detail_playback=True)
    return sheets,settings

if __name__=='__main__':
    sheets,settings=requirements();out=ROOT/'verification_v197'/'worksheets';out.mkdir(parents=True,exist_ok=True)
    for k,v in sheets.items():(out/(k+'.tsv')).write_text(v)
    (out/'settings.json').write_text(json.dumps(settings,indent=2))
