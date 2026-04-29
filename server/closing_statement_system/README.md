# debate_closing_system

基于 5-Agent 流水线的辩论总结陈词生成系统（方案 A）：
1. `RecordConsolidationAgent`
2. `WinAssessmentAgent`
3. `NarrativeConstructionAgent`
4. `DraftingAgent`
5. `ReviewCompressionAgent`

## 目录结构

- `debate_closing_system/schemas/`：JSON Schema 与枚举
- `debate_closing_system/prompts/`：每个 Agent 的系统与用户提示模板
- `debate_closing_system/agents/`：Agent 类定义（均继承 `BaseAgent`）
- `debate_closing_system/pipeline/`：流水线与校验器
- `debate_closing_system/models/`：输入/中间态/输出 dataclass
- `debate_closing_system/utils/`：JSON、日志、时长估算、LLM client
- `tests/`：测试与样例输入

## 如何运行 pipeline

```bash
python run_demo.py
```

运行时会读取根目录的 `model_config.json`，并按其中配置选择模型。
运行后会生成 `closing_output.json`（或你在配置里指定的输出路径）。

## 如何替换 Prompt

每个 Agent 的 Prompt 在 `debate_closing_system/prompts/<agent_name>/`：
- `system.txt`
- `user.txt`（支持 `{{payload_json}}` 占位符）

直接修改文本模板即可，不需要改 Agent 主流程代码。

## 如何接入不同模型

直接编辑根目录 `model_config.json`：

```json
{
  "provider": "openai_compatible",
  "model_name": "gpt-4o-mini",
  "api_key": "<YOUR_API_KEY>",
  "base_url": "https://api.openai.com/v1",
  "temperature": 0.3,
  "max_tokens": 2000,
  "timeout_sec": 60,
  "max_retries": 3,
  "retry_backoff_sec": 2.0,
  "input_path": "tests/fixtures/sample_case_ai_college.json",
  "output_path": "closing_output.json"
}
```

注意：`api_key` 必须是服务商签发的 API Key，不是 endpoint/deployment id。
如果你不想把密钥写入文件，也可以留空并使用环境变量 `ARK_API_KEY` 或 `OPENAI_API_KEY`。

- `provider` 支持：
- `deterministic`：本地演示模式（不请求外部 API）
- `openai_compatible`：OpenAI 兼容接口（`base_url + /chat/completions`）
- 可参考 `model_config.example.json`。
- 建议 `temperature` 维持在 `0.2~0.5`，并保留 JSON 输出约束。

## 测试

```bash
pytest -q
```

## 样例输入

样例位于：`tests/fixtures/sample_case_ai_college.json`，辩题为“大学生在学习和写作过程中应用 AI 的利弊”。
