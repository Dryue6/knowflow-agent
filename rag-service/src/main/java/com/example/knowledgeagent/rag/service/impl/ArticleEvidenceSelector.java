package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.vo.RagSearchItemVO;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/** 对已进入普通上下文预算的候选选择连续的条款片段，不改变召回、索引或固定资料。 */
final class ArticleEvidenceSelector {
    private static final Pattern ARTICLE = Pattern.compile(
            "(?m)^[\\p{Zs}\\t]*第[一二三四五六七八九十百千万零〇两0-9]{1,9}条(?![一二三四五六七八九十0-9条])");
    private static final Pattern WORD = Pattern.compile("[\\p{IsHan}]+|[\\p{L}\\p{N}]+");
    private static final Pattern SPACE = Pattern.compile("[\\s\\p{Z}]+");
    private static final Pattern PART = Pattern.compile(
            "[，,；;。！？?\\r\\n]+|(?:以及|还有|另外)(?=(?:谁|哪|什么|何时|如何|是否|能否|可否))");
    private static final Pattern QUESTION = Pattern.compile(
            "谁|何(?:人|时|处|种|项|地)|如何|怎么|怎样|什么|哪|几|多少|能否|可否|是否|有没有|能不能|可不可以|是不是|吗\\s*$|\\b(?:who|what|when|where|which|how|whether)\\b",
            Pattern.CASE_INSENSITIVE);
    private static final int MAX_TARGETS = 4;

    private ArticleEvidenceSelector() {}

    /**
     * C 用原问题选条，D 按问题结构分别给子问选条。结果仍是候选切片中连续原文；
     * 无法为子问找到足够词面线索时，保留同预算输入，不将选段失败误当成没有证据。
     */
    static Result select(String question, List<RagSearchItemVO> chunks, boolean coverage) {
        if (chunks.isEmpty()) return fallback(chunks, 0, 0, "no_candidates");
        if (question == null || question.isBlank()) return fallback(chunks, 0, 0, "no_question");
        List<String> targets = coverage ? targets(question) : List.of(question);
        if (targets.size() > MAX_TARGETS) return fallback(chunks, targets.size(), 0, "too_many_targets");
        List<Unit> units = new ArrayList<>();
        for (int i = 0; i < chunks.size(); i++) addUnits(units, i, chunks.get(i).content());
        Map<String, Double> weights = weights(features(question), units);
        Set<Unit> chosen = new LinkedHashSet<>();
        int covered = 0;
        for (String target : targets) {
            Set<String> terms = features(target);
            Unit best = null;
            double top = 0;
            for (Unit unit : units) {
                double value = score(unit, terms, weights);
                if (value > top) { best = unit; top = value; }
            }
            // 只判断可观测的词面线索是否充分，并不宣称语义上已验证所有答案。
            if (best == null || top < 2.5) {
                return fallback(chunks, targets.size(), covered, "weak_target_signal");
            }
            chosen.add(best);
            covered++;
        }
        if (!coverage || targets.size() == 1) {
            // 单目标可补一个包含新线索的条款，但不重复同一文本。
            Set<String> extra = features(question);
            Unit first = chosen.iterator().next();
            extra.removeIf(first.normalized()::contains);
            Unit second = null;
            double top = 3.5;
            for (Unit unit : units) {
                if (chosen.contains(unit) || first.normalized().contains(unit.normalized())
                        || unit.normalized().contains(first.normalized())) continue;
                double value = score(unit, extra, weights);
                if (value > top) { second = unit; top = value; }
            }
            if (second != null) chosen.add(second);
        }
        return rebuild(chunks, units, chosen, targets.size(), covered);
    }

    /** 遇到带问句信号的片段才结束子问，将前置条件或来源说明并入对应问句。 */
    static List<String> targets(String question) {
        List<String> result = new ArrayList<>();
        StringBuilder pending = new StringBuilder();
        for (String part : PART.split(question)) {
            if (part.isBlank()) continue;
            if (!pending.isEmpty()) pending.append('，');
            pending.append(part.strip());
            if (QUESTION.matcher(part).find()) {
                result.add(pending.toString());
                pending.setLength(0);
            }
        }
        if (result.isEmpty()) return List.of(question);
        if (!pending.isEmpty()) result.set(result.size()-1, result.get(result.size()-1) + '，' + pending);
        return result;
    }

    /** 两个条号之间保留编号清单、相邻职责和例外；块边界处不伪造缺失的条文。 */
    private static void addUnits(List<Unit> out, int index, String text) {
        if (text == null || text.isBlank()) return;
        int lo = 0;
        var matcher = ARTICLE.matcher(text);
        while (matcher.find()) {
            if (matcher.start() > lo) addUnit(out, index, text, lo, matcher.start());
            lo = matcher.start();
        }
        addUnit(out, index, text, lo, text.length());
    }

    /** 原文只去掉首尾空白，范围以 Java UTF-16 块内半开区间记录。 */
    private static void addUnit(List<Unit> out, int index, String text, int lo, int hi) {
        while (lo < hi && space(text.charAt(lo))) lo++;
        while (lo < hi && space(text.charAt(hi-1))) hi--;
        String body = text.substring(lo, hi);
        if (body.codePoints().anyMatch(Character::isLetterOrDigit)) {
            out.add(new Unit(index, lo, hi, SPACE.matcher(body.toLowerCase(Locale.ROOT)).replaceAll("")));
        }
    }

    private static boolean space(char ch) { return Character.isWhitespace(ch) || Character.isSpaceChar(ch); }

    /** 线索只从问题抽取，用连续的 2–4 个汉字或完整外文词，不读金标和题号。 */
    private static Set<String> features(String question) {
        Set<String> result = new LinkedHashSet<>();
        var words = WORD.matcher(question.toLowerCase(Locale.ROOT));
        while (words.find()) {
            String word = words.group();
            if (word.codePoints().allMatch(c -> Character.UnicodeScript.of(c) == Character.UnicodeScript.HAN)) {
                int[] points = word.codePoints().toArray();
                for (int n=2; n<=4; n++) {
                    for (int i=0; i+n<=points.length; i++) result.add(new String(points,i,n));
                }
            } else if (word.length()>1) result.add(word);
        }
        return result;
    }

    /** 每次计算一次候选内词频，降低高频通用词对相关性排序的影响。 */
    private static Map<String, Double> weights(Set<String> terms, List<Unit> units) {
        Map<String, Double> result = new LinkedHashMap<>();
        for (String term : terms) {
            long df = units.stream().filter(x -> x.normalized().contains(term)).count();
            result.put(term, Math.min(3, term.length()-1) / Math.sqrt(Math.max(1, df)));
        }
        return result;
    }

    /** 轻度惩罚过长条款，避免条款纯靠长度占优，但不从已选条内移除条件。 */
    private static double score(Unit unit, Set<String> terms, Map<String,Double> weights) {
        double value = 0;
        for (String term : terms) {
            if (unit.normalized().contains(term)) value += weights.getOrDefault(term, 0.0);
        }
        return value / (1 + Math.sqrt((unit.end()-unit.start()) / 400.0) * 0.18);
    }

    /** 保持原候选及条款的出现顺序；过滤后的分隔符不会扩大预算。 */
    private static Result rebuild(List<RagSearchItemVO> originals, List<Unit> ordered, Set<Unit> chosen, int requested, int covered) {
        List<RagSearchItemVO> items = new ArrayList<>();
        List<SentenceEvidenceSelector.SourceRange> ranges = new ArrayList<>();
        for (int i=0; i<originals.size(); i++) {
            var original = originals.get(i);
            String text = original.content();
            StringBuilder body = new StringBuilder();
            int last = -1;
            for (Unit unit : ordered) {
                if (unit.index()!=i || !chosen.contains(unit)) continue;
                if (last >= 0 && unit.start()>last) {
                    String gap = text.substring(last, unit.start());
                    body.append(gap.isBlank() ? gap : gap.length()>=2 ? "\n\n" : "\n");
                }
                body.append(text, unit.start(), unit.end());
                ranges.add(new SentenceEvidenceSelector.SourceRange(original.chunkId(), unit.start(), unit.end()));
                last = unit.end();
            }
            if (!body.isEmpty()) {
                if (body.length()>text.length()) return fallback(originals, requested, covered, "budget_guard");
                items.add(new RagSearchItemVO(original.documentId(), original.documentName(), original.chunkId(),
                        original.chunkIndex(), body.toString(), original.score()));
            }
        }
        return new Result(List.copyOf(items), List.copyOf(ranges), requested, covered, "none");
    }

    /** 整块回退也记录真实原文范围。未找到证据时不凭空产生候选。 */
    private static Result fallback(List<RagSearchItemVO> originals, int requested, int covered, String reason) {
        var ranges = originals.stream().filter(x -> x.content()!=null && !x.content().isEmpty())
                .map(x -> new SentenceEvidenceSelector.SourceRange(x.chunkId(), 0, x.content().length())).toList();
        return new Result(originals, ranges, requested, covered, reason);
    }

    record Result(List<RagSearchItemVO> items, List<SentenceEvidenceSelector.SourceRange> ranges,
                  int requested, int covered, String fallback) {}
    private record Unit(int index, int start, int end, String normalized) {}
}
