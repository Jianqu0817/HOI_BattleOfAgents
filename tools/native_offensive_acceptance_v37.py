"""One explicit native offensive Create -> independent IDs -> exact auxiliary Delete.

Root/game owner only: no injection, UI, country switch, clock, save or provider.
A fresh output directory is mandatory; unknown outcomes are never retried here.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import uuid
import native_offensive_plans_v37 as plans

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
def _build(receipt):
    if receipt.get('operation')!=plans.OPERATION or receipt.get('constructed_verified')is not True or receipt.get('can_execute')is not True or receipt.get('posted')is not False:raise RuntimeError('normal offensive build did not verify non-posted executability')
def _post(receipt):
    if receipt.get('operation')!=plans.OPERATION or receipt.get('queue_accepted')is not True or receipt.get('posted')is not True:raise RuntimeError('normal offensive queue outcome not acknowledged; reconcile original journal, do not resend')
def run_cycle(game,output,country,group_handle,parent_order_id,*,province_id=None):
    output=Path(output)
    if output.exists():raise ValueError('output already exists; reconcile its original requests rather than replaying')
    output.mkdir(parents=True);prefix='off37.'+uuid.uuid4().hex[:10]
    before=plans.collect(game,country,request_prefix=prefix+'.before');current=plans.state(before,country);date=current['orders']['date_raw'];write(output/'before.json',before)
    query=plans.targets_payload(current,country,group_handle,parent_order_id);targets=game.call(plans.OPERATION,query,request_id=prefix+'.targets');write(output/'targets.json',targets)
    choices=targets.get('targets',[])
    if province_id is None:
        if not choices:raise RuntimeError('no normally qualified adjacent land target; no command constructed')
        province_id=choices[0]['province_ids'][0]
    target={'group_handle':group_handle,'parent_order_id':parent_order_id,'province_ids':[province_id]}
    args=plans.bind(plans.CREATE,target,before,country,date,targets=targets);write(output/'create_args.json',args)
    operation,wire=plans.payload(country,plans.CREATE,args,build=True);built=game.call(operation,wire,request_id=prefix+'.create.build');write(output/'create_build.json',built);_build(built)
    unchanged=plans.collect(game,country,request_prefix=prefix+'.after_build');write(output/'after_build.json',unchanged);plans.baseline(plans.CREATE,args,plans.state(unchanged,country,date))
    operation,wire=plans.payload(country,plans.CREATE,args);receipt=game.call(operation,wire,request_id=prefix+'.create.post');write(output/'create_post.json',receipt);_post(receipt)
    created=plans.collect(game,country,request_prefix=prefix+'.created');write(output/'after_create.json',created);after=plans.state(created,country,date);identities=plans.created_graph(args,after)
    if identities is None or not plans.effect(plans.CREATE,args,after):raise RuntimeError('independent new child graph/effect not verified; retain journals and do not repeat Post')
    write(output/'created_ids.json',identities)
    delete=plans.bind(plans.DELETE,dict(group_handle=group_handle,parent_order_id=parent_order_id,auxiliary_order_id=identities['auxiliary_order_id']),created,country,date);write(output/'delete_args.json',delete)
    operation,wire=plans.payload(country,plans.DELETE,delete,build=True);built=game.call(operation,wire,request_id=prefix+'.delete.build');write(output/'delete_build.json',built);_build(built)
    stable=plans.collect(game,country,request_prefix=prefix+'.before_delete');write(output/'before_delete.json',stable);plans.baseline(plans.DELETE,delete,plans.state(stable,country,date))
    operation,wire=plans.payload(country,plans.DELETE,delete);receipt=game.call(operation,wire,request_id=prefix+'.delete.post');write(output/'delete_post.json',receipt);_post(receipt)
    restored=plans.collect(game,country,request_prefix=prefix+'.restored');write(output/'restored.json',restored);final=plans.state(restored,country,date)
    if not plans.effect(plans.DELETE,delete,final)or final!=current:raise RuntimeError('normal child Delete did not restore complete original source/army/units; preserve original journals')
    report=dict(accepted=True,pid=game.pid,creation_time=game.creation_time,country=country,date_raw=date,group_handle=group_handle,parent_order_id=parent_order_id,province_ids=[province_id],created_ids=identities,normal_child_graph_restored=True,parent_front_retained=True,provider_calls=0,clock_steps=0,id_counter_rolled_back=False,request_prefix=prefix)
    write(output/'live_acceptance.json',report);return report

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--pid',type=int,required=True);parser.add_argument('--creation-time',type=int,required=True);parser.add_argument('--country',default='ITA');parser.add_argument('--group-handle',required=True);parser.add_argument('--parent-order-id',type=int,required=True);parser.add_argument('--province-id',type=int);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    if not args.execute:parser.error('--execute is required; this fixture performs one Create and one Delete')
    if args.output.exists():parser.error('output already exists; do not replay an earlier cycle')
    from native_game import NativeGame
    game=NativeGame(args.pid,args.output/'rpc_requests')
    if game.creation_time!=args.creation_time:raise RuntimeError('process lifetime differs; old process identities must not be reused')
    # NativeGame creates its journal lazily, so the fresh-output guard still applies.
    report=run_cycle(game,args.output,args.country,args.group_handle,args.parent_order_id,province_id=args.province_id);print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
