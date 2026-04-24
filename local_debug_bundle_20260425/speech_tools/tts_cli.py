import argparse
import sys


from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from speech_tools.speech_io import synthesize_text_to_audio


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Text-to-speech CLI for the debate agent.")
    parser.add_argument("text", help="Text to synthesize.")
    parser.add_argument("--output", dest="output_path", default="voice_outputs/result.wav", help="Output wav path.")
    parser.add_argument("--voice", default="Cherry", help="DashScope voice name.")
    parser.add_argument("--model", default="qwen3-tts-instruct-flash", help="DashScope TTS model.")
    parser.add_argument("--url", default="https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation", help="DashScope TTS endpoint.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = synthesize_text_to_audio(
        args.text,
        args.output_path,
        model=args.model,
        url=args.url,
        voice=args.voice,
    )
    print(f"WAV saved to: {result.wav_path}")
    print(f"PCM saved to: {result.pcm_path}")


if __name__ == "__main__":
    main()
