import { FormEvent, Suspense, lazy, startTransition, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { useAppContext } from '../context/AppContext';
import { useAudioRecorder } from '../hooks/useAudioRecorder';
import { useCameraPreview } from '../hooks/useCameraPreview';
import { useSpeechRecognition } from '../hooks/useSpeechRecognition';
import { simulateDebateTurn, transcribeUserAudio } from '../services/simulationService';
import {
  DebateMessage,
  DebateOpeningResult,
  DebateReport,
  DebateReportRequest,
  DebateReportStatus,
  DebateSide,
  DebateTurnMedia,
  MatchSetup,
  SimulationPhase,
  SimulationSessionState,
  TurnOwner
} from '../types';
import { createId } from '../utils/id';
import { openPermissionSettings } from '../utils/openPermissionSettings';
import styles from './SimulationPage.module.css';

const DebateReportPanel = lazy(async () => {
  const module = await import('../components/DebateReportPanel');
  return { default: module.DebateReportPanel };
});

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
const AGENT_AUDIO_READY_TIMEOUT_MS = 1_800;
const FALLBACK_SILENT_VIDEO_URL = '/avatar-assets/dalisilent.mp4';
const FALLBACK_SPEAKING_VIDEO_URL = '/avatar-assets/dalispeaking.mp4';
const SILENT_AUDIO_DATA_URL =
  'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAESsAACJWAAACABAAZGF0YQAAAAA=';
const BENIGN_MEDIA_ERROR_PATTERNS = [
  /paused to save power/i,
  /background media/i,
  /interrupted by a call to pause/i,
  /the play\(\) request was interrupted/i
];

type ActiveSimulationPhase = Exclude<SimulationPhase, 'completed'>;
type AvatarState = 'idle' | 'listening' | 'thinking' | 'speaking';
type AvatarVideoMode = 'silent' | 'speaking';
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
  startedAt: number;
  durationMs: number;
  turnIndex: number;
  message: DebateMessage;
}

interface ConfirmDialogState {
  action: Exclude<PendingAction, null>;
  title: string;
  description: string;
  confirmLabel: string;
}

interface BackendSessionState {
  sessionId: string;
  openingResult: DebateOpeningResult | null;
}

type BackendTranscriptionState = 'idle' | 'recording' | 'transcribing';

async function loadReportService() {
  return import('../services/reportService');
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

function createFallbackAgentMedia(): DebateTurnMedia {
  return {
    stage: {
      silentVideoUrl: FALLBACK_SILENT_VIDEO_URL,
      speakingVideoUrl: FALLBACK_SPEAKING_VIDEO_URL,
      speakingVideoLoop: true
    },
    video: {
      available: true,
      videoUrl: FALLBACK_SPEAKING_VIDEO_URL,
      sourceAssetUrl: FALLBACK_SPEAKING_VIDEO_URL,
      generated: false
    }
  };
}

function resolveSilentVideoUrl(media?: DebateTurnMedia | null) {
  return media?.stage?.silentVideoUrl || media?.video?.sourceAssetUrl || FALLBACK_SILENT_VIDEO_URL;
}

function resolveSpeakingVideoUrl(media?: DebateTurnMedia | null) {
  return media?.stage?.speakingVideoUrl || media?.video?.videoUrl || FALLBACK_SPEAKING_VIDEO_URL;
}

function resolveSpeakingAudioUrl(media?: DebateTurnMedia | null) {
  return media?.audio?.wavUrl || null;
}

function getMeaningfulMediaError(error: unknown) {
  const message = error instanceof Error ? error.message.trim() : '';

  if (!message) {
    return '';
  }

  if (BENIGN_MEDIA_ERROR_PATTERNS.some((pattern) => pattern.test(message))) {
    return '';
  }

  return message;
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
    isSupported: isRecorderSupported,
    isRecording: isRecorderRecording,
    error: recorderError,
    startRecording,
    stopRecording,
    abortRecording
  } = useAudioRecorder();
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
  const [backendSession, setBackendSession] = useState<BackendSessionState | null>(null);
  const [backendTranscriptionState, setBackendTranscriptionState] =
    useState<BackendTranscriptionState>('idle');
  const [session, setSession] = useState<RunningSimulationState | null>(null);
  const [pauseState, setPauseState] = useState<PauseState>('none');
  const [liveAgentTranscript, setLiveAgentTranscript] = useState('');
  const [avatarState, setAvatarState] = useState<AvatarState>('idle');
  const [activeAgentMedia, setActiveAgentMedia] = useState<DebateTurnMedia | null>(null);
  const [avatarMediaError, setAvatarMediaError] = useState('');
  const [isPageVisible, setIsPageVisible] = useState(
    typeof document === 'undefined' ? true : document.visibilityState === 'visible'
  );
  const [confirmDialog, setConfirmDialog] = useState<ConfirmDialogState | null>(null);
  const [reportStatus, setReportStatus] = useState<DebateReportStatus>('idle');
  const [reportData, setReportData] = useState<DebateReport | null>(null);
  const [reportError, setReportError] = useState('');
  const [isReportViewOpen, setIsReportViewOpen] = useState(false);
  const [isReportDownloading, setIsReportDownloading] = useState(false);

  const pendingTimeoutsRef = useRef<number[]>([]);
  const messagesRef = useRef<DebateMessage[]>([]);
  const backendSessionRef = useRef<BackendSessionState | null>(null);
  const sessionRef = useRef<RunningSimulationState | null>(null);
  const cameraEnabledRef = useRef(isCameraEnabled);
  const isTransitioningRef = useRef(false);
  const chatStreamRef = useRef<HTMLDivElement | null>(null);
  const avatarVideoRef = useRef<HTMLVideoElement | null>(null);
  const agentAudioRef = useRef<HTMLAudioElement | null>(null);
  const shouldStickChatRef = useRef(true);
  const actionLockRef = useRef<Record<string, number>>({});
  const actionInFlightRef = useRef<Set<string>>(new Set());
  const pauseStateRef = useRef<PauseState>('none');
  const avatarStateRef = useRef<AvatarState>('idle');
  const avatarVideoModeRef = useRef<AvatarVideoMode>('silent');
  const avatarVideoFallbackUrlRef = useRef<string | null>(FALLBACK_SILENT_VIDEO_URL);
  const avatarVideoPreloadRef = useRef<HTMLVideoElement | null>(null);
  const avatarVideoPreloadUrlRef = useRef<string | null>(null);
  const pageVisibleRef = useRef(typeof document === 'undefined' ? true : document.visibilityState === 'visible');
  const backendTranscriptionStateRef = useRef<BackendTranscriptionState>('idle');
  const resumeUserTurnRef = useRef(false);
  const agentStreamStateRef = useRef<AgentStreamState | null>(null);
  const agentRequestTurnRef = useRef<number | null>(null);
  const activeAgentMediaRef = useRef<DebateTurnMedia | null>(null);
  const reportJobIdRef = useRef<string | null>(null);
  const reportGenerationTokenRef = useRef(0);
  const reportCompletionKeyRef = useRef<string | null>(null);
  const skipNextUserAutoStartRef = useRef(false);
  const userListenKickAtRef = useRef(0);
  const finalizeUserTurnInFlightRef = useRef(false);

  useEffect(() => {
    dispatch({ type: 'setMode', payload: 'simulation' });
  }, [dispatch]);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    backendSessionRef.current = backendSession;
  }, [backendSession]);

  useEffect(() => {
    pauseStateRef.current = pauseState;
  }, [pauseState]);

  useEffect(() => {
    avatarStateRef.current = avatarState;
  }, [avatarState]);

  useEffect(() => {
    backendTranscriptionStateRef.current = backendTranscriptionState;
  }, [backendTranscriptionState]);

  useEffect(() => {
    activeAgentMediaRef.current = activeAgentMedia;
  }, [activeAgentMedia]);

  useEffect(() => {
    if (typeof document === 'undefined') {
      return;
    }

    const preloadVideo = document.createElement('video');
    preloadVideo.preload = 'auto';
    preloadVideo.muted = true;
    preloadVideo.playsInline = true;
    avatarVideoPreloadRef.current = preloadVideo;

    return () => {
      preloadVideo.removeAttribute('src');
      preloadVideo.load();
      avatarVideoPreloadRef.current = null;
      avatarVideoPreloadUrlRef.current = null;
    };
  }, []);

  useEffect(() => {
    const handleVisibilityChange = () => {
      const visible = document.visibilityState === 'visible';
      pageVisibleRef.current = visible;
      setIsPageVisible(visible);

      if (visible) {
        if (sessionRef.current && pauseStateRef.current === 'none' && avatarStateRef.current !== 'speaking') {
          showThinkingAvatar(activeAgentMediaRef.current);
        }
        return;
      }

      if (avatarVideoModeRef.current === 'silent') {
        avatarVideoRef.current?.pause();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, []);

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
          isMicOpen: current.activeOwner === 'user' && (isListening || isRecorderRecording)
        }
        : current
    );
  }, [isListening, isRecorderRecording]);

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

        const shouldTickCurrentTurn =
          current.activeOwner !== 'agent' || avatarStateRef.current === 'speaking';

        if (!shouldTickCurrentTurn) {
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
    if (!session || pauseState === 'confirmDialog' || avatarState === 'speaking') {
      return;
    }

    showThinkingAvatar(activeAgentMediaRef.current);
  }, [avatarState, pauseState, session?.activeOwner, session?.phase, session?.turnIndex]);

  useEffect(() => {
    if (!session || session.phase === 'completed' || pauseState !== 'none') {
      return;
    }

    clearPendingTimeouts();
    setRuntimeError('');

    if (session.activeOwner === 'user') {
      setAvatarState('listening');
      setLiveAgentTranscript('');

      if (supportState === 'unsupported' && !isRecorderSupported) {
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

      void beginUserTurnCapture(!shouldResume);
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
      backendTranscriptionState !== 'idle' ||
      isListening ||
      micRuntimeState === 'blocked' ||
      micRuntimeState === 'error'
    ) {
      return;
    }

    const elapsed = Date.now() - userListenKickAtRef.current;
    const delayMs =
      userListenKickAtRef.current <= 0 ? 0 : elapsed >= 240 ? 0 : 240 - elapsed;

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
  }, [backendTranscriptionState, session?.turnIndex, session?.activeOwner, session?.phase, pauseState, supportState, isListening, micRuntimeState]);

  useEffect(() => {
    if (
      !session ||
      session.phase === 'completed' ||
      session.activeOwner !== 'user' ||
      pauseState !== 'none' ||
      backendTranscriptionState !== 'idle' ||
      supportState === 'unsupported' ||
      isListening ||
      !isRecorderSupported ||
      (micRuntimeState !== 'blocked' && micRuntimeState !== 'error')
    ) {
      return;
    }

    void beginBackendTranscriptionCapture(false);
  }, [
    backendTranscriptionState,
    isListening,
    isRecorderSupported,
    micRuntimeState,
    pauseState,
    session?.activeOwner,
    session?.phase,
    session?.turnIndex,
    supportState
  ]);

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
      void finalizeUserTurn();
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
    setIsReportViewOpen(true);

    void (async () => {
      try {
        const { generateDebateReport, pollDebateReport } = await loadReportService();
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
      abortRecording();
      stopListening();
      stopAgentMedia(true);
    };
  }, [abortRecording, stopListening]);

  function clearPendingTimeouts() {
    pendingTimeoutsRef.current.forEach((timeoutId) => {
      window.clearTimeout(timeoutId);
    });
    pendingTimeoutsRef.current = [];
  }

  function replaceMessages(nextMessages: DebateMessage[]) {
    messagesRef.current = nextMessages;
    setMessages(nextMessages);
  }

  function appendMessage(message: DebateMessage) {
    const nextMessages = [...messagesRef.current, message];
    messagesRef.current = nextMessages;
    setMessages(nextMessages);
  }

  function queueTimeout(callback: () => void, delay: number) {
    const timeoutId = window.setTimeout(callback, delay);
    pendingTimeoutsRef.current.push(timeoutId);
  }

  async function unlockAgentAudioOnUserGesture() {
    const audioElement = agentAudioRef.current;

    if (!audioElement) {
      return;
    }

    const previousVolume = audioElement.volume;

    try {
      audioElement.pause();
      audioElement.volume = 0;
      audioElement.src = SILENT_AUDIO_DATA_URL;
      audioElement.load();
      await audioElement.play();
      audioElement.pause();
      audioElement.currentTime = 0;
      delete audioElement.dataset.sourceUrl;
      audioElement.removeAttribute('src');
      audioElement.load();
    } catch {
      // Some browsers still refuse the warm-up; the real play path will show the useful error.
    } finally {
      audioElement.volume = previousVolume;
    }
  }

  function stopAgentMedia(clearSource = false) {
    const audioElement = agentAudioRef.current;
    const videoElement = avatarVideoRef.current;

    if (audioElement) {
      audioElement.onended = null;
      audioElement.pause();
      audioElement.currentTime = 0;

      if (clearSource) {
        delete audioElement.dataset.sourceUrl;
        audioElement.removeAttribute('src');
        audioElement.load();
      }
    }

    if (videoElement) {
      videoElement.onerror = null;
      videoElement.pause();
      videoElement.currentTime = 0;

      if (clearSource) {
        delete videoElement.dataset.sourceUrl;
        videoElement.removeAttribute('src');
        videoElement.load();
      }
    }
  }

  function preloadAvatarVideo(url: string | null | undefined) {
    const preloadVideo = avatarVideoPreloadRef.current;

    if (!preloadVideo || !url || avatarVideoPreloadUrlRef.current === url) {
      return;
    }

    avatarVideoPreloadUrlRef.current = url;
    preloadVideo.src = url;
    preloadVideo.load();
  }

  function waitForMediaReady(element: HTMLMediaElement, timeoutMs = AGENT_AUDIO_READY_TIMEOUT_MS) {
    if (element.readyState >= element.HAVE_CURRENT_DATA) {
      return Promise.resolve(true);
    }

    return new Promise<boolean>((resolve) => {
      let settled = false;
      let timeoutId: number | null = null;
      const finish = (ready: boolean) => {
        if (settled) {
          return;
        }

        settled = true;
        element.removeEventListener('loadeddata', handleReady);
        element.removeEventListener('canplay', handleReady);
        element.removeEventListener('error', handleError);
        if (timeoutId !== null) {
          window.clearTimeout(timeoutId);
        }
        resolve(ready);
      };
      const handleReady = () => finish(true);
      const handleError = () => finish(false);

      element.addEventListener('loadeddata', handleReady, { once: true });
      element.addEventListener('canplay', handleReady, { once: true });
      element.addEventListener('error', handleError, { once: true });
      timeoutId = window.setTimeout(() => finish(false), timeoutMs);
    });
  }

  function preloadAgentAudio(url: string | null | undefined) {
    const audioElement = agentAudioRef.current;

    if (!audioElement || !url || audioElement.dataset.sourceUrl === url) {
      return;
    }

    audioElement.pause();
    audioElement.currentTime = 0;
    audioElement.preload = 'auto';
    audioElement.dataset.sourceUrl = url;
    audioElement.src = url;
    audioElement.load();
  }

  async function playAvatarVideo(
    url: string | null | undefined,
    options: {
      loop: boolean;
      mode: AvatarVideoMode;
      fallbackUrl?: string | null;
    }
  ) {
    const videoElement = avatarVideoRef.current;

    if (!videoElement || !url) {
      return false;
    }

    setAvatarMediaError('');
    avatarVideoModeRef.current = options.mode;
    avatarVideoFallbackUrlRef.current = options.fallbackUrl ?? null;
    videoElement.pause();
    videoElement.loop = options.loop;
    videoElement.muted = true;
    videoElement.playsInline = true;
    videoElement.onerror = () => {
      const fallbackUrl = avatarVideoFallbackUrlRef.current;

      if (!fallbackUrl || fallbackUrl === url) {
        setAvatarMediaError('数字人视频资源加载失败');
        return;
      }

      avatarVideoFallbackUrlRef.current = null;
      void playAvatarVideo(fallbackUrl, {
        loop: options.loop,
        mode: options.mode
      });
    };
    const shouldReload = videoElement.dataset.sourceUrl !== url;

    if (shouldReload) {
      videoElement.dataset.sourceUrl = url;
      videoElement.src = url;
      videoElement.preload = 'auto';
      videoElement.load();
    } else if (options.mode === 'speaking') {
      try {
        videoElement.currentTime = 0;
      } catch {
        // Ignore seek failures while metadata is still settling.
      }
    }

    if (!pageVisibleRef.current && options.mode === 'silent') {
      return true;
    }

    try {
      await videoElement.play();
      return true;
    } catch (error) {
      const meaningfulError = getMeaningfulMediaError(error);
      if (meaningfulError) {
        setAvatarMediaError(meaningfulError);
      }
      return false;
    }
  }

  function finalizeStreamedAgentTurn(turnIndex: number) {
    const currentStream = agentStreamStateRef.current;

    if (!currentStream || currentStream.turnIndex !== turnIndex) {
      return;
    }

    appendMessage(currentStream.message);
    setLiveAgentTranscript('');
    agentStreamStateRef.current = null;
    setAvatarState('idle');
    stopAgentMedia();
    queueTimeout(() => {
      if (sessionRef.current?.turnIndex === turnIndex) {
        advanceToNextTurn();
      }
    }, 180);
  }

  async function playAgentAudio(url: string | null | undefined, turnIndex?: number) {
    const audioElement = agentAudioRef.current;

    if (!audioElement || !url) {
      return false;
    }

    setAvatarMediaError('');
    audioElement.pause();
    audioElement.currentTime = 0;
    audioElement.onended = () => {
      if (turnIndex === undefined) {
        return;
      }

      const currentStream = agentStreamStateRef.current;

      if (!currentStream || currentStream.turnIndex !== turnIndex) {
        return;
      }

      setLiveAgentTranscript(currentStream.fullText);
      finalizeStreamedAgentTurn(turnIndex);
    };
    if (audioElement.dataset.sourceUrl !== url) {
      preloadAgentAudio(url);
    }

    await waitForMediaReady(audioElement);
    audioElement.currentTime = 0;

    try {
      await audioElement.play();
      return true;
    } catch (error) {
      const meaningfulError = getMeaningfulMediaError(error);
      if (meaningfulError) {
        setAvatarMediaError(meaningfulError);
      }
      return false;
    }
  }

  function showThinkingAvatar(media?: DebateTurnMedia | null) {
    const nextMedia = media ?? createFallbackAgentMedia();
    const silentVideoUrl = resolveSilentVideoUrl(nextMedia);
    const speakingVideoUrl = resolveSpeakingVideoUrl(nextMedia);
    const speakingAudioUrl = resolveSpeakingAudioUrl(nextMedia);
    setActiveAgentMedia(nextMedia);
    preloadAvatarVideo(speakingVideoUrl);
    preloadAgentAudio(speakingAudioUrl);
    void playAvatarVideo(silentVideoUrl, {
      loop: true,
      mode: 'silent',
      fallbackUrl: FALLBACK_SILENT_VIDEO_URL
    });
  }

  async function showSpeakingAvatar(media?: DebateTurnMedia | null, turnIndex?: number) {
    const nextMedia = media ?? activeAgentMediaRef.current ?? createFallbackAgentMedia();
    const speakingVideoUrl = resolveSpeakingVideoUrl(nextMedia);
    const speakingFallbackUrl = nextMedia.video?.sourceAssetUrl || FALLBACK_SPEAKING_VIDEO_URL;
    const audioUrl = resolveSpeakingAudioUrl(nextMedia);
    setActiveAgentMedia(nextMedia);
    preloadAvatarVideo(speakingVideoUrl);

    if (audioUrl) {
      preloadAgentAudio(audioUrl);
      if (agentAudioRef.current) {
        await waitForMediaReady(agentAudioRef.current);
      }
      const audioStarted = await playAgentAudio(audioUrl, turnIndex);
      void playAvatarVideo(speakingVideoUrl, {
        loop: Boolean(nextMedia.stage?.speakingVideoLoop),
        mode: 'speaking',
        fallbackUrl: speakingFallbackUrl
      });
      return audioStarted;
    }

    return playAvatarVideo(speakingVideoUrl, {
      loop: Boolean(nextMedia.stage?.speakingVideoLoop),
      mode: 'speaking',
      fallbackUrl: speakingFallbackUrl
    });
  }

  async function beginBackendTranscriptionCapture(clearTranscriptForNewTurn: boolean) {
    if (!isRecorderSupported) {
      setRuntimeError('当前浏览器既不支持实时转写，也不支持录音兜底。');
      return false;
    }

    if (clearTranscriptForNewTurn) {
      resetTranscript();
    }

    setRuntimeError('');
    stopListening();
    const started = await startRecording();

    if (!started) {
      setRuntimeError(recorderError || '后端转写录音启动失败。');
      setBackendTranscriptionState('idle');
      return false;
    }

    userListenKickAtRef.current = Date.now();
    setBackendTranscriptionState('recording');
    return true;
  }

  async function beginUserTurnCapture(clearTranscriptForNewTurn: boolean) {
    const shouldStartBackendRecorder =
      sessionRef.current?.phase === 'freeDebate' && isRecorderSupported;
    let backendStarted = false;
    let speechStarted = false;

    if (shouldStartBackendRecorder) {
      backendStarted = await beginBackendTranscriptionCapture(clearTranscriptForNewTurn);
    }

    if (supportState !== 'unsupported') {
      const started = await startListening({
        autoRestart: true,
        clearTranscript: clearTranscriptForNewTurn && !backendStarted
      });

      if (started) {
        speechStarted = true;
        userListenKickAtRef.current = Date.now();
        if (!backendStarted) {
          setBackendTranscriptionState('idle');
        }
      }
    }

    if (backendStarted || speechStarted) {
      return true;
    }

    return beginBackendTranscriptionCapture(clearTranscriptForNewTurn);
  }

  function cleanupUserCapture() {
    stopListening();
    abortRecording();
    setBackendTranscriptionState('idle');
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
    cleanupUserCapture();
    stopAgentMedia(true);
    disableCamera();
    resetTranscript();
    setLiveAgentTranscript('');
    replaceMessages([]);
    setBackendSession(null);
    setRuntimeError('');
    setSetupNotice('');
    setIsAuthorizing(false);
    setPauseState('none');
    setConfirmDialog(null);
    setAvatarState('idle');
    setActiveAgentMedia(null);
    setAvatarMediaError('');
    setSession(null);
    resetReportState();
    shouldStickChatRef.current = true;
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    userListenKickAtRef.current = 0;
    finalizeUserTurnInFlightRef.current = false;
  }

  function startMatch(setup: MatchSetup) {
    const initialBank = {
      propositionMs: ROUND_DURATIONS.freeDebate,
      oppositionMs: ROUND_DURATIONS.freeDebate
    };

    clearPendingTimeouts();
    cleanupUserCapture();
    stopAgentMedia(true);
    resetTranscript();
    replaceMessages([]);
    setLiveAgentTranscript('');
    setRuntimeError('');
    setSetupError('');
    setConfirmDialog(null);
    setAvatarState('idle');
    setActiveAgentMedia(null);
    setAvatarMediaError('');
    resetReportState();
    setBackendSession({
      sessionId: createId('session'),
      openingResult: null
    });
    shouldStickChatRef.current = true;
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    userListenKickAtRef.current = 0;
    finalizeUserTurnInFlightRef.current = false;
    setPauseState('prestart');
    setSession(
      createRunningState(setup, 'opening', 'proposition', initialBank, 1, cameraEnabledRef.current)
    );
  }

  function completeMatch() {
    clearPendingTimeouts();
    cleanupUserCapture();
    stopAgentMedia(true);
    resetTranscript();
    setLiveAgentTranscript('');
    setConfirmDialog(null);
    setPauseState('none');
    setAvatarState('idle');
    setActiveAgentMedia(null);
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    finalizeUserTurnInFlightRef.current = false;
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
    cleanupUserCapture();
    stopAgentMedia();
    resetTranscript();
    setLiveAgentTranscript('');
    resumeUserTurnRef.current = false;
    agentStreamStateRef.current = null;
    agentRequestTurnRef.current = null;
    finalizeUserTurnInFlightRef.current = false;

    if (current.phase === 'opening' && current.activeOwner === 'agent') {
      const hasOpeningReply = messagesRef.current.some(
        (message) =>
          message.role === 'agent' &&
          message.stage === 'opening' &&
          message.side === current.activeSide &&
          message.status === 'final'
      );

      if (!hasOpeningReply) {
        setAvatarState('idle');
        window.setTimeout(() => {
          isTransitioningRef.current = false;
        }, 0);
        return;
      }
    }

    const nextTurn = buildNextTurnState(current, cameraEnabledRef.current);

    if (!nextTurn) {
      completeMatch();
      window.setTimeout(() => {
        isTransitioningRef.current = false;
      }, 0);
      return;
    }

    setAvatarState(nextTurn.activeOwner === 'user' ? 'listening' : 'thinking');
    if (nextTurn.activeOwner === 'user') {
      setActiveAgentMedia(null);
      setAvatarMediaError('');
    }
    setSession(nextTurn);

    window.setTimeout(() => {
      isTransitioningRef.current = false;
    }, 0);
  }

  async function finalizeUserTurn() {
    const current = sessionRef.current;

    if (
      !current ||
      current.phase === 'completed' ||
      current.activeOwner !== 'user' ||
      pauseStateRef.current !== 'none' ||
      finalizeUserTurnInFlightRef.current
    ) {
      return;
    }

    finalizeUserTurnInFlightRef.current = true;

    try {
      const currentStage: ActiveSimulationPhase = current.phase;
      let nextContent = transcriptSnapshot.trim();

      if (backendTranscriptionStateRef.current === 'recording') {
        const activeBackendSession = backendSessionRef.current;

        if (!activeBackendSession) {
          throw new Error('当前会话尚未初始化，无法执行后端转写。');
        }

        setBackendTranscriptionState('transcribing');
        const recordedAudio = await stopRecording();

        if (!nextContent && recordedAudio?.blob) {
          nextContent = await transcribeUserAudio(
            activeBackendSession.sessionId,
            recordedAudio.blob,
            recordedAudio.extension
          );
        }
      }

      setBackendTranscriptionState('idle');

      if (!nextContent) {
        nextContent = '（本轮未识别到清晰语音内容）';
      }

      appendMessage({
        id: createId('user'),
        role: 'user',
        side: current.activeSide,
        stage: currentStage,
        content: nextContent,
        source: 'voice',
        createdAt: new Date().toISOString(),
        status: 'final'
      });

      advanceToNextTurn();
      return;
    } catch (error) {
      setBackendTranscriptionState('idle');
      setRuntimeError(error instanceof Error ? error.message : '用户发言转写失败。');
      return;
    } finally {
      finalizeUserTurnInFlightRef.current = false;
    }

    const nextContent = transcriptSnapshot.trim() || '（本轮未识别到清晰语音内容）';

    return;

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
      const streamingMessage = agentStreamStateRef.current?.message;
      appendMessage({
        id: createId('agent'),
        role: 'agent',
        side: current.activeSide,
        stage: currentStage,
        content: liveAgentTranscript.trim(),
        source: 'text',
        createdAt: new Date().toISOString(),
        status: 'final',
        media: streamingMessage?.media
      });
    }

    stopAgentMedia();
    advanceToNextTurn();
  }

  function retryCurrentAgentTurn() {
    const current = sessionRef.current;

    if (!current || current.phase === 'completed' || current.activeOwner !== 'agent') {
      return;
    }

    setRuntimeError('');
    void runAgentTurn(current, true);
  }

  function streamAgentTurn(turnState: RunningSimulationState, initialDelay = 180) {
    const streamState = agentStreamStateRef.current;

    if (!streamState || streamState.turnIndex !== turnState.turnIndex) {
      return;
    }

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

      const audioElement = agentAudioRef.current;
      const hasAudioDuration =
        Boolean(audioElement?.src) &&
        Boolean(audioElement && Number.isFinite(audioElement.duration) && audioElement.duration > 0);
      const audioDurationMs = hasAudioDuration ? (audioElement?.duration ?? 0) * 1000 : 0;
      const elapsedMs = Date.now() - currentStream.startedAt;
      const fallbackDurationMs = Math.max(currentStream.durationMs, audioDurationMs, 1200);
      const fallbackProgress = Math.min(1, elapsedMs / fallbackDurationMs);
      const fallbackPointer = Math.floor(currentStream.fullText.length * fallbackProgress);

      let nextPointer = currentStream.pointer;

      if (hasAudioDuration && audioElement) {
        const audioProgress = Math.min(1, Math.max(0, audioElement.currentTime / audioElement.duration));
        const audioPointer = Math.floor(currentStream.fullText.length * audioProgress);
        nextPointer = Math.max(currentStream.pointer, audioPointer, fallbackPointer);

        if (audioElement.currentTime > 0 && nextPointer === 0) {
          nextPointer = 1;
        }
      } else {
        nextPointer = Math.min(
          Math.max(currentStream.pointer + currentStream.stepSize, fallbackPointer),
          currentStream.fullText.length
        );
      }

      agentStreamStateRef.current = {
        ...currentStream,
        pointer: nextPointer
      };
      setLiveAgentTranscript(currentStream.fullText.slice(0, nextPointer));

      const audioStillPlaying =
        Boolean(audioElement?.src) &&
        audioElement?.ended === false &&
        audioDurationMs > 0 &&
        audioElement.currentTime < Math.max(audioElement.duration - 0.12, 0) &&
        elapsedMs < audioDurationMs + 5000;

      if (nextPointer < currentStream.fullText.length || audioStillPlaying) {
        queueTimeout(streamChunk, 40);
        return;
      }

      finalizeStreamedAgentTurn(turnState.turnIndex);
    };

    if (streamState.startedAt > 0) {
      queueTimeout(streamChunk, initialDelay);
      return;
    }

    const beginStreaming = async () => {
      const currentStream = agentStreamStateRef.current;

      if (
        !currentStream ||
        currentStream.turnIndex !== turnState.turnIndex ||
        sessionRef.current?.turnIndex !== turnState.turnIndex ||
        pauseStateRef.current !== 'none'
      ) {
        return;
      }

      setAvatarState('speaking');
      await showSpeakingAvatar(currentStream.message.media, turnState.turnIndex);

      const readyStream = agentStreamStateRef.current;

      if (
        !readyStream ||
        readyStream.turnIndex !== turnState.turnIndex ||
        sessionRef.current?.turnIndex !== turnState.turnIndex ||
        pauseStateRef.current !== 'none'
      ) {
        return;
      }

      agentStreamStateRef.current = {
        ...readyStream,
        startedAt: Date.now()
      };
      queueTimeout(streamChunk, 40);
    };

    if (initialDelay > 0) {
      queueTimeout(() => {
        void beginStreaming();
      }, initialDelay);
      return;
    }

    void beginStreaming();
  }

  async function runAgentTurn(turnState: RunningSimulationState, forceRetry = false) {
    if (turnState.phase === 'completed' || pauseStateRef.current !== 'none') {
      return;
    }

    const existingStream = agentStreamStateRef.current;

    if (existingStream && existingStream.turnIndex === turnState.turnIndex) {
      streamAgentTurn(turnState, existingStream.pointer > 0 ? 40 : 180);
      return;
    }

    if (!forceRetry && agentRequestTurnRef.current === turnState.turnIndex) {
      return;
    }

    setAvatarState('thinking');
    showThinkingAvatar(activeAgentMediaRef.current);
    setLiveAgentTranscript('');
    setRuntimeError('');
    agentRequestTurnRef.current = turnState.turnIndex;

    try {
      const activeBackendSession = backendSessionRef.current;

      if (!activeBackendSession) {
        throw new Error('当前会话尚未初始化，无法请求后端辩论服务。');
      }
      const opponentSide = getOppositeSide(turnState.activeSide);
      const isEndgameFreeDebateTurn =
        turnState.phase === 'freeDebate' &&
        turnState.activeOwner === 'agent' &&
        turnState.freeDebateBank[getSideTimeKey(opponentSide)] <= 0 &&
        turnState.freeDebateBank[getSideTimeKey(turnState.activeSide)] > 0;

      const result = await simulateDebateTurn({
        topic: turnState.setup.topic,
        phase: turnState.phase,
        speakerSide: turnState.activeSide,
        owner: 'agent',
        userSide: turnState.setup.userSide,
        sessionId: activeBackendSession.sessionId,
        previousMessages: messagesRef.current,
        remainingMs: turnState.remainingMs,
        isEndgameFreeDebateTurn,
        modelConfig,
        openingResult: activeBackendSession.openingResult
      });
      const message = result.message;

      if (sessionRef.current?.turnIndex !== turnState.turnIndex) {
        if (agentRequestTurnRef.current === turnState.turnIndex) {
          agentRequestTurnRef.current = null;
        }
        return;
      }

      if (
        result.openingResult !== undefined &&
        backendSessionRef.current?.sessionId === activeBackendSession.sessionId
      ) {
        setBackendSession((current) =>
          current && current.sessionId === activeBackendSession.sessionId
            ? {
              ...current,
              openingResult: result.openingResult ?? null
            }
            : current
        );
      }

      setActiveAgentMedia(message.media ?? createFallbackAgentMedia());
      preloadAvatarVideo(resolveSpeakingVideoUrl(message.media ?? createFallbackAgentMedia()));
      preloadAgentAudio(resolveSpeakingAudioUrl(message.media ?? createFallbackAgentMedia()));

      const fullText = message.content.trim();
      const mediaDurationMs = Math.round(
        Math.max(message.media?.audio?.durationSec ?? 0, message.media?.video?.durationSec ?? 0) * 1000
      );
      const streamDuration =
        mediaDurationMs > 0
          ? Math.max(mediaDurationMs, 2200)
          : Math.min(Math.max(fullText.length * 26, 2600), 7600);
      const stepSize = Math.max(1, Math.ceil(Math.max(fullText.length, 1) / (streamDuration / 40)));

      agentStreamStateRef.current = {
        fullText,
        pointer: 0,
        stepSize,
        startedAt: 0,
        durationMs: streamDuration,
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
      stopAgentMedia();
    }
  }

  async function handleSetupSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!setupDraft.topic.trim()) {
      setSetupError('请先输入辩题');
      return;
    }

    if (supportState === 'unsupported' && !isRecorderSupported) {
      setSetupError('当前浏览器不支持语音识别，无法进入全真模拟');
      return;
    }

    setIsAuthorizing(true);
    setSetupError('');
    setSetupNotice('请先允许麦克风权限，允许后才能进入模拟');

    try {
      const micPermission = await requestMicrophonePermission();

      if (!micPermission.ok) {
        setSetupError(micPermission.message);
        return;
      }

      if (supportState === 'unsupported' && isRecorderSupported) {
        setSetupNotice('当前浏览器将使用回合结束后的后端转写，实时字幕会降级为录音后识别。');
      }

      let cameraAuthorized = isCameraEnabled;

      if (!cameraAuthorized) {
        cameraAuthorized = await enableCamera();
      }

      if (!cameraAuthorized) {
        setSetupNotice('摄像头未授权，你仍可进入模拟，可在左侧继续尝试开启摄像头');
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
    setReportError('');

    try {
      const { downloadDebateReportPdf } = await loadReportService();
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
    cleanupUserCapture();
    stopAgentMedia();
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
  const liveUserTranscript = isUserTurn
    ? transcriptSnapshot.trim() ||
    (backendTranscriptionState === 'recording'
      ? '正在录音，本轮结束后将自动上传并转写...'
      : backendTranscriptionState === 'transcribing'
        ? '正在上传音频并执行后端转写...'
        : '')
    : '';
  const displayMicRuntimeState =
    backendTranscriptionState === 'recording'
      ? 'listening'
      : backendTranscriptionState === 'transcribing'
        ? 'arming'
        : micRuntimeState;
  const oppositeRemainingMs = session
    ? session.freeDebateBank[getSideTimeKey(getOppositeSide(session.activeSide))]
    : 0;
  const endSpeechLabel =
    isFreeDebate && oppositeRemainingMs <= 0 ? '结束自由辩论' : '结束发言';
  const agentSideText = session
    ? SIDE_LABELS[getOppositeSide(session.setup.userSide)]
    : SIDE_LABELS[getOppositeSide(setupDraft.userSide)];
  const leftCountdownSide = session ? session.setup.userSide : setupDraft.userSide;
  const rightCountdownSide = getOppositeSide(leftCountdownSide);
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
  const showManualResume =
    isUserTurn &&
    needsManualResume &&
    pauseState === 'none' &&
    backendTranscriptionState === 'idle';
  const showAgentRetry = session
    ? session.activeOwner === 'agent' &&
    pauseState === 'none' &&
    Boolean(runtimeError)
    : false;
  const shouldShowAvatarVideo = Boolean(session);
  const avatarWarningText = avatarMediaError || activeAgentMedia?.warnings?.[0] || '';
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
  const reportDownloadLabel =
    reportStatus === 'generating'
      ? '生成中'
      : reportStatus === 'failed'
        ? '暂不可下载'
        : isReportDownloading
          ? '导出中'
          : '导出PDF报告';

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
                <div className={styles.prestartCenter}>
                  <div className={styles.centerTopic}>
                    <span className={styles.metaLabel}>当前辩题</span>
                    <strong className={styles.topicText}>{session.setup.topic}</strong>
                  </div>

                  <button
                    className="buttonPrimary"
                    type="button"
                    onClick={() => {
                      runGuarded('start-debate', async () => {
                        setRuntimeError('');
                        await unlockAgentAudioOnUserGesture();
                        let startedFromGesture = false;

                        if (session.activeOwner === 'user') {
                          startedFromGesture = await beginUserTurnCapture(true);
                        }

                        skipNextUserAutoStartRef.current = startedFromGesture;
                        setPauseState('none');
                        setAvatarState(session.activeOwner === 'user' ? 'listening' : 'thinking');
                      });
                    }}
                  >
                    开始辩论
                  </button>
                </div>
              ) : (
                <div className={styles.centerClock}>
                  <div className={styles.centerTopic}>
                    <strong className={styles.topicText}>{session.setup.topic}</strong>
                  </div>
                  <div className={styles.centerTrack}>
                    <span
                      className={`${styles.sideBadge} ${session.activeSide === leftCountdownSide
                        ? leftCountdownSide === 'proposition'
                          ? styles.sideBadgeActiveProposition
                          : styles.sideBadgeActiveOpposition
                        : ''
                        }`}
                    >
                      {SIDE_LABELS[leftCountdownSide]}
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
                      className={`${styles.sideBadge} ${session.activeSide === rightCountdownSide
                        ? rightCountdownSide === 'proposition'
                          ? styles.sideBadgeActiveProposition
                          : styles.sideBadgeActiveOpposition
                        : ''
                        }`}
                    >
                      {SIDE_LABELS[rightCountdownSide]}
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
                  <span className={styles.statusPill}>{MIC_STATE_LABELS[displayMicRuntimeState]}</span>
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
                        await beginUserTurnCapture(false);
                      });
                    }}
                  >
                    继续收音
                  </button>
                )}

                {showAgentRetry && (
                  <button
                    className="buttonGhost"
                    type="button"
                    onClick={() => {
                      runGuarded('retry-agent-turn', () => {
                        retryCurrentAgentTurn();
                      });
                    }}
                  >
                    重试 AI 回合
                  </button>
                )}

                <div className={styles.controlGroupTrailing}>
                  {isCompleted && (
                    <>
                      <button
                        className="buttonGhost"
                        type="button"
                        disabled={reportStatus === 'idle'}
                        onClick={() => {
                          runGuarded('open-report-view', () => {
                            if (reportStatus === 'idle') {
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
                        {reportDownloadLabel}
                      </button>
                    </>
                  )}
                </div>
              </div>

              <div className={styles.statusStack}>
                {(speechError || recorderError || runtimeError) && (
                  <p className={styles.inlineError}>{speechError || recorderError || runtimeError}</p>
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
                <div className={styles.avatarStageHud}>
                  <span className={styles.avatarStageBadge}>Your Private Debate Coach</span>
                  <span className={styles.avatarStageStatus}>{AVATAR_STATE_LABELS[avatarState]}</span>
                </div>
                {shouldShowAvatarVideo ? (
                  <video
                    ref={avatarVideoRef}
                    className={styles.avatarVideo}
                    autoPlay
                    muted
                    playsInline
                    preload="auto"
                  />
                ) : (
                  <div className={styles.avatarShell}>
                    <div className={styles.avatarFace} />
                  </div>
                )}
                <audio ref={agentAudioRef} preload="auto" className={styles.hiddenAudio} />
              </div>

              <div className={styles.avatarMeta}>
                <span>{agentSideText}</span>
                <span>{AVATAR_STATE_LABELS[avatarState]}</span>
                <span>{modelConfig.modelName || 'Mock Engine'}</span>
              </div>
              {avatarWarningText && <p className={styles.inlineError}>{avatarWarningText}</p>}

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

          {isReportViewOpen && (reportStatus === 'generating' || reportStatus === 'failed' || reportData) && (
            <Suspense fallback={null}>
              <DebateReportPanel
                report={reportData}
                status={reportStatus}
                topic={session?.setup.topic}
                userSide={session?.setup.userSide}
                errorMessage={reportError}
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
            </Suspense>
          )}
        </>
      )}
    </div>
  );
}
