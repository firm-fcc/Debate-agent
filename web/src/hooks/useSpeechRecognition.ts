import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

type SupportState = 'supported' | 'unsupported';
type RuntimeState = 'idle' | 'listening' | 'blocked' | 'error';

interface StartListeningOptions {
  autoRestart?: boolean;
  clearTranscript?: boolean;
}

const RECOGNITION_ROTATE_MS = 9000;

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
        message: ''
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
  const manualStopRef = useRef(false);
  const autoRestartRef = useRef(false);
  const restartAttemptsRef = useRef(0);
  const rotationTimeoutRef = useRef<number | null>(null);
  const runtimeStateRef = useRef<RuntimeState>('idle');
  const [runtimeState, setRuntimeState] = useState<RuntimeState>('idle');
  const [finalTranscript, setFinalTranscript] = useState('');
  const [interimTranscript, setInterimTranscript] = useState('');
  const [error, setError] = useState('');
  const [needsManualResume, setNeedsManualResume] = useState(false);

  const supportState: SupportState = useMemo(
    () => (getRecognitionConstructor() ? 'supported' : 'unsupported'),
    []
  );

  useEffect(() => {
    runtimeStateRef.current = runtimeState;
  }, [runtimeState]);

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

    const clearRotationTimeout = () => {
      if (rotationTimeoutRef.current !== null) {
        window.clearTimeout(rotationTimeoutRef.current);
        rotationTimeoutRef.current = null;
      }
    };

    const scheduleRotation = () => {
      clearRotationTimeout();

      if (!autoRestartRef.current || manualStopRef.current) {
        return;
      }

      rotationTimeoutRef.current = window.setTimeout(() => {
        if (
          !recognitionRef.current ||
          manualStopRef.current ||
          !autoRestartRef.current ||
          runtimeStateRef.current !== 'listening'
        ) {
          return;
        }

        try {
          recognitionRef.current.stop();
        } catch {
          // Ignore restart edge cases from the browser engine.
        }
      }, RECOGNITION_ROTATE_MS);
    };

    recognition.onstart = () => {
      restartAttemptsRef.current = 0;
      setNeedsManualResume(false);

      setRuntimeState('listening');
      setError('');
      scheduleRotation();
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
      scheduleRotation();
    };

    recognition.onerror = (event) => {
      if (event.error === 'aborted' && manualStopRef.current) {
        return;
      }

      if (event.error === 'no-speech') {
        setError('');
        if (autoRestartRef.current && !manualStopRef.current) {
          setRuntimeState('listening');
          window.setTimeout(() => {
            if (!recognitionRef.current || manualStopRef.current || !autoRestartRef.current) {
              return;
            }

            try {
              recognitionRef.current.start();
              setRuntimeState('listening');
            } catch (restartError) {
              if (restartError instanceof Error && /already started/i.test(restartError.message)) {
                setRuntimeState('listening');
              }
            }
          }, 180);
          return;
        }

        return;
      }

      const mapped = mapSpeechError(event.error);
      clearRotationTimeout();

      setRuntimeState(mapped.runtimeState);
      setError(mapped.message);
      setNeedsManualResume(
        autoRestartRef.current &&
          (event.error === 'not-allowed' || event.error === 'service-not-allowed')
      );
    };

    recognition.onend = () => {
      clearRotationTimeout();
      const shouldRecover = autoRestartRef.current && !manualStopRef.current;

      if (manualStopRef.current) {
        manualStopRef.current = false;
        setRuntimeState('idle');
        return;
      }

      if (shouldRecover && restartAttemptsRef.current < 2) {
        restartAttemptsRef.current += 1;
        setRuntimeState('listening');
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
      clearRotationTimeout();
      recognition.abort();
      recognitionRef.current = null;
    };
  }, [language]);

  const startListening = useCallback(async ({ autoRestart = true, clearTranscript = true }: StartListeningOptions = {}) => {
    if (!recognitionRef.current) {
      setRuntimeState('blocked');
      setError('当前浏览器不支持语音识别');
      return false;
    }

    if (runtimeStateRef.current === 'listening') {
      return true;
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
  }, []);

  const stopListening = useCallback(() => {
    autoRestartRef.current = false;
    manualStopRef.current = true;
    setNeedsManualResume(false);
    if (rotationTimeoutRef.current !== null) {
      window.clearTimeout(rotationTimeoutRef.current);
      rotationTimeoutRef.current = null;
    }
    recognitionRef.current?.stop();
    setRuntimeState('idle');
  }, []);

  const resetTranscript = useCallback(() => {
    setFinalTranscript('');
    setInterimTranscript('');
    setError('');
  }, []);

  const transcriptSnapshot = `${finalTranscript}${interimTranscript ? ` ${interimTranscript}` : ''}`.trim();
  const isListening = runtimeState === 'listening';

  return {
    supportState,
    runtimeState,
    isListening,
    needsManualResume,
    finalTranscript,
    interimTranscript,
    transcriptSnapshot,
    error,
    startListening,
    stopListening,
    resetTranscript
  };
}
