"""Root-only39 normal subset roundtrip or whole offensive execution/stop roundtrip."""
import argparse,copy,json,uuid
from pathlib import Path
import native_plan_management as a

def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
def run_cycle(game,output,tag,group,root,mode,*,unit_handles=None):
    output=Path(output)
    if output.exists():raise ValueError('output exists; reconcile old requests rather than replaying')
    if mode not in ('assignment','execution'):raise ValueError('unknown cycle')
    output.mkdir(parents=True);prefix='plan39.'+uuid.uuid4().hex[:10]
    before=a.collect(game,tag,request_prefix=prefix+'.before');original=a.state(before,tag);date=original['orders']['date_raw'];write(output/'before.json',before)
    g,graph,nodes=a._graph(original,group,root,leaf_only=mode=='assignment')
    if mode=='assignment':
        units=unit_handles or nodes[0]['assigned_unit_handles'][:1]
        if not units:raise ValueError('requires existing assigned own subset for unassign/restore')
        targets=[(a.ASSIGN,dict(group_handle=group,root_order_id=root,unit_handles=units,assigned=False)),(a.ASSIGN,dict(group_handle=group,root_order_id=root,unit_handles=units,assigned=True))]
    else:
        if any(n['executing']for n in nodes):raise ValueError('execution cycle requires initially stopped normal graph')
        targets=[(a.EXECUTE,dict(group_handle=group,root_order_id=root,enabled=True)),(a.EXECUTE,dict(group_handle=group,root_order_id=root,enabled=False))]
    current=before
    for index,(kind,target)in enumerate(targets,1):
        phase=output/str(index);phase.mkdir();args=a.bind(kind,target,current,tag,date);write(phase/'args.json',args)
        op,wire=a.payload(tag,kind,args,build=True);built=game.call(op,wire,request_id=prefix+f'.{index}.build');write(phase/'build.json',built)
        if built.get('operation')!=a.OPERATION or built.get('constructed_verified')is not True or built.get('can_execute')is not True or built.get('posted')is not False:raise RuntimeError('normal build did not verify; no Post')
        unchanged=a.collect(game,tag,request_prefix=prefix+f'.{index}.after_build');write(phase/'after_build.json',unchanged);a.baseline(kind,args,a.state(unchanged,tag,date))
        op,wire=a.payload(tag,kind,args);posted=game.call(op,wire,request_id=prefix+f'.{index}.post');write(phase/'post.json',posted)
        if posted.get('operation')!=a.OPERATION or posted.get('queue_accepted')is not True or posted.get('posted')is not True:raise RuntimeError('unknown normal Post outcome; reconcile original journal, do not retry or auto-cleanup')
        current=a.collect(game,tag,request_prefix=prefix+f'.{index}.after');write(phase/'after.json',current)
        if not a.effect(kind,args,a.state(current,tag,date)):raise RuntimeError('full independent source/organization/unit-path effect differs; preserve original Post, no retry')
    expected=copy.deepcopy(original)
    if mode=='execution':
        for n in a._graph(expected,group,root,leaf_only=False)[2]:
            if n['execution_activation_date_raw']==a.UNSET_ACTIVATION_DATE_RAW:n['execution_activation_date_raw']=date
    if a.state(current,tag,date)!=expected:raise RuntimeError('normal inverse differs from full source/organization/unit-path contract')
    report=dict(accepted=True,pid=game.pid,creation_time=game.creation_time,date_raw=date,country=tag,mode=mode,group_handle=group,root_order_id=root,normal_inverse_full_snapshot_verified=True,original_full_snapshot_restored=a.state(current,tag,date)==original,activation_dates_rolled_back=False,clock_steps=0,provider_calls=0,request_prefix=prefix)
    write(output/'live_acceptance.json',report);return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pid',type=int,required=True);p.add_argument('--creation-time',type=int,required=True);p.add_argument('--country',default='ITA');p.add_argument('--group-handle',required=True);p.add_argument('--root-order-id',type=int,required=True);p.add_argument('--mode',choices=['assignment','execution'],required=True);p.add_argument('--unit-handles',nargs='+');p.add_argument('--output',type=Path,required=True);p.add_argument('--execute',action='store_true');x=p.parse_args()
    if not x.execute:p.error('--execute required for two normal Posts')
    if x.output.exists():p.error('output exists; do not replay')
    from native_game import NativeGame
    game=NativeGame(x.pid,x.output/'rpc_requests')
    if game.creation_time!=x.creation_time:raise ValueError('process lifetime mismatch')
    print(json.dumps(run_cycle(game,x.output,x.country,x.group_handle,x.root_order_id,x.mode,unit_handles=x.unit_handles),ensure_ascii=False))
if __name__=='__main__':main()
