"""Private next-turn summaries of frozen, sealed native command receipts."""
from copy import deepcopy

import native_logistics_construction_actions as logistics
import native_air_navy_actions as sea_air
from native_diplomacy_actions import SEND
from native_turn import MOVEMENT_KINDS, STOP_KIND, action_arrival

VERSION = 'v2'
FIELD = 'own_command_review'

# These adapters verify the immediate setting/queue, not its downstream result.
SCOPES = {
    'air.region': ('region_set', '空域已设置；是否出动、是否提供支援未知。'),
    'air.mission': ('mission_setting_verified', '任务开关已核实；实际出动和支援未知。'),
    'navy.regions': ('region_set', '海区已设置；舰队是否到达、执行任务未知。'),
    'navy.mission': ('mission_setting_verified', '海军任务设置已核实；实际行动和成效未知。'),
    sea_air.HOME: ('home_port_set', '基地设定已核实；舰队是否移驻未知。'),
    sea_air.SUPPLY: ('motorization_set', '补给摩托化设置已核实；实际补给增益未知。'),
    'division.stop': ('stopped', '已读回原位置且路径清空；不说明当前是否交战。'),
    'construction.enqueue_state': ('queued', '只核实加入施工队列；建成未知。'),
    'recruitment.create': ('queued', '征募线已建立；训练完成、部队部署未知。'),
    'recruitment.deploy': ('deployed', '已核实新师产生，不代表已到作战位置。'),
    'research.select': ('research_selected', '已核实选中科技；未验证研究完成。'),
    'research.replace': ('research_selected', '已核实换选科技；未验证研究完成。'),
    'focus.select': ('focus_selected', '已核实选中国策；未验证国策完成。'),
    'diplomacy.declare_war': ('war_relation_observed', '已核实战争关系。'),
}


def _arguments(action):
    # Guards may contain whole saves or opaque native inventories. Show selected
    # parameters, not guards, process identities, or raw evidence.
    args = {}
    for key, value in action['args'].items():
        if key.startswith('expected_'):
            continue
        if key == 'units':
            args[key] = [{k: row[k] for k in ('unit_id', 'source')} for row in value]
        elif type(value) in (str, int, float, bool) or (
                isinstance(value, list) and all(type(item) in (str, int, bool) for item in value)):
            args[key] = deepcopy(value)
    return args


def selected_stop_receipt(action, receipt, *, terminal=None, terminal_date=None):
    """Report paths from actual readbacks, independently of queue or combat status."""
    args = action['args']
    verification = receipt.get('verification') or {}
    dispatch = verification.get('observations', receipt.get('dispatch')) or {}
    terminal = terminal or receipt.get('last_segment_effect') or {}

    def readings(value):
        return {row['unit_id']: row for row in (value or {}).get('units', [])}

    def member_path(readback):
        if readback.get('available') is False or not isinstance(readback.get('path'), list):
            return {'path_status': 'unknown'}
        return {'path_status': 'not_cleared' if readback['path'] else 'cleared',
                'province': readback.get('province'), 'path': deepcopy(readback['path'])}

    at_dispatch = readings(dispatch)
    at_stop = readings(terminal.get('observed'))
    members = [{'unit_id': row['unit_id'], 'dispatch': member_path(at_dispatch.get(row['unit_id'], {})),
                **({'after_clock': member_path(at_stop.get(row['unit_id'], {}))} if terminal else {})}
               for row in args['units']]
    states = {row['dispatch']['path_status'] for row in members}
    state = ('paths_cleared' if states == {'cleared'} else 'partial' if 'cleared' in states
             else 'not_cleared' if states == {'not_cleared'} else 'unknown')
    meaning = {
        'paths_cleared': '下令后读到所选各师的路径均为空；是否仍参战看当前战斗观察。',
        'partial': '下令后只确认部分所选师路径为空；逐师看读回及当前战斗观察。',
        'not_cleared': '下令后读到所选各师仍有路径；是否仍参战看当前战斗观察。',
        'unknown': '下令后未确认有所选师路径清空；逐师看读回及当前战斗观察。',
    }
    result = {'dispatch_date_raw': receipt.get('dispatch_date_raw', args['expected_date']), 'members': members}
    if type(receipt.get('queue_acknowledged')) is bool:
        result['queue_acknowledged'] = receipt['queue_acknowledged']
    if terminal:
        result['after_clock_date_raw'] = terminal_date if terminal_date is not None else receipt.get('segment_date_raw')
    return {'state': state, 'meaning': meaning[state], 'stop_result': result}


def _review(action, receipt, terminal, dispatch_date, terminal_date):
    kind, args = action['type'], action['args']
    status = receipt.get('status', 'unknown')
    verification = receipt.get('verification', {})
    dispatched = status == 'applied' and verification.get('verified') is True
    after = terminal.get('effect_observed_after_clock') is True
    row = {'id': action['id'], 'type': kind, 'args': _arguments(action),
           'status': status, 'state': 'unknown', 'meaning': '未确认这条军令生效；不能据此判断已达成或应重发。'}

    def observed(state, meaning, phase, date, **details):
        row.update(state=state, meaning=meaning, evidence={'phase': phase, 'date_raw': date, **details})
        return row

    def confirmed(state, meaning, **details):
        return observed(state, meaning, 'after_clock' if after else 'dispatch',
                        terminal_date if after else dispatch_date, **details)

    if kind == SEND:
        if status == 'submitted' and receipt.get('submission_verified') is True:
            return observed('submitted', '只核实本地请求入队；送达、对方答复、通行权效果均未知。',
                            'dispatch', dispatch_date, delivery_status='unknown',
                            recipient_decision='unknown', access_effect_verified=False)
        return row

    if kind == STOP_KIND:
        row['effect_status'] = receipt.get('effect_status', 'unknown')
        row.update(selected_stop_receipt(action, receipt, terminal=terminal, terminal_date=terminal_date))
        return row

    if kind in MOVEMENT_KINDS:
        native = {'kind': kind, **args}
        stop = terminal.get('observed') or {}
        first = terminal.get('first_arrival') or {}
        at_dispatch = verification.get('observations') or {}
        if action_arrival(native, stop):
            return observed('arrived', '时钟停下时指定部队已到目标，不代表已占领目标。',
                            'after_clock', terminal_date)
        if terminal.get('arrival_observed_during_clock') is True and action_arrival(native, first.get('observed')):
            return observed('arrived', '推进途中曾确认到达，不说明当前仍在目标或已占领。',
                            'during_clock', first['date_raw'])
        if dispatched and action_arrival(native, at_dispatch):
            return observed('arrived', '下令后已在目标，不说明当前仍在目标或已占领。',
                            'dispatch', dispatch_date)
        if dispatched:
            if 'units' in args:
                by_id = {r['unit_id']: r for r in stop.get('units', [])}
                reads = [by_id.get(r['unit_id'], {}) for r in args['units']]
            else:
                reads = [stop]
            if all(r.get('available') is not False and isinstance(r.get('path'), list)
                   and args['target'] in r['path'] for r in reads):
                return observed('ordered', '到段末仍读到去目标的路径；尚未确认到达。',
                                'after_clock', terminal_date)
            return observed('ordered', '下令时已核实路径或运送指令；尚未确认到达。',
                            'dispatch', dispatch_date)
        return row

    if kind == sea_air.TRANSFER:
        if terminal.get('arrival_verified') is True and terminal.get('arrival_status') == 'arrived':
            return observed('arrived', '已核实到达目标空军基地；不代表已出动或提供支援。', 'after_clock', terminal_date)
        if after and terminal.get('arrival_status') == 'in_transit':
            return confirmed('in_transit', '仍在转场途中；尚未确认到达。')
        if dispatched:
            return confirmed('ordered', '基地转场指令已核实；尚未确认到达。')
        return row

    if kind in logistics.FIELDS:
        proof = terminal.get('logistics_terminal') or receipt.get('logistics_terminal') or {}
        levels = {k: proof[k] for k in ('target_level', 'actual_level') if type(proof.get(k)) is int}
        if proof.get('verified') is True:
            construction = proof.get('status')
            if construction == 'completed' and proof.get('completed') is True and (
                    len(levels) == 2 and levels['actual_level'] >= levels['target_level']):
                return observed('completed', '期末存档确认达到目标等级，已建成。', 'after_clock', terminal_date, **levels)
            if construction == 'in_progress':
                return observed('in_progress', '期末仍有对应施工项，尚未确认建成。', 'after_clock', terminal_date, **levels)
            if construction == 'cancelled':
                return observed('cancelled', '期末已核实移除对应施工项；退款未知。', 'after_clock', terminal_date)
        if dispatched:
            if kind in (logistics.PORT_CANCEL, logistics.RAIL_CANCEL):
                return observed('cancelled', '下令后已核实移除对应施工项；退款未知。', 'dispatch', dispatch_date)
            return observed('queued', '只核实加入施工队列；后续进度或建成未知。', 'dispatch', dispatch_date)
        return row

    if dispatched or after:
        state, meaning = SCOPES.get(kind, ('effect_observed', '已核实该动作的直接效果；后续结果以对应观察为准。'))
        readback = (terminal.get('observed') if after else verification.get('observations')) or {}
        fields = {'air.region': ('region',), 'air.mission': ('current',),
                  'navy.regions': ('regions',), 'navy.mission': ('current',)}.get(kind, ())
        return confirmed(state, meaning, **{key: readback[key] for key in fields if key in readback})
    return row


def own_review(turn, decision, observation_date_raw):
    """Bind every sealed own action, including those without a successful dispatch."""
    tag = decision['country']
    native = turn.get('native_result', {})
    terminal_date = native.get('opening_effects_date_raw', native.get('date_raw'))
    receipts = {row['action']['id']: row for row in turn['actions'] if row['country'] == tag}
    effects = {(row['action_id'], row['kind']): row for row in native.get('effects', []) if row['country'] == tag}
    execution = []
    for action in decision['actions']:
        receipt = receipts.get(action['id'], {})
        if receipt and receipt['action'] != action:
            raise ValueError('Command receipt differs from the sealed own action')
        terminal = effects.get((action['id'], action['type']), {})
        execution.append(_review(action, receipt, terminal, observation_date_raw, terminal_date))
    return {'version': VERSION, 'country': tag, 'execution': execution}


def project(review, decision, country):
    if (review.get('version') != VERSION or review.get('country') != country
            or decision.get('country') != country):
        raise ValueError('Command review belongs to another country or format')
    if [(row['id'], row['type']) for row in review['execution']] != [
            (action['id'], action['type']) for action in decision['actions']]:
        raise ValueError('Command review does not match own sealed actions')
    return deepcopy(review['execution'])
