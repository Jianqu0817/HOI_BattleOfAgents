"""Manual logistics player-chain fixture; only the live owner executes it."""
import argparse,json
from pathlib import Path
import native_logistics_construction_actions as domain
from native_army_ef_acceptance import run_fixture as _run,finish_fixture_postprocessing as _finish

def run_fixture(game,output,tags,proposal,matching_save,save_dir,**kwargs):
    return _run(game,output,tags,proposal,matching_save,save_dir,domain_module=domain,fixture_label='manual-logistics-construction',**kwargs)
def finish_fixture_postprocessing(game,output,**kwargs):
    return _finish(game,output,domain_module=domain,fixture_label='manual-logistics-construction',**kwargs)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--proposal-file',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--matching-save',type=Path,required=True);p.add_argument('--save-dir',type=Path,required=True)
    p.add_argument('--parsed-cache',type=Path);p.add_argument('--participants',default='GER,ITA');p.add_argument('--pid',type=int)
    p.add_argument('--step-hours',type=int,default=1);p.add_argument('--execute',action='store_true');args=p.parse_args()
    proposal=json.loads(args.proposal_file.read_text(encoding='utf-8'))
    if not args.execute:print(json.dumps({'executed':False,'proposal':proposal}));return
    if not args.pid:p.error('--execute requires the verified private PID')
    from native_game import NativeGame
    game=NativeGame(args.pid,args.output/'rpc_requests')
    cache=json.loads(args.parsed_cache.read_text(encoding='utf-8'))if args.parsed_cache else None
    if cache is not None and set(cache)!={'source_path','parsed'}:cache={'source_path':str(args.matching_save),'parsed':cache}
    result=run_fixture(game,args.output,args.participants.split(','),proposal,args.matching_save,args.save_dir,step_hours=args.step_hours,matching_parsed_save=cache)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
