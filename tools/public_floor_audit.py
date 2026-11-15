"""Offline public-floor evidence checks for explicitly optional speech."""


def public_label(number, tag):
    return 'diplomacy' + ('_' + str(number) if number > 1 else '') + '_' + tag


def is_pass(value, tag):
    return isinstance(value, dict) and set(value) == {'country', 'pass'} and value['country'] == tag and value['pass'] is True


def audit_public_floor(audit, trial, show, decisions, public, calls, tags, limit, prefix):
    """Return held round numbers; never infer a pass from a missing speech."""
    enabled = show.get('optional_public_speech') is True
    if not enabled:
        audit.add(prefix + ':sealed_optional_public_speech', decisions.get('show', {}).get('optional_public_speech', False) is False)
        return list(range(1, limit + 1))
    audit.add(prefix + ':sealed_optional_public_speech', decisions.get('show', {}).get('optional_public_speech') is True)
    audit.add(prefix + ':sealed_public_round_limit', decisions.get('communication_rounds') == limit)
    floor = audit.read(trial / 'public_floor.json', prefix + ':public_floor')
    rounds = floor.get('rounds', []) if isinstance(floor, dict) else []
    valid = isinstance(floor, dict) and set(floor) == {'rounds'} and isinstance(rounds, list) and (1 <= len(rounds) <= limit if limit else rounds == [])
    held = list(range(1, len(rounds) + 1)) if isinstance(rounds, list) else []
    expected_public = []
    for number, row in enumerate(rounds, 1):
        speakers, passed = [], []
        for tag in tags:
            label = public_label(number, tag)
            call = calls.get(label)
            audit.add(prefix + ':floor_receipt:' + label, isinstance(call, dict) and call.get('country') == tag and call.get('phase') == 'diplomacy')
            if not isinstance(call, dict):
                valid = False
                continue
            raw = call.get('response')
            value = call.get('normalized_response', raw)
            if is_pass(raw, tag):
                passed.append(tag)
                valid = valid and value == raw
            else:
                speakers.append(tag)
                matches = [r for r in public if r.get('round') == number and r.get('country') == tag]
                valid = valid and len(matches) == 1 and not (isinstance(value, dict) and 'pass' in value)
                if len(matches) == 1:
                    expected_public.append(matches[0])
        valid = valid and row == {'round': number, 'speakers': speakers, 'passed': passed}
        if not speakers and number != len(rounds):
            valid = False
    if rounds and len(rounds) < limit:
        valid = valid and isinstance(rounds[-1], dict) and rounds[-1].get('passed') == list(tags) and rounds[-1].get('speakers') == []
    expected_labels = {public_label(n, tag) for n in held for tag in tags}
    actual_labels = {label for label, call in calls.items() if isinstance(call, dict) and call.get('phase') == 'diplomacy'}
    valid = valid and actual_labels == expected_labels and public == expected_public
    audit.add(prefix + ':public_floor_membership', valid)
    return held
