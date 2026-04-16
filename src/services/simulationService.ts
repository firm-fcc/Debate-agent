import { DebateMessage, DebateSide, SimulationTurnRequest, TurnOwner } from '../types';
import { createId } from '../utils/id';

const phaseResponseMap: Record<SimulationTurnRequest['phase'], string[]> = {
  opening: [
    '我先锁定比较标准：这场辩论真正要看的，不是表面效率，而是谁更能稳定兑现长期结果',
    '你刚才已经起了立论，但裁判真正会记住的是标准和因果链，我会把这两点继续压实'
  ],
  freeDebate: [
    '对方刚才的漏洞，在于把个别案例当成普遍规律，你可以继续追问样本范围和因果链条',
    '这一轮不要平均发力，集中拆对方最脆弱的前提，再把节奏拉回你的主轴'
  ],
  closing: [
    '总结陈词不再铺新点，只需要把裁判最容易记住的三处胜负节点钉牢',
    '最后阶段要回到判断框架，让对方的回应看起来零散，而你的论证像完整闭环'
  ]
};

function delay(ms: number) {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

function getSideLabel(side: DebateSide) {
  return side === 'proposition' ? '正方' : '反方';
}

function getOwnerLabel(owner: TurnOwner) {
  return owner === 'user' ? '用户' : '数字人';
}

export async function simulateDebateTurn(request: SimulationTurnRequest): Promise<DebateMessage> {
  await delay(850);

  const { topic, phase, speakerSide, owner, previousMessages, remainingMs, modelConfig } = request;

  // TODO(api): 接入大模型对话。此处应调用后端/代理层，传入 topic、phase、speakerSide、owner、previousMessages、remainingMs、modelConfig。
  const stageTemplates = phaseResponseMap[phase];
  const selectedTemplate = stageTemplates[Math.floor(Math.random() * stageTemplates.length)];
  const providerHint = modelConfig.modelName
    ? `当前原型模拟使用 ${modelConfig.modelName} 的话术风格`
    : '当前为前端 mock 回合内容';
  const contextHint = previousMessages.length
    ? `我会接着上一轮“${previousMessages[previousMessages.length - 1]?.content.slice(0, 26) ?? ''}”往下拆`
    : '这是本场的起手回合，我会先把论证框架立起来';

  return {
    id: createId('agent'),
    role: owner,
    side: speakerSide,
    stage: phase,
    source: 'text',
    createdAt: new Date().toISOString(),
    status: 'final',
    content: `${getOwnerLabel(owner)}现在代表${getSideLabel(speakerSide)}发言，当前辩题是“${topic}”${selectedTemplate}${contextHint}本轮可用时间约 ${Math.max(
      1,
      Math.round(remainingMs / 1000)
    )} 秒${providerHint}`
  };
}
