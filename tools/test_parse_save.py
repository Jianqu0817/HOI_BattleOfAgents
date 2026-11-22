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
