export type AppMode = 'simulation' | 'report';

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
}

export interface ReportAnalysis {
  markdown: string;
  summary: string;
  strengths: string[];
  weaknesses: string[];
  tactics: string[];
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
  previousMessages: DebateMessage[];
  remainingMs: number;
  modelConfig: ModelConfig;
}
