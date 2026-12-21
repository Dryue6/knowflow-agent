package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import java.util.List;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ServerEvidenceSelectorTest {
    @Test
    void separatesResponsiblePersonAndDepartmentWithOffsets() {
        String raw = "😀标题\n第一条 各部门应做好设备安保工作。\n第二条 值班主管为设备安保工作的负责人。综合部具体负责设备安保的巡查与通报。";
        var source = chunk(1, 1, raw);
        var items = ServerEvidenceSelector.select("设备安保工作由谁负责，哪个部门实际负责巡查与通报？", List.of(source)).items();
        assertEquals(2, items.size());
        assertEquals(ServerEvidenceSelector.State.SUPPORTED, items.get(0).state());
        assertEquals(ServerEvidenceSelector.State.SUPPORTED, items.get(1).state());
        var lead = items.get(0).spans().get(0);
        var dept = items.get(1).spans().get(0);
        assertTrue(lead.text().contains("值班主管"));
        assertTrue(dept.text().contains("综合部"));
        assertEquals(raw.substring(lead.start(), lead.end()), lead.text());
        assertEquals(raw.substring(dept.start(), dept.end()), dept.text());
        assertEquals(1L, lead.chunkId());
    }

    @Test
    void keepsNumberedListAndFollowingException() {
        String raw = "临时采购需附如下材料：\n（一）登记证明。\n（二）审批文件。\n但是，紧急采购除外。";
        var item = ServerEvidenceSelector.select("临时采购需附哪两份材料？", List.of(chunk(1, 1, raw))).items().get(0);
        assertEquals(ServerEvidenceSelector.State.SUPPORTED, item.state());
        assertTrue(item.spans().get(0).text().contains("登记证明。\n（二）审批文件。\n但是，紧急采购除外。"));
    }

    @Test
    void keepsKnownPartAndDeclinesUnknownIdentifierOrNoTypedField() {
        String raw = "实验室负责人由值班主管承担，值班主管为器材管理工作的负责人。设备更新预算见另行通知。";
        var items = ServerEvidenceSelector.select("器材管理工作的负责人是谁？虚构设备 KF-VOID-19 的年度换机预算是多少？", List.of(chunk(1, 1, raw))).items();
        assertEquals(2, items.size());
        assertEquals(ServerEvidenceSelector.State.SUPPORTED, items.get(0).state());
        assertEquals(ServerEvidenceSelector.State.NONE, items.get(1).state());
        assertTrue(items.get(1).spans().isEmpty());
        var missing = ServerEvidenceSelector.select("火星基地往返舱票的报销代码？", List.of(chunk(1, 1, "往返车票的报销规定。"))).items().get(0);
        assertEquals(ServerEvidenceSelector.State.NONE, missing.state());
    }

    @Test
    void abstainsOnDifferentDocumentsWithSameStrength() {
        String a = "值班主管为设备安保工作的负责人。";
        String b = "财务组长为设备安保工作的负责人。";
        var item = ServerEvidenceSelector.select("设备安保工作的负责人是谁？", List.of(chunk(1, 1, a), chunk(2, 2, b))).items().get(0);
        assertEquals(ServerEvidenceSelector.State.AMBIGUOUS, item.state());
        assertTrue(item.spans().isEmpty());
    }

    private static RagSearchItemVO chunk(long doc, long id, String text) {
        return new RagSearchItemVO(doc, "制度.pdf", id, 0, text, 1.0);
    }
}
