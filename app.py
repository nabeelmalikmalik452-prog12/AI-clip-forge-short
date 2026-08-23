import streamlit as st
import subprocess
import os
import json
import glob
import shutil
import requests

st.set_page_config(page_title="Clip Karo - AI Short Clip Maker", page_icon="✂️", layout="centered")

WORKDIR = "work"
os.makedirs(WORKDIR, exist_ok=True)

st.title("✂️ Clip Karo — Long Video se Short Clips")
st.caption("YouTube link paste karein, AI khud hook/trending/story-telling parts dhoond ke short clips bana dega — bilkul free.")

with st.sidebar:
    st.header("⚙️ Settings")
    st.markdown(
        "**Groq API Key chahiye (FREE)**\n\n"
        "1. [console.groq.com](https://console.groq.com/keys) pe jayein\n"
        "2. Free sign up karein (credit card nahi chahiye)\n"
        "3. 'Create API Key' pe click karein\n"
        "4. Neeche paste karein"
    )
    groq_key = st.text_input("Groq API Key", type="password")
    num_clips = st.slider("Kitni clips chahiye?", 1, 10, 5)
    clip_len_hint = st.select_slider(
        "Clip ki length", options=["Chhoti (15-30s)", "Medium (30-60s)", "Lambi (60-90s)"], value="Medium (30-60s)"
    )
    vertical = st.checkbox("Vertical (9:16) format mein crop karein — Shorts/Reels ke liye", value=True)

url = st.text_input("🔗 YouTube Video Link", placeholder="https://www.youtube.com/watch?v=...")

go = st.button("🚀 Clips Banao", type="primary", use_container_width=True)


def clean_workdir():
    shutil.rmtree(WORKDIR, ignore_errors=True)
    os.makedirs(WORKDIR, exist_ok=True)


def download_video(url):
    out_path = os.path.join(WORKDIR, "source.mp4")
    cmd = [
        "yt-dlp", "-f", "best[ext=mp4]/best",
        "-o", out_path, url
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not os.path.exists(out_path):
        raise RuntimeError(f"Video download nahi ho saka:\n{result.stderr[-800:]}")
    return out_path


def extract_audio(video_path):
    audio_path = os.path.join(WORKDIR, "audio.mp3")
    cmd = ["ffmpeg", "-y", "-i", video_path, "-vn", "-ar", "16000", "-ac", "1", "-b:a", "64k", audio_path]
    subprocess.run(cmd, capture_output=True, text=True)
    return audio_path


def transcribe_with_groq(audio_path, api_key):
    url = "https://api.groq.com/openai/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"}
    with open(audio_path, "rb") as f:
        files = {"file": (os.path.basename(audio_path), f, "audio/mpeg")}
        data = {"model": "whisper-large-v3", "response_format": "verbose_json"}
        resp = requests.post(url, headers=headers, files=files, data=data, timeout=300)
    if resp.status_code != 200:
        raise RuntimeError(f"Transcription fail hui: {resp.text[:500]}")
    return resp.json()


def build_transcript_text(transcript_json):
    segments = transcript_json.get("segments", [])
    lines = []
    for seg in segments:
        start = round(seg["start"], 1)
        end = round(seg["end"], 1)
        text = seg["text"].strip()
        lines.append(f"[{start}s - {end}s] {text}")
    return "\n".join(lines), segments


def find_highlights_with_groq(transcript_text, api_key, n_clips, length_hint):
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    length_map = {
        "Chhoti (15-30s)": "15 to 30 seconds",
        "Medium (30-60s)": "30 to 60 seconds",
        "Lambi (60-90s)": "60 to 90 seconds",
    }
    target_len = length_map.get(length_hint, "30 to 60 seconds")

    system_prompt = (
        "You are an expert short-form video editor who finds viral-worthy moments in long videos "
        "for platforms like TikTok, YouTube Shorts, and Instagram Reels. You are analyzing a timestamped "
        "transcript. Identify the strongest self-contained moments: strong hooks (opening lines that grab "
        "attention), emotional or surprising story beats, punchy statements, or trending/quotable moments. "
        "Each clip must make sense on its own without extra context."
    )
    user_prompt = (
        f"Here is a timestamped transcript:\n\n{transcript_text}\n\n"
        f"Pick the {n_clips} best moments for short clips. Each clip should be roughly {target_len} long. "
        "Respond ONLY with valid JSON, no markdown, no explanation, in this exact format:\n"
        '{"clips": [{"start": 12.5, "end": 45.0, "title": "short catchy title", "reason": "why this hooks viewers"}]}'
    )

    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.4,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=120)
    if resp.status_code != 200:
        raise RuntimeError(f"AI analysis fail hui: {resp.text[:500]}")

    content = resp.json()["choices"][0]["message"]["content"].strip()
    content = content.replace("```json", "").replace("```", "").strip()
    data = json.loads(content)
    return data.get("clips", [])


def cut_clip(video_path, start, end, out_path, vertical=False):
    duration = max(1, end - start)
    if vertical:
        vf = "crop=ih*9/16:ih,scale=1080:1920"
        cmd = [
            "ffmpeg", "-y", "-ss", str(start), "-i", video_path, "-t", str(duration),
            "-vf", vf, "-c:v", "libx264", "-c:a", "aac", "-preset", "veryfast", out_path
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-ss", str(start), "-i", video_path, "-t", str(duration),
            "-c:v", "libx264", "-c:a", "aac", "-preset", "veryfast", out_path
        ]
    subprocess.run(cmd, capture_output=True, text=True)
    return out_path


if go:
    if not url.strip():
        st.error("Pehle YouTube link daalein.")
    elif not groq_key.strip():
        st.error("Pehle sidebar mein apni free Groq API key daalein.")
    else:
        clean_workdir()
        try:
            with st.status("Video download ho rahi hai...", expanded=True) as status:
                video_path = download_video(url)
                status.update(label="Audio nikala ja raha hai...")
                audio_path = extract_audio(video_path)

                status.update(label="AI transcript bana raha hai (Groq Whisper)...")
                transcript_json = transcribe_with_groq(audio_path, groq_key)
                transcript_text, segments = build_transcript_text(transcript_json)

                status.update(label="AI hook/trending moments dhoond raha hai...")
                clips = find_highlights_with_groq(transcript_text, groq_key, num_clips, clip_len_hint)

                if not clips:
                    status.update(label="Koi clip nahi mil saki.", state="error")
                    st.error("AI ko koi acha moment nahi mila. Doosri video try karein.")
                else:
                    status.update(label=f"{len(clips)} clips kaati ja rahi hain...")
                    results = []
                    for i, c in enumerate(clips):
                        out_path = os.path.join(WORKDIR, f"clip_{i+1}.mp4")
                        cut_clip(video_path, float(c["start"]), float(c["end"]), out_path, vertical=vertical)
                        results.append((out_path, c))

                    status.update(label="Mukammal! Neeche clips dekhein.", state="complete")

            st.success(f"✅ {len(results)} clips ban gayi hain!")
            for out_path, c in results:
                if os.path.exists(out_path):
                    st.subheader(f"🎬 {c.get('title', 'Clip')}")
                    st.caption(f"{c.get('reason', '')}  |  {c['start']}s → {c['end']}s")
                    st.video(out_path)
                    with open(out_path, "rb") as f:
                        st.download_button(
                            "⬇️ Download Clip", f, file_name=os.path.basename(out_path),
                            mime="video/mp4", key=out_path
                        )
        except Exception as e:
            st.error(f"Kuch masla ho gaya: {e}")

st.markdown("---")
st.caption("Made with yt-dlp + ffmpeg + Groq (free Whisper & Llama). Sirf apne ya permission-wale videos pe use karein.")
