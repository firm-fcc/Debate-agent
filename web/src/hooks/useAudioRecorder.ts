import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

export interface RecordedAudio {
  blob: Blob;
  mimeType: string;
  extension: string;
}

function getMediaRecorderConstructor() {
  if (typeof window === 'undefined') {
    return undefined;
  }

  return window.MediaRecorder;
}

function detectMimeType() {
  const MediaRecorderConstructor = getMediaRecorderConstructor();
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/mp4',
    'audio/ogg;codecs=opus',
    'audio/ogg'
  ];

  if (!MediaRecorderConstructor || typeof MediaRecorderConstructor.isTypeSupported !== 'function') {
    return '';
  }

  return candidates.find((candidate) => MediaRecorderConstructor.isTypeSupported(candidate)) ?? '';
}

function extensionFromMimeType(mimeType: string) {
  if (mimeType.includes('webm')) {
    return 'webm';
  }
  if (mimeType.includes('ogg')) {
    return 'ogg';
  }
  if (mimeType.includes('mp4')) {
    return 'mp4';
  }
  if (mimeType.includes('wav')) {
    return 'wav';
  }
  return 'webm';
}

export function useAudioRecorder() {
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const [isRecording, setIsRecording] = useState(false);
  const [error, setError] = useState('');

  const isSupported = useMemo(
    () =>
      typeof window !== 'undefined' &&
      window.isSecureContext &&
      typeof navigator !== 'undefined' &&
      Boolean(navigator.mediaDevices) &&
      typeof navigator.mediaDevices.getUserMedia === 'function' &&
      Boolean(getMediaRecorderConstructor()),
    []
  );

  const cleanupResources = useCallback(() => {
    mediaRecorderRef.current = null;
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        track.stop();
      });
      streamRef.current = null;
    }
    chunksRef.current = [];
    setIsRecording(false);
  }, []);

  const abortRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;

    if (!recorder) {
      cleanupResources();
      return;
    }

    recorder.ondataavailable = null;
    recorder.onerror = null;
    recorder.onstop = null;

    try {
      if (recorder.state !== 'inactive') {
        recorder.stop();
      }
    } catch {
      // Ignore recorder shutdown failures during cleanup.
    }

    cleanupResources();
  }, [cleanupResources]);

  useEffect(() => {
    return () => {
      abortRecording();
    };
  }, [abortRecording]);

  const startRecording = useCallback(async () => {
    if (!isSupported) {
      setError('当前环境不支持后端转写录音。');
      return false;
    }

    abortRecording();
    setError('');

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: true,
        video: false
      });
      const mimeType = detectMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      chunksRef.current = [];
      streamRef.current = stream;
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };
      recorder.onerror = () => {
        setError('录音过程中出现异常。');
      };

      recorder.start(250);
      setIsRecording(true);
      return true;
    } catch (recordError) {
      cleanupResources();
      setError(recordError instanceof Error ? recordError.message : '无法启动录音。');
      return false;
    }
  }, [abortRecording, cleanupResources, isSupported]);

  const stopRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;

    if (!recorder) {
      cleanupResources();
      return Promise.resolve<RecordedAudio | null>(null);
    }

    return new Promise<RecordedAudio | null>((resolve) => {
      const finalize = () => {
        const mimeType = recorder.mimeType || chunksRef.current[0]?.type || 'audio/webm';
        const blob = chunksRef.current.length
          ? new Blob(chunksRef.current, { type: mimeType })
          : null;

        cleanupResources();

        if (!blob || blob.size <= 0) {
          resolve(null);
          return;
        }

        resolve({
          blob,
          mimeType,
          extension: extensionFromMimeType(mimeType)
        });
      };

      recorder.onstop = finalize;
      recorder.onerror = () => {
        setError('录音结束时发生异常。');
        cleanupResources();
        resolve(null);
      };

      try {
        if (recorder.state === 'inactive') {
          finalize();
          return;
        }
        recorder.requestData();
        recorder.stop();
      } catch {
        finalize();
      }
    });
  }, [cleanupResources]);

  return {
    isSupported,
    isRecording,
    error,
    startRecording,
    stopRecording,
    abortRecording
  };
}
