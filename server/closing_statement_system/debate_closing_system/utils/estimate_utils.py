import re


def estimate_time_sec_from_text(text: str, words_per_minute: int = 210) -> int:
    words = len(re.findall(r"\S+", text))
    if words == 0:
        return 0
    return max(1, round(words / words_per_minute * 60))
