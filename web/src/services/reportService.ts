import html2canvas from 'html2canvas';
import { jsPDF } from 'jspdf';

import {
  DebateMessage,
  DebateReport,
  DebateReportRequest,
  DebateReportStatus,
  DebateSide,
  ReportClashPoint,
  ReportEvidenceSnippet,
  ReportScoreDimension,
  ReportStrategyCombo,
  ReportStrategyMetric,
  ReportTimelineClashMetric,
  ReportTimelineSegment,
  ReportTurningPoint,
  TurnOwner
} from '../types';
import { createMomentumChartModel, createRadarChartModel } from '../utils/reportCharts';
import { createId } from '../utils/id';

interface DebateReportJob {
  reportId: string;
  status: Exclude<DebateReportStatus, 'idle'>;
  report: DebateReport | null;
  error: string;
}

interface DebateReportJobResponse {
  ok: boolean;
  reportId: string;
  status: Exclude<DebateReportStatus, 'idle'>;
  report?: DebateReport;
  error?: string;
}

interface ClashThemeDefinition {
  id: string;
  title: string;
  keywords: readonly string[];
  disagreement: string;
  takeaway: string;
  userTemplate: string;
  agentTemplate: string;
}

interface ClashThemeAnalysis extends ClashThemeDefinition {
  heat: number;
  favoredSide: DebateSide | 'balanced';
  phases: DebateMessage['stage'][];
  phaseScores: Record<DebateMessage['stage'], number>;
  userViewpoint: string;
  agentViewpoint: string;
  summary: string;
}

const reportJobs = new Map<string, DebateReportJob>();

const PHASE_ORDER = ['opening', 'freeDebate', 'closing'] as const;

const SCORE_DIMENSIONS = [
  { id: 'clarity', label: '立论清晰度', keywords: ['定义', '标准', '首先', '换句话说', '核心'] },
  { id: 'response', label: '回应针对性', keywords: ['刚才', '对方', '回应', '针对', '你方'] },
  { id: 'evidence', label: '证据使用', keywords: ['数据', '研究', '案例', '事实', '统计'] },
  { id: 'reasoning', label: '推理完整性', keywords: ['因为', '所以', '如果', '意味着', '导致'] },
  { id: 'tempo', label: '节奏掌控', keywords: ['继续', '追问', '回到', '节奏', '马上'] },
  { id: 'closing', label: '总结收束力', keywords: ['总结', '最后', '归根到底', '结论', '裁判'] }
] as const;

const STRATEGY_DEFINITIONS = [
  {
    id: 'framing',
    label: '框架设定',
    keywords: ['标准', '定义', '判断', '框架', '衡量', '万不万能'],
    summaries: {
      user: '你方更倾向先给出判断框架，再把论点收回到标准',
      agent: '数字人更倾向先立标准，再借标准压缩对方回答空间'
    },
    combinationHint: '当框架设定和结论回扣一起出现时，裁判记忆点最稳定'
  },
  {
    id: 'evidence',
    label: '证据补强',
    keywords: ['数据', '案例', '研究', '事实', '统计', '例子'],
    summaries: {
      user: '你方通过事实性材料补强说服力',
      agent: '数字人更频繁把案例和结论绑定成论证闭环'
    },
    combinationHint: '证据补强适合与关键因果链解释同时出现'
  },
  {
    id: 'pressure',
    label: '追问施压',
    keywords: ['为什么', '如何', '是不是', '请回答', '如果'],
    summaries: {
      user: '你方会用追问制造回答成本',
      agent: '数字人更擅长把追问回收到己方主轴'
    },
    combinationHint: '追问施压最适合放在自由辩论阶段连续使用'
  },
  {
    id: 'closing',
    label: '结论回扣',
    keywords: ['因此', '所以', '归根到底', '这说明', '总结', '结论'],
    summaries: {
      user: '你方能把局部论点回扣到总判断',
      agent: '数字人更稳定地把零散攻防收束成统一判断'
    },
    combinationHint: '结论回扣决定总结陈词的完成度'
  }
] as const;

const CLASH_LIBRARY: ClashThemeDefinition[] = [
  {
    id: 'definition',
    title: '定义权之争',
    keywords: ['定义', '标准', '万不万能', '衡量', '判断'],
    disagreement: '双方首先在“这道题该用什么标准来判”上持续拉扯',
    takeaway: '谁能先稳住判断标准，谁就更容易把后续攻防解释成自己占优',
    userTemplate: '你方不断尝试把讨论拉回自己更有利的判断标准',
    agentTemplate: '数字人持续争夺定义权，试图让你方的论证标准失效'
  },
  {
    id: 'causality',
    title: '因果链完整度',
    keywords: ['因为', '所以', '导致', '结果', '后果', '意味着'],
    disagreement: '双方都在证明自己的结论不是态度宣示，而是有完整因果链支撑',
    takeaway: '如果因果链断了，整场辩论就会从论证退化成立场对撞',
    userTemplate: '你方更强调由前提到结果的连续推导',
    agentTemplate: '数字人不断尝试拆断你的推理链，让结论显得站不住'
  },
  {
    id: 'evidence',
    title: '证据代表性',
    keywords: ['数据', '案例', '研究', '事实', '统计', '例子'],
    disagreement: '核心问题在于材料是否足够代表、更大结论是否可以外推出去',
    takeaway: '证据如果只停留在“有举例”，却没能与结论稳定绑定，优势很难被裁判记住',
    userTemplate: '你方尝试用更具体的事实材料增强可信度',
    agentTemplate: '数字人更强调证据的边界与适用范围，避免被个案带着走'
  },
  {
    id: 'value',
    title: '价值排序',
    keywords: ['更重要', '价值', '优先', '公平', '效率', '幸福', '自由'],
    disagreement: '双方在“到底该优先保什么价值”上给出了不同排序',
    takeaway: '价值排序往往决定总结陈词能否把零散论点回收到同一个大结论',
    userTemplate: '你方试图说明自己守住的是更优先的价值目标',
    agentTemplate: '数字人则把价值冲突重新排序，迫使你方防守'
  },
  {
    id: 'feasibility',
    title: '现实可行性',
    keywords: ['现实', '可行', '执行', '成本', '落地', '条件'],
    disagreement: '争点集中在论证能否从原则层面真正落到现实执行层面',
    takeaway: '现实可行性是普通观众最容易理解也最容易形成倾向的位置',
    userTemplate: '你方强调方案在现实中依然成立',
    agentTemplate: '数字人更集中地质疑执行成本与落地条件'
  },
  {
    id: 'scope',
    title: '边界条件',
    keywords: ['不是所有', '并非', '前提', '范围', '边界', '条件'],
    disagreement: '双方都在划定这道题成立的边界，看结论能覆盖到多大范围',
    takeaway: '边界一旦被对方成功缩窄，原本看似强势的结论会迅速失去普适性',
    userTemplate: '你方在尝试扩大战场，让自己的结论适用更广',
    agentTemplate: '数字人持续压缩边界，避免你方优势被外推出去'
  }
];

function delay(ms: number) {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function escapeHtml(value: string) {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function countMatches(text: string, keywords: readonly string[]) {
  return keywords.reduce((sum, keyword) => {
    const matched = text.match(new RegExp(keyword, 'gi'));
    return sum + (matched?.length ?? 0);
  }, 0);
}

function sideLabel(side: DebateSide) {
  return side === 'proposition' ? '正方' : '反方';
}

function ownerLabel(owner: TurnOwner) {
  return owner === 'user' ? '你方' : '数字人';
}

function sideOutcomeLabel(side: DebateSide | 'balanced') {
  return side === 'balanced' ? '双方拉锯' : `${sideLabel(side)}占优`;
}

function phaseLabel(phase: DebateMessage['stage']) {
  switch (phase) {
    case 'opening':
      return '开篇陈词';
    case 'freeDebate':
      return '自由辩论';
    case 'closing':
      return '总结陈词';
    default:
      return phase;
  }
}

function excerptText(content: string, maxLength = 96) {
  const normalized = content.replace(/\s+/g, ' ').trim();
  if (normalized.length <= maxLength) {
    return normalized;
  }

  return `${normalized.slice(0, maxLength - 1)}…`;
}

function phaseMessagesOf(messages: DebateMessage[], phase: DebateMessage['stage']) {
  return messages.filter((message) => message.stage === phase);
}

function inferSideFromRole(userSide: DebateSide, role: DebateMessage['role']) {
  return role === 'user' ? userSide : userSide === 'proposition' ? 'opposition' : 'proposition';
}

function weightedMessageScore(message: DebateMessage) {
  const emphasisHits = countMatches(message.content, ['为什么', '但是', '所以', '如果', '数据', '案例']);
  const phaseBoost = message.stage === 'freeDebate' ? 18 : message.stage === 'closing' ? 12 : 8;
  return clamp(message.content.length / 4 + emphasisHits * 10 + phaseBoost, 0, 220);
}

function scoreDimensionForMessages(messages: DebateMessage[], keywords: readonly string[]) {
  const fullText = messages.map((message) => message.content).join(' ');
  const hitScore = countMatches(fullText, keywords);
  const volumeScore = Math.min(messages.length * 3, 15);
  const lengthScore = Math.min(fullText.length / 28, 18);

  return clamp(Math.round(46 + hitScore * 6 + volumeScore + lengthScore), 44, 95);
}

function findRepresentativeExcerpt(
  messages: DebateMessage[],
  role: DebateMessage['role'],
  keywords: readonly string[],
  fallback: string
) {
  const candidate = [...messages]
    .filter((message) => message.role === role && message.content.trim())
    .sort((left, right) => {
      const rightScore = countMatches(right.content, keywords) * 18 + weightedMessageScore(right);
      const leftScore = countMatches(left.content, keywords) * 18 + weightedMessageScore(left);
      return rightScore - leftScore;
    })[0];

  return candidate ? excerptText(candidate.content, 74) : fallback;
}

function analyzeClashThemes(messages: DebateMessage[], userSide: DebateSide) {
  const allText = messages.map((message) => message.content).join(' ');
  const phaseTexts = {
    opening: phaseMessagesOf(messages, 'opening').map((message) => message.content).join(' '),
    freeDebate: phaseMessagesOf(messages, 'freeDebate').map((message) => message.content).join(' '),
    closing: phaseMessagesOf(messages, 'closing').map((message) => message.content).join(' ')
  };
  const userText = messages
    .filter((message) => message.role === 'user')
    .map((message) => message.content)
    .join(' ');
  const agentText = messages
    .filter((message) => message.role === 'agent')
    .map((message) => message.content)
    .join(' ');

  return CLASH_LIBRARY.map((theme) => {
    const phaseScores = {
      opening: clamp(
        Math.round(
          countMatches(phaseTexts.opening, theme.keywords) * 14 +
          phaseMessagesOf(messages, 'opening').filter(
            (message) => countMatches(message.content, theme.keywords) > 0
          ).length *
          12
        ),
        0,
        100
      ),
      freeDebate: clamp(
        Math.round(
          countMatches(phaseTexts.freeDebate, theme.keywords) * 14 +
          phaseMessagesOf(messages, 'freeDebate').filter(
            (message) => countMatches(message.content, theme.keywords) > 0
          ).length *
          12
        ),
        0,
        100
      ),
      closing: clamp(
        Math.round(
          countMatches(phaseTexts.closing, theme.keywords) * 14 +
          phaseMessagesOf(messages, 'closing').filter(
            (message) => countMatches(message.content, theme.keywords) > 0
          ).length *
          12
        ),
        0,
        100
      )
    };

    const heat = clamp(
      Math.round(
        countMatches(allText, theme.keywords) * 12 +
        messages.filter((message) => countMatches(message.content, theme.keywords) > 0).length * 18 +
        Object.values(phaseScores).filter((score) => score > 0).length * 10
      ),
      18,
      100
    );

    const userHits = countMatches(userText, theme.keywords);
    const agentHits = countMatches(agentText, theme.keywords);
    const hitGap = userHits - agentHits;
    const favoredSide =
      Math.abs(hitGap) <= 1
        ? 'balanced'
        : hitGap > 0
          ? userSide
          : userSide === 'proposition'
            ? 'opposition'
            : 'proposition';
    const phases = PHASE_ORDER.filter((phase) => phaseScores[phase] > 0);
    const hottestPhase = [...PHASE_ORDER].sort((left, right) => phaseScores[right] - phaseScores[left])[0];

    return {
      ...theme,
      heat,
      favoredSide,
      phases: phases.length ? phases : ['opening'],
      phaseScores,
      userViewpoint: findRepresentativeExcerpt(messages, 'user', theme.keywords, theme.userTemplate),
      agentViewpoint: findRepresentativeExcerpt(messages, 'agent', theme.keywords, theme.agentTemplate),
      summary: `${phaseLabel(hottestPhase)}阶段最集中地围绕“${theme.title.replace('之争', '')}”展开，双方在这一点上的来回最能决定裁判记忆点`
    } satisfies ClashThemeAnalysis;
  })
    .sort((left, right) => right.heat - left.heat)
    .slice(0, 4);
}

function buildTimeline(
  messages: DebateMessage[],
  userSide: DebateSide,
  clashThemes: ClashThemeAnalysis[]
): ReportTimelineSegment[] {
  return PHASE_ORDER.map((phase) => {
    const phaseMessages = phaseMessagesOf(messages, phase);
    const userMessages = phaseMessages.filter((message) => message.role === 'user');
    const agentMessages = phaseMessages.filter((message) => message.role === 'agent');
    const userText = userMessages.map((message) => message.content).join(' ');
    const agentText = agentMessages.map((message) => message.content).join(' ');
    const phaseText = phaseMessages.map((message) => message.content).join(' ');
    const userMomentum = clamp(
      Math.round(
        userMessages.length * 18 +
        userText.length / 26 +
        countMatches(userText, ['因为', '所以', '数据', '为什么']) * 4
      ),
      18,
      98
    );
    const agentMomentum = clamp(
      Math.round(
        agentMessages.length * 18 +
        agentText.length / 26 +
        countMatches(agentText, ['因为', '所以', '数据', '为什么']) * 4
      ),
      18,
      98
    );
    const clashMetrics: ReportTimelineClashMetric[] = clashThemes.map((theme) => ({
      clashPointId: theme.id,
      label: theme.title,
      score: theme.phaseScores[phase]
    }));
    const focusLabels = clashMetrics
      .filter((metric) => metric.score > 0)
      .sort((left, right) => right.score - left.score)
      .slice(0, 2)
      .map((metric) => metric.label);
    const gap = userMomentum - agentMomentum;
    const dominantSide =
      Math.abs(gap) <= 6
        ? 'balanced'
        : gap > 0
          ? userSide
          : userSide === 'proposition'
            ? 'opposition'
            : 'proposition';

    return {
      phase,
      label: phaseLabel(phase),
      userMomentum,
      agentMomentum,
      clashHeat: clamp(
        Math.round(
          phaseMessages.length * 18 +
          countMatches(phaseText, ['为什么', '但是', '如果', '所以', '问题', '回应']) * 5
        ),
        22,
        100
      ),
      keyShift:
        focusLabels.length > 0
          ? `${phaseLabel(phase)}阶段最核心的争点落在${focusLabels.join('、')}，谁能把这些点回收成完整判断，谁就更占优`
          : `${phaseLabel(phase)}阶段更多承担承接与收束作用，交锋点没有明显单点爆发`,
      focusLabels,
      dominantSide,
      clashMetrics
    };
  });
}

function buildStrategyMetrics(messages: DebateMessage[]): ReportStrategyMetric[] {
  return STRATEGY_DEFINITIONS.map((definition) => {
    const userText = messages
      .filter((message) => message.role === 'user')
      .map((message) => message.content)
      .join(' ');
    const agentText = messages
      .filter((message) => message.role === 'agent')
      .map((message) => message.content)
      .join(' ');
    const userCount = countMatches(userText, definition.keywords);
    const agentCount = countMatches(agentText, definition.keywords);
    const gap = userCount - agentCount;

    return {
      id: definition.id,
      label: definition.label,
      userCount,
      agentCount,
      userSummary: definition.summaries.user,
      agentSummary: definition.summaries.agent,
      combinationHint: definition.combinationHint,
      contrast:
        Math.abs(gap) <= 1
          ? '双方在这一策略上的使用频率接近，差距主要体现在使用时机'
          : gap > 0
            ? '你方更常用这一策略，说明你更主动把节奏往这里拉'
            : '数字人在这一策略上的动作更密集，说明其在这一块更成熟'
    };
  });
}

function buildStrategyCombos(messages: DebateMessage[]): ReportStrategyCombo[] {
  const comboMap = new Map<
    string,
    {
      label: string;
      userCount: number;
      agentCount: number;
    }
  >();

  messages.forEach((message) => {
    const matched = STRATEGY_DEFINITIONS.filter(
      (definition) => countMatches(message.content, definition.keywords) > 0
    )
      .map((definition) => definition.id)
      .slice(0, 3);

    if (matched.length < 2) {
      return;
    }

    for (let index = 0; index < matched.length - 1; index += 1) {
      for (let nextIndex = index + 1; nextIndex < matched.length; nextIndex += 1) {
        const first = STRATEGY_DEFINITIONS.find((definition) => definition.id === matched[index]);
        const second = STRATEGY_DEFINITIONS.find((definition) => definition.id === matched[nextIndex]);

        if (!first || !second) {
          continue;
        }

        const comboId = [first.id, second.id].sort().join('+');
        const current = comboMap.get(comboId) ?? {
          label: `${first.label} + ${second.label}`,
          userCount: 0,
          agentCount: 0
        };

        if (message.role === 'user') {
          current.userCount += 1;
        } else {
          current.agentCount += 1;
        }

        comboMap.set(comboId, current);
      }
    }
  });

  const combos = [...comboMap.entries()]
    .map(([id, value]) => ({
      id,
      label: value.label,
      userCount: value.userCount,
      agentCount: value.agentCount,
      totalCount: value.userCount + value.agentCount,
      explanation: '这类策略组合通常意味着一方不是只在表达观点，而是在同时做框架控制与回收'
    }))
    .sort((left, right) => right.totalCount - left.totalCount)
    .slice(0, 5);

  if (combos.length > 0) {
    return combos;
  }

  return [
    {
      id: 'fallback-framing-closing',
      label: '框架设定 + 结论回扣',
      userCount: 1,
      agentCount: 1,
      totalCount: 2,
      explanation: '当前样本里的策略共现不密集，因此以最常见的两类动作作为组合观察入口'
    }
  ];
}

function pickEvidence(
  messages: DebateMessage[],
  userSide: DebateSide,
  clashThemes: ClashThemeAnalysis[],
  strategies: ReportStrategyMetric[]
): ReportEvidenceSnippet[] {
  const strategyIdToLabel = new Map(strategies.map((strategy) => [strategy.id, strategy.label]));
  const selected: DebateMessage[] = [];

  PHASE_ORDER.forEach((phase) => {
    (['user', 'agent'] as const).forEach((role) => {
      const candidate = [...messages]
        .filter((message) => message.stage === phase && message.role === role && message.content.trim())
        .sort((left, right) => weightedMessageScore(right) - weightedMessageScore(left))[0];

      if (candidate && !selected.some((message) => message.id === candidate.id)) {
        selected.push(candidate);
      }
    });
  });

  const extraCandidates = [...messages]
    .filter((message) => message.content.trim() && !selected.some((picked) => picked.id === message.id))
    .sort((left, right) => weightedMessageScore(right) - weightedMessageScore(left))
    .slice(0, Math.max(0, 8 - selected.length));

  const merged = [...selected, ...extraCandidates].slice(0, 8);

  return merged.map((message) => {
    const clash = clashThemes
      .map((theme) => ({
        id: theme.id,
        title: theme.title,
        score: countMatches(message.content, theme.keywords)
      }))
      .sort((left, right) => right.score - left.score)[0];
    const strategy = STRATEGY_DEFINITIONS.map((definition) => ({
      id: definition.id,
      label: definition.label,
      score: countMatches(message.content, definition.keywords)
    })).sort((left, right) => right.score - left.score)[0];

    return {
      id: createId('evidence'),
      phase: message.stage,
      speaker: message.role,
      side: message.side ?? inferSideFromRole(userSide, message.role),
      excerpt: excerptText(message.content, 108),
      explanation:
        message.role === 'user'
          ? '这段内容代表你方在该阶段最值得复盘的输出，要么是推进了主线，要么是暴露了可被追打的位置'
          : '这段内容代表数字人在该阶段形成压迫感或收束力的关键表达，适合对照你的回应质量回看',
      clashPointId: clash?.score > 0 ? clash.id : clashThemes[0]?.id,
      strategyId: strategy?.score > 0 ? strategy.id : strategies[0]?.id,
      impactLabel:
        clash?.score > 0
          ? `${phaseLabel(message.stage)} · ${clash.title}`
          : `${phaseLabel(message.stage)} · ${strategyIdToLabel.get(strategy?.id ?? '') ?? '关键发言'}`
    };
  });
}

function buildClashPoints(
  clashThemes: ClashThemeAnalysis[],
  evidenceSnippets: ReportEvidenceSnippet[]
): ReportClashPoint[] {
  return clashThemes.slice(0, 4).map((theme) => ({
    id: theme.id,
    title: theme.title,
    disagreement: theme.disagreement,
    userViewpoint: theme.userViewpoint,
    agentViewpoint: theme.agentViewpoint,
    evidenceIds: evidenceSnippets
      .filter((item) => item.clashPointId === theme.id)
      .map((item) => item.id)
      .slice(0, 3),
    takeaway: theme.takeaway,
    heat: theme.heat,
    favoredSide: theme.favoredSide,
    phases: theme.phases,
    summary: theme.summary
  }));
}

function buildTurningPoints(
  timeline: ReportTimelineSegment[],
  evidenceSnippets: ReportEvidenceSnippet[],
  clashPoints: ReportClashPoint[]
): ReportTurningPoint[] {
  return timeline.map((segment) => {
    const evidence = evidenceSnippets.find((item) => item.phase === segment.phase);
    const primaryClash = clashPoints.find(
      (clashPoint) => clashPoint.id === segment.clashMetrics[0]?.clashPointId
    );
    const favoredSide = segment.dominantSide;

    return {
      id: createId('turning-point'),
      phase: segment.phase,
      title:
        primaryClash && segment.focusLabels.length > 0
          ? `${phaseLabel(segment.phase)}阶段围绕“${primaryClash.title.replace('之争', '')}”出现明显转折`
          : `${phaseLabel(segment.phase)}阶段完成了一次节奏切换`,
      favoredSide,
      trigger: evidence?.excerpt ?? segment.keyShift,
      impact:
        favoredSide === 'balanced'
          ? '这一阶段没有形成明确压制，更多是在为后续交锋积累材料'
          : `${sideLabel(favoredSide)}在这一阶段更成功地把局部攻防收回到自己的主轴上`,
      evidenceId: evidence?.id
    };
  });
}

function buildSummary(
  topic: string,
  userSide: DebateSide,
  userTotal: number,
  agentTotal: number,
  strategies: ReportStrategyMetric[],
  timeline: ReportTimelineSegment[],
  clashPoints: ReportClashPoint[]
) {
  const favoredSide =
    userTotal >= agentTotal ? userSide : userSide === 'proposition' ? 'opposition' : 'proposition';
  const strongestStrategy = [...strategies].sort(
    (left, right) =>
      Math.max(right.userCount, right.agentCount) - Math.max(left.userCount, left.agentCount)
  )[0];
  const hottestPhase = [...timeline].sort((left, right) => right.clashHeat - left.clashHeat)[0];
  const topClashLabels = clashPoints.slice(0, 3).map((clashPoint) => clashPoint.title.replace('之争', ''));

  return {
    favoredSide,
    overallJudgement: `围绕“${topic}”的这场模拟中，${sideLabel(favoredSide)}在整体论证完成度和节奏控制上略占上风，真正拉开差距的不是某一句漂亮话，而是谁更持续地把局部攻防回收到统一判断`,
    decisiveShift: `${hottestPhase.label}是整场最关键的转折段，真正拉开差距的是“${strongestStrategy.label}”这类动作是否连续出现，以及是否能把${topClashLabels[0] ?? '核心交锋点'}稳稳压成己方主线`,
    styleTags:
      favoredSide === userSide
        ? ['主动压强', '框架清晰', '回收及时']
        : ['回应紧密', '反打稳定', '收束完整'],
    styleNarrative:
      favoredSide === userSide
        ? '你方这一场更像主动控盘型打法，核心优点是能先定框架再收结论'
        : '数字人这一场更像防守反击型打法，核心优点是回应密度高、回收更完整',
    topClashLabels
  };
}

function buildRecommendations(
  userSide: DebateSide,
  scoreDimensions: ReportScoreDimension[],
  strategies: ReportStrategyMetric[],
  clashPoints: ReportClashPoint[]
) {
  const weakestDimensions = [...scoreDimensions]
    .sort((left, right) => left.userScore - right.userScore)
    .slice(0, 3);
  const weakestStrategy = [...strategies].sort((left, right) => left.userCount - right.userCount)[0];
  const hottestClash = clashPoints[0];

  return [
    `下次模拟时先给${sideLabel(userSide)}准备 3 条固定评判标准，让每轮发言都能主动回扣，不要只在总结阶段才补标准`,
    `优先补强“${weakestDimensions[0]?.label ?? '回应针对性'}”这一维度，避免观点表达充分但裁判无法形成记忆点`,
    `自由辩论阶段围绕“${hottestClash?.title.replace('之争', '') ?? '核心交锋点'}”集中追打一条最脆弱的前提，不要平均拆散多个小点`,
    `把“${weakestStrategy?.label ?? '结论回扣'}”做成固定动作，在每轮尾部重复一次最核心判断，减少说完就散的情况`,
    '总结陈词只回收已经出现过的关键胜负点，不再扩展新战线，让裁判记住你真正赢在哪里'
  ];
}

function createMetricBar(label: string, leftValue: number, rightValue: number) {
  const total = Math.max(leftValue + rightValue, 1);
  const leftWidth = `${(leftValue / total) * 100}%`;
  const rightWidth = `${(rightValue / total) * 100}%`;
  const safeLabel = escapeHtml(label);

  return `
    <div style="margin-top:12px;padding:12px 14px;border-radius:18px;background:#ffffff;border:1px solid #d9e4f2">
      <div style="display:flex;justify-content:space-between;gap:12px;font-size:13px;color:#20344a">
        <strong>${safeLabel}</strong>
        <span>你方 ${leftValue} · 数字人 ${rightValue}</span>
      </div>
      <div style="display:grid;gap:8px;margin-top:10px">
        <div style="position:relative;height:10px;border-radius:999px;background:#eaf1f8;overflow:hidden">
          <span style="position:absolute;inset:0 auto 0 0;width:${leftWidth};background:linear-gradient(90deg,#ff885f,#ffb091)"></span>
        </div>
        <div style="position:relative;height:10px;border-radius:999px;background:#eaf1f8;overflow:hidden">
          <span style="position:absolute;inset:0 auto 0 0;width:${rightWidth};background:linear-gradient(90deg,#66b2ff,#94c8ff)"></span>
        </div>
      </div>
    </div>
  `;
}

function createPrintHeatCell(label: string, score: number) {
  const backgroundAlpha = clamp(0.14 + score / 130, 0.14, 0.88).toFixed(2);

  return `
    <div style="min-height:84px;display:grid;place-items:center;gap:8px;padding:12px;border-radius:14px;border:1px solid rgba(216,228,242,0.96);background:rgba(255,143,96,${backgroundAlpha});color:#173049">
      <span style="font-size:12px;color:#4f6782">${escapeHtml(label)}</span>
      <strong style="font-size:18px;line-height:1">${score}</strong>
    </div>
  `;
}

function createRadarSvgMarkup(report: DebateReport) {
  const chart = createRadarChartModel(report.scoreDimensions);

  return `
    <svg viewBox="0 0 ${chart.width} ${chart.height}" role="img" aria-label="六维能力雷达图">
      ${chart.rings
      .map(
        (ring) => `
            <polygon points="${ring.points}" fill="none" stroke="rgba(217,228,242,0.96)" stroke-width="1" stroke-dasharray="4 5"></polygon>
          `
      )
      .join('')}
      ${chart.axes
      .map(
        (axis) => `
            <line x1="${chart.centerX}" y1="${chart.centerY}" x2="${axis.x}" y2="${axis.y}" stroke="rgba(183,198,217,0.88)" stroke-width="1"></line>
          `
      )
      .join('')}
      <polygon points="${chart.agentPolygon}" fill="rgba(102,178,255,0.18)" stroke="rgba(102,178,255,0.96)" stroke-width="2.2"></polygon>
      <polygon points="${chart.userPolygon}" fill="rgba(255,136,95,0.18)" stroke="rgba(255,136,95,0.96)" stroke-width="2.2"></polygon>
      ${chart.agentPoints
      .map(
        (point) => `
            <circle cx="${point.x}" cy="${point.y}" r="4" fill="#66b2ff"></circle>
          `
      )
      .join('')}
      ${chart.userPoints
      .map(
        (point) => `
            <circle cx="${point.x}" cy="${point.y}" r="4" fill="#ff885f"></circle>
          `
      )
      .join('')}
      ${chart.axes
      .map(
        (axis) => `
            <text x="${axis.labelX}" y="${axis.labelY}" fill="#20344a" font-size="12" text-anchor="${axis.textAnchor}">${escapeHtml(axis.label)}</text>
          `
      )
      .join('')}
    </svg>
  `;
}

function createMomentumSvgMarkup(report: DebateReport) {
  const chart = createMomentumChartModel(report.timeline);

  return `
    <svg viewBox="0 0 ${chart.width} ${chart.height}" role="img" aria-label="阶段节奏曲线图">
      ${chart.yTicks
      .map(
        (tick) => `
            <line x1="${chart.chartLeft}" y1="${tick.y}" x2="${chart.chartRight}" y2="${tick.y}" stroke="rgba(217,228,242,0.96)" stroke-width="1"></line>
            <text x="${chart.chartLeft - 10}" y="${tick.y + 4}" fill="#617993" font-size="12" text-anchor="end">${tick.value}</text>
          `
      )
      .join('')}
      ${chart.points
      .map(
        (point) => `
            <rect x="${point.barX}" y="${point.barY}" width="${point.barWidth}" height="${point.barHeight}" rx="18" fill="rgba(255,176,121,0.26)" stroke="rgba(255,214,190,0.45)"></rect>
            <text x="${point.x}" y="${Math.max(point.barY - 8, chart.chartTop + 10)}" fill="#617993" font-size="12" text-anchor="middle">热度 ${point.heatValue}</text>
          `
      )
      .join('')}
      <path d="${chart.agentPath}" fill="none" stroke="#66b2ff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"></path>
      <path d="${chart.userPath}" fill="none" stroke="#ff885f" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"></path>
      ${chart.points
      .map(
        (point) => `
            <circle cx="${point.x}" cy="${point.userY}" r="4.5" fill="#ff885f"></circle>
            <circle cx="${point.x}" cy="${point.agentY}" r="4.5" fill="#66b2ff"></circle>
            <text x="${point.x}" y="${chart.height - 16}" fill="#20344a" font-size="12" text-anchor="middle">${escapeHtml(point.label)}</text>
          `
      )
      .join('')}
    </svg>
  `;
}

function createPdfCaptureRoot(report: DebateReport) {
  const wrapper = document.createElement('div');
  wrapper.style.position = 'fixed';
  wrapper.style.left = '-20000px';
  wrapper.style.top = '0';
  wrapper.style.zIndex = '-1';
  wrapper.style.pointerEvents = 'none';
  wrapper.style.width = '794px';
  wrapper.style.padding = '22px';
  wrapper.style.background = '#eef3f8';
  wrapper.style.color = '#122033';
  wrapper.style.fontFamily = '"Noto Sans SC", "Microsoft YaHei", sans-serif';
  wrapper.style.boxSizing = 'border-box';

  const dimensionBlocks = report.scoreDimensions
    .map((dimension) => createMetricBar(dimension.label, dimension.userScore, dimension.agentScore))
    .join('');
  const userStrongestDimension = [...report.scoreDimensions].sort(
    (left, right) => right.userScore - left.userScore
  )[0];
  const agentStrongestDimension = [...report.scoreDimensions].sort(
    (left, right) => right.agentScore - left.agentScore
  )[0];
  const closestDimension = [...report.scoreDimensions].sort(
    (left, right) =>
      Math.abs(left.userScore - left.agentScore) - Math.abs(right.userScore - right.agentScore)
  )[0];
  const phaseBlocks = report.timeline
    .map((segment) => {
      const focusText =
        segment.focusLabels.length > 0
          ? segment.focusLabels.map((label) => escapeHtml(label)).join('、')
          : '本阶段没有单点爆发';

      return `
        <div class="phase-card">
          <div class="row-between">
            <div>
              <div class="eyebrow">${escapeHtml(segment.label)}</div>
              <div class="phase-title">${sideOutcomeLabel(segment.dominantSide)}</div>
            </div>
            <span class="tag">热度 ${segment.clashHeat}</span>
          </div>
          <div class="subtle">主要交锋 ${focusText}</div>
          <div class="paragraph">${escapeHtml(segment.keyShift)}</div>
        </div>
      `;
    })
    .join('');
  const hottestSegment = [...report.timeline].sort((left, right) => right.clashHeat - left.clashHeat)[0];
  const widestGapSegment = [...report.timeline].sort(
    (left, right) =>
      Math.abs(right.userMomentum - right.agentMomentum) -
      Math.abs(left.userMomentum - left.agentMomentum)
  )[0];
  const heatMatrixRows = report.clashPoints
    .map((clashPoint) => {
      const cells = report.timeline
        .map((segment) => {
          const score =
            segment.clashMetrics.find((metric) => metric.clashPointId === clashPoint.id)?.score ?? 0;

          return createPrintHeatCell(phaseLabel(segment.phase), score);
        })
        .join('');

      return `
        <div class="heat-row-card">
          <div class="heat-label-cell">
            <div class="heat-label-title">${escapeHtml(clashPoint.title)}</div>
            <div class="small-paragraph">${escapeHtml(clashPoint.summary)}</div>
          </div>
          <div class="heat-metric-grid">${cells}</div>
        </div>
      `;
    })
    .join('');
  const clashBlocks = report.clashPoints
    .map(
      (clashPoint) => `
        <div class="card-block">
          <div class="row-between">
            <h3>${escapeHtml(clashPoint.title)}</h3>
            <span class="tag">${sideOutcomeLabel(clashPoint.favoredSide)} · 热度 ${clashPoint.heat}</span>
          </div>
          <p class="paragraph">${escapeHtml(clashPoint.summary)}</p>
          <p class="paragraph"><strong>你方立场：</strong>${escapeHtml(clashPoint.userViewpoint)}</p>
          <p class="paragraph"><strong>数字人立场：</strong>${escapeHtml(clashPoint.agentViewpoint)}</p>
          <p class="paragraph"><strong>回看建议：</strong>${escapeHtml(clashPoint.takeaway)}</p>
        </div>
      `
    )
    .join('');
  const turningPointBlocks = report.turningPoints
    .map(
      (turningPoint) => `
        <div class="card-block">
          <div class="row-between">
            <div>
              <div class="eyebrow">${escapeHtml(phaseLabel(turningPoint.phase))}</div>
              <h3>${escapeHtml(turningPoint.title)}</h3>
            </div>
            <span class="tag">${sideOutcomeLabel(turningPoint.favoredSide)}</span>
          </div>
          <p class="paragraph">${escapeHtml(turningPoint.trigger)}</p>
          <p class="small-paragraph">${escapeHtml(turningPoint.impact)}</p>
        </div>
      `
    )
    .join('');
  const strategyBlocks = report.strategies
    .map((strategy) => createMetricBar(strategy.label, strategy.userCount, strategy.agentCount))
    .join('');
  const comboBlocks = report.strategyCombos
    .map(
      (combo) => `
        <div class="combo-card">
          <div class="row-between">
            <strong>${escapeHtml(combo.label)}</strong>
            <span>${combo.totalCount} 次</span>
          </div>
          <div class="small-paragraph">${escapeHtml(combo.explanation)}</div>
        </div>
      `
    )
    .join('');
  const evidenceBlocks = report.evidenceSnippets
    .map(
      (item) => `
        <div class="card-block evidence-card">
          <div class="eyebrow">${escapeHtml(item.impactLabel)}</div>
          <div class="small-paragraph">${phaseLabel(item.phase)} · ${ownerLabel(item.speaker)} · ${sideLabel(item.side)}</div>
          <p class="paragraph">“${escapeHtml(item.excerpt)}”</p>
          <p class="small-paragraph">${escapeHtml(item.explanation)}</p>
        </div>
      `
    )
    .join('');
  const recommendationRows = report.recommendations
    .map(
      (recommendation, index) => `
        <li>${index + 1}. ${escapeHtml(recommendation)}</li>
      `
    )
    .join('');
  const summaryTagBlocks = report.summary.styleTags
    .map(
      (tag) => `
        <span class="tag">${escapeHtml(tag)}</span>
      `
    )
    .join('');
  const topClashText = report.summary.topClashLabels.map((label) => escapeHtml(label)).join('、');
  wrapper.innerHTML = `
    <style>
      * { box-sizing: border-box; }
      .pdf-root { display: grid; gap: 16px; }
      .pdf-block { break-inside: avoid; }
      .hero {
        padding: 24px 26px;
        border-radius: 24px;
        background: linear-gradient(135deg, #15273d, #214667);
        color: #f4f8fc;
      }
      .hero-title { margin: 10px 0 8px; font-size: 30px; line-height: 1.12; }
      .hero-copy { margin: 0; color: rgba(244,248,252,0.88); line-height: 1.82; }
      .summary-grid,
      .chart-grid,
      .note-grid,
      .combo-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
      }
      .chart-grid { align-items: start; }
      .summary-card,
      .section,
      .chart-card,
      .card-block,
      .phase-card,
      .combo-card,
      .note-card,
      .heat-row-card {
        padding: 16px 18px;
        border-radius: 18px;
        background: #ffffff;
        border: 1px solid #d9e4f2;
      }
      .section {
        display: grid;
        gap: 14px;
        padding: 18px 20px;
        border-radius: 22px;
      }
      .section-head { display: grid; gap: 6px; }
      .eyebrow {
        color: #617993;
        font-size: 12px;
        letter-spacing: 0.04em;
      }
      .section-title,
      .phase-title,
      h3 {
        margin: 0;
        color: #13253c;
      }
      .section-title { font-size: 20px; }
      .subtle,
      .small-paragraph,
      .summary-card p,
      li,
      .note-card p {
        color: #4f6782;
        line-height: 1.75;
      }
      .summary-card strong,
      .note-card strong { color: #173049; }
      .paragraph { margin: 0; line-height: 1.82; color: #20344a; }
      .row-between {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 12px;
      }
      .tag-list,
      .legend {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
      }
      .tag {
        display: inline-flex;
        align-items: center;
        min-height: 28px;
        padding: 0 10px;
        border-radius: 999px;
        background: #edf3fb;
        color: #4f6782;
        font-size: 12px;
      }
      .legend-item {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        color: #4f6782;
        font-size: 12px;
      }
      .legend-dot {
        width: 12px;
        height: 12px;
        border-radius: 999px;
      }
      .legend-dot-user { background: #ff885f; }
      .legend-dot-agent { background: #66b2ff; }
      .legend-dot-heat { background: rgba(255,176,121,0.72); }
      .chart-notes-stack,
      .phase-grid,
      .heat-table,
      .evidence-grid { display: grid; gap: 12px; }
      .note-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .note-card { background: #f6f9fd; }
      .note-card strong { display: block; margin: 6px 0; font-size: 16px; }
      .heat-row-card { display: grid; gap: 12px; }
      .heat-label-cell { display: grid; gap: 6px; }
      .heat-label-title { font-size: 14px; font-weight: 700; color: #13253c; }
      .heat-metric-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
      .combo-card { background: #f1f6fc; }
      .metric-block { margin-top: 12px; }
      .metric-block:first-child { margin-top: 0; }
      ol { margin: 0; padding-left: 18px; display: grid; gap: 8px; }
      svg { width: 100%; height: auto; display: block; }
    </style>

    <div class="pdf-root">
      <section data-pdf-block class="pdf-block hero">
        <div class="eyebrow" style="color: rgba(244,248,252,0.72);">赛后分析报告</div>
        <h1 class="hero-title">${escapeHtml(report.topic)}</h1>
        <p class="hero-copy">${escapeHtml(report.summary.overallJudgement)}</p>
        <div class="tag-list" style="margin-top: 14px;">
          <span class="tag">用户持方 ${sideLabel(report.userSide)}</span>
          <span class="tag">关键交锋 ${topClashText}</span>
          <span class="tag">生成时间 ${escapeHtml(report.generatedAt)}</span>
        </div>
      </section>

      <section data-pdf-block class="pdf-block">
        <div class="summary-grid">
          <article class="summary-card">
            <div class="eyebrow">整体概览</div>
            <strong>${sideOutcomeLabel(report.summary.favoredSide)}</strong>
            <p>${escapeHtml(report.summary.styleNarrative)}</p>
          </article>
          <article class="summary-card">
            <div class="eyebrow">关键转折</div>
            <strong>${escapeHtml(report.turningPoints[0]?.title ?? '关键转折待补充')}</strong>
            <p>${escapeHtml(report.summary.decisiveShift)}</p>
          </article>
          <article class="summary-card">
            <div class="eyebrow">交锋焦点</div>
            <strong>本场最关键的三个点</strong>
            <p>${topClashText}</p>
          </article>
          <article class="summary-card">
            <div class="eyebrow">风格画像</div>
            <strong>策略标签</strong>
            <div class="tag-list" style="margin-top: 10px;">${summaryTagBlocks}</div>
          </article>
        </div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">能力对比</div>
          <div class="section-title">六维能力雷达与分项解读</div>
        </div>
        <div class="chart-grid">
          <article class="chart-card">
            <div class="eyebrow">六维能力雷达图</div>
            ${createRadarSvgMarkup(report)}
            <div class="legend">
              <span class="legend-item"><i class="legend-dot legend-dot-user"></i>你方轮廓</span>
              <span class="legend-item"><i class="legend-dot legend-dot-agent"></i>数字人轮廓</span>
            </div>
          </article>
          <article class="chart-card">
            <div class="eyebrow">读图重点</div>
            <div class="chart-notes-stack">
              <article class="note-card">
                <span class="eyebrow">你方最强维度</span>
                <strong>${escapeHtml(userStrongestDimension?.label ?? '待补充')}</strong>
                <p>${escapeHtml(userStrongestDimension?.insight ?? '当前样本还不足以形成稳定判断。')}</p>
              </article>
              <article class="note-card">
                <span class="eyebrow">数字人最强维度</span>
                <strong>${escapeHtml(agentStrongestDimension?.label ?? '待补充')}</strong>
                <p>${escapeHtml(agentStrongestDimension?.insight ?? '当前样本还不足以形成稳定判断。')}</p>
              </article>
              <article class="note-card">
                <span class="eyebrow">最胶着维度</span>
                <strong>${escapeHtml(closestDimension?.label ?? '待补充')}</strong>
                <p>${escapeHtml(
    closestDimension
      ? `你方 ${closestDimension.userScore} 分，数字人 ${closestDimension.agentScore} 分，说明这一维度最接近真实拉锯。`
      : '当前样本还不足以形成稳定判断。'
  )}</p>
              </article>
            </div>
          </article>
        </div>
        <div>${dimensionBlocks}</div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">过程演化</div>
          <div class="section-title">阶段节奏曲线与热度矩阵</div>
        </div>
        <article class="chart-card">
          <div class="eyebrow">阶段节奏曲线</div>
          ${createMomentumSvgMarkup(report)}
          <div class="legend">
            <span class="legend-item"><i class="legend-dot legend-dot-heat"></i>交锋热度</span>
            <span class="legend-item"><i class="legend-dot legend-dot-user"></i>你方节奏</span>
            <span class="legend-item"><i class="legend-dot legend-dot-agent"></i>数字人节奏</span>
          </div>
        </article>
        <div class="note-grid">
          <article class="note-card">
            <span class="eyebrow">最热阶段</span>
            <strong>${escapeHtml(hottestSegment?.label ?? '待补充')}</strong>
            <p>${escapeHtml(
    hottestSegment
      ? `${hottestSegment.clashHeat} 点热度，对应的焦点主要落在 ${hottestSegment.focusLabels.join('、') || '节奏切换'
      }。`
      : '当前样本还不足以形成稳定判断。'
  )}</p>
          </article>
          <article class="note-card">
            <span class="eyebrow">控场差距最大</span>
            <strong>${escapeHtml(widestGapSegment?.label ?? '待补充')}</strong>
            <p>${escapeHtml(
    widestGapSegment
      ? `${sideOutcomeLabel(widestGapSegment.dominantSide)}，说明这一段最能看出谁在主动组织攻防。`
      : '当前样本还不足以形成稳定判断。'
  )}</p>
          </article>
          <article class="note-card">
            <span class="eyebrow">过程提示</span>
            <strong>先看曲线，再看矩阵</strong>
            <p>先用曲线判断节奏变化，再用热度矩阵定位到底是哪一个交锋点把局势推高。</p>
          </article>
        </div>
        <div class="phase-grid">${phaseBlocks}</div>
        <div class="heat-table">${heatMatrixRows}</div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">核心交锋</div>
          <div class="section-title">核心交锋点</div>
        </div>
        <div class="phase-grid">${clashBlocks}</div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">转折复盘</div>
          <div class="section-title">关键转折点</div>
        </div>
        <div class="phase-grid">${turningPointBlocks}</div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">策略使用</div>
          <div class="section-title">策略对比与组合</div>
        </div>
        <div>${strategyBlocks}</div>
        <div class="combo-grid">${comboBlocks}</div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">关键证据</div>
          <div class="section-title">关键回合证据</div>
        </div>
        <div class="evidence-grid">${evidenceBlocks}</div>
      </section>

      <section data-pdf-block class="pdf-block section">
        <div class="section-head">
          <div class="eyebrow">训练建议</div>
          <div class="section-title">下一轮训练建议</div>
        </div>
        <ol>${recommendationRows}</ol>
      </section>
    </div>
  `;

  return wrapper;
}

async function waitForNextPaint() {
  await new Promise<void>((resolve) => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        resolve();
      });
    });
  });
}

function triggerPdfDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');

  link.href = url;
  link.download = filename;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  link.remove();

  window.setTimeout(() => {
    URL.revokeObjectURL(url);
  }, 1000);
}

async function exportDebateReportPdf(report: DebateReport) {
  const wrapper = createPdfCaptureRoot(report);
  document.body.appendChild(wrapper);

  try {
    if ('fonts' in document) {
      await document.fonts.ready;
    }

    await waitForNextPaint();

    const blocks = [...wrapper.querySelectorAll<HTMLElement>('[data-pdf-block]')];

    if (blocks.length === 0) {
      throw new Error('报告内容为空，无法导出 PDF');
    }

    const pdf = new jsPDF({
      orientation: 'portrait',
      unit: 'pt',
      format: 'a4',
      compress: true
    });
    const pageWidth = pdf.internal.pageSize.getWidth();
    const pageHeight = pdf.internal.pageSize.getHeight();
    const margin = 24;
    const contentWidth = pageWidth - margin * 2;
    const contentHeight = pageHeight - margin * 2;
    let cursorY = margin;

    for (let index = 0; index < blocks.length; index += 1) {
      const block = blocks[index];
      const canvas = await html2canvas(block, {
        backgroundColor: '#eef3f8',
        scale: Math.min(window.devicePixelRatio || 1, 2),
        useCORS: true,
        logging: false,
        width: block.scrollWidth,
        height: block.scrollHeight,
        windowWidth: block.scrollWidth,
        windowHeight: block.scrollHeight
      });

      let renderWidth = contentWidth;
      let renderHeight = (canvas.height * renderWidth) / canvas.width;

      if (renderHeight > contentHeight) {
        const shrinkRatio = contentHeight / renderHeight;
        renderHeight = contentHeight;
        renderWidth *= shrinkRatio;
      }

      if (index > 0 && cursorY + renderHeight > pageHeight - margin) {
        pdf.addPage();
        cursorY = margin;
      }

      const imageData = canvas.toDataURL('image/png');
      const offsetX = (pageWidth - renderWidth) / 2;

      pdf.addImage(imageData, 'PNG', offsetX, cursorY, renderWidth, renderHeight, undefined, 'FAST');
      cursorY += renderHeight + 12;
    }

    triggerPdfDownload(pdf.output('blob'), `${report.pdf.filename}.pdf`);
  } finally {
    document.body.removeChild(wrapper);
  }
}

function buildDebateReport(input: DebateReportRequest, reportId: string): DebateReport {
  const { topic, userSide, messages } = input;
  const generatedAt = new Date().toISOString();
  const userMessages = messages.filter((message) => message.role === 'user');
  const agentMessages = messages.filter((message) => message.role === 'agent');
  const clashThemes = analyzeClashThemes(messages, userSide);
  const timeline = buildTimeline(messages, userSide, clashThemes);

  const scoreDimensions: ReportScoreDimension[] = SCORE_DIMENSIONS.map((dimension) => {
    const userScore = scoreDimensionForMessages(userMessages, dimension.keywords);
    const agentScore = scoreDimensionForMessages(agentMessages, dimension.keywords);

    return {
      id: dimension.id,
      label: dimension.label,
      userScore,
      agentScore,
      insight:
        userScore >= agentScore
          ? `你方在“${dimension.label}”上更主动，说明这一维度可以继续放大`
          : `数字人在“${dimension.label}”上更稳定，说明这一维度还需要更明确的练习动作`
    };
  });

  const strategies = buildStrategyMetrics(messages);
  const strategyCombos = buildStrategyCombos(messages);
  const evidenceSnippets = pickEvidence(messages, userSide, clashThemes, strategies);
  const clashPoints = buildClashPoints(clashThemes, evidenceSnippets);
  const turningPoints = buildTurningPoints(timeline, evidenceSnippets, clashPoints);
  const userTotal = scoreDimensions.reduce((sum, dimension) => sum + dimension.userScore, 0);
  const agentTotal = scoreDimensions.reduce((sum, dimension) => sum + dimension.agentScore, 0);

  return {
    reportId,
    status: 'ready',
    topic,
    userSide,
    generatedAt,
    summary: buildSummary(topic, userSide, userTotal, agentTotal, strategies, timeline, clashPoints),
    scoreDimensions,
    timeline,
    clashPoints,
    strategies,
    strategyCombos,
    evidenceSnippets,
    turningPoints,
    recommendations: buildRecommendations(userSide, scoreDimensions, strategies, clashPoints),
    pdf: {
      filename: `${topic || 'debate-report'}`.replace(/[\\/:*?"<>|]/g, '-'),
      generatedAt,
      ready: true
    }
  };
}

export async function generateDebateReport(
  input: DebateReportRequest
): Promise<DebateReportJobResponse> {
  const reportId = createId('report');

  reportJobs.set(reportId, {
    reportId,
    status: 'generating',
    report: null,
    error: ''
  });

  window.setTimeout(() => {
    try {
      const report = buildDebateReport(input, reportId);

      reportJobs.set(reportId, {
        reportId,
        status: 'ready',
        report,
        error: ''
      });
    } catch (error) {
      reportJobs.set(reportId, {
        reportId,
        status: 'failed',
        report: null,
        error: error instanceof Error ? error.message : '分析报告生成失败'
      });
    }
  }, 680);

  await delay(220);

  return {
    ok: true,
    reportId,
    status: 'generating'
  };
}

export async function pollDebateReport(reportId: string): Promise<DebateReportJobResponse> {
  const maxAttempts = 24;
  const intervalMs = 220;

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const job = reportJobs.get(reportId);

    if (!job) {
      return {
        ok: false,
        reportId,
        status: 'failed',
        error: '找不到对应的分析报告任务'
      };
    }

    if (job.status === 'ready' && job.report) {
      return {
        ok: true,
        reportId,
        status: 'ready',
        report: job.report
      };
    }

    if (job.status === 'failed') {
      return {
        ok: false,
        reportId,
        status: 'failed',
        error: job.error || '分析报告生成失败'
      };
    }

    await delay(intervalMs);
  }

  reportJobs.set(reportId, {
    reportId,
    status: 'failed',
    report: null,
    error: '分析报告生成超时'
  });

  return {
    ok: false,
    reportId,
    status: 'failed',
    error: '分析报告生成超时'
  };
}

export async function downloadDebateReportPdf(reportId: string) {
  const job = reportJobs.get(reportId);

  if (!job || job.status !== 'ready' || !job.report) {
    throw new Error('当前分析报告尚未准备好，暂时无法导出 PDF');
  }

  await exportDebateReportPdf(job.report);
}
