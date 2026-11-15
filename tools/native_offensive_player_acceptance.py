"""Root-only formal38 two-phase player fixture; never retry a failed phase.

Uses the common E/F runner for fresh capture, proposal revision, seal, turn,
verified save, recapture and both audits. Does not inject or clean up source front.
"""
from pathlib import Path
import argparse,json
from native_army_ef_acceptance import run_fixture
import native_offensive_actions as offensive

def run_cycle(game,output,tags,matching_save,save_dir,*,group_handle,parent_order_id,province_id,matching_parsed_save):
    output=Path(output)
    if output.exists():raise ValueError('output exists; reconcile original phase, never replay this cycle')
    output.mkdir(parents=True)
    def persist(name,value):(output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
    target=dict(group_handle=group_handle,parent_order_id=parent_order_id,province_ids=[province_id])
    proposal=dict(country='ITA',type=offensive.CREATE,args=target)
    first=run_fixture(game,output/'1',tags,proposal,matching_save,save_dir,matching_parsed_save=matching_parsed_save,fixture_label='manual-offensive38')
    if first.get('accepted')is not True:raise RuntimeError('Create phase not accepted; preserve original journals, no automatic retry/delete')
    effects=[r for r in first['effects']if r.get('kind')==offensive.CREATE]
    if len(effects)!=1:raise RuntimeError('one independently verified Create instance mapping required')
    ids=effects[0].get('created_order_ids')
    if not isinstance(ids,dict)or set(ids)!={'auxiliary_order_id','arrow_order_id','endpoint_order_id'}or len(set(ids.values()))!=3 or any(type(v)is not int or v<=0 for v in ids.values()):raise RuntimeError('actual Create instance mapping absent; stop without Delete')
    persist('created_order_ids.json',ids)
    # Phase2 uses only the new phase1 verified save and its exact matching cache.
    cache=json.loads(Path(first['parsed_cache']).read_text(encoding='utf8'))
    if set(cache)!={'source_path','parsed'}:cache=dict(source_path=first['save']['path'],parsed=cache)
    target=dict(group_handle=group_handle,parent_order_id=parent_order_id,auxiliary_order_id=ids['auxiliary_order_id'])
    second=run_fixture(game,output/'2',tags,dict(country='ITA',type=offensive.DELETE,args=target),first['save']['path'],save_dir,matching_parsed_save=cache,fixture_label='manual-offensive38')
    report=dict(accepted=second.get('accepted')is True,created_order_ids=ids,parent_order_id=parent_order_id,group_handle=group_handle,parent_front_retained=True,provider_calls=0,phases=[first,second],save=second['save'],parsed_cache=second['parsed_cache'])
    persist('live_acceptance.json',report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid',type=int,required=True);p.add_argument('--creation-time',type=int,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--matching-save',type=Path,required=True);p.add_argument('--parsed-cache',type=Path,required=True);p.add_argument('--save-dir',type=Path,required=True)
    p.add_argument('--participants',default='GER,ITA');p.add_argument('--group-handle',required=True);p.add_argument('--parent-order-id',type=int,required=True);p.add_argument('--province-id',type=int,required=True);p.add_argument('--execute',action='store_true')
    a=p.parse_args()
    if not a.execute:p.error('--execute required: performs Create and Delete, each with normal clock/save')
    if a.output.exists():p.error('output exists; do not replay a prior cycle')
    from native_game import NativeGame
    g=NativeGame(a.pid,a.output/'rpc_requests')
    if g.creation_time!=a.creation_time:raise ValueError('process lifetime mismatch')
    cache=json.loads(a.parsed_cache.read_text(encoding='utf8'))
    if set(cache)!={'source_path','parsed'}:cache=dict(source_path=str(a.matching_save),parsed=cache)
    report=run_cycle(g,a.output,a.participants.split(','),a.matching_save,a.save_dir,group_handle=a.group_handle,parent_order_id=a.parent_order_id,province_id=a.province_id,matching_parsed_save=cache)
    print(json.dumps(dict(accepted=report['accepted'],created_order_ids=report['created_order_ids'],save=report['save'],parsed_cache=report['parsed_cache']),ensure_ascii=False))
if __name__=='__main__':main()
