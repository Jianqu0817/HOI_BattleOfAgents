"""Root-only41 subset then last/all group-plan unassign -> normal child-target assign.

No injection, country switch, clock, save, UI or provider. Unknown original Post
or an unexpected registration change stops without retry, inverse or ID recreation.
"""
import argparse,json,uuid
from pathlib import Path
import native_plan_chain_assignment as a

def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
def run_cycle(game,output,tag,group,root,*,subset=None):
    output=Path(output)
    if output.exists():raise ValueError('output exists; reconcile original journals rather than replaying')
    output.mkdir(parents=True);prefix='chain41.'+uuid.uuid4().hex[:10]
    current=a.collect(game,tag,request_prefix=prefix+'.before');original=a.state(current,tag);date=original['orders']['date_raw'];g,graph,nodes=a.chain(original,group,root)
    members=g['member_handles']
    if any(set(n['assigned_unit_handles'])!=set(members)for n in nodes):raise ValueError('four-phase consumer requires fresh full-member source/child sample')
    selected=subset or members[:1]
    if not selected or len(set(selected))!=len(selected)or not set(selected)<=set(members):raise ValueError('explicit own subset required')
    aux=next(n for n in graph['orders']if n['is_auxiliary']);ids=dict(root_order_id=root,auxiliary_order_id=aux['order_id'],arrow_order_id=nodes[1]['order_id'],endpoint_order_id=nodes[2]['order_id'])
    write(output/'before.json',current);write(output/'existing_order_ids.json',ids)
    def target(units,ident=None):
        value=dict(group_handle=group,root_order_id=root,unit_handles=units)
        if ident is not None:value['target_order_id']=ident
        return value
    phases=[(a.UNASSIGN,target(selected)),(a.ASSIGN,target(selected,ids['arrow_order_id'])),(a.UNASSIGN,target(members)),(a.ASSIGN,target(members,ids['endpoint_order_id']))]
    checks=[]
    for index,(kind,value)in enumerate(phases,1):
        phase=output/str(index);phase.mkdir();args=a.bind(kind,value,current,tag,date);write(phase/'args.json',args)
        op,wire=a.payload(tag,kind,args,build=True);receipt=game.call(op,wire,request_id=prefix+f'.{index}.build');write(phase/'build.json',receipt)
        if receipt.get('operation')!=a.OPERATION or receipt.get('constructed_verified')is not True or receipt.get('can_execute')is not True or receipt.get('posted')is not False:raise RuntimeError('normal Ctor/Can build failed; no Post')
        unchanged=a.collect(game,tag,request_prefix=prefix+f'.{index}.after_build');write(phase/'after_build.json',unchanged);a.baseline(kind,args,a.state(unchanged,tag,date))
        op,wire=a.payload(tag,kind,args);receipt=game.call(op,wire,request_id=prefix+f'.{index}.post');write(phase/'post.json',receipt)
        if receipt.get('operation')!=a.OPERATION or receipt.get('posted')is not True or receipt.get('queue_accepted')is not True:raise RuntimeError('unknown original Post; reconcile original journal, no retry or automatic inverse')
        current=a.collect(game,tag,request_prefix=prefix+f'.{index}.after');write(phase/'after.json',current)
        state=a.state(current,tag,date)
        if not a.effect(kind,args,state):raise RuntimeError('normal full-chain effect/registration differs; retain original journal, no raw restoration or ID recreation')
        checks.append(dict(phase=index,kind=kind,whole_chain_effect_verified=True,same_instances=True,assigned_count=len(a.chain(state,group,root)[2][0]['assigned_unit_handles'])))
    if a.state(current,tag,date)!=original:raise RuntimeError('complete original source/organization/unit-path snapshot not restored')
    report=dict(accepted=True,pid=game.pid,creation_time=game.creation_time,country=tag,date_raw=date,group_handle=group,existing_order_ids=ids,subset=selected,phases=checks,last_all_empty_same_registration=True,original_full_snapshot_restored=True,clock_steps=0,provider_calls=0,request_prefix=prefix)
    write(output/'live_acceptance.json',report);return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pid',type=int,required=True);p.add_argument('--creation-time',type=int,required=True);p.add_argument('--country',default='ITA');p.add_argument('--group-handle',required=True);p.add_argument('--root-order-id',type=int,required=True);p.add_argument('--subset-handles',nargs='+');p.add_argument('--output',type=Path,required=True);p.add_argument('--execute',action='store_true');x=p.parse_args()
    if not x.execute:p.error('--execute required for four normal Posts')
    if x.output.exists():p.error('output exists; do not replay')
    from native_game import NativeGame
    game=NativeGame(x.pid,x.output/'rpc_requests')
    if game.creation_time!=x.creation_time:raise ValueError('process lifetime mismatch')
    print(json.dumps(run_cycle(game,x.output,x.country,x.group_handle,x.root_order_id,subset=x.subset_handles),ensure_ascii=False))
if __name__=='__main__':main()
