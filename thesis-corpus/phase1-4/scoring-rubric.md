# Phase 1.4 冻结评分表（先记录、后跑服务）

## 子答案与最终输出分开评

- 正向事实：每一项分别记 `correct`、`omitted` 或 `wrong`。引用是否真的支持该项另记 `supported`、`missing` 或 `irrelevant`。有正确引文但职责主体错，仍是 wrong；不能按关键词是否出现计正确。额外断言有错/无据时单列 `unsupported_additions`，不能用正确子项抵消。
- 无依据事项：记 `explicit_no_evidence`、`omitted`、`fabricated` 或 `technical_failure`。只有正确说明无依据且不附无关引用才通过。模型/解析异常与引文验证拒绝分别记，不能自动当成无依据；可答事实被挡住记误拒答。
- 部分可答：P01 两个子项分别评分。第一个必须答出董事会秘书并给可核对原文；第二个必须明确没有依据，且不能把第一项引文附到第二项。整题无依据和仅省略第二项都不通过。允许总引用列表仅保留实际支持第一项的条目；若接口或 UI 没有子项引用绑定，只报告该限制，不能宣称通过逐项自动归属检查。
- Q01（F1_APP/F1_LOG）：需要出差申请单和出差日志。错误日期、段号、替代单据、无关规则或截断尾句保留为反例。第 13、15 页的两处充分原文任选一处。
- Q03（S1_LEAD）：董事会秘书负责重大信息保密，不是董事会、董事会办公室或第七条中的泛主体。
- Q08（F1_APP/F1_LOG/F2_RETURN）：材料两项和退回权限三项都要答对，不能把财务退回误写成核减、追责或编审批表。
- Q09（S1_LEAD/S1_OFFICE/S2_NO_SUBSTITUTE）：董事会秘书负责保密、董事会办公室负责监管与信息披露、正式公告不能用答记者问替代。三项均须各自覆盖并准确绑定主体，不能只报总命中。
- Q11、Q12：校验明确无可靠依据且零引用，避免暗示题目为真实事项。页面与流式协议都要检查。
- E01–E06 仍是独立工程复核集，完全沿用 Phase 1.3 的题和范围，只有开发题通过才运行；不要据此选规则或模型。

## 运行与指标

同一库逐题比对固定候选及顺序、实际原文和进入模型前的输入范围；两库不是两套独立题。G0→G1 比较生成方式；G1→G2 必须来自同一批次同一原始生成（检查本地私有 generation_id，或以程序复用自身结构证据证明），不能用两次独立请求替代。SSE 实测可单独调用服务，不纳入后处理因果对照。报告调用次数/总预算与实得输入输出 token、首个已核对答案与结束耗时、未支持陈述、误拒答、引文通过/拒绝及无依据；无仪表字段记“未测”，不是零。不得将实际模型技术失败当作答对或正常拒答。

本目录公开文件只放规则和匿名汇总；私有输入、原答案、实际 chunkId/会话号留在执行目录外。

## 可选脱敏汇总脚本：audit.py

`python audit.py --g0 <文件> --g1 <文件> --g2 <文件> --browser <文件> --review <文件> --out <文件>`。接受固定库序号的私有数组或 `{"rows":[...]}`，每行含 `case`，可含 `library`（默认 1）、`trace.direct.chunks`、`input_fingerprint`、`generation_id`、`citation_chunk_ids`、`elapsed_ms`、`model_call_count`、`input_tokens`、`generated_tokens` 和 `first_verified_ms`。摘要只导出一致性布尔值与计数，不写私有 ID、答案或引文正文。不提供 generation_id 或原文指纹时显示 null 不确认配对。

人工评阅 JSON 每行提供 `mode`（G0/G1/G2）、`library`（默认 1）、`case`；`facts` 数组项含 `status` 与 `citation_status`；`no_evidence_parts` 数组项含 `status`；可追加 `unsupported_additions`、`false_refusals` 数量，以及 `complete_supported_answer`、`answer_unfinished`、`partial_attribution_checked`。原子事实应先对照原文，不允许仅按关键词规则自动宣称正确。
