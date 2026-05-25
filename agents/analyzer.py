"""
Agent: Analyzer
Reads transcript.json, calls Claude to analyze and produce editing decisions.
Tasks: cuts, summary, music cues, hook, zoom cues, CTA, subtitle size cues.
Optional: vision-guided zoom positioning when user specifies a subject.
Output: cuts.json, summary.txt, music_cues.json, hook.json, zoom_cues.json,
        cta.txt, subtitle_cues.json
"""

import base64
import json
import os
import subprocess
import tempfile

import anthropic

client = anthropic.Anthropic()

_INV_ZOOM  = round(1 / 1.15, 6)   # 0.869565 — used in vision zoom crop math


def _strip_fences(raw: str) -> str:
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1]
        if raw.startswith("json\n"):
            raw = raw[5:]
        elif raw.startswith("json"):
            raw = raw[4:]
    return raw.strip()


def _enrich_zoom_with_vision(zoom_cues: list, video_path: str) -> list:
    """
    For any zoom cue that has a 'subject' field, extract a video frame
    and ask Claude vision where that subject is. Adds x/y (0–1) to the cue.
    """
    if not video_path or not os.path.exists(video_path):
        return zoom_cues

    enriched = []
    for cue in zoom_cues:
        subject = cue.get("subject", "").strip()
        if not subject:
            enriched.append(cue)
            continue

        mid_time = (cue["start"] + cue["end"]) / 2
        frame_path = None
        try:
            fd, frame_path = tempfile.mkstemp(suffix=".jpg")
            os.close(fd)

            r = subprocess.run(
                ["ffmpeg", "-y", "-ss", str(mid_time), "-i", video_path,
                 "-vframes", "1", "-q:v", "3", frame_path],
                capture_output=True, timeout=30,
            )
            if r.returncode != 0 or not os.path.getsize(frame_path):
                raise RuntimeError("frame extraction failed")

            with open(frame_path, "rb") as f:
                frame_b64 = base64.standard_b64encode(f.read()).decode()

            vision_resp = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=80,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": frame_b64,
                        }},
                        {"type": "text", "text": (
                            f'Where is "{subject}" in this frame? '
                            'Return ONLY JSON: {"x": 0.0, "y": 0.0} '
                            'where x/y are proportional coordinates '
                            '(0,0=top-left, 1,1=bottom-right). '
                            f'If "{subject}" is not visible, return {{"x": 0.5, "y": 0.5}}.'
                        )},
                    ],
                }],
            )

            coords = json.loads(_strip_fences(vision_resp.content[0].text))
            x = float(coords.get("x", 0.5))
            y = float(coords.get("y", 0.5))
            enriched.append({**cue, "x": x, "y": y})
            print(f"[Analyzer] Vision zoom '{subject}': x={x:.2f} y={y:.2f}")

        except Exception as e:
            print(f"[Analyzer] Vision zoom skipped for '{subject}': {e}")
            enriched.append(cue)
        finally:
            if frame_path and os.path.exists(frame_path):
                os.unlink(frame_path)

    return enriched


def analyze(output_dir: str = "output",
            user_instructions: str = "",
            video_path: str = "") -> tuple:
    print("[Analyzer] Reading transcript...")

    with open(os.path.join(output_dir, "transcript.json"), encoding="utf-8") as f:
        transcript = json.load(f)

    segments = transcript["segments"]
    duration = transcript["duration"]

    segments_formatted = "\n".join(
        f"[{s['start']:.1f}s - {s['end']:.1f}s]: {s['text']}"
        for s in segments
    )

    instructions_block = ""
    if user_instructions:
        instructions_block = f"""
EDITOR'S INSTRUCTIONS — follow these above everything else:
{user_instructions}

"""

    prompt = f"""You are a TikTok video editor. I have a raw video transcript with timestamps.
{instructions_block}
TRANSCRIPT (total duration: {duration:.0f} seconds):
{segments_formatted}

TASK 1 - CUTS:
Identify every segment to CUT. Cut:
- Silence or dead air over 1.2 seconds
- Standalone filler: "um", "uh", "like", "you know" with no real content around them
- False starts and repeated sentences
- Off-topic tangents
- Awkward long pauses mid-sentence
Be conservative. Only cut what genuinely hurts the video. Preserve rhythm.

TASK 2 - SUMMARY:
Write 3-4 sentences describing exactly what this video is about. Used to write TikTok metadata.

TASK 3 - MUSIC CUES:
Identify 1-3 moments where subtle background music would enhance the video.
Only suggest music where it genuinely adds energy or texture.

TASK 4 - HOOK:
Find the single most attention-grabbing, emotionally compelling moment.
This plays FIRST as a cold open. Must be 5-12 seconds long, continuous.

TASK 5 - ZOOM CUES:
Find 2-4 moments for a subtle punch-in zoom (1.15x scale).
Each zoom should be 2-5 seconds long. Return timestamps in the ORIGINAL video timeline.
If the editor's instructions mention a specific subject to zoom on (e.g. "zoom on the river",
"zoom to my face"), add a "subject" field with that noun phrase to the relevant cue(s).

TASK 6 - CTA:
Write one short end-screen call-to-action (5-7 words max) that fits the content naturally.
Match the tone of the video exactly. Follow editor's instructions if a specific CTA is requested.

TASK 7 - SUBTITLE SIZE CUES:
Find moments where the speaker is shouting, screaming, or speaking with intense emphasis.
These will get larger subtitle text for visual impact.
Each cue needs start/end timestamp and size: "large" (shouting) or "xlarge" (screaming/peak intensity).
Only flag genuinely emphatic moments — not regular speech.

Return ONLY this JSON (no markdown, no explanation):
{{
  "cuts": [
    {{"start": 2.1, "end": 4.5, "reason": "silence"}}
  ],
  "summary": "This video is about...",
  "music_cues": [
    {{"start": 0.0, "end": 4.0, "type": "intro"}}
  ],
  "hook": {{"start": 45.2, "end": 52.1}},
  "zoom_cues": [
    {{"start": 10.1, "end": 13.5}},
    {{"start": 78.0, "end": 82.0, "subject": "river"}}
  ],
  "cta": "comment if you needed to hear this",
  "subtitle_cues": [
    {{"start": 22.0, "end": 24.5, "size": "large"}},
    {{"start": 67.1, "end": 68.8, "size": "xlarge"}}
  ]
}}"""

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2800,
        messages=[{"role": "user", "content": prompt}]
    )

    try:
        result = json.loads(_strip_fences(response.content[0].text))
    except json.JSONDecodeError as e:
        print(f"[Analyzer] ERROR: Failed to parse Claude response: {e}")
        print(f"[Analyzer] Raw: {response.content[0].text[:300]}")
        raise

    cuts          = result.get("cuts", [])
    summary       = result.get("summary", "")
    music_cues    = result.get("music_cues", [])
    hook          = result.get("hook", None)
    zoom_cues     = result.get("zoom_cues", [])
    cta           = result.get("cta", "")
    subtitle_cues = result.get("subtitle_cues", [])

    # Vision-guided zoom: resolve subject positions from video frames
    zoom_cues = _enrich_zoom_with_vision(zoom_cues, video_path)

    with open(os.path.join(output_dir, "cuts.json"), "w", encoding="utf-8") as f:
        json.dump(cuts, f, indent=2)

    with open(os.path.join(output_dir, "summary.txt"), "w", encoding="utf-8") as f:
        f.write(summary)

    with open(os.path.join(output_dir, "music_cues.json"), "w", encoding="utf-8") as f:
        json.dump(music_cues, f, indent=2)

    if hook:
        with open(os.path.join(output_dir, "hook.json"), "w", encoding="utf-8") as f:
            json.dump(hook, f, indent=2)
        print(f"[Analyzer] Hook: {hook['start']:.1f}s – {hook['end']:.1f}s")

    with open(os.path.join(output_dir, "zoom_cues.json"), "w", encoding="utf-8") as f:
        json.dump(zoom_cues, f, indent=2)

    with open(os.path.join(output_dir, "cta.txt"), "w", encoding="utf-8") as f:
        f.write(cta)

    with open(os.path.join(output_dir, "subtitle_cues.json"), "w", encoding="utf-8") as f:
        json.dump(subtitle_cues, f, indent=2)

    print(f"[Analyzer] Done. {len(cuts)} cuts, {len(zoom_cues)} zoom cues, "
          f"{len(music_cues)} music cues, {len(subtitle_cues)} subtitle size cues.")
    print(f"[Analyzer] CTA: {cta}")
    print(f"[Analyzer] Summary: {summary[:80]}...")

    return cuts, summary, music_cues


if __name__ == "__main__":
    import sys
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "output"
    if not os.path.exists(os.path.join(out_dir, "transcript.json")):
        print("No transcript found. Run transcriber.py first.")
        sys.exit(1)
    analyze(out_dir)
