import com.example.knowledgeagent.config.OcrProperties;
import com.example.knowledgeagent.document.ocr.OcrResult;
import com.example.knowledgeagent.document.ocr.OcrService;
import com.example.knowledgeagent.document.parser.impl.PdfDocumentParser;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/** Local-only parser probe. Arguments: output directory, doc ID, PDF, repeated. */
public class ExportParserPages {
    public static void main(String[] args) throws Exception {
        if (args.length < 3 || args.length % 2 == 0) throw new IllegalArgumentException("OUT (ID PDF)+");
        Path out = Path.of(args[0]);
        Files.createDirectories(out);
        var noOcr = new OcrService() {
            public boolean isEnabled() { return false; }
            public OcrResult recognize(byte[] image, String name) { throw new AssertionError("OCR must remain off"); }
        };
        var parser = new PdfDocumentParser(noOcr, new OcrProperties());
        for (int i = 1; i < args.length; i += 2) {
            if (!args[i].matches("[A-Z0-9-]+")) throw new IllegalArgumentException("invalid identifier");
            var parsed = parser.parse(Path.of(args[i+1]));
            for (Object o : (List<?>) parsed.metadata().get("pageRanges")) {
                Map<?, ?> range = (Map<?, ?>) o;
                int start = (Integer) range.get("startOffset"), end = (Integer) range.get("endOffset");
                int page = (Integer) range.get("pageNumber");
                Files.writeString(out.resolve(args[i] + "-" + page + ".txt"), parsed.text().substring(start, end));
            }
            System.out.println(args[i] + ": " + parsed.metadata().get("pages") + " pages");
        }
    }
}
