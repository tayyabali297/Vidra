"""
Agent: Metadata Generator
Reads summary.txt, calls Claude to write TikTok title, description, hashtags.
Output: output/metadata.txt
"""

import os
import anthropic

client = anthropic.Anthropic()


def generate_metadata(output_dir: str = "output"):
    print("[Metadata] Generating TikTok metadata...")

    summary_path = os.path.join(output_dir, "summary.txt")
    with open(summary_path, encoding="utf-8") as f:
        summary = f.read().strip()

    prompt = f"""You are a TikTok content strategist. Write viral metadata for this video.

VIDEO SUMMARY:
{summary}

Rules:
- Title: under 100 characters, open with a hook or tension, makes people want to watch
- Description: 2-3 sentences max, conversational, no corporate speak, add a CTA if natural
- Hashtags: 6-8 tags, mix niche and broad reach, all lowercase

Return ONLY this format, nothing else:

TITLE:
[title here]

DESCRIPTION:
[description here]

HASHTAGS:
[#tag1 #tag2 #tag3 ...]"""

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}]
    )

    metadata = response.content[0].text.strip()

    out_path = os.path.join(output_dir, "metadata.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(metadata)

    print("[Metadata] Done.\n")
    print("-" * 40)
    print(metadata)
    print("-" * 40)

    return metadata


if __name__ == "__main__":
    import sys
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "output"
    if not os.path.exists(os.path.join(out_dir, "summary.txt")):
        print("No summary.txt found. Run analyzer.py first.")
        exit(1)
    generate_metadata(out_dir)
