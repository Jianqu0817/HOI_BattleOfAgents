"""Explicit manual army E/F acceptance fixture; no model provider or injection.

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


def proposal_request_ids(record):
    """Include original per-target quote journals as well as final builds."""
    ids = {row['request_id'] for row in record['results'] if row.get('request_id')}
    for row in record['results']:
        ids.update(row.get('renounce_target_request_ids',{}).values())
        ids.update(row.get('justification_revision_request_ids',{}).values())
        if row.get('catalog_receipt') is not None:ids.add(f"{record['request_prefix']}.p{row['index']:02d}.catalog")
        if row.get('quote_receipt') is not None:
            # Same deterministic request ID used by build_player_proposals.
            ids.add(f"{record['request_prefix']}.p{row['index']:02d}.quote")
    block=record.get('base_observation',{}).get('military_access_revoke_native',{})
    ids.update(source['request_id'] for rows in block.get('own_target_index',{}).get('targets',{}).values() for source in rows)
    block=record.get('base_observation',{}).get('justification_native',{})
    ids.update(source['request_id']for rows in block.get('own_target_index',{}).get('targets',{}).values()for source in rows)
    return ids



def run_fixture(game,output,tags,proposal,matching_save,save_dir,*,step_hours=1,map_context=None,matching_parsed_save=None, domain_module=None, fixture_label="manual-army-ef"):
    from native_capture import capture
    from native_proposals import build_player_proposals
    from native_observation import IDENTITY,merge_proposal_candidates,validate_request,to_native_plan
    from native_turn import NativeTurn
    from native_campaign import adapt_result
    from native_proposal_audit import audit_proposal_revision
    from verify_native_campaign import audit_native_execution
    from verify_campaign import Audit
    import native_army_ef_actions as default_domain
    a = domain_module or default_domain
    output=Path(output)
    if output.exists():raise ValueError('acceptance output already exists; reconcile its original journals instead of replaying')
    if not isinstance(proposal,dict)or set(proposal)!={'country','type','args'}or proposal['type']not in a.FIELDS or proposal['country']not in tags:raise ValueError('explicit country/type/args army E/F target required')
    output.mkdir(parents=True);kind=proposal['type'];tag=proposal['country'];flags={a.domain(kind)['flag']:True}
    capture_args={'map_context':map_context,**flags}
    before=capture(game,tags,output/'capture',fixture_label,1,matching_save_path=matching_save,matching_parsed_save=matching_parsed_save,**capture_args)
    own=before['observations'][tag];raw=before['snapshots'][tag];target={'type':kind,'args':proposal['args']}
    from native_information import frozen_query
    query_rows=[];d=a.domain(kind)
    collections = a.collections(own[d['block']], tag, own['date_raw']) if domain_module is not None else a.collections(d,own[d['block']],tag,own['date_raw'])
    for collection,values in collections.items():
        for offset in range(0,max(1,len(values)),50):
            query={'collection':collection,'offset':offset,'limit':50}
            query_rows.append({'query':query,'response':frozen_query(own,{k:own[k]for k in IDENTITY},query)})
    _write(output/'frozen_queries.json',query_rows)
    _write(output/'native_proposals/base'/(tag+'.json'),own)
    _write(output/'model_calls'/('native_request_'+tag+'.json'),{'record_kind':'manual_player_fixture','actual_model_call':False,'provider_calls':0,'response':{'proposals':[target]}})
    build_prefix='army.fixture.'+uuid.uuid4().hex[:8]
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
    if native.get('status')!='completed':
        report={'accepted':False,'status':native['status'],'kind':kind,'provider_calls':0,
                'reconcile_required':True,'clock_interruption':native.get('clock_interruption'),
                'native_result':str((output/'native_result.json').resolve())}
        _write(output/'live_acceptance.json',report)
        return report
    parsed_cache=output/'after/parsed_matching_save_private.json'
    after=capture(game,tags,output/'after',fixture_label,2,matching_save_path=native['save']['path'],parsed_save_output=parsed_cache,previous_observations=observations,**capture_args)
    if not parsed_cache.is_file():raise RuntimeError('after capture did not retain its parsed matching-save cache')
    compatibility=adapt_result(native,output/'execution',output,observations,after);_write(output/'compatibility_result.json',compatibility)
    facts=[json.loads(line)for line in(output/'execution/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()if line]
    ids={r['request_id']for r in facts if r['event']=='intent'}|proposal_request_ids(record)
    journals={rid:json.loads((Path(game.journal)/(rid+'.json')).read_text(encoding='utf-8'))for rid in ids}
    identity={'pid':game.pid,'creation_time':game.creation_time}
    audit=Audit(output)
    audit_proposal_revision(audit,output,revised,raw,journals,identity,fixture_label)
    audit_native_execution(audit,output,output/'execution',plan,native,compatibility,journals,identity,fixture_label,skip_save_bytes=False)
    report={'fixture_source':'manual_target_json','provider_calls':0,'identity':identity,'kind':kind,
        'accepted':all(r['status']=='passed'for r in audit.checks)and all(e['effect_observed_after_clock']for e in native['effects']),
        'audit_checks':audit.checks,'save':native['save'],'parsed_cache':str(parsed_cache.resolve()),'effects':native['effects']}
    _write(output/'live_acceptance.json',report)
    return report


def finish_fixture_postprocessing(game, output, *, matching_parsed_save=None,
                                 after_directory='after_recovered', map_context=None, domain_module=None, fixture_label='manual-army-ef'):
    """Finish a completed fixture's capture/audits; never replay action or clock.

    This is for a projection/audit failure after native_result.json was persisted.
    An interrupted or unknown execution must use its original execution recovery.
    """
    from native_capture import capture
    from native_campaign import adapt_result
    from native_proposal_audit import audit_proposal_revision
    from verify_native_campaign import audit_native_execution
    from verify_campaign import Audit
    import native_army_ef_actions as default_domain
    a = domain_module or default_domain
    output=Path(output)
    def read(path):return json.loads(path.read_text(encoding='utf-8'))
    native=read(output/'native_result.json');plan=read(output/'plan.json')
    identity={'pid':game.pid,'creation_time':game.creation_time}
    if (native.get('status')!='completed' or native.get('save',{}).get('file_verified') is not True
            or any(native.get(k)!=v for k,v in identity.items())):
        raise ValueError('postprocessing requires a completed saved execution from this process lifetime')
    selected=[(row['tag'],action)for row in plan['countries']for action in row['actions']]
    if len(selected)!=1 or selected[0][1]['kind']not in a.FIELDS:
        raise ValueError('one completed army E/F fixture action required')
    tag,action=selected[0];kind=action['kind'];tags=[row['tag']for row in plan['countries']]
    record=read(output/'native_proposals'/(tag+'.json'))
    observations=read(output/'capture/observations.json');raw=read(output/'capture/snapshots.json')[tag]
    revised=record['proposed_observation'];observations[tag]=revised
    after_output=output/after_directory
    if(after_output/'capture.json').exists():
        raise ValueError('completed after capture already exists; choose a new explicit recovery directory')
    parsed_cache=after_output/'parsed_matching_save_private.json'
    after=capture(game,tags,after_output,fixture_label,2,
        matching_save_path=native['save']['path'],matching_parsed_save=matching_parsed_save,
        parsed_save_output=parsed_cache,previous_observations=observations,
        map_context=map_context,**{a.domain(kind)['flag']:True})
    compatibility=adapt_result(native,output/'execution',output,observations,after)
    _write(output/'compatibility_result.json',compatibility)
    facts=[json.loads(line)for line in(output/'execution/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()if line]
    ids={r['request_id']for r in facts if r['event']=='intent'}|proposal_request_ids(record)
    journals={rid:read(Path(game.journal)/(rid+'.json'))for rid in ids}
    audit=Audit(output)
    audit_proposal_revision(audit,output,revised,raw,journals,identity,fixture_label)
    audit_native_execution(audit,output,output/'execution',plan,native,compatibility,journals,identity,
                           fixture_label,skip_save_bytes=False)
    report={'fixture_source':'manual_target_json','provider_calls':0,'identity':identity,'kind':kind,
        'postprocessing_resumed':True,'action_and_clock_replayed':False,
        'accepted':all(r['status']=='passed'for r in audit.checks)and all(e['effect_observed_after_clock']for e in native['effects']),
        'audit_checks':audit.checks,'save':native['save'],'parsed_cache':str(parsed_cache.resolve()),'effects':native['effects']}
    _write(output/'live_acceptance.json',report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proposal-file',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--matching-save',type=Path,required=True)
    parser.add_argument('--save-dir',type=Path,required=True)
    parser.add_argument('--parsed-cache',type=Path,help='Already parsed private JSON from exactly --matching-save; reused, never reparsed')
    parser.add_argument('--participants',default='GER,ITA')
    parser.add_argument('--pid',type=int)
    parser.add_argument('--step-hours',type=int,default=1)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();proposal=json.loads(args.proposal_file.read_text(encoding='utf-8'));tags=args.participants.split(',')
    if not args.execute:
        print(json.dumps({'fixture_only':True,'executed':False,'proposal':proposal,'participants':tags},ensure_ascii=False));return
    if not args.pid:parser.error('--execute requires the current verified private-process PID')
    from native_game import NativeGame
    game=NativeGame(args.pid,args.output/'rpc_requests')
    cache=json.loads(args.parsed_cache.read_text(encoding='utf-8'))if args.parsed_cache else None
    if cache is not None and set(cache)!={'source_path','parsed'}:cache={'source_path':str(args.matching_save),'parsed':cache}
    report=run_fixture(game,args.output,tags,proposal,args.matching_save,args.save_dir,step_hours=args.step_hours,matching_parsed_save=cache)
    print(json.dumps({'accepted':report['accepted'],'kind':report['kind'],'provider_calls':0,'status':report.get('status'),'save':report.get('save'),'parsed_cache':report.get('parsed_cache')},ensure_ascii=False))


if __name__=='__main__':main()
