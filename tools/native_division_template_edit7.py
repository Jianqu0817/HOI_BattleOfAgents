"""File-only consumer for edit7's diagnostic country/slot catalog.

No RPC, process, memory, save, or clock access. Previous edit4/edit5 callers and
loaded DLLs keep their original contracts.
"""
import copy
import re

import native_division_template as base
import native_division_template_edit as prior

OPERATION = 'native_division_template_edit_v7'
SCHEMA = 'iron.native-template-edit.v7'
GRIDS = ('regiments', 'support', 'regimental_support')


def state(raw, country, date):
    value = copy.deepcopy(raw)
    if not isinstance(value, dict) or value.get('operation') != OPERATION or value.get('schema') != SCHEMA:
        raise ValueError('Requires edit7 inventory, not an earlier loaded module')
    for row in value.get('templates', []):
        prior._cells(row.get('regimental_support'))
        row['local_edit4_scope_eligible'] = row.pop('local_edit7_scope_eligible', None)
    value['operation'], value['schema'] = prior.OPERATION, prior.SCHEMA
    prior.state(value, country, date)
    return copy.deepcopy(raw)


def _source(raw, country, date, handle, kind, x, y):
    current = state(raw, country, date)
    base._handle(handle)
    if any(type(v) is not int for v in (kind, x, y)) or kind not in (0, 1) or not 0 <= x <= 100 or not 0 <= y <= 100:
        raise ValueError('Exact integer grid kind and cell required')
    rows = [r for r in current['templates'] if r['template_handle'] == handle]
    if len(rows) != 1 or not rows[0]['local_edit7_scope_eligible']:
        raise ValueError('Local edit7 slice requires normally deletable unused source')
    source = next((c for c in rows[0][GRIDS[kind]] if (c['x'], c['y']) == (x, y)), None)
    words = f'{country} {date} {len(current["templates"])} {handle} {current["army_xp_raw"]} {kind} {x} {y} {source["key"] if source else "-"}'
    return current, rows[0], source, words


def catalog_payload(raw, country, date, handle, kind, x, y):
    return OPERATION, 'catalog ' + _source(raw, country, date, handle, kind, x, y)[3]


def catalog(raw, country, date, handle, kind, x, y, response):
    current, _, source, _ = _source(raw, country, date, handle, kind, x, y)
    expected = dict(ok=True, operation=OPERATION, country=country, date_raw=date,
                    template_handle=handle, army_xp_raw=current['army_xp_raw'], kind=kind, x=x, y=y,
                    source_key=source['key'] if source else '-', normal_slot_state=0 if source else 1,
                    probe_snapshot_unchanged=True)
    if not isinstance(response, dict) or any(response.get(k) != v or type(response.get(k)) is not type(v) for k, v in expected.items()) or not isinstance(response.get('offered'), list):
        raise ValueError('Catalog is not this country/source/slot/XP selector probe')
    seen = set()
    for r in response['offered']:
        if (not isinstance(r, dict) or type(r.get('definition_id')) is not int or r['definition_id'] < 0
                or type(r.get('group_id')) is not int or not isinstance(r.get('key'), str)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', r['key']) or r['definition_id'] in seen):
            raise ValueError('Catalog definition identity/group is unknown or duplicated')
        seen.add(r['definition_id'])
    return copy.deepcopy(response)


def summarize(response):
    """Compact display; preserve the complete response in the private JSON file."""
    if not isinstance(response, dict) or response.get('operation') != OPERATION or response.get('ok') is not True:
        raise ValueError('Requires successful edit7 catalog')
    trace = response.get('selector_trace')
    if not isinstance(trace, dict) or not isinstance(trace.get('candidates'), list) or len(trace['candidates']) != trace.get('count'):
        raise ValueError('Incomplete selector trace')
    rows = trace['candidates']
    if [r.get('ordinal') for r in rows] != list(range(len(rows))):
        raise ValueError('Selector trace order is not complete')
    active = [r for r in rows if r.get('active') == 1]
    return dict(operation=OPERATION, diagnostic_only=True, country=response.get('country'),
                template_handle=response.get('template_handle'), count=len(rows),
                offered_count=len(response.get('offered', [])),
                predicate_true_count=sum(bool(r.get('predicate_al')) for r in active),
                support_flag_true_count=sum(bool(r.get('support_5c1')) for r in active),
                predicate_true_with_support_flag_zero=[r['key'] for r in active if r.get('predicate_al') and not r.get('support_5c1')],
                old_definition=trace.get('old_definition'))


def main():
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    cat = sub.add_parser('catalog')
    cat.add_argument('--native', type=Path, required=True)
    cat.add_argument('--country', required=True)
    for name in ('date', 'kind', 'x', 'y'):
        cat.add_argument('--' + name, type=int, required=True)
    cat.add_argument('--template', required=True)
    summary = sub.add_parser('summary')
    summary.add_argument('--catalog', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'summary':
        result = summarize(json.loads(args.catalog.read_text(encoding='utf-8-sig')))
    else:
        raw = json.loads(args.native.read_text(encoding='utf-8-sig'))
        op, payload = catalog_payload(raw, args.country, args.date, args.template, args.kind, args.x, args.y)
        result = dict(operation=op, payload=payload)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
