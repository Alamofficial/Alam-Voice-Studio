"""Local speech worker for the native Windows application."""

import json
import os
from pathlib import Path
import re
import sys
from datetime import datetime, timezone

from pronunciation import normalize


DATA = Path(__file__).resolve().parent / "data" / "renders"
MAX_SCRIPT = 24000


def send(**fields):
    print(json.dumps(fields, ensure_ascii=True), flush=True)


def main():
    request = json.loads(sys.stdin.readline())
    action = request["action"]
    text = request["text"].strip()
    mode = request["mode"]
    if not text or len(text) > MAX_SCRIPT or mode not in {"hindi", "hinglish", "en"}:
        raise ValueError("Enter up to 24,000 characters and select a supported language.")

    if action == "pronounce":
        send(text=normalize(text, mode))
        return
    if action != "render":
        raise ValueError("Unknown studio action.")

    job = request["id"]
    if not re.fullmatch(r"[0-9a-f]{32}", job) or not any(ch.isalnum() for ch in text):
        raise ValueError("Paste a script with words to generate a WAV.")

    text = text if request.get("reviewed") else normalize(text, mode)
    preview = request["preview"]
    if preview:
        first = re.split(r"(?<=[.!?।…])\s+|\n+", text, 1)[0]
        text = " ".join(first.split()[:21])

    from voice_engine import render

    DATA.mkdir(parents=True, exist_ok=True)
    target = DATA / (job + ".wav")
    partial_metadata = DATA / (job + ".pending")
    duration = render(text, "en" if mode == "en" else "hi", request["style"], request["pacing"], target,
                      quality=request.get("quality", "full"))
    title = "First-line preview" if preview else "Alam voiceover"
    entry = {"id": job, "title": title, "seconds": duration,
             "created": datetime.now(timezone.utc).isoformat(), "preview": preview}
    partial_metadata.write_text(json.dumps(entry, ensure_ascii=True), encoding="utf-8")
    os.replace(partial_metadata, DATA / (job + ".json"))
    send(result=entry)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        send(error=str(error))
        sys.exit(1)
