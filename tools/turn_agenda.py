"""Pure, own-observation agenda and request-density notes; never sends orders."""
import copy
import math


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _at(data, pointer):
    for part in pointer.strip('/').split('/'):
        part = part.replace('~1', '/').replace('~0', '~')
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def _evidence(observed, *pointers):
    return [{'pointer': p, 'value': copy.deepcopy(_at(observed, p))} for p in pointers]


def _row(key, domain, why, desired_action, evidence, status='needs_review'):
    return dict(id=key, domain=domain, why=why, desired_action=desired_action,
                evidence=evidence, status=status)


def march_support_review(observed, deployments):
    """Discover own support objects; availability never establishes a supply deficit."""
    moving = [a for goal in deployments for a in goal['assignments'] if a['status'] == 'in_transit']
    if not moving:
        return []
    from native_information import _collections
    from own_native_logistics import HUB_COLLECTION, AVAILABILITY_COLLECTION
    collections = _collections(observed)
    routes = {p for a in moving for p in [a['location'], *a['path']]}
    reviews = []
    specs = [
        ('air', ('native_air_transfer', 'native_air_transfer_bases', 'air'),
         '检查本国机场、联队当前基地/转场目标与沿途空域任务；确认航程、任务收益和燃油负担再提议，已有效不重复。'),
        ('motorization', ('native_supply_motorization', AVAILABILITY_COLLECTION, 'logistics_native_supply_flows'),
         '检查行军省份真实补给来源与现有本国中心的有效摩托化档位；已有足够档位不重复，卡车/燃油和覆盖收益未知先查。'),
        ('construction', (HUB_COLLECTION, 'logistics_railways', 'native_logistics_queue', 'native_logistics_railways', 'native_building_types', 'native_construction_lines'),
         '核对沿途既有铁路、补给建设资格及队列；有真实缺口且能及时受益才建设/修复，不每轮随机升级铁路，已有工程不重复。')]
    for domain, names, instruction in specs:
        discovered = {}
        for name in names:
            rows = collections.get(name)
            if not isinstance(rows, list):
                continue
            selected = rows
            if name in ('logistics_native_supply_flows', 'logistics_railways', HUB_COLLECTION, AVAILABILITY_COLLECTION):
                selected = [r for r in rows if r.get('province_id') in routes]
            discovered[name] = copy.deepcopy(selected[:8])
        reviews.append(dict(id='march_support.'+domain, domain=domain,
            status='needs_review' if any(discovered.values()) else 'unknown',
            why='指定部队仍有通往部署目标的路径；行军继续时主动检查配套保障。',
            desired_action=instruction, moving_assignments=copy.deepcopy(moving),
            discovered_objects=discovered, discovery_truncated_at=8,
            queries=[{'collection':'catalog'}, *({'collection':name, 'limit':8} for name in names if name in collections)],
            benefit_status='unknown', execution_status='not_requested'))
    return reviews


def build_turn_agenda(observed, settings=None):
    """Read full frozen own observation; settings is the opt-in show configuration."""
    country, date, turn = (observed.get(k) for k in ('country', 'date', 'turn_id'))
    if not country or not date or type(turn) is not int or turn < 1:
        raise ValueError('Agenda requires country/date/positive turn_id')
    info = observed.get('information_context') or {}
    management = info.get('country_management') or {}
    for context in (info, management, info.get('logistics') or {}):
        if context and (context.get('country') != country or context.get('date') != date):
            raise ValueError('Agenda context belongs to another country/date')
    alerts, gaps = [], []
    def alert(key, domain, why, action, *pointers):
        alerts.append(_row(key, domain, why, action, _evidence(observed, *pointers)))
    def gap(key, domain, why, query, *paths):
        gaps.append(dict(id=key, domain=domain, status='unknown', why=why,
                         desired_action=query, missing_or_unverified_paths=list(paths)))

    root = '/management_native/research_focus/state'
    state = observed.get('management_native', {}).get('research_focus', {}).get('state')
    if state is not None:
        if (state.get('ok') is not True or state.get('country') != country
                or state.get('date_raw') != observed.get('date_raw')):
            raise ValueError('Research/focus snapshot belongs to another country/date or failed')
        slots = state.get('slots')
        if isinstance(slots, list):
            idle = [i for i, r in enumerate(slots) if r.get('technology') == '-' and type(r.get('slot_id')) is int]
            if idle:
                alert('research.idle_slots', 'research', f'本国 {len(idle)} 个原生科研槽当前空闲。',
                      '查询可研究技术，选择高收益项目并提议合法科研操作；不要把冻结记录键当槽位。',
                      *(root + '/slots/' + str(i) for i in idle))
            if any(r.get('technology') is None for r in slots):
                gap('research.slot_state', 'research', '部分科研槽状态未知。', '查询本国原生科研槽。', root+'/slots')
        else:
            gap('research.slots', 'research', '原生科研槽清单未知。', '查询本国科研槽。', root+'/slots')
        if state.get('current_focus') == '-':
            alert('focus.idle', 'focus', '本国原生快照确认当前无国策。',
                  '查询国策资格与收益，提议可执行的国策。', root+'/current_focus')
        elif state.get('current_focus') is None:
            gap('focus.current', 'focus', '当前国策未知。', '查询当前国策。', root+'/current_focus')
    else:
        r = management.get('research') or {}
        slots = r.get('slots')
        idle = [i for i,s in enumerate(slots or []) if s.get('empty') is True]
        if idle:
            alert('research.idle_slots', 'research', f'冻结本国记录显示 {len(idle)} 个空科研记录，原生槽位尚待查询。',
                  '查询原生槽位与可研究技术，再提议科研操作。',
                  *('/information_context/country_management/research/slots/'+str(i) for i in idle))
        if not isinstance(slots, list) or any(s.get('empty') is None for s in slots):
            gap('research.slots', 'research', '科研槽状态未完整观察。', '查询本国原生科研槽。', '/information_context/country_management/research/slots')
        # Missing current in a parsed focus record does not establish an idle engine focus.
        gap('focus.current', 'focus', '未取得本轮原生国策状态。', '查询当前国策及资格。', root+'/current_focus')

    resources = management.get('resources') or {}
    shortages = resources.get('production_shortages')
    if isinstance(shortages, list):
        for i, line in enumerate(shortages):
            needs = [r for r in line.get('resources', []) if _number(r.get('need')) and r['need'] > 0]
            if needs:
                handle = line.get('line_id') or {}
                key = str(handle.get('type', 'unknown'))+':'+str(handle.get('id', 'unknown'))
                alert('production.resource_shortage.'+key, 'production',
                      '本国生产线记录存在正的资源缺口（存档资源单位，非日产装备）。',
                      '核查该生产线资源、贸易与工厂分配，提议能消除瓶颈的合法操作。',
                      '/information_context/country_management/resources/production_shortages/'+str(i))
    if shortages is None or resources.get('production_shortages_status') != 'complete':
        gap('production.shortages', 'production', '生产短缺覆盖不完整；未见缺口不等于没有短缺。',
            '查询本国生产线资源需求。', '/information_context/country_management/resources/production_shortages')

    units = observed.get('divisions') or []
    for i, unit in enumerate(units):
        if unit.get('country', country) != country or unit.get('logical_country', country) != country:
            continue
        base = '/divisions/'+str(i)
        delta = (unit.get('changes_since_previous') or {}).get('organisation')
        if (_number(delta) and delta < 0 and _number(unit.get('organisation'))
                and type(observed.get('army', {}).get('comparison_date_raw')) is int
                and type(observed.get('date_raw')) is int
                and observed['army']['comparison_date_raw'] < observed['date_raw']):
            alert('military.organisation_decline.'+str(unit.get('id')), 'military',
                  '本国部队组织度较上次观察下降；数值是存档原始量，不是百分比。',
                  '结合当前战斗与既有路径复核；必要时调整，已有有效命令可持续执行。',
                  base+'/id', base+'/organisation', base+'/changes_since_previous/organisation', '/army/comparison_date_raw')
    army = observed.get('army') or {}
    if army.get('combat_observation_available') is True and isinstance(army.get('active_battles'), list):
        for i, battle in enumerate(army['active_battles']):
            own_ids = {u.get('id') for u in units if u.get('country',country)==country and u.get('logical_country',country)==country}
            if battle.get('own_division_ids') and set(battle['own_division_ids']) <= own_ids:
                alert('military.active_battle.'+str(battle.get('battle_id'))+'.'+str(battle.get('role')), 'military',
                      '本国部队正在真实战斗中；存在战斗不代表战果已确定。',
                      '核查组织度变化、战斗损失及既有命令，再决定继续或调整。', '/army/active_battles/'+str(i))
    else:
        gap('military.combat_state', 'military', '本轮真实作战状态未知。', '查询本国作战状态。', '/army/active_battles')

    # These existing raw fields have no verified conversion or consumption rate.
    # Do not invent low-fuel percentages or turn an 81.75 raw supply value into %.
    gap('logistics.supply_units', 'logistics', '部队补给 raw 不能可靠换算供需比。',
        '查看已采集的省份剩余补给与中心瓶颈；另核实部队实际供需。', '/information_context/logistics/query_collections/unit_logistics')
    gap('logistics.fuel_endurance', 'logistics', '燃油存量/容量 raw 缺少已核实单位与消耗时段，续航未知。',
        '查询同单位燃油存量、消耗率及时间范围。', '/information_context/resources/fuel')
    from native_visible_contacts import COLLECTION as VISIBLE_CONTACTS, LOWER_BOUND
    contacts = info.get(VISIBLE_CONTACTS) or []
    known = [(i, row) for i, row in enumerate(contacts)
             if row.get('country') == country and row.get('date_raw') == observed.get('date_raw')
             and type(row.get(LOWER_BOUND)) is int and row[LOWER_BOUND] > 0]
    if not known:
        gap('intelligence.border_enemy_estimate', 'intelligence', '本轮未取得确认的逐省敌方陆师接触。',
            '查询当前视角的已知接触；未知省份不能当作没有敌军。')
    for i, row in known[:3]:
        alert('intelligence.land_contact.' + str(row['province_id']), 'intelligence',
              f"省份 {row['province_id']} 确认可见至少 {row[LOWER_BOUND]} 个交战方陆师。",
              '结合本国战斗和移动路径判断；可见下限不等于敌方总数。',
              '/information_context/' + VISIBLE_CONTACTS + '/' + str(i))
    air_power = (observed.get('information_context') or {}).get('native_air_superiority') or []
    qualified_air = [(i, row) for i, row in enumerate(air_power) if row.get('country') == country
                     and row.get('date_raw') == observed.get('date_raw') and _number(row.get('friendly_share_percent'))]
    if not qualified_air:
        gap('air.superiority_percent', 'air', '未取得有明确分母与地区范围的空域控制百分比。',
            '查询该空域可见空情与百分比口径。', '/information_context/air_execution')
    for i, row in qualified_air:
        if row['friendly_share_percent'] < 50:
            alert('air.superiority.' + str(row['region_id']), 'air',
                  '原版空域面板显示该区敌侧总空中力量超过友侧。',
                  '按该区任务目标评估是否调整联队；不要把空中力量百分比当成飞机数量。',
                  '/information_context/native_air_superiority/' + str(i))

    equipment = (observed.get('information_context') or {}).get('native_division_equipment') or []
    confirmed = [(i, row) for i, row in enumerate(equipment)
                 if row.get('country') == country and row.get('date_raw') == observed.get('date_raw')
                 and row.get('availability') == 'available']
    if not confirmed:
        gap('equipment.live_deficit', 'production',
            '带日期的装备请求不等于当前缺编；静态模板基准未应用游戏修正，不能据此算当前缺编率。',
            '查询并核对本国当前装备库存、现役有效需求与产线缺口，不把历史请求当当前百分比。',
            '/information_context/logistics/query_collections/equipment_requests',
            '/information_context/logistics/query_collections/template_base_requirements')
    for i, row in confirmed:
        if any(item['missing'] > 0 for item in row['equipment']):
            alert('equipment.live_deficit.' + str(row['unit_id']), 'production',
                  '该师现有装备低于原版当前编制需求。',
                  '先检查缺少的装备类别、库存与补充优先级，再决定是否调整产线。',
                  '/information_context/native_division_equipment/' + str(i))

    phase = 'deployment_review' if turn <= 2 else 'readiness_review' if turn <= 4 else 'bottleneck_and_results_review'
    why, action = {
        'deployment_review': ('T1–T2 部署审查；阶段到达不代表部署已完成。', '核对本国部署、目标、有效路径和国防空缺；只在有具体收益时提议调动。'),
        'readiness_review': ('T3–T4 战备审查；不能仅凭前轮有计划认定已就绪。', '核对科研、国策、生产、补给与既有军令的实际状态，明确剩余准备或收益。'),
        'bottleneck_and_results_review': ('后续轮次复核瓶颈与实际战果。', '对照真实回执、当前状态和先前目标；继续有效行动或选择新的高收益操作。')
    }[phase]
    stage = _row('stage.'+phase, 'military', why, action, _evidence(observed, '/turn_id'), 'completion_unknown')
    from deployment_objectives import build_deployment_objectives
    deployments = build_deployment_objectives(observed, (settings or {}).get('deployment_objectives'))
    support = march_support_review(observed, deployments) if (settings or {}).get('march_support') else []
    unfinished = [row for row in deployments if row['status'] != 'completed']
    priorities = copy.deepcopy((unfinished + alerts)[:2])
    if len(priorities) < 2:
        priorities.append(stage)
    result = dict(schema='iron.turn-agenda.v1', country=country, date=date, turn_id=turn,
                phase=phase, phase_review=stage, target_action_count=[1,2],
                priority_items=priorities, alerts=alerts, information_gaps=gaps,
                decision_guidance='优先推进 1–2 项有收益且合法的操作；有依据的持续行动或准备也可。候选存在不等于已批准或已执行，不随机调兵凑数。')
    if deployments:
        result['deployment_objectives'] = deployments
        result['decision_guidance'] = ('优先处理本国明确部署目标与期限；按指定师的真实位置和路径验收。'
                                       '已有有效路径可持续执行，不重复下令、不随机移动凑数；科研告警仍可兼顾。'
                                       '到期未到达如实记录，不自动扣分，不强制开战。')
    if support:
        result['march_support'] = support
        result['priority_items'] = copy.deepcopy((unfinished[:1] + support[:1] + alerts)[:2])
        result['decision_guidance'] += ' 行军不是全轮等待：主动检查空军、现有补给中心和沿途建设，按真实缺口选择保障/修复；无法执行或无收益时说明依据，不凑命令。'
    return result


def _domain(kind):
    prefix = kind.split('.')[0]
    if prefix in ('army', 'division', 'organization', 'recruitment'): return 'military'
    if prefix in ('air', 'navy'): return prefix
    if prefix in ('research', 'focus', 'production', 'construction', 'diplomacy', 'trade'): return prefix
    return prefix or 'unknown'


def decision_density_report(request, agenda):
    """Describe a sealed request only; proposals, approvals and execution are separate."""
    actions = request.get('actions', [])
    if not isinstance(actions, list) or any(not isinstance(r, dict) for r in actions):
        raise ValueError('Request actions must be a list of action objects')
    kinds = [r.get('type') or r.get('kind') or '' for r in actions]
    if any(not isinstance(k, str) for k in kinds):
        raise ValueError('Action type must be text')
    reason = request.get('reason')
    reason = reason if isinstance(reason, str) else None
    domains = sorted({_domain(kind) for kind in kinds})
    return dict(schema='iron.decision-density.v1',
                **{k:request.get(k, agenda.get(k)) for k in ('country','date','turn_id')},
                action_count=len(actions), domains=domains,
                military_order_count=sum(_domain(k) in ('military','air','navy') for k in kinds),
                reason=reason, status='有新令' if actions else '有说明待审' if reason and reason.strip() else '无说明',
                execution_status='not_evaluated')
