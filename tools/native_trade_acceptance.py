"""Run explicitly supplied formal7 player acceptance phases in a private clone.

No injection, provider call or GUI. The caller owns process identity, selected
save and permission to advance this private game. Existing incomplete phases
require reconciliation; reruns audit completed phases and never repeat Post.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from native_capture import capture
from native_game import NativeGame
from native_information import IDENTITY
from native_observation import merge_proposal_candidates, to_native_plan
from native_proposals import build_player_proposals
from native_proposal_audit import audit_proposal_revision
from native_turn import NativeTurn
from verify_campaign import Audit
from verify_native_campaign import audit_native_execution
import native_trade_actions_v7 as trade


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def run(game, fixture, output, save_dir):
    output=Path(output);save_dir=Path(save_dir).resolve()
    player,countries=fixture['player'],fixture['countries']
    if player not in countries or len(set(countries))!=len(countries):
        raise ValueError('distinct countries including the player required')
    if not save_dir.is_dir():raise ValueError('existing private save directory required')
    identity={'pid':game.pid,'creation_time':game.creation_time}
    journals=lambda:{p.stem:json.loads(p.read_text(encoding='utf-8'))for p in game.journal.glob('*.json')}
    phases=[]
    for turn,proposal in enumerate(fixture['phases'],1):
        if proposal.get('type')not in trade.PROPOSALS:raise ValueError('only formal trade proposals allowed')
        phase=output/str(turn)
        if phase.exists():
            if not (phase/'native_result.json').is_file():
                raise RuntimeError(f'incomplete phase {turn}: reconcile original requests; no replay')
            plan=json.loads((phase/'sealed_plan.json').read_text(encoding='utf-8'))
            native=json.loads((phase/'native_result.json').read_text(encoding='utf-8'))
            record=json.loads((phase/'native_proposals'/f'{player}.json').read_text(encoding='utf-8'))
            if record['proposals']!=[proposal]:raise ValueError('completed phase differs from supplied fixture')
            audit=Audit(phase)
            audit_proposal_revision(audit,phase,record['proposed_observation'],record['native_snapshot'],journals(),identity,'proposal')
            write(phase/'proposal_audit.json',audit.checks)
            if any(r['status']!='passed'for r in audit.checks):raise RuntimeError('completed proposal reconstruction audit failed')
        else:
            frozen=capture(game,countries,phase/'capture',fixture.get('match_id','trade7_acceptance'),turn,
                           native_resource_trade_all_resources=True)
            own,raw=frozen['observations'][player],frozen['snapshots'][player]
            record=build_player_proposals(game,phase,player,[proposal],own,request_prefix=f'trade7phase{turn}',
                audit_context={'base_observation':own,'native_snapshot':raw})
            if record['status']!='built':raise RuntimeError('normal build rejected; inspect saved proposal record')
            revised=merge_proposal_candidates(own,record)
            record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},
                revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],
                          'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            write(phase/'native_proposals'/f'{player}.json',record)
            write(phase/'native_proposals/base'/f'{player}.json',own)
            write(phase/'model_calls'/f'native_request_{player}.json',
                  {'source':'manual_fixture_no_provider','response':{'proposals':[proposal]}})
            audit=Audit(phase);audit_proposal_revision(audit,phase,revised,raw,journals(),identity,'proposal')
            write(phase/'proposal_audit.json',audit.checks)
            if any(r['status']!='passed'for r in audit.checks):raise RuntimeError('proposal reconstruction audit failed')
            frozen['observations'][player]=revised
            requests={tag:{**{k:o[k]for k in IDENTITY},'actions':record['accepted_candidates']if tag==player else [],
                           'reason':'explicit private formal7 acceptance fixture'}for tag,o in frozen['observations'].items()}
            plan=to_native_plan(requests,frozen['observations'],step_hours=1,
                                save_basename=f'IRON_trade7_player_{turn}')
            write(phase/'sealed_plan.json',plan)
            native=NativeTurn(game,plan,phase/'turn',save_dir=save_dir).run()
            write(phase/'native_result.json',native)
        facts=[json.loads(line)for line in (phase/'turn/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()]
        effects=[r for r in facts if r['event']=='action_effect']
        if len(effects)!=1:raise RuntimeError('expected one exact trade effect')
        effect=effects[0]
        compatibility={'actions':[dict(country=player,action=record['accepted_candidates'][0],status='applied',
            effect_status='full',verification={'observations':effect['observed']})],
            'final_save':{'sha256':native['save']['sha256']}}
        audit=Audit(phase)
        audit_native_execution(audit,phase,phase/'turn',plan,native,compatibility,journals(),identity,'trade7',skip_save_bytes=False)
        write(phase/'execution_audit.json',audit.checks)
        if any(r['status']!='passed'for r in audit.checks):raise RuntimeError('execution audit failed; no replay')
        phases.append({'type':proposal['type'],'proposal_audit':'passed','execution_audit':'passed',
                       'persisted_after_clock':all(e['effect_observed_after_clock']for e in native['effects']),
                       'save':native['save']})
        write(output/'progress.json',phases)
    result={'actual_private_game':True,'provider_calls':0,'operation':trade.OPERATION,'phases':phases}
    write(output/'live_acceptance.json',result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid',type=int,required=True);p.add_argument('--creation-time',type=int,required=True)
    p.add_argument('--fixture',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--save-dir',type=Path,required=True)
    args=p.parse_args();game=NativeGame(args.pid,args.output/'native_requests')
    if game.creation_time!=args.creation_time:raise RuntimeError('private process identity changed')
    result=run(game,json.loads(args.fixture.read_text(encoding='utf-8-sig')),args.output,args.save_dir)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
