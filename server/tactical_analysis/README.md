# Clash Point 提取模块

## 1. 安装依赖

```bash
pip install -r requirements.txt
```

## 2. 配置环境变量

PowerShell 示例：

```powershell
$env:OPENAI_API_KEY="你的key"
# 可选：如果是 OpenAI 兼容平台，配置 base url
$env:OPENAI_BASE_URL="https://api.openai.com/v1"
# 可选：默认模型
$env:LLM_MODEL="gpt-4.1-mini"
```

## 3. 放入你的提示词

编辑 `prompts/clashpoint_prompt.txt`，替换成你已经写好的提示词。

## 4. 执行提取

```bash
python run_clashpoint_extract.py --input input.json --output output_clashpoints.json
```

## 5. 输出

结果会写入 `output_clashpoints.json`。
