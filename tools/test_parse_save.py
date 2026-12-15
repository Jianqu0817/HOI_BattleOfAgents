"""parse_save 重复键 fail-loud 与字符串转义还原的回归用例。"""
import tempfile
import unittest
from pathlib import Path

from parse_save import load_save


def write_save(folder, text):
    path = Path(folder) / "save.hoi4"
    path.write_text(text, encoding="utf-8")
    return path


class DuplicateKeyTests(unittest.TestCase):
    """重复键必须 raise（对齐战争冲突的处理口径），不得后者静默覆盖前者。"""

    def test_binary_save_requires_a_text_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "binary.hoi4"
            path.write_bytes(b"HOI4bin\0\1\0")
            with self.assertRaisesRegex(ValueError, "save_as_binary=no"):
                load_save(path, {"ITA"})

    def test_duplicate_country_tag_raises(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\nplayer="ITA"\n'
                              'countries={ ITA={ manpower=1 } ITA={ manpower=2 } }\n')
            with self.assertRaisesRegex(ValueError, "Duplicate country tag in countries block: ITA"):
                load_save(path, {"ITA"})

    def test_duplicate_state_id_raises(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\nstates={ 95={ owner="ITA" } 95={ owner="GER" } }\n')
            with self.assertRaisesRegex(ValueError, "Duplicate state id in states block: 95"):
                load_save(path, {"ITA", "GER"})

    def test_duplicate_top_level_block_raises(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\n'
                              'wars={ war={ attackers={ "GER" } defenders={ "POL" } } }\n'
                              'wars={ war={ attackers={ "ITA" } } }\n')
            with self.assertRaisesRegex(ValueError, "Duplicate top-level key: wars"):
                load_save(path, {"ITA"})

    def test_duplicate_top_level_scalar_raises(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\nversion="1.19.2.0"\n'
                              'date="1936.1.1.1"\ndate="1936.1.2.1"\n')
            with self.assertRaisesRegex(ValueError, "Duplicate top-level key: date"):
                load_save(path, {"ITA"})

    def test_repeated_inner_keys_still_become_lists(self):
        # 块内的良性重复（如 equipments 同名装备）走 parse_block 的列表归并，不受顶层守卫影响。
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\n'
                              'equipments={ infantry_equipment_1={ id=1326 } infantry_equipment_1={ id=2073 } }\n')
            save = load_save(path, set())
            rows = save["equipments"]["infantry_equipment_1"]
            self.assertEqual([row["id"] for row in rows], [1326, 2073])


class CapitulationProjectionTests(unittest.TestCase):
    def test_only_requested_public_diplomacy_fields_escape_foreign_country(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\ndate="1939.12.14.2"\n'
                'countries={ GER={ diplomacy={} } POL={ manpower=10 diplomacy={ capitulated=yes '
                'capitulated_date="1939.10.5.1" active_relations={} } } ENG={ diplomacy={} } '
                'FRA={ nested={ diplomacy={ capitulated=yes } } } ITA={ diplomacy={ '
                'capitulated=yes capitulated=no } } }\n')
            self.assertNotIn("public_capitulations", load_save(path, {"GER"}))
            saved = load_save(path, {"GER"}, capitulation_tags={"GER", "POL", "ENG", "FRA", "ITA", "SHX"})
            self.assertEqual(set(saved["countries"]), {"GER"})
            self.assertEqual(saved["public_capitulations"], {
                "GER": {"capitulated": False, "since": None},
                "POL": {"capitulated": True, "since": "1939.10.5.1"},
                "ENG": {"capitulated": False, "since": None}, "FRA": None, "ITA": None, "SHX": None})


class SubjectProjectionTests(unittest.TestCase):
    def test_subject_can_see_overlord_without_full_foreign_country_block(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\ncountries={ GER={ diplomacy={ active_relations={ SLO={'
                'puppet={ first="GER" second="SLO" autonomy_state="autonomy_puppet" start_date="1939.4.12.2" } }'
                'RKH={ puppet={ first="GER" second="RKH" autonomy_state="autonomy_satellite" } } } } }'
                'SLO={ diplomacy={ autonomy_state={ progress=14 current_state="autonomy_satellite" } } } }')
            self.assertNotIn("public_subjects", load_save(path, {"SLO"}))
            parsed = load_save(path, {"SLO"}, country_systems=True)
            self.assertEqual(set(parsed["countries"]), {"SLO"})
            self.assertEqual(parsed["public_subjects"], [{"overlord": "GER", "subject": "SLO",
                "level": "autonomy_satellite", "relationship_recorded_level": "autonomy_puppet",
                "since": "1939.4.12.2"}])
            from country_systems import build_country_systems
            own, = build_country_systems(parsed, "SLO")["query_collections"]["subject_relations"]
            self.assertEqual(own["role"], "subject")
            self.assertEqual(own["own_autonomy_progress_raw"], 14)
            full = load_save(path, {"GER"}, country_systems=True)
            overlord = build_country_systems(full, "GER")["query_collections"]["subject_relations"]
            self.assertEqual({r["peer"]: r["level"] for r in overlord}, {"SLO": "autonomy_satellite", "RKH": None})
            self.assertTrue(all(r["own_autonomy_progress_raw"] is None for r in overlord))

    def test_ambiguous_subject_data_does_not_hide_other_existing_country_systems(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\ncountries={ GER={ manpower=1 diplomacy={ active_relations={'
                ' SLO={ puppet={ first="GER" second="RKH" autonomy_state="autonomy_puppet" } } } } } }')
            parsed = load_save(path, {"GER"}, country_systems=True)
            self.assertIsNone(parsed["public_subjects"])
            self.assertEqual(parsed["countries"]["GER"]["manpower"], 1)


class StringUnescapeTests(unittest.TestCase):
    """字符串反转义必须精确；口径外的转义保持原样。"""

    def test_trailing_backslash_is_single_backslash(self):
        # 文件内容为 player="a\\"（a 后跟两个反斜杠），旧实现会解析成 a\\。
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\nplayer="a\\\\"\ndate="1936.1.1.1"\n')
            save = load_save(path, set())
            self.assertEqual(save["player"], "a\\")

    def test_known_escapes_are_unescaped(self):
        # 文件内的字面转义序列：a\\b\"c\nd\te\rf
        field = 'a\\\\b\\"c\\nd\\te\\rf'
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\nplayer="' + field + '"\n')
            save = load_save(path, set())
            self.assertEqual(save["player"], 'a\\b"c\nd\te\rf')

    def test_unknown_escape_is_kept_verbatim(self):
        # \q、\z 不在 HOI4 存档已观察到的转义口径内，保持原样而非猜测还原。
        with tempfile.TemporaryDirectory() as folder:
            path = write_save(folder, 'HOI4txt\nplayer="x\\qy\\z"\n')
            save = load_save(path, set())
            self.assertEqual(save["player"], "x\\qy\\z")


if __name__ == "__main__":
    unittest.main()
