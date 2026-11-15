"""Strategy coach isolation and validation, with no model or game calls."""
from contextlib import redirect_stdout
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import strategy_coach as coach


ANSWER = {"answer": "优先处理补给。", "opportunities": [
    {"action": "检查补给枢纽", "benefit": "可能减少缺补给", "check": "是否有铁路连接"},
    {"action": "评估部队密度", "benefit": "可能减轻补给压力", "check": "当前补给消耗"}]}


class CoachTests(unittest.TestCase):
    def test_legacy_disabled_and_enabled_config(self):
        for value in (None, 0, {}, {"enabled": False}):
            self.assertFalse(coach.validate_coach_config(value)["enabled"])
        config = {"enabled": True, "model_config": "configs/model.strategy_coach.json",
                  "knowledge_file": "configs/knowledge/hoi4_strategy.md"}
        self.assertEqual(coach.validate_coach_config(config)["max_questions_per_turn"], 2)
        self.assertNotIn("max_questions_per_turn", config)
        for update in ({"enabled": 1}, {"max_questions_per_turn": 0},
                       {"max_questions_per_turn": 3}, {"max_questions_per_turn": True},
                       {"model_config": ""}, {"knowledge_file": None}, {"unexpected": True}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                coach.validate_coach_config({**config, **update})
        for bad in (False, True, [], "enabled", 1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                coach.validate_coach_config(bad)

    def test_questions_and_remaining_quota(self):
        self.assertEqual(coach.validate_questions(["a", "b"]), ["a", "b"])
        self.assertEqual(coach.validate_questions([], 0), [])
        self.assertEqual(coach.validate_questions(["a" * 1200], 1), ["a" * 1200])
        for questions, remaining in ((["a", "b"], 1), (["a"], 0), (["a"] * 3, 2),
                                     ([" "], 2), ([1], 2), (["a" * 1201], 2),
                                     ("a", 2), (("a",), 2), ([], True), ([], -1), ([], 3)):
            with self.subTest(questions=questions, remaining=remaining), self.assertRaises(ValueError):
                coach.validate_questions(questions, remaining)

    def test_messages_have_only_knowledge_and_current_question(self):
        messages = coach.build_messages("KNOWLEDGE_SENTINEL", "QUESTION_SENTINEL")
        self.assertEqual([row["role"] for row in messages], ["system", "user"])
        self.assertEqual(messages[1]["content"], "QUESTION_SENTINEL")
        self.assertIn("KNOWLEDGE_SENTINEL", messages[0]["content"])
        for hidden in ("own_observation", "player_private_context", "diplomacy", "tool_calls", "save_path"):
            self.assertNotIn(hidden, json.dumps(messages))
        self.assertEqual(coach.build_messages("KNOWLEDGE_SENTINEL", "QUESTION_SENTINEL"), messages)

    def test_callback_label_cache_and_private_delivery(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "knowledge.md").write_text("知识哨兵", encoding="utf-8")
            config = {"base_url": "https://example.invalid/v1", "model": "fake", "api_key_env": "IRON_FAKE_KEY",
                      "enable_thinking": False, "temperature": 0.3, "max_tokens": 1800, "timeout_seconds": 90}
            (root / "model.json").write_text(json.dumps(config), encoding="utf-8-sig")
            settings = {"model_config": "model.json", "knowledge_file": "knowledge.md",
                        "private_context": "DO_NOT_LEAK", "history": "DO_NOT_LEAK"}
            cache, samples = {}, []

            def fake_complete(directory, label, loaded, messages, phase, tag, require_settings):
                self.assertEqual((directory, label, phase, tag, require_settings),
                                 (root / "turn", "coach_ITA_1", "strategy_coach", "ITA", True))
                self.assertEqual(loaded, config)
                self.assertNotIn("DO_NOT_LEAK", json.dumps(messages))
                if label not in cache:
                    samples.append(label)
                    cache[label] = {"response": copy.deepcopy(ANSWER), "messages": messages}
                self.assertEqual(cache[label]["messages"], messages)
                return cache[label]

            with patch.object(coach, "ROOT", root):
                first = coach.ask_coach(root / "turn", "ITA", "怎么改善补给？", 1, settings, complete=fake_complete)
                second = coach.ask_coach(root / "turn", "ITA", "怎么改善补给？", 1, settings, complete=fake_complete)
                self.assertEqual(first, second)
                self.assertEqual(samples, ["coach_ITA_1"])
                self.assertEqual(first, {"question": "怎么改善补给？", **ANSWER,
                                         "source_model_call": "coach_ITA_1", "visibility": "player_private"})
                with self.assertRaisesRegex(RuntimeError, "provider failed"):
                    coach.ask_coach(root, "ITA", "问题", 1, settings,
                                    complete=lambda *args: (_ for _ in ()).throw(RuntimeError("provider failed")))
                with self.assertRaises(ValueError):
                    coach.ask_coach(root, "ITA", "问题", 1, settings,
                                    complete=lambda *args: {"response": {"answer": "bad"}})

    def test_invalid_arguments_do_not_reach_completion(self):
        def unexpected(*args):
            self.fail("Unexpected completion")
        for tag, question, index, settings in (("../", "a", 1, {}), ("ITA", "a", True, {}),
                                               ("ITA", "a", 0, {}), ("ITA", "a", 3, {}),
                                               ("ITA", "", 1, {}), ("ITA", "a", 1, {})):
            with self.subTest(tag=tag, index=index), self.assertRaises(ValueError):
                coach.ask_coach(Path("unused"), tag, question, index, settings, complete=unexpected)

    def test_response_protocol(self):
        self.assertEqual(coach._validate_response(ANSWER), ANSWER)
        for value in ([], {}, {**ANSWER, "answer": " "}, {**ANSWER, "opportunities": []},
                      {**ANSWER, "opportunities": ANSWER["opportunities"] * 3},
                      {**ANSWER, "opportunities": [{"action": "x"}] * 2},
                      {**ANSWER, "opportunities": [{"action": "x", "benefit": " ", "check": "x"}] * 2},
                      {**ANSWER, "actions": ["execute"]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                coach._validate_response(value)

    def test_default_model_reuses_env_reference_without_secret_lookup(self):
        output = io.StringIO()
        with redirect_stdout(output):
            config = json.loads((coach.ROOT / "configs/model.strategy_coach.json").read_text(encoding="utf-8"))
            original = json.loads((coach.ROOT / "configs/model.cast.glm.json").read_text(encoding="utf-8"))
            for key in ("base_url", "model", "api_key_env"):
                self.assertEqual(config[key], original[key])
            self.assertLessEqual(config["max_tokens"], 1800)
            self.assertNotIn("api_key", config)
            coach.model_settings(config)
        self.assertEqual(output.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
