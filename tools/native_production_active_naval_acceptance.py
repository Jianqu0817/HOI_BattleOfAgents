"""Prepared-source active19 two-phase player acceptance; only Root runs --execute."""
import argparse,json
from pathlib import Path
import native_production_active_naval_actions as a
from native_production_acceptance import _write,run_fixture as _fixture

def run_fixture(*args,**kwargs):return _fixture(*args,**kwargs,_active19=True)

def run_active_naval_lifecycle(game,output,tags,line_handle,target_variant,matching_save,save_dir,*,step_hours=1,map_context=None,matching_parsed_save=None,player='ITA'):
    from native_production_lifecycle import _handle
    line_handle=_handle(line_handle,57,'line');target_variant=_handle(target_variant,70,'target')
    output=Path(output)
    if output.exists():raise ValueError('output exists; reconcile original phase journals, never replay')
    output.mkdir(parents=True);reports=[];cache=matching_parsed_save
    for i,(kind,args) in enumerate([(a.MODEL,dict(line_handle=line_handle,target_variant_handle=target_variant)),(a.REMOVE,dict(line_handle=line_handle))],1):
        report=run_fixture(game,output/str(i),tags,dict(country=player,type=kind,args=args),matching_save,save_dir,step_hours=step_hours,map_context=map_context,matching_parsed_save=cache)
        reports.append(report)
        if not report['accepted']:raise RuntimeError('phase failed; no following phase started')
        matching_save=report['save']['path'];cache=json.loads(Path(report['parsed_cache']).read_text(encoding='utf-8'))
        if set(cache)!={'source_path','parsed'}:cache={'source_path':str(matching_save),'parsed':cache}
    result=dict(accepted=True,provider_calls=0,line_handle=line_handle,phases=reports,save=reports[-1]['save'],parsed_cache=reports[-1]['parsed_cache'],donor_restoration='owned by live operator; not performed here')
    _write(output/'live_acceptance.json',result);return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('output','matching-save','save-dir'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--parsed-cache',type=Path);p.add_argument('--line-handle',required=True);p.add_argument('--target-variant',required=True)
    p.add_argument('--player',default='ITA');p.add_argument('--participants',default='GER,ITA');p.add_argument('--pid',type=int);p.add_argument('--journal',type=Path);p.add_argument('--step-hours',type=int,default=1);p.add_argument('--execute',action='store_true')
    args=p.parse_args()
    if not args.execute:print(json.dumps(dict(executed=False,provider_calls=0,line_handle=args.line_handle,target_variant=args.target_variant)));return
    if not args.pid:p.error('--execute requires current verified private PID')
    if args.output.exists():p.error('output already exists; reconcile original journals')
    from native_game import NativeGame
    cache=json.loads(args.parsed_cache.read_text(encoding='utf-8'))if args.parsed_cache else None
    if cache is not None and set(cache)!={'source_path','parsed'}:cache={'source_path':str(args.matching_save),'parsed':cache}
    game=NativeGame(args.pid,args.journal or args.output.with_name(args.output.name+'.rpc_requests'))
    result=run_active_naval_lifecycle(game,args.output,args.participants.split(','),args.line_handle,args.target_variant,args.matching_save,args.save_dir,step_hours=args.step_hours,matching_parsed_save=cache,player=args.player)
    print(json.dumps(dict(accepted=result['accepted'],save=result['save'],provider_calls=0)))
if __name__=='__main__':main()
