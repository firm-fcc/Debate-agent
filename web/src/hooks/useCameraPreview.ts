import { useEffect, useMemo, useRef, useState } from 'react';
import { openPermissionSettings } from '../utils/openPermissionSettings';

type CameraPermissionState = 'idle' | 'prompt' | 'granted' | 'denied' | 'unsupported' | 'blocked';
type CameraErrorCode =
  | ''
  | 'not-supported'
  | 'insecure-context'
  | 'not-allowed'
  | 'not-found'
  | 'not-readable'
  | 'constraint'
  | 'unknown';

function mapCameraError(error: unknown): { code: CameraErrorCode; message: string } {
  if (!(error instanceof DOMException)) {
    return {
      code: 'unknown',
      message: '摄像头启动失败，请重试'
    };
  }

  switch (error.name) {
    case 'NotAllowedError':
    case 'PermissionDeniedError':
      return {
        code: 'not-allowed',
        message: '浏览器或系统隐私设置阻止了摄像头访问'
      };
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      return {
        code: 'not-found',
        message: '当前设备没有检测到可用摄像头'
      };
    case 'NotReadableError':
    case 'TrackStartError':
      return {
        code: 'not-readable',
        message: '摄像头可能正被其他应用占用'
      };
    case 'OverconstrainedError':
    case 'ConstraintNotSatisfiedError':
      return {
        code: 'constraint',
        message: '当前摄像头不满足首选参数，已尝试回退'
      };
    case 'SecurityError':
      return {
        code: 'insecure-context',
        message: '当前页面不是安全上下文，无法启用摄像头'
      };
    default:
      return {
        code: 'unknown',
        message: error.message || '摄像头启动失败，请重试'
      };
  }
}

async function attachStream(video: HTMLVideoElement, stream: MediaStream) {
  video.srcObject = stream;
  video.muted = true;
  video.playsInline = true;

  try {
    await video.play();
  } catch {
    // 部分浏览器会在 metadata 到位前抛错，loadedmetadata 后会再次尝试。
  }
}

export function useCameraPreview() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const permissionStatusRef = useRef<PermissionStatus | null>(null);
  const [isSupported, setIsSupported] = useState(false);
  const [isEnabled, setIsEnabled] = useState(false);
  const [videoReady, setVideoReady] = useState(false);
  const [error, setError] = useState('');
  const [errorCode, setErrorCode] = useState<CameraErrorCode>('');
  const [permissionState, setPermissionState] = useState<CameraPermissionState>('idle');

  useEffect(() => {
    const supported =
      typeof window !== 'undefined' &&
      window.isSecureContext &&
      typeof navigator !== 'undefined' &&
      Boolean(navigator.mediaDevices) &&
      typeof navigator.mediaDevices.getUserMedia === 'function';

    setIsSupported(supported);

    if (!supported) {
      setPermissionState(
        typeof window !== 'undefined' && !window.isSecureContext ? 'blocked' : 'unsupported'
      );
      setErrorCode(typeof window !== 'undefined' && !window.isSecureContext ? 'insecure-context' : 'not-supported');
      setError(
        typeof window !== 'undefined' && !window.isSecureContext
          ? '当前页面不是安全上下文，摄像头无法开启'
          : '当前浏览器不支持摄像头预览'
      );
    }
  }, []);

  useEffect(() => {
    if (!videoRef.current || !streamRef.current || !isEnabled) {
      return;
    }

    void attachStream(videoRef.current, streamRef.current);
  }, [isEnabled]);

  useEffect(() => {
    const videoElement = videoRef.current;

    if (!videoElement) {
      return;
    }

    const handleLoadedMetadata = () => {
      void videoElement.play()
        .then(() => {
          setVideoReady(true);
        })
        .catch(() => {
          setVideoReady(false);
        });
    };

    const handlePlaying = () => {
      setVideoReady(true);
    };

    videoElement.addEventListener('loadedmetadata', handleLoadedMetadata);
    videoElement.addEventListener('playing', handlePlaying);

    return () => {
      videoElement.removeEventListener('loadedmetadata', handleLoadedMetadata);
      videoElement.removeEventListener('playing', handlePlaying);
    };
  }, [videoRef.current]);

  useEffect(() => {
    return () => {
      if (permissionStatusRef.current) {
        permissionStatusRef.current.onchange = null;
        permissionStatusRef.current = null;
      }
      streamRef.current?.getTracks().forEach((track) => {
        track.stop();
      });
      streamRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (
      !isSupported ||
      typeof navigator === 'undefined' ||
      !navigator.permissions ||
      typeof navigator.permissions.query !== 'function'
    ) {
      return;
    }

    let cancelled = false;

    const applyPermissionState = (state: PermissionState) => {
      if (cancelled) {
        return;
      }

      if (state === 'denied') {
        setPermissionState('denied');
        setErrorCode('not-allowed');
        setError('');
        return;
      }

      if (!isEnabled) {
        setPermissionState('idle');
        setErrorCode('');
        setError('');
      }
    };

    void navigator.permissions
      .query({ name: 'camera' as PermissionName })
      .then((status) => {
        if (cancelled) {
          return;
        }

        permissionStatusRef.current = status;
        applyPermissionState(status.state);
        status.onchange = () => {
          applyPermissionState(status.state);
        };
      })
      .catch(() => {
        permissionStatusRef.current = null;
      });

    return () => {
      cancelled = true;

      if (permissionStatusRef.current) {
        permissionStatusRef.current.onchange = null;
        permissionStatusRef.current = null;
      }
    };
  }, [isEnabled, isSupported]);

  const enableCamera = async () => {
    if (typeof window === 'undefined' || !window.isSecureContext) {
      setPermissionState('blocked');
      setErrorCode('insecure-context');
      setError('当前页面不是安全上下文，摄像头无法开启');
      setIsEnabled(false);
      setVideoReady(false);
      return false;
    }

    if (!isSupported) {
      setPermissionState('unsupported');
      setErrorCode('not-supported');
      setError('当前浏览器不支持摄像头预览');
      return false;
    }

    setPermissionState('prompt');
    setError('');
    setErrorCode('');
    setVideoReady(false);

    const requests: MediaStreamConstraints[] = [
      {
        video: {
          facingMode: 'user',
          width: { ideal: 1280 },
          height: { ideal: 720 }
        },
        audio: false
      },
      {
        video: true,
        audio: false
      }
    ];

    let nextStream: MediaStream | null = null;
    let lastError: unknown = null;

    for (const request of requests) {
      try {
        nextStream = await navigator.mediaDevices.getUserMedia(request);
        break;
      } catch (requestError) {
        lastError = requestError;
        const mapped = mapCameraError(requestError);

        if (mapped.code !== 'constraint') {
          break;
        }
      }
    }

    if (!nextStream) {
      const mapped = mapCameraError(lastError);
      setPermissionState(mapped.code === 'not-allowed' ? 'denied' : 'blocked');
      setErrorCode(mapped.code);
      setError(mapped.code === 'not-allowed' ? '' : mapped.message);
      setIsEnabled(false);
      setVideoReady(false);

      if (mapped.code === 'not-allowed') {
        // 检查是否为永久拒绝，如果是则引导用户打开浏览器设置
        try {
          const permStatus = await navigator.permissions.query({ name: 'camera' as PermissionName });
          if (permStatus.state === 'denied') {
            openPermissionSettings('摄像头');
          }
        } catch {
          openPermissionSettings('摄像头');
        }
      }

      return false;
    }

    streamRef.current?.getTracks().forEach((track) => {
      track.stop();
    });

    streamRef.current = nextStream;
    setIsEnabled(true);
    setPermissionState('granted');
    setError('');
    setErrorCode('');

    if (videoRef.current) {
      await attachStream(videoRef.current, nextStream);
      setVideoReady(!videoRef.current.paused);
    }

    return true;
  };

  const disableCamera = () => {
    streamRef.current?.getTracks().forEach((track) => {
      track.stop();
    });
    streamRef.current = null;

    if (videoRef.current) {
      videoRef.current.pause();
      videoRef.current.srcObject = null;
    }

    setIsEnabled(false);
    setVideoReady(false);
    setPermissionState(isSupported ? 'idle' : permissionState);
    setError('');
    setErrorCode('');
  };

  const statusText = useMemo(() => {
    if (!isSupported) {
      return '浏览器不支持';
    }

    if (permissionState === 'prompt') {
      return '等待授权';
    }

    if (permissionState === 'denied') {
      return '权限被拒绝';
    }

    if (isEnabled && videoReady) {
      return '摄像头已开启';
    }

    if (isEnabled) {
      return '正在连接画面';
    }

    return '等待开启摄像头';
  }, [isEnabled, isSupported, permissionState, videoReady]);

  return {
    videoRef,
    isSupported,
    isEnabled,
    videoReady,
    error,
    errorCode,
    permissionState,
    statusText,
    enableCamera,
    disableCamera
  };
}
