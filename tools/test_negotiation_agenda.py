"""Military cooperation topics, old prompt compatibility and public visibility."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from negotiation_agenda import COMMITMENT_GUIDANCE, host_cue
from showrunner import micro_diplomacy_task, settings


class NegotiationAgendaTests(unittest.TestCase):
    def test_legacy_round_tasks_are_byte_identical(self):
        stages = {
            1: "提出具体条件：说明愿意做什么、希望谁回应及交换条件；没有交易需要可说明立场。",
            2: "回应修改或分歧：针对上一轮的具体条件，提出接受范围、修改条件或分歧。",
            3: "收束谈判：根据前两轮明确接受、拒绝或未达成，并说清仍适用的条件；不要把未回应视为同意。",
        }
        for number, stage in stages.items():
            expected = (f"这是第{number}轮公开沟通。" + stage
                        + "同轮发言并行，不能假装看过对手本轮尚不可见的回复；只回应已提供的前轮发言。"
                          "无需一定谈成，也没有固定的国家先后顺序。不要提交执行动作。输出{country,message}。")
            for show in (None, {}, {"micro_diplomacy": True}, {"cooperation_agenda": False}):
                self.assertEqual(micro_diplomacy_task(number, show).encode(), expected.encode())
                self.assertEqual(host_cue(show), "")

    def test_explicit_opt_in_validation(self):
        for value in ("true", 1, {}, None):
            with self.assertRaisesRegex(ValueError, "cooperation_agenda must be boolean"):
                settings({"cooperation_agenda": value}, ["GER", "ITA"])
        with self.assertRaisesRegex(ValueError, "requires micro_diplomacy"):
            settings({"cooperation_agenda": True}, ["GER", "ITA"])
        self.assertTrue(settings({"cooperation_agenda": True, "micro_diplomacy": True}, ["GER", "ITA"])["cooperation_agenda"])

    def test_deployment_config_is_validated_without_changing_legacy_settings(self):
        tags = ["GER", "ITA"]
        self.assertNotIn("deployment_objectives", settings({}, tags))
        self.assertEqual(settings({"deployment_objectives": {}}, tags)["deployment_objectives"], {})
        goals = {"GER": [{"id": "deploy", "title": "部署", "deadline": "1939.8.28.12",
                          "assignments": [{"division_id": 123, "target_provinces": [456]}]}]}
        for flags in ({}, {"turn_agenda": True}, {"active_player_tools": True},
                      {"turn_agenda": "yes", "active_player_tools": True}):
            with self.assertRaisesRegex(ValueError, "deployment_objectives requires"):
                settings({**flags, "deployment_objectives": goals}, tags)
        flags = {"turn_agenda": True, "active_player_tools": True}
        self.assertEqual(settings({**flags, "deployment_objectives": goals}, tags)["deployment_objectives"], goals)
        for invalid in ({"FRA": []}, {"GER": "invalid"}, {"GER": [{"id": "missing-fields"}]}):
            with self.assertRaises(ValueError):
                settings({**flags, "deployment_objectives": invalid}, tags)

    def test_three_rounds_cover_task_exchange_and_outcome_without_forcing_action(self):
        show = {"cooperation_agenda": True}
        tasks = [micro_diplomacy_task(number, show) for number in (1, 2, 3)]
        for text in ("方向", "时间窗", "兵力", "空中", "海上", "要价", "暂不行动"):
            self.assertIn(text, tasks[0])
        for text in ("交换条件", "若拒绝", "替代"):
            self.assertIn(text, tasks[1])
        for text in ("已达成", "未达成", "你自己下一步", "不能把沉默当同意"):
            self.assertIn(text, tasks[2])
        for task in tasks:
            self.assertIn(COMMITMENT_GUIDANCE, task)
            self.assertIn("同轮发言并行", task)
            self.assertIn("不强迫出兵、谈成或指定谁先开战", task)
            self.assertIn("不要提交执行动作", task)

    def test_host_cue_does_not_project_private_show_fields(self):
        show = {"cooperation_agenda": True,
                "turn_agendas": {"GER": {"goal": "SECRET_AGENDA"}},
                "profiles": {"GER": {"experience": "SECRET_GUIDE"}},
                "private_intent": "SECRET_INTENT", "military_orders": "SECRET_ORDERS"}
        original = copy.deepcopy(show)
        cue = host_cue(show)
        self.assertEqual(show, original)
        self.assertNotIn("SECRET", cue)
        self.assertEqual(cue, host_cue({"cooperation_agenda": True}))
        for text in ("方向", "时间窗", "海空支援", "价码", "不替玩家敲定结果", "未经证实的外部新闻"):
            self.assertIn(text, cue)

    def test_routed_prompts_are_opt_in_public_and_tactical_stays_short(self):
        from model_trial import call_country, NATIVE_BRIEF_V6
        from story_channels import public_commentary_messages
        from test_showrunner import CONFIG, intent
        from test_native_proposals import proposal_observation
        tags = ["AUS", "ITA"]
        own = proposal_observation("AUS")[0]
        base_show = {"micro_diplomacy": True, "table_host": True,
                     "strict_public_context": True, "native_projection_version": NATIVE_BRIEF_V6,
                     "turn_agendas": {"AUS": {"goal": "SECRET_OWN"}, "ITA": {"goal": "SECRET_OTHER"}}}
        public = [{"country": tag, "round": 1, "message": "愿谈海空支援"} for tag in tags]

        def messages_for(show, number=1):
            with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=({"country": "AUS", "message": "可以谈"}, {})):
                root = Path(folder)
                call_country(root, CONFIG, own, "diplomacy", public if number > 1 else [],
                             public_round=number, tags=tags, show_config=settings(show, tags))
                label = "diplomacy" + (f"_{number}" if number > 1 else "")
                return json.loads((root / "model_calls" / (label + "_AUS.json")).read_text(encoding="utf-8"))["messages"]

        # False must preserve the full serialized prompt, not only the stage phrase.
        self.assertEqual(messages_for(base_show), messages_for({**base_show, "cooperation_agenda": False}))
        opted = {**base_show, "cooperation_agenda": True}
        for number in (1, 2, 3):
            messages = messages_for(opted, number)
            payload = json.loads(messages[1]["content"])
            self.assertIn(micro_diplomacy_task(number, opted), payload["task"])
            self.assertNotIn("SECRET_", json.dumps(messages))
        legacy_host = public_commentary_messages(own, public, show=base_show)
        self.assertEqual(legacy_host, public_commentary_messages(own, public, show={**base_show, "cooperation_agenda": False}))
        host = public_commentary_messages(own, public, show=opted)
        self.assertIn(host_cue(opted), json.loads(host[1]["content"])["task"])
        self.assertNotIn("SECRET_", json.dumps(host))
        tactical = {**base_show, "review_mode": "tactical", "tactical_briefings": True,
                    "operation_anchors": {"AUS": {"turn_id": 1, "intent": intent("AUS"),
                                                    "decision": {"country": "AUS", "reason": "沿用", "actions": []}}}}
        old_short = messages_for(tactical)
        self.assertIn("同步公开作战通报", json.loads(old_short[1]["content"])["task"])
        self.assertEqual(old_short, messages_for({**tactical, "cooperation_agenda": True}))


if __name__ == "__main__":
    unittest.main()
