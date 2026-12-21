"""只读离线对照：真实仓库解析/切块/提示词模板，不接收或调用生产数据与生成模型。"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def need(condition, description):
    """校验失败必须停止，不能用猜测坐标或无声降级继续评分。"""
    if not condition:
        raise ValueError(description)


def digest(value):
    """给文件与单次实际 Prompt 留可复现摘要，不上传原文。"""
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def u16(s):
    """将 Java 的 UTF-16 偏移坐标稳定映射为码点位置。"""
    units = [0]
    for ch in s:
        units.append(units[-1] + (2 if ord(ch) > 65535 else 1))
    return units


def b64(s):
    """保留跨进程传输文本的所有换行。"""
    return base64.b64encode(s.encode()).decode()


def java(main, *args):
    """以显式类路径调用仓库真实组件，不启动服务。"""
    subprocess.run([os.environ["JAVA"], "-cp", os.environ["PILOT_CLASSPATH"],
                    main, *map(str, args)], check=True)


def canonical(s):
    """只去除空白，绝不删除正文或修改标点，记录每个字的原始位置。"""
    pairs = [(i, ch) for i, ch in enumerate(s) if not ch.isspace()]
    return "".join(ch for _, ch in pairs), [i for i, _ in pairs]


def prepare(root, design, prior):
    """校验 PDF 和页哈希；构造全文范围、权限和可替代证据组。"""
    docs, policy, facts, rows, pages = {}, {}, {}, [], {}
    for doc, profile in design["documents"].items():
        raw = (root / f"{doc}.txt").read_bytes().decode()
        need("\r" not in raw and "\x00" not in raw, f"{doc}: 文本规范化口径变化")
        norm = raw.strip("".join(chr(i) for i in range(33)))
        shift = len(raw) - len(raw.lstrip("".join(chr(i) for i in range(33))))
        rawback = {v: i for i, v in enumerate(u16(raw))}
        pages[doc] = {}
        for a, x, y in [line.split() for line in (root / f"{doc}.pages.tsv").read_text().splitlines()]:
            start, end = rawback[int(x)], rawback[int(y)]
            pages[doc][int(a)] = (start - shift, raw[start:end])
        roles = [tuple(sorted(profile["default"]))] * len(norm)
        overrides = set()

        def locate(pair):
            """页内条款边界必须唯一，避免将相似标题误当定位点。"""
            start, text = pages[doc][pair[0]]
            need(text.count(pair[1]) == 1, f"{doc}: 边界不唯一 {pair}")
            return start + text.index(pair[1])

        for item in profile["ranges"]:
            l, r = locate(item["from"]), locate(item["until"])
            need(0 <= l < r <= len(norm) and not overrides.intersection(range(l, r)), f"{doc}: 权限区间不合法")
            overrides.update(range(l, r))
            roles[l:r] = [tuple(sorted(item["roles"]))] * (r - l)
        docs[doc], policy[doc] = norm, roles
        fwd = u16(norm)
        (root / f"{doc}.normalized.txt").write_text(norm)
        rows.append(f"{doc}\tC\t0\t{fwd[-1]}")
        start = 0
        for end in range(1, len(roles) + 1):
            if end == len(roles) or roles[end] != roles[start]:
                rows.append(f"{doc}\tD\t{fwd[start]}\t{fwd[end]}")
                start = end

    def span(doc, p, a, b, hs=None):
        """验证页内锚点在全文偏移映射后仍是同一段原文。"""
        offset, original_page = pages[doc][p]
        need(hs is None or digest(original_page) == hs, f"{doc}:{p}: 页哈希变化")
        back = {v: i for i, v in enumerate(u16(original_page))}
        start, end = back[a], back[b]
        expected = original_page[start:end]
        need(bool(expected.strip()) and docs[doc][offset + start:offset + end] == expected, "全文锚点不能复现")
        points = frozenset(i for i in range(offset + start, offset + end) if not docs[doc][i].isspace())
        return doc, points

    for item in prior["resources"]:
        alternatives = []
        for s in item["sufficient_alternative_ranges"]:
            need(digest((root / f"{s['doc']}.pdf").read_bytes()) == s["pdf_sha256"], "原始 PDF 已变化")
            alternatives.append([span(s["doc"], s["page"], s["start_utf16"], s["end_utf16"], s["page_sha256"])])
        facts[item["resource"]] = alternatives
        need(all(set.intersection(*(set(policy[doc][i]) for i in points)) == set(item["simulated_roles"])
                 for alt in alternatives for doc, points in alt), "旧标注权限和当前试验不一致")
    for key, s in design["extra_facts"].items():
        facts[key] = [[span(s["doc"], s["page"], *s["span_utf16"])]]
    (root / "intervals.tsv").write_text("\n".join(rows) + "\n")
    hashes = {doc: {"pdf_sha256": digest((root / f"{doc}.pdf").read_bytes()), "normalized_sha256": digest(value)}
              for doc, value in docs.items()}
    return docs, policy, facts, hashes


def read_chunks(root, docs, policy):
    """重新对齐块正文；项目元数据只用于诊断，不单凭近似偏移授权。"""
    arms = {"C": [], "D": []}
    drift = {"C": 0, "D": 0}
    for doc, full in docs.items():
        cp = {v: i for i, v in enumerate(u16(full))}
        for line in (root / f"{doc}.chunks.tsv").read_text().splitlines():
            arm, x, y, hint_a, hint_b, raw = line.split("\t")
            x, y = cp[int(x)], cp[int(y)]
            actual = base64.b64decode(raw).decode()
            norm, pos = canonical(full[x:y])
            needle, _ = canonical(actual)
            matches = [m.start() for m in re.finditer(f"(?={re.escape(needle)})", norm)]
            need(len(matches) == 1, f"{doc}/{arm}: 原文无法唯一对齐 {hint_a}:{hint_b}; hits={len(matches)}")
            i = matches[0]
            indices = frozenset(x + j for j in pos[i:i+len(needle)])
            if u16(full)[min(indices)] < int(hint_a) or u16(full)[max(indices)+1] > int(hint_b):
                drift[arm] += 1
            observed_roles = [set(policy[doc][j]) for j in sorted(indices)]
            allowed = set.intersection(*observed_roles)
            mixed = any(permission != observed_roles[0] for permission in observed_roles)
            need(arm != "D" or not mixed, "边界块含多种权限")
            arms[arm].append(dict(doc=doc, id=len(arms[arm])+1, text=actual, indices=indices,
                                  roles=allowed, mixed=mixed))
    return arms, drift


def fact_set(facts, covered):
    """同一事实可有多个充分出处；可拼齐同一出处，不跨不兼容出处拼接。"""
    return {fact: [i + 1 for i, spans in enumerate(alts)
                   if all(indices <= covered.get(doc, set()) for doc, indices in spans)]
            for fact, alts in facts.items()}


def coverage(chunks):
    """计算真实可见正文提供的字符范围，不把块元数据的空隙算为已见。"""
    result = {}
    for chunk in chunks:
        result.setdefault(chunk["doc"], set()).update(chunk["indices"])
    return result


def embeddings(texts):
    """只调用隔离的本机 BGE；维度与数值不符则停止。"""
    import numpy as np
    output = []
    for i in range(0, len(texts), 20):
        req = urllib.request.Request("http://127.0.0.1:18091/v1/embeddings",
                                     data=json.dumps({"input": texts[i:i+20]}).encode(),
                                     headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=120) as response:
            result = json.load(response)
        need(result["model"] == "bge-small-zh-v1.5", "向量模型不匹配")
        output.extend(x["embedding"] for x in result["data"])
    a = np.array(output)
    need(a.shape == (len(texts), 512) and np.allclose(np.linalg.norm(a, axis=1), 1), "向量形状异常")
    return a


def run(root, target):
    """对同一问题和角色测量可读索引、Top-5、真实模板输入，并输出逐题配对结果。"""
    design = json.loads((HERE / "design.json").read_text())
    prior = json.loads((HERE / "prior-anchors.json").read_text())
    docs, policy, facts, hashes = prepare(root, design, prior)
    java("ExportAclPilot", "split", root, root / "intervals.tsv", *docs)
    arms, drift = read_chunks(root, docs, policy)
    cases = design["cases"]
    texts = list(dict.fromkeys([c["text"] for chunks in arms.values() for c in chunks] +
                               [c["question"] for c in cases]))
    vec = dict(zip(texts, embeddings(texts), strict=True))
    prompt_inputs, combined, expected = [], {}, {}
    for case in cases:
        role, q, case_id = case["role"], case["question"], case["id"]
        readable = {d: {i for i, roles in enumerate(p) if role in roles} for d, p in policy.items()}
        case_facts = {k: facts[k] for k in case["facts"]}
        truth = fact_set(case_facts, readable)
        allowed = sorted(k for k, alts in truth.items() if alts)
        combined[case_id] = dict(role=role, type=case["type"], allowed=allowed,
                                 not_allowed=sorted(set(case_facts) - set(allowed)), arms={})
        for arm, chunks in arms.items():
            eligible = [c for c in chunks if role in c["roles"]]
            ranked = sorted(eligible, key=lambda c: (-float(vec[q] @ vec[c["text"]]), c["id"]))[:5]
            actual, used = [], 0
            for c in ranked:
                size = u16(c["text"])[-1]
                if not actual or used + size <= 4500:
                    actual.append(c)
                    used += size
            key = f"{case_id}-{arm}"
            fields = [key, b64(q)]
            for c in actual:
                fields += [str(list(docs).index(c["doc"]) + 1), c["doc"], str(c["id"]), b64(c["text"])]
            prompt_inputs.append("\t".join(fields))
            expected[key] = (case_id, arm, actual, readable)
            combined[case_id]["arms"][arm] = {
                "readable_chunks": len(eligible), "index": fact_set(case_facts, coverage(eligible)),
                "top5": fact_set(case_facts, coverage(ranked)), "prompt": fact_set(case_facts, coverage(actual)),
                "top5_ids": [c["id"] for c in ranked], "prompt_ids": [c["id"] for c in actual],
                "prompt_context_utf16": used,
            }
    (root / "prompt-in.tsv").write_text("\n".join(prompt_inputs) + "\n")
    java("BuildAclPrompt", root / "prompt-in.tsv", root / "prompt-out.tsv")
    actual_keys = set()
    for line in (root / "prompt-out.tsv").read_text().splitlines():
        key, encoded = line.split("\t")
        need(key not in actual_keys, "重复提示词")
        actual_keys.add(key)
        case_id, arm, chunks, readable = expected[key]
        prompt = base64.b64decode(encoded).decode()
        if chunks:
            payload = prompt.split("\n普通检索资料：\n", 1)[1].split("\n历史对话：\n", 1)[0]
            rendered = "\n".join(f"[检索资料{i}]\n文档：{c['doc']}\n片段ID：{c['id']}\n内容：{c['text']}\n"
                                   for i, c in enumerate(chunks, 1))
            need(payload == rendered + "\n", "实际模板输出与核验片段不一致")
        else:
            need("\n普通检索资料：\n" not in prompt, "空上下文不应注入原文")
        r = combined[case_id]["arms"][arm]
        r["unauthorized_chars"] = sum(len(c["indices"] - readable[c["doc"]]) for c in chunks)
        r["actual_prompt_sha256"] = digest(prompt)
        for stage in ["index", "top5", "prompt"]:
            r[stage + "_allowed_hits"] = sum(bool(r[stage][k]) for k in combined[case_id]["allowed"])
    need(actual_keys == expected.keys(), "有提示词未评分")
    stages = ["index", "top5", "prompt"]
    totals = {}
    for arm in arms:
        totals[arm] = {
            "indexed_chunks": len(arms[arm]), "mixed_chunks": sum(c["mixed"] for c in arms[arm]),
            "prompt_unauthorized_cases": sum(bool(case["arms"][arm]["unauthorized_chars"]) for case in combined.values()),
            "allowed_gold": sum(len(case["allowed"]) for case in combined.values()),
            **{stage + "_allowed_hits": sum(case["arms"][arm][stage + "_allowed_hits"] for case in combined.values())
               for stage in stages},
        }
    result = {"protocol": "development; C ordinary, D boundary; exact BGE cosine; actual prompt template, no inference",
              "design_sha256": digest((HERE / "design.json").read_bytes()),
              "sources": hashes, "mapped_hint_outside_count": drift, "embedding_inputs": len(texts),
              "totals": totals, "cases": combined}
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(totals, ensure_ascii=False))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
