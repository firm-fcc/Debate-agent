import { ModelConfig, ReportAnalysis } from '../types';

function delay(ms: number) {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

function countKeyword(text: string, keywords: string[]) {
  return keywords.reduce((sum, keyword) => {
    return sum + (text.match(new RegExp(keyword, 'gi'))?.length ?? 0);
  }, 0);
}

function createMarkdown(
  topic: string,
  summary: string,
  strengths: string[],
  weaknesses: string[],
  tactics: string[]
) {
  return [
    `# ${topic || '战术分析报告'}`,
    '',
    '## 总览',
    summary,
    '',
    '## 战术亮点',
    ...strengths.map((item) => `- ${item}`),
    '',
    '## 主要漏洞',
    ...weaknesses.map((item) => `- ${item}`),
    '',
    '## 下一轮建议',
    ...tactics.map((item) => `- ${item}`)
  ].join('\n');
}

export async function generateReportAnalysis(
  topic: string,
  transcript: string,
  config: ModelConfig
): Promise<ReportAnalysis> {
  await delay(1100);

  // TODO(api): 接入报告生成接口。此处应把 transcript、topic、config 发送到后端分析服务。
  const evidenceScore = countKeyword(transcript, ['数据', '案例', '研究', '统计', '事实']);
  const pressureScore = countKeyword(transcript, ['为什么', '依据', '是否', '如果', '请回答']);
  const framingScore = countKeyword(transcript, ['标准', '价值', '定义', '框架', '核心']);
  const paragraphCount = transcript.split(/\n+/).filter(Boolean).length;

  const summary = [
    `这份辩论文本在“${topic || '当前议题'}”上已经具备较清晰的攻防轮廓`,
    evidenceScore > 2
      ? '你方引用证据的意识较强，说明论证并非只停留在立场表态'
      : '证据支撑偏弱，当前更多是观点交锋，裁判记忆点可能不足',
    pressureScore > 3
      ? '追问压迫感较明显，说明自由辩论环节已经在主动制造对方回答成本'
      : '追问链条不够连续，仍有把优势点打散的风险',
    framingScore > 1
      ? '整体具有一定框架意识，结辩时可以进一步强化裁判视角'
      : '框架层表达不足，容易让强论点被埋没在碎片回应中'
  ].join('');

  const strengths = [
    evidenceScore > 2
      ? '文本中多次出现数据、研究或案例语汇，说明你方有意识在补足论据密度'
      : '语言节奏直接，适合转化为更强的现场输出风格'
  ];

  strengths.push(
    pressureScore > 3
      ? '追问句式较多，有利于把自由辩论从“各说各话”拉回到对方必须回应的问题上'
      : '表达相对克制，后续容易在结构优化后形成更干净的发言节奏'
  );

  strengths.push(
    paragraphCount >= 6
      ? '材料体量足够，说明你已经积累了可供裁剪和重组的有效攻防素材'
      : '文本较集中，适合作为快节奏短辩的高密度版本继续打磨'
  );

  const weaknesses = [
    evidenceScore > 2
      ? '虽然有证据，但证据和结论之间的因果桥接仍需更明确，否则容易被质疑“引用了但没论透”'
      : '缺少足够可验证素材，容易被对手打成主观判断或空泛口号'
  ];

  weaknesses.push(
    pressureScore > 3
      ? '追问较多，但若没有及时回收为结论，可能形成“问得凶但不收口”的问题'
      : '追问力度不足，对方可以较轻松地规避核心矛盾'
  );

  weaknesses.push(
    framingScore > 1
      ? '框架已出现，但还没有形成稳定复读的裁判标准，结辩记忆点不够硬'
      : '定义与评价标准不稳定，整场辩论容易被对方牵着跑'
  );

  const tactics = [
    '把整场内容压缩成 3 个裁判可复述的胜负节点，每轮发言都主动回扣其中至少 1 个',
    '自由辩论时优先抓一个最薄弱前提连续追打，不要平均拆解多个小点',
    `在下一版提示词/接口接入后，可让 ${config.modelName || '目标模型'} 先输出“可追问问题树”，再进入实战模拟`
  ];

  return {
    markdown: createMarkdown(topic, summary, strengths, weaknesses, tactics),
    summary,
    strengths,
    weaknesses,
    tactics
  };
}
