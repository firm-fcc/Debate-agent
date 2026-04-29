import {
  DebateBackendHistoryEntry,
  DebateMessage,
  DebateOpeningResult,
  DebateSide,
  DebateTurnMedia,
  SimulationTurnRequest,
  SimulationTurnResult
} from '../types';
import { createId } from '../utils/id';

type BackendSide = 'pro' | 'con';

interface BackendMediaPayload {
  audio?: {
    available?: boolean;
    wav_url?: string | null;
    pcm_url?: string | null;
    duration_sec?: number | null;
    sample_rate?: number | null;
    provider?: string | null;
    voice?: string | null;
    error?: string | null;
  } | null;
  video?: {
    available?: boolean;
    video_url?: string | null;
    duration_sec?: number | null;
    source_asset_url?: string | null;
    generated?: boolean;
    ffmpeg_path?: string | null;
    error?: string | null;
  } | null;
  stage?: {
    speaking_video_url?: string | null;
    silent_video_url?: string | null;
    speaking_video_loop?: boolean;
  } | null;
}

interface BackendOpeningResponse {
  ok: boolean;
  speech_text?: string;
  opening_result?: DebateOpeningResult;
  media?: BackendMediaPayload;
  warnings?: string[];
  error?: string;
}

interface BackendFreeDebateResponse {
  ok: boolean;
  response_text?: string;
  history?: DebateBackendHistoryEntry[];
  media?: BackendMediaPayload;
  warnings?: string[];
  error?: string;
}

interface BackendClosingResponse {
  ok: boolean;
  speech_text?: string;
  media?: BackendMediaPayload;
  warnings?: string[];
  error?: string;
}

interface BackendTranscriptionResponse {
  ok: boolean;
  transcript?: string;
  error?: string;
}

const TRANSCRIBE_TIMEOUT_MS = 120_000;
const DEFAULT_VOICE = 'Ethan';

function toBackendSide(side: DebateSide): BackendSide {
  return side === 'proposition' ? 'pro' : 'con';
}

function toHistorySpeaker(side: DebateSide): BackendSide {
  return toBackendSide(side);
}

function ensureText(value: unknown, fallbackMessage: string) {
  const text = typeof value === 'string' ? value.trim() : '';

  if (!text) {
    throw new Error(fallbackMessage);
  }

  return text;
}

function mapMediaPayload(
  media?: BackendMediaPayload | null,
  warnings?: string[]
): DebateTurnMedia | undefined {
  if (!media && (!warnings || warnings.length === 0)) {
    return undefined;
  }

  return {
    audio: media?.audio
      ? {
          available: media.audio.available,
          wavUrl: media.audio.wav_url ?? null,
          pcmUrl: media.audio.pcm_url ?? null,
          durationSec: media.audio.duration_sec ?? null,
          sampleRate: media.audio.sample_rate ?? null,
          provider: media.audio.provider ?? null,
          voice: media.audio.voice ?? null,
          error: media.audio.error ?? null
        }
      : undefined,
    video: media?.video
      ? {
          available: media.video.available,
          videoUrl: media.video.video_url ?? null,
          durationSec: media.video.duration_sec ?? null,
          sourceAssetUrl: media.video.source_asset_url ?? null,
          generated: media.video.generated,
          ffmpegPath: media.video.ffmpeg_path ?? null,
          error: media.video.error ?? null
        }
      : undefined,
    stage: media?.stage
      ? {
          speakingVideoUrl: media.stage.speaking_video_url ?? null,
          silentVideoUrl: media.stage.silent_video_url ?? null,
          speakingVideoLoop: media.stage.speaking_video_loop
        }
      : undefined,
    warnings: warnings?.filter(Boolean)
  };
}

function getPhaseTone(phase: SimulationTurnRequest['phase']) {
  switch (phase) {
    case 'opening':
      return 'steady';
    case 'freeDebate':
      return 'firm';
    case 'closing':
      return 'decisive';
    default:
      return 'firm';
  }
}

function estimateTargetLength(phase: SimulationTurnRequest['phase'], remainingMs: number) {
  const seconds = Math.max(8, Math.round(remainingMs / 1000));

  if (phase === 'freeDebate') {
    return Math.min(220, Math.max(90, Math.round(seconds * 7.5)));
  }

  if (phase === 'closing') {
    return Math.min(520, Math.max(240, Math.round(seconds * 5.2)));
  }

  return Math.min(420, Math.max(180, Math.round(seconds * 4.6)));
}

function estimateEndgameFreeDebateLength(remainingMs: number) {
  const seconds = Math.max(12, Math.round(remainingMs / 1000));
  return Math.min(1200, Math.max(220, Math.round(seconds * 4.0)));
}

function buildDebateHistory(
  previousMessages: DebateMessage[],
  userSide: DebateSide
): DebateBackendHistoryEntry[] {
  return previousMessages
    .filter((message) => message.status !== 'live')
    .map((message, index) => ({
      round_index: index + 1,
      speaker:
        message.role === 'user'
          ? toHistorySpeaker(userSide)
          : toHistorySpeaker(userSide === 'proposition' ? 'opposition' : 'proposition'),
      text: message.content.trim()
    }))
    .filter((entry) => entry.text);
}

function findLatestUtterance(history: DebateBackendHistoryEntry[], speaker: BackendSide) {
  for (let index = history.length - 1; index >= 0; index -= 1) {
    if (history[index]?.speaker === speaker) {
      return history[index].text;
    }
  }

  return '';
}

function isTransientFetchError(error: unknown) {
  return error instanceof TypeError && /failed to fetch|networkerror|load failed/i.test(error.message);
}

function wait(ms: number) {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

interface RequestJsonOptions {
  timeoutMs?: number;
  retryTransient?: boolean;
  timeoutMessage?: string;
}

async function requestJson<T>(input: RequestInfo | URL, init: RequestInit, options: RequestJsonOptions = {}) {
  const maxAttempts = options.retryTransient ? 2 : 1;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    const hasTimeout = typeof options.timeoutMs === 'number' && options.timeoutMs > 0;
    const controller = hasTimeout ? new AbortController() : null;
    const timeoutId = hasTimeout
      ? window.setTimeout(() => {
          controller?.abort();
        }, options.timeoutMs)
      : null;

    try {
      const response = await fetch(input, {
        ...init,
        ...(controller ? { signal: controller.signal } : {})
      });

      let payload: T | null = null;

      try {
        payload = (await response.json()) as T;
      } catch {
        payload = null;
      }

      if (!response.ok) {
        const errorMessage =
          payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string'
            ? payload.error
            : `Request failed: ${response.status}`;
        throw new Error(errorMessage);
      }

      if (!payload) {
        throw new Error('Backend returned an empty response.');
      }

      return payload;
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        throw new Error(options.timeoutMessage || 'Request timed out. Please retry after checking the service status.');
      }

      if (isTransientFetchError(error)) {
        if (attempt < maxAttempts) {
          await wait(700);
          continue;
        }

        throw new Error('Unable to reach the backend service. Please check whether the Python service and reverse proxy are running, then retry.');
      }

      throw error;
    } finally {
      if (timeoutId !== null) {
        window.clearTimeout(timeoutId);
      }
    }
  }

  throw new Error('Unable to reach the backend service. Please retry.');
}

export async function transcribeUserAudio(
  sessionId: string,
  audioBlob: Blob,
  extension = 'webm'
) {
  const formData = new FormData();
  formData.set('session_id', sessionId);
  formData.set('audio', audioBlob, `user_turn.${extension}`);

  const payload = await requestJson<BackendTranscriptionResponse>('/api/transcribe', {
    method: 'POST',
    body: formData
  }, {
    timeoutMs: TRANSCRIBE_TIMEOUT_MS,
    retryTransient: true,
    timeoutMessage: 'Audio transcription timed out. Please retry after checking the speech service status.'
  });

  if (!payload.ok) {
    throw new Error(payload.error || 'Audio transcription failed.');
  }

  return ensureText(payload.transcript, 'Audio transcription returned no usable text.');
}

async function createOpeningTurn(request: SimulationTurnRequest): Promise<SimulationTurnResult> {
  const payload = await requestJson<BackendOpeningResponse>('/api/opening', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      motion: request.topic,
      side: toBackendSide(request.speakerSide),
      voice: DEFAULT_VOICE,
      session_id: request.sessionId
    })
  });

  if (!payload.ok) {
    throw new Error(payload.error || 'Opening statement generation failed.');
  }

  return {
    message: {
      id: createId('agent'),
      role: request.owner,
      side: request.speakerSide,
      stage: request.phase,
      source: 'text',
      createdAt: new Date().toISOString(),
      status: 'final',
      content: ensureText(payload.speech_text, 'Opening statement returned no usable text.'),
      media: mapMediaPayload(payload.media, payload.warnings)
    },
    openingResult: payload.opening_result ?? null
  };
}

async function createFreeDebateTurn(request: SimulationTurnRequest): Promise<SimulationTurnResult> {
  const history = buildDebateHistory(request.previousMessages, request.userSide);
  const aiSide = toBackendSide(request.speakerSide);
  const opponentSide: BackendSide = aiSide === 'pro' ? 'con' : 'pro';
  const opponentText = findLatestUtterance(history, opponentSide);
  const selfLastUtterance = findLatestUtterance(history, aiSide);

  if (!opponentText) {
    throw new Error('Missing the opponent latest utterance for this free debate turn.');
  }

  const remainingSec = Math.max(12, Math.round(request.remainingMs / 1000));
  const maxTimeSec = request.isEndgameFreeDebateTurn
    ? remainingSec
    : Math.min(30, remainingSec);
  const targetLength = request.isEndgameFreeDebateTurn
    ? estimateEndgameFreeDebateLength(request.remainingMs)
    : estimateTargetLength(request.phase, request.remainingMs);

  const constraints = {
    max_focus_points: 2,
    max_time_sec: maxTimeSec,
    must_refute_latest_point: true,
    must_follow_debate_logic: true,
    endgame_full_time_response: Boolean(request.isEndgameFreeDebateTurn),
    target_length_chars: targetLength
  };

  const formData = new FormData();
  formData.set('session_id', request.sessionId);
  formData.set('topic', request.topic);
  formData.set('side', aiSide);
  formData.set('voice', DEFAULT_VOICE);
  formData.set('debate_format', 'free_debate');
  formData.set('tone', getPhaseTone(request.phase));
  formData.set('target_length', String(targetLength));
  formData.set('opponent_text', opponentText);
  formData.set('history_json', JSON.stringify(history));
  formData.set('self_last_utterance', selfLastUtterance);
  formData.set('constraints_json', JSON.stringify(constraints));

  const payload = await requestJson<BackendFreeDebateResponse>('/api/free-debate', {
    method: 'POST',
    body: formData
  });

  if (!payload.ok) {
    throw new Error(payload.error || 'Free debate response generation failed.');
  }

  return {
    message: {
      id: createId('agent'),
      role: request.owner,
      side: request.speakerSide,
      stage: request.phase,
      source: 'text',
      createdAt: new Date().toISOString(),
      status: 'final',
      content: ensureText(payload.response_text, 'Free debate response returned no usable text.'),
      media: mapMediaPayload(payload.media, payload.warnings)
    }
  };
}

async function createClosingTurn(request: SimulationTurnRequest): Promise<SimulationTurnResult> {
  const history = buildDebateHistory(request.previousMessages, request.userSide);

  if (history.length < 3) {
    throw new Error('Not enough debate history to generate the closing statement yet.');
  }

  const constraints = {
    max_time_sec: Math.max(30, Math.min(90, Math.round(request.remainingMs / 1000))),
    max_focus_points: 3,
    must_not_introduce_new_major_claims: true,
    must_compare_overall_impacts: true,
    must_reference_clashes: true
  };

  const payload = await requestJson<BackendClosingResponse>('/api/closing', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      session_id: request.sessionId,
      topic: request.topic,
      side: toBackendSide(request.speakerSide),
      voice: DEFAULT_VOICE,
      history,
      opening_result: request.openingResult ?? undefined,
      target_length: estimateTargetLength(request.phase, request.remainingMs),
      tone: getPhaseTone(request.phase),
      constraints
    })
  });

  if (!payload.ok) {
    throw new Error(payload.error || 'Closing statement generation failed.');
  }

  return {
    message: {
      id: createId('agent'),
      role: request.owner,
      side: request.speakerSide,
      stage: request.phase,
      source: 'text',
      createdAt: new Date().toISOString(),
      status: 'final',
      content: ensureText(payload.speech_text, 'Closing statement returned no usable text.'),
      media: mapMediaPayload(payload.media, payload.warnings)
    }
  };
}

export async function simulateDebateTurn(
  request: SimulationTurnRequest
): Promise<SimulationTurnResult> {
  switch (request.phase) {
    case 'opening':
      return createOpeningTurn(request);
    case 'freeDebate':
      return createFreeDebateTurn(request);
    case 'closing':
      return createClosingTurn(request);
    default:
      throw new Error('Unsupported phase.');
  }
}
