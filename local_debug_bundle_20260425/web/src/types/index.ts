export type AppMode = 'simulation';

export type DebateStage = 'opening' | 'freeDebate' | 'closing';

export type DebateSide = 'proposition' | 'opposition';

export type SimulationPhase = 'opening' | 'freeDebate' | 'closing' | 'completed';

export type TurnOwner = 'user' | 'agent';

export interface ModelConfig {
  providerName: string;
  modelName: string;
  apiKey: string;
  baseUrl: string;
}

export interface DebateMessage {
  id: string;
  role: TurnOwner;
  stage: DebateStage;
  side?: DebateSide;
  content: string;
  source: 'text' | 'voice';
  createdAt: string;
  status?: 'live' | 'final';
  media?: DebateTurnMedia;
}

export interface DebateBackendHistoryEntry {
  round_index?: number;
  speaker: 'pro' | 'con';
  text: string;
}

export interface DebateOpeningResult {
  [key: string]: unknown;
}

export interface DebateTurnAudioMedia {
  available?: boolean;
  wavUrl?: string | null;
  pcmUrl?: string | null;
  durationSec?: number | null;
  sampleRate?: number | null;
  provider?: string | null;
  voice?: string | null;
  error?: string | null;
}

export interface DebateTurnVideoMedia {
  available?: boolean;
  videoUrl?: string | null;
  durationSec?: number | null;
  sourceAssetUrl?: string | null;
  generated?: boolean;
  ffmpegPath?: string | null;
  error?: string | null;
}

export interface DebateTurnStageMedia {
  speakingVideoUrl?: string | null;
  silentVideoUrl?: string | null;
  speakingVideoLoop?: boolean;
}

export interface DebateTurnMedia {
  audio?: DebateTurnAudioMedia | null;
  video?: DebateTurnVideoMedia | null;
  stage?: DebateTurnStageMedia | null;
  warnings?: string[];
}

export type DebateReportStatus = 'idle' | 'generating' | 'ready' | 'failed';

export interface DebateReportSummary {
  favoredSide: DebateSide;
  overallJudgement: string;
  decisiveShift: string;
  styleTags: string[];
  styleNarrative: string;
  topClashLabels: string[];
}

export interface ReportScoreDimension {
  id: string;
  label: string;
  userScore: number;
  agentScore: number;
  userExplanation?: string;
  agentExplanation?: string;
  insight: string;
}

export interface ReportWinnerTag {
  side: DebateSide;
  label: string;
  text: string;
}

export interface ReportClashSectionItem {
  topic: string;
  pro: string;
  con: string;
}

export interface ReportClashSection {
  id: string;
  title: string;
  items: ReportClashSectionItem[];
}

export interface ReportCoreClaimItem {
  id: string;
  side: DebateSide;
  sideLabel: string;
  stage: DebateStage;
  stageLabel: string;
  claim: string;
}

export interface ReportStylePortrait {
  title: string;
  description: string;
}

export interface ReportDimensionSummaryItem {
  label: string;
  side: DebateSide;
  sideLabel: string;
  name: string;
  score: number;
  explanation: string;
}

export interface ReportLargestGapSummary {
  label: string;
  name: string;
  userScore: number;
  agentScore: number;
  gap: number;
  explanation: string;
}

export interface ReportSixdimSummary {
  userStrongest: ReportDimensionSummaryItem;
  userNeedsImprovement: ReportDimensionSummaryItem;
  agentStrongest: ReportDimensionSummaryItem;
  agentNeedsImprovement: ReportDimensionSummaryItem;
  largestGap: ReportLargestGapSummary;
}

export interface ReportStageSummaryCard {
  id: string;
  stage: 'opening' | 'free_debate' | 'closing';
  label: string;
  text: string;
}

export interface ReportKeyRoundReview {
  id: string;
  roundId: number;
  stage: DebateStage;
  stageLabel: string;
  selectionReason: string;
  proSpeech: string;
  conSpeech: string;
  analysis: string;
}

export interface ReportFinalSummaryAdvice {
  id: string;
  title: string;
  content: string;
}

export interface ReportFinalSummaryAnalysis {
  fullSummary: string;
  focusSide: string;
  advice: ReportFinalSummaryAdvice[];
}

export interface ReportArtifacts {
  outputDir: string;
  inputFile: string;
  modelConfigFile: string;
  debugMode?: string;
  sampleInputFile?: string;
  sampleOutputDir?: string;
  artifacts: Record<string, unknown>;
}

export interface ReportTimelineSegment {
  phase: DebateStage;
  label: string;
  userMomentum: number;
  agentMomentum: number;
  clashHeat: number;
  keyShift: string;
  focusLabels: string[];
  dominantSide: DebateSide | 'balanced';
  clashMetrics: ReportTimelineClashMetric[];
}

export interface ReportTimelineClashMetric {
  clashPointId: string;
  label: string;
  score: number;
}

export interface ReportClashPoint {
  id: string;
  title: string;
  disagreement: string;
  userViewpoint: string;
  agentViewpoint: string;
  evidenceIds: string[];
  takeaway: string;
  heat: number;
  favoredSide: DebateSide | 'balanced';
  phases: DebateStage[];
  summary: string;
}

export interface ReportStrategyMetric {
  id: string;
  label: string;
  userCount: number;
  agentCount: number;
  usageDescription?: string;
  userSummary: string;
  agentSummary: string;
  combinationHint: string;
  contrast: string;
}

export interface ReportStrategyCombo {
  id: string;
  label: string;
  userCount: number;
  agentCount: number;
  totalCount: number;
  explanation: string;
}

export interface ReportEvidenceSnippet {
  id: string;
  phase: DebateStage;
  speaker: TurnOwner;
  side: DebateSide;
  excerpt: string;
  explanation: string;
  clashPointId?: string;
  strategyId?: string;
  impactLabel: string;
}

export interface ReportTurningPoint {
  id: string;
  phase: DebateStage;
  title: string;
  favoredSide: DebateSide | 'balanced';
  fromLabel: string;
  toLabel: string;
  fromUserMomentum: number;
  toUserMomentum: number;
  fromAgentMomentum: number;
  toAgentMomentum: number;
  fromHeat: number;
  toHeat: number;
  fromFocusLabels: string[];
  toFocusLabels: string[];
  trigger: string;
  impact: string;
  evidenceId?: string;
}

export interface ReportProcessMoment {
  id: string;
  phase: DebateStage;
  groupLabel: string;
  label: string;
  roundIndex?: number;
  userMomentum: number;
  agentMomentum: number;
  clashHeat: number;
  dominantSide: DebateSide | 'balanced';
  focusLabels: string[];
  summary: string;
}

export interface ReportPdfMeta {
  filename: string;
  generatedAt: string;
  ready: boolean;
}

export interface DebateReport {
  reportId: string;
  status: Extract<DebateReportStatus, 'ready'>;
  topic: string;
  userSide: DebateSide;
  generatedAt: string;
  summary: DebateReportSummary;
  scoreDimensions: ReportScoreDimension[];
  timeline: ReportTimelineSegment[];
  clashPoints: ReportClashPoint[];
  strategies: ReportStrategyMetric[];
  strategyCombos: ReportStrategyCombo[];
  evidenceSnippets: ReportEvidenceSnippet[];
  turningPoints: ReportTurningPoint[];
  processMoments: ReportProcessMoment[];
  recommendations: string[];
  winnerTag?: ReportWinnerTag;
  reportClashSections?: ReportClashSection[];
  reportCoreClaims?: ReportCoreClaimItem[];
  stylePortrait?: ReportStylePortrait;
  sixdimSummary?: ReportSixdimSummary;
  stageSummaryCards?: ReportStageSummaryCard[];
  keyRoundReviews?: ReportKeyRoundReview[];
  finalSummaryAnalysis?: ReportFinalSummaryAnalysis;
  artifacts?: ReportArtifacts;
  pdf: ReportPdfMeta;
}

export interface DebateReportRequest {
  topic: string;
  userSide: DebateSide;
  messages: DebateMessage[];
  modelConfig: ModelConfig;
}

export interface StageOption {
  id: DebateStage;
  title: string;
  subtitle: string;
  prompt: string;
  cue: string;
}

export interface MatchSetup {
  topic: string;
  userSide: DebateSide;
}

export interface PhaseClock {
  phase: SimulationPhase;
  activeSide: DebateSide;
  remainingMs: number;
}

export interface FreeDebateBank {
  propositionMs: number;
  oppositionMs: number;
}

export interface SimulationSessionState {
  setup: MatchSetup;
  phase: SimulationPhase;
  activeSide: DebateSide;
  activeOwner: TurnOwner;
  freeDebateBank: FreeDebateBank;
  isMicOpen: boolean;
  isCameraEnabled: boolean;
}

export interface SimulationTurnRequest {
  topic: string;
  phase: Exclude<SimulationPhase, 'completed'>;
  speakerSide: DebateSide;
  owner: TurnOwner;
  userSide: DebateSide;
  sessionId: string;
  previousMessages: DebateMessage[];
  remainingMs: number;
  isEndgameFreeDebateTurn?: boolean;
  modelConfig: ModelConfig;
  openingResult?: DebateOpeningResult | null;
}

export interface SimulationTurnResult {
  message: DebateMessage;
  openingResult?: DebateOpeningResult | null;
}
