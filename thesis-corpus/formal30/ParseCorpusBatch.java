import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

/** 调用项目 PDFBox 解析器；将每份原件的错误隔离，不以一份失败跳过其余文档。 */
public final class ParseCorpusBatch {
    /** 仅在离线目录处理已下载的清单，不调用 OCR 或问答。 */
    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        StringBuilder status = new StringBuilder();
        for (String row : Files.readAllLines(Path.of(args[1]))) {
            String[] fields = row.split("\t", 2);
            try {
                ExportAclPilot.main(new String[]{"parse", args[0], fields[0], fields[1]});
                status.append(fields[0]).append("\tOK\n");
            } catch (Exception ex) {
                String reason = ex.getClass().getSimpleName() + " " + ex.getMessage();
                status.append(fields[0]).append("\t").append(Base64.getEncoder()
                    .encodeToString(reason.getBytes(StandardCharsets.UTF_8))).append("\n");
            }
        }
        Files.writeString(out.resolve("parse-status.tsv"), status);
    }
}
