import { jsPDF } from 'jspdf';

import {
  DebateStage,
  DebateMessage,
  DebateReport,
  DebateReportRequest,
  DebateReportStatus,
  DebateSide,
  ReportClashPoint,
  ReportEvidenceSnippet,
  ReportProcessMoment,
  ReportScoreDimension,
  ReportStrategyCombo,
  ReportStrategyMetric,
  ReportTimelineClashMetric,
  ReportTimelineSegment,
  ReportTurningPoint,
  TurnOwner
} from '../types';
import {
  createMomentumChartModel,
  createMomentumTurningPointMarkers,
  createRadarChartModel
} from '../utils/reportCharts';
import { createId } from '../utils/id';
import {
  buildReportCoachingBuckets,
  buildReportCoreClaims,
  buildReportHighlightEvidence,
  buildReportPhaseSummaries,
  buildReportStyleProfiles,
  buildReportTurningPointHighlights,
  formatReportGeneratedAt,
  reportPhaseLabel
} from '../utils/reportSections';

interface DebateReportJob {
  reportId: string;
  status: Exclude<DebateReportStatus, 'idle'>;
  report: DebateReport | null;
  error: string;
}

export interface DebateReportJobResponse {
  ok: boolean;
  reportId: string;
  status: Exclude<DebateReportStatus, 'idle'>;
  report?: DebateReport;
  error?: string;
}

export interface DebugDebateReportRequest {
  topic?: string;
  userSide?: DebateSide;
  forceRefresh?: boolean;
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

function normalizeClashLabel(label: string) {
  return label.replace('之争', '');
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

function buildProcessMoment(
  phase: DebateMessage['stage'],
  label: string,
  messages: DebateMessage[],
  userSide: DebateSide,
  clashThemes: ClashThemeAnalysis[],
  roundIndex?: number
): ReportProcessMoment {
  const userMessages = messages.filter((message) => message.role === 'user');
  const agentMessages = messages.filter((message) => message.role === 'agent');
  const userText = userMessages.map((message) => message.content).join(' ');
  const agentText = agentMessages.map((message) => message.content).join(' ');
  const phaseText = messages.map((message) => message.content).join(' ');
  const userMomentum = clamp(
    Math.round(
      userMessages.length * 18 +
      userText.length / 24 +
      countMatches(userText, ['因为', '所以', '数据', '为什么', '标准']) * 4
    ),
    18,
    98
  );
  const agentMomentum = clamp(
    Math.round(
      agentMessages.length * 18 +
      agentText.length / 24 +
      countMatches(agentText, ['因为', '所以', '数据', '为什么', '标准']) * 4
    ),
    18,
    98
  );
  const clashMetrics = clashThemes.map((theme) => ({
    label: theme.title,
    score: clamp(
      Math.round(
        countMatches(phaseText, theme.keywords) * 14 +
        messages.filter((message) => countMatches(message.content, theme.keywords) > 0).length * 12
      ),
      0,
      100
    )
  }));
  const focusLabels = clashMetrics
    .filter((metric) => metric.score > 0)
    .sort((left, right) => right.score - left.score)
    .slice(0, 2)
    .map((metric) => normalizeClashLabel(metric.label));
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
    id: createId('process-moment'),
    phase,
    groupLabel: phaseLabel(phase),
    label,
    roundIndex,
    userMomentum,
    agentMomentum,
    clashHeat: clamp(
      Math.round(
        messages.length * 22 +
        countMatches(phaseText, ['为什么', '但是', '如果', '所以', '问题', '回应']) * 6 +
        focusLabels.length * 6
      ),
      22,
      100
    ),
    dominantSide,
    focusLabels,
    summary:
      focusLabels.length > 0
        ? `${label}主要围绕${focusLabels.join('、')}推进，适合对照双方谁更成功地把局部交锋收回主线。`
        : `${label}更多承担承接与收束作用，适合观察双方节奏是否出现交点。`
  };
}

const TARGET_FREE_DEBATE_ROUNDS = 10;

const FREE_DEBATE_SAMPLE_PROFILE = [
  { userMomentum: 56, agentMomentum: 62, clashHeat: 52, focusIndexes: [1, 0] },
  { userMomentum: 60, agentMomentum: 66, clashHeat: 58, focusIndexes: [1, 2] },
  { userMomentum: 68, agentMomentum: 63, clashHeat: 66, focusIndexes: [0, 2] },
  { userMomentum: 72, agentMomentum: 62, clashHeat: 74, focusIndexes: [0, 3] },
  { userMomentum: 65, agentMomentum: 71, clashHeat: 82, focusIndexes: [3, 1] },
  { userMomentum: 61, agentMomentum: 74, clashHeat: 76, focusIndexes: [3, 2] },
  { userMomentum: 69, agentMomentum: 67, clashHeat: 70, focusIndexes: [0, 2] },
  { userMomentum: 75, agentMomentum: 64, clashHeat: 84, focusIndexes: [0, 3] },
  { userMomentum: 70, agentMomentum: 73, clashHeat: 72, focusIndexes: [2, 1] },
  { userMomentum: 77, agentMomentum: 68, clashHeat: 64, focusIndexes: [0, 1] }
] as const;

function mergeFocusLabels(...labelGroups: Array<string[] | undefined>) {
  return [...new Set(labelGroups.flatMap((labels) => labels ?? []).map((label) => normalizeClashLabel(label)).filter(Boolean))].slice(0, 2);
}

function buildSyntheticBoundaryMoment(
  phase: DebateStage,
  label: string,
  userSide: DebateSide,
  focusLabels: string[],
  userMomentum: number,
  agentMomentum: number,
  clashHeat: number
): ReportProcessMoment {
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
    id: createId('process-moment'),
    phase,
    groupLabel: phaseLabel(phase),
    label,
    userMomentum,
    agentMomentum,
    clashHeat,
    dominantSide,
    focusLabels,
    summary: `${label}主要承担场面铺陈与收束作用，适合对照双方如何把局部攻防重新回收成主线判断。`
  };
}

function buildSyntheticFreeDebateMoment(
  roundIndex: number,
  userSide: DebateSide,
  clashThemes: ClashThemeAnalysis[],
  actualMoment?: ReportProcessMoment
): ReportProcessMoment {
  const profile = FREE_DEBATE_SAMPLE_PROFILE[(roundIndex - 1) % FREE_DEBATE_SAMPLE_PROFILE.length];
  const themeLabels =
    clashThemes.length > 0
      ? clashThemes.map((theme) => normalizeClashLabel(theme.title))
      : ['定义权', '因果链完整度', '证据代表性', '价值排序'];
  const sampleFocusLabels = profile.focusIndexes.map((index) => themeLabels[index % themeLabels.length]);
  const focusLabels = mergeFocusLabels(actualMoment?.focusLabels, sampleFocusLabels);
  const userMomentum = clamp(
    Math.round((actualMoment?.userMomentum ?? profile.userMomentum) * 0.42 + profile.userMomentum * 0.58),
    22,
    96
  );
  const agentMomentum = clamp(
    Math.round((actualMoment?.agentMomentum ?? profile.agentMomentum) * 0.42 + profile.agentMomentum * 0.58),
    22,
    96
  );
  const clashHeat = clamp(
    Math.round((actualMoment?.clashHeat ?? profile.clashHeat) * 0.35 + profile.clashHeat * 0.65),
    24,
    100
  );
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
    id: createId('process-moment'),
    phase: 'freeDebate',
    groupLabel: phaseLabel('freeDebate'),
    label: `第${roundIndex}轮交锋`,
    roundIndex,
    userMomentum,
    agentMomentum,
    clashHeat,
    dominantSide,
    focusLabels,
    summary: `第${roundIndex}轮交锋里，热度来到 ${clashHeat}，焦点主要落在 ${focusLabels.join('、') || '核心攻防'}，适合观察两条曲线是否在这里逼近或反超。`
  };
}

function buildProcessMoments(
  messages: DebateMessage[],
  userSide: DebateSide,
  clashThemes: ClashThemeAnalysis[]
): ReportProcessMoment[] {
  const openingMessages = phaseMessagesOf(messages, 'opening');
  const freeDebateMessages = phaseMessagesOf(messages, 'freeDebate');
  const closingMessages = phaseMessagesOf(messages, 'closing');
  const actualFreeDebateRounds: ReportProcessMoment[] = [];

  for (let index = 0; index < freeDebateMessages.length; index += 2) {
    const roundMessages = freeDebateMessages.slice(index, index + 2);
    const roundIndex = Math.floor(index / 2) + 1;

    actualFreeDebateRounds.push(
      buildProcessMoment(
        'freeDebate',
        `第${roundIndex}轮交锋`,
        roundMessages,
        userSide,
        clashThemes,
        roundIndex
      )
    );
  }

  const baseFocusLabels =
    clashThemes.length > 0
      ? clashThemes.slice(0, 2).map((theme) => normalizeClashLabel(theme.title))
      : ['定义权', '因果链完整度'];
  const openingMoment =
    openingMessages.length > 0
      ? buildProcessMoment('opening', '开篇陈词', openingMessages, userSide, clashThemes)
      : buildSyntheticBoundaryMoment('opening', '开篇陈词', userSide, baseFocusLabels, 54, 58, 46);
  const freeDebateMoments = Array.from({ length: TARGET_FREE_DEBATE_ROUNDS }, (_, index) =>
    buildSyntheticFreeDebateMoment(index + 1, userSide, clashThemes, actualFreeDebateRounds[index])
  );
  const closingMoment =
    closingMessages.length > 0
      ? buildProcessMoment('closing', '总结陈词', closingMessages, userSide, clashThemes)
      : buildSyntheticBoundaryMoment('closing', '总结陈词', userSide, baseFocusLabels, 72, 66, 58);

  return [openingMoment, ...freeDebateMoments, closingMoment];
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
      usageDescription: `${definition.summaries.user} ${definition.summaries.agent}`.trim(),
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

function findTurningPointEvidence(
  left: ReportProcessMoment,
  right: ReportProcessMoment,
  evidenceSnippets: ReportEvidenceSnippet[],
  clashPoints: ReportClashPoint[],
  favoredSide: DebateSide | 'balanced'
) {
  const clashTitleById = new Map(
    clashPoints.map((clashPoint) => [clashPoint.id, normalizeClashLabel(clashPoint.title)])
  );
  const focusSet = new Set(mergeFocusLabels(left.focusLabels, right.focusLabels));

  return evidenceSnippets
    .map((item) => {
      const evidenceClashLabel = item.clashPointId ? clashTitleById.get(item.clashPointId) : undefined;
      const phaseScore = item.phase === right.phase ? 22 : item.phase === left.phase ? 14 : 0;
      const focusScore = evidenceClashLabel && focusSet.has(evidenceClashLabel) ? 28 : 0;
      const favoredScore =
        favoredSide !== 'balanced' && item.side === favoredSide
          ? 12
          : favoredSide === 'balanced'
            ? 6
            : 0;

      return {
        item,
        score: phaseScore + focusScore + favoredScore
      };
    })
    .sort((leftCandidate, rightCandidate) => rightCandidate.score - leftCandidate.score)[0]?.item;
}

function buildTurningPoints(
  processMoments: ReportProcessMoment[],
  evidenceSnippets: ReportEvidenceSnippet[],
  clashPoints: ReportClashPoint[],
  userSide: DebateSide
): ReportTurningPoint[] {
  const oppositeSide = userSide === 'proposition' ? 'opposition' : 'proposition';
  const candidates = processMoments.slice(1).map((rightMoment, index) => {
    const leftMoment = processMoments[index];
    const leftGap = leftMoment.userMomentum - leftMoment.agentMomentum;
    const rightGap = rightMoment.userMomentum - rightMoment.agentMomentum;
    const leftFavoredSide: DebateSide | 'balanced' =
      Math.abs(leftGap) <= 4 ? 'balanced' : leftGap > 0 ? userSide : oppositeSide;
    const rightFavoredSide: DebateSide | 'balanced' =
      Math.abs(rightGap) <= 4 ? 'balanced' : rightGap > 0 ? userSide : oppositeSide;
    const signChanged = leftGap === 0 || rightGap === 0 || leftGap * rightGap < 0;
    const dominantChanged = leftFavoredSide !== rightFavoredSide;
    const heatSwing = Math.abs(rightMoment.clashHeat - leftMoment.clashHeat);
    const minimumGap = Math.min(Math.abs(leftGap), Math.abs(rightGap));
    const sharedFocusCount = leftMoment.focusLabels.filter((label) => rightMoment.focusLabels.includes(label)).length;
    const score =
      (signChanged ? 84 : 0) +
      (dominantChanged ? 28 : 0) +
      heatSwing +
      Math.max(0, 18 - minimumGap) +
      Math.max(0, 2 - sharedFocusCount) * 8;

    return {
      pairIndex: index,
      leftMoment,
      rightMoment,
      leftGap,
      rightGap,
      leftFavoredSide,
      rightFavoredSide,
      signChanged,
      dominantChanged,
      heatSwing,
      minimumGap,
      score
    };
  });

  const orderedCandidates = candidates
    .filter((candidate) => candidate.signChanged)
    .sort((left, right) => right.score - left.score);
  const selectedCandidates = orderedCandidates.reduce<typeof orderedCandidates>((selected, candidate) => {
    if (selected.length >= 3) {
      return selected;
    }

    if (selected.some((item) => Math.abs(item.pairIndex - candidate.pairIndex) <= 1)) {
      return selected;
    }

    return [...selected, candidate];
  }, []);
  return selectedCandidates.slice(0, 3).map((candidate) => {
    const fromFocusText = candidate.leftMoment.focusLabels.join('、') || '节奏承接';
    const toFocusText = candidate.rightMoment.focusLabels.join('、') || '核心交锋点';
    const favoredSide = candidate.rightFavoredSide;
    const evidence = findTurningPointEvidence(
      candidate.leftMoment,
      candidate.rightMoment,
      evidenceSnippets,
      clashPoints,
      favoredSide
    );
    const title = `${candidate.leftMoment.label}到${candidate.rightMoment.label}之间出现关键交点`;
    const trigger = `热度由 ${candidate.leftMoment.clashHeat} 变化到 ${candidate.rightMoment.clashHeat}，焦点从“${fromFocusText}”切到“${toFocusText}”`;
    let impact = `这一段的节奏差距从 ${Math.abs(candidate.leftGap)} 收敛到 ${Math.abs(candidate.rightGap)}，说明双方开始围绕新的争点重新分配控场重心。`;

    if (candidate.leftFavoredSide !== favoredSide && favoredSide !== 'balanced') {
      impact = `${sideLabel(favoredSide)}在这里完成了一次节奏反超。你方节奏从 ${candidate.leftMoment.userMomentum} 变化到 ${candidate.rightMoment.userMomentum}，数字人从 ${candidate.leftMoment.agentMomentum} 变化到 ${candidate.rightMoment.agentMomentum}，而热度矩阵也同步从“${fromFocusText}”切到了“${toFocusText}”。`;
    } else if (favoredSide === 'balanced') {
      impact = `两条曲线在这里重新贴近，说明双方都在回应刚刚抬升的热点。热度矩阵从“${fromFocusText}”过渡到“${toFocusText}”，控场优势暂时回到拉锯。`;
    } else if (candidate.heatSwing >= 10) {
      impact = `${sideLabel(favoredSide)}虽然没有被立即反超，但这段热度抬升明显。你方节奏 ${candidate.leftMoment.userMomentum} -> ${candidate.rightMoment.userMomentum}，数字人 ${candidate.leftMoment.agentMomentum} -> ${candidate.rightMoment.agentMomentum}，说明热度矩阵的切换已经开始改写后续攻防。`;
    }

    return {
      id: createId('turning-point'),
      phase: candidate.rightMoment.phase,
      title,
      favoredSide,
      fromLabel: candidate.leftMoment.label,
      toLabel: candidate.rightMoment.label,
      fromUserMomentum: candidate.leftMoment.userMomentum,
      toUserMomentum: candidate.rightMoment.userMomentum,
      fromAgentMomentum: candidate.leftMoment.agentMomentum,
      toAgentMomentum: candidate.rightMoment.agentMomentum,
      fromHeat: candidate.leftMoment.clashHeat,
      toHeat: candidate.rightMoment.clashHeat,
      fromFocusLabels: candidate.leftMoment.focusLabels,
      toFocusLabels: candidate.rightMoment.focusLabels,
      trigger,
      impact,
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
  processMoments: ReportProcessMoment[],
  clashPoints: ReportClashPoint[],
  turningPoints: ReportTurningPoint[]
) {
  const favoredSide =
    userTotal >= agentTotal ? userSide : userSide === 'proposition' ? 'opposition' : 'proposition';
  const strongestStrategy = [...strategies].sort(
    (left, right) =>
      Math.max(right.userCount, right.agentCount) - Math.max(left.userCount, left.agentCount)
  )[0];
  const hottestMoment = [...processMoments].sort((left, right) => right.clashHeat - left.clashHeat)[0];
  const decisiveTurningPoint = turningPoints[0];
  const topClashLabels = clashPoints.slice(0, 3).map((clashPoint) => clashPoint.title.replace('之争', ''));

  const decisiveShift = decisiveTurningPoint
    ? `${decisiveTurningPoint.fromLabel}到${decisiveTurningPoint.toLabel}之间出现关键交点，热度由 ${decisiveTurningPoint.fromHeat} 变化到 ${decisiveTurningPoint.toHeat}，焦点从“${decisiveTurningPoint.fromFocusLabels.join('、') || '节奏承接'}”切到“${decisiveTurningPoint.toFocusLabels.join('、') || '核心交锋点'}”，真正拉开差距的是“${strongestStrategy.label}”这类动作有没有连续落到同一条主线。`
    : `${hottestMoment.label}是整场最关键的转折段，真正拉开差距的是“${strongestStrategy.label}”这类动作是否连续出现，以及是否能把${topClashLabels[0] ?? '核心交锋点'}稳稳压成己方主线`;

  return {
    favoredSide,
    overallJudgement: `围绕“${topic}”的这场模拟中，${sideLabel(favoredSide)}在整体论证完成度和节奏控制上略占上风，真正拉开差距的不是某一句漂亮话，而是谁更持续地把局部攻防回收到统一判断`,
    decisiveShift,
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

function createRadarSvgMarkup(report: DebateReport) {
  const chart = createRadarChartModel(report.scoreDimensions);

  return `
    <svg xmlns="http://www.w3.org/2000/svg" width="${chart.width}" height="${chart.height}" viewBox="0 0 ${chart.width} ${chart.height}" role="img" aria-label="六维能力雷达图">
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
  const chart = createMomentumChartModel(report.processMoments);
  const turningPointHighlights = buildReportTurningPointHighlights(report);
  const turningPointMarkers = createMomentumTurningPointMarkers(chart, turningPointHighlights);

  return `
    <svg xmlns="http://www.w3.org/2000/svg" width="${chart.width}" height="${chart.height}" viewBox="0 0 ${chart.width} ${chart.height}" role="img" aria-label="阶段节奏曲线图">
      ${chart.yTicks
      .map(
        (tick) => `
            <line x1="${chart.chartLeft}" y1="${tick.y}" x2="${chart.chartRight}" y2="${tick.y}" stroke="rgba(217,228,242,0.96)" stroke-width="1"></line>
            <text x="${chart.chartLeft - 10}" y="${tick.y + 4}" fill="#617993" font-size="12" text-anchor="end">${tick.value}</text>
          `
      )
      .join('')}
      ${turningPointMarkers
      .map(
        (marker) => `
            <line x1="${marker.x}" y1="${chart.chartTop}" x2="${marker.x}" y2="${chart.chartBottom}" stroke="rgba(226,121,89,0.22)" stroke-width="1.5" stroke-dasharray="5 5"></line>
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
      ${turningPointMarkers
      .map(
        (marker) => `
            <line x1="${marker.x}" y1="${marker.guideY1}" x2="${marker.x}" y2="${marker.guideY2}" stroke="#e98a62" stroke-width="1.8"></line>
            <rect x="${marker.labelX}" y="${marker.labelY}" width="${marker.labelWidth}" height="${marker.labelHeight}" rx="13" fill="#fff4eb" stroke="rgba(233,138,98,0.52)"></rect>
            <text x="${marker.labelX + marker.labelWidth / 2}" y="${marker.labelY + 17}" fill="#9a4f2f" font-size="11" font-weight="700" text-anchor="middle">${escapeHtml(marker.markerLabel)}</text>
            <circle cx="${marker.x}" cy="${marker.y}" r="7" fill="#ffffff" stroke="#e98a62" stroke-width="3"></circle>
            <circle cx="${marker.x}" cy="${marker.y}" r="3.2" fill="#e98a62"></circle>
          `
      )
      .join('')}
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

const PDF_FONT_NAME = 'HarmonyOSSansSC';
const PDF_FONT_FILE = 'HarmonyOS_Sans_SC_Regular.ttf';
const PDF_FONT_URL = '/fonts/HarmonyOS_Sans_SC_Regular.ttf';

type PdfColor = [number, number, number];

interface PdfContext {
  doc: jsPDF;
  marginX: number;
  marginY: number;
  pageWidth: number;
  pageHeight: number;
  contentWidth: number;
  cursorY: number;
  gap: number;
}

interface PdfLineSpec {
  text: string;
  fontSize: number;
  color: PdfColor;
  lineHeightFactor?: number;
  gapAfter?: number;
}

interface PdfCardOptions {
  fillColor?: PdfColor;
  borderColor?: PdfColor;
  padding?: number;
  radius?: number;
  minHeight?: number;
}

interface PdfComparisonCardOptions {
  title: string;
  description?: string;
  leftLabel: string;
  leftValue: number;
  leftSummary?: string;
  rightLabel: string;
  rightValue: number;
  rightSummary?: string;
  maxValue?: number;
  footer?: string;
}

interface PdfChartCardOptions {
  title: string;
  description?: string;
  imageDataUrl: string;
  aspectRatio: number;
  legendText?: string;
}

const PDF_COLORS = {
  heroBg: [248, 244, 236] as PdfColor,
  cardBg: [255, 255, 255] as PdfColor,
  cardAlt: [246, 249, 253] as PdfColor,
  border: [217, 228, 242] as PdfColor,
  title: [23, 48, 73] as PdfColor,
  body: [32, 52, 74] as PdfColor,
  muted: [97, 121, 147] as PdfColor,
  accent: [209, 95, 44] as PdfColor,
  user: [255, 136, 95] as PdfColor,
  agent: [102, 178, 255] as PdfColor,
  track: [233, 240, 248] as PdfColor,
  white: [244, 248, 252] as PdfColor
};

let pdfFontBase64Promise: Promise<string> | null = null;

function arrayBufferToBase64(buffer: ArrayBuffer) {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = '';

  for (let index = 0; index < bytes.length; index += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunkSize));
  }

  return window.btoa(binary);
}

async function loadPdfFontBase64() {
  if (!pdfFontBase64Promise) {
    pdfFontBase64Promise = fetch(PDF_FONT_URL).then(async (response) => {
      if (!response.ok) {
        throw new Error('PDF 字体资源加载失败');
      }

      return arrayBufferToBase64(await response.arrayBuffer());
    });
  }

  return pdfFontBase64Promise;
}

async function ensurePdfFont(doc: jsPDF) {
  const fontList = doc.getFontList();

  if (!Object.prototype.hasOwnProperty.call(fontList, PDF_FONT_NAME)) {
    const fontBase64 = await loadPdfFontBase64();

    doc.addFileToVFS(PDF_FONT_FILE, fontBase64);
    doc.addFont(PDF_FONT_FILE, PDF_FONT_NAME, 'normal');
  }

  doc.setFont(PDF_FONT_NAME, 'normal');
}

function createPdfContext(doc: jsPDF): PdfContext {
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const marginX = 34;
  const marginY = 30;

  return {
    doc,
    marginX,
    marginY,
    pageWidth,
    pageHeight,
    contentWidth: pageWidth - marginX * 2,
    cursorY: marginY,
    gap: 12
  };
}

function addPdfPage(context: PdfContext) {
  context.doc.addPage();
  context.cursorY = context.marginY;
}

function ensurePdfSpace(context: PdfContext, height: number) {
  if (context.cursorY + height > context.pageHeight - context.marginY) {
    addPdfPage(context);
  }
}

function measurePdfLine(
  doc: jsPDF,
  text: string,
  width: number,
  fontSize: number,
  lineHeightFactor = 1.6
) {
  doc.setFont(PDF_FONT_NAME, 'normal');
  doc.setFontSize(fontSize);

  const lines = doc.splitTextToSize(text || ' ', width) as string[];

  return {
    lines,
    height: lines.length * fontSize * lineHeightFactor
  };
}

function measurePdfLines(doc: jsPDF, lines: PdfLineSpec[], width: number) {
  return lines.reduce((totalHeight, line) => {
    if (!line.text) {
      return totalHeight;
    }

    const measured = measurePdfLine(
      doc,
      line.text,
      width,
      line.fontSize,
      line.lineHeightFactor ?? 1.6
    );

    return totalHeight + measured.height + (line.gapAfter ?? 0);
  }, 0);
}

function renderPdfLines(doc: jsPDF, x: number, top: number, width: number, lines: PdfLineSpec[]) {
  let cursorY = top;

  lines.forEach((line) => {
    if (!line.text) {
      return;
    }

    const lineHeightFactor = line.lineHeightFactor ?? 1.6;
    const measured = measurePdfLine(doc, line.text, width, line.fontSize, lineHeightFactor);

    doc.setFont(PDF_FONT_NAME, 'normal');
    doc.setFontSize(line.fontSize);
    doc.setTextColor(...line.color);
    doc.text(measured.lines, x, cursorY + line.fontSize, { lineHeightFactor });
    cursorY += measured.height + (line.gapAfter ?? 0);
  });

  return cursorY - top;
}

function renderPdfCard(context: PdfContext, lines: PdfLineSpec[], options: PdfCardOptions = {}) {
  const padding = options.padding ?? 18;
  const radius = options.radius ?? 18;
  const fillColor = options.fillColor ?? PDF_COLORS.cardBg;
  const borderColor = options.borderColor ?? PDF_COLORS.border;
  const innerWidth = context.contentWidth - padding * 2;
  const contentHeight = measurePdfLines(context.doc, lines, innerWidth);
  const height = Math.max(options.minHeight ?? 0, contentHeight + padding * 2);

  ensurePdfSpace(context, height);

  context.doc.setFillColor(...fillColor);
  context.doc.setDrawColor(...borderColor);
  context.doc.roundedRect(
    context.marginX,
    context.cursorY,
    context.contentWidth,
    height,
    radius,
    radius,
    'FD'
  );

  renderPdfLines(context.doc, context.marginX + padding, context.cursorY + padding, innerWidth, lines);
  context.cursorY += height + context.gap;
}

function renderSectionHeading(context: PdfContext, eyebrow: string, title: string) {
  ensurePdfSpace(context, 54);

  const height = renderPdfLines(context.doc, context.marginX, context.cursorY, context.contentWidth, [
    {
      text: eyebrow,
      fontSize: 11,
      color: PDF_COLORS.accent,
      lineHeightFactor: 1.2,
      gapAfter: 4
    },
    {
      text: title,
      fontSize: 18,
      color: PDF_COLORS.title,
      lineHeightFactor: 1.28
    }
  ]);

  context.cursorY += height + 8;
}

function drawPdfBar(
  doc: jsPDF,
  x: number,
  top: number,
  width: number,
  label: string,
  value: number,
  maxValue: number,
  fillColor: PdfColor
) {
  doc.setFont(PDF_FONT_NAME, 'normal');
  doc.setFontSize(11);
  doc.setTextColor(...PDF_COLORS.title);
  doc.text(label, x, top + 11);
  doc.text(String(value), x + width, top + 11, { align: 'right' });

  doc.setFillColor(...PDF_COLORS.track);
  doc.roundedRect(x, top + 18, width, 8, 4, 4, 'F');

  if (value > 0) {
    const ratio = clamp(value / Math.max(maxValue, 1), 0, 1);
    const fillWidth = Math.max(width * ratio, 12);

    doc.setFillColor(...fillColor);
    doc.roundedRect(x, top + 18, fillWidth, 8, 4, 4, 'F');
  }

  return 34;
}

function renderComparisonCard(context: PdfContext, options: PdfComparisonCardOptions) {
  const padding = 18;
  const innerWidth = context.contentWidth - padding * 2;
  const maxValue = Math.max(options.maxValue ?? 0, options.leftValue, options.rightValue, 1);
  const descriptionHeight = options.description
    ? measurePdfLine(context.doc, options.description, innerWidth, 11, 1.6).height
    : 0;
  const leftSummaryHeight = options.leftSummary
    ? measurePdfLine(context.doc, options.leftSummary, innerWidth, 11, 1.65).height
    : 0;
  const rightSummaryHeight = options.rightSummary
    ? measurePdfLine(context.doc, options.rightSummary, innerWidth, 11, 1.65).height
    : 0;
  const footerHeight = options.footer
    ? measurePdfLine(context.doc, options.footer, innerWidth, 11, 1.65).height
    : 0;
  const cardHeight =
    padding * 2 +
    20 +
    (descriptionHeight > 0 ? descriptionHeight + 8 : 4) +
    34 +
    (leftSummaryHeight > 0 ? leftSummaryHeight + 10 : 8) +
    34 +
    (rightSummaryHeight > 0 ? rightSummaryHeight + 10 : 0) +
    (footerHeight > 0 ? footerHeight + 8 : 0);

  ensurePdfSpace(context, cardHeight);

  context.doc.setFillColor(...PDF_COLORS.cardBg);
  context.doc.setDrawColor(...PDF_COLORS.border);
  context.doc.roundedRect(
    context.marginX,
    context.cursorY,
    context.contentWidth,
    cardHeight,
    18,
    18,
    'FD'
  );

  let cursorY = context.cursorY + padding;

  cursorY += renderPdfLines(context.doc, context.marginX + padding, cursorY, innerWidth, [
    {
      text: options.title,
      fontSize: 14,
      color: PDF_COLORS.title,
      lineHeightFactor: 1.28,
      gapAfter: options.description ? 6 : 0
    },
    ...(options.description
      ? [
        {
          text: options.description,
          fontSize: 11,
          color: PDF_COLORS.muted,
          lineHeightFactor: 1.6
        }
      ]
      : [])
  ]);

  cursorY += 6;
  cursorY += drawPdfBar(
    context.doc,
    context.marginX + padding,
    cursorY,
    innerWidth,
    options.leftLabel,
    options.leftValue,
    maxValue,
    PDF_COLORS.user
  );

  if (options.leftSummary) {
    cursorY += renderPdfLines(context.doc, context.marginX + padding, cursorY, innerWidth, [
      {
        text: options.leftSummary,
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.65
      }
    ]);
    cursorY += 10;
  } else {
    cursorY += 8;
  }

  cursorY += drawPdfBar(
    context.doc,
    context.marginX + padding,
    cursorY,
    innerWidth,
    options.rightLabel,
    options.rightValue,
    maxValue,
    PDF_COLORS.agent
  );

  if (options.rightSummary) {
    cursorY += renderPdfLines(context.doc, context.marginX + padding, cursorY, innerWidth, [
      {
        text: options.rightSummary,
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.65
      }
    ]);
    cursorY += 10;
  }

  if (options.footer) {
    renderPdfLines(context.doc, context.marginX + padding, cursorY, innerWidth, [
      {
        text: options.footer,
        fontSize: 11,
        color: PDF_COLORS.muted,
        lineHeightFactor: 1.65
      }
    ]);
  }

  context.cursorY += cardHeight + context.gap;
}

function loadImageFromSource(source: string) {
  return new Promise<HTMLImageElement>((resolve, reject) => {
    const image = new Image();

    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('图表图片渲染失败'));
    image.src = source;
  });
}

async function svgMarkupToPngDataUrl(svgMarkup: string, width: number, height: number) {
  const blob = new Blob([svgMarkup], { type: 'image/svg+xml;charset=utf-8' });
  const blobUrl = URL.createObjectURL(blob);

  try {
    const image = await loadImageFromSource(blobUrl);
    const canvas = document.createElement('canvas');
    const scale = 2;

    canvas.width = width * scale;
    canvas.height = height * scale;

    const context = canvas.getContext('2d');

    if (!context) {
      throw new Error('图表绘制上下文创建失败');
    }

    context.scale(scale, scale);
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, width, height);
    context.drawImage(image, 0, 0, width, height);

    return canvas.toDataURL('image/png');
  } finally {
    URL.revokeObjectURL(blobUrl);
  }
}

function renderChartCard(context: PdfContext, options: PdfChartCardOptions) {
  const padding = 18;
  const innerWidth = context.contentWidth - padding * 2;
  const imageHeight = innerWidth / options.aspectRatio;
  const textHeight = measurePdfLines(context.doc, [
    {
      text: options.title,
      fontSize: 14,
      color: PDF_COLORS.title,
      lineHeightFactor: 1.28,
      gapAfter: options.description ? 6 : 0
    },
    ...(options.description
      ? [
        {
          text: options.description,
          fontSize: 11,
          color: PDF_COLORS.muted,
          lineHeightFactor: 1.6,
          gapAfter: 10
        }
      ]
      : [])
  ], innerWidth);
  const legendHeight = options.legendText
    ? measurePdfLine(context.doc, options.legendText, innerWidth, 11, 1.6).height + 8
    : 0;
  const cardHeight = padding * 2 + textHeight + imageHeight + legendHeight;

  ensurePdfSpace(context, cardHeight);

  context.doc.setFillColor(...PDF_COLORS.cardBg);
  context.doc.setDrawColor(...PDF_COLORS.border);
  context.doc.roundedRect(
    context.marginX,
    context.cursorY,
    context.contentWidth,
    cardHeight,
    18,
    18,
    'FD'
  );

  let cursorY = context.cursorY + padding;

  cursorY += renderPdfLines(context.doc, context.marginX + padding, cursorY, innerWidth, [
    {
      text: options.title,
      fontSize: 14,
      color: PDF_COLORS.title,
      lineHeightFactor: 1.28,
      gapAfter: options.description ? 6 : 0
    },
    ...(options.description
      ? [
        {
          text: options.description,
          fontSize: 11,
          color: PDF_COLORS.muted,
          lineHeightFactor: 1.6,
          gapAfter: 10
        }
      ]
      : [])
  ]);

  context.doc.addImage(
    options.imageDataUrl,
    'PNG',
    context.marginX + padding,
    cursorY,
    innerWidth,
    imageHeight,
    undefined,
    'FAST'
  );
  cursorY += imageHeight;

  if (options.legendText) {
    cursorY += 8;
    renderPdfLines(context.doc, context.marginX + padding, cursorY, innerWidth, [
      {
        text: options.legendText,
        fontSize: 11,
        color: PDF_COLORS.muted,
        lineHeightFactor: 1.6
      }
    ]);
  }

  context.cursorY += cardHeight + context.gap;
}

async function exportDebateReportPdf(report: DebateReport) {
  const pdf = new jsPDF({
    orientation: 'portrait',
    unit: 'pt',
    format: 'a4',
    compress: true
  });

  await ensurePdfFont(pdf);

  const context = createPdfContext(pdf);
  const radarChart = createRadarChartModel(report.scoreDimensions);
  const momentumChart = createMomentumChartModel(report.processMoments);
  const [radarImageDataUrl, momentumImageDataUrl] = await Promise.all([
    svgMarkupToPngDataUrl(createRadarSvgMarkup(report), radarChart.width, radarChart.height),
    svgMarkupToPngDataUrl(createMomentumSvgMarkup(report), momentumChart.width, momentumChart.height)
  ]);
  const coreClaims = buildReportCoreClaims(report);
  const styleProfiles = buildReportStyleProfiles(report);
  const turningPointHighlights = buildReportTurningPointHighlights(report);
  const phaseSummaries = buildReportPhaseSummaries(report);
  const highlightEvidence = buildReportHighlightEvidence(report);
  const coachingBuckets = buildReportCoachingBuckets(report);
  const primaryClash = report.clashPoints[0];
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
  const topClashText = primaryClash?.title.replace('之争', '') ?? report.summary.topClashLabels[0] ?? '待补充';
  const strategyComboText = report.strategyCombos.length
    ? report.strategyCombos
      .map((combo) => `${combo.label}（${combo.totalCount} 次）：${combo.explanation}`)
      .join('；')
    : '当前样本还不足以形成稳定的策略组合。';

  renderPdfCard(
    context,
    [
      {
        text: '赛后分析报告',
        fontSize: 11,
        color: PDF_COLORS.accent,
        lineHeightFactor: 1.2,
        gapAfter: 6
      },
      {
        text: report.topic,
        fontSize: 24,
        color: PDF_COLORS.title,
        gapAfter: 10
      },
      {
        text: `用户持方：${sideLabel(report.userSide)}    生成时间：${formatReportGeneratedAt(report.generatedAt)}`,
        fontSize: 10,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.5,
        gapAfter: 4
      },
      {
        text: `关键交锋：${topClashText}`,
        fontSize: 10,
        color: PDF_COLORS.muted,
        lineHeightFactor: 1.5
      }
    ],
    {
      fillColor: PDF_COLORS.heroBg,
      borderColor: PDF_COLORS.border,
      padding: 22,
      radius: 24
    }
  );

  renderPdfCard(context, [
    { text: '整体概览', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    { text: sideOutcomeLabel(report.summary.favoredSide), fontSize: 15, color: PDF_COLORS.title, gapAfter: 6 },
    { text: report.summary.styleNarrative, fontSize: 11, color: PDF_COLORS.body, lineHeightFactor: 1.72 }
  ]);
  renderPdfCard(context, [
    { text: '交锋焦点', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    { text: topClashText, fontSize: 15, color: PDF_COLORS.title, gapAfter: 6 },
    {
      text: primaryClash?.summary ?? '这里展示整场辩论最核心的 clash point，以及它为什么成为全场的主轴。',
      fontSize: 11,
      color: PDF_COLORS.body,
      lineHeightFactor: 1.72
    }
  ]);
  renderPdfCard(context, [
    { text: '核心主张', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    {
      text: `围绕“${coreClaims.focusLabel}”的双方主张`,
      fontSize: 15,
      color: PDF_COLORS.title,
      gapAfter: 6
    },
    { text: `你方：${coreClaims.userClaim}`, fontSize: 11, color: PDF_COLORS.body, lineHeightFactor: 1.72, gapAfter: 8 },
    { text: `数字人：${coreClaims.agentClaim}`, fontSize: 11, color: PDF_COLORS.body, lineHeightFactor: 1.72 }
  ]);
  renderPdfCard(context, [
    { text: '风格画像', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    { text: '双方风格分区', fontSize: 15, color: PDF_COLORS.title, gapAfter: 6 },
    {
      text: `${styleProfiles[0]?.title ?? '你方风格'}：${styleProfiles[0]?.labels.join('、') ?? '待补充'}`,
      fontSize: 11,
      color: PDF_COLORS.body,
      lineHeightFactor: 1.72,
      gapAfter: 8
    },
    {
      text: `${styleProfiles[1]?.title ?? '数字人风格'}：${styleProfiles[1]?.labels.join('、') ?? '待补充'}`,
      fontSize: 11,
      color: PDF_COLORS.body,
      lineHeightFactor: 1.72
    }
  ]);

  renderSectionHeading(context, '能力对比', '六维能力雷达与分项解读');
  renderChartCard(context, {
    title: '六维能力雷达图',
    description: '越接近外圈，说明该维度表现越稳定。',
    imageDataUrl: radarImageDataUrl,
    aspectRatio: radarChart.width / radarChart.height,
    legendText: '橙色轮廓代表你方，蓝色轮廓代表数字人。'
  });
  renderPdfCard(context, [
    { text: '你方最强维度', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    {
      text: `${userStrongestDimension?.label ?? '待补充'}：${userStrongestDimension?.insight ?? '当前样本还不足以形成稳定判断。'}`,
      fontSize: 11,
      color: PDF_COLORS.body,
      lineHeightFactor: 1.72,
      gapAfter: 10
    },
    { text: '数字人最强维度', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    {
      text: `${agentStrongestDimension?.label ?? '待补充'}：${agentStrongestDimension?.insight ?? '当前样本还不足以形成稳定判断。'}`,
      fontSize: 11,
      color: PDF_COLORS.body,
      lineHeightFactor: 1.72,
      gapAfter: 10
    },
    { text: '最胶着维度', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    {
      text: closestDimension
        ? `${closestDimension.label}：你方 ${closestDimension.userScore} 分，数字人 ${closestDimension.agentScore} 分，说明这一维度最接近真实拉锯。`
        : '当前样本还不足以形成稳定判断。',
      fontSize: 11,
      color: PDF_COLORS.body,
      lineHeightFactor: 1.72
    }
  ]);

  renderSectionHeading(context, '辩论进程', '阶段节奏曲线与三阶段总结');
  renderChartCard(context, {
    title: '阶段节奏曲线',
    description: '柱体表示交锋热度，折线表示双方在开篇、自由辩各轮与总结阶段的控场力度，图中已标出转折点X。',
    imageDataUrl: momentumImageDataUrl,
    aspectRatio: momentumChart.width / momentumChart.height,
    legendText: '橙线代表你方节奏，蓝线代表数字人节奏，柱体代表交锋热度。'
  });
  if (phaseSummaries.length > 0) {
    renderPdfCard(context, [
      { text: '按三阶段复盘', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
      {
        text: '图中的“转折点X”继续用于标记曲线交点，下方卡片改为按开篇陈词、自由辩论、总结陈词三个环节分别总结节奏表现。',
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.72
      }
    ], { fillColor: PDF_COLORS.cardAlt });
  }

  phaseSummaries.forEach((summary, index) => {
    renderPdfCard(context, [
      { text: `${summary.label} · ${sideOutcomeLabel(summary.favoredSide)}`, fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
      { text: summary.eyebrow, fontSize: 10, color: PDF_COLORS.muted, lineHeightFactor: 1.5, gapAfter: 6 },
      {
        text: summary.title,
        fontSize: 14,
        color: PDF_COLORS.title,
        gapAfter: 6
      },
      {
        text: summary.heatShiftLabel,
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.72,
        gapAfter: 6
      },
      {
        text: summary.focusShiftLabel,
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.72,
        gapAfter: 6
      },
      { text: summary.explanation, fontSize: 11, color: PDF_COLORS.muted, lineHeightFactor: 1.72 }
    ], index % 2 === 0 ? { fillColor: PDF_COLORS.cardAlt } : undefined);
  });

  if (phaseSummaries.length === 0) {
    renderPdfCard(context, [
      { text: '当前样本里还没有形成完整阶段总结', fontSize: 14, color: PDF_COLORS.title, gapAfter: 6 },
      {
        text: '补充更多回合内容后，这里会按开篇陈词、自由辩论、总结陈词分别生成阶段复盘。',
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.72
      }
    ]);
  }

  renderSectionHeading(context, '关键证据区', '关键转折证据');
  highlightEvidence.forEach((item) => {
    renderPdfCard(context, [
      { text: item.impactLabel, fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
      {
        text: `${reportPhaseLabel(item.phase)} · ${ownerLabel(item.speaker)} · ${sideLabel(item.side)}`,
        fontSize: 10,
        color: PDF_COLORS.muted,
        lineHeightFactor: 1.5,
        gapAfter: 6
      },
      { text: `“${item.excerpt}”`, fontSize: 11, color: PDF_COLORS.body, lineHeightFactor: 1.72, gapAfter: 6 },
      { text: item.explanation, fontSize: 11, color: PDF_COLORS.muted, lineHeightFactor: 1.72 }
    ]);
  });

  renderSectionHeading(context, '策略区', '策略对比与组合');
  const maxStrategyCount = report.strategies.reduce(
    (maxCount, strategy) => Math.max(maxCount, strategy.userCount, strategy.agentCount),
    1
  );
  report.strategies.forEach((strategy) => {
    renderComparisonCard(context, {
      title: strategy.label,
      description: strategy.contrast,
      leftLabel: '你方',
      leftValue: strategy.userCount,
      rightLabel: '数字人',
      rightValue: strategy.agentCount,
      maxValue: maxStrategyCount,
      footer: strategy.usageDescription || '当前样本暂无策略说明。'
    });
  });
  renderPdfCard(context, [
    { text: '常见策略组合', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    { text: strategyComboText, fontSize: 11, color: PDF_COLORS.body, lineHeightFactor: 1.72 }
  ]);

  renderSectionHeading(context, '总结与建议区', '全场总结与针对性提升建议');
  renderPdfCard(context, [
    { text: '全场总结', fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
    { text: report.summary.overallJudgement, fontSize: 11, color: PDF_COLORS.body, lineHeightFactor: 1.72, gapAfter: 8 },
    { text: report.summary.decisiveShift, fontSize: 11, color: PDF_COLORS.muted, lineHeightFactor: 1.72 }
  ]);
  coachingBuckets.forEach((bucket) => {
    renderPdfCard(context, [
      { text: bucket.title, fontSize: 11, color: PDF_COLORS.accent, gapAfter: 4 },
      ...bucket.items.map((item, index) => ({
        text: `${index + 1}. ${item}`,
        fontSize: 11,
        color: PDF_COLORS.body,
        lineHeightFactor: 1.72,
        gapAfter: index === bucket.items.length - 1 ? 0 : 8
      }))
    ]);
  });

  await pdf.save(`${report.pdf.filename}.pdf`, { returnPromise: true });
}

function buildDebateReport(input: DebateReportRequest, reportId: string): DebateReport {
  const { topic, userSide, messages } = input;
  const generatedAt = new Date().toISOString();
  const userMessages = messages.filter((message) => message.role === 'user');
  const agentMessages = messages.filter((message) => message.role === 'agent');
  const clashThemes = analyzeClashThemes(messages, userSide);
  const timeline = buildTimeline(messages, userSide, clashThemes);
  const processMoments = buildProcessMoments(messages, userSide, clashThemes);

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
  const turningPoints = buildTurningPoints(processMoments, evidenceSnippets, clashPoints, userSide);
  const userTotal = scoreDimensions.reduce((sum, dimension) => sum + dimension.userScore, 0);
  const agentTotal = scoreDimensions.reduce((sum, dimension) => sum + dimension.agentScore, 0);

  return {
    reportId,
    status: 'ready',
    topic,
    userSide,
    generatedAt,
    summary: buildSummary(topic, userSide, userTotal, agentTotal, strategies, processMoments, clashPoints, turningPoints),
    scoreDimensions,
    timeline,
    clashPoints,
    strategies,
    strategyCombos,
    evidenceSnippets,
    turningPoints,
    processMoments,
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

  try {
    const response = await fetch('/api/report-analysis', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        ...input,
        reportId
      })
    });

    const payload = (await response.json()) as DebateReportJobResponse;

    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `分析报告生成失败 (${response.status})`);
    }

    reportJobs.set(reportId, {
      reportId,
      status: payload.status,
      report: payload.report ?? null,
      error: ''
    });

    return {
      ok: true,
      reportId,
      status: payload.status,
      report: payload.report
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : '分析报告生成失败';
    reportJobs.set(reportId, {
      reportId,
      status: 'failed',
      report: null,
      error: message
    });

    return {
      ok: false,
      reportId,
      status: 'failed',
      error: message
    };
  }
}

export async function generateDebugDebateReport(
  input: DebugDebateReportRequest = {}
): Promise<DebateReportJobResponse> {
  const reportId = createId('report-debug');

  reportJobs.set(reportId, {
    reportId,
    status: 'generating',
    report: null,
    error: ''
  });

  try {
    const response = await fetch('/api/report-debug', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        reportId,
        topic: input.topic,
        userSide: input.userSide ?? 'proposition',
        forceRefresh: input.forceRefresh ?? false
      })
    });

    const payload = (await response.json()) as DebateReportJobResponse;
    const effectiveReportId = payload.reportId || reportId;

    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `调试报告生成失败 (${response.status})`);
    }

    if (effectiveReportId !== reportId) {
      reportJobs.delete(reportId);
    }

    reportJobs.set(effectiveReportId, {
      reportId: effectiveReportId,
      status: payload.status,
      report: payload.report ?? null,
      error: ''
    });

    return {
      ok: true,
      reportId: effectiveReportId,
      status: payload.status,
      report: payload.report
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : '调试报告生成失败';
    reportJobs.set(reportId, {
      reportId,
      status: 'failed',
      report: null,
      error: message
    });

    return {
      ok: false,
      reportId,
      status: 'failed',
      error: message
    };
  }
}

export async function pollDebateReport(reportId: string): Promise<DebateReportJobResponse> {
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

  return {
    ok: false,
    reportId,
    status: 'failed',
    error: job.error || '分析报告生成失败'
  };
}

export async function downloadDebateReportPdf(reportId: string) {
  const job = reportJobs.get(reportId);

  if (!job || job.status !== 'ready' || !job.report) {
    throw new Error('当前分析报告尚未准备好，暂时无法导出 PDF');
  }

  await exportDebateReportPdf(job.report);
}
