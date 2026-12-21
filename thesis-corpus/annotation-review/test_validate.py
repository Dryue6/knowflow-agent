"""测试计分规则和 UTF-16 坐标边界；不载入正式标注。"""
import unittest
from validate_draft import classify, readers_for_span, span_bytes


class ReviewTests(unittest.TestCase):
    def test_four_states(self):
        """无答案须有事实分母，部分授权不冒充完整。"""
        self.assertEqual(classify([],[]),"NONE")
        self.assertEqual(classify(["A"],[]),"DENIED")
        self.assertEqual(classify(["A","B"],["A"]),"PARTIAL")
        self.assertEqual(classify(["A"],["A"]),"ALLOW")

    def test_mixed_span_uses_intersection(self):
        """公共条款与受限条款一起作为证据时，不能取两者权限并集。"""
        rules=[{"u16":[0,7],"roles":["STAFF","FINANCE"]},{"u16":[7,20],"roles":["FINANCE"]}]
        self.assertEqual(readers_for_span(rules,4,10),{"FINANCE"})
        self.assertEqual(readers_for_span(rules,1,7),{"STAFF","FINANCE"})

    def test_utf16_half_open(self):
        """用含补充平面字符的原文检查 UTF-16，不按 Python 字符数切。"""
        raw="甲😀乙".encode("utf-16-le")
        self.assertEqual(span_bytes(raw,1,3).decode("utf-16-le"),"😀")
        with self.assertRaises(UnicodeDecodeError):
            span_bytes(raw,1,2)
        with self.assertRaises(ValueError):
            span_bytes(raw,0,5)


if __name__=="__main__":
    unittest.main()
