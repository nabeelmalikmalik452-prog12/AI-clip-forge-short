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
        "**Gemini API Key chahiye (FREE)**\n\n"
        "1. [aistudio.google.com/apikey](https://aistudio.google.com/apikey) pe jayein\n"
        "2. Apne Gmail/Google account se sign in karein (jo already login hai)\n"
        "3. 'Create API Key' pe click karein\n"
        "4. Neeche paste karein"
    )
    groq_key = st.text_input("Gemini API Key", type="password")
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


def get_deno_path():
    try:
        import deno
        return deno.find_deno_bin()
    except Exception:
        return None


def download_video(url):
    out_path = os.path.join(WORKDIR, "source.mp4")
    cmd = ["yt-dlp", "-f", "best[ext=mp4]/best"]
    deno_path = get_deno_path()
    if deno_path:
        cmd += ["--js-runtimes", f"deno:{deno_path}"]
    cmd += ["-o", out_path, url]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not os.path.exists(out_path):
        raise RuntimeError(f"Video download nahi ho saka:\n{result.stderr[-800:]}")
    return out_path


def extract_audio(video_path):
    audio_path = os.path.join(WORKDIR, "audio.mp3")
    cmd = ["ffmpeg", "-y", "-i", video_path, "-vn", "-ar", "16000", "-ac", "1", "-b:a", "64k", audio_path]
    subprocess.run(cmd, capture_output=True, text=True)
    return audio_path


def transcribe_and_find_highlights_with_gemini(audio_path, api_key, n_clips, length_hint):
    import base64

    length_map = {
        "Chhoti (15-30s)": "15 to 30 seconds",
        "Medium (30-60s)": "30 to 60 seconds",
        "Lambi (60-90s)": "60 to 90 seconds",
    }
    target_len = length_map.get(length_hint, "30 to 60 seconds")

    with open(audio_path, "rb") as f:
        audio_b64 = base64.b64encode(f.read()).decode("utf-8")

    prompt = (
        "You are an expert short-form video editor who finds viral-worthy moments in long videos "
        "for platforms like TikTok, YouTube Shorts, and Instagram Reels. Listen to this full audio "
        "carefully and identify the strongest self-contained moments: strong hooks (opening lines that "
        "grab attention), emotional or surprising story beats, punchy statements, or trending/quotable "
        "moments. Each clip must make sense on its own without extra context.\n\n"
        f"Pick the {n_clips} best moments for short clips. Each clip should be roughly {target_len} long. "
        "Give exact start and end timestamps in seconds from the beginning of the audio.\n\n"
        "Respond ONLY with valid JSON, no markdown, no explanation, in this exact format:\n"
        '{"clips": [{"start": 12.5, "end": 45.0, "title": "short catchy title", "reason": "why this hooks viewers"}]}'
    )

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.0-flash:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": "audio/mp3", "data": audio_b64}},
                {"text": prompt},
            ]
        }],
        "generationConfig": {"temperature": 0.4},
    }
    resp = requests.post(url, json=payload, timeout=300)
    if resp.status_code != 200:
        raise RuntimeError(f"AI analysis fail hui: {resp.text[:500]}")

    content = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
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
        st.error("Pehle sidebar mein apni free Gemini API key daalein.")
    else:
        clean_workdir()
        try:
            with st.status("Video download ho rahi hai...", expanded=True) as status:
                video_path = download_video(url)
                status.update(label="Audio nikala ja raha hai...")
                audio_path = extract_audio(video_path)

                status.update(label="AI audio sun kar hook/trending moments dhoond raha hai...")
                clips = transcribe_and_find_highlights_with_gemini(audio_path, groq_key, num_clips, clip_len_hint)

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
st.caption("Made with yt-dlp + ffmpeg + Google Gemini (free tier). Sirf apne ya permission-wale videos pe use karein.")
