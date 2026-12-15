"""Explicit manual production17 acceptance fixture; no model provider or injection.

Only the actual-game owner runs --execute. A new output directory is required;
unknown outcomes preserve the original request and are never replayed here.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import uuid
from native_acceptance_control import build_player_target as _build_player_target


def _write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')



def run_fixture(game,output,tags,proposal,matching_save,save_dir,*,step_hours=1,map_context=None,matching_parsed_save=None, _active19=False, legacy8=False):
    from native_capture import capture
    from native_proposals import build_player_proposals
    from native_observation import IDENTITY,merge_proposal_candidates,validate_request,to_native_plan
    from native_turn import NativeTurn
    from native_campaign import adapt_result
    from native_proposal_audit import audit_proposal_revision
    from verify_native_campaign import audit_native_execution
    from verify_campaign import Audit
    import native_production_actions_v17 as a
    if legacy8 and _active19:
        raise ValueError('ordinary military and active naval acceptance require distinct backends')
    if legacy8:import native_production_actions as a
    if _active19:import native_production_active_naval_actions as a
    fixture_id="manual-production19" if _active19 else "manual-production8" if legacy8 else "manual-production17"
    output=Path(output)
    if output.exists():raise ValueError('acceptance output already exists; reconcile its original journals instead of replaying')
    kinds=set(a.FIELDS) | ({'production.factories'} if legacy8 else set())
    if not isinstance(proposal,dict)or set(proposal)!={'country','type','args'}or proposal['type']not in kinds or proposal['country']not in tags:raise ValueError('explicit country/type/args production target required')
    output.mkdir(parents=True);kind=proposal['type'];tag=proposal['country']
    flag='native_production_active_naval' if _active19 else 'native_production_lifecycle' if legacy8 else 'native_production_extended'
    flags={'enable_management_actions':True,flag:True}
    capture_args={'map_context':map_context,**flags}
    before=capture(game,tags,output/'capture',fixture_id,1,matching_save_path=matching_save,matching_parsed_save=matching_parsed_save,**capture_args)
    own=before['observations'][tag];raw=before['snapshots'][tag];target={'type':kind,'args':proposal['args']}
    from native_information import frozen_query
    query_rows=[]
    from native_information import _collections
    for collection,values in _collections(own).items():
        if not collection.startswith('native_active_naval_' if _active19 else 'native_production_') or values is None:continue
        for offset in range(0,max(1,len(values)),50):
            query={'collection':collection,'offset':offset,'limit':50}
            query_rows.append({'query':query,'response':frozen_query(own,{k:own[k]for k in IDENTITY},query)})
    _write(output/'frozen_queries.json',query_rows)
    _write(output/'native_proposals/base'/(tag+'.json'),own)
    _write(output/'model_calls'/('native_request_'+tag+'.json'),{'record_kind':'manual_player_fixture','actual_model_call':False,'provider_calls':0,'response':{'proposals':[target]}})
    build_prefix='prod.fixture.'+uuid.uuid4().hex[:8]
    record=_build_player_target(game,before['manifest']['restored_country'],tag,
        lambda:build_player_proposals(game,output,tag,[target],own,request_prefix=build_prefix,
            audit_context={'base_observation':own,'native_snapshot':raw,'map_context':before['map_context']}),
        request_prefix=build_prefix+'.control')
    if len(record['accepted_candidates'])!=1:raise RuntimeError('manual target was not accepted; retain the non-posted build/refusal record')
    revised=merge_proposal_candidates(own,record)
    record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
    _write(output/'native_proposals'/(tag+'.json'),record)
    observations=dict(before['observations']);observations[tag]=revised;requests={}
    for country in tags:
        current=observations[country];request={k:current[k]for k in IDENTITY};request.update(actions=record['accepted_candidates']if country==tag else[],reason='人工原生接口验收 fixture')
        validate_request(request,current);requests[country]=request;_write(output/'requests'/(country+'.json'),request)
    plan=to_native_plan(requests,observations,step_hours=step_hours)
    _write(output/'plan.json',plan)
    native=NativeTurn(game,plan,output/'execution',save_dir=save_dir).run();_write(output/'native_result.json',native)
    parsed_cache=output/'after/parsed_matching_save_private.json'
    after=capture(game,tags,output/'after',fixture_id,2,matching_save_path=native['save']['path'],parsed_save_output=parsed_cache,previous_observations=observations,**capture_args)
    if not parsed_cache.is_file():raise RuntimeError('after capture did not retain its parsed matching-save cache')
    compatibility=adapt_result(native,output/'execution',output,observations,after);_write(output/'compatibility_result.json',compatibility)
    facts=[json.loads(line)for line in(output/'execution/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()if line]
    ids={r['request_id']for r in facts if r['event']=='intent'}|{r['request_id']for r in record['results']if r.get('request_id')}
    journals={rid:json.loads((Path(game.journal)/(rid+'.json')).read_text(encoding='utf-8'))for rid in ids}
    identity={'pid':game.pid,'creation_time':game.creation_time}
    audit=Audit(output)
    audit_proposal_revision(audit,output,revised,raw,journals,identity,fixture_id)
    audit_native_execution(audit,output,output/'execution',plan,native,compatibility,journals,identity,fixture_id,skip_save_bytes=False)
    report={'fixture_source':'manual_target_json','provider_calls':0,'identity':identity,'kind':kind,
        'accepted':all(r['status']=='passed'for r in audit.checks)and all(e['effect_observed_after_clock']for e in native['effects']),
        'audit_checks':audit.checks,'save':native['save'],'parsed_cache':str(parsed_cache.resolve()),'effects':native['effects']}
    _write(output/'live_acceptance.json',report)
    return report


def finish_fixture_postprocessing(game, output, *, matching_parsed_save=None,
                                 after_directory='after_recovered', map_context=None):
    """Finish a completed fixture's capture/audits; never replay action or clock.

    This is for a projection/audit failure after native_result.json was persisted.
    An interrupted or unknown execution must use its original execution recovery.
    """
    from native_capture import capture
    from native_campaign import adapt_result
    from native_proposal_audit import audit_proposal_revision
    from verify_native_campaign import audit_native_execution
    from verify_campaign import Audit
    import native_production_actions_v17 as a
    output=Path(output)
    def read(path):return json.loads(path.read_text(encoding='utf-8'))
    native=read(output/'native_result.json');plan=read(output/'plan.json')
    active19=plan.get('native_production_active_naval')is True
    if active19:import native_production_active_naval_actions as a
    fixture_id='manual-production19'if active19 else'manual-production17'
    identity={'pid':game.pid,'creation_time':game.creation_time}
    if (native.get('status')!='completed' or native.get('save',{}).get('file_verified') is not True
            or any(native.get(k)!=v for k,v in identity.items())):
        raise ValueError('postprocessing requires a completed saved execution from this process lifetime')
    selected=[(row['tag'],action)for row in plan['countries']for action in row['actions']]
    if len(selected)!=1 or selected[0][1]['kind']not in a.FIELDS:
        raise ValueError('one completed production17 fixture action required')
    tag,action=selected[0];kind=action['kind'];tags=[row['tag']for row in plan['countries']]
    record=read(output/'native_proposals'/(tag+'.json'))
    observations=read(output/'capture/observations.json');raw=read(output/'capture/snapshots.json')[tag]
    revised=record['proposed_observation'];observations[tag]=revised
    after_output=output/after_directory
    if(after_output/'capture.json').exists():
        raise ValueError('completed after capture already exists; choose a new explicit recovery directory')
    parsed_cache=after_output/'parsed_matching_save_private.json'
    after=capture(game,tags,after_output,fixture_id,2,
        matching_save_path=native['save']['path'],matching_parsed_save=matching_parsed_save,
        parsed_save_output=parsed_cache,previous_observations=observations,
        map_context=map_context,enable_management_actions=True,**{('native_production_active_naval'if active19 else'native_production_extended'):True})
    compatibility=adapt_result(native,output/'execution',output,observations,after)
    _write(output/'compatibility_result.json',compatibility)
    facts=[json.loads(line)for line in(output/'execution/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()if line]
    ids={r['request_id']for r in facts if r['event']=='intent'}|{r['request_id']for r in record['results']if r.get('request_id')}
    journals={rid:read(Path(game.journal)/(rid+'.json'))for rid in ids}
    audit=Audit(output)
    audit_proposal_revision(audit,output,revised,raw,journals,identity,fixture_id)
    audit_native_execution(audit,output,output/'execution',plan,native,compatibility,journals,identity,
                           fixture_id,skip_save_bytes=False)
    report={'fixture_source':'manual_target_json','provider_calls':0,'identity':identity,'kind':kind,
        'postprocessing_resumed':True,'action_and_clock_replayed':False,
        'accepted':all(r['status']=='passed'for r in audit.checks)and all(e['effect_observed_after_clock']for e in native['effects']),
        'audit_checks':audit.checks,'save':native['save'],'parsed_cache':str(parsed_cache.resolve()),'effects':native['effects']}
    _write(output/'live_acceptance.json',report)
    return report


def run_naval_lifecycle(game,output,tags,first_variant,second_variant,matching_save,save_dir,*,step_hours=1,map_context=None,matching_parsed_save=None,player='ITA'):
    """Three fresh player phases. Stop on any refusal; never replay a phase."""
    import native_production_actions_v17 as a
    from native_production_lifecycle import _handle
    first_variant=_handle(first_variant,70,'first_variant');second_variant=_handle(second_variant,70,'second_variant')
    if first_variant==second_variant:raise ValueError('naval Set requires two distinct owned naval variants')
    output=Path(output)
    if output.exists():raise ValueError('lifecycle output already exists; reconcile original phase records')
    output.mkdir(parents=True);reports=[];created=None;cache=matching_parsed_save
    proposals=[dict(country=player,type=a.ADD,args=dict(target_variant_handle=first_variant,manufacturer_selection='none')),
               dict(country=player,type=a.MODEL,args=dict(target_variant_handle=second_variant)),dict(country=player,type=a.REMOVE,args={})]
    for i,proposal in enumerate(proposals,1):
        if i>1:proposal['args']['line_handle']=created
        report=run_fixture(game,output/str(i),tags,proposal,matching_save,save_dir,step_hours=step_hours,map_context=map_context,matching_parsed_save=cache)
        reports.append(report)
        if not report['accepted']:raise RuntimeError('production phase failed acceptance; no next phase was started')
        if i==1:
            created=report['effects'][0].get('created_line_handle')
            if not created or int(created,16)&0xffffffff!=57:raise RuntimeError('created native naval line identity not verified')
        matching_save=report['save']['path'];cache=json.loads(Path(report['parsed_cache']).read_text(encoding='utf-8'))
        if set(cache)!={'source_path','parsed'}:cache={'source_path':str(matching_save),'parsed':cache}
    result=dict(accepted=True,provider_calls=0,created_line_handle=created,phases=reports,save=reports[-1]['save'],parsed_cache=reports[-1]['parsed_cache'])
    _write(output/'live_acceptance.json',result);return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proposal-file',type=Path)
    parser.add_argument('--naval-variants',nargs=2,metavar=('FIRST_VARIANT','SECOND_VARIANT'))
    parser.add_argument('--player',default='ITA')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--matching-save',type=Path,required=True)
    parser.add_argument('--save-dir',type=Path,required=True)
    parser.add_argument('--parsed-cache',type=Path,help='Already parsed private JSON from exactly --matching-save; reused, never reparsed')
    parser.add_argument('--participants',default='GER,ITA')
    parser.add_argument('--pid',type=int)
    parser.add_argument('--journal',type=Path,help='Durable RPC journal; defaults to an output sibling, never pre-creates the fixture directory')
    parser.add_argument('--step-hours',type=int,default=1)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();tags=args.participants.split(',')
    if bool(args.proposal_file)==bool(args.naval_variants):parser.error('select exactly one --proposal-file or --naval-variants')
    proposal=json.loads(args.proposal_file.read_text(encoding='utf-8'))if args.proposal_file else None
    if not args.execute:
        print(json.dumps({'fixture_only':True,'executed':False,'proposal':proposal,'naval_variants':args.naval_variants,'player':args.player,'participants':tags},ensure_ascii=False));return
    if not args.pid:parser.error('--execute requires the current verified private-process PID')
    from native_game import NativeGame
    if args.output.exists():parser.error('acceptance output already exists; reconcile original journals')
    game=NativeGame(args.pid,args.journal or args.output.with_name(args.output.name+'.rpc_requests'))
    cache=json.loads(args.parsed_cache.read_text(encoding='utf-8'))if args.parsed_cache else None
    if cache is not None and set(cache)!={'source_path','parsed'}:cache={'source_path':str(args.matching_save),'parsed':cache}
    report=(run_naval_lifecycle(game,args.output,tags,*args.naval_variants,args.matching_save,args.save_dir,step_hours=args.step_hours,matching_parsed_save=cache,player=args.player) if args.naval_variants else run_fixture(game,args.output,tags,proposal,args.matching_save,args.save_dir,step_hours=args.step_hours,matching_parsed_save=cache))
    print(json.dumps({'accepted':report['accepted'],'kind':report.get('kind','naval_lifecycle'),'provider_calls':0,'save':report['save'],'parsed_cache':report['parsed_cache']},ensure_ascii=False))


if __name__=='__main__':main()
