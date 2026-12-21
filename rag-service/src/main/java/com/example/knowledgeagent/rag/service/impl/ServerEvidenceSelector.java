package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import java.util.*;
import java.util.regex.Pattern;

/** 仅从已选普通候选中定位原文；词面判断是实验启发式，不是语义验证。 */
final class ServerEvidenceSelector {
    private static final Pattern INTERROGATIVE = Pattern.compile(
            "谁|哪|什么|何人|何时|如何|怎么|怎样|多少|几[项份个年天]|能否|可否|是否|有没有|含不含|属于.*吗|吗$");
    private static final Pattern SENTENCE_END = Pattern.compile("[。！？!?]+[”’」』）)]*|(?<![.0-9])\\.(?=\\s|$)");
    private static final Pattern PART = Pattern.compile("[，,；;。！？?\\r\\n]+");
    private static final Pattern IDENTIFIER = Pattern.compile("(?i)\\b[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)+\\b");
    private static final Pattern HAN = Pattern.compile("[\\p{IsHan}]+");
    private static final Pattern TITLE = Pattern.compile("《[^》]+》|（[^）]*草案[^）]*）");
    private static final Pattern LIST = Pattern.compile("(?m)^[ \\t]*(?:第[一二三四五六七八九十0-9]+[条项]|[（(][一二三四五六七八九十0-9]+[）)]|[0-9]+[、.)])");
    private static final Pattern ENUM_ITEM = Pattern.compile("(?m)^[ \t]*(?:[（(][一二三四五六七八九十0-9]+[）)]|[0-9]+[、.)])");
    private static final Pattern QUALIFIER = Pattern.compile("^(?:但|但是|不过|除非|例外|上述|前款|前项|其中|仅限|否则|不适用|不在此限|其余|如未|若未)");
    private static final Pattern RESP = Pattern.compile("负责人|由.{1,32}负责|负责[人者]");
    private static final Pattern RESP_EXACT = Pattern.compile("(?:为|是).{0,32}负责人");
    private static final Pattern ACT = Pattern.compile("有权|可予|应予|不得|可要求|有权责令|必须");
    private static final Pattern QUOTED_PAIR = Pattern.compile("《[^》]{1,28}》.{0,20}《[^》]{1,28}》");
    private static final Pattern LIST_EVIDENCE = Pattern.compile("《[^》]{1,28}》.{0,20}《[^》]{1,28}》|包含|包括|须附|需附|应附|需有|应有|应同时");
    private static final List<String> PARTICULARS = List.of("代码","编号","号码","预算","金额","比例","费率","期限","时限","年限");
    private static final List<String> QUESTION_MARKERS = List.of("请说明","是否","有没有","谁","哪两份","哪两项","哪三项","哪个部门","哪种","哪些","何人","什么","如何","怎么","能否","可否","实际","该制度","同一份制度","这三份","试点文件","这份制度");
    private static final int MAX_SPAN = 850;

    enum State { SUPPORTED, NONE, AMBIGUOUS }
    record Span(Long chunkId, Long documentId, String documentName, int start, int end, String text) {}
    record Item(String question, State state, List<Span> spans) {}
    record Result(List<Item> items) {}
    private record Segment(int start, int end) {}
    private record Choice(Span span, String normalized, double score) {}
    private ServerEvidenceSelector() {}

    /** 不请求模型、搜索或相邻未入选的块；署名与 UTF-16 范围绑定于传入同一份原文。 */
    static Result select(String question, List<RagSearchItemVO> candidates) {
        if (question == null || question.isBlank()) return new Result(List.of());
        List<RagSearchItemVO> fixed = candidates == null ? List.of() : candidates;
        return new Result(split(question).stream().map(sub -> locate(sub, fixed)).toList());
    }

    static List<String> split(String question) {
        List<String> questions = new ArrayList<>();
        StringBuilder pending = new StringBuilder();
        for (String fragment : PART.split(question)) {
            String s = fragment.strip();
            if (s.isEmpty()) continue;
            if (!pending.isEmpty()) pending.append('，');
            pending.append(s);
            if (INTERROGATIVE.matcher(s).find()) {
                questions.add(pending.toString());
                pending.setLength(0);
            }
        }
        if (questions.isEmpty()) return List.of(question);
        if (!pending.isEmpty()) {
            int last = questions.size() - 1;
            questions.set(last, questions.get(last) + "，" + pending);
        }
        return questions.size() > 4 ? List.of(question) : List.copyOf(questions);
    }

    /** 按问题谓词加权；标题、条号和纯通用问句不能单独通过证据门槛。 */
    private static Item locate(String sub, List<RagSearchItemVO> candidates) {
        boolean responsibility = sub.contains("负责人") || sub.contains("谁") && sub.contains("负责");
        boolean dept = sub.contains("部门") && (sub.contains("负责") || sub.contains("职责"));
        boolean actions = sub.contains("处置权") || sub.contains("有权") || sub.contains("怎么处理") || sub.contains("如何处理");
        boolean list = sub.matches(".*(?:哪[二两三四五六七八九十0-9]+[项目份种]|哪些|包括什么|包含什么|需要.*证明).*");
        String q = TITLE.matcher(sub).replaceAll(" ");
        q = q.replaceFirst("^.{1,70}制度(?:中|里|内|中规定)?[，,:：]", "");
        for (String marker : QUESTION_MARKERS) q = q.replace(marker, " ");
        Set<String> features = new LinkedHashSet<>();
        var tokens = HAN.matcher(q);
        while (tokens.find()) {
            String term = tokens.group();
            for (int len = 2; len <= 4; len++) for (int p = 0; p + len <= term.length(); p++) {
                features.add(term.substring(p, p + len));
            }
        }
        var idMatcher = IDENTIFIER.matcher(sub);
        List<String> identifiers = new ArrayList<>();
        while (idMatcher.find()) identifiers.add(idMatcher.group().toLowerCase(Locale.ROOT));
        List<String> required = PARTICULARS.stream().filter(q::contains).toList();
        List<Choice> options = new ArrayList<>();
        for (RagSearchItemVO chunk : candidates) {
            if (chunk == null || chunk.chunkId() == null || chunk.content() == null) continue;
            String raw = chunk.content();
            for (Segment s : segments(raw)) {
                String excerpt = raw.substring(s.start(), s.end());
                String compact = normalize(excerpt);
                if (compact.length() < 10 || !identifiers.stream().allMatch(compact::contains)
                        || !required.stream().allMatch(compact::contains)) continue;
                double lexical = 0;
                int longHits = 0;
                int hits = 0;
                for (String feature : features) {
                    if (!compact.contains(feature)) continue;
                    if (feature.length() >= 3) longHits++;
                    hits++;
                    lexical += feature.length() - 1;
                }
                if (hits < 2 || longHits == 0 && hits < 3) continue;
                double semantic = 0;
                if (responsibility) {
                    if (RESP_EXACT.matcher(compact).find()) semantic += 23;
                    else if (RESP.matcher(compact).find()) semantic += 15;
                    else continue;
                }
                if (dept) {
                    if (!compact.contains("负责") && !compact.contains("职责")) continue;
                    if (compact.contains("具体负责")) semantic += 6;
                }
                if (actions) {
                    if (!ACT.matcher(compact).find()) continue;
                    semantic += 7;
                }
                if (list) {
                    if (!LIST_EVIDENCE.matcher(compact).find() && !LIST.matcher(excerpt).find()) continue;
                    semantic += 6;
                    if (QUOTED_PAIR.matcher(compact).find()) semantic += 8;
                }
                if (lexical < 4 && semantic == 0) continue;
                double score = lexical + semantic - Math.min(compact.length(), 850) / 150.0;
                options.add(new Choice(new Span(chunk.chunkId(), chunk.documentId(), chunk.documentName(), s.start(), s.end(), excerpt), compact, score));
            }
        }
        options.sort(Comparator.comparingDouble(Choice::score).reversed());
        if (options.isEmpty()) return new Item(sub, State.NONE, List.of());
        Choice best = options.get(0);
        // 跨文档的近似得分且不同文字，不强行替用户决定采用哪份制度。
        boolean tied = options.stream().skip(1).anyMatch(x -> best.score() - x.score() < 0.5
                && !Objects.equals(x.span().documentId(), best.span().documentId())
                && !x.normalized().contains(best.normalized()) && !best.normalized().contains(x.normalized()));
        return tied ? new Item(sub, State.AMBIGUOUS, List.of()) : new Item(sub, State.SUPPORTED, List.of(best.span()));
    }

    /** 不按逗号和分号截断句内列表、前提及否定；补全紧邻的但书、例外或编号清单。 */
    private static List<Segment> segments(String raw) {
        List<Segment> single = new ArrayList<>();
        var sentence = SENTENCE_END.matcher(raw);
        int start = 0;
        while (sentence.find()) {
            append(single, raw, start, sentence.end());
            start = sentence.end();
        }
        append(single, raw, start, raw.length());
        List<Segment> selected = new ArrayList<>();
        for (int i = 0; i < single.size(); i++) {
            Segment first = single.get(i);
            int next = i + 1, end = first.end();
            String prior = raw.substring(first.start(), end);
            while (next < single.size()) {
                Segment n = single.get(next);
                String follow = raw.substring(n.start(), n.end());
                boolean join = QUALIFIER.matcher(follow).find()
                        || (prior.endsWith("：") || ENUM_ITEM.matcher(prior).find()) && ENUM_ITEM.matcher(follow).lookingAt();
                if (!join || n.end() - first.start() > MAX_SPAN) break;
                end = n.end();
                prior = follow;
                next++;
            }
            if (end - first.start() <= MAX_SPAN) selected.add(new Segment(first.start(), end));
        }
        return selected;
    }

    private static void append(List<Segment> items, String raw, int start, int end) {
        while (start < end && Character.isWhitespace(raw.charAt(start))) start++;
        while (start < end && Character.isWhitespace(raw.charAt(end - 1))) end--;
        if (start < end) items.add(new Segment(start, end));
    }

    private static String normalize(String s) {
        return s.replaceAll("[\\p{Z}\\s]+", "").toLowerCase(Locale.ROOT);
    }
}
