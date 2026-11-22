"""One player's post-battle choice governs their next wake, not their allies or orders."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_private_review_clock import MovingGame, TAGS, WATCH, observation
from test_native_observation import request
import private_review_clock as clock
import player_change_review as change
from native_observation import _digest, validate_request, to_native_plan
from native_turn import NativeTurn

V2 = {"command_review_version": "v2", clock.FLAG: True}


def private_ob(tag, date, remaining):
    own = observation(tag, date, remaining)
    own[change.POLICIES] = change.private_policies(V2, own)
    del own['observation_id']
    own['observation_id'] = _digest(own)
    return own


class TestReviewClosure(unittest.TestCase):
    def test_scheduler_uses_the_sealed_policy_and_keeps_the_allys_order(self):
        for choice, crossing, expected_private in (
                ("timed", 5, [(2,"GER"),(4,"GER"),(6,"ITA")]),
                ("change_only", 5, [(2,"GER"),(5,"GER"),(6,"ITA")]),
                ("change_only", 99, [(2,"GER"),(6,"ITA")]),
                ("next_table", 5, [(2,"GER"),(6,"ITA")])):
            with self.subTest(choice=choice, crossing=crossing), TemporaryDirectory() as tmp:
                g=MovingGame(); start=g.date; end=start+10
                obs={t:observation(t,start,10) for t in TAGS}
                opening={t:{**request(obs[t]),"review_after_hours":h} for t,h in zip(TAGS,(2,6))}
                opening["GER"][change.FIELD]=WATCH
                opening["ITA"]["actions"]=[obs["ITA"]["action_options"]["division.move"][0]]
                base=to_native_plan(opening,obs,step_hours=10)
                samples=[]; calls=[]; plans=[]
                def execute(folder,plan,prior):
                    plans.append(plan)
                    def sample(runner, _control, conditions):
                        hour=runner.date_raw-start
                        samples.append((hour,set(conditions)))
                        return {tag:(8 if hour>=crossing else 18) for tag in conditions},{}
                    return NativeTurn(g,plan,folder,poll_interval=0,change_sampler=sample,
                                      prior_change_samples=prior,event_provider=lambda *_:{"pending":[]}).run()
                def decide(folder,now,end,due,orders,last):
                    new,views={},{}
                    for tag in due:
                        calls.append((now-start,tag));views[tag]=private_ob(tag,now,end-now)
                        mode=choice if now==start+2 and tag=="GER" else "next_table"
                        req={**request(views[tag]),change.POLICY:mode}
                        if mode=="change_only":req[change.FIELD]=WATCH
                        if mode=="timed":req["review_after_hours"]=2
                        validate_request(req,views[tag]);new[tag]=req
                    return new,views
                result=clock.run_review_loop(Path(tmp)/"exec",Path(tmp)/"trial",opening,obs,base,10,execute=execute,decide=decide)
                self.assertEqual(result["date_raw"],end)
                self.assertEqual(calls,expected_private)
                self.assertEqual(plans[0][clock.PLAN]["players"]["ITA"],plans[1][clock.PLAN]["players"]["ITA"])
                if choice=="next_table":
                    self.assertTrue(all(h<=2 for h,tags in samples if "GER" in tags))
                if choice=="change_only":
                    self.assertIsNone(plans[1][clock.PLAN]["players"]["GER"]["deadline_raw"])
                self.assertEqual([p for _,p,_ in g.calls if p.startswith("post_")],["post_unit ITA 7 10 11"])

    def test_closure_must_be_explicit_unambiguous_and_only_on_an_offered_observation(self):
        start=MovingGame().date
        own=private_ob("GER",start,10); base=request(own)
        for invalid in ({change.POLICY:"next_table",change.FIELD:WATCH},
                        {change.POLICY:"next_table","review_after_hours":2},
                        {change.POLICY:"change_only"},
                        {change.POLICY:"change_only",change.FIELD:WATCH,"review_after_hours":2},
                        {change.POLICY:"auto"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):validate_request({**base,**invalid},own)
        old=observation("GER",start,10)
        with self.assertRaisesRegex(ValueError,"published"):
            validate_request({**request(old),change.POLICY:"next_table"},old)
        self.assertEqual(change.review_policy({change.FIELD:WATCH},old),"timed")
        # No private offers at an opening or legacy private review.
        self.assertEqual(change.private_policies({clock.FLAG:True},own),[])
        self.assertEqual(change.private_policies(V2,{}),["timed","next_table"])
