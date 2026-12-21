import com.example.knowledgeagent.rag.prompt.RagPromptBuilder;
import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.ArrayList;
import java.util.List;

/** 离线调用实际的提示词模板；不启动 API，也不把提示词发送给模型。 */
public class BuildAclPrompt {
    /** 每行接收试验编号、问题以及已授权片段；原始提示词只写到试验临时文件。 */
    public static void main(String[] args) throws Exception {
        var output = new StringBuilder();
        var builder = new RagPromptBuilder();
        for (String line : Files.readAllLines(Path.of(args[0]))) {
            var cells = line.split("\t");
            var items = new ArrayList<RagSearchItemVO>();
            for (int i = 2; i < cells.length; i += 4) {
                int index = items.size() + 1;
                items.add(new RagSearchItemVO(Long.valueOf(cells[i]), cells[i + 1], Long.valueOf(cells[i + 2]),
                    index, decode(cells[i + 3]), 0));
            }
            var prompt = builder.build(decode(cells[1]), List.of(), List.of(), List.of(), items);
            output.append(cells[0]).append('\t').append(Base64.getEncoder()
                .encodeToString(prompt.getBytes(StandardCharsets.UTF_8))).append('\n');
        }
        Files.writeString(Path.of(args[1]), output);
    }

    /** TSV 单元传输用 Base64 保留 PDF 中的换行；不是加密或权限保护。 */
    private static String decode(String value) {
        return new String(Base64.getDecoder().decode(value), StandardCharsets.UTF_8);
    }
}
