import argparse
import sys


from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from speech_tools.speech_io import transcribe_audio_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Speech-to-text CLI for the debate agent.")
    parser.add_argument("audio_path", help="Input audio file path.")
    parser.add_argument("--output", dest="output_path", help="Optional transcript output path.")
    parser.add_argument("--language", default="zh", help="Speech recognition language.")
    parser.add_argument("--sample-rate", type=int, default=16000, help="Audio sample rate.")
    parser.add_argument("--format", dest="input_audio_format", default="wav", help="Input audio format, such as wav or pcm.")
    parser.add_argument("--model", default="qwen3-asr-flash-realtime-2026-02-10", help="DashScope realtime ASR model.")
    parser.add_argument("--url", default="wss://dashscope.aliyuncs.com/api-ws/v1/realtime", help="DashScope realtime websocket url.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = transcribe_audio_file(
        args.audio_path,
        model=args.model,
        url=args.url,
        language=args.language,
        sample_rate=args.sample_rate,
        input_audio_format=args.input_audio_format,
        transcript_path=args.output_path,
    )
    print(result.text)
    if result.transcript_path:
        print(f"Transcript saved to: {result.transcript_path}")


if __name__ == "__main__":
    main()
