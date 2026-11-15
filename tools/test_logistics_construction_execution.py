"""Four target-only logistics phases through existing frozen proposal/NativeTurn path."""
import copy,json,tempfile,unittest
from pathlib import Path
import native_logistics_construction_actions as a
from native_observation import IDENTITY,merge_proposal_candidates,validate_request,to_native_plan
from native_proposals import build_player_proposals
from native_turn import NativeTurn,validate_plan
from test_recruitment_execution import RecruitmentGame
from test_native_recruitment_actions import DATE
from test_native_observation import observe,snapshot

H='0x445100001269'
P='0x10780000003b'
def state(kind,after=False):
    old=[dict(handle='0xdc60000003b',id=3526,type=59,kind='building_construction',priority=0,amount_raw=1,reference=dict(location_kind='state',location_id=62,building_type_id=19446,slot_id=0)),dict(handle='0xefd0000003b',id=3837,type=59,kind='building_construction',priority=1,amount_raw=1,reference=dict(location_kind='state',location_id=763,building_type_id=20002,slot_id=0))]
    rail=dict(handle=H,from_level=2,to_level=3,path=[375,6521])
    have=(kind in (a.PORT,a.RAIL))==after
    railway=kind in (a.RAIL,a.RAIL_CANCEL)
    lines=copy.deepcopy(old)
    if have:
        if railway:
            for r in lines:r['priority']+=1
            lines.insert(0,dict(handle=H,id=17489,type=4713,kind='railway_construction',priority=0,amount_raw=None,reference=None))
        else:lines.append(dict(handle=P,id=4216,type=59,kind='building_construction',priority=2,amount_raw=1,reference=dict(location_kind='province',location_id=374,building_type_id=12790,slot_id=0)))
    mixed=dict(ok=True,targets_complete=True,snapshot=dict(country='ITA',date_raw=DATE,paused=True,played=True,queue_count=len(lines),lines=lines))
    return dict(ok=True,operation=a.OPERATION,experimental=False,country='ITA',date_raw=DATE,paused=True,played=True,mixed=mixed,
        railway=dict(ok=True,country='ITA',date_raw=DATE,paused=True,queue_count=len(lines),railway_targets_complete=True,railways=[rail]if have and railway else[]))
def parsed(raw,date):
    general={}
    for r in raw['mixed']['snapshot']['lines']:
        row=dict(id=dict(id=r['id'],type=r['type']),priority=r['priority'],amount=1,produced=12.5,cost=6400,active_factories=15)
        if r['handle']==H:row.update(base=2,target=3,rail_way={'__items__':[375,6521]});kind='rail_way'
        else:
            ref=r['reference'];row['building']=dict(template='naval_base'if r['handle']==P else 'dockyard',location=ref['location_id']);kind='building'
        general.setdefault(kind,[]).append(row)
    return dict(date=date,countries={'ITA':{'production':{'general_lines':general}}},provinces={'374':{'buildings':{'naval_base':{'level':1,'healthy_levels':1}}}})
def capabilities():return dict(operation=a.OPERATION,experimental=False,**{k:True for k in ('ready','abi_ready','live_validated','normal_command_queue','port_enqueue','port_cancel','railway_upgrade','railway_cancel','mode0_prepend')})
class LogisticsGame(RecruitmentGame):
    def __init__(self,kind,folder,**kw):
        import native_recruitment_actions as r
        super().__init__(r.CREATE,folder,**kw)
        self.kind=kind
        self.target=({ 'province_id':374,'building_type_id':12790}if kind==a.PORT else {'province_a':375,'province_b':6521}if kind==a.RAIL else {'line_handle':P if kind==a.PORT_CANCEL else H})
    def block(self):
        raw=state(self.kind,self.posted);raw['date_raw']=self.date;raw['mixed']['snapshot']['date_raw']=self.date;raw['railway']['date_raw']=self.date
        saved=parsed(raw,f'1939.12.13.{22+self.date-DATE}')
        return dict(enabled=True,capabilities=capabilities(),state=raw,saved=a.saved_ledger(saved,'ITA',port_ids=[374]),saved_date_raw=self.date)
    def parsed(self):
        return parsed(self.block()['state'],f'1939.12.13.{22+self.date-DATE}')
    def call(self,op,payload='',*,request_id):
        if op!=a.OPERATION:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return capabilities()
        if w[0]=='list':return self.block()['state']
        if w[0]=='railway_quote':return dict(ok=True,operation=a.OPERATION,experimental=False,country='ITA',date_raw=self.date,paused=True,queue_count=2,province_a=375,province_b=6521,level=2,target_level=3,target_aggregate=0,source='native_CRailwayManager_existing_symmetric_edge')
        post=w[0].endswith('_post')
        if post:
            if self.unknown:
                from native_rpc import NativeRpcError
                raise NativeRpcError('unknown',request_id=request_id,outcome='unknown')
            self.posted=True
        bound=dict(country='ITA',date_raw=int(w[2]),before_queue_count=int(w[3]))
        if w[0].startswith('construction_enqueue_province_'):bound.update(expected_target_amount_raw=int(w[4]),province_id=int(w[5]),building_type_id=int(w[6]),amount=1)
        elif w[0].startswith('port_cancel_'):bound.update(handle=w[4],province_id=int(w[5]),building_type_id=int(w[6]),amount=1,expected_target_amount_raw=1)
        elif w[0].startswith('railway_cancel_'):bound.update(handle=w[4],from_level=int(w[5]),to_level=int(w[6]),province_a=int(w[7]),province_b=int(w[8]),delta=-1)
        else:bound.update(expected_target_aggregate=int(w[4]),province_a=int(w[5]),province_b=int(w[6]),before_level=int(w[7]),target_level=int(w[8]))
        return dict(ok=True,operation=a.OPERATION,experimental=False,constructed_verified=True,normal_constructor_verified=True,can_execute=True,probe_snapshot_unchanged=True,posted=post,queue_accepted=post,**bound)
class AllocatingLogisticsGame(LogisticsGame):
    def allocated(self,value):
        lines=value['countries']['ITA']['production']['general_lines']
        rail=lines.get('rail_way',[])
        rows=lines['building']
        rows[0].update(active_factories=14 if rail else 15,speed=233.1 if rail else 249.75)
        if rail:
            rows[1].pop('active_factories',None);rows[1].pop('speed',None)
            rail[0].update(active_factories=15,speed=225)
        else:rows[1].update(active_factories=14,speed=207.2)
        return value

    def block(self):
        value=super().block()
        source=self.allocated(parsed(value['state'],f'1939.12.13.{22+self.date-DATE}'))
        value['saved']=a.saved_ledger(source,'ITA',port_ids=[374])
        return value

    def parsed(self):
        return self.allocated(super().parsed())


class CompletingLogisticsGame(LogisticsGame):
    def __init__(self, kind, folder, *, level=None, mismatch_vector=False, stale_save=False):
        super().__init__(kind, folder)
        self.level = level if level is not None else (2 if kind == a.PORT else 3)
        self.mismatch_vector = mismatch_vector
        self.stale_save = stale_save

    def block(self):
        value = super().block()
        if self.date > DATE:
            raw = state(self.kind, False)
            raw['date_raw'] = raw['mixed']['snapshot']['date_raw'] = raw['railway']['date_raw'] = self.date
            value['state'] = raw
            value['saved'] = a.saved_ledger(parsed(raw, f'1939.12.13.{22+self.date-DATE}'), 'ITA', port_ids=[374])
        return value

    def parsed(self):
        value = parsed(self.block()['state'], f'1939.12.13.{22+self.date-DATE}')
        if self.date > DATE:
            if self.kind == a.PORT:
                value['provinces']['374']['buildings']['naval_base']['level'] = self.level
            else:
                value['provinces'].update({'375': {'buildings': {}}, '6521': {'buildings': {}}})
                value['rail_way'] = {'rail_way': {str(p): {'rail_way': {'__items__': [self.level]}} for p in (375, 6521)}}
                if self.mismatch_vector:
                    value['rail_way']['rail_way']['375']['rail_way']['__items__'].append(0)
            if self.stale_save:
                value['date'] = '1939.12.13.22'
        return value

    def call(self, op, payload='', *, request_id):
        if op == 'native_information_read_v2':
            self.calls.append((op, payload, request_id))
            _, date, province = payload.split(); province = int(province)
            return dict(ok=True, schema='iron.native-province-neighbors.v1', date_raw=int(date),
                        province_id=province, neighbor_ids=[6521 if province == 375 else 375])
        return super().call(op, payload, request_id=request_id)


def own_snapshot(game,tag='ITA'):
    raw=snapshot(tag,game.date);raw['date']=f'1939.12.13.{22+game.date-DATE}'
    raw['control']['state'].update(country=tag,country_index=game.index[tag],played_index=game.index[tag])
    if tag=='ITA':raw[a.BLOCK]=game.block()
    return raw
class LogisticsExecutionTest(unittest.TestCase):
    def build(self,g,root):
        raw=own_snapshot(g);own=observe('ITA',snapshots=raw);proposal={'type':g.kind,'args':g.target}
        record=build_player_proposals(g,root,'ITA',[proposal],own,request_prefix='logistics.fixture',audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual(len(record['accepted_candidates']),1,record['results'])
        revised=merge_proposal_candidates(own,record);request={k:revised[k]for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='fixture');validate_request(request,revised)
        other=observe('GER',snapshots=own_snapshot(g,'GER'));empty={k:other[k]for k in IDENTITY};empty.update(actions=[],reason='none')
        plan=to_native_plan({'ITA':request,'GER':empty},{'ITA':revised,'GER':other},step_hours=1)
        return plan,own,raw,record,revised,proposal
    def test_four_target_only_phases(self):
        from native_information import frozen_query
        from verify_native_campaign import audit_native_posts
        from verify_campaign import Audit
        for game_type,kind in [(LogisticsGame,k) for k in a.FIELDS]+[(AllocatingLogisticsGame,k) for k in (a.RAIL,a.RAIL_CANCEL)]:
            with self.subTest(kind=kind,game_type=game_type.__name__),tempfile.TemporaryDirectory()as temp:
                root=Path(temp);g=game_type(kind,root);plan,own,raw,record,revised,proposal=self.build(g,root)
                self.assertTrue(plan[a.FLAG]);bad=copy.deepcopy(plan);bad.pop(a.FLAG)
                with self.assertRaises(ValueError):validate_plan(bad)
                self.assertTrue(frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'native_logistics_ports','limit':50})['total'])
                runner=NativeTurn(g,plan,root/'turn',save_dir=root,save_parser=lambda p,tags,**kw:json.loads(p.read_text(encoding='utf-8')),poll_interval=0)
                result=runner.run();self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                self.assertEqual(result['effects'][0]['logistics_terminal']['status'], 'in_progress' if kind in (a.PORT,a.RAIL) else 'cancelled')
                self.assertFalse(result['effects'][0]['logistics_terminal']['completed'])
                final_save=next(i for i,e in enumerate(runner.events) if e['event']=='save_observation')
                terminal_effect=next(i for i,e in enumerate(runner.events) if e['event']=='after_clock_effect')
                self.assertLess(final_save,terminal_effect)
                immediate=next(e for e in runner.events if e['event']=='action_effect');self.assertTrue(immediate['logistics_impact']['verified'])
                if game_type is AllocatingLogisticsGame:
                    self.assertFalse(immediate['logistics_impact']['saved_other_lines_exact_except_priority'])
                    self.assertTrue(immediate['logistics_impact']['normal_cic_reallocation_verified'])
                posts=[p for op,p,_ in g.calls if op==a.OPERATION and p.split()[0].endswith('_post')];self.assertEqual(len(posts),1)
                intents=[r for r in runner.events if r['event']=='intent'];receipts={r['request_id']:r for r in runner.events if r['event']=='receipt'}
                audit=Audit(root);audit_native_posts(audit,intents,receipts,[('ITA',plan['countries'][0]['actions'][0])],runner.events,'logistics')
                self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
                from native_campaign import adapt_result
                from verify_native_campaign import audit_native_execution
                observations={'ITA':revised,'GER':observe('GER',snapshots=own_snapshot(g,'GER'))}
                (root/'requests').mkdir()
                for tag,observation in observations.items():
                    request={k:observation[k]for k in IDENTITY};request.update(actions=record['accepted_candidates']if tag=='ITA'else[],reason='fixture')
                    (root/'requests'/(tag+'.json')).write_text(json.dumps(request),encoding='utf-8')
                after_snapshots={tag:own_snapshot(g,tag)for tag in observations}
                after={'snapshots':after_snapshots,'observations':{tag:observe(tag,snapshots=value)for tag,value in after_snapshots.items()}}
                compatibility=adapt_result(result,root/'turn',root,observations,after)
                identity={'pid':100,'creation_time':200}
                journals={r['request_id']:{'intent':dict(**identity,operation=r['operation'],payload=r['payload'],request_id=r['request_id']),
                    'receipt':{'ok':True,'id':r['request_id'],'thread_id':10,'main_thread_id':10,'result':receipts[r['request_id']]['result']}}for r in intents}
                from unittest.mock import patch
                with patch('parse_save.load_save', side_effect=lambda p,tags,**kw: json.loads(p.read_text(encoding='utf-8'))):
                    audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,result,compatibility,journals,identity,'logistics',skip_save_bytes=False)
                self.assertTrue(all(c['status']=='passed'for c in audit.checks),[c for c in audit.checks if c['status']!='passed'])
                if game_type is AllocatingLogisticsGame:
                    path=root/'turn/audience_facts.jsonl';original=path.read_text(encoding='utf-8')
                    facts=[json.loads(line) for line in original.splitlines()]
                    next(e for e in facts if e['event']=='action_effect')['logistics_impact']['allocation_ledger']['total_active_factories_after']=999
                    path.write_text('\n'.join(json.dumps(e) for e in facts)+'\n',encoding='utf-8')
                    with patch('parse_save.load_save', side_effect=lambda p,tags,**kw: json.loads(p.read_text(encoding='utf-8'))):
                        audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,result,compatibility,journals,identity,'allocation_tamper',skip_save_bytes=True)
                    self.assertTrue(any(c['status']=='failed' and 'same_hour_logistics' in c['check'] for c in audit.checks))
                    path.write_text(original,encoding='utf-8')
                legacy=copy.deepcopy(result)
                for row in legacy['effects']:
                    if row['kind'] in a.FIELDS:
                        row.pop('logistics_terminal');row.pop('logistics_terminal_evidence');row['observed'].pop('terminal_saved')
                        row['inventory_after_clock_scope']='same_logistics_instances_not_hourly_training_or_resources'
                with patch('parse_save.load_save', side_effect=AssertionError('legacy audit must not require new save parsing')):
                    audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,legacy,compatibility,journals,identity,'legacy',skip_save_bytes=True)
                self.assertTrue(all(c['status']=='passed'for c in audit.checks),[c for c in audit.checks if c['status']!='passed'])

    def test_natural_completion_unknown_and_independent_audit(self):
        from native_campaign import adapt_result
        from verify_native_campaign import audit_native_execution
        from verify_campaign import Audit
        from unittest.mock import patch
        for kind, level, mismatch, expected in ((a.PORT, 2, False, 'completed'), (a.PORT, 1, False, 'unknown'),
                                                (a.RAIL, 3, False, 'completed'), (a.RAIL, 2, False, 'unknown'),
                                                (a.RAIL, 3, True, 'unknown')):
            with self.subTest(kind=kind, level=level, mismatch=mismatch), tempfile.TemporaryDirectory() as temp:
                root=Path(temp); g=CompletingLogisticsGame(kind,root,level=level,mismatch_vector=mismatch)
                plan,own,raw,record,revised,proposal=self.build(g,root)
                runner=NativeTurn(g,plan,root/'turn',save_dir=root,save_parser=lambda p,tags,**kw: json.loads(p.read_text(encoding='utf-8')),poll_interval=0)
                world={'date_raw':DATE+1,'source':{'kind':'native_read_only_memory','pid':100,'creation_time':200},
                       'provinces':{'375':{'controller':'ITA'},'6521':{'controller':'ITA'}}}
                with patch('native_capture.read_world',return_value=world):
                    result=runner.run()
                final=result['effects'][0]
                self.assertEqual(final['logistics_terminal']['status'],expected)
                self.assertEqual(final['effect_observed_after_clock'],expected=='completed')
                self.assertEqual(final['logistics_terminal']['completed'],expected=='completed')
                self.assertEqual(a.terminal(kind,plan['countries'][0]['actions'][0],final['observed'],created_handle=[])['status'],'unknown')
                bad=copy.deepcopy(final['observed']);bad['terminal_saved']['date_raw']-=1
                self.assertEqual(a.terminal(kind,plan['countries'][0]['actions'][0],bad,created_handle=final['created_logistics'])['status'],'unknown')
                self.assertTrue(next(e for e in runner.events if e['event']=='action_effect')['logistics_impact']['verified'])
                self.assertEqual(sum(op==a.OPERATION and wire.split()[0].endswith('_post') for op,wire,_ in g.calls),1)
                observations={'ITA':revised,'GER':observe('GER',snapshots=own_snapshot(g,'GER'))}
                (root/'requests').mkdir()
                for tag,observation in observations.items():
                    request={k:observation[k]for k in IDENTITY}; request.update(actions=record['accepted_candidates']if tag=='ITA'else[],reason='fixture')
                    (root/'requests'/(tag+'.json')).write_text(json.dumps(request),encoding='utf-8')
                snapshots={tag:own_snapshot(g,tag)for tag in observations}
                after={'snapshots':snapshots,'observations':{tag:observe(tag,snapshots=value)for tag,value in snapshots.items()}}
                compatibility=adapt_result(result,root/'turn',root,observations,after)
                intents=[r for r in runner.events if r['event']=='intent'];receipts={r['request_id']:r for r in runner.events if r['event']=='receipt'}
                identity={'pid':100,'creation_time':200}
                journals={r['request_id']:{'intent':dict(**identity,operation=r['operation'],payload=r['payload'],request_id=r['request_id']),
                    'receipt':{'ok':True,'id':r['request_id'],'thread_id':10,'main_thread_id':10,'result':receipts[r['request_id']]['result']}}for r in intents}
                def audit_result(candidate):
                    with patch('parse_save.load_save',side_effect=lambda p,tags,**kw:json.loads(p.read_text(encoding='utf-8'))):
                        audit=Audit(root); audit_native_execution(audit,root,root/'turn',plan,candidate,compatibility,journals,identity,'terminal',skip_save_bytes=True)
                    return audit
                audit=audit_result(result)
                self.assertTrue(all(c['status']=='passed' for c in audit.checks),[c for c in audit.checks if c['status']!='passed'])
                tampered=copy.deepcopy(result);tampered['effects'][0]['observed']['terminal_saved']['date']='1900.1.1.1'
                audit=audit_result(tampered)
                self.assertTrue(any(c['status']=='failed' and 'logistics_terminal_same_date' in c['check'] for c in audit.checks),audit.checks)
                if expected=='completed':
                    tampered=copy.deepcopy(result);tampered['effects'][0]['logistics_terminal']['actual_level']=999
                    self.assertTrue(any(c['status']=='failed' for c in audit_result(tampered).checks))
                if kind==a.RAIL:
                    ref=final['logistics_terminal_evidence']['world']
                    self.assertNotIn('provinces',ref)
                    saved_world=json.loads(Path(ref['path']).read_text(encoding='utf-8'))
                    saved_world['provinces']['375']['controller']='GER'
                    Path(ref['path']).write_text(json.dumps(saved_world),encoding='utf-8')
                    self.assertTrue(any(c['status']=='failed' for c in audit_result(result).checks))
                if kind==a.RAIL and not mismatch:
                    tampered=copy.deepcopy(result);tampered['effects'][0]['logistics_terminal_evidence']['neighbors'][0]['neighbor_ids']=[999]
                    self.assertTrue(any(c['status']=='failed' for c in audit_result(tampered).checks))

    def test_terminal_save_stale_date_stops_without_reposting(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);g=CompletingLogisticsGame(a.PORT,root,stale_save=True)
            plan,*_=self.build(g,root)
            runner=NativeTurn(g,plan,root/'turn',save_dir=root,save_parser=lambda p,tags,**kw:json.loads(p.read_text(encoding='utf-8')),poll_interval=0)
            with self.assertRaisesRegex(RuntimeError,'terminal save date'):
                runner.run()
            self.assertEqual(sum(op==a.OPERATION and wire.split()[0].endswith('_post') for op,wire,_ in g.calls),1)

    def test_receipts_bind_target_and_unchanged_probe(self):
        for kind in a.FIELDS:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory()as temp:
                root=Path(temp);g=LogisticsGame(kind,root);plan,own,raw,record,revised,proposal=self.build(g,root)
                args=record['accepted_candidates'][0]['args'];receipt=record['results'][0]['build_receipt']
                self.assertTrue(a.build_ready(receipt,kind,args))
                bad=copy.deepcopy(receipt);bad['probe_snapshot_unchanged']=False;self.assertFalse(a.build_ready(bad,kind,args))
                for field in ('country','date_raw','before_queue_count'):
                    bad=copy.deepcopy(receipt);bad[field]='wrong';self.assertFalse(a.build_ready(bad,kind,args),field)
                field='province_id'if kind in (a.PORT,a.PORT_CANCEL)else'province_a'
                bad=copy.deepcopy(receipt);bad[field]+=1;self.assertFalse(a.build_ready(bad,kind,args))
                if kind in (a.PORT_CANCEL,a.RAIL_CANCEL):
                    bad=copy.deepcopy(receipt);bad['handle']='0x99990000003b';self.assertFalse(a.build_ready(bad,kind,args))

    def test_actual_world_keyed_controller_port_scope(self):
        source=parsed(state(a.PORT),'1939.12.13.22')
        source['provinces']['999']={'buildings':{'naval_base':{'level':3}}}
        world={'provinces':{'374':{'controller':'ITA'},'999':{'controller':'GER'}}}
        ledger=a.saved_ledger(source,'ITA',world=world)
        self.assertEqual(set(ledger['ports']),{'374'})

    def test_actual_normal_cic_reallocation_and_reverse_cancel(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/logistics_rail_allocation_19390901.json').read_text(encoding='utf-8'))
        action=fixture['action'];before=fixture['before'];after=fixture['after']
        checked=a.impact(a.RAIL,action,before,after)
        self.assertTrue(checked['verified'],checked)
        self.assertFalse(checked['saved_other_lines_exact_except_priority'])
        self.assertTrue(checked['saved_other_lines_intrinsic_fields_preserved'])
        self.assertTrue(checked['normal_cic_reallocation_verified'])
        self.assertEqual(checked['allocation_ledger']['total_active_factories_before'],29)
        self.assertEqual(checked['allocation_ledger']['total_active_factories_after'],29)
        self.assertEqual(len(checked['allocation_ledger']['rows']),3)
        handle=checked['created_logistics'][0]
        cancel={'before':after,'line_handle':handle,'expected_date':action['expected_date']}
        reverse=a.impact(a.RAIL_CANCEL,cancel,after,before)
        self.assertTrue(reverse['verified'],reverse)
        self.assertTrue(reverse['normal_cic_reallocation_verified'])
        self.assertFalse(reverse['saved_other_lines_exact_except_priority'])
        for field,value in (('produced',9999),('cost',123),('amount',2),('remaining_hours',1),('speed',233.2),('active_factories',14.0)):
            bad=copy.deepcopy(after);bad['saved']['records']['120:59']['row'][field]=value
            with self.subTest(field=field):self.assertFalse(a.impact(a.RAIL,action,before,bad)['verified'])
        bad=copy.deepcopy(after);bad['saved']['records']['5477:4713']['row'].update(active_factories=16,speed=240)
        self.assertFalse(a.impact(a.RAIL,action,before,bad)['verified'])
        bad=copy.deepcopy(after);bad['saved']['records']['120:59']['row'].pop('speed')
        self.assertFalse(a.impact(a.RAIL,action,before,bad)['verified'])
        bad=copy.deepcopy(after);bad['saved']['date']='1939.9.1.20'
        self.assertFalse(a.impact(a.RAIL,action,before,bad)['verified'])
        bad=copy.deepcopy(before);bad['saved']['records']['120:59']['row']['cost']=123
        self.assertFalse(a.impact(a.RAIL_CANCEL,cancel,after,bad)['verified'])

    def test_omitted_empty_general_queue_requires_both_witnesses(self):
        source=parsed(state(a.PORT),'1939.12.13.22')
        production=source['countries']['ITA']['production']
        production.pop('general_lines')
        production.update(military_lines={},naval_lines={},equipments={})
        native=state(a.PORT)
        native['mixed']['snapshot'].update(queue_count=0,lines=[])
        native['railway'].update(queue_count=0,railways=[])
        ledger=a.saved_ledger(source,'ITA',port_ids=[374],native_state=native)
        self.assertEqual(ledger['general_lines'],{});self.assertEqual(ledger['records'],{})
        a.state({'state':native,'saved':ledger,'saved_date_raw':DATE},'ITA',DATE)
        for args in ({}, {'native_state':state(a.PORT)}):
            with self.subTest(args=args),self.assertRaises((ValueError,KeyError)):
                a.saved_ledger(source,'ITA',port_ids=[374],**args)
        for path,value in ((('mixed','targets_complete'),False), (('railway','railway_targets_complete'),False),
                           (('mixed','snapshot','country'),'GER'), (('mixed','snapshot','date_raw'),DATE+1),
                           (('railway','railways'),[{'handle':H}]), (('mixed','snapshot','lines'),[{}])):
            bad=copy.deepcopy(native);node=bad
            for key in path[:-1]:node=node[key]
            node[path[-1]]=value
            with self.subTest(path=path),self.assertRaises((ValueError,KeyError)):
                a.saved_ledger(source,'ITA',port_ids=[374],native_state=bad)
        for invalid in (None,[],0):
            bad=copy.deepcopy(source);bad['countries']['ITA']['production']=invalid
            with self.assertRaises(ValueError):a.saved_ledger(bad,'ITA',port_ids=[374],native_state=native)
        for absent in ('production','country'):
            bad=copy.deepcopy(source)
            if absent=='production':bad['countries']['ITA'].pop('production')
            else:bad['countries'].pop('ITA')
            with self.assertRaises((ValueError,KeyError)):
                a.saved_ledger(bad,'ITA',port_ids=[374],native_state=native)
        bad=copy.deepcopy(source);bad['countries']['ITA']['production']['general_lines']=None
        with self.assertRaises(ValueError):a.saved_ledger(bad,'ITA',port_ids=[374],native_state=native)

    def test_capture_matching_save_scope_and_default_off(self):
        from unittest.mock import patch
        from native_capture import capture
        from native_capabilities import capability_report
        from test_native_capture import NativeCaptureTests
        base=NativeCaptureTests();base.setUp()
        try:
            calls=[]
            def call(op,wire,**kwargs):
                calls.append((op,wire));self.assertEqual(op,a.OPERATION)
                if wire=='status':return capabilities()
                tag=wire.split()[1];date=60762795
                return dict(ok=True,operation=a.OPERATION,experimental=False,country=tag,date_raw=date,paused=True,played=True,
                    mixed=dict(ok=True,targets_complete=True,snapshot=dict(country=tag,date_raw=date,paused=True,played=True,queue_count=0,lines=[])),
                    railway=dict(ok=True,country=tag,date_raw=date,paused=True,queue_count=0,railway_targets_complete=True,railways=[]))
            base.game.call=call
            own=dict(units={'division':[]},production={'general_lines':{}},manpower={'ratio':0},experience_status={'army_experience':0},deployment={})
            saved=dict(date='1936.5.24.4',division_templates={'division_template':[]},countries={'AUS':copy.deepcopy(own),'ITA':copy.deepcopy(own)},provinces={},states={})
            with tempfile.TemporaryDirectory()as temp:
                root=Path(temp);save=root/'matching.hoi4';save.write_text('source')
                with patch('native_capture.read_world',return_value=base.world()),patch('parse_save.load_save',side_effect=AssertionError('cache reparsed')):
                    result=capture(base.game,['AUS','ITA'],root/'capture','logistics',1,map_context={},native_logistics_construction=True,matching_save_path=save,matching_parsed_save={'source_path':str(save),'parsed':saved})
                for tag in ('AUS','ITA'):
                    o=result['observations'][tag];self.assertTrue(capability_report(o)['runtime_logistics']['enabled'])
                    self.assertNotIn('management_native',result['snapshots'][tag]);self.assertNotIn('recruitment_native',result['snapshots'][tag])
                self.assertEqual(len(calls),3)
                omitted=copy.deepcopy(saved)
                for tag in ('AUS','ITA'):
                    omitted['countries'][tag]['production']={'military_lines':{},'naval_lines':{},'equipments':{}}
                with patch('native_capture.read_world',return_value=base.world()),patch('parse_save.load_save',side_effect=AssertionError('empty ledger must not reparse cache')) as parser:
                    result=capture(base.game,['AUS','ITA'],root/'omitted','logistics',1,map_context={},native_logistics_construction=True,matching_save_path=save,matching_parsed_save={'source_path':str(save),'parsed':omitted})
                self.assertEqual(parser.call_count,0)
                self.assertEqual(result['snapshots']['ITA'][a.BLOCK]['saved']['records'],{})
                incomplete=copy.deepcopy(omitted);incomplete['countries']['ITA'].pop('production')
                with patch('native_capture.read_world',return_value=base.world()),patch('parse_save.load_save',side_effect=AssertionError('cache reparsed')):
                    with self.assertRaises(KeyError):
                        capture(base.game,['AUS','ITA'],root/'incomplete','logistics',1,map_context={},native_logistics_construction=True,matching_save_path=save,matching_parsed_save={'source_path':str(save),'parsed':incomplete})
        finally:base.doCleanups()

    def test_proposal_reconstruction_and_interrupted_fixture(self):
        from unittest.mock import patch
        from native_proposal_audit import audit_proposal_revision
        from native_army_ef_acceptance import proposal_request_ids
        from verify_campaign import Audit
        from native_logistics_construction_acceptance import run_fixture
        with tempfile.TemporaryDirectory()as temp:
            root=Path(temp);g=LogisticsGame(a.RAIL,root);plan,own,raw,record,revised,target=self.build(g,root)
            record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            (root/'native_proposals/ITA.json').write_text(json.dumps(record),encoding='utf-8');(root/'native_proposals/base').mkdir();(root/'native_proposals/base/ITA.json').write_text(json.dumps(own),encoding='utf-8')
            (root/'model_calls').mkdir();(root/'model_calls/native_request_ITA.json').write_text(json.dumps({'response':{'proposals':[target]}}),encoding='utf-8')
            identity={'pid':100,'creation_time':200};journals={}
            for op,payload,rid in g.calls:
                if rid in proposal_request_ids(record):
                    receipt=record['results'][0]['quote_receipt'if rid.endswith('.quote')else'build_receipt']
                    journals[rid]={'intent':dict(**identity,operation=op,payload=payload,request_id=rid),'receipt':{'ok':True,'id':rid,'thread_id':10,'main_thread_id':10,'result':receipt}}
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals,identity,'logistics');self.assertEqual(audit.checks[-1]['status'],'passed',audit.checks)
            journals['logistics.fixture.p01.quote']['intent']['payload']+=' 0'
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals,identity,'logistics');self.assertEqual(audit.checks[-1]['status'],'failed')
            before=dict(manifest={'restored_country':'ITA'},snapshots={'ITA':raw,'GER':own_snapshot(g,'GER')},observations={'ITA':own,'GER':observe('GER',snapshots=own_snapshot(g,'GER'))},map_context={})
            interrupted=dict(status='interrupted',clock_interruption={'event':'news'})
            with patch('native_capture.capture',return_value=before),patch('native_turn.NativeTurn.run',return_value=interrupted):
                result=run_fixture(g,root/'interrupted',['ITA','GER'],dict(country='ITA',**target),root/'before.hoi4',root)
            self.assertFalse(result['accepted']);self.assertEqual(result['status'],'interrupted');self.assertTrue(result['reconcile_required'])
            self.assertFalse(any(op=='native_clock_v1'and p.startswith('step')for op,p,_ in g.calls))

if __name__=='__main__':unittest.main()
