import os
import json
import asyncio
import subprocess
import textwrap
import feedparser
import requests
import edge_tts
import google.generativeai as genai
from PIL import Image, ImageDraw, ImageFont

# GitHub Secrets থেকে API Keys লোড করা
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
FB_PAGE_ID = os.environ.get("FB_PAGE_ID")
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN")

# আরএসএস ফিডের তালিকা (চাইলে আরও যোগ করতে পারেন)
RSS_FEEDS = [
    "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://feeds.bbci.co.uk/news/world/rss.xml"
]

POSTED_FILE = "posted.txt"

def get_new_article():
    if os.path.exists(POSTED_FILE):
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            posted_links = set(f.read().splitlines())
    else:
        posted_links = set()

    for feed_url in RSS_FEEDS:
        feed = feedparser.parse(feed_url)
        for entry in feed.entries:
            if entry.link not in posted_links:
                return entry
    return None

def generate_bangla_content(title, summary):
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-1.5-flash")
    
    prompt = f"""
    News Title: {title}
    News Summary: {summary}
    
    উপরের তথ্য থেকে নিচের ৩টি অংশ বাংলায় তৈরি করো এবং শুধুমাত্র JSON ফরম্যাটে উত্তর দাও:
    1. "headline": ফটো কার্ডের জন্য ৮ থেকে ১০ শব্দের একটি দারুণ আকর্ষণীয় বাংলা হেডলাইন।
    2. "caption": ফেইসবুক পোস্টের জন্য ৩ থেকে ৪ লাইনের সহজ ও চমকপ্রদ বিবরণ।
    3. "reel_script": ৩০ থেকে ৪০ সেকেন্ডের রিলস ভয়েসওভারের জন্য ৬৫ থেকে ৮০ শব্দের একটি কথোপকথনমূলক বাংলা স্ক্রিপ্ট। শুরুতে এমন একটি বাক্য রাখবে যা মানুষের মনোযোগ ধরে রাখে।
    
    JSON format:
    {{"headline": "...", "caption": "...", "reel_script": "..."}}
    """
    response = model.generate_content(prompt)
    text = response.text.strip().replace("```json", "").replace("```", "")
    return json.loads(text)

def create_photo_card(headline, output_path="card.jpg", is_vertical=False):
    if is_vertical:
        img = Image.new("RGB", (1080, 1920), color=(18, 24, 38))
        y_text = 750
    else:
        if os.path.exists("bg.jpg"):
            img = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
        else:
            img = Image.new("RGB", (1080, 1080), color=(18, 24, 38))
        y_text = 400

    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype("font.ttf", 64)
    
    lines = textwrap.wrap(headline, width=22)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        text_width = bbox[2] - bbox[0]
        x_text = (1080 - text_width) / 2
        draw.text((x_text, y_text), line, font=font, fill=(255, 255, 255))
        y_text += 90

    img.save(output_path, quality=95)

async def create_voiceover(script_text, audio_path="voice.mp3"):
    # পুরুষ কণ্ঠের জন্য: bn-BD-PradeepNeural, নারী কণ্ঠের জন্য: bn-BD-NabanitaNeural
    communicate = edge_tts.Communicate(script_text, "bn-BD-PradeepNeural", rate="+5%")
    await communicate.save(audio_path)

def create_reel_video(image_path="reel_bg.jpg", audio_path="voice.mp3", output_video="reel.mp4"):
    # FFmpeg দিয়ে ছবিতে হালকা জুম ইফেক্ট এবং ভয়েসওভার যুক্ত করে রিলস তৈরি
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", image_path,
        "-i", audio_path,
        "-vf", "scale=1080:1920,zoompan=z='min(zoom+0.0005,1.15)':d=1250:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920",
        "-c:v", "libx264", "-tune", "stillimage", "-c:a", "aac",
        "-b:a", "192k", "-pix_fmt", "yuv420p", "-shortest", output_video
    ]
    subprocess.run(cmd, check=True)

def post_photo_to_fb(image_path, caption):
    url = f"https://graph.facebook.com/v19.0/{FB_PAGE_ID}/photos"
    with open(image_path, "rb") as img:
        payload = {"caption": caption, "access_token": FB_ACCESS_TOKEN}
        files = {"source": img}
        r = requests.post(url, data=payload, files=files)
        print("Photo Post Response:", r.json())

def post_video_to_fb(video_path, description):
    url = f"https://graph.facebook.com/v19.0/{FB_PAGE_ID}/videos"
    with open(video_path, "rb") as vid:
        payload = {"description": description, "access_token": FB_ACCESS_TOKEN}
        files = {"source": vid}
        r = requests.post(url, data=payload, files=files)
        print("Video Post Response:", r.json())

async def main():
    article = get_new_article()
    if not article:
        print("নতুন কোনো নিউজ পাওয়া যায়নি।")
        return

    content = generate_bangla_content(article.title, article.get("summary", ""))
    
    # ১. ফটো কার্ড তৈরি ও পোস্ট
    create_photo_card(content["headline"], "card.jpg", is_vertical=False)
    post_photo_to_fb("card.jpg", f"{content['caption']}\n\nবিস্তারিত কমেন্টে।")

    # ২. রিলস ভিডিও তৈরি ও পোস্ট
    create_photo_card(content["headline"], "reel_bg.jpg", is_vertical=True)
    await create_voiceover(content["reel_script"], "voice.mp3")
    create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
    post_video_to_fb("reel.mp4", content["headline"])

    # পোস্ট হওয়া লিংক সেভ করে রাখা
    with open(POSTED_FILE, "a", encoding="utf-8") as f:
        f.write(article.link + "\n")

if __name__ == "__main__":
    asyncio.run(main())
