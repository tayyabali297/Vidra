import os
import sys
import glob
import shutil
import subprocess
import tempfile

try:
    from agents.transcriber import transcribe
    from agents.analyzer import analyze
    from agents.editor import edit_video
    from agents.metadata_gen import generate_metadata
except ImportError as e:
    print(f"[Process] ERROR: Could not import agents — check the agents/ folder: {e}")
    sys.exit(1)


def concat_clips(clip_paths: list, output_path: str):
    if len(clip_paths) == 1:
        shutil.copy(clip_paths[0], output_path)
        return

    for clip in clip_paths:
        if not os.path.exists(clip):
            raise FileNotFoundError(f"Clip not found: {clip}")

    # NamedTemporaryFile with delete=False avoids fd-leak on Windows
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", delete=False, encoding="utf-8"
    ) as tf:
        list_file = tf.name
        for clip in clip_paths:
            # FFmpeg concat demuxer expects forward slashes even on Windows
            tf.write(f"file '{clip.replace(chr(92), '/')}'\n")

    try:
        result = subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", list_file,
                "-c:v", "libx264", "-crf", "23", "-preset", "fast",
                "-c:a", "aac", "-ar", "44100",
                output_path,
            ],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode != 0:
            print(f"[Process] FFmpeg concat error:\n{result.stderr}")
            raise RuntimeError("FFmpeg failed to join clips")
    finally:
        if os.path.exists(list_file):
            os.unlink(list_file)


def process_project(project_name: str, clip_paths: list,
                    output_base: str = "output",
                    processed_base: str = "processed_inputs",
                    edit_prompt: str = ""):
    print(f"\n{'=' * 52}")
    print(f"[Process] Project : {project_name}")
    print(f"[Process] Clips   : {len(clip_paths)}")
    for i, c in enumerate(clip_paths, 1):
        print(f"[Process]   {i}. {os.path.basename(c)}")
    print(f"{'=' * 52}")

    output_dir = os.path.join(output_base, project_name)
    os.makedirs(output_dir, exist_ok=True)

    # Step 1 — join clips if more than one
    combined_path = os.path.join(output_dir, "combined.mp4")
    if len(clip_paths) > 1:
        print(f"[Process] Joining {len(clip_paths)} clips into one video...")
        concat_clips(clip_paths, combined_path)
        video_path = combined_path
        print(f"[Process] Joined: {combined_path}")
    else:
        video_path = clip_paths[0]

    # Step 2 — transcribe
    print(f"\n[Process] Step 1/4 — Transcribing...")
    transcribe(video_path, output_dir)

    # Step 3 — analyze (cuts, hook, zoom, CTA, summary)
    print(f"\n[Process] Step 2/4 — Analyzing with AI...")
    analyze(output_dir, user_instructions=edit_prompt, video_path=video_path)

    # Step 4 — edit video
    print(f"\n[Process] Step 3/4 — Editing video...")
    edit_video(video_path, output_dir)

    # Step 5 — generate TikTok metadata
    print(f"\n[Process] Step 4/4 — Generating metadata...")
    generate_metadata(output_dir)

    # Step 6 — move input clips to processed_inputs/
    processed_dir = os.path.join(processed_base, project_name)
    os.makedirs(processed_dir, exist_ok=True)
    for clip in clip_paths:
        dest = os.path.join(processed_dir, os.path.basename(clip))
        shutil.move(clip, dest)
        print(f"[Process] Moved: {os.path.basename(clip)} → processed_inputs/{project_name}/")

    # Step 7 — delete combined.mp4 (temporary join, no longer needed)
    if os.path.exists(combined_path) and video_path == combined_path:
        try:
            os.remove(combined_path)
        except OSError as e:
            print(f"[Process] Warning: could not delete temporary join file: {e}")

    final_video = os.path.join(output_dir, "edited_video.mp4")
    print(f"\n[Process] Done: {project_name}")
    print(f"[Process] Output → {final_video}")


def find_projects(input_base: str) -> list:
    """
    Returns (project_name, [clip_paths]) for each project found.
    Subfolders in input/ = one project each.
    Loose video files directly in input/ = one "default" project.
    """
    supported = ("*.mp4", "*.mov", "*.mkv", "*.MP4", "*.MOV", "*.MKV")
    projects = []

    for entry in sorted(os.listdir(input_base)):
        folder_path = os.path.join(input_base, entry)
        if not os.path.isdir(folder_path):
            continue
        clips = sorted(set(
            c for pat in supported
            for c in glob.glob(os.path.join(folder_path, pat))
        ))
        if clips:
            projects.append((entry, clips))
        else:
            print(f"[Process] Skipped '{entry}' — no .mp4/.mov/.mkv files found inside.")

    loose_clips = sorted(set(
        c for pat in supported
        for c in glob.glob(os.path.join(input_base, pat))
    ))
    if loose_clips:
        projects.append(("default", loose_clips))

    return projects


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("[Process] ERROR: ANTHROPIC_API_KEY is not set.")
        print("[Process] Enter your API key in the app before clicking Start.")
        sys.exit(1)

    input_base = "input"
    os.makedirs(input_base, exist_ok=True)

    projects = find_projects(input_base)

    if not projects:
        print("[Process] No videos found in the input/ folder.")
        print("[Process] Create a subfolder (e.g. input/video_one/) and add .mp4 files to it.")
        sys.exit(1)

    edit_prompt = os.environ.get("EDIT_PROMPT", "").strip()
    if edit_prompt:
        print(f"[Process] Edit instructions: {edit_prompt[:80]}{'...' if len(edit_prompt) > 80 else ''}")

    print(f"[Process] Found {len(projects)} project(s) to process.")

    success_count = 0
    fail_count = 0

    for project_name, clip_paths in projects:
        try:
            process_project(project_name, clip_paths, edit_prompt=edit_prompt)
            success_count += 1
        except FileNotFoundError as e:
            print(f"\n[Process] FILE NOT FOUND in '{project_name}': {e}")
            fail_count += 1
        except RuntimeError as e:
            print(f"\n[Process] PROCESSING ERROR in '{project_name}': {e}")
            fail_count += 1
        except Exception as e:
            print(f"\n[Process] UNEXPECTED ERROR in '{project_name}': {type(e).__name__}: {e}")
            fail_count += 1

    print(f"\n{'=' * 52}")
    print(f"[Process] {success_count} project(s) succeeded, {fail_count} failed.")
    print(f"{'=' * 52}")

    sys.exit(0 if fail_count == 0 else 1)


if __name__ == "__main__":
    main()
