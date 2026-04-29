# Debate Opening Agent

标准智能体工程版本，支持：
- 结构化 JSON 输入/输出文档
- 外部大模型调用（OpenAI 兼容接口）
- 六模块工作流编排
- 结构化文本 Prompt（`.txt` 文件）

## 工程结构

```text
app/
  agent.py
  main.py
  io/
  llm/
  models/
  modules/
  orchestrator/
  prompts/<module>/system.txt + user.txt
```

## 输入文档

`input.json`:

```json
{
  "motion": "努力比选择更重要",
  "side": "pro"
}
```

## 运行

```bash
python -m app.main --input input.json --output output.json --model gpt-4.1
```

环境变量：
- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`（可选，兼容三方网关）
- `OPENAI_MODEL`（可选）

也支持项目根目录 `.env` 文件自动加载（已提供模板）。

## 输出文档

`output.json` 为完整结构化结果，包含：
- `topic_analysis`
- `stance_model`
- `judging_criterion`
- `candidate_arguments`
- `selected_arguments`
- `first_speech`

## Prompt 组织规范

每个子模块独立维护两类提示词：
- `system.txt`：角色、边界、输出约束（例如“只输出 JSON”）
- `user.txt`：任务指令与输入占位符 `{{INPUT_JSON}}`
