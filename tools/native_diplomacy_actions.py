"""Explicit military-access player actions over frozen v5. No implicit RPC or replay."""
import copy
from native_diplomacy_requests import OPERATION_V5 as OPERATION, _tag, _handle, _reply_payload
from native_diplomacy_context import ready, inbox

SEND='diplomacy.access.send'
REPLY='diplomacy.access.reply'
FLAGS={SEND:'native_diplomacy_send', REPLY:'native_diplomacy_reply'}
PROPOSALS={SEND:{'recipient'}, REPLY:{'incoming_handle','decision'}}
COMMON={'process_identity','own_native_index','expected_date','actor','recipient','actor_index','recipient_index',
        'expected_requested_matches','expected_reverse_matches'}
FIELDS={SEND:COMMON|{'expected_local_post_date_raw'},
        REPLY:COMMON|{'incoming_handle','action_handle','action_date_raw','decision','expected_unqualified_count'}}

def state(block,country,date_raw,own_index=None):
    if (not isinstance(block,dict) or not ready(block.get('capabilities')) or block.get('country')!=country
        or block.get('date_raw')!=date_raw or type(block.get('country_index')) is not int
        or (own_index is not None and block['country_index']!=own_index)):
        raise ValueError('diplomacy action country/date/capability mismatch')
    return copy.deepcopy(block)

def enabled(block,kind):
    return block.get('enabled',{}).get(FLAGS[kind]) is True

def bind(kind,target,block,*,country,date_raw,own_index):
    b=state(block,country,date_raw,own_index)
    if kind not in PROPOSALS or set(target)!=PROPOSALS[kind] or not enabled(b,kind):
        raise ValueError('diplomacy action requires its separate explicit opt-in')
    args={'own_native_index':own_index,'expected_date':date_raw,'process_identity':copy.deepcopy(b['process_identity'])}
    if kind==SEND:
        recipient=_tag(target['recipient'])
        if recipient==country:raise ValueError('cannot request own military access')
        pair=b.get('outgoing',{}).get(recipient)
        if not isinstance(pair,dict):raise ValueError('recipient has no captured sender-only baseline')
        relation=pair['relation'];out=pair['outgoing']
        args.update(actor=country,recipient=recipient,expected_local_post_date_raw=out.get('local_post_date_raw'))
        # A local record is not a persistent outbox, nor authority to send again.
        if out.get('local_queue_accepted') is True:raise ValueError('prior local Post requires reconciliation; no automatic resend')
        if recipient in b.get('outgoing_target_index',{}).get('targets',{}):
            raise ValueError('prior own Post journal requires reconciliation; unavailable local evidence is not permission to resend')
    else:
        handle=_handle(target['incoming_handle'],'incoming_handle')
        rows=[r for r in b.get('inbox',{}).get('requests',[]) if r['incoming_handle'].lower()==handle]
        if len(rows)!=1:raise ValueError('exact pending wrapper absent or ambiguous')
        row=rows[0]
        if row.get('from_tag_known') is not True:raise ValueError('sender TAG unknown; reply cannot bind directed relation')
        if target['decision'] not in {'accept','reject'}:raise ValueError('decision must be accept or reject')
        relation=b['incoming_relations'][handle]
        args.update(actor=row['from_tag'],recipient=country,incoming_handle=handle,
                    action_handle=_handle(row['action_handle'],'action_handle'),
                    action_date_raw=row['action_date_raw'],decision=target['decision'],expected_unqualified_count=b['inbox']['unqualified_count'])
    args.update(actor_index=relation['actor_index'],recipient_index=relation['recipient_index'],
                expected_requested_matches=relation['requested_direction_matches'],
                expected_reverse_matches=relation['reverse_direction_matches'])
    if args['expected_requested_matches']!=0:raise ValueError('requested relation already active or ambiguous')
    baseline(kind,args,read_state(b,kind,args))
    payload(country,kind,args,build=True)
    return args

def payload(country,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong frozen diplomacy fields')
    identity=args['process_identity']
    if (not isinstance(identity,dict) or set(identity)!={'pid','creation_time'}
        or any(type(v) is not int or v<=0 for v in identity.values())):raise ValueError('diplomacy requires exact originating process identity')
    for k in ('own_native_index','expected_date','actor_index','recipient_index'):
        if type(args[k]) is not int or args[k]<=0:raise ValueError('invalid diplomacy native identity/date')
    if args['actor_index']==args['recipient_index']:raise ValueError('distinct diplomacy participants required')
    for k in ('expected_requested_matches','expected_reverse_matches'):
        if type(args[k]) is not int or args[k]<0:raise ValueError('invalid relation inventory')
    actor,recipient=_tag(args['actor']),_tag(args['recipient'])
    if kind==SEND:
        if country!=actor or args['own_native_index']!=args['actor_index']:raise ValueError('send actor ownership mismatch')
        wire=f"{'probe' if build else 'post'}_access {args['expected_date']} {actor} {recipient}"
    else:
        if country!=recipient or args['own_native_index']!=args['recipient_index']:raise ValueError('reply recipient ownership mismatch')
        if type(args['action_date_raw']) is not int:raise ValueError('pending action date must remain exact')
        wire=_reply_payload('probe_reply' if build else 'post_reply',args['expected_date'],country,
                            args['incoming_handle'],args['actor_index'],args['action_handle'],args['decision'])
    return OPERATION,wire

def read_state(block,kind,args):
    if kind==SEND:return copy.deepcopy(block['outgoing'][args['recipient']])
    return {'inbox':copy.deepcopy(block['inbox']), 'relation':copy.deepcopy(block['incoming_relations'][args['incoming_handle']])}

def read_wires(country,kind,args,date):
    relation=f"read_access {date} {args['actor']} {args['recipient']}"
    return ([('outgoing',f"read_outgoing {date} {country} {args['recipient']}"),('relation',relation)] if kind==SEND
            else [('inbox',f'inbox {date} {country}'),('relation',relation)])

def baseline(kind,args,raw):
    r=raw['relation']
    if (r.get('ok') is not True or r.get('paused') is not True or r.get('date_raw')!=args['expected_date']
        or r.get('played_index')!=args['own_native_index'] or r.get('actor_index')!=args['actor_index']
        or r.get('recipient_index')!=args['recipient_index']
        or r.get('requested_direction_matches')!=args['expected_requested_matches']
        or r.get('reverse_direction_matches')!=args['expected_reverse_matches']):raise ValueError('diplomacy relation baseline changed')
    if r.get('requested_direction')!='actor_to_recipient' or r.get('relation_owner')!='actor_country':raise ValueError('diplomacy direction/owner not established')
    if kind==SEND:
        o=raw['outgoing']
        if (o.get('ok') is not True or o.get('actor')!=args['actor'] or o.get('recipient')!=args['recipient']
            or o.get('date_raw')!=args['expected_date'] or o.get('delivery_status')!='unknown' or o.get('recipient_decision')!='unknown'):
            raise ValueError('sender-only outgoing scope/date mismatch')
        if o.get('local_post_date_raw')!=args['expected_local_post_date_raw'] or o.get('local_queue_accepted') is True:
            raise ValueError('local outgoing baseline changed; no resend')
    else:
        pending=raw['inbox']
        inbox(dict(country=args['recipient'],country_index=args['own_native_index'],
                   capabilities=dict(operation=OPERATION,ready=True,abi_ready=True,supported_action_types=['ask_military_access']),inbox=pending),
              args['recipient'],args['expected_date'],args['own_native_index'])
        if pending['unqualified_count']!=args['expected_unqualified_count']:raise ValueError('unknown pending inventory changed')
        rows=pending['requests']
        wanted=[r for r in rows if r.get('incoming_handle','').lower()==args['incoming_handle']]
        if (len(wanted)!=1 or any(wanted[0].get(k)!=args[a] for k,a in (
            ('action_handle','action_handle'),('from_index','actor_index'),('to_index','recipient_index'),
            ('action_date_raw','action_date_raw'))) or wanted[0].get('action_type')!='ask_military_access'):
            raise ValueError('exact pending wrapper/action/sender/recipient/date changed')

def receipt_ready(raw,args,*,country,posted):
    kind=REPLY if 'decision' in args else SEND
    if (raw.get('ok') is not True or raw.get('posted') is not posted or raw.get('queue_accepted') is not posted
        or any(raw.get(k) is not True for k in ('normal_ui_available','command_constructed','can_execute'))):return False
    if kind==SEND:
        return (raw.get('operation')==('post_access' if posted else 'probe_access')
            and raw.get('kind')=='native_diplomacy_request' and raw.get('action_type')=='ask_military_access'
            and raw.get('action_constructed') is True and raw.get('actor')==args['actor']
            and raw.get('recipient')==args['recipient'] and raw.get('date_raw')==args['expected_date']
            and raw.get('cost_raw') is None and raw.get('cooldown_raw') is None
            and raw.get('cost_semantics')=='unknown' and raw.get('cooldown_semantics')=='unknown')
    valid=(raw.get('operation')==('post_reply' if posted else 'probe_reply')
        and raw.get('kind')=='native_incoming_diplomatic_response' and raw.get('request_type')=='ask_military_access'
        and raw.get('request_action_verified') is True and raw.get('recipient')==country
        and raw.get('from_index')==args['actor_index'] and raw.get('incoming_handle')==args['incoming_handle']
        and raw.get('action_handle')==args['action_handle'] and raw.get('decision')==args['decision']
        and raw.get('incoming_status')==0 and raw.get('incoming_normal')==1
        and raw.get('response_status_code')==(2 if args['decision']=='accept' else 1))
    return valid and (args['decision']=='reject' or all(raw.get(k) is True for k in
        ('followup_preflight_checked','followup_action_verified','followup_command_constructed','followup_action_eligible','followup_can_execute')))

def build_ready(raw,args,*,country):return receipt_ready(raw,args,country=country,posted=False)

def effect(kind,args,raw,*,after_clock=False):
    r=raw['relation']
    if (r.get('ok') is not True or r.get('paused') is not True or r.get('actor_index')!=args['actor_index']
        or r.get('recipient_index')!=args['recipient_index'] or r.get('played_index')!=args['own_native_index']
        or (r.get('date_raw')!=args['expected_date'] if not after_clock else r.get('date_raw',0)<args['expected_date'])):return False
    if kind==SEND:return False  # Submission is a separate milestone, never a diplomatic effect.
    if r.get('requested_direction')!='actor_to_recipient' or r.get('relation_owner')!='actor_country':return False
    pending=raw['inbox']
    if (pending.get('ok') is not True or pending.get('recipient_index')!=args['own_native_index']
        or pending.get('played_index')!=args['own_native_index'] or pending.get('date_raw')!=r['date_raw']
        or pending.get('unqualified_count')!=args['expected_unqualified_count']
        or pending.get('native_count')!=len(pending.get('requests',[]))+pending.get('unqualified_count',-1)):return False
    if any(row.get('incoming_handle')==args['incoming_handle'] or row.get('action_handle')==args['action_handle'] for row in pending['requests']):return False
    return (r.get('requested_direction_matches')==(1 if args['decision']=='accept' else args['expected_requested_matches'])
        and r.get('active') is (args['decision']=='accept')
        and r.get('reverse_direction_matches')==args['expected_reverse_matches'])

def resources(kind,args):return [('diplomacy.access.pair','/'.join(sorted((args['actor'],args['recipient']))))]

def collect(call,country,date_raw,own_index,tags,capabilities,flags,*,target_index=None):
    b=dict(country=country,date_raw=date_raw,country_index=own_index,capabilities=capabilities,
           enabled=copy.deepcopy(flags),outgoing={},incoming_relations={})
    if flags.get(FLAGS[SEND]):
        if target_index is not None:b['outgoing_target_index']=copy.deepcopy(target_index)
        tracked=(target_index or {}).get('targets',{})
        for other in [*tags,*sorted(set(tracked)-set(tags))]:
            if other==country:continue
            b['outgoing'][other]={key:call('call',OPERATION,wire) for key,wire in read_wires(country,SEND,
                {'actor':country,'recipient':other},date_raw)}
    if flags.get(FLAGS[REPLY]):
        b['inbox']=call('call',OPERATION,f'inbox {date_raw} {country}')
        inbox(dict(country=country,country_index=own_index,capabilities=capabilities,inbox=b['inbox']),country,date_raw,own_index)
        for row in b['inbox']['requests']:
            if row.get('from_tag_known') is True:
                b['incoming_relations'][row['incoming_handle'].lower()]=call('call',OPERATION,
                    f"read_access {date_raw} {row['from_tag']} {country}")
    return state(b,country,date_raw,own_index)


def submission(args,raw,*,after_clock=False):
    o=raw.get('outgoing',{})
    return (o.get('ok') is True and o.get('kind')=='sender_diplomacy_result'
        and o.get('actor')==args['actor'] and o.get('recipient')==args['recipient']
        and (o.get('date_raw')==args['expected_date'] if not after_clock else o.get('date_raw',0)>=args['expected_date'])
        and o.get('local_queue_accepted') is True and o.get('local_post_date_raw')==args['expected_date']
        and o.get('delivery_status')=='unknown' and o.get('recipient_decision')=='unknown'
        and o.get('effect_attributed_to_local_request') is False)


def check_process(game,identity):
    if identity!={'pid':game.pid,'creation_time':game.creation_time}:
        raise RuntimeError('diplomacy process identity changed; freeze new observation, never replay old handles')

def extend_sender_target(block,recipient,reads):
    """Validate one explicitly proposed foreign target; never enumerate its private state."""
    recipient=_tag(recipient)
    b=state(block,block['country'],block['date_raw'],block['country_index'])
    if not enabled(b,SEND) or recipient==b['country'] or recipient in b['outgoing']:
        raise ValueError('target extension must add one distinct uncaptured send target')
    if not isinstance(reads,dict) or set(reads)!={'identity','outgoing','relation'}:
        raise ValueError('sender target requires exactly public identity and sender relation/Post reads')
    identity=reads['identity'];relation=reads['relation']
    if (identity.get('ok') is not True or identity.get('kind')!='public_country_identity'
        or identity.get('requested_tag')!=recipient or identity.get('tag')!=recipient or identity.get('tag_known') is not True
        or identity.get('date_raw')!=b['date_raw'] or identity.get('private_inbox_read') is not False
        or identity.get('index')!=relation.get('recipient_index')):
        raise ValueError('target public country identity/date/relationship mismatch')
    pair={k:copy.deepcopy(reads[k]) for k in ('outgoing','relation')}
    b['outgoing'][recipient]=pair
    # Reuse the full send ownership/date/direction/previous-Post guards.
    bind(SEND,{'recipient':recipient},b,country=b['country'],date_raw=b['date_raw'],own_index=b['country_index'])
    return b


def supplement_wires(country,recipient,date):
    return [('identity',f'country_identity {date} {_tag(recipient)}'),*read_wires(country,SEND,{'actor':country,'recipient':recipient},date)]

def target_index_from_records(records,country):
    """Own submitted/unknown target discovery, not a persistent engine outbox."""
    import re
    targets={}
    for record in records:
        intent=record.get('intent',{})
        if intent.get('operation')!=OPERATION:continue
        words=intent.get('payload','').split()
        if len(words)!=4 or words[0]!='post_access' or words[2]!=country:continue
        if not words[1].isdigit() or int(words[1])<=0 or not re.fullmatch('[A-Z]{3}',words[3]) or words[3]==country:continue
        receipt=record.get('receipt',{})
        raw=receipt.get('result',{})
        raw=raw if isinstance(raw,dict) else {}
        matched=(record.get('status')=='received' and receipt.get('id')==intent.get('request_id')
                 and receipt.get('thread_id')==receipt.get('main_thread_id'))
        if matched and raw.get('posted') is False and raw.get('queue_accepted') is False:continue
        confirmed=(matched and receipt.get('ok') is True and raw.get('ok') is True
            and raw.get('posted') is True and raw.get('queue_accepted') is True
            and raw.get('actor')==country and raw.get('recipient')==words[3] and raw.get('date_raw')==int(words[1]))
        source=dict(request_id=intent.get('request_id'),source_process_identity={k:intent.get(k) for k in ('pid','creation_time')},
                    post_date_raw=int(words[1]),outcome='queue_accepted' if confirmed else 'unknown',source='own_native_request_journal')
        targets.setdefault(words[3],[]).append(source)
    return {'schema':'iron.diplomacy-own-targets.v1','country':country,
            'semantics':'historical_target_index_not_current_delivery_or_persistent_outbox',
            'targets':{tag:sorted(rows,key=lambda r:str(r['request_id'])) for tag,rows in sorted(targets.items())}}


def read_target_journals(folder):
    import json
    from pathlib import Path
    return [json.loads(path.read_text(encoding='utf-8')) for path in sorted(Path(folder).glob('*.json'))]


def validate_target_index(block,journals):
    """Bind declared historical sources to their original journals, not current DLL evidence."""
    index=block['outgoing_target_index']
    ids=[source['request_id'] for rows in index['targets'].values() for source in rows]
    if len(set(ids))!=len(ids):raise ValueError('duplicate own outgoing target source')
    records=[journals[rid] for rid in ids]
    if target_index_from_records(records,block['country'])!=index:
        raise ValueError('outgoing target index differs from own native journals')
    if not set(index['targets'])<=set(block['outgoing']):raise ValueError('historical target missing sender readback')
    return True
