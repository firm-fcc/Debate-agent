# 方案A 辩论回复 Agent

本实现基于你提供的“方案A 流程”。流程：
1. 状态分析
2. 读取全量策略卡
3. 选择主/辅策略
4. 注入策略卡并规划
5. 生成回答
6. 自检

## 目录结构
- debate_agent/: 核心代码
- prompts/: 各模块的 system/user prompt
- strategies/strategy_cards.json: 策略卡库
- run_pipeline.py: 端到端示例入口
- sample_input.json: 示例输入

## 关键类
- DebateStateBuilder
- SituationAnalyzer
- StrategySelector
- ResponsePlanner
- ResponseGenerator
- SelfChecker
- DebateAgent

## 运行示例
当前 `run_pipeline.py` 支持两种模式：
1. Mock 模式（默认）：用于串通流程。
2. 火山 Doubao 模式：通过 OpenAI 兼容 SDK 接入真实模型。

### Mock 模式
```powershell
$env:USE_MOCK="1"
& D:\python\python.exe d:/徐智逸的个人文件/dpkw/辩论agent/辩论agent2.0/辩论回复方案A/run_pipeline.py
```

### 火山 Doubao 模式（OpenAI 兼容）
请在火山控制台获取以下信息：
- `ARK_API_KEY`
- `ARK_BASE_URL`
- `ARK_MODEL`（模型或 endpoint id，例如 Doubao-Seed-2.0-lite 对应的 id）

可选参数：
- `ARK_TEMPERATURE`（默认 0.7）
- `ARK_TOP_P`（默认 1.0）
- `ARK_MAX_TOKENS`
- `ARK_TIMEOUT`

```powershell
$env:USE_MOCK="0"
$env:ARK_API_KEY="你的Key"
$env:ARK_BASE_URL="你的base_url"
$env:ARK_MODEL="你的model_or_endpoint_id"
$env:ARK_TEMPERATURE="0.6"
$env:ARK_TOP_P="0.9"
$env:ARK_MAX_TOKENS="800"

& D:\python\python.exe d:/徐智逸的个人文件/dpkw/辩论agent/辩论agent2.0/辩论回复方案A/run_pipeline.py
```

也可以使用本地配置文件 `config.local.json`（环境变量优先级更高）。把 API Key 写在本地文件里即可。

示例输出会写到 `sample_output.json`。

### 诊断模式
```powershell
$env:DIAG="1"
& D:\python\python.exe d:/徐智逸的个人文件/dpkw/辩论agent/辩论agent2.0/辩论回复方案A/run_pipeline.py
```
会额外生成 `sample_diagnostics.json`，包含各阶段中间结果。

## 说明
- 所有 JSON 输出要求都严格在 prompt 中规定，模型返回必须是合法 JSON。
- 策略卡结构可按 `strategies/strategy_cards.json` 扩展。



### ????????
????????????? `session_id` ??????????

?????`sample_input_turn_round1.json`
??????`sample_input_turn_round2.json`??? `session_id + opponent_utterance`???????????

```powershell
$env:USE_MOCK="1"
$env:DIAG="1"
$env:INPUT_FILE="sample_input_turn_round1.json"
python run_pipeline.py

$env:INPUT_FILE="sample_input_turn_round2.json"
python run_pipeline.py
```

??????? `sessions/<session_id>.json`?
