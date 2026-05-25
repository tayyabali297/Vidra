# Tayyab Review — Vidra

## 1. What We Built

**Vidra** is a fully autonomous TikTok video editing pipeline. You drop raw video clips into a folder, type an optional instruction describing how you want the edit to look, and the app produces a finished, upload-ready TikTok video with karaoke subtitles, a hook cold-open, background music, and a complete metadata file (title, description, hashtags).

**Full feature list as built:**

| Feature | Description |
|---|---|
| Multi-clip joining | Drop 1–8 clips in a named folder; they're joined in filename order |
| AI transcription | Whisper transcribes every word with exact timestamps |
| Intelligent cuts | Claude identifies dead air, filler words, false starts, tangents |
| Hook cold-open | Claude finds the most compelling 5–12 seconds and moves it to the front |
| Smart speed-up | Slow-talking segments (< 1.5 words/sec) auto-speed to 1.08× |
| Vision-guided zoom | User says "zoom on the river" — Claude Vision finds it in the frame |
| Dynamic subtitle sizing | Shouting = larger text (34pt); screaming = xlarge (44pt) |
| Karaoke subtitles | Words highlight yellow one-by-one as spoken |
| Audio cleanup | Highpass 80Hz, lowpass 12kHz, loudnorm -14 LUFS |
| Background music | Random .mp3 from music/ folder, mixed at -22dB |
| Edit instructions | Plain-English prompt box: "start with a boom, end with X" |
| TikTok metadata | Claude writes viral title, description, hashtags |
| Auto file management | Input clips move to processed_inputs/ after success |
| Clean desktop app | Dark Vidra UI, no terminal ever shown, desktop shortcut |

---

## 2. Technical Challenges and How We Solved Them

### Challenge 1: Hiding the Terminal

**The problem:** Python scripts normally force a black terminal window to open, which looks unprofessional for a desktop tool.

**The solution:** We built a GUI using `customtkinter` that runs the entire pipeline silently in the background. Two layers of protection:
1. `subprocess.Popen` with the `CREATE_NO_WINDOW` flag suppresses the terminal when the pipeline runs
2. The desktop shortcut launches `pythonw.exe` (Python's no-console variant) instead of `python.exe`, so even the app itself starts without a terminal

---

### Challenge 2: Keeping the App Responsive

**The problem:** When you click Start, the pipeline can take 5–15 minutes. A normal desktop app would freeze and say "Not Responding" the whole time.

**The solution:** `threading.Thread(target=self.run_script, daemon=True).start()` — the pipeline runs on a background thread. The main thread stays free to update the log box, respond to clicks, and keep the window alive. Every line the pipeline prints to stdout is streamed into the log box in real time.

---

### Challenge 3: Managing Files Cleanly

**The problem:** Raw input clips stayed in the `input/` folder forever, risking accidental re-processing of the same video.

**The solution:** After a successful run, `process.py` calls `shutil.move()` to relocate every input clip from `input/project-name/` to `processed_inputs/project-name/`. The input folder is always clean and ready for the next video.

---

### Challenge 4: Making the AI Follow Your Edit Instructions

**The problem:** The pipeline previously made all editing decisions automatically with no way for the user to direct the output. There was no way to say "start with the explosion" or "end with this specific line."

**The solution:** We added an Edit Instructions text box to the Vidra UI. The text is passed as an environment variable (`EDIT_PROMPT`) to the pipeline process, which passes it to Claude as a dedicated instructions block at the top of the analysis prompt:

```
EDITOR'S INSTRUCTIONS — follow these above everything else:
"Start with the most shocking moment. End with 'follow for part 2'."
```

Claude reads this before making every decision — hook selection, CTA text, cut aggressiveness, zoom subject — and follows the instructions. An empty box means Claude decides everything automatically, exactly as before.

---

### Challenge 5: Dynamic Subtitle Sizing

**The problem:** A fixed subtitle size (26pt) treats every word the same, even when the speaker is screaming. The subtitles don't visually reflect the energy of what's being said.

**The solution:** We added a 7th analysis task (TASK 7) to the Claude prompt, asking it to flag moments of shouting or screaming from the transcript text (exclamation marks, all-caps words, high-energy phrasing). Claude returns a `subtitle_cues` JSON array:

```json
[
  {"start": 22.0, "end": 24.5, "size": "large"},
  {"start": 67.1, "end": 68.8, "size": "xlarge"}
]
```

In `editor.py`, the `generate_ass_karaoke()` function checks each 4-word phrase against this list and prepends an ASS font-size override tag (`{\fs34}` or `{\fs44}`) when a match is found. Normal speech stays at 26pt. No manual keyframes, no audio analysis — Claude reads the text and flags it automatically.

---

### Challenge 6: Vision-Guided Zoom

**The problem:** The zoom effect previously always cropped from the centre of the frame. A user saying "zoom in on the river" had no way to direct where the zoom actually pointed.

**The solution:** Three-step approach:

1. **Claude identifies the subject** — if the user's edit instructions mention a zoom subject (e.g. "zoom on the river"), Claude includes a `"subject": "river"` field in the zoom cue JSON

2. **Frame extraction** — for each zoom cue that has a subject, we extract one video frame at the midpoint of that cue using FFmpeg:
   ```
   ffmpeg -ss {time} -i video.mp4 -vframes 1 frame.jpg
   ```

3. **Claude Vision locates it** — the frame is sent to Claude's vision API with the question: "Where is 'river' in this frame? Return `{"x": 0.0, "y": 0.0}` as proportional coordinates." Claude returns the position, which is stored in `zoom_cues.json` as `x` and `y` values.

In `editor.py`, the `apply_zoom_cues()` function uses these coordinates to position the crop:
```
scale=iw*1.15:ih*1.15, crop=iw/1.15:ih/1.15:x_offset:y_offset
```
The offset centres the crop window on the subject's detected position, clamped to valid frame boundaries. Falls back to centre crop if no subject was specified.

---

## 3. Architecture Walkthrough

```
  ┌──────────────────────────────────────────────────────┐
  │                Vidra Desktop App (app.py)            │
  │                                                      │
  │   VIDRA                            [⚙ settings]     │
  │   [Browse input/]                                    │
  │   Edit Instructions: [ .................. ]          │
  │   [ ▶ Start Editing ]         [ Output ↗ ]          │
  │   [ ───────── live log ──────────────────── ]        │
  └────────────────────────┬─────────────────────────────┘
                           │ subprocess.Popen (no terminal)
                           ▼
  ┌──────────────────────────────────────────────────────┐
  │               process.py  (Orchestrator)             │
  │  - Scans input/ for project folders                  │
  │  - Joins multiple clips per project                  │
  │  - Calls each agent in sequence                      │
  │  - Moves input clips to processed_inputs/ on success │
  └──────┬───────────┬──────────────┬──────────┬─────────┘
         │           │              │          │
         ▼           ▼              ▼          ▼
    transcriber   analyzer       editor   metadata_gen
      .py           .py            .py        .py
    (Whisper)   (Claude AI)    (FFmpeg)   (Claude AI)
         │           │              │          │
         ▼           ▼              ▼          ▼
   transcript   cuts.json    edited_video  metadata
     .json       hook.json      .mp4         .txt
               zoom_cues   subtitles.ass
               subtitle
               _cues.json
```

**Each file's role:**

| File | Role |
|---|---|
| `app.py` | Desktop GUI — Vidra UI, settings, live log, passes API key + edit prompt to subprocess |
| `process.py` | Orchestrator — scans input/, joins clips, calls agents in order, moves files |
| `agents/transcriber.py` | Loads Whisper, transcribes video, outputs word-level timestamps |
| `agents/analyzer.py` | Calls Claude with transcript + user instructions, outputs all editing decisions |
| `agents/editor.py` | Calls FFmpeg to assemble the final video from all analysis outputs |
| `agents/metadata_gen.py` | Calls Claude with the summary to write TikTok title/description/hashtags |

---

## 4. Code Review — Resolved and Open Items

### Resolved ✓

| Item | Status |
|---|---|
| `process.py` was missing — app could not run | ✓ Built from scratch with multi-clip folder support |
| Model was `claude-opus-4-5` (outdated) | ✓ Updated to `claude-sonnet-4-6` in analyzer.py and metadata_gen.py |
| JSON parsing from Claude response was fragile | ✓ `_strip_fences()` helper + `try/except json.JSONDecodeError` added |
| Zoom crop was off-centre (top-left default) | ✓ Fixed — crop now centred on subject position using x/y coordinates |
| API key shown in main UI (security concern) | ✓ Removed from main UI — first-launch popup only, settings gear to update |
| Output always went to same `output/` folder | ✓ Fixed — each project gets its own subfolder `output/project-name/` |

### Still Open

| Item | Notes |
|---|---|
| No retry logic for Claude API calls | If the API times out once, the whole run fails. Adding 2-3 retries with backoff would make it more robust. |
| Whisper model download has no error handling | First-run downloads ~775MB. If the download fails mid-way, the error message is unhelpful. |
| No FFmpeg version check at startup | If FFmpeg is missing or too old, the error surfaces deep in the pipeline rather than at the start. |
| `MAX_DURATION = 130` in transcriber.py is unused | Defined but never referenced. Should either enforce a pre-transcription warning or be removed. |
