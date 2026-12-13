"""Local (no-LLM) communication metrics: filler words, sentence length, speaking pace."""
import re

# 'like' is left out on purpose: "like Python" is not a filler.
FILLER_PATTERNS = {
    "um/uh": r"\b(?:um+|uh+|er+|erm|hmm+)\b",
    "you know": r"\byou know\b",
    "i mean": r"\bi mean\b",
    "kind of / sort of": r"\b(?:kind of|sort of)\b",
    "basically": r"\bbasically\b",
    "actually": r"\bactually\b",
    "literally": r"\bliterally\b",
}


def pace_label(wpm):
    if wpm is None:
        return None
    if wpm < 110:
        return "slow"
    if wpm > 170:
        return "fast"
    return "good"


def analyze_text(text, speech_seconds=None, pauses=None):
    text = text or ""
    words = re.findall(r"[A-Za-z0-9']+", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    lowered = text.lower()

    fillers = {}
    for label, pattern in FILLER_PATTERNS.items():
        count = len(re.findall(pattern, lowered))
        if count:
            fillers[label] = count

    wpm = None
    duration = None
    try:
        duration = float(speech_seconds) if speech_seconds else None
    except (TypeError, ValueError):
        duration = None
    if duration and duration >= 5 and words:
        wpm = round(len(words) / (duration / 60.0), 1)

    try:
        pauses = int(pauses) if pauses is not None else None
    except (TypeError, ValueError):
        pauses = None

    return {
        "word_count": len(words),
        "filler_count": sum(fillers.values()),
        "fillers": fillers,
        "avg_sentence_len": round(len(words) / len(sentences), 1) if sentences else 0,
        "wpm": wpm,
        "pace": pace_label(wpm),
        "pauses": pauses if duration else None,
        "duration_sec": round(duration, 1) if duration else None,
    }
