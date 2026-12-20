import com.example.knowledgeagent.rag.prompt.RagPromptBuilder;
import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import java.nio.charset.StandardCharsets;
import java.util.List;

/**
 * 仅用于隔离诊断：从标准输入接收复核过的原文，用现有构造器生成无历史的单片证据 Prompt。
 * 不暴露 HTTP 接口，不参与正式系统问答，也不将问题或原文打印到服务日志。
 */
public class BuildGoldPrompt {
    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("QUESTION DOCUMENT");
        var text = new String(System.in.readAllBytes(), StandardCharsets.UTF_8);
        var item = new RagSearchItemVO(1L, args[1], 1L, 0, text, 1);
        System.out.print(new RagPromptBuilder().build(args[0], List.of(), List.of(item)));
    }
}
