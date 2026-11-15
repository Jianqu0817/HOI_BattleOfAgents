"""Drive the meeting, private channels and sealed decisions with offline replies."""
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from m0_probe import write_json
from model_trial import NATIVE_BRIEF_V4, call_country, decide
from showrunner import settings
from test_native_observation import observe
from performance import post_seal
from verify_campaign import Audit
from test_showrunner import CONFIG, intent
from verify_native_campaign import audit_players


class OptionalMeeting(unittest.TestCase):
    tags = ['AUS', 'ITA']
    maxDiff = None

    def run_meeting(self, rounds, *, tactical=False, resume=False):
        tags = self.tags
        show = settings(dict(optional_public_speech=True, micro_diplomacy=True, table_host=True,
                             deal_gavel=True, topic_refusals=True, strict_public_context=True,
                             native_projection_version=NATIVE_BRIEF_V4, performance=True,
                             tactical_briefings=True, referee_model=CONFIG), tags)
        if tactical:
            show.update(review_mode='tactical', operation_window_hours=72, operation_anchor_turn=1,
                        operation_anchors={t:dict(turn_id=1, intent=intent(t), decision=dict(country=t, reason='守备', actions=[]))
                                           for t in tags})
        obs = {t:observe(t) for t in tags}
        counts = dict.fromkeys(tags, 0)
        hosts = []
        attempts = []
        serial = count(1)
        def answer(config, messages):
            p = json.loads(messages[1]['content'])
            now = datetime.now(timezone.utc).isoformat()
            if 'countries' in p:
                value = {'reviews':[dict(country=r['country'],request_sha256=r['request_sha256'],approved=True,reason='合法',concerns=[]) for r in p['countries']]}
            elif p.get('visibility') == 'public':
                hosts.append(p['public_diplomacy'])
                value = {'commentary':[]}
            else:
                own = p['own_observation']['identity']
                tag = own['country']
                if '"pass":true' in p['task']:
                    i = counts[tag]
                    counts[tag] += 1
                    self.assertNotIn('回应至少一国', p['task'])
                    self.assertEqual([r['message'] for r in p['public_diplomacy']],
                                     [r[t] for r in rounds[:i] for t in tags if t in r])
                    value = {'country':tag,'pass':True}
                    if tag in rounds[i]:
                        value = dict(country=tag,message=rounds[i][tag])
                        if not tactical:
                            value.update(deals=[],topic_refusals=[])
                elif '记录一份简短私密决策摘要' in p['task']:
                    value = intent(tag)
                elif '可主动私下联系' in p['task']:
                    value = dict(country=tag,to=None,message='')
                else:
                    self.assertEqual([r['message'] for r in p['public_diplomacy']],
                                     [r[t] for r in rounds for t in tags if t in r])
                    if resume and not attempts:
                        attempts.append(tag)
                        raise RuntimeError('test decision interruption')
                    value = dict(**own,actions=[],reason='维持')
            return value, dict(requested_model=config['model'],returned_model=config['model'],response_id=f'fixture-{next(serial)}',
                               usage={'prompt_tokens':8,'completion_tokens':2,'total_tokens':10},elapsed_seconds=0.0,started_at=now,ended_at=now)
        with TemporaryDirectory() as tmp, patch('model_trial.complete', side_effect=answer):
            root = Path(tmp)
            for t in tags:
                write_json(root/'observations'/f'{t}.json', obs[t])
            kwargs = dict(communication_rounds=3,private_diplomacy=True,show_config=show)
            if resume:
                with self.assertRaisesRegex(RuntimeError,'test decision interruption'):
                    decide(root,CONFIG,tags,**kwargs)
            decide(root,CONFIG,tags,resume=resume,**kwargs)
            read = lambda name:json.loads((root/name).read_text('utf8'))
            self.assertEqual(counts, dict.fromkeys(tags,len(rounds)))
            self.assertEqual(read('public_floor.json')['rounds'],[
                dict(round=i,speakers=[t for t in tags if t in r],passed=[t for t in tags if t not in r])
                for i,r in enumerate(rounds,1)])
            result = read('decision_result.json')
            self.assertEqual(result['status'],'approved')
            self.assertEqual(len(hosts), int(not tactical and bool(rounds[0])))
            if not tactical:
                self.assertEqual(read('negotiation_state.json')['offers'],[])
            self.assertEqual(read('commitments.json')['entries'],[])
            audit = Audit(root)
            cfg = dict(countries=tags,communication_rounds=3,show=show,model=CONFIG,performance={'enabled':True,'interviews_per_turn':0})
            post_seal(root,obs,CONFIG,show,cfg['performance'])
            audit_players(audit,root,cfg,obs,result,'trial',projection_version=NATIVE_BRIEF_V4)
            self.assertEqual([r for r in audit.checks if r['status'] != 'passed'],[])

    def test_no_meeting_or_host_when_everyone_passes(self):
        self.run_meeting([{}], resume=True)

    def test_one_country_can_pass_then_answer_and_stop(self):
        self.run_meeting([{'AUS':'北线要换防，你能掩护吗？'}, {'ITA':'可以，等我到位。'}, {}])

    def test_tactical_briefing_all_or_one_pass(self):
        for r in ({}, {'ITA':'我已调厂转产步枪。'}):
            with self.subTest(round=r): self.run_meeting([r], tactical=True)

    def test_only_the_exact_pass_is_silent(self):
        with TemporaryDirectory() as tmp:
            show = settings(dict(optional_public_speech=True,strict_public_context=True),self.tags)
            for fields in ({'pass':True,'message':'拒绝'}, {'pass':1}, {'pass':False}, {'pass':True,'country':'ITA'},
                           {'pass':True,'deals':[]}, {'pass':True,'actions':[{}]}, {'message':''}, {}):
                with self.subTest(fields=fields),patch('model_trial.recorded_complete',return_value={'response':{'country':'AUS',**fields}}):
                    with self.assertRaises(ValueError):
                        call_country(Path(tmp),CONFIG,observe('AUS'),'diplomacy',[],tags=self.tags,show_config=show)

if __name__ == '__main__':
    unittest.main()
