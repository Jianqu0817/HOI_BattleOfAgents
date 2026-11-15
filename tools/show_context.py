"""Opt-in six-turn show context; public ledgers never consume private messages."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from m0_probe import save_game_hours
from native_pacing import select_step_hours


def native_date_hours(save_date):
    # Engine epoch is -5000; text-save calendar helpers use year 0.
    return save_game_hours(save_date) + 5000 * 365 * 24


def validate_calendar(config):
    dates = config.get('turn_calendar')
    if dates is None:
        return
    if not isinstance(dates, list) or len(dates) != config['turn_limit']:
        raise ValueError('turn_calendar must provide one end-date per turn')
    hours = [save_game_hours(d) for d in dates]
    if any(a >= b for a,b in zip(hours,hours[1:])):
        raise ValueError('turn_calendar dates must increase')
    targets = config.get('native_war_targets', [])
    if not isinstance(targets, list) or any(not isinstance(t,str) or len(t)!=3 or not t.isupper() or not t.isalpha() for t in targets):
        raise ValueError('native_war_targets requires country tags')
    milestone = config.get('show', {}).get('war_milestone')
    if milestone:
        if (not isinstance(milestone,dict) or set(milestone)!={'actor','target','date'}
                or milestone['actor'] not in config['countries'] or milestone['target'] not in targets):
            raise ValueError('war_milestone requires actor/target/date and explicit capture target')
        save_game_hours(milestone['date'])


def select_show_step(config,index,date_raw,*,at_war,public_events=(),remaining_hours=None):
    policy = config.get('clock_policy')
    if config.get('turn_calendar'):
        validate_calendar(config)
        hours = native_date_hours(config['turn_calendar'][index-1])-date_raw
        if not 1 <= hours <= 360:
            raise ValueError('calendar interval must be 1..360 real game hours')
        policy = dict(policy or {})
        policy.update(peace_hours=hours,war_hours=min(policy.get('war_hours',24),hours),
                      critical_hours=min(policy.get('critical_hours',12),hours))
    return select_step_hours(at_war=at_war,public_events=public_events,policy=policy,remaining_hours=remaining_hours)


def war_capture_kwargs(config,date_raw=None,*,save_path=None):
    if 'native_war_targets' not in config:
        return {}
    targets=list(config['native_war_targets'])
    milestone=config.get('show',{}).get('war_milestone')
    if milestone and date_raw is None:
        from native_checkpoint import checkpoint_date
        date_raw=native_date_hours(checkpoint_date(save_path))
    if milestone and date_raw<native_date_hours(milestone['date']):
        targets=[t for t in targets if t!=milestone['target']]
    return {'war_target_tags':targets}


def apply_war_stage(show,date_raw):
    if not show.get('war_milestone'):
        return show
    result=copy.deepcopy(show);m=show['war_milestone'];due=native_date_hours(m['date'])
    profile=result['profiles'].setdefault(m['actor'],{})
    text=(f" 本桌约定{m['date']}为对{m['target']}的正式开战评估节点。" )
    if date_raw<due:
        text+='现在只做部署、合法保障与谈判，不提前宣战；到点后再读取本国实际可用战目标。'
    else:
        text+=(f"节点已到：查询actions并以action_type=diplomacy.declare_war筛选。"
               f"若与{m['target']}尚未开战且有本国合法候选，本场要求本轮选择该候选下达宣战；"
               '不能把外交表态当作军令，也不以无限等待完整敌情代替本轮任务。'
               '如果已在交战，不重复宣战；选择合法攻击/空中支援，或维持已有有效战斗。'
               '没有合法目标或引擎拒绝就据实际回执说明阻断，不创造目标或绕过资格。')
    profile['scenario_goal']=profile.get('scenario_goal','')+text
    return result


def completed_inputs(directory,index,tags):
    """Read only completed earlier turns of this campaign, never another table."""
    directory=Path(directory);history=[];results=[];issues=[];usage=[]
    for i in range(1,index):
        trial=directory/'trials'/f'turn_{i:03d}';path=directory/'turns'/f'turn_{i:03d}'/'result.json'
        if not path.is_file():
            raise ValueError('show context requires completed earlier turns')
        result=json.loads(path.read_text('utf-8'))
        if not result.get('status','').startswith('completed'):
            raise ValueError('unfinished turn cannot become backstage evidence')
        results.append(result)
        history.append({'turn_id':i,'public_diplomacy':json.loads((trial/'public_diplomacy.json').read_text('utf-8'))})
        issues.extend({**json.loads(p.read_text('utf-8')),'_source_turn':i} for p in (trial/'interface_issues').glob('*.json'))
        usage.extend({**json.loads(p.read_text('utf-8')),'_source_turn':i} for p in (trial/'model_calls').glob('*.json')
                     if json.loads(p.read_text('utf-8')).get('actual_model_call',True))
    return history,results,issues,usage


def turn_show_context(show,directory,index,tags):
    if not(show.get('deal_gavel') or show.get('backstage_gm')):
        return show
    result=copy.deepcopy(show);history,results,issues,usage=completed_inputs(directory,index,tags)
    if show.get('deal_gavel'):
        result['deal_history']=history
    if show.get('backstage_gm'):
        from host_evidence import build_host_evidence
        result['host_evidence']=build_host_evidence(completed_turns=results[-1:],issues=[x for x in issues if x['_source_turn']==index-1],usage=[x for x in usage if x['_source_turn']==index-1])
    return result


def deal_show(show,public,turn_id,tags):
    if not show.get('deal_gavel') or show.get('review_mode')=='tactical':
        return show
    from negotiation_state import rebuild_state,export_summary
    result=copy.deepcopy(show)
    state=rebuild_state(show.get('deal_history',[])+[{'turn_id':turn_id,'public_diplomacy':list(public)}],tags,
                        capabilities=show.get('deal_capabilities'),current_turn=turn_id,priced_deals=show.get('priced_deals',False),topic_refusals=show.get('topic_refusals',False))
    result['public_deals']=export_summary(state)
    return result


def validate_deal_response(value,show,public,turn_id,tags):
    if show.get('deal_gavel') and show.get('review_mode')!='tactical':
        deal_show(show,list(public)+[value],turn_id,tags)


def public_show_events(show,match_id,index,date_raw,date):
    """Facts for the GM: approved calendar plus already completed public totals."""
    events=[]
    if show.get('war_milestone'):
        m=show['war_milestone'];events.append({'id':f'{match_id}.schedule.{index}', 'visibility':'public',
          'kind':'program_calendar','observed_date':date,'observed_date_raw':date_raw,
          'facts':{'actor':m['actor'],'target':m['target'],'review_date':m['date'],
                   'remaining_game_hours':max(0,native_date_hours(m['date'])-date_raw),
                   'meaning':'本桌约定的开战评估日程，不是游戏已发生的战争或自动历史事件'},
          'source':{'kind':'show_verified_context'}})
    if show.get('backstage_gm') and show.get('host_evidence'):
        e=show['host_evidence'];events.append({'id':f'{match_id}.backstage.{index}', 'visibility':'public',
          'kind':'backstage_adjudication','observed_date':date,'observed_date_raw':date_raw,
          'facts':copy.deepcopy(e),'source':{'kind':'show_verified_context'}})
    if show.get('scenario_war_notice'):
        events.append({'id':f'{match_id}.scenario-war.{index}','visibility':'public','kind':'scenario_war',
            'observed_date':date,'observed_date_raw':date_raw,'facts':copy.deepcopy(show['scenario_war_notice']),
            'source':{'kind':'show_verified_context'}})
    return events

def with_show_events(observed,show,public=()):
    if not any(show.get(k) for k in ('deal_gavel','backstage_gm','war_milestone')):
        return observed
    result=dict(observed)
    result['public_board']=[e for e in observed.get('public_board',[]) if e.get('source',{}).get('kind')!='show_verified_context']
    result['public_board']+=public_show_events(show,observed['match_id'],observed['turn_id'],observed['date_raw'],observed['date'])
    if show.get('deal_gavel') and show.get('public_deals') is not None:
        # Earlier immutable round snapshots keep cited GM remarks visible in R3.
        from negotiation_state import rebuild_state,export_summary
        tags=list(show.get('profiles',{})) or list({m['country']for m in public})
        last=max([m.get('round',1)for m in public]or[0])
        for visible_round in range(last+1):
            visible=[m for m in public if m.get('round',1)<=visible_round]
            state=rebuild_state(show.get('deal_history',[])+[{'turn_id':observed['turn_id'],'public_diplomacy':visible}],
                tags,capabilities=show.get('deal_capabilities'),current_turn=observed['turn_id'],priced_deals=show.get('priced_deals',False),topic_refusals=show.get('topic_refusals',False))
            result['public_board'].append({'id':f"{observed['match_id']}.deals.{observed['turn_id']}.r{visible_round}",
               'visibility':'public','kind':'public_deal_ledger','observed_date':observed['date'],'observed_date_raw':observed['date_raw'],
               'facts':export_summary(state),'source':{'kind':'show_verified_context'}})
    return result


def project_show_event(row):
    """Select program facts and already public aggregates, not arbitrary source data."""
    result={k:copy.deepcopy(row[k])for k in ('id','visibility','kind','observed_date','observed_date_raw','source')if k in row}
    fact=row.get('facts')or{};kind=row.get('kind')
    def pick(x,keys):return {k:copy.deepcopy(x[k])for k in keys if k in x}
    if kind=='program_calendar':
        result['facts']=pick(fact,('actor','target','review_date','remaining_game_hours','meaning'))
    elif kind=='scenario_war':
        result['facts']=pick(fact,('actor','target','date_raw','at_war','source'))
    elif kind=='public_deal_ledger':
        from negotiation_state import export_summary
        schema=fact.get('schema','iron.public-deals.v1')
        if schema not in ('iron.public-deals.v1','iron.public-deals.v2'):raise ValueError('Unknown public deal schema')
        state={'schema':schema,'turn_id':fact.get('turn_id'),
               'offers':fact.get('current',[])+fact.get('archived',[])}
        if schema=='iron.public-deals.v2':state['capability_catalog']=fact.get('capability_catalog',[])
        if 'topic_schema'in fact:
            if fact['topic_schema']!='iron.public-topics.v1':raise ValueError('Unknown public topic schema')
            state.update(topic_schema=fact['topic_schema'],topics=fact.get('active_topics',[])+fact.get('stopped_topics',[]))
        result['facts']=export_summary(state)
    elif kind=='backstage_adjudication':
        from host_evidence import CATEGORIES,_LABELS
        adj=fact.get('adjudication')or{};countries=[]
        for c in adj.get('countries',[]):
            q=pick(c,('country',)+tuple(CATEGORIES));q['reasons']=[{'code':x['code'],'count':x['count'],'label':_LABELS[x['code']]}
                for x in c.get('reasons',[])if x.get('code')in _LABELS and type(x.get('count'))is int];countries.append(q)
        activity=[]
        for a in fact.get('activity',[]):
            q=pick(a,('turn_id','observed_date'));q['countries']=[pick(c,('country','attempted_new_actions','confirmed_new_actions'))for c in a.get('countries',[])];activity.append(q)
        usage=fact.get('provider_usage')or{}
        calls=[{'country':c.get('country'),'usage':{k:v for k,v in c.get('usage',{}).items()
            if k in ('prompt_tokens','completion_tokens','total_tokens','input_tokens','output_tokens')and type(v)is int and v>=0}}for c in usage.get('calls',[])]
        result['facts']={'schema':'iron.host-backstage-evidence.v1','activity_scope':'completed_previous_turns_only','activity':activity,
            'adjudication':{'counts':pick(adj.get('counts',{}),CATEGORIES),'countries':countries},
            'provider_usage':{'calls':calls,'calls_without_usage':usage.get('calls_without_usage',0)},'public_events':[]}
    else:raise ValueError('Unknown verified show event kind')
    return result

def deal_repair_messages(value,error,summary,tags,*,priced_deals=False,topic_refusals=False):
    from negotiation_agenda import deal_guidance
    return [
      {'role':'system','content':'你刚才的公开消息尚未发布，报价结构或公开台账校验失败。根据真实错误重新回答本轮，输出合法JSON；不要编造对方接受，不执行游戏动作。'},
      {'role':'user','content':json.dumps({'original_response':value,'validation_error':str(error),
        'public_deals':summary,'participants':list(tags),'deal_schema':deal_guidance(priced_deals,topic_refusals),
        'task':'只使用当前可见报价。输出{country,message,deals}；有效承诺仍保留，不得把旧报价伪装新报价或偷偷改变他人条件。'+(' 本场另须topic_refusals数组；没有明确议题拒绝或真实条件变化重开时填[]。'if topic_refusals else'')},ensure_ascii=False)}]
