"""Manual formal-template player fixture, reusing the mature E/F acceptance runner.

Only the actual-game owner uses --execute. --resume-postprocessing consumes a
completed native_result and never reposts an action or advances its clock again.
"""
import argparse
import json
from pathlib import Path

import native_division_template_actions as domain
from native_army_ef_acceptance import run_fixture, finish_fixture_postprocessing


def main(domain_module=domain, fixture_label="manual-division-template"):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--proposal-file', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--matching-save', type=Path)
    p.add_argument('--save-dir', type=Path)
    p.add_argument('--parsed-cache', type=Path)
    p.add_argument('--participants', default='GER,ITA')
    p.add_argument('--pid', type=int)
    p.add_argument('--step-hours', type=int, default=1)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--resume-postprocessing', action='store_true')
    p.add_argument('--after-directory', default='after_recovered')
    args = p.parse_args()
    proposal = json.loads(args.proposal_file.read_text(encoding='utf-8')) if args.proposal_file else None
    if not args.execute:
        print(json.dumps({'fixture_only': True, 'executed': False, 'proposal': proposal,
                          'participants': args.participants.split(',')}, ensure_ascii=False)); return
    if not args.pid:
        p.error('--execute requires the current verified private clone PID')
    from native_game import NativeGame
    game = NativeGame(args.pid, args.output / 'rpc_requests')
    cache = json.loads(args.parsed_cache.read_text(encoding='utf-8')) if args.parsed_cache else None
    if cache is not None and set(cache) != {'source_path', 'parsed'}:
        if args.matching_save is None:
            p.error('a raw parsed cache requires its explicit --matching-save')
        cache = {'source_path': str(args.matching_save), 'parsed': cache}
    if args.resume_postprocessing:
        report = finish_fixture_postprocessing(game, args.output, matching_parsed_save=cache,
                    after_directory=args.after_directory, domain_module=domain_module,
                    fixture_label=fixture_label)
    else:
        if proposal is None or args.matching_save is None or args.save_dir is None:
            p.error('new execution requires --proposal-file, --matching-save and --save-dir')
        report = run_fixture(game, args.output, args.participants.split(','), proposal,
                    args.matching_save, args.save_dir, step_hours=args.step_hours,
                    matching_parsed_save=cache, domain_module=domain_module,
                    fixture_label=fixture_label)
    print(json.dumps({k: report.get(k) for k in ('accepted', 'kind', 'provider_calls', 'save', 'parsed_cache')}, ensure_ascii=False))


if __name__ == '__main__': main()
