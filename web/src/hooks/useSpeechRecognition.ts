import { useEffect, useMemo, useRef, useState } from 'react';

type SupportState = 'supported' | 'unsupported';
type RuntimeState = 'idle' | 'arming' | 'listening' | 'blocked' | 'error';

interface StartListeningOptions {
  autoRestart?: boolean;
  clearTranscript?: boolean;
}

function getRecognitionConstructor() {
  if (typeof window === 'undefined') {
    return undefined;
  }

  return window.SpeechRecognition ?? window.webkitSpeechRecognition;
}

function mapSpeechError(code?: string) {
  switch (code) {
    case 'not-allowed':
    case 'service-not-allowed':
      return {
        runtimeState: 'blocked' as const,
        message: '浏览器阻止了麦克风访问，请检查站点权限'
      };
    case 'audio-capture':
      return {
        runtimeState: 'blocked' as const,
        message: '没有检测到可用麦克风，或麦克风正被其他应用占用'
      };
    case 'network':
      return {
        runtimeState: 'error' as const,
        message: '语音识别服务连接异常，请稍后再试'
      };
    case 'no-speech':
      return {
        runtimeState: 'idle' as const,
        message: '没有检测到语音输入'
      };
    case 'aborted':
      return {
        runtimeState: 'idle' as const,
        message: ''
      };
    default:
      return {
        runtimeState: 'error' as const,
        message: code ? `语音识别异常：${code}` : '语音识别不可用'
      };
  }
}

export function useSpeechRecognition(language = 'zh-CN') {
  const recognitionRef = useRef<SpeechRecognition | null>(null);
  const armingRef = useRef(false);
  const armingStopPendingRef = useRef(false);
  const manualStopRef = useRef(false);
  const autoRestartRef = useRef(false);
  const restartAttemptsRef = useRef(0);
  const armResolveRef = useRef<((value: boolean) => void) | null>(null);
  const armTimeoutRef = useRef<number | null>(null);
  const armStopTimeoutRef = useRef<number | null>(null);
  const [runtimeState, setRuntimeState] = useState<RuntimeState>('idle');
  const [finalTranscript, setFinalTranscript] = useState('');
  const [interimTranscript, setInterimTranscript] = useState('');
  const [error, setError] = useState('');
  const [needsManualResume, setNeedsManualResume] = useState(false);
  const [armed, setArmed] = useState(false);

  const supportState: SupportState = useMemo(
    () => (getRecognitionConstructor() ? 'supported' : 'unsupported'),
    []
  );

  useEffect(() => {
    const RecognitionConstructor = getRecognitionConstructor();

    if (!RecognitionConstructor) {
      return undefined;
    }

    const recognition = new RecognitionConstructor();
    recognition.lang = language;
    recognition.interimResults = true;
    recognition.continuous = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      restartAttemptsRef.current = 0;
      setNeedsManualResume(false);

      if (armingRef.current) {
        setRuntimeState('arming');
        setArmed(true);

        window.clearTimeout(armTimeoutRef.current ?? undefined);
        window.clearTimeout(armStopTimeoutRef.current ?? undefined);
        armStopTimeoutRef.current = window.setTimeout(() => {
          if (!recognitionRef.current || !armingRef.current) {
            return;
          }

          armingStopPendingRef.current = true;
          try {
            recognitionRef.current.stop();
          } catch {
            armingRef.current = false;
            armingStopPendingRef.current = false;
            setRuntimeState('idle');
            armResolveRef.current?.(true);
            armResolveRef.current = null;
            return;
          }

          window.clearTimeout(armTimeoutRef.current ?? undefined);
          armTimeoutRef.current = window.setTimeout(() => {
            if (!armingRef.current && !armingStopPendingRef.current) {
              return;
            }

            armingRef.current = false;
            armingStopPendingRef.current = false;

            try {
              recognitionRef.current?.abort();
            } catch {
              // ignore cleanup failure
            }

            setRuntimeState('idle');
            armResolveRef.current?.(true);
            armResolveRef.current = null;
          }, 800);
        }, 120);
        return;
      }

      setRuntimeState('listening');
      setError('');
    };

    recognition.onresult = (event) => {
      let nextFinal = '';
      let nextInterim = '';

      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const transcript = event.results[index][0]?.transcript ?? '';

        if (event.results[index].isFinal) {
          nextFinal += transcript;
        } else {
          nextInterim += transcript;
        }
      }

      if (nextFinal) {
        setFinalTranscript((previous) => `${previous} ${nextFinal}`.trim());
      }

      setInterimTranscript(nextInterim.trim());
      setError('');
    };

    recognition.onerror = (event) => {
      const mapped = mapSpeechError(event.error);

      if (armingRef.current || armingStopPendingRef.current) {
        armingRef.current = false;
        armingStopPendingRef.current = false;
        window.clearTimeout(armTimeoutRef.current ?? undefined);
        window.clearTimeout(armStopTimeoutRef.current ?? undefined);
        armResolveRef.current?.(false);
        armResolveRef.current = null;
      }

      if (event.error === 'aborted' && manualStopRef.current) {
        return;
      }

      setRuntimeState(mapped.runtimeState);
      setError(mapped.message);
      setNeedsManualResume(
        autoRestartRef.current &&
          (event.error === 'not-allowed' || event.error === 'service-not-allowed')
      );
    };

    recognition.onend = () => {
      const shouldRecover = autoRestartRef.current && !manualStopRef.current && !armingRef.current;

      if (armingStopPendingRef.current) {
        armingStopPendingRef.current = false;
        armingRef.current = false;
        window.clearTimeout(armTimeoutRef.current ?? undefined);
        window.clearTimeout(armStopTimeoutRef.current ?? undefined);
        setRuntimeState('idle');
        armResolveRef.current?.(true);
        armResolveRef.current = null;
        return;
      }

      if (manualStopRef.current) {
        manualStopRef.current = false;
        setRuntimeState('idle');
        return;
      }

      if (armingRef.current) {
        armingRef.current = false;
        window.clearTimeout(armTimeoutRef.current ?? undefined);
        window.clearTimeout(armStopTimeoutRef.current ?? undefined);
        armResolveRef.current?.(true);
        armResolveRef.current = null;
        setRuntimeState('idle');
        return;
      }

      if (shouldRecover && restartAttemptsRef.current < 2) {
        restartAttemptsRef.current += 1;
        window.setTimeout(() => {
          try {
            recognition.start();
            setRuntimeState('listening');
          } catch (restartError) {
            setRuntimeState('blocked');
            setNeedsManualResume(true);
            setError(
              restartError instanceof Error
                ? restartError.message
                : '浏览器阻止了自动恢复收音，请点击继续收音'
            );
          }
        }, 260);
        return;
      }

      if (shouldRecover) {
        setRuntimeState('blocked');
        setNeedsManualResume(true);
        setError('浏览器阻止了自动恢复收音，请点击继续收音');
        return;
      }

      setRuntimeState('idle');
    };

    recognitionRef.current = recognition;

    return () => {
      window.clearTimeout(armTimeoutRef.current ?? undefined);
      window.clearTimeout(armStopTimeoutRef.current ?? undefined);
      recognition.abort();
      recognitionRef.current = null;
    };
  }, [language]);

  const startListening = async ({ autoRestart = true, clearTranscript = true }: StartListeningOptions = {}) => {
    if (!recognitionRef.current) {
      setRuntimeState('blocked');
      setError('当前浏览器不支持语音识别');
      return false;
    }

    manualStopRef.current = false;
    autoRestartRef.current = autoRestart;
    setNeedsManualResume(false);
    setError('');

    if (clearTranscript) {
      setFinalTranscript('');
      setInterimTranscript('');
    }

    try {
      recognitionRef.current.start();
      setRuntimeState('listening');
      return true;
    } catch (startError) {
      if (startError instanceof Error && /already started/i.test(startError.message)) {
        setRuntimeState('listening');
        return true;
      }

      const message =
        startError instanceof Error ? startError.message : '无法启动语音识别，请点击继续收音';
      setRuntimeState('blocked');
      setNeedsManualResume(true);
      setError(message);
      return false;
    }
  };

  const armFromUserGesture = async () => {
    if (!recognitionRef.current) {
      setRuntimeState('blocked');
      setError('当前浏览器不支持语音识别');
      return false;
    }

    if (armed) {
      return true;
    }

    manualStopRef.current = false;
    autoRestartRef.current = false;
    armingRef.current = true;
    setNeedsManualResume(false);
    setError('');
    setRuntimeState('arming');

    return new Promise<boolean>((resolve) => {
      armResolveRef.current = resolve;
      window.clearTimeout(armTimeoutRef.current ?? undefined);
      window.clearTimeout(armStopTimeoutRef.current ?? undefined);
      armTimeoutRef.current = window.setTimeout(() => {
        if (!armingRef.current) {
          return;
        }

        armingRef.current = false;
        armingStopPendingRef.current = false;
        setRuntimeState('blocked');
        setError('麦克风预热失败，请检查浏览器权限后重试');
        armResolveRef.current?.(false);
        armResolveRef.current = null;
      }, 600);

      try {
        recognitionRef.current?.start();
      } catch (armError) {
        armingRef.current = false;
        armingStopPendingRef.current = false;
        window.clearTimeout(armTimeoutRef.current ?? undefined);
        window.clearTimeout(armStopTimeoutRef.current ?? undefined);
        setRuntimeState('blocked');
        setError(armError instanceof Error ? armError.message : '麦克风预热失败');
        resolve(false);
      }
    });
  };

  const stopListening = () => {
    autoRestartRef.current = false;
    manualStopRef.current = true;
    setNeedsManualResume(false);
    recognitionRef.current?.stop();
    setRuntimeState('idle');
  };

  const resetTranscript = () => {
    setFinalTranscript('');
    setInterimTranscript('');
    setError('');
  };

  const transcriptSnapshot = `${finalTranscript}${interimTranscript ? ` ${interimTranscript}` : ''}`.trim();
  const isListening = runtimeState === 'listening' || runtimeState === 'arming';

  return {
    supportState,
    runtimeState,
    isListening,
    armed,
    needsManualResume,
    finalTranscript,
    interimTranscript,
    transcriptSnapshot,
    error,
    armFromUserGesture,
    startListening,
    stopListening,
    resetTranscript
  };
}
