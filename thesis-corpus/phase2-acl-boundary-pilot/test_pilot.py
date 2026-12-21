"""独立验证评分定义：不依赖网络或生成模型。"""
import unittest
from pilot import canonical, coverage, fact_set, u16


class ScoreTests(unittest.TestCase):
    def test_whitespace_does_not_hide_punctuation(self):
        """原文对齐允许空白变化，但必须保留中文标点与原位置。"""
        self.assertEqual(("甲，乙", [0, 2, 4]), canonical("甲\n， 乙"))

    def test_utf16_offsets(self):
        """通过代理对字符验证 Java 位移转换。"""
        self.assertEqual([0, 1, 3, 4], u16("甲🙂乙"))

    def test_split_one_alternative_not_mix_two(self):
        """允许同一出处多块覆盖；不把不相干出处的半句拼成完整事实。"""
        facts = {"materials": [[("one", {1, 2})], [("two", {3, 4})]]}
        self.assertEqual([], fact_set(facts, {"one": {1}, "two": {4}})["materials"])
        self.assertEqual([2], fact_set(facts, {"two": {3, 4}})["materials"])
        shared = coverage([{"doc": "one", "indices": {1}}, {"doc": "one", "indices": {2}}])
        self.assertEqual([1], fact_set(facts, shared)["materials"])

    def test_multiple_required_spans(self):
        """一个出处若需要多段证据，只有全覆盖才记命中。"""
        f = {"joint": [[("one", {1}), ("two", {2})]]}
        self.assertEqual([], fact_set(f, {"one": {1}})["joint"])
        self.assertEqual([1], fact_set(f, {"one": {1}, "two": {2}})["joint"])


if __name__ == "__main__":
    unittest.main()
