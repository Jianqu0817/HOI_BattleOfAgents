"""Offline static definitions; reuse HLT Apache-2.0 APIs without copying source.

Upstream: .deps/hoi4-live-tools f644f9a, hoi4_live/gamedata/{scriptdb,loc,focus,tech}.py.
No trigger evaluation or game connection. Mod descriptors and replace_path are resolved by HLT.
"""
from pathlib import Path
from types import SimpleNamespace
import sys


def load_static_index(game_dir=None, mods=None):
    dependency = str(Path(__file__).resolve().parents[1] / '.deps' / 'hoi4-live-tools')
    if dependency not in sys.path:
        sys.path.insert(0, dependency)
    from hoi4_live.gamedata import scriptdb, focus, tech
    from hoi4_live.gamedata.loc import Localisation
    if game_dir is None:
        from hoi4_live.config import load
        cfg = load()
        game_dir = cfg.game_dir
        if mods is None:
            mods = scriptdb.mods_for(SimpleNamespace(cfg=cfg))
    mods = list(mods or [])
    out = {'ideas': {}, 'technologies': {}, 'focus_trees': {}, 'focuses': {},
           'buildings': {}, 'names': {}, 'source': {'game_dir': str(game_dir), 'mods': mods,
           'kind': 'effective_static_files', 'trigger_evaluation': 'not_performed',
           'dlc_conditions': 'retained_in_definitions_not_evaluated'}, 'errors': []}
    paths = {}
    for folder in ('common/ideas', 'common/idea_tags', 'common/characters', 'common/buildings'):
        paths[folder] = scriptdb.effective_files(folder, str(game_dir), mods)
    slots = {}
    def parsed_files(folder):
        for path in paths[folder]:
            try:
                yield path, scriptdb.parse_file(path)
            except (ValueError, OSError, TypeError) as exc:
                out['errors'].append({'file': str(path), 'error': str(exc)})
    for path, block in parsed_files('common/idea_tags'):
        for cats in scriptdb.as_list(block.get('idea_categories')):
            if not isinstance(cats, dict): continue
            for group, value in cats.items():
                if not isinstance(value, dict): continue
                for kind in ('slot', 'character_slot'):
                    for slot in scriptdb.as_list(value.get(kind)):
                        if isinstance(slot, str):
                            slots[slot] = {'group': group, 'law': value.get('law') == 'yes',
                                           'character': kind == 'character_slot', 'raw': value}
    for path, block in parsed_files('common/ideas'):
        for ideas in scriptdb.as_list(block.get('ideas')):
            if not isinstance(ideas, dict): continue
            for category, blocks in ideas.items():
                for definitions in scriptdb.as_list(blocks):
                    if not isinstance(definitions, dict): continue
                    for iid, definition in definitions.items():
                        if iid.startswith('_') or not isinstance(definition, dict): continue
                        slot = slots.get(category, {})
                        kind = ('law' if definitions.get('law') == 'yes' or slot.get('law') else
                                'advisor' if slot.get('character') else
                                'national_spirit' if category == 'country' else 'idea')
                        out['ideas'][iid] = {'category': kind, 'slot': category, 'file': str(path),
                                             'raw': definition, 'slot_definition': slot}
    for path, block in parsed_files('common/characters'):
        for chars in scriptdb.as_list(block.get('characters')):
            if not isinstance(chars, dict): continue
            for cid, char in chars.items():
                if not isinstance(char, dict): continue
                for advisor in scriptdb.as_list(char.get('advisor')):
                    if not isinstance(advisor, dict): continue
                    iid = advisor.get('idea_token', cid)
                    out['ideas'][iid] = {'category': 'advisor', 'slot': advisor.get('slot'),
                                         'character': cid, 'file': str(path), 'raw': advisor}
    for path, block in parsed_files('common/buildings'):
        for definitions in scriptdb.as_list(block.get('buildings')):
            if not isinstance(definitions, dict): continue
            for bid, definition in definitions.items():
                if isinstance(definition, dict) and not bid.startswith('_'):
                    out['buildings'][bid] = {'file': str(path), 'raw': definition}
    focus_paths = scriptdb.effective_files('common/national_focus', str(game_dir), mods)
    focus_index = focus.build_index(focus_paths)
    out['focus_trees'] = focus_index['trees']
    for tree in focus_index['trees']:
        out['focuses'].update(focus.tree_focuses(focus_index, tree))
    out['technologies'] = tech.build_index(scriptdb.effective_files('common/technologies', str(game_dir), mods))
    keys = set(out['ideas']) | set(out['focuses']) | set(out['technologies']) | set(out['buildings'])
    out['names'] = Localisation(str(game_dir), [m['path'] for m in mods], language='simp_chinese').get_many(keys)
    return out
