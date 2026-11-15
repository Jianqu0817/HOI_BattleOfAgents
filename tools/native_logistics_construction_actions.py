"""Default-off own port/railway construction; reuse frozen proposals and NativeTurn saves."""
import copy
from decimal import Decimal, InvalidOperation
import re
from army_actions import many, items
import native_logistics_construction as sdk

FLAG='native_logistics_construction'
BLOCK='logistics_construction_native'
OPERATION='native_logistics_construction_v3'
PORT='logistics.port.upgrade'
PORT_CANCEL='logistics.port.cancel'
RAIL='logistics.railway.upgrade'
RAIL_CANCEL='logistics.railway.cancel'
PROPOSALS={PORT:{'province_id','building_type_id'},PORT_CANCEL:{'line_handle'},RAIL:{'province_a','province_b'},RAIL_CANCEL:{'line_handle'}}
FIELDS={k:v|{'expected_date','before','quote'} for k,v in PROPOSALS.items()}
PORT_TYPE=12790  # Current fixed-build runtime catalog + independent naval_base save witness.

def ready(s):
    return isinstance(s,dict) and s.get('operation')==OPERATION and s.get('experimental') is False and all(s.get(k)is True for k in ('ready','abi_ready','live_validated','normal_command_queue','port_enqueue','port_cancel','railway_upgrade','railway_cancel','mode0_prepend'))
def enabled(b):return isinstance(b,dict) and b.get('enabled')is True and ready(b.get('capabilities'))
def _native(raw,tag,date):
    if not isinstance(raw,dict) or raw.get('operation')!=OPERATION or raw.get('experimental')is not False or raw.get('country')!=tag or raw.get('date_raw')!=date or raw.get('paused')is not True or raw.get('played')is not True:raise ValueError('requires matching paused formal logistics3')
    sdk.quote_province(raw['mixed'],1,PORT_TYPE)
    rail=raw['railway']
    if rail.get('country')!=tag or rail.get('date_raw')!=date or rail.get('paused')is not True or rail.get('railway_targets_complete')is not True or rail.get('queue_count')!=raw['mixed']['snapshot']['queue_count']:raise ValueError('incomplete railway/mixed inventory')
    return copy.deepcopy(raw)
def _key(h):return f'{int(h,16)>>32}:{int(h,16)&0xffffffff}'
def _records(general):
    out={}
    for kind,value in general.items():
        for row in many(value):
            if not isinstance(row,dict) or not isinstance(row.get('id'),dict):raise ValueError('incomplete saved general queue identity')
            identity=row['id'];key=f"{identity['id']}:{identity['type']}"
            if key in out:raise ValueError('duplicate saved general queue identity')
            out[key]={'kind':kind,'row':copy.deepcopy(row)}
    return out

def saved_ledger(parsed,tag,*,world=None,port_ids=None,native_state=None):
    parsed=parsed.get('parsed',parsed)
    production=parsed['countries'][tag]['production']
    if not isinstance(production,dict):raise ValueError('complete saved production required')
    if 'general_lines' in production:
        general=production['general_lines']
    else:
        # The engine omits an empty general_lines block. Require a complete
        # independent native inventory; missing save data alone never means empty.
        raw=_native(native_state,tag,native_state['date_raw']) if isinstance(native_state,dict) else None
        if raw is None or raw['mixed']['snapshot']['country']!=tag or raw['mixed']['snapshot']['date_raw']!=raw['date_raw'] or raw['mixed']['snapshot']['queue_count']!=0 or raw['mixed']['snapshot']['lines']!=[] or raw['railway']['railways']!=[]:
            raise ValueError('omitted general_lines requires independently empty native queue')
        general={}
    if not isinstance(general,dict):raise ValueError('complete saved general queue required')
    if world is not None:
        provinces=world['provinces']
        port_ids=([int(key)for key,r in provinces.items()if r.get('controller')==tag] if isinstance(provinces,dict)else
                  [int(r.get('id',r.get('province_id')))for r in provinces if r.get('controller')==tag])
    if port_ids is None:raise ValueError('frozen own-controlled port scope required')
    ports={str(i):copy.deepcopy(parsed.get('provinces',{}).get(str(i),{}).get('buildings',{}).get('naval_base'))for i in port_ids}
    ports={i:b for i,b in ports.items()if isinstance(b,dict) and b.get('level',0)>0}
    return {'country':tag,'date':parsed['date'],'general_lines':copy.deepcopy(general),'records':_records(general),'ports':ports}

def state(block,tag,date_raw=None):
    date_raw=block['state']['date_raw']if date_raw is None else date_raw
    raw=_native(block['state'],tag,date_raw);saved=block['saved']
    if saved.get('country')!=tag or block.get('saved_date_raw')!=date_raw or not isinstance(saved.get('ports'),dict):raise ValueError('requires matching own saved queue and ports')
    lines=raw['mixed']['snapshot']['lines'];records=saved['records']
    if {_key(r['handle'])for r in lines}!=set(records):raise ValueError('complete saved/native general queue identities differ')
    for r in lines:
        row=records[_key(r['handle'])]['row']
        if row.get('priority')!=r['priority']:raise ValueError('saved/native general priority differs')
        ref=r.get('reference')
        if ref and ref['location_kind']=='province' and ref['building_type_id']==PORT_TYPE:
            if row.get('building')!={'template':'naval_base','location':ref['location_id']} or row.get('amount')!=r['amount_raw']:raise ValueError('saved/native port target differs')
    for r in raw['railway']['railways']:
        row=records[_key(r['handle'])]['row']
        if items(row.get('rail_way'))!=r['path']or row.get('base')!=r['from_level']or row.get('target')!=r['to_level']:raise ValueError('saved/native railway full target differs')
    return {'native':raw,'saved':copy.deepcopy(saved)}

def resources(kind,args):return [('construction.queue',None),('construction.enqueue',None)]
def _selected(current,handle,rail=False):
    rows=current['native']['railway']['railways']if rail else current['native']['mixed']['snapshot']['lines']
    rows=[r for r in rows if r.get('handle')==handle]
    if len(rows)!=1:raise ValueError('select an actual unique owned queue handle')
    return rows[0]
def _wire(kind,target,current,quote=None,post=False):
    raw=current['native'];tag=raw['country'];date=raw['date_raw'];stage='post'if post else'build';count=raw['mixed']['snapshot']['queue_count']
    if kind==RAIL:
        if quote is None:return f"railway_quote {tag} {target['province_a']} {target['province_b']}"
        q=sdk.quote_railway(quote)
        if (q.country,q.date_raw,q.queue_count,q.province_a,q.province_b)!=(tag,date,count,target['province_a'],target['province_b']):raise ValueError('normal edge quote differs from selected frozen target')
        return q.payload(post=post)
    if kind==RAIL_CANCEL:return sdk.quote_railway_cancel(raw['railway'],target['line_handle']).payload(post=post)
    if kind==PORT:
        if type(target['province_id'])is not int or target['building_type_id']!=PORT_TYPE or str(target['province_id'])not in current['saved']['ports']:raise ValueError('select an existing frozen own-controlled naval_base')
        q=sdk.quote_province(raw['mixed'],target['province_id'],target['building_type_id'])
        if q.target_amount:raise ValueError('port already has a queued upgrade')
        return q.payload(post=post)
    row=_selected(current,target['line_handle']);ref=row.get('reference')
    if row.get('amount_raw')!=1 or not ref or ref.get('location_kind')!='province' or ref.get('building_type_id')!=PORT_TYPE or str(ref['location_id'])not in current['saved']['ports']:raise ValueError('cancel requires actual one-level own port queue')
    return f"port_cancel_{stage} {tag} {date} {count} {row['handle']} {ref['location_id']} {PORT_TYPE}"

def quote_payload(tag,kind,target,block,date_raw):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not enabled(block):raise ValueError('logistics construction requires explicit opt-in and target-only proposal')
    return OPERATION,_wire(kind,target,state(block,tag,date_raw))
def receipt_ready(r,kind,args=None,*,posted,quote=None):
    if not isinstance(r,dict)or r.get('ok')is not True or r.get('operation')!=OPERATION or r.get('experimental')is not False or r.get('posted')is not posted or r.get('can_execute')is not True or r.get('probe_snapshot_unchanged')is not True or not(r.get('constructed_verified')is True or r.get('normal_constructor_verified')is True):return False
    if posted and r.get('queue_accepted')is not True:return False
    if not posted and r.get('queue_accepted')is not False:return False
    if args is None:return True
    try:
        raw=args['before']['native'];tag=raw['country'];date=args['expected_date'];count=raw['mixed']['snapshot']['queue_count']
        expected={'country':tag,'date_raw':date,'before_queue_count':count}
        if kind==PORT:
            q=sdk.quote_province(raw['mixed'],args['province_id'],args['building_type_id'])
            expected.update(province_id=args['province_id'],building_type_id=args['building_type_id'],expected_target_amount_raw=q.target_amount,amount=1)
        elif kind==RAIL:
            q=sdk.quote_railway(args['quote'])
            expected.update(province_a=q.province_a,province_b=q.province_b,before_level=q.level,target_level=q.target_level,expected_target_aggregate=q.target_aggregate)
        elif kind==PORT_CANCEL:
            row=_selected(args['before'],args['line_handle']);ref=row['reference']
            expected.update(province_id=ref['location_id'],building_type_id=ref['building_type_id'],expected_target_amount_raw=1,amount=1)
            if int(r.get('handle','0'),16)!=int(args['line_handle'],16):return False
        elif kind==RAIL_CANCEL:
            q=sdk.quote_railway_cancel(raw['railway'],args['line_handle'])
            expected.update(province_a=q.province_a,province_b=q.province_b,from_level=q.from_level,to_level=q.to_level,delta=-1)
            if int(r.get('handle','0'),16)!=int(args['line_handle'],16):return False
        else:return False
        return all(r.get(k)==v for k,v in expected.items())
    except(KeyError,ValueError,TypeError):return False

def bind(kind,target,block,tag,date_raw,quote):
    quote_payload(tag,kind,target,block,date_raw)
    current=state(block,tag,date_raw)
    if kind==RAIL:_wire(kind,target,current,quote)
    elif not receipt_ready(quote,kind,posted=False):raise ValueError('normal port/cancel quote rejected')
    args={**copy.deepcopy(target),'expected_date':date_raw,'before':current,'quote':copy.deepcopy(quote)}
    if kind!=RAIL and not receipt_ready(quote,kind,args,posted=False):raise ValueError('normal quote target differs from frozen logistics selection')
    payload(tag,kind,args,build=True)
    return args
def payload(tag,kind,args,*,build=False):
    if set(args)!=FIELDS[kind]:raise ValueError('wrong frozen logistics fields')
    raw=_native(args['before']['native'],tag,args['expected_date'])
    if kind!=RAIL and not receipt_ready(args['quote'],kind,args,posted=False):raise ValueError('frozen normal logistics quote changed')
    return OPERATION,_wire(kind,args,dict(args['before'],native=raw),args['quote'],post=not build)
def build_ready(receipt,kind,args):return receipt_ready(receipt,kind,args,posted=False)
def baseline(kind,args,current):
    if current!=args['before']:raise ValueError('complete matching logistics native/save baseline changed')

def created_identities(args,current):
    old={r['handle']for r in args['before']['native']['mixed']['snapshot']['lines']}
    return [r['handle']for r in current['native']['mixed']['snapshot']['lines']if r['handle']not in old]
def terminal_saved(parsed, tag, date_raw, action, neighbors=(), *, native_world=None):
    """Minimal same-date save witness; railway level is decoded, never inferred from a province maximum."""
    from own_railways import own_railways
    result = {'country': tag, 'date_raw': date_raw, 'date': parsed.get('date')}
    if action['kind'] == PORT:
        result['port'] = copy.deepcopy(parsed.get('provinces', {}).get(str(action['province_id']), {}).get('buildings', {}).get('naval_base'))
    elif action['kind'] == RAIL:
        result['railways'] = own_railways(parsed, tag, list(neighbors), date_raw, native_world=native_world)
    return result


def terminal(kind, args, current, *, created_handle=None):
    """Queue retention or independently saved completed structure, with explicit unknown."""
    result = {'status': 'unknown', 'verified': False, 'completed': False,
              'target_level': None, 'actual_level': None}
    try:
        raw = current['native']
        _native(raw, args['before']['native']['country'], raw['date_raw'])
        handles = {r['handle']: r for r in raw['mixed']['snapshot']['lines']}
        if kind in (PORT_CANCEL, RAIL_CANCEL):
            if args['line_handle'] not in handles:
                result.update(status='cancelled', verified=True)
            return result
        if not isinstance(created_handle, list) or len(created_handle) != 1:
            return result
        target = (args['before']['saved']['ports'][str(args['province_id'])]['level'] + 1
                  if kind == PORT else args['quote']['target_level'])
        result['target_level'] = target
        if created_handle[0] in handles:
            row = handles[created_handle[0]]
            matches = (row.get('reference') == dict(location_kind='province', location_id=args['province_id'], building_type_id=PORT_TYPE, slot_id=0)
                       if kind == PORT else any(r['handle'] == created_handle[0] and r['path'] == [args['province_a'], args['province_b']]
                                                and r['to_level'] == target for r in raw['railway']['railways']))
            if matches:
                result.update(status='in_progress', verified=True)
            return result
        saved = current.get('terminal_saved') or {}
        if saved.get('country') != raw['country'] or saved.get('date_raw') != raw['date_raw']:
            return result
        # Calendar identity is independently checked against the paused control by the caller/auditor.
        if kind == PORT:
            level = (saved.get('port') or {}).get('level')
        else:
            levels = []
            for source, target_province in ((args['province_a'], args['province_b']), (args['province_b'], args['province_a'])):
                rows = [r for r in saved.get('railways', []) if r['province_id'] == source and r['availability'] == 'decoded']
                edges = [e['level'] for r in rows for e in r['edges'] if e['neighbor_id'] == target_province]
                if len(rows) != 1 or len(edges) != 1:
                    return result
                levels.append(edges[0])
            level = min(levels)
        if type(level) is not int or level < 0:
            return result
        result['actual_level'] = level
        if level >= target:
            result.update(status='completed', verified=True, completed=True)
        return result
    except (KeyError, ValueError, TypeError):
        return result


def _native_effect(kind,args,current,*,created_handle=None,after_clock=False):
    old=args['before']['native'];new=current['native'];left=old['mixed']['snapshot']['lines'];right=new['mixed']['snapshot']['lines']
    if after_clock:
        return terminal(kind, args, current, created_handle=created_handle)['verified']
    if new['date_raw']!=args['expected_date']:return False
    if kind==RAIL:return sdk.railway_mixed_readback(sdk.quote_railway(args['quote']),old['mixed'],new['mixed'],new['railway'])['normal_mode0_prepend_verified']
    if kind==PORT:
        q=sdk.quote_province(old['mixed'],args['province_id'],PORT_TYPE)
        return len(right)==len(left)+1 and right[:-1]==left and right[-1].get('priority')==len(left)and sdk.province_readback(q,new['mixed'])['queued_level_observed']and old['railway']['railways']==new['railway']['railways']
    expected=[copy.deepcopy(r)for r in left if r['handle']!=args['line_handle']]
    for i,r in enumerate(expected):r['priority']=i
    if right!=expected:return False
    oldrail=[r for r in old['railway']['railways']if r['handle']!=args['line_handle']]
    return new['railway']['railways']==oldrail

def _without_allocation(record):
    value=copy.deepcopy(record)
    for field in ('active_factories','speed'):value['row'].pop(field,None)
    return value


def allocation_ledger(old,new):
    """Same-hour normal CIC reassignment; missing saved allocation scalars encode zero."""
    rows=[];known=True;total_a=total_b=0;speed_a=speed_b=Decimal(0);retained_reallocated=False
    rates_preserved=True
    for key in sorted(set(old)|set(new)):
        a=old.get(key,{}).get('row',{});b=new.get(key,{}).get('row',{})
        raw_a={k:copy.deepcopy(a[k]) for k in ('active_factories','speed') if k in a}
        raw_b={k:copy.deepcopy(b[k]) for k in ('active_factories','speed') if k in b}
        try:
            ca=a.get('active_factories',0);cb=b.get('active_factories',0)
            if type(ca)is not int or type(cb)is not int or min(ca,cb)<0:raise ValueError('invalid CIC count')
            sa=Decimal(str(a.get('speed',0)));sb=Decimal(str(b.get('speed',0)))
            if not sa.is_finite() or not sb.is_finite() or min(sa,sb)<0:raise ValueError('invalid construction speed')
            total_a+=ca;total_b+=cb;speed_a+=sa;speed_b+=sb
            # Allocated but zero/unknown speed cannot prove a normal reassignment.
            if (ca==0)!=(sa==0) or (cb==0)!=(sb==0):known=False
            if key in old and key in new:
                if ca!=cb:retained_reallocated=True
                if ca==cb and sa!=sb:rates_preserved=False
                if ca and cb and sa*cb!=sb*ca:rates_preserved=False
            change={'active_factories':cb-ca,'speed':str(sb-sa)}
        except (ValueError,TypeError,InvalidOperation):
            known=False;change=None
        rows.append({'saved_identity':key,'before_present':key in old,'after_present':key in new,
                     'before':raw_a,'after':raw_b,'delta':change})
    return {'rows':rows,'known':known,'retained_line_reallocated':retained_reallocated,
            'retained_speed_per_factory_preserved':rates_preserved,
            'total_active_factories_before':total_a if known else None,
            'total_active_factories_after':total_b if known else None,
            'total_speed_before':str(speed_a) if known else None,'total_speed_after':str(speed_b) if known else None,
            'active_factories_conserved':known and total_a==total_b,
            'verified_reallocation':known and retained_reallocated and rates_preserved and total_a==total_b}


def impact(kind,args,before,current):
    good=_native_effect(kind,args,current);old=before['saved']['records'];new=current['saved']['records'];created=created_identities(args,current)
    selected=_key(args['line_handle'])if kind in (PORT_CANCEL,RAIL_CANCEL)else None
    priorities={_key(r['handle']):r['priority']for r in current['native']['mixed']['snapshot']['lines']}
    preserved=True;intrinsic_preserved=True
    for k,v in old.items():
        if k==selected:continue
        expected=copy.deepcopy(v)
        if k in priorities:expected['row']['priority']=priorities[k]
        if new.get(k)!=expected:preserved=False
        if k not in new or _without_allocation(new[k])!=_without_allocation(expected):intrinsic_preserved=False
    extra=set(new)-set(old)
    identities_match=(len(extra)==1 and extra=={_key(h)for h in created} and set(old)<=set(new) if kind in (PORT,RAIL) else not extra and set(new)==set(old)-{selected})
    preserved=preserved and identities_match
    intrinsic_preserved=intrinsic_preserved and identities_match
    allocations=allocation_ledger(old,new)
    reallocated=intrinsic_preserved and allocations['verified_reallocation']
    same_date=before['saved']['date']==current['saved']['date']
    ports=before['saved']['ports']==current['saved']['ports']
    removed=copy.deepcopy(old.get(selected))if selected else None
    return dict(verified=good and (preserved or reallocated) and ports and same_date,native_exact_queue_effect=good,saved_other_lines_exact_except_priority=preserved,
                saved_other_lines_intrinsic_fields_preserved=intrinsic_preserved,same_saved_date=same_date,
                normal_cic_reallocation_verified=reallocated,allocation_ledger=allocations,
                built_ports_unchanged=ports,created_logistics=created,removed_saved_line=removed,
                completed=False,cost=None,work=None,refund=None,progress_semantics='removed line preserves original produced/work; no full-refund claim')
def effect(kind,args,current,*,before=None,after_clock=False,created_handle=None,**kw):
    try:return _native_effect(kind,args,current,after_clock=True,created_handle=created_handle)if after_clock else impact(kind,args,before or args['before'],current)['verified']
    except(KeyError,ValueError,TypeError):return False

def collections(block,tag,date):
    cur=state(block,tag,date)
    return {'native_logistics_ports':[dict(id=p,province_id=int(p),building_type_id=PORT_TYPE,saved_building=copy.deepcopy(b),country=tag,date_raw=date,cost=None,completion_time=None)for p,b in cur['saved']['ports'].items()],
            'native_logistics_queue':[dict(copy.deepcopy(row),id=row['handle'],country=tag,date_raw=date,saved=cur['saved']['records'][_key(row['handle'])])for row in cur['native']['mixed']['snapshot']['lines']],
            'native_logistics_railways':[dict(copy.deepcopy(row),id=row['handle'],country=tag,date_raw=date)for row in cur['native']['railway']['railways']]}

def domain(kind):
    if kind not in FIELDS:raise ValueError('unknown logistics construction action')
    return {'flag':FLAG,'block':BLOCK,'operation':OPERATION}
