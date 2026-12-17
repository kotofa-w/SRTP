"""Post-hoc sensitivity of the two near-threshold primary comparisons, not a new denominator."""
import argparse,csv,json,sys
from concurrent.futures import ProcessPoolExecutor
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path

loader=spec_from_file_location('srtp_phase2_study',Path(__file__).with_name('check-lekiwi-effector-study.py'))
study=module_from_spec(loader);sys.modules[loader.name]=study;loader.loader.exec_module(study)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--baseline',required=True,type=Path);p.add_argument('--jobs',type=int,default=3);a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    with a.baseline.open(encoding='utf-8') as stream:
        data={}
        for row in csv.DictReader(stream):
            if row['run_group']=='matched_grid':data.setdefault(row['id'],{})[row['variant']]=row
    IDs=sorted(i for i,d in data.items() if d['rigid_flat']['strict_success']!=d['spring_nominal']['strict_success'])
    assert len(IDs)==2 and all(i.startswith('g-15_') and i.endswith('_s60') for i in IDs),IDs
    wanted=[s for s in study.designs(False)[0] if s.id in IDs];ref=study.stock_reference(a.output/'generated-models'/'reference')
    tasks=[(v,wanted,a.output/'generated-models'/f'{v}-{t}',ref,t,'post_hoc_boundary') for v in ('rigid_flat','spring_nominal') for t in (.001,.0005,.00025)]
    with ProcessPoolExecutor(max_workers=max(1,a.jobs)) as pool:
        jobs=list(pool.map(study.worker,tasks))
    out={i:{} for i in IDs}
    for variant,_,rows,_,_ in jobs:
        for item in rows:
            x=item['id'];q=out[x].setdefault(variant,{})
            q[str(item['dt_ms'])]={k:item[k] for k in ('forward_mm','lateral_mm','strict_success','outcome','normal_force_peak_n')}
            if item['dt_ms']==1.:
                primary=data[x][variant]
                assert abs(item['forward_mm']-float(primary['forward_mm']))<1e-8
                assert abs(item['normal_force_peak_n']-float(primary['normal_force_peak_n']))<1e-8
                assert item['strict_success']==(primary['strict_success']=='True')
    study.write(a.output/'threshold_readback.json',{'scope':'Post-hoc numerical sensitivity of near-threshold changes. Excluded from primary counts.',
                'runtime_script_sha256':study.hash_at(__file__),'baseline_sha256':study.hash_at(a.baseline),
                'base_1ms_reproduced':True,'differing_main_cases':out})
    print(json.dumps(out,ensure_ascii=False))

if __name__=='__main__':main()
