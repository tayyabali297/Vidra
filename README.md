# Vidra — Autonomous TikTok Video Pipeline

You drop raw footage into a folder. Vidra transcribes it, cuts the dead air, reorders the hook to the front, speeds up slow parts, zooms in on emotional peaks, burns in karaoke-style subtitles, mixes background music, and writes the title, description and hashtags. You get back one upload-ready video and one text file. That's it.

You can also type a plain-English instruction — "start with the most shocking moment, end with 'follow for part 2'" — and the AI edits the video exactly the way you described.

---

## Pipeline Diagram

```
╔══════════════════════════════════════════════════════════════╗
║                      VIDRA PIPELINE                          ║
╚══════════════════════════════════════════════════════════════╝

  input/my-video/
  ├── 01.mp4 ─┐
  ├── 02.mp4 ─┼──► [1] JOIN CLIPS ────────────► combined.mp4
  └── 03.mp4 ─┘        (FFmpeg concat)
                               │
                               ▼
                   [2] TRANSCRIBE ───────────► transcript.json
                       (Whisper)               every word + timestamp
                               │
                               ▼
                   [3] ANALYZE ─────────────► cuts.json
                       (Claude AI)             hook.json
                               │               zoom_cues.json
                               │               subtitle_cues.json
                               │               music_cues.json
                               │               cta.txt
                               │               summary.txt
                               ▼
                   [4] EDIT ──────────────────────────────────────┐
                       (FFmpeg)                                    │
                        ├─ hook moved to front                     │
                        ├─ cuts applied with transitions           │
                        ├─ slow parts sped up 1.08×               │
                        ├─ vision-guided zoom applied              ├► edited_video.mp4
                        ├─ audio cleaned (-14 LUFS)                │
                        ├─ background music mixed                  │
                        └─ karaoke subtitles burned in             │
                               │                                   │
                               ▼
                   [5] METADATA ─────────────► metadata.txt
                       (Claude AI)             title, description, hashtags

  output/my-video/
  ├── edited_video.mp4  ◄── upload this to TikTok
  └── metadata.txt      ◄── copy-paste title & hashtags
```

---

## App Architecture

```
  ┌──────────────────────────────────────────────────────┐
  │                Vidra Desktop App (app.py)            │
  │                                                      │
  │   VIDRA                            [⚙ settings]     │
  │                                                      │
  │   ┌──────────────────────────────────────────────┐   │
  │   │  Drop clips into input/  [Browse input/]     │   │
  │   └──────────────────────────────────────────────┘   │
  │                                                      │
  │   Edit Instructions:                                 │
  │   ┌──────────────────────────────────────────────┐   │
  │   │ "Start with the most shocking moment..."     │   │
  │   └──────────────────────────────────────────────┘   │
  │                                                      │
  │   [ ▶  Start Editing ]          [ Output ↗ ]        │
  │                                                      │
  │   ▸ Step 2/4 — Analyzing with AI...                 │
  └────────────────────────┬─────────────────────────────┘
                           │ subprocess.Popen()
                           │ (no terminal window ever shown)
                           ▼
  ┌──────────────────────────────────────────────────────┐
  │               process.py  (Orchestrator)             │
  └──────┬───────────┬──────────────┬──────────┬─────────┘
         │           │              │          │
         ▼           ▼              ▼          ▼
    transcriber   analyzer       editor   metadata_gen
      .py           .py            .py        .py
    (Whisper)   (Claude AI)    (FFmpeg)   (Claude AI)
```

---

## Edit Instructions Feature

```
  You type:                        Claude receives:
  ┌────────────────────────┐       ┌────────────────────────────────────┐
  │ "Start with the most   │       │ TRANSCRIPT + YOUR INSTRUCTIONS     │
  │ shocking moment.       │  ──►  │                                    │
  │ Use fast cuts.         │       │ → Hook:  picks t=0:45–0:52         │
  │ End with 'follow for   │       │ → CTA:   "follow for part 2"       │
  │ part 2'.               │       │ → Cuts:  aggressive pacing         │
  │ Zoom in on the river." │       │ → Zoom:  subject = "river"         │
  └────────────────────────┘       │           ↓                        │
                                   │   Claude Vision extracts frame     │
                                   │   and finds where river is         │
                                   └────────────────────────────────────┘
```

Leave it blank and Claude decides everything automatically.

---

## Dynamic Subtitle Sizing

```
  What you said:                     What appears on screen:

  "and then I walked in..."   ──►    and then I walked in...   (normal 26pt)
  "AND IT WAS ON FIRE!"       ──►    AND IT WAS ON FIRE!       (xlarge 44pt)
  "so I just stood there..."  ──►    so I just stood there...  (normal 26pt)
  "I could not believe it!"   ──►    I could not believe it!   (large 34pt)

  Claude reads the transcript and flags shouting/screaming moments.
  The subtitle text grows automatically — no manual keyframes needed.
```

---

## What It Does (in plain English)

| Step | What happens | Tool used |
|---|---|---|
| Join clips | Multiple clips stitched together in filename order | FFmpeg |
| Transcribe | Every word transcribed with exact timestamps | Whisper (small model) |
| Analyze | AI reads transcript: decides cuts, hook, zoom, CTA, subtitle sizes | Claude API |
| Edit | Hook moved to front, cuts applied, speed adjusted, zoom applied, audio cleaned, music mixed | FFmpeg |
| Subtitles | Words highlight yellow one-by-one as spoken (karaoke). Screaming = bigger text | FFmpeg ASS |
| Metadata | AI writes viral TikTok title, description and hashtags | Claude API |

---

## Folder Structure

```
Vidra/
├── input/                     ← drop your footage here
│   └── your-video-name/       ← one folder per video
│       ├── 01.mp4
│       └── 02.mp4
│
├── output/                    ← finished files appear here
│   └── your-video-name/
│       ├── edited_video.mp4      ← upload this to TikTok
│       ├── metadata.txt          ← title, description, hashtags
│       ├── transcript.json       ← every word with timestamps
│       ├── cuts.json             ← what was cut and why
│       ├── hook.json             ← cold-open moment selected
│       ├── zoom_cues.json        ← where zoom was applied
│       ├── subtitle_cues.json    ← emphasis moments for larger text
│       └── subtitles.ass         ← subtitle file
│
├── music/                     ← drop royalty-free .mp3 files here (optional)
│
├── agents/
│   ├── transcriber.py         ← Whisper transcription
│   ├── analyzer.py            ← Claude analysis
│   ├── editor.py              ← FFmpeg editing
│   └── metadata_gen.py        ← Claude metadata
│
├── app.py                     ← desktop GUI (Vidra)
├── process.py                 ← pipeline orchestrator
└── README.md
```

---

## How the Editing Actually Works

### 1. Joining Clips
Multiple clips are normalised to the same codec and concatenated in alphabetical filename order. Name them `01.mp4`, `02.mp4` to control the order.

### 2. Transcription
Whisper (`small` model) produces word-level timestamps — it knows exactly when each individual word starts and ends. This is what makes every downstream step possible.

### 3. Analysis (Claude reads the transcript)
Claude reads the full transcript and makes 7 decisions:

- **Cuts** — silences over 1.2s, filler words, false starts, tangents
- **Summary** — 3-4 sentences describing the content (used for metadata)
- **Music cues** — where background music adds energy
- **Hook** — the single most attention-grabbing moment (5-12s). Moved to the very beginning as a cold open
- **Zoom cues** — 2-4 emotional peaks for a 1.15× punch-in zoom. If you specified a subject ("zoom on the river"), Claude Vision extracts the frame and locates the subject's position
- **CTA** — short end-screen call-to-action
- **Subtitle size cues** — moments of shouting or intense emphasis that get larger subtitle text (large=34pt, xlarge=44pt)

If you typed Edit Instructions, Claude follows them above all defaults.

### 4. Editing (FFmpeg does the work)

**Hook** — extracted and prepended. The 2:10 cap is split: hook time + main body time.

**Cuts** — kept segments extracted individually. Small gaps (filler removals) → hard cut. Large gaps (topic changes) → random xfade transition: fade, dissolve, wipe, circle crop, etc.

**Speed-up** — segments under 1.5 words/second are sped to 1.08×. Both video (`setpts`) and audio (`atempo`) adjusted. Tightens pacing without sounding unnatural.

**Zoom** — clip split at zoom boundaries. Target sections scaled 1.15×, then cropped back to original size, centred on the subject's detected position. Clean static punch-in, no slow zoompan filter.

**Audio cleanup** — highpass 80Hz (removes hum), lowpass 12kHz (removes hiss), loudness normalised to -14 LUFS (standard for mobile).

**Music** — if `.mp3` files are in `music/`, one is picked at random, looped, mixed at -22dB under voice, faded 1.5s at each edge.

**Subtitles** — words grouped into 4-word phrases. Each phrase is one subtitle event. Words highlight white→yellow using the ASS `\kf` karaoke tag. Emphasis moments (from subtitle_cues) get font-size overrides. CTA text covers the last 3 seconds.

**Duration cap** — always 2:10 or under. Trimmed from the end if needed.

### 5. Metadata
Claude reads the summary and writes:
- **Title** — under 100 characters, opens with hook or tension
- **Description** — 2-3 conversational sentences with CTA
- **Hashtags** — 6-8 tags mixing niche and broad reach

---

## Setup (one-time)

### Requirements
- Python 3.10 or higher
- FFmpeg installed and in your PATH
- An Anthropic API key (get one at console.anthropic.com)

### Install Python packages
```bash
pip install openai-whisper anthropic customtkinter torch
```

### Install FFmpeg (Windows)
1. Download from [ffmpeg.org/download.html](https://ffmpeg.org/download.html) — get the full build
2. Extract the zip
3. Add the `bin` folder to your Windows PATH

### API Key (one-time setup)
Open the Vidra app — on first launch a popup asks for your key. Enter it once and it's saved. You'll never be asked again.

Alternatively, set it as a Windows environment variable:
1. `Win + S` → search "Environment Variables" → open it
2. Under User Variables → New → Name: `ANTHROPIC_API_KEY`, Value: your key
3. OK → OK → OK

### Optional: background music
Drop any royalty-free `.mp3` files into the `music/` folder. Free sources:
- [pixabay.com/music](https://pixabay.com/music/) — no attribution needed
- YouTube Audio Library

---

## Daily Usage

### Option 1: Desktop App (Recommended)
1. Double-click the **Vidra** shortcut on your desktop
2. *(First time only)* Enter your API key when prompted — saved automatically
3. Create a folder inside `input/` and drop your clips in
4. *(Optional)* Type edit instructions in the box — e.g. "Start with the most shocking moment. End with 'follow for part 2'."
5. Click **▶ Start Editing** and watch the live log
6. When done, click **Output ↗** to open the output folder
7. Your original clips have been moved to `processed_inputs/` automatically

### Option 2: Terminal
```bash
# 1. Drop clips into a named subfolder
mkdir input/my-video
# (copy your clips there)

# 2. Run
python process.py

# 3. Pick up output
# output/my-video/edited_video.mp4
# output/my-video/metadata.txt
```

---

## Editing Rules

| Rule | Value |
|---|---|
| Max video duration | 2 minutes 10 seconds |
| Subtitle font | Arial Bold |
| Subtitle size (normal) | 26pt |
| Subtitle size (large / shouting) | 34pt |
| Subtitle size (xlarge / screaming) | 44pt |
| Subtitle colour | White → yellow highlight (karaoke) |
| Subtitle position | Bottom centre, 80px from bottom |
| Audio normalisation | -14 LUFS |
| Audio highpass | 80Hz |
| Audio lowpass | 12kHz |
| Music volume | -22dB under voice |
| Music fade | 1.5s in and out |
| Speed-up threshold | < 1.5 words/second |
| Speed-up amount | 1.08× |
| Zoom scale | 1.15× |
| Hook length | 5–12 seconds |
| CTA duration | Last 3 seconds |

---

## Where Everything Comes From

| Output file | Created by | Step |
|---|---|---|
| `combined.mp4` | FFmpeg (process.py) | 0 — only if multiple clips |
| `transcript.json` | Whisper via transcriber.py | 1 |
| `cuts.json` | Claude via analyzer.py | 2 |
| `summary.txt` | Claude via analyzer.py | 2 |
| `music_cues.json` | Claude via analyzer.py | 2 |
| `hook.json` | Claude via analyzer.py | 2 |
| `zoom_cues.json` | Claude via analyzer.py | 2 |
| `cta.txt` | Claude via analyzer.py | 2 |
| `subtitle_cues.json` | Claude via analyzer.py | 2 |
| `subtitles.ass` | editor.py | 3 |
| `edited_video.mp4` | FFmpeg via editor.py | 3 |
| `metadata.txt` | Claude via metadata_gen.py | 4 |
