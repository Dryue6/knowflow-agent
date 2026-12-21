"""计时协议和停止口径单测，不需要联网或真实模型。"""
from io import BytesIO
import unittest
from bench import iter_events, require_loopback, stats, visible


class BenchTests(unittest.TestCase):
    def test_first_text_constraints(self):
        """不把空内容和 JSON 元数据当首字；普通数字文本可以计入。"""
        for x in (" ","{}","null",'""'):
            self.assertFalse(visible(x))
        for x in ("30","事实",'"正文"','{"delta":"有"}'):
            self.assertTrue(visible(x))

    def test_events_and_multiline(self):
        """不同 SSE 行结束符与合并 data 不应导致漏事件。"""
        inp=BytesIO(b': ping\r\n\r\nevent: message\ndata: alpha\ndata: beta\n\nevent: citations\ndata: []\n\n')
        self.assertEqual([(e,b) for e,b,_ in iter_events(inp)],[("message","alpha\nbeta"),("citations","[]")])

    def test_loopback_only(self):
        """不能误击外部目标、认证重定向路径或 HTTPS 代理。"""
        self.assertEqual(require_loopback("http://127.0.0.1:8080/"),"http://127.0.0.1:8080")
        for url in ("https://127.0.0.1", "http://example.org","http://p@127.0.0.1","http://127.0.0.1/path"):
            with self.assertRaises(ValueError):
                require_loopback(url)

    def test_stats_small_sample_not_p95(self):
        """SSE 小档只展示中位数和范围；有足量请求才写 P95。"""
        self.assertIsNone(stats([1,2,3],True)["p95"])
        self.assertEqual(stats(range(1,61),True)["p95"],57)


if __name__=="__main__":
    unittest.main()
