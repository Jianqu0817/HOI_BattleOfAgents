"""Root-only H2 manual fixture over the mature runner; dry mode never connects."""
import argparse
import json
from pathlib import Path
import uuid
import native_military_access_revoke_actions as domain
from native_army_ef_acceptance import run_fixture as base_run, finish_fixture_postprocessing as base_finish


def _write(path, value):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")


def prepare_ai(game, country, path):
    """Explicit pre-capture normal AI prepare; persist original state before mutation."""
    path=Path(path)
    if path.exists():raise ValueError("AI prepare ledger exists; reconcile it, never replay prepare")
    prefix="revoke.prepare."+uuid.uuid4().hex[:8]
    raw=game.country_status(country,request_id=prefix+".before")["state"]
    if raw.get("paused") is not True or type(raw.get("ai_enabled")) is not bool:
        raise RuntimeError("paused known AI state required")
    record=dict(process_identity={"pid":game.pid,"creation_time":game.creation_time},country=country,
                before=raw,changed=raw["ai_enabled"],request_prefix=prefix,status="recorded")
    _write(path,record)
    if record["changed"]:
        record["prepare_request_id"]=prefix+".off";record["status"]="prepare_pending";_write(path,record)
        record["prepare_receipt"]=game.set_ai(country,True,False,request_id=record["prepare_request_id"])
    current=game.country_status(country,request_id=prefix+".prepared")["state"]
    if current.get("ai_enabled") is not False or current.get("date_raw")!=raw["date_raw"] or current.get("played_index")!=raw["played_index"]:
        raise RuntimeError("AI prepare not observed at original paused control/date")
    record.update(status="prepared",prepared=current);_write(path,record)
    return record


def restore_ai(game, path):
    """Explicit recovery/success restoration after a fresh state read; never selects a country."""
    path=Path(path);record=json.loads(path.read_text(encoding="utf-8"))
    domain.check_process(game,record["process_identity"])
    if record.get("status")=="restored":return record
    prefix=record["request_prefix"]+".restore"
    current=game.country_status(record["country"],request_id=prefix+".read")["state"]
    if current.get("paused") is not True or current.get("played_index")!=record["before"]["played_index"]:
        raise RuntimeError("restore requires paused original controller; Root must reconcile control first")
    expected=record["before"]["ai_enabled"]
    if current.get("ai_enabled") is not expected:
        if current.get("ai_enabled") is not False or expected is not True:
            raise RuntimeError("unexpected AI transition; retain original ledger")
        # A pending old restore is reconciled by the fresh read, never resent.
        if record.get("status")=="restore_pending":raise RuntimeError("old restore unresolved; no automatic resend")
        record.update(status="restore_pending",restore_request_id=prefix+".on");_write(path,record)
        record["restore_receipt"]=game.set_ai(record["country"],False,True,request_id=record["restore_request_id"])
    final=game.country_status(record["country"],request_id=prefix+".final")["state"]
    if final.get("ai_enabled") is not expected or final.get("paused") is not True:
        raise RuntimeError("original AI not restored")
    record.update(status="restored",restored=final);_write(path,record);return record


def run_fixture(game, output, tags, proposal, matching_save, save_dir, *, step_hours=1,
                matching_parsed_save=None, map_context=None, prepare_country=None):
    output=Path(output)
    if output.exists():raise ValueError("fixture output exists; use postprocessing recovery, never replay")
    if prepare_country is not None and (prepare_country!=proposal["country"] or prepare_country not in tags):
        raise ValueError("AI prepare may only name the explicit actor participant")
    ledger=output.with_name(output.name+".ai_control.json")
    if prepare_country:prepare_ai(game,prepare_country,ledger)
    # Any error retains the original ledger/requests and stops. Root can explicitly
    # reconcile then --restore-ai-only; no unknown action or control is repeated.
    report=base_run(game,output,tags,proposal,matching_save,save_dir,step_hours=step_hours,
                    matching_parsed_save=matching_parsed_save,map_context=map_context,
                    domain_module=domain,fixture_label="manual-military-access-renounce")
    if prepare_country:
        report["temporary_ai_control"]=restore_ai(game,ledger)
        _write(output/"live_acceptance.json",report)
    return report


def finish_fixture_postprocessing(game, output, **kwargs):
    return base_finish(game,output,domain_module=domain,fixture_label="manual-military-access-renounce",**kwargs)


def run_proposal_only(game, output, tags, proposal, matching_save, *, matching_parsed_save=None, map_context=None):
    """Capture/supplement/build/revision/audit only. No NativeTurn, Post or clock route."""
    from native_capture import capture
    from native_proposals import build_player_proposals
    from native_observation import IDENTITY,merge_proposal_candidates
    from native_acceptance_control import build_player_target
    from native_proposal_audit import audit_proposal_revision
    from native_army_ef_acceptance import proposal_request_ids
    from verify_campaign import Audit
    output=Path(output)
    if output.exists():raise ValueError("proposal-only output exists; reconcile original journals")
    if (not isinstance(proposal,dict)or set(proposal)!={'country','type','args'}or proposal['type']!=domain.KIND or proposal['country']not in tags):
        raise ValueError("explicit own H proposal required")
    frozen=capture(game,tags,output/'capture','manual-renounce-proposal-only',1,matching_save_path=matching_save,
                   matching_parsed_save=matching_parsed_save,map_context=map_context,native_military_access_revoke=True)
    tag=proposal['country'];own=frozen['observations'][tag];snapshot=frozen['snapshots'][tag]
    target={'type':proposal['type'],'args':proposal['args']};prefix='renounce.read.'+uuid.uuid4().hex[:8]
    record=build_player_target(game,frozen['manifest']['restored_country'],tag,
        lambda:build_player_proposals(game,output,tag,[target],own,request_prefix=prefix,
            audit_context={'base_observation':own,'native_snapshot':snapshot}),request_prefix=prefix+'.control')
    revised=merge_proposal_candidates(own,record)
    record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},
                  revision=dict(base_observation_id=own['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised.get('proposal_revision',{}).get('added_candidate_ids')))
    _write(output/'native_proposals'/f'{tag}.json',record)
    _write(output/'native_proposals/base'/f'{tag}.json',own)
    _write(output/'model_calls'/f'native_request_{tag}.json',{'record_kind':'manual_player_fixture','actual_model_call':False,'provider_calls':0,'response':{'proposals':[target]}})
    journals={rid:json.loads((Path(game.journal)/(rid+'.json')).read_text(encoding='utf-8'))for rid in proposal_request_ids(record)}
    audit=Audit(output);audit_proposal_revision(audit,output,revised,snapshot,journals,{'pid':game.pid,'creation_time':game.creation_time},'renounce-proposal-only')
    report=dict(mode='proposal_only_no_execution',provider_calls=0,proposal_status=record['status'],
                refusal_verified=record['status']=='rejected'and all(r['status']=='passed'for r in audit.checks),
                accepted_candidates=len(record['accepted_candidates']),post_attempted=False,clock_advanced=False,
                audit_checks=audit.checks,participants=tags,recipient=proposal['args']['recipient'])
    _write(output/'proposal_only_acceptance.json',report);return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for flag in ("proposal-file","matching-save","save-dir","parsed-cache"):p.add_argument("--"+flag,type=Path)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--participants",default="SWI,ITA")
    p.add_argument("--pid",type=int);p.add_argument("--step-hours",type=int,default=1)
    p.add_argument("--execute",action="store_true");p.add_argument("--prepare-ai")
    p.add_argument("--proposal-only",action="store_true")
    p.add_argument("--resume-postprocessing",action="store_true");p.add_argument("--after-directory",default="after_recovered")
    p.add_argument("--restore-ai-only",type=Path)
    args=p.parse_args();proposal=json.loads(args.proposal_file.read_text(encoding="utf-8"))if args.proposal_file else None
    if not args.execute:
        print(json.dumps(dict(fixture_only=True,executed=False,proposal=proposal,participants=args.participants.split(",")),ensure_ascii=False));return
    if not args.pid:p.error("--execute requires current private PID")
    from native_game import NativeGame
    # Keep RPC journals outside fresh fixture output, including the pre-capture AI prepare.
    game=NativeGame(args.pid,args.output.with_name(args.output.name+".rpc_requests"))
    if args.restore_ai_only:
        print(json.dumps(restore_ai(game,args.restore_ai_only),ensure_ascii=False));return
    cache=json.loads(args.parsed_cache.read_text(encoding="utf-8"))if args.parsed_cache else None
    if cache is not None and set(cache)!={"source_path","parsed"}:
        if not args.matching_save:p.error("raw parsed cache requires --matching-save")
        cache={"source_path":str(args.matching_save),"parsed":cache}
    if args.proposal_only:
        if args.prepare_ai or args.resume_postprocessing:p.error("proposal-only does not prepare AI or resume execution")
        if proposal is None or not args.matching_save:p.error("proposal-only requires proposal and matching save")
        report=run_proposal_only(game,args.output,args.participants.split(','),proposal,args.matching_save,matching_parsed_save=cache)
        print(json.dumps(report,ensure_ascii=False));return
    if args.resume_postprocessing:
        if args.prepare_ai:p.error("postprocessing never repeats initial prepare; restore/reconcile original ledger explicitly")
        report=finish_fixture_postprocessing(game,args.output,matching_parsed_save=cache,after_directory=args.after_directory)
    else:
        if proposal is None or not args.matching_save or not args.save_dir:p.error("new execution requires proposal/save/save-dir")
        report=run_fixture(game,args.output,args.participants.split(","),proposal,args.matching_save,args.save_dir,
                           step_hours=args.step_hours,matching_parsed_save=cache,prepare_country=args.prepare_ai)
    print(json.dumps({k:report.get(k)for k in("accepted","kind","provider_calls","save","parsed_cache","temporary_ai_control")},ensure_ascii=False))

if __name__=="__main__":main()
