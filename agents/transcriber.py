"""
Agent: Transcriber
Uses OpenAI Whisper to transcribe the input video with word-level timestamps.
Output: output/transcript.json
Windows compatible.
"""

import sys
import json
import os
import whisper

MAX_DURATION = 130  # 2 minutes 10 seconds hard cap


def transcribe(video_path: str, output_dir: str = "output"):
    print(f"[Transcriber] Loading Whisper model...")
    model = whisper.load_model("small")  # Better word-timestamp accuracy than "base"

    print(f"[Transcriber] Transcribing: {video_path}")
    result = model.transcribe(video_path, word_timestamps=True)

    words = []
    for segment in result["segments"]:
        if "words" in segment:
            for word in segment["words"]:
                words.append({
                    "word": word["word"].strip(),
                    "start": round(word["start"], 3),
                    "end": round(word["end"], 3)
                })

    segments = []
    for seg in result["segments"]:
        segments.append({
            "id": seg["id"],
            "start": round(seg["start"], 3),
            "end": round(seg["end"], 3),
            "text": seg["text"].strip()
        })

    raw_duration = result["segments"][-1]["end"] if result["segments"] else 0

    output = {
        "full_text": result["text"],
        "segments": segments,
        "words": words,
        "duration": raw_duration
    }

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "transcript.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"[Transcriber] Done. {len(segments)} segments, {raw_duration:.1f}s total duration.")
    return output


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python agents/transcriber.py <video_path> [output_dir]")
        sys.exit(1)

    path = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "output"
    if not os.path.exists(path):
        print(f"File not found: {path}")
        sys.exit(1)

    transcribe(path, out_dir)
