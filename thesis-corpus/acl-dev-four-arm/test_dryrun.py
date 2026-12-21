"""验证四组解释和指标计数；此处只用虚构片段，不需要问答服务。"""
import unittest
from dryrun import candidates, choose_budget, expected_status, lib, prompt_sections


class DryRunTests(unittest.TestCase):
    def test_status_truth_table(self):
        """原文不存在与资料存在但无权，不能合并成同一种拒答。"""
        self.assertEqual("NONE", expected_status([], []))
        self.assertEqual("DENIED", expected_status(["f"], []))
        self.assertEqual("PARTIAL", expected_status(["f","g"], ["f"]))
        self.assertEqual("ALLOW", expected_status(["f"], ["f"]))

    def test_acl_granularity(self):
        """同一角色在四组有意采用不同的资料边界。"""
        a=[{"doc":"A","roles":{"FINANCE"}},{"doc":"B","roles":{"STAFF"}}]
        doc_acl={"A":{"STAFF"},"B":{"STAFF"}}
        self.assertEqual(a,candidates("A","GUEST",a,doc_acl))
        self.assertEqual(a,candidates("B","STAFF",a,doc_acl))
        self.assertEqual([],candidates("B","GUEST",a,doc_acl))
        self.assertEqual(a[1:],candidates("C","STAFF",a,doc_acl))
        self.assertEqual(a[1:],candidates("D","STAFF",a,doc_acl))

    def test_no_cross_source_partial_join(self):
        """同一事实的两个替代出处各自要完整，不能跨组混合。"""
        f={"fact":[[("a",{1,2})],[("b",{3,4})]]}
        self.assertEqual([],lib.fact_set(f,{"a":{1},"b":{4}})["fact"])
        self.assertEqual([2],lib.fact_set(f,{"b":{3,4}})["fact"])

    def test_rejected_alternative_does_not_make_authorized_hit(self):
        """即便出现一条完整但未授权的备选路径，也不能给授权召回计分。"""
        f={"fact":[[("a",{1})],[("b",{2})]]}
        seen=lib.fact_set(f,{"b":{2}})
        gold=lib.fact_set(f,{"a":{1}})
        self.assertFalse(set(seen["fact"]) & set(gold["fact"]))

    def test_budget_and_empty_prompt(self):
        """预算计 UTF-16；上下文为空不应有普通来源正文。"""
        picked,n=choose_budget([{"text":"甲😀"},{"text":"乙丙"},{"text":"丁"}],4)
        self.assertEqual((["甲😀","丁"],4),([x["text"] for x in picked],n))
        self.assertIsNone(prompt_sections("没有可用知识库资料"))


if __name__=="__main__":
    unittest.main()
