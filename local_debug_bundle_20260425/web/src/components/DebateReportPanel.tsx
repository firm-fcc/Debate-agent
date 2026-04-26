import { DebateReport, DebateReportStatus, DebateSide } from '../types';
import {
  createMomentumChartModel,
  createMomentumTurningPointMarkers,
  createRadarChartModel
} from '../utils/reportCharts';
import {
  formatReportGeneratedAt,
  reportPhaseLabel,
  reportSideLabel,
  reportSideOutcome
} from '../utils/reportSections';
import styles from './DebateReportPanel.module.css';

interface DebateReportPanelProps {
  report: DebateReport | null;
  status: DebateReportStatus;
  topic?: string;
  userSide?: DebateSide;
  errorMessage?: string;
  isDownloading: boolean;
  onClose: () => void;
  onDownload: () => void | Promise<void>;
}

function oppositeSide(side: DebateSide): DebateSide {
  return side === 'proposition' ? 'opposition' : 'proposition';
}

const KEY_ROUND_REASON_LABELS: Record<string, string> = {
  high_heat: '高热交锋',
  turning_point: '转折回合',
  both: '转折兼高热'
};

function keyRoundReasonLabel(reason: string | undefined) {
  const normalized = String(reason || '')
    .trim()
    .toLowerCase();

  return KEY_ROUND_REASON_LABELS[normalized] || '关键回合';
}

function buildFallbackAdvice(report: DebateReport) {
  const chunks = [
    report.recommendations.slice(0, 2).join(' '),
    report.recommendations.slice(2, 4).join(' '),
    report.recommendations.slice(4).join(' ')
  ];

  return [
    { id: 'fallback-advice-1', title: '策略使用', content: chunks[0] || '当前样本暂无策略建议。' },
    { id: 'fallback-advice-2', title: '论证设计', content: chunks[1] || '当前样本暂无论证建议。' },
    { id: 'fallback-advice-3', title: '表达呈现', content: chunks[2] || '当前样本暂无表达建议。' }
  ];
}

export function DebateReportPanel({
  report,
  status,
  topic,
  userSide,
  errorMessage,
  isDownloading,
  onClose,
  onDownload
}: DebateReportPanelProps) {
  const reportTopic = report?.topic ?? topic ?? '赛后分析报告';
  const reportUserSide = report?.userSide ?? userSide;
  const downloadDisabled = status !== 'ready' || !report || isDownloading;
  const downloadLabel =
    status === 'generating'
      ? '生成中'
      : status === 'failed'
        ? '暂不可下载'
        : isDownloading
          ? '正在导出PDF报告'
          : '导出PDF报告';

  if (!report || status !== 'ready') {
    return (
      <div className={styles.overlay}>
        <section className={styles.panel}>
          <header className={styles.hero}>
            <div>
              <div className={styles.heroMeta}>
                <span className={styles.heroTag}>赛后分析</span>
                {reportUserSide && <span className={styles.heroTag}>用户持方 {reportSideLabel(reportUserSide)}</span>}
              </div>
              <h2 className={styles.title}>{reportTopic}</h2>
            </div>

            <div className={styles.heroActions}>
              <button className="buttonGhost" type="button" onClick={onClose}>
                关闭报告
              </button>
              <button className="buttonPrimary" type="button" disabled={downloadDisabled} onClick={onDownload}>
                {downloadLabel}
              </button>
            </div>
          </header>

          <section className={styles.block}>
            <div className={styles.pendingState}>
              <span className={styles.sectionEyebrow}>{status === 'failed' ? '生成失败' : '报告生成中'}</span>
              <strong className={styles.pendingTitle}>
                {status === 'failed' ? '这场辩论的分析报告未能成功生成' : '正在整理这场辩论的关键交锋与复盘建议'}
              </strong>
              <p className={styles.pendingCopy}>
                {status === 'failed'
                  ? errorMessage || '请稍后重新开始一场模拟再试。'
                  : '报告内容生成完成后会直接在当前弹窗中展示，下载按钮会在可导出时自动恢复。'}
              </p>
            </div>
          </section>
        </section>
      </div>
    );
  }

  const userOpponentSide = oppositeSide(report.userSide);
  const radarChart = createRadarChartModel(report.scoreDimensions);
  const momentumChart = createMomentumChartModel(report.processMoments);
  const turningPointMarkers = createMomentumTurningPointMarkers(
    momentumChart,
    report.turningPoints.slice(0, 3).map((item, index) => ({
      id: item.id,
      markerLabel: `转折点${index + 1}`,
      fromLabel: item.fromLabel,
      toLabel: item.toLabel
    }))
  );
  const maxStrategyCount = report.strategies.reduce(
    (maxCount, strategy) => Math.max(maxCount, strategy.userCount, strategy.agentCount),
    1
  );
  const maxComboCount = report.strategyCombos.reduce(
    (maxCount, combo) => Math.max(maxCount, combo.totalCount),
    1
  );
  const clashSections = report.reportClashSections ?? [];
  const coreClaims = report.reportCoreClaims ?? [];
  const userClaims = coreClaims.filter((item) => item.side === report.userSide);
  const agentClaims = coreClaims.filter((item) => item.side === userOpponentSide);
  const stylePortrait = report.stylePortrait ?? {
    title: '风格画像',
    description: report.summary.styleNarrative || '当前样本暂无稳定风格描述。'
  };
  const sortedByUserScore = [...report.scoreDimensions].sort((left, right) => right.userScore - left.userScore);
  const sortedByUserWeakest = [...report.scoreDimensions].sort((left, right) => left.userScore - right.userScore);
  const sortedByAgentScore = [...report.scoreDimensions].sort((left, right) => right.agentScore - left.agentScore);
  const sortedByAgentWeakest = [...report.scoreDimensions].sort((left, right) => left.agentScore - right.agentScore);
  const sortedByGap = [...report.scoreDimensions].sort(
    (left, right) => Math.abs(right.userScore - right.agentScore) - Math.abs(left.userScore - left.agentScore)
  );
  const sixdimSummary = report.sixdimSummary ?? {
    userStrongest: {
      label: '你方最强维度',
      side: report.userSide,
      sideLabel: reportSideLabel(report.userSide),
      name: sortedByUserScore[0]?.label ?? '待补充',
      score: sortedByUserScore[0]?.userScore ?? 0,
      explanation: sortedByUserScore[0]?.userExplanation || sortedByUserScore[0]?.insight || '当前样本暂无稳定判断。'
    },
    userNeedsImprovement: {
      label: '你方需补强维度',
      side: report.userSide,
      sideLabel: reportSideLabel(report.userSide),
      name: sortedByUserWeakest[0]?.label ?? '待补充',
      score: sortedByUserWeakest[0]?.userScore ?? 0,
      explanation: sortedByUserWeakest[0]?.userExplanation || sortedByUserWeakest[0]?.insight || '当前样本暂无稳定判断。'
    },
    agentStrongest: {
      label: '数字人最强维度',
      side: userOpponentSide,
      sideLabel: reportSideLabel(userOpponentSide),
      name: sortedByAgentScore[0]?.label ?? '待补充',
      score: sortedByAgentScore[0]?.agentScore ?? 0,
      explanation: sortedByAgentScore[0]?.agentExplanation || sortedByAgentScore[0]?.insight || '当前样本暂无稳定判断。'
    },
    agentNeedsImprovement: {
      label: '数字人需补强维度',
      side: userOpponentSide,
      sideLabel: reportSideLabel(userOpponentSide),
      name: sortedByAgentWeakest[0]?.label ?? '待补充',
      score: sortedByAgentWeakest[0]?.agentScore ?? 0,
      explanation: sortedByAgentWeakest[0]?.agentExplanation || sortedByAgentWeakest[0]?.insight || '当前样本暂无稳定判断。'
    },
    largestGap: {
      label: '双方差距最大的维度',
      name: sortedByGap[0]?.label ?? '待补充',
      userScore: sortedByGap[0]?.userScore ?? 0,
      agentScore: sortedByGap[0]?.agentScore ?? 0,
      gap: Math.abs((sortedByGap[0]?.userScore ?? 0) - (sortedByGap[0]?.agentScore ?? 0)),
      explanation: sortedByGap[0]?.insight || '当前样本暂无稳定判断。'
    }
  };
  const stageSummaryCards =
    report.stageSummaryCards?.length
      ? report.stageSummaryCards
      : report.timeline.map((item, index) => ({
        id: `timeline-summary-${index + 1}`,
        stage: item.phase === 'freeDebate' ? 'free_debate' : item.phase,
        label: item.label,
        text: item.keyShift
      }));
  const keyRoundReviews =
    report.keyRoundReviews?.length
      ? report.keyRoundReviews
      : report.turningPoints.slice(0, 3).map((item, index) => ({
        id: item.id,
        roundId: index + 1,
        stage: item.phase,
        stageLabel: reportPhaseLabel(item.phase),
        selectionReason: item.title,
        proSpeech: '',
        conSpeech: '',
        analysis: item.impact
      }));
  const finalSummaryAnalysis = report.finalSummaryAnalysis ?? {
    fullSummary: report.summary.overallJudgement,
    focusSide: report.summary.favoredSide,
    advice: buildFallbackAdvice(report)
  };
  const finalAdvice = finalSummaryAnalysis.advice.length > 0 ? finalSummaryAnalysis.advice : buildFallbackAdvice(report);
  const winnerText = report.winnerTag?.text ?? reportSideOutcome(report.summary.favoredSide);

  return (
    <div className={styles.overlay}>
      <section className={styles.panel}>
        <header className={styles.hero}>
          <div>
            <div className={styles.heroMeta}>
              <span className={styles.heroTag}>赛后分析</span>
              <span className={styles.heroTag}>用户持方 {reportSideLabel(report.userSide)}</span>
              <span className={styles.heroTag}>{formatReportGeneratedAt(report.generatedAt)}</span>
            </div>
            <h2 className={styles.title}>{report.topic}</h2>
            <div className={styles.heroOutcomeRow}>
              <span className={styles.heroOutcome}>{winnerText}</span>
            </div>
          </div>

          <div className={styles.heroActions}>
            <button className="buttonGhost" type="button" onClick={onClose}>
              关闭报告
            </button>
            <button className="buttonPrimary" type="button" disabled={downloadDisabled} onClick={onDownload}>
              {downloadLabel}
            </button>
          </div>
        </header>

        <section className={styles.styleSpotlight}>
          <div className={styles.styleSpotlightHead}>
            <span className={styles.sectionEyebrow}>风格画像</span>
            <span className={styles.heroPortraitTag}>{stylePortrait.title}</span>
          </div>
          <p className={styles.styleNarrative}>{stylePortrait.description}</p>
        </section>

        <section className={styles.summaryGrid}>
          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>交锋焦点</span>
            <strong>{clashSections.length > 0 ? `本场主战场围绕 ${clashSections.length} 组关键分歧展开` : '当前样本暂无交锋焦点'}</strong>
            <div className={styles.summarySectionBody}>
              {clashSections.length > 0 ? (
                clashSections.map((section) => (
                  <article key={section.id} className={styles.clashSectionCard}>
                    <div className={styles.clashSectionHead}>
                      <span className={styles.sectionLabelBadge}>{section.title}</span>
                      <span className={styles.scoreBadge}>{`${section.items.length} 个分歧点`}</span>
                    </div>
                    <div className={styles.clashTopicGrid}>
                      {section.items.length > 0 ? (
                        section.items.map((item, index) => (
                          <div key={`${section.id}-${index}`} className={styles.clashTopicCard}>
                            <span className={styles.topicBadge}>{item.topic || '核心分歧'}</span>
                            <div className={`${styles.sideStatement} ${styles.warmStatement}`}>
                              <span className={styles.statementLabel}>正方立场</span>
                              <p>{item.pro || '待补充'}</p>
                            </div>
                            <div className={`${styles.sideStatement} ${styles.coolStatement}`}>
                              <span className={styles.statementLabel}>反方立场</span>
                              <p>{item.con || '待补充'}</p>
                            </div>
                          </div>
                        ))
                      ) : (
                        <p>该交锋点当前没有拆分子分歧。</p>
                      )}
                    </div>
                  </article>
                ))
              ) : (
                <p>后端生成后，这里会直接展示 output_clashpoints.json 中的 clash_points。</p>
              )}
            </div>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>核心主张</span>
            <strong>从开篇到结辩的核心论证线</strong>
            <div className={styles.claimsBoard}>
              <article className={styles.claimEntry}>
                <div className={styles.claimEntryHeader}>
                  <span className={styles.sectionLabelBadge}>{`${reportSideLabel(report.userSide)}核心主张`}</span>
                  <span className={styles.scoreBadge}>{`${userClaims.length} 条`}</span>
                </div>
                <div className={styles.summaryItemStack}>
                  {userClaims.length > 0 ? (
                    userClaims.map((item) => (
                      <div key={item.id} className={`${styles.sideStatement} ${styles.warmStatement}`}>
                        <div className={styles.claimEntryHeader}>
                          <span className={styles.stageBadge}>{item.stageLabel}</span>
                        </div>
                        <p>{item.claim}</p>
                      </div>
                    ))
                  ) : (
                    <p>当前样本暂无你方主张摘录。</p>
                  )}
                </div>
              </article>

              <article className={styles.claimEntry}>
                <div className={styles.claimEntryHeader}>
                  <span className={styles.sectionLabelBadge}>{`${reportSideLabel(userOpponentSide)}核心主张`}</span>
                  <span className={styles.scoreBadge}>{`${agentClaims.length} 条`}</span>
                </div>
                <div className={styles.summaryItemStack}>
                  {agentClaims.length > 0 ? (
                    agentClaims.map((item) => (
                      <div key={item.id} className={`${styles.sideStatement} ${styles.coolStatement}`}>
                        <div className={styles.claimEntryHeader}>
                          <span className={styles.stageBadge}>{item.stageLabel}</span>
                        </div>
                        <p>{item.claim}</p>
                      </div>
                    ))
                  ) : (
                    <p>当前样本暂无数字人主张摘录。</p>
                  )}
                </div>
              </article>
            </div>
          </article>

        </section>

        <div className={styles.sectionStack}>
          <section className={styles.block}>
            <div className={styles.blockHead}>
              <div>
                <span className={styles.sectionEyebrow}>能力对比</span>
                <h3>六维能力雷达与分项解读</h3>
              </div>
            </div>

            <div className={styles.chartGrid}>
              <article className={`${styles.chartCard} ${styles.radarCard}`}>
                <div className={styles.chartHead}>
                  <div>
                    <strong>六维能力雷达图</strong>
                  </div>
                </div>

                <svg
                  className={styles.radarSvg}
                  viewBox={`0 0 ${radarChart.width} ${radarChart.height}`}
                  role="img"
                  aria-label="六维能力雷达图"
                >
                  {radarChart.rings.map((ring) => (
                    <polygon key={ring.level} points={ring.points} className={styles.radarRing} />
                  ))}

                  {radarChart.axes.map((axis) => (
                    <line
                      key={`axis-${axis.label}`}
                      x1={radarChart.centerX}
                      y1={radarChart.centerY}
                      x2={axis.x}
                      y2={axis.y}
                      className={styles.radarAxis}
                    />
                  ))}

                  <polygon points={radarChart.agentPolygon} className={styles.radarAgentArea} />
                  <polygon points={radarChart.userPolygon} className={styles.radarUserArea} />

                  {radarChart.agentPoints.map((point, index) => (
                    <circle
                      key={`agent-point-${report.scoreDimensions[index]?.id ?? index}`}
                      cx={point.x}
                      cy={point.y}
                      r="4.5"
                      className={styles.radarAgentDot}
                    />
                  ))}

                  {radarChart.userPoints.map((point, index) => (
                    <circle
                      key={`user-point-${report.scoreDimensions[index]?.id ?? index}`}
                      cx={point.x}
                      cy={point.y}
                      r="4.5"
                      className={styles.radarUserDot}
                    />
                  ))}

                  {radarChart.axes.map((axis) => (
                    <text
                      key={`label-${axis.label}`}
                      x={axis.labelX}
                      y={axis.labelY}
                      className={styles.radarAxisLabel}
                      textAnchor={axis.textAnchor}
                    >
                      {axis.label}
                    </text>
                  ))}
                </svg>

                <div className={styles.chartLegend}>
                  <span className={styles.legendItem}>
                    <i className={`${styles.legendDot} ${styles.legendDotUser}`} aria-hidden="true" />
                    你方轮廓
                  </span>
                  <span className={styles.legendItem}>
                    <i className={`${styles.legendDot} ${styles.legendDotAgent}`} aria-hidden="true" />
                    数字人轮廓
                  </span>
                </div>
              </article>

              <article className={`${styles.chartCard} ${styles.notesCardSection}`}>
                <div className={styles.chartHead}>
                  <div>
                    <strong>读图重点</strong>
                  </div>
                </div>

                <div className={styles.chartNotesStack}>
                  <div className={styles.notesGrid}>
                    <article className={styles.noteCard}>
                      <div className={styles.noteTitleRow}>
                        <span>{sixdimSummary.userStrongest.label}</span>
                        <span className={styles.scoreBadge}>{`${sixdimSummary.userStrongest.score.toFixed(1)} / 5.0`}</span>
                      </div>
                      <strong className={styles.noteValue}>{sixdimSummary.userStrongest.name}</strong>
                      <p>{sixdimSummary.userStrongest.explanation}</p>
                    </article>

                    <article className={styles.noteCard}>
                      <div className={styles.noteTitleRow}>
                        <span>{sixdimSummary.userNeedsImprovement.label}</span>
                        <span className={styles.scoreBadge}>{`${sixdimSummary.userNeedsImprovement.score.toFixed(1)} / 5.0`}</span>
                      </div>
                      <strong className={styles.noteValue}>{sixdimSummary.userNeedsImprovement.name}</strong>
                      <p>{sixdimSummary.userNeedsImprovement.explanation}</p>
                    </article>

                    <article className={styles.noteCard}>
                      <div className={styles.noteTitleRow}>
                        <span>{sixdimSummary.agentStrongest.label}</span>
                        <span className={styles.scoreBadge}>{`${sixdimSummary.agentStrongest.score.toFixed(1)} / 5.0`}</span>
                      </div>
                      <strong className={styles.noteValue}>{sixdimSummary.agentStrongest.name}</strong>
                      <p>{sixdimSummary.agentStrongest.explanation}</p>
                    </article>

                    <article className={styles.noteCard}>
                      <div className={styles.noteTitleRow}>
                        <span>{sixdimSummary.agentNeedsImprovement.label}</span>
                        <span className={styles.scoreBadge}>{`${sixdimSummary.agentNeedsImprovement.score.toFixed(1)} / 5.0`}</span>
                      </div>
                      <strong className={styles.noteValue}>{sixdimSummary.agentNeedsImprovement.name}</strong>
                      <p>{sixdimSummary.agentNeedsImprovement.explanation}</p>
                    </article>

                    <article className={`${styles.noteCard} ${styles.noteCardWide}`}>
                      <div className={styles.noteTitleRow}>
                        <span>{sixdimSummary.largestGap.label}</span>
                        <span className={styles.scoreBadge}>{`差距 ${sixdimSummary.largestGap.gap.toFixed(1)} 分`}</span>
                      </div>
                      <strong className={styles.noteValue}>{sixdimSummary.largestGap.name}</strong>
                      <p>{sixdimSummary.largestGap.explanation}</p>
                    </article>
                  </div>
                </div>
              </article>
            </div>
          </section>

          <section className={styles.block}>
            <div className={styles.blockHead}>
              <div>
                <span className={styles.sectionEyebrow}>辩论进程</span>
                <h3>阶段节奏曲线与三阶段总结</h3>
              </div>
            </div>

            <article className={styles.chartCard}>
              <div className={styles.chartHead}>
                <div>
                  <strong>阶段节奏曲线</strong>
                </div>
              </div>

              <div className={styles.chartScroll}>
                <svg
                  className={styles.trendSvg}
                  style={{ width: `${momentumChart.width}px`, minWidth: '100%' }}
                  viewBox={`0 0 ${momentumChart.width} ${momentumChart.height}`}
                  role="img"
                  aria-label="阶段节奏曲线图"
                >
                  {momentumChart.yTicks.map((tick) => (
                    <g key={`tick-${tick.value}`}>
                      <line
                        x1={momentumChart.chartLeft}
                        y1={tick.y}
                        x2={momentumChart.chartRight}
                        y2={tick.y}
                        className={styles.trendGrid}
                      />
                      <text
                        x={momentumChart.chartLeft - 10}
                        y={tick.y + 4}
                        className={styles.trendAxisLabel}
                        textAnchor="end"
                      >
                        {tick.value}
                      </text>
                    </g>
                  ))}

                  {turningPointMarkers.map((marker) => (
                    <line
                      key={`turning-guide-${marker.id}`}
                      x1={marker.x}
                      y1={momentumChart.chartTop}
                      x2={marker.x}
                      y2={momentumChart.chartBottom}
                      className={styles.trendTurningGuide}
                    />
                  ))}

                  {momentumChart.points.map((point) => (
                    <g key={`bar-${point.label}`}>
                      <rect
                        x={point.barX}
                        y={point.barY}
                        width={point.barWidth}
                        height={point.barHeight}
                        rx="18"
                        className={styles.trendHeatBar}
                      />
                      <text
                        x={point.x}
                        y={Math.max(point.barY - 8, momentumChart.chartTop + 10)}
                        className={styles.trendHeatValue}
                        textAnchor="middle"
                      >
                        热度 {point.heatValue}
                      </text>
                    </g>
                  ))}

                  <path d={momentumChart.agentPath} className={styles.trendAgentPath} />
                  <path d={momentumChart.userPath} className={styles.trendUserPath} />

                  {turningPointMarkers.map((marker) => (
                    <g key={`turning-marker-${marker.id}`}>
                      <line
                        x1={marker.x}
                        y1={marker.guideY1}
                        x2={marker.x}
                        y2={marker.guideY2}
                        className={styles.trendTurningStem}
                      />
                      <rect
                        x={marker.labelX}
                        y={marker.labelY}
                        width={marker.labelWidth}
                        height={marker.labelHeight}
                        rx={marker.labelHeight / 2}
                        className={styles.trendTurningBadge}
                      />
                      <text
                        x={marker.labelX + marker.labelWidth / 2}
                        y={marker.labelY + 17}
                        className={styles.trendTurningBadgeLabel}
                        textAnchor="middle"
                      >
                        {marker.markerLabel}
                      </text>
                      <circle cx={marker.x} cy={marker.y} r="7" className={styles.trendTurningDotOuter} />
                      <circle cx={marker.x} cy={marker.y} r="3.2" className={styles.trendTurningDotInner} />
                    </g>
                  ))}

                  {momentumChart.points.map((point) => (
                    <g key={`dots-${point.label}`}>
                      <circle cx={point.x} cy={point.userY} r="5" className={styles.trendUserDot} />
                      <circle cx={point.x} cy={point.agentY} r="5" className={styles.trendAgentDot} />
                      <text
                        x={point.x}
                        y={momentumChart.height - 16}
                        className={styles.trendPhaseLabel}
                        textAnchor="middle"
                      >
                        {point.label}
                      </text>
                    </g>
                  ))}
                </svg>
              </div>

              <div className={styles.chartLegend}>
                <span className={styles.legendItem}>
                  <i className={`${styles.legendDot} ${styles.legendDotHeat}`} aria-hidden="true" />
                  交锋热度
                </span>
                <span className={styles.legendItem}>
                  <i className={`${styles.legendDot} ${styles.legendDotUser}`} aria-hidden="true" />
                  你方节奏
                </span>
                <span className={styles.legendItem}>
                  <i className={`${styles.legendDot} ${styles.legendDotAgent}`} aria-hidden="true" />
                  数字人节奏
                </span>
              </div>
            </article>

            {stageSummaryCards.length > 0 ? (
              <div className={styles.turningPointGrid}>
                {stageSummaryCards.map((summary) => (
                  <article key={summary.id} className={styles.turningPointCard}>
                    <div className={styles.phaseMeta}>
                      <span className={styles.turningPointBadge}>{summary.label}</span>
                    </div>
                    <p>{summary.text}</p>
                  </article>
                ))}
              </div>
            ) : (
              <article className={styles.turningPointEmpty}>
                <strong>当前样本里还没有形成完整阶段总结</strong>
                <p>后端生成完成后，这里会按开篇陈词、自由辩论、总结陈词分别展示 output_stage_summary.json 的结果。</p>
              </article>
            )}
          </section>

          <section className={styles.block}>
            <div className={styles.blockHead}>
              <div>
                <span className={styles.sectionEyebrow}>关键证据区</span>
                <h3>关键轮次复盘</h3>
              </div>
            </div>

            <div className={styles.evidenceStack}>
              {keyRoundReviews.map((item) => (
                <article key={item.id} className={styles.turningPointCard}>
                  <div className={styles.phaseMeta}>
                    <div className={styles.phaseBadgeGroup}>
                      <span className={styles.turningPointBadge}>{item.roundId > 0 ? `第${item.roundId}轮` : '关键轮次'}</span>
                      <span className={styles.reasonBadge}>{keyRoundReasonLabel(item.selectionReason)}</span>
                    </div>
                    <span className={styles.heroTag}>{item.stageLabel}</span>
                  </div>

                  <div className={styles.inlineEvidenceGrid}>
                    <article className={styles.inlineEvidenceCard}>
                      <small>正方发言</small>
                      <p>{item.proSpeech || '当前样本暂无正方摘录。'}</p>
                    </article>
                    <article className={styles.inlineEvidenceCard}>
                      <small>反方发言</small>
                      <p>{item.conSpeech || '当前样本暂无反方摘录。'}</p>
                    </article>
                  </div>

                  <div className={styles.turningPointFacts}>
                    <p>{item.analysis || '当前样本暂无关键轮次复盘。'}</p>
                  </div>
                </article>
              ))}
            </div>
          </section>

          <section className={styles.block}>
            <div className={styles.blockHead}>
              <div>
                <span className={styles.sectionEyebrow}>策略区</span>
                <h3>策略命中与组合</h3>
              </div>
            </div>

            <div className={styles.strategyList}>
              {report.strategies.map((strategy) => {
                const usageDescription = strategy.usageDescription?.trim() || '当前样本暂无策略说明。';

                return (
                  <article key={strategy.id} className={styles.strategyRow}>
                    <div className={styles.strategyHead}>
                      <span>{strategy.contrast}</span>
                      <h3>{strategy.label}</h3>
                    </div>

                    <div className={styles.strategyBars}>
                      <div className={styles.strategyBarGroup}>
                        <div className={styles.strategyMeta}>
                          <strong>你方</strong>
                          <span>{strategy.userCount}</span>
                        </div>
                        <div className={styles.strategyTrack}>
                          <span
                            className={styles.strategyUserFill}
                            style={{ width: `${(strategy.userCount / maxStrategyCount) * 100}%` }}
                          />
                        </div>
                      </div>

                      <div className={styles.strategyBarGroup}>
                        <div className={styles.strategyMeta}>
                          <strong>数字人</strong>
                          <span>{strategy.agentCount}</span>
                        </div>
                        <div className={styles.strategyTrack}>
                          <span
                            className={styles.strategyAgentFill}
                            style={{ width: `${(strategy.agentCount / maxStrategyCount) * 100}%` }}
                          />
                        </div>
                      </div>
                    </div>

                    <div className={styles.strategyUsage}>
                      <span className={styles.sectionLabelBadge}>策略说明</span>
                      <p>{usageDescription}</p>
                    </div>
                  </article>
                );
              })}
            </div>

            <div className={styles.comboCloud}>
              {report.strategyCombos.map((combo) => {
                const size = 92 + (combo.totalCount / maxComboCount) * 44;

                return (
                  <article
                    key={combo.id}
                    className={styles.comboBubble}
                    style={{ width: `${size}px`, height: `${size}px` }}
                  >
                    <strong>{combo.label}</strong>
                    <span>{combo.totalCount} 次共现</span>
                  </article>
                );
              })}
            </div>
          </section>

          <section className={styles.block}>
            <div className={styles.blockHead}>
              <div>
                <span className={styles.sectionEyebrow}>总结与建议区</span>
                <h3>全场总结与针对性提升建议</h3>
              </div>
            </div>

            <div className={styles.coachingLayout}>
              <article className={styles.coachingSummaryCard}>
                <span className={styles.sectionEyebrow}>全场总结</span>
                <strong>{finalSummaryAnalysis.fullSummary || report.summary.overallJudgement}</strong>
              </article>

              <div className={styles.coachingGrid}>
                {finalAdvice.map((item) => (
                  <article key={item.id} className={styles.coachingCard}>
                    <span className={styles.sectionEyebrow}>{item.title}</span>
                    <p>{item.content}</p>
                  </article>
                ))}
              </div>
            </div>
          </section>
        </div>
      </section>
    </div>
  );
}