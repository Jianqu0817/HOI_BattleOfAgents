"""Offline information acceptance on completed campaign saves; never opens the game."""
import argparse
import copy
import json
import tempfile
from unittest.mock import patch
from pathlib import Path
from native_information import information_from_parsed, information_brief, frozen_query, IDENTITY
from model_trial import call_country, versioned_native_brief, country_messages, NATIVE_BRIEF_V4, NATIVE_BRIEF_V5
from native_observation import _digest
from parse_save import load_save


def read(path): return json.loads(path.read_text(encoding='utf-8'))
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def measure_decision_paths(own, output):
    """Exercise the real prompt/query path with a fake transport, not a paid model."""
    from showrunner import settings
    tag=own['country']
    config={'base_url':'https://example.invalid/v1','model':'offline-fake','api_key_env':'NOT_USED',
            'enable_thinking':False,'temperature':0,'max_tokens':4096,'timeout_seconds':1}
    metrics={}
    for version,use_query,name in ((NATIVE_BRIEF_V4,False,'v4_direct'),(NATIVE_BRIEF_V5,False,'v5_direct'),(NATIVE_BRIEF_V5,True,'v5_one_query')):
        seen=[]
        def fake(config,messages):
            seen.append(copy.deepcopy(messages))
            if use_query and len(seen)==1:
                value={'queries':[{'collection':'battles','limit':20}]}
            else:
                value={'identity':{k:own[k] for k in IDENTITY},'actions':[],'reason':'维持已有命令'}
            return value,{'requested_model':config['model']}
        show=settings({'native_projection_version':version,'action_limit':6,'step_hours':12},[tag])
        with tempfile.TemporaryDirectory() as folder,patch('model_trial.complete',side_effect=fake):
            call_country(Path(folder),config,own,'decision',[],tags=[tag],show_config=show)
        counts=[sum(len(m['content'].encode('utf-8')) for m in messages) for messages in seen]
        metrics[name]={'request_count':len(seen),'request_content_bytes':counts,'total_request_content_bytes':sum(counts),'tokens':None}
        write(output/'prompt_paths'/(tag+'_'+name+'.json'),seen)
    return metrics


def validate_information(campaign,output):
    captures=sorted((campaign/'captures').glob('after_*'))
    if len(captures)<2: raise ValueError('Need two completed capture checkpoints')
    previous=read(captures[-2]/'observations.json'); current=read(captures[-1]/'observations.json')
    tags=list(current)
    # Each checkpoint is parsed once for all selected countries.
    prior_save=next(r['army']['military_source']['path'] for r in previous.values())
    current_save=next(r['army']['military_source']['path'] for r in current.values())
    before=load_save(prior_save,tags); after=load_save(current_save,tags)
    report={'schema':'iron.information-offline-acceptance.v1','campaign':str(campaign.resolve()),
            'previous_save':prior_save,'current_save':current_save,'countries':{},
            'measurement':'UTF-8 message content bytes; no tokenizer/provider calls; tokens unknown',
            'query_budget':'v5 original intent/decision call can return a result directly (1 request) or request up to 3 pages of 50 rows then one final completion (2 requests)',
            'live_advance':False}
    last_trial=campaign/'trials'/('turn_'+captures[-1].name.split('_')[-1])
    for tag,own in current.items():
        info_before=information_from_parsed(before,tag,matched_ids={r['id'] for r in previous[tag]['divisions']})
        info=information_from_parsed(after,tag,matched_ids={r['id'] for r in own['divisions']},previous=info_before)
        enhanced=copy.deepcopy(own);enhanced['information_context']=info
        enhanced['observation_id']=_digest({k:v for k,v in enhanced.items() if k!='observation_id'})
        write(output/'observations'/(tag+'.json'),enhanced)
        # Compare the same frozen candidate; adding the supplement cannot alter v4.
        legacy=copy.deepcopy(enhanced);legacy.pop('information_context')
        assert versioned_native_brief(legacy,NATIVE_BRIEF_V4) == versioned_native_brief(enhanced,NATIVE_BRIEF_V4)
        phase_bytes={}
        for phase in ('intent','diplomacy','private','reply','decision'):
            values={}
            for version in (NATIVE_BRIEF_V4,NATIVE_BRIEF_V5):
                messages=country_messages(enhanced,phase,[],projection_version=version)
                values[version]=sum(len(m['content'].encode('utf-8')) for m in messages)
            old,new=values[NATIVE_BRIEF_V4],values[NATIVE_BRIEF_V5]
            phase_bytes[phase]={'v4_bytes':old,'v5_bytes':new,'saved_bytes':old-new,'reduction_percent':round(100*(old-new)/old,2),'v4_tokens':None,'v5_tokens':None}
        identity={k:enhanced[k] for k in IDENTITY}
        pages=[];offset=0
        while offset is not None:
            page=frozen_query(enhanced,identity,{'collection':'units','offset':offset,'limit':50})
            pages.extend(page['rows']);offset=page['next_offset']
        assert len(pages)==len(enhanced['divisions'])
        battles=[{'battle_id':b['battle_id'],'province_id':b['province_id'],'front':len(b['front_ids']) if b['front_ids'] is not None else None,
                  'reserves':len(b['reserve_ids']) if b['reserve_ids'] is not None else None,
                  'participants':len(b['own_division_ids']),'manpower_lost_cumulative':b['losses']['manpower_lost'],
                  'delta':b['loss_delta_since_previous']} for b in info['battles']]
        report['countries'][tag]={'date':info['date'],'previous_date':info_before['date'],'division_pages_complete':len(pages),
            'battles':battles,'fuel':info['resources']['fuel'],'equipment_models':len(info['resources']['equipment_stockpile'] or []),
            'air_wings':len(info['air_execution'] or []),'prompt_projection_comparison':phase_bytes}
        recorded_comparison={}
        trial_own=read(last_trial/'observations'/(tag+'.json'))
        trial_enhanced=copy.deepcopy(trial_own)
        trial_enhanced['information_context']=info_before
        trial_enhanced['observation_id']=_digest({k:v for k,v in trial_enhanced.items() if k!='observation_id'})
        for call_path in sorted((last_trial/'model_calls').glob('*_'+tag+'.json')):
            record=read(call_path); phase=record.get('phase')
            if phase not in ('intent','decision','diplomacy','private','reply'): continue
            replacement=copy.deepcopy(record['messages'])
            payload=json.loads(replacement[1]['content'])
            if 'own_observation' in payload and payload['own_observation'].get('identity'):
                payload['own_observation']=information_brief(trial_enhanced,phase)
            if 'player_private_context' in payload:
                payload['player_private_context']['own_forces']=information_brief(trial_enhanced,phase)
            replacement[1]['content']=json.dumps(payload,ensure_ascii=False)
            old=sum(len(m['content'].encode('utf-8')) for m in record['messages'])
            new=sum(len(m['content'].encode('utf-8')) for m in replacement)
            recorded_comparison[phase]={'v4_bytes':old,'v5_projection_replacement_bytes':new,
                'saved_bytes':old-new,'reduction_percent':round(100*(old-new)/old,2),
                'v4_measured_prompt_tokens':record.get('metadata',{}).get('usage',{}).get('prompt_tokens'),
                'v5_prompt_tokens':None,'date':trial_own['date'],
                'scope':'same recorded prompt; replace own projection only; query selection/results not included'}
        report['countries'][tag]['recorded_prompt_comparison']=recorded_comparison
        report['countries'][tag]['decision_request_paths']=measure_decision_paths(enhanced,output)
        write(output/'briefs'/(tag+'.json'),information_brief(enhanced))
    write(output/'report.json',report)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaign',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();r=validate_information(args.campaign,args.output)
    print(json.dumps(r,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
