from app.modules.speech_writer import _clamp_speech_text, _cn_char_len


def test_clamp_speech_text_limits_length() -> None:
    long_text = "这是测试句子。" * 400
    trimmed = _clamp_speech_text(long_text)
    assert _cn_char_len(trimmed) <= 1100
    assert trimmed[-1] in "。！？"

