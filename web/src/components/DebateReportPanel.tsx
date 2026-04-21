import { DebateReport, DebateReportStatus, DebateSide } from '../types';
import {
  createMomentumChartModel,
  createMomentumTurningPointMarkers,
  createRadarChartModel
} from '../utils/reportCharts';
import {
  buildReportCoachingBuckets,
  buildReportCoreClaims,
  buildReportHighlightEvidence,
  buildReportPhaseSummaries,
  buildReportStyleProfiles,
  buildReportTurningPointHighlights,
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

  const maxStrategyCount = report.strategies.reduce(
    (maxCount, strategy) => Math.max(maxCount, strategy.userCount, strategy.agentCount),
    1
  );
  const maxComboCount = report.strategyCombos.reduce(
    (maxCount, combo) => Math.max(maxCount, combo.totalCount),
    1
  );
  const primaryClash = report.clashPoints[0];
  const radarChart = createRadarChartModel(report.scoreDimensions);
  const momentumChart = createMomentumChartModel(report.processMoments);
  const coreClaims = buildReportCoreClaims(report);
  const styleProfiles = buildReportStyleProfiles(report);
  const turningPointHighlights = buildReportTurningPointHighlights(report);
  const phaseSummaries = buildReportPhaseSummaries(report);
  const turningPointMarkers = createMomentumTurningPointMarkers(momentumChart, turningPointHighlights);
  const highlightEvidence = buildReportHighlightEvidence(report);
  const coachingBuckets = buildReportCoachingBuckets(report);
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

        <section className={styles.summaryGrid}>
          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>整体概览</span>
            <strong>{reportSideOutcome(report.summary.favoredSide)}</strong>
            <p>{report.summary.styleNarrative}</p>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>交锋焦点</span>
            <strong>{primaryClash?.title.replace('之争', '') ?? '待补充'}</strong>
            <p>{primaryClash?.summary ?? '这里展示整场辩论过程中交锋最集中的核心 clash point。'}</p>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>核心主张</span>
            <strong>{`围绕“${coreClaims.focusLabel}”的双方主张`}</strong>
            <div className={styles.claimStack}>
              <article className={styles.claimCard}>
                <small>你方核心主张</small>
                <p>{coreClaims.userClaim}</p>
              </article>
              <article className={styles.claimCard}>
                <small>数字人核心主张</small>
                <p>{coreClaims.agentClaim}</p>
              </article>
            </div>
          </article>

          <article className={styles.summaryCard}>
            <span className={styles.sectionEyebrow}>风格画像</span>
            <strong>双方风格分区</strong>
            <div className={styles.profileSplit}>
              {styleProfiles.map((profile) => (
                <article key={profile.title} className={styles.profileCard}>
                  <small>{profile.title}</small>
                  <div className={styles.focusPills}>
                    {profile.labels.map((label) => (
                      <span key={`${profile.title}-${label}`} className={styles.focusPill}>
                        {label}
                      </span>
                    ))}
                  </div>
                </article>
              ))}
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
                  <span>柱体表示交锋热度，折线表示双方在开篇、自由辩各轮和总结阶段的控场力度，图中已标出转折点X</span>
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

            {phaseSummaries.length > 0 ? (
              <div className={styles.turningPointGrid}>
                {phaseSummaries.map((summary) => (
                  <article key={summary.id} className={styles.turningPointCard}>
                    <div className={styles.phaseMeta}>
                      <span className={styles.turningPointBadge}>{summary.label}</span>
                      <span className={styles.heroTag}>{reportSideOutcome(summary.favoredSide)}</span>
                    </div>
                    <small className={styles.turningPointRange}>{summary.eyebrow}</small>
                    <strong>{summary.title}</strong>
                    <div className={styles.turningPointFacts}>
                      <p>{summary.heatShiftLabel}</p>
                      <p>{summary.focusShiftLabel}</p>
                    </div>
                    <small>{summary.explanation}</small>
                  </article>
                ))}
              </div>
            ) : (
              <article className={styles.turningPointEmpty}>
                <strong>当前样本里还没有形成完整阶段总结</strong>
                <p>补充更多回合内容后，这里会按开篇陈词、自由辩论、总结陈词分别给出阶段复盘。</p>
              </article>
            )}
          </section>

          <section className={styles.block}>
            <div className={styles.blockHead}>
              <div>
                <span className={styles.sectionEyebrow}>关键证据区</span>
                <h3>关键转折证据</h3>
              </div>
            </div>

            <div className={styles.highlightEvidenceGrid}>
              {highlightEvidence.map((item) => (
                <article key={item.id} className={styles.evidenceCard}>
                  <div className={styles.evidenceMeta}>
                    <span>{item.impactLabel}</span>
                    <span>
                      {reportPhaseLabel(item.phase)} · {reportSideLabel(item.side)}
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
                <span className={styles.sectionEyebrow}>策略区</span>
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
                <span className={styles.sectionEyebrow}>总结与建议区</span>
                <h3>全场总结与针对性提升建议</h3>
              </div>
            </div>

            <div className={styles.coachingLayout}>
              <article className={styles.coachingSummaryCard}>
                <span className={styles.sectionEyebrow}>全场总结</span>
                <strong>{report.summary.overallJudgement}</strong>
                <p>{report.summary.decisiveShift}</p>
              </article>

              <div className={styles.coachingGrid}>
                {coachingBuckets.map((bucket) => (
                  <article key={bucket.id} className={styles.coachingCard}>
                    <span className={styles.sectionEyebrow}>{bucket.title}</span>
                    <ul className={styles.bucketList}>
                      {bucket.items.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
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