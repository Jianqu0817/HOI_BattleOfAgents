"""Private deployment goals evaluated only against frozen own-unit evidence."""
import copy
from m0_probe import save_game_hours


def _date(value):
    try:
        return save_game_hours(value)
    except (AttributeError, TypeError, ValueError):
        raise ValueError('Deployment date must be a HOI4 save date year.month.day.hour (hour 1..24)') from None


def validate_deployment_objectives(value, countries=None):
    """Validate show.deployment_objectives; absent configuration is a no-op."""
    if value is None:
        return {}
    if not isinstance(value, dict) or (countries is not None and set(value) - set(countries)):
        raise ValueError('deployment_objectives must map participating countries to lists')
    for tag, objectives in value.items():
        if not isinstance(tag, str) or not isinstance(objectives, list):
            raise ValueError('Deployment country goals must be lists')
        ids = set()
        for objective in objectives:
            if not isinstance(objective, dict) or set(objective) != {'id', 'title', 'deadline', 'assignments'}:
                raise ValueError('Deployment goal requires id/title/deadline/assignments')
            if any(not isinstance(objective[k], str) or not objective[k].strip() for k in ('id', 'title')):
                raise ValueError('Deployment id/title must be nonempty text')
            if objective['id'] in ids:
                raise ValueError('Duplicate deployment goal id')
            ids.add(objective['id'])
            _date(objective['deadline'])
            assignments = objective['assignments']
            if not isinstance(assignments, list) or not assignments:
                raise ValueError('Deployment goal requires unit assignments')
            units = set()
            for row in assignments:
                if not isinstance(row, dict) or set(row) != {'division_id', 'target_provinces'}:
                    raise ValueError('Deployment assignment requires division_id/target_provinces')
                uid, targets = row['division_id'], row['target_provinces']
                if type(uid) is not int or uid < 1 or uid in units:
                    raise ValueError('Deployment division IDs must be unique positive integers')
                units.add(uid)
                if (not isinstance(targets, list) or not targets or
                        any(type(p) is not int or p < 1 for p in targets) or len(set(targets)) != len(targets)):
                    raise ValueError('Deployment target provinces must be unique positive integers')
    return copy.deepcopy(value)


def build_deployment_objectives(observed, objectives):
    """Return only this country's goals, with current evidence, never game commands.

    Each assignment means this specific division must stop in one of its listed
    provinces. A route through a target is progress, not arrival or completion.
    """
    config = validate_deployment_objectives(objectives)
    tag, date = observed.get('country'), observed.get('date')
    goals = config.get(tag, [])
    if not goals:
        return []
    now = _date(date)
    army = observed.get('army') or {}
    source = army.get('military_source') or {}
    available = army.get('military_availability') == 'available' and source.get('date') == date
    if source and source.get('date') != date:
        raise ValueError('Deployment military source belongs to another date')
    if source.get('country', tag) != tag:
        raise ValueError('Deployment military source belongs to another country')
    units = {}
    for index, unit in enumerate(observed.get('divisions') or []):
        uid = unit.get('id')
        if uid in units:
            raise ValueError('Ambiguous deployment division identity')
        units[uid] = (index, unit)
    result = []
    for goal in goals:
        assignments, evidence = [], []
        for spec in goal['assignments']:
            row = dict(copy.deepcopy(spec), status='unknown', location=None, path=None,
                       continuing_order=False, settled=False)
            found = units.get(spec['division_id'])
            if found:
                index, unit = found
                if unit.get('country', tag) != tag or unit.get('logical_country', tag) != tag:
                    raise ValueError('Deployment unit belongs to another country')
                for key in ('id', 'location', 'path'):
                    if key in unit:
                        evidence.append(dict(pointer=f'/divisions/{index}/{key}', value=copy.deepcopy(unit[key])))
                location, path = unit.get('location'), unit.get('path')
                row.update(location=location, path=copy.deepcopy(path))
                if available and type(location) is int and isinstance(path, list) and all(type(p) is int for p in path):
                    row['continuing_order'] = bool(path) and any(p in spec['target_provinces'] for p in path)
                    row['settled'] = location in spec['target_provinces'] and not path
                    row['status'] = ('arrived' if location in spec['target_provinces'] else
                                     'in_transit' if row['continuing_order'] else 'pending')
            assignments.append(row)
        statuses = [r['status'] for r in assignments]
        status = ('completed' if all(r['settled'] for r in assignments) else
                  'unknown' if 'unknown' in statuses else 'pending' if 'pending' in statuses else
                  'in_transit' if 'in_transit' in statuses else 'arrived')
        for pointer, value in [('/country', tag), ('/date', date), ('/army/military_source', source)]:
            if pointer != '/army/military_source' or source:
                evidence.append(dict(pointer=pointer, value=copy.deepcopy(value)))
        after_deadline = now > _date(goal['deadline'])
        deadline_status = ('completion_time_unknown' if after_deadline and status == 'completed' else
                           'overdue_unfulfilled' if after_deadline else
                           'met' if status == 'completed' else 'within_window')
        result.append(dict(id='deployment.' + goal['id'], domain='military', country=tag, date=date,
                           title=goal['title'], deadline=goal['deadline'], status=status,
                           overdue=after_deadline and status != 'completed', deadline_status=deadline_status,
                           why=goal['title'], assignments=assignments, evidence=evidence,
                           desired_action=('位置已核实且所有指定师已停驻目标省份，维持部署。' if status == 'completed' else
                                           '核对目标与期限，只处理待处理项；已有通往目标的有效路径不重发，途中不写成完成。')))
    return result
