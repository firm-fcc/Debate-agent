import { DebateReport, DebateSide, ReportEvidenceSnippet } from '../types';
import { createMomentumChartModel, createRadarChartModel } from '../utils/reportCharts';
import styles from './DebateReportPanel.module.css';

interface DebateReportPanelProps {
  report: DebateReport;
  isDownloading: boolean;
  onClose: () => void;
  onDownload: () => void | Promise<void>;
}

const SIDE_LABELS: Record<DebateSide, string> = {
  proposition: '正方',
  opposition: '反方'
};

const PHASE_LABELS = {
  opening: '开篇陈词',
  freeDebate: '自由辩论',
  closing: '总结陈词'
} as const;

function formatGeneratedAt(value: string) {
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

function sideOutcome(side: DebateSide | 'balanced') {
  return side === 'balanced' ? '双方拉锯' : `${SIDE_LABELS[side]}占优`;
}

function getHeatStyle(score: number) {
  const warmAlpha = Math.min(0.14 + score / 135, 0.9);
  const coolAlpha = Math.min(0.06 + score / 260, 0.42);

  return {
    background: `linear-gradient(180deg, rgba(255, 143, 96, ${warmAlpha}), rgba(91, 163, 255, ${coolAlpha}))`
  };
}

export function DebateReportPanel({
  report,
  isDownloading,
  onClose,
  onDownload
}: DebateReportPanelProps) {
  const evidenceById = new Map(report.evidenceSnippets.map((item) => [item.id, item]));
  const maxStrategyCount = report.strategies.reduce(
    (maxCount, strategy) => Math.max(maxCount, strategy.userCount, strategy.agentCount),
    1
  );
  const maxComboCount = report.strategyCombos.reduce(
    (maxCount, combo) => Math.max(maxCount, combo.totalCount),
    1
  );
  const primaryTurningPoint = report.turningPoints[0];
  const radarChart = createRadarChartModel(report.scoreDimensions);
  const momentumChart = createMomentumChartModel(report.timeline);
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
  const hottestSegment = [...report.timeline].sort((left, right) => right.clashHeat - left.clashHeat)[0];
  const widestGapSegment = [...report.timeline].sort(
    (left, right) =>
      Math.abs(right.userMomentum - right.agentMomentum) -
      Math.abs(left.userMomentum - left.agentMomentum)
  )[0];

  return (
    <div className={styles.overlay}>
      <section className={styles.panel}>
        <header className={styles.hero}>
          <div>
            <div className={styles.heroMeta}>
              <span className={styles.heroTag}>赛后分析</span>
              <span className={styles.heroTag}>用户持方 {SIDE_LABELS[report.userSide]}</span>
              <span className={styles.heroTag}>{formatGeneratedAt(report.generatedAt)}</span>
            </div>
            <h2 className={styles.title}>{report.topic}</h2>
            <p className={styles.summary}>{report.summary.overallJudgement}</p>
          </div>

          <div className={styles.heroActions}>
            <button className="buttonGhost" type="button" onClick={onClose}>
              关闭报告
            </button>
            <button className="buttonPrimary" type="button" disabled={isDownloading} onClick={onDownload}>
              {isDownloading ? '正在导出PDF报告' : '导出PDF报告'}
            </button>
          </div>
        </header>

        <section className={styles.summaryGrid}>
          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>整体概览</span>
            <strong>{sideOutcome(report.summary.favoredSide)}</strong>
            <p>{report.summary.styleNarrative}</p>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>交锋焦点</span>
            <strong>最关键的 3 个交锋点</strong>
            <div className={styles.focusPills}>
              {report.summary.topClashLabels.map((label) => (
                <span key={label} className={styles.focusPill}>
                  {label}
                </span>
              ))}
            </div>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>关键转折</span>
            <strong>{primaryTurningPoint?.title ?? '关键转折待补充'}</strong>
            <p>{report.summary.decisiveShift}</p>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>风格画像</span>
            <strong>这场辩论的策略画像</strong>
            <div className={styles.focusPills}>
              {report.summary.styleTags.map((tag) => (
                <span key={tag} className={styles.focusPill}>
                  {tag}
                </span>
              ))}
            </div>
          </article>
        </section>

        <div className={styles.layout}>
          <div className={styles.column}>
            <section className={styles.block}>
              <div className={styles.blockHead}>
                <div>
                  <span className={styles.sectionEyebrow}>能力对比</span>
                  <h3>六维能力雷达与分项解读</h3>
                </div>
              </div>

              <div className={styles.chartGrid}>
                <article className={styles.chartCard}>
                  <div className={styles.chartHead}>
                    <div>
                      <strong>六维能力雷达图</strong>
                      <span>越接近外圈，说明该维度表现越稳定</span>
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

                <article className={styles.chartCard}>
                  <div className={styles.chartHead}>
                    <div>
                      <strong>读图重点</strong>
                      <span>先看最强点，再看最需要补练的位置</span>
                    </div>
                  </div>

                  <div className={styles.chartNotesStack}>
                    <article className={styles.noteCard}>
                      <span>你方最强维度</span>
                      <strong className={styles.noteValue}>{userStrongestDimension?.label ?? '待补充'}</strong>
                      <p>{userStrongestDimension?.insight ?? '当前样本还不足以形成稳定判断。'}</p>
                    </article>

                    <article className={styles.noteCard}>
                      <span>数字人最强维度</span>
                      <strong className={styles.noteValue}>{agentStrongestDimension?.label ?? '待补充'}</strong>
                      <p>{agentStrongestDimension?.insight ?? '当前样本还不足以形成稳定判断。'}</p>
                    </article>

                    <article className={styles.noteCard}>
                      <span>最胶着维度</span>
                      <strong className={styles.noteValue}>{closestDimension?.label ?? '待补充'}</strong>
                      <p>
                        {closestDimension
                          ? `你方 ${closestDimension.userScore} 分，数字人 ${closestDimension.agentScore} 分，说明这一维度最接近真实拉锯。`
                          : '当前样本还不足以形成稳定判断。'}
                      </p>
                    </article>
                  </div>
                </article>
              </div>

              <div className={styles.dimensionList}>
                {report.scoreDimensions.map((dimension) => (
                  <article key={dimension.id} className={styles.dimensionRow}>
                    <div className={styles.dimensionHead}>
                      <strong>{dimension.label}</strong>
                      <span>{dimension.insight}</span>
                    </div>

                    <div className={styles.dimensionBars}>
                      <div className={styles.dimensionMetric}>
                        <span>
                          <strong>你方</strong>
                          <span>{dimension.userScore}</span>
                        </span>
                        <div className={styles.dimensionTrack}>
                          <span
                            className={styles.dimensionUserFill}
                            style={{ width: `${dimension.userScore}%` }}
                          />
                        </div>
                      </div>

                      <div className={styles.dimensionMetric}>
                        <span>
                          <strong>数字人</strong>
                          <span>{dimension.agentScore}</span>
                        </span>
                        <div className={styles.dimensionTrack}>
                          <span
                            className={styles.dimensionAgentFill}
                            style={{ width: `${dimension.agentScore}%` }}
                          />
                        </div>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </section>

            <section className={styles.block}>
              <div className={styles.blockHead}>
                <div>
                  <span className={styles.sectionEyebrow}>过程演化</span>
                  <h3>阶段节奏曲线与热度矩阵</h3>
                </div>
              </div>

              <article className={styles.chartCard}>
                <div className={styles.chartHead}>
                  <div>
                    <strong>阶段节奏曲线</strong>
                    <span>柱体表示交锋热度，折线表示双方在该阶段的控场力度</span>
                  </div>
                </div>

                <svg
                  className={styles.trendSvg}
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

                  {momentumChart.points.map((point) => (
                    <g key={`dots-${point.label}`}>
                      <circle cx={point.x} cy={point.userY} r="5" className={styles.trendUserDot} />
                      <circle cx={point.x} cy={point.agentY} r="5" className={styles.trendAgentDot} />
                      <text x={point.x} y={momentumChart.height - 16} className={styles.trendPhaseLabel} textAnchor="middle">
                        {point.label}
                      </text>
                    </g>
                  ))}
                </svg>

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

              <div className={styles.chartNotes}>
                <article className={styles.noteCard}>
                  <span>最热阶段</span>
                  <strong className={styles.noteValue}>{hottestSegment?.label ?? '待补充'}</strong>
                  <p>
                    {hottestSegment
                      ? `${hottestSegment.clashHeat} 点热度，对应的焦点主要落在 ${hottestSegment.focusLabels.join('、') || '节奏切换'
                      }。`
                      : '当前样本还不足以形成稳定判断。'}
                  </p>
                </article>

                <article className={styles.noteCard}>
                  <span>控场差距最大</span>
                  <strong className={styles.noteValue}>{widestGapSegment?.label ?? '待补充'}</strong>
                  <p>
                    {widestGapSegment
                      ? `${sideOutcome(widestGapSegment.dominantSide)}，说明这一段最能看出谁在主动组织攻防。`
                      : '当前样本还不足以形成稳定判断。'}
                  </p>
                </article>

                <article className={styles.noteCard}>
                  <span>过程提示</span>
                  <strong className={styles.noteValue}>先看曲线，再看矩阵</strong>
                  <p>先用曲线判断节奏变化，再用热度矩阵定位到底是哪一个交锋点把局势推高。</p>
                </article>
              </div>

              <div className={styles.phaseCardGrid}>
                {report.timeline.map((segment) => (
                  <article key={segment.phase} className={styles.phaseCard}>
                    <div className={styles.phaseMeta}>
                      <span className={styles.sectionEyebrow}>{PHASE_LABELS[segment.phase]}</span>
                      <span className={styles.heroTag}>{sideOutcome(segment.dominantSide)}</span>
                    </div>
                    <strong>{segment.clashHeat} 热度</strong>
                    <p>{segment.keyShift}</p>
                    <div className={styles.focusPills}>
                      {(segment.focusLabels.length > 0 ? segment.focusLabels : ['未形成单点爆发']).map(
                        (label) => (
                          <span key={`${segment.phase}-${label}`} className={styles.focusPill}>
                            {label}
                          </span>
                        )
                      )}
                    </div>
                  </article>
                ))}
              </div>

              <div className={styles.heatTable}>
                {report.clashPoints.map((clashPoint) => (
                  <article key={clashPoint.id} className={styles.heatRow}>
                    <div className={styles.heatLabelCell}>
                      <strong className={styles.heatLabelTitle}>{clashPoint.title}</strong>
                      <span>{clashPoint.summary}</span>
                    </div>

                    <div className={styles.heatMetricGrid}>
                      {report.timeline.map((segment) => {
                        const score =
                          segment.clashMetrics.find((metric) => metric.clashPointId === clashPoint.id)
                            ?.score ?? 0;

                        return (
                          <div
                            key={`${clashPoint.id}-${segment.phase}`}
                            className={styles.heatMetricCell}
                            style={score > 0 ? getHeatStyle(score) : undefined}
                          >
                            <span className={styles.heatMetricLabel}>{PHASE_LABELS[segment.phase]}</span>
                            <span className={styles.heatMetricValue}>{score}</span>
                          </div>
                        );
                      })}
                    </div>
                  </article>
                ))}
              </div>
            </section>

            <section className={styles.block}>
              <div className={styles.blockHead}>
                <div>
                  <span className={styles.sectionEyebrow}>核心交锋</span>
                  <h3>核心交锋点</h3>
                </div>
              </div>

              <div className={styles.clashList}>
                {report.clashPoints.map((clashPoint, index) => {
                  const relatedEvidence = clashPoint.evidenceIds
                    .map((evidenceId) => evidenceById.get(evidenceId))
                    .filter((item): item is ReportEvidenceSnippet => Boolean(item));

                  return (
                    <details key={clashPoint.id} className={styles.clashCard} open={index === 0}>
                      <summary className={styles.clashSummary}>
                        <div>
                          <div className={styles.heroMeta}>
                            <span className={styles.heroTag}>{sideOutcome(clashPoint.favoredSide)}</span>
                            <span className={styles.heroTag}>热度 {clashPoint.heat}</span>
                            <span className={styles.heroTag}>
                              {clashPoint.phases.map((phase) => PHASE_LABELS[phase]).join(' / ')}
                            </span>
                          </div>
                          <h3>{clashPoint.title}</h3>
                          <p>{clashPoint.summary}</p>
                        </div>
                        <span className={styles.expandLabel}>展开细看</span>
                      </summary>

                      <div className={styles.clashBody}>
                        <div className={styles.clashColumns}>
                          <article className={styles.inlineEvidenceCard}>
                            <small className={styles.inlineEvidenceMeta}>你方立场</small>
                            <p>{clashPoint.userViewpoint}</p>
                          </article>

                          <article className={styles.inlineEvidenceCard}>
                            <small className={styles.inlineEvidenceMeta}>数字人立场</small>
                            <p>{clashPoint.agentViewpoint}</p>
                          </article>
                        </div>

                        {relatedEvidence.length > 0 && (
                          <div className={styles.inlineEvidenceGrid}>
                            {relatedEvidence.map((item) => (
                              <article key={item.id} className={styles.inlineEvidenceCard}>
                                <small className={styles.inlineEvidenceMeta}>{item.impactLabel}</small>
                                <p>{item.excerpt}</p>
                              </article>
                            ))}
                          </div>
                        )}

                        <p className={styles.clashTakeaway}>复盘建议：{clashPoint.takeaway}</p>
                      </div>
                    </details>
                  );
                })}
              </div>
            </section>
          </div>

          <div className={styles.column}>
            <section className={styles.block}>
              <div className={styles.blockHead}>
                <div>
                  <span className={styles.sectionEyebrow}>转折复盘</span>
                  <h3>关键转折点</h3>
                </div>
              </div>

              <div className={styles.timelineNotes}>
                {report.turningPoints.map((turningPoint) => (
                  <article key={turningPoint.id} className={styles.timelineNote}>
                    <div className={styles.strategyHead}>
                      <span>
                        {PHASE_LABELS[turningPoint.phase]} · {sideOutcome(turningPoint.favoredSide)}
                      </span>
                      <h3>{turningPoint.title}</h3>
                    </div>
                    <p>{turningPoint.trigger}</p>
                    <p>{turningPoint.impact}</p>
                  </article>
                ))}
              </div>
            </section>

            <section className={styles.block}>
              <div className={styles.blockHead}>
                <div>
                  <span className={styles.sectionEyebrow}>策略使用</span>
                  <h3>策略对比与组合</h3>
                </div>
              </div>

              <div className={styles.strategyList}>
                {report.strategies.map((strategy) => (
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
                        <p>{strategy.userSummary}</p>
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
                        <p>{strategy.agentSummary}</p>
                      </div>
                    </div>

                    <p>{strategy.combinationHint}</p>
                  </article>
                ))}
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
                  <span className={styles.sectionEyebrow}>关键证据</span>
                  <h3>关键回合证据</h3>
                </div>
              </div>

              <div className={styles.evidenceGrid}>
                {report.evidenceSnippets.map((item) => (
                  <article key={item.id} className={styles.evidenceCard}>
                    <div className={styles.evidenceMeta}>
                      <span>{item.impactLabel}</span>
                      <span>
                        {PHASE_LABELS[item.phase]} · {SIDE_LABELS[item.side]}
                      </span>
                    </div>
                    <p>{item.excerpt}</p>
                    <small>{item.explanation}</small>
                  </article>
                ))}
              </div>
            </section>

            <section className={styles.block}>
              <div className={styles.blockHead}>
                <div>
                  <span className={styles.sectionEyebrow}>训练建议</span>
                  <h3>下一轮训练建议</h3>
                </div>
              </div>

              <ol className={styles.recommendationList}>
                {report.recommendations.map((recommendation) => (
                  <li key={recommendation}>{recommendation}</li>
                ))}
              </ol>
            </section>
          </div>
        </div>
      </section>
    </div>
  );
}