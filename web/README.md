# Debate Agent Frontend Prototype

一个基于 `React + Vite + TypeScript` 的辩论 Agent 前端原型，包含：

- 入口选择页
- 全真模拟模式
- 战术分析模式

## 当前状态

- 已实现前端交互、页面结构、Mock 服务与 Markdown 下载
- 未接入后端接口
- 模型配置只保存在当前会话内存中

## 本地运行

当前机器未检测到 `node/npm`。安装 Node.js 18+ 后可执行：

```bash
npm install
npm run dev
```

## 接口预留位置

- `src/services/simulationService.ts`
- `src/services/reportService.ts`

以上文件内已标注 `TODO(api)` 注释。
