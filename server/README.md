# Debate Showcase Server

这个 `server/` 目录是可直接上传到 GitHub 的后端展示包。

包含内容：
- `integrated_debate_app/`：网页展示与后端编排
- `speech_tools/`：语音识别与合成封装
- `开篇立论系统/`：开篇立论 agent
- `自由辩论攻防系统/`：自由辩论 agent
- `run_debate_showcase.py`：展示应用启动入口
- `run_timestamped_opening.py`：带时间戳落盘的开篇测试脚本

不包含内容：
- 本地密钥
- 运行日志、音频、视频、时间戳产物
- `视频/` 里的大体积 mp4 素材

## 启动前准备

1. 在 `自由辩论攻防系统/` 下复制 `config.example.json` 为 `config.local.json`
2. 填入你自己的模型与语音密钥
3. 在 `视频/` 目录放入这两个素材文件：
   - `silent.mp4`
   - `speaking.mp4`

## 启动

```powershell
python run_debate_showcase.py --host 127.0.0.1 --port 8780
```

打开：

```text
http://127.0.0.1:8780/
```
