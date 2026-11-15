"""Root-only H4 thin fixture over the mature E/F runner; dry mode never connects."""
import argparse
import json
from pathlib import Path
import native_justification_actions as domain
from native_army_ef_acceptance import run_fixture as base_run,finish_fixture_postprocessing as base_finish


def run_fixture(game,output,tags,proposal,matching_save,save_dir,*,step_hours=1,matching_parsed_save=None,map_context=None):
    return base_run(game,output,tags,proposal,matching_save,save_dir,step_hours=step_hours,matching_parsed_save=matching_parsed_save,map_context=map_context,domain_module=domain,fixture_label="manual-justification4")

def finish_fixture_postprocessing(game,output,**kwargs):
    return base_finish(game,output,domain_module=domain,fixture_label="manual-justification4",**kwargs)

def cancel_proposal_from_run(folder):
    """Recover the actual successfully created handle, never choose another old task."""
    folder=Path(folder)
    accepted=json.loads((folder/'live_acceptance.json').read_text(encoding='utf-8'))
    if accepted.get('accepted')is not True or accepted.get('kind')!=domain.CREATE:raise ValueError('completed accepted create phase required')
    rows=[json.loads(line)for line in(folder/'execution/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()if line]
    effects=[r for r in rows if r.get('event')=='action_effect'and r.get('action',{}).get('kind')==domain.CREATE and r.get('effect_verified')]
    if len(effects)!=1:raise ValueError('one independently verified create effect required')
    e=effects[0];action=e['action']
    proof=domain.sdk.verify_create_effect(e['justification_before']['read'],e['justification_after']['read'],e['justification_post_receipt'],recipient_index=action['recipient_index'])
    if proof.get('effect_verified')is not True:raise ValueError('create source does not reconstruct exact instance effect')
    return dict(country=e['country'],type=domain.CANCEL,args=dict(recipient=action['recipient'],handle=proof['created_handle']))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    source=p.add_mutually_exclusive_group();source.add_argument('--proposal-file',type=Path);source.add_argument('--cancel-created-from',type=Path)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--matching-save',type=Path);p.add_argument('--parsed-cache',type=Path);p.add_argument('--save-dir',type=Path)
    p.add_argument('--journal-dir',type=Path,help='Use the same original journal directory across both phases and recovery')
    p.add_argument('--participants',default='GER,ITA');p.add_argument('--pid',type=int);p.add_argument('--step-hours',type=int,default=1)
    p.add_argument('--execute',action='store_true');p.add_argument('--resume-postprocessing',action='store_true');p.add_argument('--after-directory',default='after_recovered')
    args=p.parse_args();tags=args.participants.split(',')
    proposal=cancel_proposal_from_run(args.cancel_created_from)if args.cancel_created_from else json.loads(args.proposal_file.read_text(encoding='utf-8-sig'))if args.proposal_file else None
    if not args.execute:
        print(json.dumps(dict(fixture_only=True,executed=False,proposal=proposal,participants=tags),ensure_ascii=False));return
    if not args.pid:p.error('--execute requires current verified private PID')
    if proposal is not None and proposal['country']not in tags:p.error('actor must be participant; target need not be participant')
    from native_game import NativeGame
    journal=args.journal_dir or args.output.parent/'justification4.rpc_requests'
    game=NativeGame(args.pid,journal)
    cache=json.loads(args.parsed_cache.read_text(encoding='utf-8'))if args.parsed_cache else None
    if cache is not None and set(cache)!={'source_path','parsed'}:
        if not args.matching_save:p.error('raw parsed cache requires matching save')
        cache=dict(source_path=str(args.matching_save),parsed=cache)
    if args.resume_postprocessing:
        if args.proposal_file or args.cancel_created_from:p.error('postprocessing reuses saved proposal/action and never creates a new one')
        report=finish_fixture_postprocessing(game,args.output,matching_parsed_save=cache,after_directory=args.after_directory)
    else:
        if proposal is None or not args.matching_save or not args.save_dir:p.error('new execution needs proposal, matching-save and save-dir')
        report=run_fixture(game,args.output,tags,proposal,args.matching_save,args.save_dir,step_hours=args.step_hours,matching_parsed_save=cache)
    print(json.dumps({k:report.get(k)for k in('accepted','kind','provider_calls','save','parsed_cache','postprocessing_resumed')},ensure_ascii=False))

if __name__=='__main__':main()
