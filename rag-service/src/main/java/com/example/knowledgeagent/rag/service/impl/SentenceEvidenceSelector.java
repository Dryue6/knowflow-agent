package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.vo.RagSearchItemVO;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * 对已经进入普通上下文预算的切片做抽取式精简，不补召回、不改索引，也不生成原文中没有的内容。
 * 只在证据选择实验中启用；结果仍用原切片作为引用身份。
 */
final class SentenceEvidenceSelector {
    private static final int MAX_SPANS = 3;
    private static final Pattern TEXT_RUN = Pattern.compile("[\\p{IsHan}]+|[\\p{L}\\p{N}]+(?:[-_.][\\p{L}\\p{N}]+)*");
    private static final Pattern SPACE = Pattern.compile("[\\p{Z}\\s]+");
    private static final Pattern QUESTION_BOUNDARY = Pattern.compile("[，,。；;！？?\\r\\n]+");
    private static final Pattern SOURCE_PREFACE = Pattern.compile(".*(?:中|里|内|之下|所示|规定|制度|文件)$");
    private static final String NUMERALS = "一二三四五六七八九十百零〇两0-9";
    private static final Pattern CLAUSE = Pattern.compile("(?m)^[\\p{Zs}\\t]*第[" + NUMERALS + "]{1,8}[章节条款项]");
    private static final Pattern LIST = Pattern.compile("(?m)^[\\p{Zs}\\t]*(?:[（(][" + NUMERALS
            + "]{1,6}[）)]|[" + NUMERALS + "]{1,6}[、．]|[0-9]{1,4}[.)](?![0-9])|[-*•][ \\t]+)");
    private static final Pattern BLANK_LINE = Pattern.compile("\\R[\\p{Zs}\\t]*\\R+");
    private static final Pattern SENTENCE_END = Pattern.compile("[。！？!?]+[”’」』）)]*|(?<![.0-9])\\.(?=[\\p{Z}\\s]|$)");
    private static final Pattern DEPENDENT = Pattern.compile(
            "^(?:但|但是|不过|否则|除非|除外|例外|前款|前项|前述|上述|其中|其余|还须|还应|同时须|同时应|如未|若未|未能|不适用|不予|不在此限|仅限|仅当|只有|方可|"
                    + "however\\b|otherwise\\b|unless\\b|except\\b|provided that\\b|subject to\\b)",
            Pattern.CASE_INSENSITIVE);

    private SentenceEvidenceSelector() {
    }

    /** 选段无字面依据时保留对照组原文，避免改变无上下文模型选择或引入另一套拒答策略。 */
    static Selection select(String question, List<RagSearchItemVO> chunks) {
        if (question == null || question.isBlank() || chunks.isEmpty()) {
            return new Selection(chunks, List.of());
        }
        Map<String, Integer> features = features(question);
        if (features.isEmpty()) {
            return new Selection(chunks, List.of());
        }
        List<Match> matches = new ArrayList<>();
        Map<String, Integer> frequencies = new HashMap<>();
        for (int i = 0; i < chunks.size(); i++) {
            String content = chunks.get(i).content();
            if (content == null || content.isBlank()) {
                continue;
            }
            for (Range span : segments(content)) {
                String normalized = normalize(content.substring(span.start(), span.end()));
                Set<String> covered = new LinkedHashSet<>();
                features.keySet().stream().filter(normalized::contains).forEach(covered::add);
                if (!covered.isEmpty()) {
                    matches.add(new Match(i, span, covered));
                    covered.forEach(term -> frequencies.merge(term, 1, Integer::sum));
                }
            }
        }
        if (matches.isEmpty()) {
            return new Selection(chunks, List.of());
        }

        // 优先保留较长、较少重复的匹配；后续段须覆盖新问题线索，防止多个近邻重复消费预算。
        Map<String, Double> weights = new LinkedHashMap<>();
        features.forEach((term, weight) -> weights.put(term, weight / Math.sqrt(frequencies.getOrDefault(term, 1))));
        List<Match> selected = new ArrayList<>();
        Set<String> seenFeatures = new HashSet<>();
        double firstScore = 0;
        while (selected.size() < MAX_SPANS) {
            Match next = null;
            double best = 0;
            for (Match candidate : matches) {
                if (selected.stream().anyMatch(old -> old.overlaps(candidate))) {
                    continue;
                }
                double score = candidate.weight(weights, seenFeatures);
                if (score > best) {
                    next = candidate;
                    best = score;
                }
            }
            if (next == null || (!selected.isEmpty() && best < Math.max(2.0, firstScore * 0.18))) {
                break;
            }
            if (selected.isEmpty()) {
                firstScore = best;
            }
            selected.add(next);
            seenFeatures.addAll(next.covered());
        }
        return rebuild(chunks, selected);
    }

    /** 用问题原文提取短语线索；前置的来源说明不参与选句，以免制度标题挤占正文。 */
    private static Map<String, Integer> features(String question) {
        String[] sections = QUESTION_BOUNDARY.split(question.strip());
        Map<String, Integer> features = new LinkedHashMap<>();
        for (int idx = 0; idx < sections.length; idx++) {
            String section = sections[idx].strip();
            if (idx == 0 && sections.length > 1 && SOURCE_PREFACE.matcher(section).matches()) {
                continue;
            }
            var runs = TEXT_RUN.matcher(section.toLowerCase(Locale.ROOT));
            while (runs.find()) {
                String word = runs.group();
                if (word.codePoints().allMatch(c -> Character.UnicodeScript.of(c) == Character.UnicodeScript.HAN)) {
                    int[] points = word.codePoints().toArray();
                    for (int len = 2; len <= 4; len++) {
                        for (int i = 0; i <= points.length - len; i++) {
                            features.putIfAbsent(new String(points, i, len), len - 1);
                        }
                    }
                } else if (word.length() >= 2) {
                    features.putIfAbsent(word, 2);
                }
            }
        }
        return features;
    }

    /** 忽略排版断行以匹配原文，但不对将要送入模型的文本做替换。 */
    private static String normalize(String text) {
        return SPACE.matcher(text.toLowerCase(Locale.ROOT)).replaceAll("");
    }

    /**
     * 识别条款、编号列项、空段与完整句界；不以换行、逗号或分号截断 PDF 折行及复合条件。
     * 衔接条件与前句成组；引用位置始终以原切片 UTF-16 范围为准。
     */
    private static List<Range> segments(String text) {
        Set<Integer> boundary = new HashSet<>(Set.of(0, text.length()));
        for (Pattern pattern : List.of(CLAUSE, LIST, BLANK_LINE)) {
            var matcher = pattern.matcher(text);
            while (matcher.find()) {
                boundary.add(matcher.start());
                if (pattern == BLANK_LINE) {
                    boundary.add(matcher.end());
                }
            }
        }
        List<Integer> ordered = boundary.stream().sorted().toList();
        List<Range> result = new ArrayList<>();
        for (int i = 1; i < ordered.size(); i++) {
            int start = ordered.get(i - 1);
            int end = ordered.get(i);
            var sentences = SENTENCE_END.matcher(text).region(start, end);
            List<Range> paragraph = new ArrayList<>();
            int pos = start;
            while (sentences.find()) {
                push(paragraph, text, pos, sentences.end());
                pos = sentences.end();
            }
            push(paragraph, text, pos, end);
            // 条款中紧邻的例外从句、回指句或条件结论与前句一起进入上下文。
            for (Range span : paragraph) {
                String current = text.substring(span.start(), span.end());
                if (!result.isEmpty() && DEPENDENT.matcher(current).find()) {
                    Range previous = result.get(result.size() - 1);
                    if (previous.start() >= start) {
                        result.set(result.size() - 1, new Range(previous.start(), span.end()));
                        continue;
                    }
                }
                result.add(span);
            }
        }
        return joinShortLists(text, result);
    }

    /**
     * 当冒号引出两个以上相邻短列项时保留整组，避免只选中标题或只送入其中一项。
     * 很长的多层编号制度继续按条款和完整句选择，避免标题引入数百字无关规则。
     */
    private static List<Range> joinShortLists(String text, List<Range> spans) {
        List<Range> result = new ArrayList<>();
        for (int i = 0; i < spans.size(); i++) {
            Range head = spans.get(i);
            char last = text.charAt(head.end() - 1);
            if (last == ':' || last == '：') {
                int j = i + 1;
                while (j < spans.size()) {
                    Range item = spans.get(j);
                    String gap = text.substring(spans.get(j - 1).end(), item.start());
                    if (!gap.isBlank() || BLANK_LINE.matcher(gap).find()
                            || item.end() - item.start() > 120
                            || !LIST.matcher(text.substring(item.start(), item.end())).lookingAt()) {
                        break;
                    }
                    j++;
                }
                if (j - i >= 3 && spans.get(j - 1).end() - head.start() <= 400) {
                    result.add(new Range(head.start(), spans.get(j - 1).end()));
                    i = j - 1;
                    continue;
                }
            }
            result.add(head);
        }
        return result;
    }

    /** 去除范围首尾空白但保留内部排版，拒绝纯标点或空单元。 */
    private static void push(List<Range> spans, String text, int start, int end) {
        while (start < end && Character.isWhitespace(text.charAt(start))) {
            start++;
        }
        while (start < end && Character.isWhitespace(text.charAt(end - 1))) {
            end--;
        }
        if (start < end && text.substring(start, end).codePoints().anyMatch(Character::isLetterOrDigit)) {
            spans.add(new Range(start, end));
        }
    }

    /**
     * 按原候选顺序、原文位置重组，保留稳定切片 ID。多个不相邻选段之间只加空行，
     * 不更改实际引用页码，也不声称有文档级精确偏移。
     */
    private static Selection rebuild(List<RagSearchItemVO> chunks, List<Match> selected) {
        List<RagSearchItemVO> items = new ArrayList<>();
        List<SourceRange> sourceRanges = new ArrayList<>();
        for (int i = 0; i < chunks.size(); i++) {
            var chunk = chunks.get(i);
            int index = i;
            var found = selected.stream().filter(match -> match.itemIndex() == index).map(Match::span)
                    .sorted(Comparator.comparingInt(Range::start)).toList();
            if (found.isEmpty()) {
                continue;
            }
            StringBuilder excerpt = new StringBuilder();
            Range previous = null;
            for (Range range : found) {
                if (previous != null) {
                    String gap = chunk.content().substring(previous.end(), range.start());
                    excerpt.append(gap.isBlank() ? gap : "\n\n");
                }
                excerpt.append(chunk.content(), range.start(), range.end());
                sourceRanges.add(new SourceRange(chunk.chunkId(), range.start(), range.end()));
                previous = range;
            }
            if (excerpt.length() <= chunk.content().length()) {
                items.add(new RagSearchItemVO(chunk.documentId(), chunk.documentName(), chunk.chunkId(),
                        chunk.chunkIndex(), excerpt.toString(), chunk.score()));
            } else {
                // 只防御极短的内部间隔导致额外分隔符扩大预算；此时回退到所有对照组上下文。
                return new Selection(chunks, List.of());
            }
        }
        return new Selection(List.copyOf(items), List.copyOf(sourceRanges));
    }

    /** 块内原文范围，使用 Java UTF-16 索引，右端不含。 */
    record SourceRange(Long chunkId, int utf16Start, int utf16End) {}

    record Selection(List<RagSearchItemVO> items, List<SourceRange> sourceRanges) {}

    private record Range(int start, int end) {}

    private record Match(int itemIndex, Range span, Set<String> covered) {
        /** 同一切片的重叠范围只入模一次。 */
        boolean overlaps(Match other) {
            return itemIndex == other.itemIndex && span.start() < other.span().end() && other.span().start() < span.end();
        }

        /** 匹配分按未覆盖特征累加，微调长度以优先选相关信息密度较高的句段。 */
        double weight(Map<String, Double> weights, Set<String> ignored) {
            double sum = covered.stream().filter(term -> !ignored.contains(term)).mapToDouble(weights::get).sum();
            return sum / Math.sqrt(1 + (span.end() - span.start()) / 140.0);
        }
    }
}
