import com.example.knowledgeagent.config.OcrProperties;
import com.example.knowledgeagent.document.ocr.OcrResult;
import com.example.knowledgeagent.document.ocr.OcrService;
import com.example.knowledgeagent.document.parser.impl.PdfDocumentParser;
import com.example.knowledgeagent.document.splitter.SimpleDocumentSplitterService;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.List;
import java.util.Map;

/** 调用仓库原有 PDF 解析器和切块器；只在本地导出中间原文。 */
public class ExportAclPilot {
    /** parse 导出文档和页坐标；split 按普通或预先声明的权限区间调用相同切块器。 */
    public static void main(String[] args) throws Exception {
        if (args.length < 4) throw new IllegalArgumentException("parse|split OUT ID ...");
        var out = Path.of(args[1]);
        Files.createDirectories(out);
        if ("parse".equals(args[0])) {
            var parser = new PdfDocumentParser(new OcrService() {
                public boolean isEnabled() { return false; }
                public OcrResult recognize(byte[] bytes, String name) { throw new AssertionError("OCR disabled"); }
            }, new OcrProperties());
            for (int i = 2; i < args.length; i += 2) {
                var parsed = parser.parse(Path.of(args[i + 1]));
                String id = args[i];
                var map = new StringBuilder();
                Files.writeString(out.resolve(id + ".txt"), parsed.text());
                for (Object value : (List<?>) parsed.metadata().get("pageRanges")) {
                    var r = (Map<?, ?>) value;
                    map.append(r.get("pageNumber")).append('\t').append(r.get("startOffset"))
                       .append('\t').append(r.get("endOffset")).append('\n');
                }
                Files.writeString(out.resolve(id + ".pages.tsv"), map);
            }
        } else if ("split".equals(args[0])) {
            var splitter = new SimpleDocumentSplitterService();
            for (int i = 3; i < args.length; i++) {
                String id = args[i];
                String full = Files.readString(out.resolve(id + ".normalized.txt"));
                if (!full.equals(full.trim()) || full.contains("\r")) {
                    throw new IllegalStateException("未提供与切块器一致的全文坐标");
                }
                var rows = new StringBuilder();
                // 第 0 组使用完整全文；非 0 组逐权限连续区间切块，重叠不跨区间。
                for (String row : Files.readAllLines(Path.of(args[2]))) {
                    String[] cols = row.split("\t");
                    if (!cols[0].equals(id)) continue;
                    String mode = cols[1];
                    int lo = Integer.parseInt(cols[2]), hi = Integer.parseInt(cols[3]);
                    String section = full.substring(lo, hi);
                    // splitter 使用 Java trim，坐标取同样的 U+0020 边界而非 Unicode strip。
                    int leftTrim = 0;
                    while (leftTrim < section.length() && section.charAt(leftTrim) <= ' ') leftTrim++;
                    for (var chunk : splitter.split(section, 1800, 300)) {
                        rows.append(mode).append('\t').append(lo).append('\t').append(hi).append('\t')
                            .append(lo + leftTrim + chunk.startOffset()).append('\t')
                            .append(lo + leftTrim + chunk.endOffset()).append('\t')
                            .append(Base64.getEncoder().encodeToString(chunk.content().getBytes(StandardCharsets.UTF_8)))
                            .append('\n');
                    }
                }
                Files.writeString(out.resolve(id + ".chunks.tsv"), rows);
            }
        } else throw new IllegalArgumentException("unsupported mode");
    }
}
