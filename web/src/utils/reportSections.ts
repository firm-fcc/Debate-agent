import {
  DebateReport,
  DebateSide,
  ReportClashPoint,
  ReportEvidenceSnippet,
  ReportScoreDimension,
  ReportStrategyMetric,
  TurnOwner
} from '../types';

export const REPORT_SIDE_LABELS: Record<DebateSide, string> = {
  proposition: '正方',
  opposition: '反方'
};

export const REPORT_PHASE_LABELS = {
  opening: '开篇陈词',
  freeDebate: '自由辩论',
  closing: '总结陈词'
} as const;

export interface ReportRoundFlowStep {
  id: string;
  title: string;
  excerpt: string;
  meta: string;
}

export interface ReportRoundFlow {
  id: string;
  title: string;
  phase: keyof typeof REPORT_PHASE_LABELS;
  favoredSide: DebateSide | 'balanced';
  summary: string;
  coachingTip: string;
  steps: ReportRoundFlowStep[];
}

export interface ReportCoreClaims {
  focusLabel: string;
  userClaim: string;
  agentClaim: string;
}

export interface ReportStyleProfile {
  side: DebateSide;
  title: string;
  labels: string[];
}

export interface ReportTurningPointHighlight {
  id: string;
  phase: keyof typeof REPORT_PHASE_LABELS;
  favoredSide: DebateSide | 'balanced';
  markerLabel: string;
  fromLabel: string;
  toLabel: string;
  eyebrow: string;
  title: string;
  heatShiftLabel: string;
  focusShiftLabel: string;
  explanation: string;
}

export interface ReportPhaseSummary {
  id: string;
  phase: keyof typeof REPORT_PHASE_LABELS;
  label: string;
  favoredSide: DebateSide | 'balanced';
  eyebrow: string;
  title: string;
  heatShiftLabel: string;
  focusShiftLabel: string;
  explanation: string;
}

export interface ReportCoachingBucket {
  id: string;
  title: string;
  items: string[];
}

const DIMENSION_STYLE_LABELS: Record<string, string> = {
  clarity: '框架清晰',
  response: '回应紧密',
  evidence: '证据扎实',
  reasoning: '因果完整',
  tempo: '节奏主动',
  closing: '回收及时'
};

const STRATEGY_STYLE_LABELS: Record<string, string> = {
  framing: '框架设定',
  evidence: '证据补强',
  pressure: '追问施压',
  closing: '结论回扣'
};

export function formatReportGeneratedAt(value: string) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  }).format(date);
}

export function reportSideLabel(side: DebateSide) {
  return REPORT_SIDE_LABELS[side];
}

export function reportPhaseLabel(phase: keyof typeof REPORT_PHASE_LABELS) {
  return REPORT_PHASE_LABELS[phase];
}

export function reportOwnerLabel(owner: TurnOwner) {
  return owner === 'user' ? '你方' : '数字人';
}

export function reportSideOutcome(side: DebateSide | 'balanced') {
  return side === 'balanced' ? '双方拉锯' : `${reportSideLabel(side)}占优`;
}

function buildStyleLabels(
  isUserSide: boolean,
  scoreDimensions: ReportScoreDimension[],
  strategies: ReportStrategyMetric[]
) {
  const scoreKey = isUserSide ? 'userScore' : 'agentScore';
  const otherScoreKey = isUserSide ? 'agentScore' : 'userScore';
  const countKey = isUserSide ? 'userCount' : 'agentCount';

  const labels = [
    ...scoreDimensions
      .slice()
      .sort((left, right) => (right[scoreKey] - right[otherScoreKey]) - (left[scoreKey] - left[otherScoreKey]))
      .map((dimension) => DIMENSION_STYLE_LABELS[dimension.id] ?? dimension.label),
    ...strategies
      .slice()
      .sort((left, right) => right[countKey] - left[countKey])
      .map((strategy) => STRATEGY_STYLE_LABELS[strategy.id] ?? strategy.label)
  ];

  return [...new Set(labels)].slice(0, 4);
}

function fallbackClaim(report: DebateReport, side: DebateSide) {
  return (
    report.evidenceSnippets.find((item) => item.side === side)?.excerpt ??
    report.summary.overallJudgement
  );
}

function primaryClash(report: DebateReport): ReportClashPoint | undefined {
  return report.clashPoints[0];
}

function getOrderedTurningPoints(report: DebateReport) {
  const labelToIndex = new Map(report.processMoments.map((moment, index) => [moment.label, index]));

  return [...report.turningPoints].sort((left, right) => {
    const leftFromIndex = labelToIndex.get(left.fromLabel) ?? Number.MAX_SAFE_INTEGER;
    const rightFromIndex = labelToIndex.get(right.fromLabel) ?? Number.MAX_SAFE_INTEGER;

    if (leftFromIndex !== rightFromIndex) {
      return leftFromIndex - rightFromIndex;
    }

    const leftToIndex = labelToIndex.get(left.toLabel) ?? Number.MAX_SAFE_INTEGER;
    const rightToIndex = labelToIndex.get(right.toLabel) ?? Number.MAX_SAFE_INTEGER;

    return leftToIndex - rightToIndex;
  });
}

export function buildReportCoreClaims(report: DebateReport): ReportCoreClaims {
  const mainClash = primaryClash(report);
  const opponentSide = report.userSide === 'proposition' ? 'opposition' : 'proposition';

  return {
    focusLabel: mainClash?.title.replace('之争', '') ?? '核心主张',
    userClaim: mainClash?.userViewpoint ?? fallbackClaim(report, report.userSide),
    agentClaim: mainClash?.agentViewpoint ?? fallbackClaim(report, opponentSide)
  };
}

export function buildReportStyleProfiles(report: DebateReport): ReportStyleProfile[] {
  return [
    {
      side: report.userSide,
      title: '你方风格',
      labels: buildStyleLabels(true, report.scoreDimensions, report.strategies)
    },
    {
      side: report.userSide === 'proposition' ? 'opposition' : 'proposition',
      title: '数字人风格',
      labels: buildStyleLabels(false, report.scoreDimensions, report.strategies)
    }
  ];
}

export function buildReportTurningPointHighlights(report: DebateReport): ReportTurningPointHighlight[] {
  return getOrderedTurningPoints(report).slice(0, 3).map((turningPoint, index) => {
    const fromFocusText = turningPoint.fromFocusLabels.join('、') || '节奏承接';
    const toFocusText = turningPoint.toFocusLabels.join('、') || '核心交锋点';
    const markerLabel = `转折点${index + 1}`;
    const title =
      turningPoint.favoredSide === 'balanced'
        ? '两条曲线在这里重新贴近，局势短暂回到均势'
        : `${reportSideOutcome(turningPoint.favoredSide)}，这一步完成关键反超`;

    return {
      id: turningPoint.id,
      phase: turningPoint.phase,
      favoredSide: turningPoint.favoredSide,
      markerLabel,
      fromLabel: turningPoint.fromLabel,
      toLabel: turningPoint.toLabel,
      eyebrow: `${turningPoint.fromLabel} -> ${turningPoint.toLabel}`,
      title,
      heatShiftLabel: `热度 ${turningPoint.fromHeat} -> ${turningPoint.toHeat}`,
      focusShiftLabel: `焦点从“${fromFocusText}”切到“${toFocusText}”`,
      explanation: turningPoint.impact
    };
  });
}

export function buildReportPhaseSummaries(report: DebateReport): ReportPhaseSummary[] {
  return report.timeline.map((segment) => {
    const phaseMoments = report.processMoments.filter((moment) => moment.phase === segment.phase);
    const focusText = segment.focusLabels.join('、') || '核心攻防';

    if (segment.phase === 'freeDebate') {
      const hottestMoment = [...phaseMoments].sort((left, right) => right.clashHeat - left.clashHeat)[0];
      const firstMoment = phaseMoments[0];
      const lastMoment = phaseMoments[phaseMoments.length - 1];

      return {
        id: `phase-summary-${segment.phase}`,
        phase: segment.phase,
        label: segment.label,
        favoredSide: segment.dominantSide,
        eyebrow: `${firstMoment?.label ?? '自由辩论起段'} -> ${lastMoment?.label ?? '自由辩论末段'}`,
        title:
          segment.dominantSide === 'balanced'
            ? '自由辩论阶段整体保持拉锯，主线争夺在高热度里来回切换'
            : `${reportSideOutcome(segment.dominantSide)}，自由辩论阶段逐步把攻防拖向自己更有利的节奏`,
        heatShiftLabel: hottestMoment
          ? `热度峰值 ${hottestMoment.clashHeat}，出现在${hottestMoment.label}`
          : `阶段热度 ${segment.clashHeat}`,
        focusShiftLabel: `主焦点集中在“${focusText}”`,
        explanation: `${segment.keyShift} 最值得回看的是${hottestMoment?.label ?? '中段交锋'}前后的回应质量，以及双方有没有把热度重新收回主线。`
      };
    }

    const phaseMoment = phaseMoments[0];

    return {
      id: `phase-summary-${segment.phase}`,
      phase: segment.phase,
      label: segment.label,
      favoredSide: segment.dominantSide,
      eyebrow: segment.label,
      title:
        segment.dominantSide === 'balanced'
          ? `${segment.label}阶段整体维持拉锯，双方都在争抢这一段的判断优势`
          : `${reportSideOutcome(segment.dominantSide)}，${segment.label}阶段先把主线推了出来`,
      heatShiftLabel: `热度 ${phaseMoment?.clashHeat ?? segment.clashHeat} · 你方节奏 ${phaseMoment?.userMomentum ?? segment.userMomentum} · 数字人节奏 ${phaseMoment?.agentMomentum ?? segment.agentMomentum}`,
      focusShiftLabel: `焦点集中在“${focusText}”`,
      explanation: phaseMoment?.summary ?? segment.keyShift
    };
  });
}

export function buildReportHighlightEvidence(report: DebateReport): ReportEvidenceSnippet[] {
  const priorityIds = getOrderedTurningPoints(report).map((item) => item.evidenceId).filter(Boolean);
  const ordered = [
    ...report.evidenceSnippets.filter((item) => priorityIds.includes(item.id)),
    ...report.evidenceSnippets.filter((item) => !priorityIds.includes(item.id))
  ];

  return ordered.slice(0, 3);
}

export function buildReportCoachingBuckets(report: DebateReport): ReportCoachingBucket[] {
  return [
    {
      id: 'strategy',
      title: '策略提升',
      items: [report.recommendations[0], report.recommendations[3]].filter(Boolean)
    },
    {
      id: 'argument',
      title: '论点提升',
      items: [report.recommendations[1], report.recommendations[2]].filter(Boolean)
    },
    {
      id: 'expression',
      title: '论证表达提升',
      items: [report.recommendations[4]].filter(Boolean)
    }
  ];
}

function buildRoundStepTitle(item: ReportEvidenceSnippet) {
  return `${reportOwnerLabel(item.speaker)}发言`;
}

function buildRoundStepMeta(item: ReportEvidenceSnippet) {
  return `${reportPhaseLabel(item.phase)} · ${reportSideLabel(item.side)} · ${item.impactLabel}`;
}

export function buildReportRoundFlows(report: DebateReport): ReportRoundFlow[] {
  return report.turningPoints.slice(0, 3).map((turningPoint) => {
    const phaseEvidence = report.evidenceSnippets.filter((item) => item.phase === turningPoint.phase);
    const priorityIds = [turningPoint.evidenceId].filter(Boolean);
    const orderedEvidence = [
      ...phaseEvidence.filter((item) => priorityIds.includes(item.id)),
      ...phaseEvidence.filter((item) => !priorityIds.includes(item.id))
    ];
    const selectedEvidence = orderedEvidence.slice(0, 3);
    const steps =
      selectedEvidence.length > 0
        ? selectedEvidence.map((item) => ({
          id: item.id,
          title: buildRoundStepTitle(item),
          excerpt: item.excerpt,
          meta: buildRoundStepMeta(item)
        }))
        : [
          {
            id: `${turningPoint.id}-fallback`,
            title: '关键触发',
            excerpt: turningPoint.trigger,
            meta: `${reportPhaseLabel(turningPoint.phase)} · ${reportSideOutcome(turningPoint.favoredSide)}`
          }
        ];

    return {
      id: turningPoint.id,
      title: turningPoint.title,
      phase: turningPoint.phase,
      favoredSide: turningPoint.favoredSide,
      summary: turningPoint.impact,
      coachingTip:
        turningPoint.favoredSide === 'balanced'
          ? '这一段没有形成绝对压制，更适合回看双方是怎样把焦点越辩越散的。'
          : `${reportSideLabel(turningPoint.favoredSide)}在这段对打里更成功地把局部表达回收到主线，下次复盘时优先看这一点是怎样建立起来的。`,
      steps
    };
  });
}