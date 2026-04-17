import { FormEvent, startTransition, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { DebateReportPanel } from '../components/DebateReportPanel';
import { useAppContext } from '../context/AppContext';
import { useCameraPreview } from '../hooks/useCameraPreview';
import { useSpeechRecognition } from '../hooks/useSpeechRecognition';
import {
  downloadDebateReportPdf,
  generateDebateReport,
  pollDebateReport
} from '../services/reportService';
import { simulateDebateTurn } from '../services/simulationService';
import {
  DebateMessage,
  DebateReport,
  DebateReportRequest,
  DebateReportStatus,
  DebateSide,
  MatchSetup,
  SimulationPhase,
  SimulationSessionState,
  TurnOwner
} from '../types';
import { createId } from '../utils/id';
import { openPermissionSettings } from '../utils/openPermissionSettings';
import styles from './SimulationPage.module.css';

const ROUND_DURATIONS = {
  opening: 3 * 60 * 1000,
  freeDebate: 4 * 60 * 1000,
  closing: 3 * 60 * 1000
} as const;

const SIDE_LABELS: Record<DebateSide, string> = {
  proposition: '正方',
  opposition: '反方'
};

const PHASE_LABELS: Record<SimulationPhase, string> = {
  opening: '开篇陈词',
  freeDebate: '自由辩论',
  closing: '总结陈词',
  completed: '本场结束'
};

const OWNER_LABELS: Record<TurnOwner, string> = {
  user: '你',
  agent: '数字人'
};

const AVATAR_STATE_LABELS = {
  idle: '待命',
  listening: '聆听',
  thinking: '思考中',
  speaking: '发言中'
} as const;

const MIC_STATE_LABELS = {
  idle: '待命',
  arming: '麦克风预热',
  listening: '正在收音',
  blocked: '收音被阻止',
  error: '收音异常'
} as const;

const TIMER_TICK_MS = 1000;
const ACTION_COOLDOWN_MS = 400;

type ActiveSimulationPhase = Exclude<SimulationPhase, 'completed'>;
type PauseState = 'none' | 'prestart' | 'confirmDialog';
type PendingAction = 'restart' | 'backToSetup' | 'exit' | null;

interface RunningSimulationState extends SimulationSessionState {
  remainingMs: number;
  turnIndex: number;
}

interface AgentStreamState {
  fullText: string;
  pointer: number;
  stepSize: number;
  turnIndex: number;
  message: DebateMessage;
}

interface ConfirmDialogState {
  action: Exclude<PendingAction, null>;
  title: string;
  description: string;
  confirmLabel: string;
}

function getOppositeSide(side: DebateSide): DebateSide {
  return side === 'proposition' ? 'opposition' : 'proposition';
}

function getSideTimeKey(side: DebateSide) {
  return side === 'proposition' ? 'propositionMs' : 'oppositionMs';
}

function getOwnerForSide(userSide: DebateSide, side: DebateSide): TurnOwner {
  return userSide === side ? 'user' : 'agent';
}

function formatClock(ms: number) {
  const totalSeconds = Math.max(0, Math.ceil(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;

  return `${minutes}:${seconds.toString().padStart(2, '0')}`;
}

async function requestMicrophonePermission() {
  const isSupported =
    typeof window !== 'undefined' &&
    window.isSecureContext &&
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices) &&
    typeof navigator.mediaDevices.getUserMedia === 'function';

  if (!isSupported) {
    return {
      ok: false,
      message:
        typeof window !== 'undefined' && !window.isSecureContext
          ? '当前页面不是安全上下文，无法申请麦克风权限'
          : '当前浏览器环境不支持麦克风授权'
    };
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: true,
      video: false
    });

    stream.getTracks().forEach((track) => {
      track.stop();
    });

    return {
      ok: true,
      message: ''
    };
  } catch (error) {
    if (error instanceof DOMException) {
      switch (error.name) {
        case 'NotAllowedError':
        case 'PermissionDeniedError': {
          try {
            const permissionStatus = await navigator.permissions.query({
              name: 'microphone' as PermissionName
            });

            if (permissionStatus.state === 'denied') {
              openPermissionSettings('麦克风');
            }
          } catch {
            openPermissionSettings('麦克风');
          }

          return {
            ok: false,
            message: '未获得麦克风授权，无法进入模拟，请在浏览器设置中重置权限后重试'
          };
        }
        case 'NotFoundError':
        case 'DevicesNotFoundError':
          return {
            ok: false,
            message: '未检测到可用麦克风，无法进入模拟'
          };
        case 'NotReadableError':
        case 'TrackStartError':
          return {
            ok: false,
            message: '麦克风可能正被其他应用占用，请释放后重试'
          };
        case 'SecurityError':
          return {
            ok: false,
            message: '当前页面不是安全上下文，无法申请麦克风权限'
          };
        default:
          return {
            ok: false,
            message: error.message || '麦克风授权失败，请重试'
          };
      }
    }

    return {
      ok: false,
      message: '麦克风授权失败，请重试'
    };
  }
}

function createRunningState(
  setup: MatchSetup,
  phase: ActiveSimulationPhase,
  activeSide: DebateSide,
  freeDebateBank: RunningSimulationState['freeDebateBank'],
  turnIndex: number,
  isCameraEnabled: boolean
): RunningSimulationState {
  const activeOwner = getOwnerForSide(setup.userSide, activeSide);

  return {
    setup,
    phase,
    activeSide,
    activeOwner,
    freeDebateBank,
    isMicOpen: activeOwner === 'user',
    isCameraEnabled,
    remainingMs:
      phase === 'freeDebate' ? freeDebateBank[getSideTimeKey(activeSide)] : ROUND_DURATIONS[phase],
    turnIndex
  };
}

function buildNextTurnState(
  current: RunningSimulationState,
  isCameraEnabled: boolean
): RunningSimulationState | null {
  if (current.phase === 'opening') {
    if (current.activeSide === 'proposition') {
      return createRunningState(
        current.setup,
        'opening',
        'opposition',
        current.freeDebateBank,
        current.turnIndex + 1,
        isCameraEnabled
      );
    }

    return createRunningState(
      current.setup,
      'freeDebate',
      'proposition',
      current.freeDebateBank,
      current.turnIndex + 1,
      isCameraEnabled
    );
  }

  if (current.phase === 'freeDebate') {
    const oppositeSide = getOppositeSide(current.activeSide);
    const currentBank = current.freeDebateBank[getSideTimeKey(current.activeSide)];
    const oppositeBank = current.freeDebateBank[getSideTimeKey(oppositeSide)];

    if (currentBank <= 0 && oppositeBank <= 0) {
      return createRunningState(
        current.setup,
        'closing',
        'opposition',
        current.freeDebateBank,
        current.turnIndex + 1,
        isCameraEnabled
      );
    }

    if (oppositeBank > 0) {
      return createRunningState(
        current.setup,
        'freeDebate',
        oppositeSide,
        current.freeDebateBank,
        current.turnIndex + 1,
        isCameraEnabled
      );
    }

    return createRunningState(
      current.setup,
      'closing',
      'opposition',
      current.freeDebateBank,
      current.turnIndex + 1,
      isCameraEnabled
    );
  }

  if (current.activeSide === 'opposition') {
    return createRunningState(
      current.setup,
      'closing',
      'proposition',
      current.freeDebateBank,
      current.turnIndex + 1,
      isCameraEnabled
    );
  }

  return null;
}

export function SimulationPage() {
  const navigate = useNavigate();
  const {
    state: { modelConfig },
    dispatch
  } = useAppContext();
  const {
    videoRef,
    isSupported: isCameraSupported,
    isEnabled: isCameraEnabled,
    videoReady,
    error: cameraError,
    permissionState: cameraPermissionState,
    statusText: cameraStatusText,
    enableCamera,
    disableCamera
  } = useCameraPreview();
  const {
    supportState,
    runtimeState: micRuntimeState,
    isListening,
    needsManualResume,
    transcriptSnapshot,
    error: speechError,
    startListening,
    stopListening,
    resetTranscript
  } = useSpeechRecognition();

  const [setupDraft, setSetupDraft] = useState<MatchSetup>({
    topic: '',
    userSide: 'proposition'
  });
  const [setupError, setSetupError] = useState('');
  const [setupNotice, setSetupNotice] = useState('');
  const [isAuthorizing, setIsAuthorizing] = useState(false);
  const [runtimeError, setRuntimeError] = useState('');
  const [messages, setMessages] = useState<DebateMessage[]>([]);
  const [session, setSession] = useState<RunningSimulationState | null>(null);
  const [pauseState, setPauseState] = useState<PauseState>('none');
  const [liveAgentTranscript, setLiveAgentTranscript] = useState('');
  const [avatarState, setAvatarState] = useState<'idle' | 'listening' | 'thinking' | 'speaking'>(
    'idle'
  );
  const [confirmDialog, setConfirmDialog] = useState<ConfirmDialogState | null>(null);
  const [reportStatus, setReportStatus] = useState<DebateReportStatus>('idle');
  const [reportData, setReportData] = useState<DebateReport | null>(null);
  const [reportError, setReportError] = useState('');
  const [isReportViewOpen, setIsReportViewOpen] = useState(false);
  const [isReportModalOpen, setIsReportModalOpen] = useState(false);
  const [isReportDownloading, setIsReportDownloading] = useState(false);

  const pendingTimeoutsRef = useRef<number[]>([]);
  const sessionRef = useRef<RunningSimulationState | null>(null);
  const cameraEnabledRef = useRef(isCameraEnabled);
  const isTransitioningRef = useRef(false);
  const chatStreamRef = useRef<HTMLDivElement | null>(null);
  const shouldStickChatRef = useRef(true);
  const actionLockRef = useRef<Record<string, number>>({});
  const actionInFlightRef = useRef<Set<string>>(new Set());
  const pauseStateRef = useRef<PauseState>('none');
  const resumeUserTurnRef = useRef(false);
  const agentStreamStateRef = useRef<AgentStreamState | null>(null);
  const agentRequestTurnRef = useRef<number | null>(null);
  const reportJobIdRef = useRef<string | null>(null);
  const reportGenerationTokenRef = useRef(0);
  const reportCompletionKeyRef = useRef<string | null>(null);
  const skipNextUserAutoStartRef = useRef(false);
  const userListenKickAtRef = useRef(0);

  useEffect(() => {
    dispatch({ type: 'setMode', payload: 'simulation' });
  }, [dispatch]);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  useEffect(() => {
    pauseStateRef.current = pauseState;
  }, [pauseState]);

  useEffect(() => {
    cameraEnabledRef.current = isCameraEnabled;
    setSession((current) =>
      current
        ? {
          ...current,
          isCameraEnabled
        }
        : current
    );
  }, [isCameraEnabled]);

  useEffect(() => {
    setSession((current) =>
      current
        ? {
          ...current,
          isMicOpen: current.activeOwner === 'user' && isListening
        }
        : current
    );
  }, [isListening]);

  useEffect(() => {
    const chatStream = chatStreamRef.current;

    if (!chatStream || !shouldStickChatRef.current) {
      return;
    }

    chatStream.scrollTop = chatStream.scrollHeight;
  }, [messages, liveAgentTranscript, transcriptSnapshot]);

  useEffect(() => {
    if (!session || session.phase === 'completed' || pauseState !== 'none') {
      return;
    }

    const intervalId = window.setInterval(() => {
      setSession((current) => {
        if (!current || current.phase === 'completed') {
          return current;
        }

        const nextRemainingMs = Math.max(current.remainingMs - TIMER_TICK_MS, 0);

        if (current.phase !== 'freeDebate') {
          return {
            ...current,
            remainingMs: nextRemainingMs
          };
        }

        const timeKey = getSideTimeKey(current.activeSide);

        return {
          ...current,
          remainingMs: nextRemainingMs,
          freeDebateBank: {
            ...current.freeDebateBank,
            [timeKey]: Math.max(current.freeDebateBank[timeKey] - TIMER_TICK_MS, 0)
          }
        };
      });
    }, TIMER_TICK_MS);

    return () => {
      window.clearInterval(intervalId);
    };
  }, [session?.turnIndex, session?.phase, pauseState]);

  useEffect(() => {
    if (!session || session.phase === 'completed' || pauseState !== 'none') {
      return;
    }

    clearPendingTimeouts();
    setRuntimeError('');

    if (session.activeOwner === 'user') {
      setAvatarState('listening');
      setLiveAgentTranscript('');

      if (supportState === 'unsupported') {
        setRuntimeError('当前浏览器不支持 Web Speech API，请使用最新版 Edge 或 Chrome');
        return;
      }

      const shouldResume = resumeUserTurnRef.current;
      resumeUserTurnRef.current = false;

      if (skipNextUserAutoStartRef.current) {
        skipNextUserAutoStartRef.current = false;
        return;
      }

      if (!shouldResume) {
        resetTranscript();
      }

      queueTimeout(() => {
        void startListening({
          autoRestart: true,
          clearTranscript: !shouldResume
        });
      }, 140);
      return;
    }

    void runAgentTurn(session);
  }, [session?.turnIndex, pauseState, supportState]);

  useEffect(() => {
    if (
      !session ||
      session.phase === 'completed' ||
      session.activeOwner !== 'user' ||
      pauseState !== 'none' ||
      supportState === 'unsupported' ||
      isListening ||
      micRuntimeState === 'blocked' ||
      micRuntimeState === 'error'
    ) {
      return;
    }

    const elapsed = Date.now() - userListenKickAtRef.current;
    const delayMs = elapsed >= 640 ? 180 : 640 - elapsed;

    const timeoutId = window.setTimeout(() => {
      userListenKickAtRef.current = Date.now();
      void startListening({
        autoRestart: true,
        clearTranscript: false
      });
    }, delayMs);

    return () => {
      window.clearTimeout(timeoutId);
    };
  }, [session?.turnIndex, session?.activeOwner, session?.phase, pauseState, supportState, isListening, micRuntimeState]);

  useEffect(() => {
    if (
      !session ||
      session.phase === 'completed' ||
      session.remainingMs > 0 ||
      isTransitioningRef.current ||
      pauseState !== 'none'
    ) {
      return;
    }

    if (session.activeOwner === 'user') {
      finalizeUserTurn();
      return;
    }

    finalizeAgentTurn(true);
  }, [session?.remainingMs, session?.activeOwner, session?.phase, liveAgentTranscript, pauseState]);

  useEffect(() => {
    if (!session || session.phase !== 'completed' || !messages.length || reportStatus !== 'idle') {
      return;
    }

    const completionKey = `${session.setup.topic}:${session.setup.userSide}:${messages.length}:${messages[messages.length - 1]?.id ?? 'none'
      }`;

    if (reportCompletionKeyRef.current === completionKey) {
      return;
    }

    reportCompletionKeyRef.current = completionKey;

    const token = reportGenerationTokenRef.current;
    const request = buildReportRequest(session);

    setReportStatus('generating');
    setReportError('');
    setIsReportModalOpen(true);

    void (async () => {
      try {
        const job = await generateDebateReport(request);

        if (token !== reportGenerationTokenRef.current) {
          return;
        }

        reportJobIdRef.current = job.reportId;

        const result = await pollDebateReport(job.reportId);

        if (token !== reportGenerationTokenRef.current) {
          return;
        }

        if (result.status === 'ready' && result.report) {
          setReportData(result.report);
          setReportStatus('ready');
          return;
        }

        setReportStatus('failed');
        setReportError(result.error || '分析报告生成失败');
      } catch (error) {
        if (token !== reportGenerationTokenRef.current) {
          return;
        }

        setReportStatus('failed');
        setReportError(error instanceof Error ? error.message : '分析报告生成失败');
      }
    })();
  }, [messages, reportStatus, session, modelConfig]);

  useEffect(() => {
    return () => {
      clearPendingTimeouts();
      stopListening();
    };
  }, [stopListening]);

  function clearPendingTimeouts() {
    pendingTimeoutsRef.current.forEach((timeoutId) => {
      window.clearTimeout(timeoutId);
    });
    pendingTimeoutsRef.current = [];
  }

  function queueTimeout(callback: () => void, delay: number) {
    const timeoutId = window.setTimeout(callback, delay);
    pendingTimeoutsRef.current.push(timeoutId);
  }

  function runGuarded(actionKey: string, handler: () => void | Promise<void>) {
    const now = Date.now();
    const lastTriggerAt = actionLockRef.current[actionKey] ?? 0;

    if (actionInFlightRef.current.has(actionKey) || now - lastTriggerAt < ACTION_COOLDOWN_MS) {
      return;
    }

    actionLockRef.current[actionKey] = now;

    try {
      const result = handler();

      if (result && typeof (result as Promise<unknown>).then === 'function') {
        actionInFlightRef.current.add(actionKey);
        void (result as Promise<unknown>).finally(() => {
          actionInFlightRef.current.delete(actionKey);
        });
      }
    } catch (error) {
      throw error;
    }
  }

  function resetReportState() {
    reportGenerationTokenRef.current += 1;
    reportJobIdRef.current = null;
    reportCompletionKeyRef.current = null;
    setReportStatus('idle');
    setReportData(null);
    setReportError('');
    setIsReportViewOpen(false);
    setIsReportModalOpen(false);
    setIsReportDownloading(false);
  }

  function buildReportRequest(completedSession: RunningSimulationState): DebateReportRequest {
    return {
      topic: completedSession.setup.topic,
      userSide: completedSession.setup.userSide,
      messages: messages.filter((message) => message.status !== 'live'),
      modelConfig
    };
  }

  function resetSimulationState() {
    clearPendingTimeouts();
    stopListening();
    disableCamera();
    resetTranscript();
    setLiveAgentTranscript('');
    setMessages([]);
    setRuntimeError('');
    setSetupNotice('');
    setIsAuthorizing(false);
    setPauseState('none');
    setConfirmDialog(null);
    setAvatarState('idle');
    setSession(null);
    resetReportState();
    shouldStickChatRef.current = true;
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    userListenKickAtRef.current = 0;
  }

  function startMatch(setup: MatchSetup) {
    const initialBank = {
      propositionMs: ROUND_DURATIONS.freeDebate,
      oppositionMs: ROUND_DURATIONS.freeDebate
    };

    clearPendingTimeouts();
    stopListening();
    resetTranscript();
    setMessages([]);
    setLiveAgentTranscript('');
    setRuntimeError('');
    setSetupError('');
    setConfirmDialog(null);
    setAvatarState('idle');
    resetReportState();
    shouldStickChatRef.current = true;
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    userListenKickAtRef.current = 0;
    setPauseState('prestart');
    setSession(
      createRunningState(setup, 'opening', 'proposition', initialBank, 1, cameraEnabledRef.current)
    );
  }

  function completeMatch() {
    clearPendingTimeouts();
    stopListening();
    resetTranscript();
    setLiveAgentTranscript('');
    setConfirmDialog(null);
    setPauseState('none');
    setAvatarState('idle');
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    setSession((current) =>
      current
        ? {
          ...current,
          phase: 'completed',
          remainingMs: 0,
          isMicOpen: false
        }
        : current
    );
  }

  function advanceToNextTurn() {
    const current = sessionRef.current;

    if (!current) {
      return;
    }

    isTransitioningRef.current = true;
    clearPendingTimeouts();
    stopListening();
    resetTranscript();
    setLiveAgentTranscript('');
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;

    const nextTurn = buildNextTurnState(current, cameraEnabledRef.current);

    if (!nextTurn) {
      completeMatch();
      window.setTimeout(() => {
        isTransitioningRef.current = false;
      }, 0);
      return;
    }

    setAvatarState(nextTurn.activeOwner === 'user' ? 'listening' : 'thinking');
    setSession(nextTurn);

    window.setTimeout(() => {
      isTransitioningRef.current = false;
    }, 0);
  }

  function finalizeUserTurn() {
    const current = sessionRef.current;

    if (
      !current ||
      current.phase === 'completed' ||
      current.activeOwner !== 'user' ||
      pauseStateRef.current !== 'none'
    ) {
      return;
    }

    const currentStage: ActiveSimulationPhase = current.phase;
    const nextContent = transcriptSnapshot.trim() || '（本轮未识别到清晰语音内容）';

    setMessages((previous) => [
      ...previous,
      {
        id: createId('user'),
        role: 'user',
        side: current.activeSide,
        stage: currentStage,
        content: nextContent,
        source: 'voice',
        createdAt: new Date().toISOString(),
        status: 'final'
      }
    ]);

    advanceToNextTurn();
  }

  function finalizeAgentTurn(force = false) {
    const current = sessionRef.current;

    if (
      !current ||
      current.phase === 'completed' ||
      current.activeOwner !== 'agent' ||
      pauseStateRef.current !== 'none'
    ) {
      return;
    }

    const currentStage: ActiveSimulationPhase = current.phase;

    if (force && liveAgentTranscript.trim()) {
      setMessages((previous) => [
        ...previous,
        {
          id: createId('agent'),
          role: 'agent',
          side: current.activeSide,
          stage: currentStage,
          content: liveAgentTranscript.trim(),
          source: 'text',
          createdAt: new Date().toISOString(),
          status: 'final'
        }
      ]);
    }

    advanceToNextTurn();
  }

  function streamAgentTurn(turnState: RunningSimulationState, initialDelay = 180) {
    const streamState = agentStreamStateRef.current;

    if (!streamState || streamState.turnIndex !== turnState.turnIndex) {
      return;
    }

    setAvatarState('speaking');

    const streamChunk = () => {
      const currentStream = agentStreamStateRef.current;

      if (
        !currentStream ||
        currentStream.turnIndex !== turnState.turnIndex ||
        sessionRef.current?.turnIndex !== turnState.turnIndex ||
        pauseStateRef.current !== 'none'
      ) {
        return;
      }

      const nextPointer = Math.min(
        currentStream.pointer + currentStream.stepSize,
        currentStream.fullText.length
      );

      agentStreamStateRef.current = {
        ...currentStream,
        pointer: nextPointer
      };
      setLiveAgentTranscript(currentStream.fullText.slice(0, nextPointer));

      if (nextPointer < currentStream.fullText.length) {
        queueTimeout(streamChunk, 40);
        return;
      }

      setMessages((previous) => [...previous, currentStream.message]);
      setLiveAgentTranscript('');
      agentStreamStateRef.current = null;
      setAvatarState('idle');
      queueTimeout(() => {
        advanceToNextTurn();
      }, 420);
    };

    queueTimeout(streamChunk, initialDelay);
  }

  async function runAgentTurn(turnState: RunningSimulationState) {
    if (turnState.phase === 'completed' || pauseStateRef.current !== 'none') {
      return;
    }

    const existingStream = agentStreamStateRef.current;

    if (existingStream && existingStream.turnIndex === turnState.turnIndex) {
      streamAgentTurn(turnState, existingStream.pointer > 0 ? 40 : 180);
      return;
    }

    if (agentRequestTurnRef.current === turnState.turnIndex) {
      return;
    }

    setAvatarState('thinking');
    setLiveAgentTranscript('');
    agentRequestTurnRef.current = turnState.turnIndex;

    try {
      const message = await simulateDebateTurn({
        topic: turnState.setup.topic,
        phase: turnState.phase,
        speakerSide: turnState.activeSide,
        owner: 'agent',
        previousMessages: messages,
        remainingMs: turnState.remainingMs,
        modelConfig
      });

      if (sessionRef.current?.turnIndex !== turnState.turnIndex) {
        if (agentRequestTurnRef.current === turnState.turnIndex) {
          agentRequestTurnRef.current = null;
        }
        return;
      }

      const fullText = message.content.trim();
      const totalSteps = Math.max(fullText.length, 1);
      const streamDuration = Math.min(Math.max(fullText.length * 26, 2600), 7600);
      const stepSize = Math.max(1, Math.ceil(totalSteps / (streamDuration / 40)));

      agentStreamStateRef.current = {
        fullText,
        pointer: 0,
        stepSize,
        turnIndex: turnState.turnIndex,
        message: {
          ...message,
          content: fullText
        }
      };
      agentRequestTurnRef.current = null;

      if (pauseStateRef.current !== 'none') {
        return;
      }

      streamAgentTurn(turnState);
    } catch (agentError) {
      if (sessionRef.current?.turnIndex !== turnState.turnIndex) {
        if (agentRequestTurnRef.current === turnState.turnIndex) {
          agentRequestTurnRef.current = null;
        }
        return;
      }

      agentStreamStateRef.current = null;
      agentRequestTurnRef.current = null;
      setRuntimeError(agentError instanceof Error ? agentError.message : '数字人回合生成失败');
      setAvatarState('idle');
      queueTimeout(() => {
        advanceToNextTurn();
      }, 560);
    }
  }

  async function handleSetupSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!setupDraft.topic.trim()) {
      setSetupError('请先输入辩题');
      return;
    }

    if (supportState === 'unsupported') {
      setSetupError('当前浏览器不支持语音识别，无法进入全真模拟');
      return;
    }

    setIsAuthorizing(true);
    setSetupError('');
    setSetupNotice('请先允许麦克风权限，允许后会继续请求摄像头权限');

    try {
      const micPermission = await requestMicrophonePermission();

      if (!micPermission.ok) {
        setSetupError(micPermission.message);
        return;
      }

      let cameraAuthorized = isCameraEnabled;

      if (!cameraAuthorized) {
        cameraAuthorized = await enableCamera();
      }

      if (!cameraAuthorized) {
        setSetupNotice('摄像头未授权，你仍可进入模拟，并在左侧继续尝试开启摄像头');
      }

      startMatch({
        topic: setupDraft.topic.trim(),
        userSide: setupDraft.userSide
      });
    } finally {
      setIsAuthorizing(false);
    }
  }

  function handleExitSimulation() {
    resetSimulationState();
    navigate('/');
  }

  async function handleDownloadReport() {
    const activeReportId = reportData?.reportId ?? reportJobIdRef.current;

    if (!activeReportId || reportStatus !== 'ready') {
      return;
    }

    setIsReportDownloading(true);

    try {
      await downloadDebateReportPdf(activeReportId);
    } catch (error) {
      setReportError(error instanceof Error ? error.message : '报告导出失败');
    } finally {
      setIsReportDownloading(false);
    }
  }

  function promptRuntimeAction(action: Exclude<PendingAction, null>) {
    if (!session) {
      return;
    }

    if (session.phase === 'completed' || pauseState === 'prestart') {
      if (action === 'restart') {
        startMatch(session.setup);
        return;
      }

      if (action === 'backToSetup') {
        resetSimulationState();
        return;
      }

      handleExitSimulation();
      return;
    }

    if (session.activeOwner === 'user') {
      resumeUserTurnRef.current = true;
    }

    clearPendingTimeouts();
    stopListening();
    const dialogMap: Record<Exclude<PendingAction, null>, ConfirmDialogState> = {
      restart: {
        action: 'restart',
        title: '重新开始本场',
        description: '当前进度会被清空，并从本场设定重新开始',
        confirmLabel: '重新开始'
      },
      backToSetup: {
        action: 'backToSetup',
        title: '返回设定',
        description: '当前辩论会暂停并退出到设定层，辩题与持方会保留',
        confirmLabel: '返回设定'
      },
      exit: {
        action: 'exit',
        title: '退出模拟',
        description: '当前辩论进度会被清空，并返回首页',
        confirmLabel: '退出模拟'
      }
    };

    setConfirmDialog(dialogMap[action]);
    setPauseState('confirmDialog');
  }

  function cancelPendingAction() {
    setConfirmDialog(null);
    setPauseState('none');
  }

  function confirmPendingAction() {
    if (!confirmDialog) {
      return;
    }

    const nextAction = confirmDialog.action;
    setConfirmDialog(null);
    resumeUserTurnRef.current = false;
    setPauseState('none');

    if (nextAction === 'restart' && sessionRef.current) {
      startMatch(sessionRef.current.setup);
      return;
    }

    if (nextAction === 'backToSetup') {
      resetSimulationState();
      return;
    }

    handleExitSimulation();
  }

  function handleChatScroll() {
    const chatStream = chatStreamRef.current;

    if (!chatStream) {
      return;
    }

    const distanceToBottom = chatStream.scrollHeight - chatStream.clientHeight - chatStream.scrollTop;
    shouldStickChatRef.current = distanceToBottom < 48;
  }

  const isPrestart = pauseState === 'prestart';
  const isDialogPaused = pauseState === 'confirmDialog';
  const isUserTurn = Boolean(
    session && session.phase !== 'completed' && session.activeOwner === 'user' && pauseState === 'none'
  );
  const isFreeDebate = session?.phase === 'freeDebate';
  const liveUserTranscript = isUserTurn ? transcriptSnapshot.trim() : '';
  const oppositeRemainingMs = session
    ? session.freeDebateBank[getSideTimeKey(getOppositeSide(session.activeSide))]
    : 0;
  const endSpeechLabel =
    isFreeDebate && oppositeRemainingMs <= 0 ? '结束自由辩论' : '结束发言';
  const agentSideText = session
    ? SIDE_LABELS[getOppositeSide(session.setup.userSide)]
    : SIDE_LABELS[getOppositeSide(setupDraft.userSide)];
  const freeDebateText = session
    ? `正 ${formatClock(session.freeDebateBank.propositionMs)} · 反 ${formatClock(
      session.freeDebateBank.oppositionMs
    )}`
    : `正 ${formatClock(ROUND_DURATIONS.freeDebate)} · 反 ${formatClock(
      ROUND_DURATIONS.freeDebate
    )}`;
  const cameraStatusDetail = useMemo(() => {
    if (cameraPermissionState === 'granted' && videoReady) {
      return '画面已接入';
    }

    if (cameraPermissionState === 'denied') {
      return '站点权限被拒绝';
    }

    if (cameraPermissionState === 'blocked') {
      return '系统或环境阻止';
    }

    return cameraStatusText;
  }, [cameraPermissionState, cameraStatusText, videoReady]);
  const showManualResume = isUserTurn && needsManualResume && pauseState === 'none';
  const canRestart = Boolean(session && pauseState !== 'prestart');
  const canReturnToSetup = Boolean(session && pauseState !== 'confirmDialog');
  const showBankPlaceholder = Boolean(session) && !isPrestart;
  const isCompleted = session?.phase === 'completed';
  const reportStatusText =
    reportStatus === 'generating'
      ? '分析报告正在生成中'
      : reportStatus === 'ready'
        ? '分析报告已就绪'
        : reportStatus === 'failed'
          ? reportError || '分析报告生成失败'
          : '辩论结束后会自动生成分析报告';
  const reportActionLabel =
    reportStatus === 'generating'
      ? '报告生成中'
      : reportStatus === 'ready'
        ? '查看报告'
        : reportStatus === 'failed'
          ? '报告生成失败'
          : '等待报告';

  return (
    <div className={styles.shell}>
      {!session ? (
        <section className={styles.setupOverlay}>
          <div className={styles.setupNav}>
            <button
              className={styles.topGhostButton}
              type="button"
              onClick={() => {
                runGuarded('setup-exit', () => {
                  handleExitSimulation();
                });
              }}
            >
              退出模拟
            </button>
          </div>

          <form
            className={styles.setupCard}
            onSubmit={(event) => {
              runGuarded('setup-submit', async () => {
                await handleSetupSubmit(event);
              });
            }}
          >
            <div className={styles.setupHeader}>
              <h1 className={styles.setupTitle}>进入沉浸式辩论对战</h1>
            </div>

            <label className="field">
              <span className={styles.formLabel}>辩题</span>
              <input
                className="input"
                type="text"
                value={setupDraft.topic}
                onChange={(event) =>
                  setSetupDraft((current) => ({
                    ...current,
                    topic: event.target.value
                  }))
                }
                placeholder="例如 金钱是不是万能的"
              />
            </label>

            <div className={styles.sidePicker}>
              <span className={styles.formLabel}>你的持方</span>
              <div className={styles.sideOptions}>
                {(['proposition', 'opposition'] as DebateSide[]).map((side) => (
                  <button
                    key={side}
                    className={`${styles.sideOption} ${setupDraft.userSide === side ? styles.sideOptionActive : ''
                      }`}
                    type="button"
                    onClick={() => {
                      runGuarded(`pick-side-${side}`, () => {
                        setSetupDraft((current) => ({
                          ...current,
                          userSide: side
                        }));
                      });
                    }}
                  >
                    {SIDE_LABELS[side]}
                  </button>
                ))}
              </div>
            </div>

            {setupError && <p className={styles.inlineError}>{setupError}</p>}
            {!setupError && setupNotice && <p className={styles.setupHint}>{setupNotice}</p>}

            <div className={styles.setupActions}>
              <button className="buttonPrimary" type="submit" disabled={isAuthorizing}>
                {isAuthorizing ? '等待设备授权...' : '开始本场'}
              </button>
            </div>
          </form>
        </section>
      ) : (
        <>
          <header className={styles.matchBar}>
            <div className={styles.barLeft}>
              <div className={styles.barActionStack}>
                <button
                  className="buttonGhost"
                  type="button"
                  onClick={() => {
                    runGuarded('prompt-exit', () => {
                      promptRuntimeAction('exit');
                    });
                  }}
                >
                  退出模拟
                </button>
                <button
                  className="buttonGhost"
                  type="button"
                  disabled={!canReturnToSetup}
                  onClick={() => {
                    runGuarded('prompt-back-setup', () => {
                      promptRuntimeAction('backToSetup');
                    });
                  }}
                >
                  返回设定
                </button>
                <button
                  className="buttonGhost"
                  type="button"
                  disabled={!canRestart}
                  onClick={() => {
                    runGuarded('prompt-restart', () => {
                      promptRuntimeAction('restart');
                    });
                  }}
                >
                  重新开始
                </button>
              </div>
            </div>

            <div className={styles.barCenter}>
              {isPrestart ? (
                <button
                  className="buttonPrimary"
                  type="button"
                  onClick={() => {
                    runGuarded('start-debate', async () => {
                      setRuntimeError('');
                      let startedFromGesture = false;

                      if (session.activeOwner === 'user' && supportState !== 'unsupported') {
                        startedFromGesture = await startListening({
                          autoRestart: true,
                          clearTranscript: true
                        });
                      }

                      skipNextUserAutoStartRef.current = startedFromGesture;
                      setPauseState('none');
                      setAvatarState(session.activeOwner === 'user' ? 'listening' : 'thinking');
                    });
                  }}
                >
                  开始辩论
                </button>
              ) : (
                <div className={styles.centerClock}>
                  <div className={styles.centerTopic}>
                    <strong className={styles.topicText}>{session.setup.topic}</strong>
                  </div>
                  <div className={styles.centerTrack}>
                    <span
                      className={`${styles.sideBadge} ${session.activeSide === 'proposition' ? styles.sideBadgeActiveProposition : ''
                        }`}
                    >
                      正方
                    </span>
                    <div className={styles.clockStack}>
                      <span className={styles.phaseLabel}>{PHASE_LABELS[session.phase]}</span>
                      <strong className={styles.clockValue}>{formatClock(session.remainingMs)}</strong>
                      <span
                        className={`${styles.bankInline} ${!showBankPlaceholder || !isFreeDebate ? styles.bankInlineHidden : ''
                          }`}
                      >
                        {freeDebateText}
                      </span>
                    </div>
                    <span
                      className={`${styles.sideBadge} ${session.activeSide === 'opposition' ? styles.sideBadgeActiveOpposition : ''
                        }`}
                    >
                      反方
                    </span>
                  </div>
                </div>
              )}
            </div>

            <div className={styles.barSpacer} aria-hidden="true" />
          </header>

          <section className={styles.board}>
            <section className={styles.cameraColumn}>
              <div className={styles.columnHead}>
                <div>
                  <h2 className={styles.columnTitle}>用户镜头</h2>
                </div>
                <span className={styles.statusPill}>{cameraStatusDetail}</span>
              </div>

              <div className={styles.videoFrame}>
                <video ref={videoRef} className={styles.video} autoPlay muted playsInline />
                {(!isCameraEnabled || !videoReady) && (
                  <div className={styles.videoOverlay}>
                    <span className={styles.videoMark}>CAM</span>
                  </div>
                )}
              </div>

              <div className={styles.controlRow}>
                {!isCameraEnabled ? (
                  <button
                    className="buttonGhost"
                    type="button"
                    disabled={!isCameraSupported || isDialogPaused}
                    onClick={() => {
                      runGuarded('camera-enable', async () => {
                        await enableCamera();
                      });
                    }}
                  >
                    开启摄像头
                  </button>
                ) : (
                  <button
                    className="buttonGhost"
                    type="button"
                    disabled={isDialogPaused}
                    onClick={() => {
                      runGuarded('camera-disable', () => {
                        disableCamera();
                      });
                    }}
                  >
                    关闭摄像头
                  </button>
                )}
                <span className={styles.secondaryText}>{cameraStatusText}</span>
              </div>

              {cameraError && <p className={styles.inlineError}>{cameraError}</p>}
            </section>

            <section className={styles.chatColumn}>
              <div className={styles.columnHead}>
                <div>
                  <h2 className={styles.columnTitle}>实时对话</h2>
                </div>
                <div className={styles.chatStatus}>
                  <span className={styles.statusPill}>{MIC_STATE_LABELS[micRuntimeState]}</span>
                </div>
              </div>

              <div className={styles.chatStream} ref={chatStreamRef} onScroll={handleChatScroll}>
                {messages.map((message) => (
                  <article
                    key={message.id}
                    className={`${styles.chatBubble} ${message.role === 'user' ? styles.chatBubbleUser : styles.chatBubbleAgent
                      }`}
                  >
                    <div className={styles.chatMeta}>
                      <span>{OWNER_LABELS[message.role]}</span>
                      <span>{SIDE_LABELS[message.side ?? session.setup.userSide]}</span>
                      <span>{PHASE_LABELS[message.stage]}</span>
                    </div>
                    <p>{message.content}</p>
                  </article>
                ))}

                {Boolean(session.activeOwner === 'user' && session.phase !== 'completed') && (
                  <article className={`${styles.chatBubble} ${styles.chatBubbleUser} ${styles.chatBubbleLive}`}>
                    <div className={styles.chatMeta}>
                      <span>你</span>
                      <span>{SIDE_LABELS[session.setup.userSide]}</span>
                      <span>实时转写</span>
                    </div>
                    <p>
                      {liveUserTranscript ||
                        (isDialogPaused
                          ? '已暂停当前回合'
                          : isListening
                            ? '...'
                            : '等待语音输入')}
                    </p>
                  </article>
                )}

                {session.activeOwner === 'agent' && avatarState === 'thinking' && !liveAgentTranscript && (
                  <article className={`${styles.chatBubble} ${styles.chatBubbleAgent} ${styles.chatBubbleLive}`}>
                    <div className={styles.chatMeta}>
                      <span>数字人</span>
                      <span>{SIDE_LABELS[session.activeSide]}</span>
                      <span>组织论点中</span>
                    </div>
                    <p>{isDialogPaused ? '已暂停当前回合' : '...'}</p>
                  </article>
                )}

                {session.activeOwner === 'agent' && liveAgentTranscript && (
                  <article className={`${styles.chatBubble} ${styles.chatBubbleAgent} ${styles.chatBubbleLive}`}>
                    <div className={styles.chatMeta}>
                      <span>数字人</span>
                      <span>{SIDE_LABELS[session.activeSide]}</span>
                      <span>实时生成</span>
                    </div>
                    <p>{liveAgentTranscript}</p>
                  </article>
                )}
              </div>

              <div className={styles.controlRow}>
                <button
                  className="buttonPrimary"
                  type="button"
                  disabled={!isUserTurn}
                  onClick={() => {
                    runGuarded('end-speech', () => {
                      finalizeUserTurn();
                    });
                  }}
                >
                  {endSpeechLabel}
                </button>

                {showManualResume && (
                  <button
                    className="buttonGhost"
                    type="button"
                    onClick={() => {
                      runGuarded('resume-listening', async () => {
                        await startListening({
                          autoRestart: true,
                          clearTranscript: false
                        });
                      });
                    }}
                  >
                    继续收音
                  </button>
                )}

                <div className={styles.controlGroupTrailing}>
                  {isCompleted && (
                    <>
                      <button
                        className="buttonGhost"
                        type="button"
                        disabled={reportStatus !== 'ready'}
                        onClick={() => {
                          runGuarded('open-report-view', () => {
                            if (reportStatus !== 'ready') {
                              return;
                            }

                            startTransition(() => {
                              setIsReportViewOpen(true);
                            });
                          });
                        }}
                      >
                        {reportActionLabel}
                      </button>
                      <button
                        className="buttonPrimary"
                        type="button"
                        disabled={reportStatus !== 'ready' || isReportDownloading}
                        onClick={() => {
                          runGuarded('download-report', async () => {
                            await handleDownloadReport();
                          });
                        }}
                      >
                        {isReportDownloading ? '导出中' : '导出PDF报告'}
                      </button>
                    </>
                  )}
                </div>
              </div>

              <div className={styles.statusStack}>
                {(speechError || runtimeError) && (
                  <p className={styles.inlineError}>{speechError || runtimeError}</p>
                )}
                {isCompleted && <p className={styles.setupHint}>{reportStatusText}</p>}
              </div>
            </section>

            <section className={styles.avatarColumn}>
              <div className={styles.columnHead}>
                <div>
                  <h2 className={styles.columnTitle}>数字人舞台</h2>
                </div>
                <span className={styles.statusPill}>{AVATAR_STATE_LABELS[avatarState]}</span>
              </div>

              <div className={styles.avatarStage}>
                <div
                  className={`${styles.avatarGlow} ${styles[`avatarGlow${avatarState[0].toUpperCase()}${avatarState.slice(1)}`]
                    }`}
                />
                <div className={styles.avatarShell}>
                  <div className={styles.avatarFace} />
                </div>
              </div>

              <div className={styles.avatarMeta}>
                <span>{agentSideText}</span>
                <span>{AVATAR_STATE_LABELS[avatarState]}</span>
                <span>{modelConfig.modelName || 'Mock Engine'}</span>
              </div>

              <div className={styles.todoList}>
                <span>TODO(api): 数字人动作与表情驱动</span>
                <span>TODO(api): TTS 与口型同步</span>
                <span>TODO(api): 流式对话返回</span>
              </div>
            </section>
          </section>

          {confirmDialog && (
            <section className={styles.completedOverlay}>
              <div className={styles.completedCard}>
                <span className={styles.setupTag}>已暂停</span>
                <h2 className={styles.completedTitle}>{confirmDialog.title}</h2>
                <p className={styles.completedCopy}>{confirmDialog.description}</p>
                <div className={styles.controlRow}>
                  <button
                    className="buttonPrimary"
                    type="button"
                    onClick={() => {
                      runGuarded('confirm-dialog', () => {
                        confirmPendingAction();
                      });
                    }}
                  >
                    {confirmDialog.confirmLabel}
                  </button>
                  <button
                    className="buttonGhost"
                    type="button"
                    onClick={() => {
                      runGuarded('cancel-dialog', () => {
                        cancelPendingAction();
                      });
                    }}
                  >
                    取消
                  </button>
                </div>
              </div>
            </section>
          )}

          {isReportModalOpen && (
            <section className={styles.completedOverlay}>
              <div className={styles.completedCard}>
                <span className={styles.setupTag}>
                  {reportStatus === 'ready'
                    ? '报告已就绪'
                    : reportStatus === 'failed'
                      ? '报告生成失败'
                      : '报告生成中'}
                </span>
                <h2 className={styles.completedTitle}>
                  {reportStatus === 'ready'
                    ? '赛后分析已经准备完成'
                    : reportStatus === 'failed'
                      ? '这次报告没有成功生成'
                      : '正在整理这场辩论的复盘报告'}
                </h2>
                <p className={styles.completedCopy}>
                  {reportStatus === 'ready'
                    ? '你可以直接查看报告，或导出这场辩论的 PDF 报告'
                    : reportStatus === 'failed'
                      ? reportError || '请稍后重新开始一场模拟再试'
                      : '你可以先关闭弹窗继续查看辩论过程，报告就绪后页面会保留查看和下载入口'}
                </p>
                <div className={styles.controlRow}>
                  {reportStatus === 'ready' && (
                    <>
                      <button
                        className="buttonPrimary"
                        type="button"
                        onClick={() => {
                          runGuarded('modal-open-report', () => {
                            setIsReportModalOpen(false);
                            startTransition(() => {
                              setIsReportViewOpen(true);
                            });
                          });
                        }}
                      >
                        查看报告
                      </button>
                      <button
                        className="buttonPrimary"
                        type="button"
                        disabled={isReportDownloading}
                        onClick={() => {
                          runGuarded('modal-download-report', async () => {
                            await handleDownloadReport();
                          });
                        }}
                      >
                        {isReportDownloading ? '导出中' : '导出PDF报告'}
                      </button>
                    </>
                  )}
                  <button
                    className={reportStatus === 'ready' ? 'buttonGhost' : 'buttonPrimary'}
                    type="button"
                    onClick={() => {
                      runGuarded('close-report-modal', () => {
                        setIsReportModalOpen(false);
                      });
                    }}
                  >
                    {reportStatus === 'generating' ? '关闭弹窗' : '关闭'}
                  </button>
                </div>
              </div>
            </section>
          )}

          {isReportViewOpen && reportData && (
            <DebateReportPanel
              report={reportData}
              isDownloading={isReportDownloading}
              onClose={() => {
                runGuarded('close-report-view', () => {
                  setIsReportViewOpen(false);
                });
              }}
              onDownload={() => {
                runGuarded('panel-download-report', async () => {
                  await handleDownloadReport();
                });
              }}
            />
          )}
        </>
      )}
    </div>
  );
}
