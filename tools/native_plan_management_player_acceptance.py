"""Root-only one fresh formal40 player phase using the common E/F runner.

Prepare source/child normally with35/38 outside this entry. A failed phase must
be reconciled from its original journals, never replayed with a new output.
"""
import argparse,json
from pathlib import Path
import native_plan_management_actions as actions
from native_army_ef_acceptance import run_fixture

def run_phase(game,output,tags,matching_save,save_dir,*,country,group_handle,root_order_id,mode,desired,unit_handles=None,matching_parsed_save=None):
    if mode not in ('assignment','execution')or type(desired)is not bool:raise ValueError('explicit management mode/desired boolean required')
    target=dict(group_handle=group_handle,root_order_id=root_order_id)
    if mode=='assignment':
        if not unit_handles:raise ValueError('explicit own unit_handles subset required')
        target.update(unit_handles=unit_handles,assigned=desired);kind=actions.ASSIGN
    else:
        if unit_handles:raise ValueError('execution has no unit selection')
        target.update(enabled=desired);kind=actions.EXECUTE
    proposal=dict(country=country,type=kind,args=target)
    return run_fixture(game,output,tags,proposal,matching_save,save_dir,matching_parsed_save=matching_parsed_save,fixture_label='manual-plan-management40')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pid',type=int,required=True);p.add_argument('--creation-time',type=int,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--matching-save',type=Path,required=True);p.add_argument('--parsed-cache',type=Path,required=True);p.add_argument('--save-dir',type=Path,required=True);p.add_argument('--participants',default='GER,ITA');p.add_argument('--country',default='ITA');p.add_argument('--group-handle',required=True);p.add_argument('--root-order-id',type=int,required=True);p.add_argument('--mode',choices=['assignment','execution'],required=True);p.add_argument('--desired',choices=['true','false'],required=True);p.add_argument('--unit-handles',nargs='+');p.add_argument('--execute',action='store_true');a=p.parse_args()
    if not a.execute:p.error('--execute required: one normal Post, clock1h, verifiedsave and both audits')
    if a.output.exists():p.error('output exists; reconcile prior phase rather than replaying')
    from native_game import NativeGame
    g=NativeGame(a.pid,a.output/'rpc_requests')
    if g.creation_time!=a.creation_time:raise ValueError('process lifetime mismatch')
    cache=json.loads(a.parsed_cache.read_text(encoding='utf8'))
    if set(cache)!={'source_path','parsed'}:cache=dict(source_path=str(a.matching_save),parsed=cache)
    report=run_phase(g,a.output,a.participants.split(','),a.matching_save,a.save_dir,country=a.country,group_handle=a.group_handle,root_order_id=a.root_order_id,mode=a.mode,desired=a.desired=='true',unit_handles=a.unit_handles,matching_parsed_save=cache)
    print(json.dumps(dict(accepted=report['accepted'],kind=report['kind'],save=report['save'],parsed_cache=report['parsed_cache']),ensure_ascii=False))
if __name__=='__main__':main()
