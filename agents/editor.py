"""
Agent: Editor
FFmpeg-based video editor. Windows compatible.

Features:
- Hook cold-open: most compelling line prepended to video start
- Cuts + xfade transitions between topic-change gaps
- 2:10 hard cap (hook + main body together)
- Speed-up of slow-talking segments (1.08x where < 1.5 words/sec)
- Punch-in zoom on emotional peak moments
- Audio cleanup: highpass 80Hz, lowpass 12kHz, loudnorm -14 LUFS
- Background music mixing if music/ folder has .mp3 files
- Karaoke-style subtitles: words highlight yellow as spoken
- End-screen CTA overlay (last 3 seconds)

Output: output/<project>/edited_video.mp4
"""

import sys
import json
import os
import glob
import random
import subprocess
import tempfile
import shutil

MAX_DURATION   = 130.0   # 2 min 10 sec total hard cap
TRANSITION_DUR = 0.4     # seconds for xfade transitions
GAP_THRESHOLD  = 2.0     # original gaps > this → visual transition
SPEED_FACTOR   = 1.08    # speed-up for slow segments
SPEED_WPS      = 1.5     # words/sec threshold below which speed-up applies
ZOOM_SCALE     = 1.15    # zoom punch-in scale factor

TRANSITIONS = [
    "fade", "dissolve", "fadeblack",
    "wipeleft", "wiperight",
    "smoothleft", "smoothright",
    "circlecrop", "circleopen",
]


# ── helpers ──────────────────────────────────────────────────────────────────

def run(cmd, check=True, capture=True):
    print(f"  [FFmpeg] {' '.join(str(c) for c in cmd[:6])}...")
    result = subprocess.run(cmd, capture_output=capture, text=True)
    if check and result.returncode != 0:
        print(f"  [FFmpeg ERROR] {result.stderr[-600:] if result.stderr else 'unknown error'}")
        raise RuntimeError(f"FFmpeg failed: {cmd[:4]}")
    return result


def get_video_duration(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True,
    )
    return float(r.stdout.strip())


def load_optional_json(path: str, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def load_optional_text(path: str, default: str = "") -> str:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    return default


# ── segment building ──────────────────────────────────────────────────────────

def build_keep_segments(duration: float, cuts: list) -> list:
    cuts = sorted(cuts, key=lambda c: c["start"])
    keep = []
    cursor = 0.0
    for cut in cuts:
        cut_start = max(0.0, cut["start"] - 0.05)
        cut_end   = min(duration, cut["end"] + 0.05)
        if cut_start > cursor + 0.15:
            keep.append({"start": cursor, "end": cut_start})
        cursor = cut_end
    if cursor < duration - 0.15:
        keep.append({"start": cursor, "end": duration})
    return keep


def enforce_duration_cap(keep_segments: list, cap: float) -> list:
    total = 0.0
    capped = []
    for seg in keep_segments:
        seg_dur   = (seg["end"] - seg["start"]) / seg.get("speed", 1.0)
        remaining = cap - total
        if remaining <= 0:
            break
        if seg_dur <= remaining:
            capped.append(seg)
            total += seg_dur
        else:
            # Trim this segment to fill remaining time exactly
            actual_dur = remaining * seg.get("speed", 1.0)
            capped.append({**seg, "end": seg["start"] + actual_dur})
            break
    return capped


def compute_speed(seg: dict, words: list) -> float:
    """Return 1.08 if the segment is slow-talking, else 1.0."""
    dur = seg["end"] - seg["start"]
    if dur < 3.0:
        return 1.0
    count = sum(1 for w in words if seg["start"] <= w["start"] < seg["end"])
    wps = count / dur
    return SPEED_FACTOR if wps < SPEED_WPS else 1.0


# ── concatenation with transitions ────────────────────────────────────────────

def build_concat_with_transitions(segment_files: list, keep_segs: list, tmpdir: str) -> str:
    """
    Concatenate segments. Large original-timeline gaps → xfade transition.
    Small gaps (filler removals) → hard cut.
    The first element of keep_segs may be a synthetic hook segment — it always
    gets a transition after it (gap set to infinity in the caller).
    """
    n = len(segment_files)
    if n == 0:
        raise ValueError("No segments")
    out_path = os.path.join(tmpdir, "concat.mp4")
    if n == 1:
        shutil.copy(segment_files[0], out_path)
        return out_path

    use_transition = []
    for i in range(n - 1):
        gap = keep_segs[i + 1]["start"] - keep_segs[i]["end"]
        use_transition.append(gap > GAP_THRESHOLD)

    # Group consecutive hard-cut segments
    groups = []
    current_group = [(segment_files[0], keep_segs[0])]
    for i in range(1, n):
        if use_transition[i - 1]:
            groups.append(current_group)
            current_group = [(segment_files[i], keep_segs[i])]
        else:
            current_group.append((segment_files[i], keep_segs[i]))
    groups.append(current_group)

    group_clips = []
    for gi, group in enumerate(groups):
        if len(group) == 1:
            group_clips.append(group[0][0])
        else:
            list_file  = os.path.join(tmpdir, f"group_{gi}.txt")
            group_out  = os.path.join(tmpdir, f"group_{gi}.mp4")
            with open(list_file, "w", encoding="utf-8") as f:
                for sf, _ in group:
                    f.write(f"file '{sf.replace(chr(92), '/')}'\n")
            run(["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                 "-i", list_file, "-c", "copy", group_out])
            group_clips.append(group_out)

    if len(group_clips) == 1:
        shutil.copy(group_clips[0], out_path)
        return out_path

    group_durs = [get_video_duration(gc) for gc in group_clips]

    inputs       = []
    filter_parts = []
    current_v    = "0:v"
    current_a    = "0:a"
    cum_dur      = group_durs[0]
    td           = TRANSITION_DUR

    for gc in group_clips:
        inputs += ["-i", gc]

    for i in range(1, len(group_clips)):
        transition = random.choice(TRANSITIONS)
        offset     = max(0.01, cum_dur - td)
        out_v, out_a = f"xv{i}", f"xa{i}"
        filter_parts.append(
            f"[{current_v}][{i}:v]xfade=transition={transition}"
            f":duration={td:.2f}:offset={offset:.3f}[{out_v}]"
        )
        filter_parts.append(
            f"[{current_a}][{i}:a]acrossfade=d={td:.2f}:o=1[{out_a}]"
        )
        cum_dur   = cum_dur + group_durs[i] - td
        current_v = out_v
        current_a = out_a

    run(["ffmpeg", "-y"] + inputs + [
        "-filter_complex", ";".join(filter_parts),
        "-map", f"[{current_v}]", "-map", f"[{current_a}]",
        "-c:v", "libx264", "-crf", "23", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        out_path,
    ])
    return out_path


# ── zoom ──────────────────────────────────────────────────────────────────────

def apply_zoom_cues(input_path: str, zoom_cues: list, output_path: str):
    """
    Apply punch-in zoom (ZOOM_SCALE×) at specified time ranges in the edited timeline.
    Uses trim+scale+crop+concat filter to avoid slow zoompan filter.
    """
    if not zoom_cues:
        shutil.copy(input_path, output_path)
        return

    total = get_video_duration(input_path)

    # Build a sorted list of non-overlapping time boundaries
    boundaries = [0.0]
    for cue in sorted(zoom_cues, key=lambda c: c["start"]):
        s = max(0.0, min(cue["start"], total))
        e = max(s, min(cue["end"], total))
        if s > boundaries[-1]:
            boundaries.append(s)
        boundaries.append(e)
    if boundaries[-1] < total:
        boundaries.append(total)

    # Determine which intervals are zoom segments
    zoom_ranges = {(round(c["start"], 3), round(c["end"], 3)) for c in zoom_cues}
    intervals = []
    for i in range(len(boundaries) - 1):
        s, e = boundaries[i], boundaries[i + 1]
        if e - s < 0.05:
            continue
        is_zoom = any(
            zs - 0.1 <= s and e <= ze + 0.1
            for zs, ze in zoom_ranges
        )
        intervals.append((s, e, is_zoom))

    if len(intervals) <= 1:
        shutil.copy(input_path, output_path)
        return

    # Build a lookup from interval start → zoom cue (for x/y crop positioning)
    zoom_cue_lookup = {}
    for cue in zoom_cues:
        zoom_cue_lookup[round(cue["start"], 3)] = cue

    inv_z  = 1.0 / ZOOM_SCALE          # output/scaled ratio ≈ 0.8696
    inv_2z = 1.0 / (2.0 * ZOOM_SCALE)  # half output/scaled ≈ 0.4348

    # Build filter_complex
    v_parts, a_parts, v_labels, a_labels = [], [], [], []
    for idx, (s, e, is_zoom) in enumerate(intervals):
        vl, al = f"v{idx}", f"a{idx}"
        trim = f"trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS"
        if is_zoom:
            # Find the zoom cue for this interval to get optional x/y
            matching = next(
                (c for c in zoom_cues if c["start"] - 0.15 <= s <= c["start"] + 0.15),
                {}
            )
            cx = matching.get("x", 0.5)
            cy = matching.get("y", 0.5)
            # After scale=iw*ZOOM_SCALE:ih*ZOOM_SCALE, iw/ih refer to scaled dimensions.
            # Crop to original size, centered on (cx, cy) of original frame.
            crop_x = (
                f"max(0\\,min(iw-iw*{inv_z:.6f}\\,"
                f"{cx:.4f}*iw-iw*{inv_2z:.6f}))"
            )
            crop_y = (
                f"max(0\\,min(ih-ih*{inv_z:.6f}\\,"
                f"{cy:.4f}*ih-ih*{inv_2z:.6f}))"
            )
            video_f = (
                f"{trim},"
                f"scale=iw*{ZOOM_SCALE}:ih*{ZOOM_SCALE},"
                f"crop=iw*{inv_z:.6f}:ih*{inv_z:.6f}:{crop_x}:{crop_y}"
            )
        else:
            video_f = trim
        v_parts.append(f"[0:v]{video_f}[{vl}]")
        a_parts.append(
            f"[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS[{al}]"
        )
        v_labels.append(f"[{vl}]")
        a_labels.append(f"[{al}]")

    n = len(intervals)
    concat_v = "".join(v_labels) + f"concat=n={n}:v=1:a=0[vout]"
    concat_a = "".join(a_labels) + f"concat=n={n}:v=0:a=1[aout]"
    filter_complex = ";".join(v_parts + a_parts + [concat_v, concat_a])

    run([
        "ffmpeg", "-y", "-i", input_path,
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-crf", "23", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k",
        output_path,
    ])


# ── karaoke subtitles ─────────────────────────────────────────────────────────

_SUBTITLE_SIZES = {"large": 34, "xlarge": 44}


def generate_ass_karaoke(
    transcript: dict,
    keep_segments: list,
    hook_dur: float,
    hook_words: list,
    cta_text: str,
    total_dur: float,
    output_dir: str = "output",
    subtitle_cues: list = None,
) -> str:
    """
    Generate an ASS subtitle file with karaoke word-highlight effect.
    Each word fills from white → yellow (\\kf tag) as it is spoken.
    Hook words are placed at t=0. CTA appears in the last 3 seconds.
    """
    all_words = transcript.get("words", [])

    def edited_time(orig_time: float) -> float | None:
        """Map original video timestamp → edited timeline timestamp."""
        offset = hook_dur  # main body starts after hook
        for seg in keep_segments:
            seg_dur = (seg["end"] - seg["start"]) / seg.get("speed", 1.0)
            if seg["start"] <= orig_time <= seg["end"]:
                return offset + (orig_time - seg["start"]) / seg.get("speed", 1.0)
            if orig_time < seg["start"]:
                return None
            offset += seg_dur
        return None

    def ass_ts(s: float) -> str:
        s = max(0.0, s)
        h   = int(s // 3600)
        m   = int((s % 3600) // 60)
        sec = s % 60
        return f"{h}:{m:02d}:{sec:05.2f}"

    _cues = subtitle_cues or []

    def _phrase_font_size(phrase: list) -> int:
        """Return override font size if phrase falls in a subtitle_cue, else 0."""
        phrase_start = phrase[0]["start"]
        for cue in _cues:
            if cue["start"] <= phrase_start <= cue["end"]:
                return _SUBTITLE_SIZES.get(cue.get("size", ""), 0)
        return 0

    def make_events(word_list: list, time_offset: float = 0.0) -> list[str]:
        """Group word_list into phrases; return ASS Dialogue lines."""
        events = []
        phrase = []
        for w in word_list:
            phrase.append(w)
            if len(phrase) >= 4:
                events.append(_phrase_to_event(phrase, time_offset))
                phrase = []
        if phrase:
            events.append(_phrase_to_event(phrase, time_offset))
        return events

    def _phrase_to_event(phrase: list, time_offset: float) -> str:
        start = phrase[0]["start"] + time_offset
        end   = phrase[-1]["end"]  + time_offset + 0.35
        parts = []
        for w in phrase:
            dur_cs = max(1, int((w["end"] - w["start"]) * 100))
            parts.append(f"{{\\kf{dur_cs}}}{w['word']}")
        text = " ".join(parts)
        size = _phrase_font_size(phrase)
        size_tag = f"{{\\fs{size}}}" if size else ""
        return f"Dialogue: 0,{ass_ts(start)},{ass_ts(end)},Default,,0,0,0,,{size_tag}{text}"

    # --- Hook words (placed at t=0) ---
    hook_events = make_events(hook_words, time_offset=0.0)

    # --- Main body words ---
    body_word_list = []
    for w in all_words:
        t_start = edited_time(w["start"])
        t_end   = edited_time(w["end"])
        if t_start is None:
            continue
        body_word_list.append({
            "word":  w["word"],
            "start": t_start,
            "end":   t_end if t_end is not None else t_start + 0.3,
        })

    body_events = make_events(body_word_list, time_offset=0.0)

    # --- CTA at end ---
    cta_events = []
    if cta_text and total_dur > 3.0:
        cta_start = total_dur - 3.0
        cta_end   = total_dur
        safe_cta  = cta_text.replace("'", "\\'").replace(",", "\\,")
        cta_events.append(
            f"Dialogue: 0,{ass_ts(cta_start)},{ass_ts(cta_end)},"
            f"CTA,,0,0,0,,{{\\fs22}}{safe_cta}"
        )

    # --- Assemble ASS file ---
    header = """\
[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,26,&H0000FFFF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,3,1,2,10,10,80,1
Style: CTA,Arial,22,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,3,1,2,10,10,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    all_events = hook_events + body_events + cta_events
    ass_content = header + "\n".join(all_events) + "\n"

    ass_path = os.path.join(output_dir, "subtitles.ass")
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(ass_content)

    return ass_path


# ── music ─────────────────────────────────────────────────────────────────────

def get_music_file() -> str:
    music_dir = "music"
    if not os.path.isdir(music_dir):
        return None
    files = (
        glob.glob(os.path.join(music_dir, "*.mp3")) +
        glob.glob(os.path.join(music_dir, "*.m4a"))
    )
    return random.choice(files) if files else None


# ── main edit function ────────────────────────────────────────────────────────

def edit_video(video_path: str, output_dir: str = "output"):
    print(f"[Editor] Starting edit: {video_path}")
    os.makedirs(output_dir, exist_ok=True)

    # Load required files
    with open(os.path.join(output_dir, "cuts.json"), encoding="utf-8") as f:
        cuts = json.load(f)
    with open(os.path.join(output_dir, "transcript.json"), encoding="utf-8") as f:
        transcript = json.load(f)

    words    = transcript.get("words", [])
    duration = transcript["duration"]

    # Load optional enhancement files
    hook          = load_optional_json(os.path.join(output_dir, "hook.json"),          None)
    zoom_cues     = load_optional_json(os.path.join(output_dir, "zoom_cues.json"),     [])
    cta_text      = load_optional_text(os.path.join(output_dir, "cta.txt"))
    subtitle_cues = load_optional_json(os.path.join(output_dir, "subtitle_cues.json"), [])

    # ── Hook ──────────────────────────────────────────────────────────────────
    hook_dur = 0.0
    hook_words = []
    if hook:
        hook_dur = hook["end"] - hook["start"]
        # Extract words that fall within the hook timestamp range
        hook_words = [
            {
                "word":  w["word"],
                "start": w["start"] - hook["start"],   # relative to hook start
                "end":   w["end"]   - hook["start"],
            }
            for w in words
            if hook["start"] <= w["start"] < hook["end"]
        ]
        print(f"[Editor] Hook: {hook['start']:.1f}s–{hook['end']:.1f}s ({hook_dur:.1f}s)")

    # ── Keep segments ──────────────────────────────────────────────────────────
    keep = build_keep_segments(duration, cuts)
    print(f"[Editor] {len(cuts)} cuts -> {len(keep)} keep segments.")

    # Assign speed factor per segment
    for seg in keep:
        seg["speed"] = compute_speed(seg, words)
    n_sped = sum(1 for s in keep if s["speed"] > 1.0)
    if n_sped:
        print(f"[Editor] Speed-up (1.08×) applied to {n_sped} slow segment(s).")

    # Enforce 2:10 cap accounting for hook
    max_main = MAX_DURATION - hook_dur
    keep = enforce_duration_cap(keep, max_main)

    total_dur = hook_dur + sum(
        (s["end"] - s["start"]) / s.get("speed", 1.0) for s in keep
    )
    print(f"[Editor] Final duration (approx): {total_dur:.1f}s")

    n_transitions = sum(
        1 for i in range(1, len(keep))
        if keep[i]["start"] - keep[i - 1]["end"] > GAP_THRESHOLD
    )
    print(f"[Editor] {n_transitions} xfade transition(s) planned.")

    # Map zoom_cues from original → edited timeline
    def orig_to_edited(orig_time: float) -> float:
        offset = hook_dur
        for seg in keep:
            seg_dur = (seg["end"] - seg["start"]) / seg.get("speed", 1.0)
            if seg["start"] <= orig_time <= seg["end"]:
                return offset + (orig_time - seg["start"]) / seg.get("speed", 1.0)
            if orig_time < seg["start"]:
                return offset
            offset += seg_dur
        return offset

    zoom_cues_edited = []
    for z in zoom_cues:
        s_ed = orig_to_edited(z["start"])
        if s_ed >= total_dur:
            continue
        cue = {"start": s_ed, "end": orig_to_edited(z["end"])}
        if "x" in z:
            cue["x"] = z["x"]
        if "y" in z:
            cue["y"] = z["y"]
        zoom_cues_edited.append(cue)
    if zoom_cues_edited:
        print(f"[Editor] {len(zoom_cues_edited)} zoom cue(s) mapped to edited timeline.")

    with tempfile.TemporaryDirectory() as tmpdir:

        # ── Step 1: Extract hook clip ──────────────────────────────────────────
        all_seg_files  = []
        all_keep_segs  = []

        if hook:
            hook_out = os.path.join(tmpdir, "hook_seg.mp4")
            run([
                "ffmpeg", "-y",
                "-ss", str(hook["start"]),
                "-i", video_path,
                "-t", str(hook_dur),
                "-c:v", "libx264", "-crf", "23", "-preset", "fast",
                "-c:a", "aac", "-ar", "44100",
                "-avoid_negative_ts", "make_zero",
                hook_out,
            ])
            # Synthetic keep_seg for hook: give it a massive gap so xfade always fires after it
            all_seg_files.append(hook_out)
            all_keep_segs.append({"start": -9999.0, "end": hook["start"], "speed": 1.0})

        # ── Step 2: Extract keep segments (with optional speed-up) ─────────────
        for i, seg in enumerate(keep):
            seg_out = os.path.join(tmpdir, f"seg_{i:04d}.mp4")
            speed   = seg.get("speed", 1.0)
            dur     = seg["end"] - seg["start"]

            if speed > 1.0:
                run([
                    "ffmpeg", "-y",
                    "-ss", str(seg["start"]), "-i", video_path, "-t", str(dur),
                    "-vf", f"setpts=PTS/{speed:.4f}",
                    "-af", f"atempo={speed:.4f}",
                    "-c:v", "libx264", "-crf", "23", "-preset", "fast",
                    "-c:a", "aac", "-ar", "44100",
                    "-avoid_negative_ts", "make_zero",
                    seg_out,
                ])
            else:
                run([
                    "ffmpeg", "-y",
                    "-ss", str(seg["start"]), "-i", video_path, "-t", str(dur),
                    "-c:v", "libx264", "-crf", "23", "-preset", "fast",
                    "-c:a", "aac", "-ar", "44100",
                    "-avoid_negative_ts", "make_zero",
                    seg_out,
                ])
            all_seg_files.append(seg_out)
            all_keep_segs.append(seg)

        # ── Step 3: Concatenate with transitions ───────────────────────────────
        concat_out = build_concat_with_transitions(all_seg_files, all_keep_segs, tmpdir)

        # ── Step 4: Apply zoom cues ────────────────────────────────────────────
        zoom_out = os.path.join(tmpdir, "zoomed.mp4")
        if zoom_cues_edited:
            apply_zoom_cues(concat_out, zoom_cues_edited, zoom_out)
        else:
            shutil.copy(concat_out, zoom_out)

        # ── Step 5: Audio cleanup ──────────────────────────────────────────────
        audio_clean = os.path.join(tmpdir, "audio_clean.mp4")
        run([
            "ffmpeg", "-y", "-i", zoom_out,
            "-af", "highpass=f=80,lowpass=f=12000,loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            audio_clean,
        ])

        # ── Step 6: Background music ───────────────────────────────────────────
        music_file = get_music_file()
        premixed   = os.path.join(tmpdir, "premixed.mp4")

        if music_file:
            print(f"[Editor] Adding music: {os.path.basename(music_file)}")
            run([
                "ffmpeg", "-y",
                "-i", audio_clean,
                "-stream_loop", "-1", "-i", music_file,
                "-filter_complex", (
                    "[1:a]volume=0.08,"
                    "afade=t=in:st=0:d=1.5,"
                    f"afade=t=out:st={total_dur - 1.5:.2f}:d=1.5[music];"
                    "[0:a][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
                ),
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                premixed,
            ])
        else:
            print("[Editor] No music files — add .mp3 to music/ folder to enable.")
            shutil.copy(audio_clean, premixed)

        # ── Step 7: Karaoke subtitles + CTA ───────────────────────────────────
        real_dur = get_video_duration(premixed)
        ass_path = generate_ass_karaoke(
            transcript    = transcript,
            keep_segments = keep,
            hook_dur      = hook_dur,
            hook_words    = hook_words,
            cta_text      = cta_text,
            total_dur     = real_dur,
            output_dir    = output_dir,
            subtitle_cues = subtitle_cues,
        )

        final_path      = os.path.join(output_dir, "edited_video.mp4")
        ass_ffmpeg_path = ass_path.replace("\\", "/")

        run([
            "ffmpeg", "-y",
            "-i", premixed,
            "-vf", f"ass={ass_ffmpeg_path}",
            "-c:v", "libx264", "-crf", "23", "-preset", "fast",
            "-c:a", "copy",
            final_path,
        ])

    print(f"[Editor] Done. Output: {final_path}")
    return final_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python agents/editor.py <video_path> [output_dir]")
        sys.exit(1)

    vp      = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "output"

    if not os.path.exists(vp):
        print(f"File not found: {vp}")
        sys.exit(1)
    if not os.path.exists(os.path.join(out_dir, "cuts.json")):
        print(f"No cuts.json in {out_dir}. Run analyzer.py first.")
        sys.exit(1)

    edit_video(vp, out_dir)
