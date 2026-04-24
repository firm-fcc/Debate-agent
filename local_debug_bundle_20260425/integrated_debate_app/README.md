# 辩论展示应用

这是最终展示版入口，不再面向 Mock 演示流程。

## 启动

```powershell
python run_debate_showcase.py --host 127.0.0.1 --port 8780
```

默认地址：

```text
http://127.0.0.1:8780/
```

## 必要配置

- 开篇立论模型：`OPENING_API_KEY / OPENAI_API_KEY / ARK_API_KEY`
- 自由辩论模型：`ARK_API_KEY`
- 语音识别与语音合成：`DASHSCOPE_API_KEY`

如果你使用火山方舟：

- `ARK_MODEL` 建议填写当前账户已激活、可调用的 endpoint/model
- 若启动后提示模型额度限制、`SetLimitExceeded` 或 `Safe Experience Mode`，需要先去方舟控制台调整模型可用状态

本项目会优先读取环境变量；如果未设置，也会兼容读取：

```text
自由辩论攻防系统/config.local.json
```

## 展示流程

- 输入辩题并选择 AI 立场
- 点击“让 AI 先开篇”，生成开篇文本、语音和对应时长视频
- 人类选手直接录音发言
- 连续 10 秒静音后，本轮发言自动结束并提交
- 后端完成语音转文字、自由辩论推理、语音合成和 speaking 视频裁剪
- 页面自动播放 AI 回复，并在聊天区展示双方文本

## 视频说明

- AI 思考时展示 `silent.mp4`
- AI 发言时优先播放按语音时长裁剪后的独立 `mp4`
- 若本机没有可用 `ffmpeg`，则回退为循环播放原始 `speaking.mp4`

可选环境变量：

```text
FFMPEG_PATH
```
