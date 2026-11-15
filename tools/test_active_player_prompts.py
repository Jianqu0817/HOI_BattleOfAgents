from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from scoreboard import rules_text


class ActivePlayerPromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.basics = (ROOT / "configs/prompts/hoi4_basics.md").read_text(encoding="utf-8")
        cls.native_guide = (ROOT / "configs/prompts/native_guide.md").read_text(encoding="utf-8")
        cls.common_rules = (ROOT / "configs/characters/common_rules.txt").read_text(encoding="utf-8")

    def test_strategy_reference_is_not_hard_coded_to_the_legacy_five_country_run(self):
        self.assertIn("# HOI4 战略知识与经营参考", self.basics)
        self.assertNotIn("五国原生对局", self.basics)
        self.assertNotIn("GER、FRA、ITA、AUS、SWI", self.basics)
        self.assertIn("不预设国家名单", self.basics)

    def test_game_knowledge_does_not_blanket_forbid_management_actions(self):
        outdated_claims = (
            "仅作背景知识",
            "本场原生五国接口未开放",
            "它们即使出现在百科、聊天或玩家建议中，也不得写入 actions",
            "科研、生产等尚未开放",
        )
        for prompt in (self.basics, self.native_guide):
            for claim in outdated_claims:
                self.assertNotIn(claim, prompt)
        self.assertIn("空科研槽", self.basics)
        self.assertIn("闲置资源", self.basics)

    def test_runtime_tools_and_normal_game_checks_define_capability(self):
        for prompt in (self.basics, self.native_guide):
            self.assertIn("实际加载的工具", prompt)
            self.assertIn("明确启用", prompt)
            self.assertIn("正常游戏合法性检查", prompt)
            self.assertIn("提议", prompt)
        self.assertIn("不得猜对象 ID", self.basics)
        self.assertIn("不能猜造", self.native_guide)

    def test_turns_reward_explained_progress_without_forcing_war_or_empty_actions(self):
        for prompt in (self.basics, self.native_guide):
            self.assertIn("机会成本", prompt)
            self.assertIn("不因没有战斗", prompt)
            self.assertIn("强制开战", prompt)
            self.assertIn("持续命令", prompt)

    def test_personality_does_not_change_permissions(self):
        self.assertIn("性格不是权限规则", self.common_rules)
        self.assertIn("不能因为角色谨慎", self.common_rules)
        self.assertIn("不能借角色设定绕过", self.common_rules)

    def test_exhibition_goal_is_active_country_development_not_interface_validation(self):
        rendered = rules_text({"mode": "exhibition"}, turn_limit=12, step_hours=24)
        self.assertIn("主动经营本国", rendered)
        self.assertIn("可衡量的国力或战略收益", rendered)
        self.assertNotIn("验证正常操作", rendered)
        self.assertNotIn("强制开战", rendered)


if __name__ == "__main__":
    unittest.main()
