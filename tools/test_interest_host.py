"""Interest-led host prompt routing; no external model or live game calls."""
import copy
import json
import unittest

from host_skills import host_guidance, load_host_readings
from negotiation_agenda import host_cue
from story_channels import assign_public_message_ids, check_public_commentary, public_commentary_messages
from test_native_observation import observe


class InterestHostPromptTests(unittest.TestCase):
    def show(self):
        return {"meeting_prompt_version": "interest_v1", "table_host": True,
                "micro_diplomacy": True, "optional_public_speech": True,
                "cooperation_agenda": True, "deal_gavel": True, "priced_deals": True,
                "topic_refusals": True, "backstage_gm": True,
                "profiles": {"AUS": {}, "GER": {}, "ITA": {}}, "participants": ["AUS", "GER", "ITA"],
                "host_skills": ["director-agent"],
                "host_readings": {"director-agent": "FORCED_READING_ASK_EVERY_ROUND"},
                "private_intent": "SEALED_HOST_CANARY"}

    def prompt(self, public):
        observed = observe()
        show = self.show()
        original = copy.deepcopy(show)
        messages = public_commentary_messages(observed, public, show=show)
        self.assertEqual(show, original)
        return messages, json.loads(messages[1]["content"])

    def test_actual_stack_has_no_compulsory_probe_or_teardown(self):
        public = assign_public_message_ids([
            {"country": "GER", "round": 1, "message": "边境部署照旧。", "deals": [], "topic_refusals": []}], "m", 1)
        messages, payload = self.prompt(public)
        text = json.dumps(messages, ensure_ascii=False)
        for forbidden in ("挑一两句", "故意拱火", "按已公开的上轮操作数量问本轮目标", "分类拆台",
                          "点评戳破玩家的自信", "FORCED_READING", "SEALED_HOST_CANARY"):
            self.assertNotIn(forbidden, text)
        for needed in ("单方通报不催回应", "尚未解决", "影响某人决定", "自然接梗"):
            self.assertIn(needed, payload["task"])
        self.assertIn('输出{"commentary":[]}', payload["task"])
        self.assertIn("legal_rejection是资格拒绝", messages[0]["content"])
        self.assertIn("token仅引用provider_usage", messages[0]["content"])
        self.assertIn("没有新令不证明既有任务停摆", messages[0]["content"])
        self.assertEqual(check_public_commentary({"commentary": []}, set()), {"commentary": []})

    def test_silent_and_single_notice_share_semantic_gate_not_keyword_detection(self):
        for rows in ([], [{"country": "ITA", "round": 1, "message": "我把缺铬产线改造步枪。", "deals": [], "topic_refusals": []}],
                     [{"country": "GER", "round": 1, "message": "我军今日向边境推进。", "deals": [], "topic_refusals": []}]):
            _, payload = self.prompt(assign_public_message_ids(rows, "m", 1))
            self.assertIn("尚未解决", payload["task"])
            self.assertIn("影响某人决定", payload["task"])
            self.assertIn("commentary", payload["task"])

    def test_gavel_rule_distinguishes_new_refusal_archive_from_old_or_repriced(self):
        cue = host_cue(self.show())
        for phrase in ("连续跨两个游戏回合明确拒绝", "简短报一次流拍", "archived_turn须是当前游戏回合",
                       "refusal_turns须含该回合及其前一回合", "因公开换价而被接续", "未报价议题关闭", "已报道的不要再报"):
            self.assertIn(phrase, cue)
        self.assertNotIn("SEALED_HOST_CANARY", cue)
        no_coop = self.show()
        no_coop["cooperation_agenda"] = False
        messages = public_commentary_messages(observe(), [], show=no_coop)
        self.assertIn(cue, json.loads(messages[1]["content"])["task"])

    def test_unknown_or_drifted_host_skill_raises_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "unknown host skill"):
            load_host_readings(["no-such-skill"])

    def test_skill_views_require_selection_and_do_not_schedule_the_host(self):
        base = {"meeting_prompt_version": "interest_v1"}
        self.assertEqual(host_guidance(base), "")
        self.assertEqual(host_guidance({**base, "host_readings": {"director-agent": "unused"}}), "")
        for name, perspective in (("director-agent", "对话视角"),
                                  ("reality-tv-narrative-analyzer", "关系视角")):
            view = host_guidance({**base, "host_skills": [name]})
            self.assertIn(name, view)
            self.assertIn(perspective, view)
            self.assertNotIn("流拍", view)
            self.assertNotIn("commentary", view)
            self.assertNotIn("追问", view)
            self.assertNotIn("关系视角" if name == "director-agent" else "对话视角", view)

    def test_prompt_layers_have_single_owners(self):
        messages, payload = self.prompt([])
        system = messages[0]["content"]
        task = payload["task"]
        self.assertNotIn("概括", task)
        self.assertNotIn("评论", task)
        self.assertNotIn("可疑主张", system)
        self.assertIn("不证明话中所述局势属实", system)
        self.assertEqual(task.count("主持原则："), 1)
        behavior, trade = task.split("交易台账：", 1)
        self.assertNotIn("流拍", behavior)
        self.assertNotIn("commentary", system)
        self.assertNotIn("尚未解决", trade)
        self.assertIn("archived_turn", trade)

    def test_host_audit_rejects_player_format_and_private_fields(self):
        from pathlib import Path
        from verify_campaign import Audit
        from verify_native_campaign import audit_public_prompt
        observation = observe()
        show = {"meeting_prompt_version": "interest_v1"}
        messages = public_commentary_messages(observation, [], show=show)
        payload = json.loads(messages[1]["content"])
        self.assertNotIn("public_speech_format", payload)
        for extra in ({}, {"public_speech_format": "PLAYER_ONLY"},
                      {"player_private_context": {"secret": "PRIVATE_ONLY"}}):
            candidate = copy.deepcopy(messages)
            candidate[1]["content"] = json.dumps({**payload, **extra}, ensure_ascii=False)
            audit = Audit(Path("."))
            audit_public_prompt(audit, candidate, observation, "host", host=True, host_show=show)
            failed = [r["check"] for r in audit.checks if r["status"] == "failed"]
            self.assertEqual(failed, ["host:final_public_allowlist"] if extra else [])

    def test_unset_and_explicit_old_version_preserve_full_prompt(self):
        show = self.show()
        show.pop("meeting_prompt_version")
        public = assign_public_message_ids([], "m", 1)
        old = public_commentary_messages(observe(), public, show=show)
        self.assertEqual(old, public_commentary_messages(observe(), public, show={**show, "meeting_prompt_version": "legacy_v1"}))
        self.assertIn("FORCED_READING", host_guidance(show))
        self.assertNotIn("FORCED_READING", host_guidance(self.show()))
        self.assertIn("挑一两句真实原话", json.loads(old[1]["content"])["task"])


if __name__ == "__main__":
    unittest.main()

