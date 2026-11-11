import os
import re
import json
import asyncio
import subprocess
import textwrap
import feedparser
import requests
import edge_tts
import google.generativeai as genai
from PIL import Image, ImageDraw, ImageFont

# আপনার দেওয়া API Keys এবং Tokens সরাসরি যুক্ত করা হয়েছে
GEMINI_API_KEY = os.environ.get(
    "GEMINI_API_KEY", 
    "AQ.Ab8RN6IxDUI2CkFqYD2kLLYmGd6Nvq33xh_q5zxI8vJRAOKzMg"
)
FB_PAGE_ID = os.environ.get(
    "FB_PAGE_ID", 
    "2347428775505624"
)
FB_ACCESS_TOKEN = os.environ.get(
    "FB_ACCESS_TOKEN", 
    "EAAZATYGUvd8YBSx7KPBRGbk4lfJKykXN4KNSWI3uaN6yIXQQGS4ZCEs0QjmZBdWSf9gA9CmMmp9vYMuG0pOZA4NJGZAtSq7csZCJXyB1e1uEdtiKkSzdCZCJJ5eZCntEZAjWy0oW20X4LzJQVKtt9j9UXPiYyDAH9cudMZBhAuCe6ynYamHS4s6O2CO2p9VvLxQlq9efAcaQZDZD"
)

# আরএসএস ফিডের তালিকা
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

def parse_json_safely(text):
    text = text.strip()
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    return json.loads(text)

def generate_bangla_content(title, summary):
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

    # ১ম চেষ্টা: Google Gemini API (লেটেস্ট মডেল)
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        available_models = [
            m.name for m in genai.list_models()
            if "generateContent" in m.supported_generation_methods and "flash" in m.name.lower()
        ]
        model_name = "models/gemini-2.5-flash" if "models/gemini-2.5-flash" in available_models else available_models[0]
        model = genai.GenerativeModel(model_name)
        response = model.generate_content(prompt)
        return parse_json_safely(response.text)
    except Exception as e:
        print("Gemini API তে সমস্যা হয়েছে, ব্যাকআপ এআই ব্যবহার করা হচ্ছে:", e)

    # ২য় চেষ্টা (অটোমেটিক ফ্রি ব্যাকআপ এআই): কোনো API Key ছাড়াই কাজ করবে
    try:
        r = requests.post(
            "https://text.pollinations.ai/",
            json={
                "messages": [
                    {"role": "system", "content": "You are a helpful Bengali content creator. Respond ONLY with valid JSON."},
                    {"role": "user", "content": prompt}
                ],
                "jsonMode": True
            },
            timeout=45
        )
        return parse_json_safely(r.text)
    except Exception as e2:
        print("ব্যাকআপ এআই তে সমস্যা হয়েছে, সরাসরি অনুবাদ ব্যবহার করা হচ্ছে:", e2)
        # ৩য় চেষ্টা: গুগল ট্রান্সলেট ফলব্যাক
        tr_url = "https://translate.googleapis.com/translate_a/single"
        params = {"client": "gtx", "sl": "en", "tl": "bn", "dt": "t", "q": title}
        bn_title = "".join([item[0] for item in requests.get(tr_url, params=params).json()[0]])
        return {
            "headline": bn_title,
            "caption": f"{bn_title}\n\nপ্রযুক্তি ও বিশ্বসংবাদের নিয়মিত আপডেট পেতে পেইজটি ফলো করে সাথেই থাকুন।",
            "reel_script": f"আসসালামু আলাইকুম। আন্তর্জাতিক ও প্রযুক্তি দুনিয়ার একটি গুরুত্বপূর্ণ খবর হলো, {bn_title}। এ বিষয়ে বিস্তারিত জানতে এবং প্রতিদিন নতুন আপডেট পেতে আমাদের পেইজটি ফলো করে রাখুন।"
        }

def create_photo_card(headline, output_path="card.jpg", is_vertical=False):
    if is_vertical:
        if os.path.exists("bg.jpg"):
            base = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
            img = Image.new("RGB", (1080, 1920), color=(12, 18, 32))
            img.paste(base, (0, 420))
        else:
            img = Image.new("RGB", (1080, 1920), color=(18, 24, 38))
        y_text = 680
    else:
        if os.path.exists("bg.jpg"):
            img = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
        else:
            img = Image.new("RGB", (1080, 1080), color=(18, 24, 38))
        y_text = 320

    draw = ImageDraw.Draw(img)
    if os.path.exists("font.ttf"):
        font = ImageFont.truetype("font.ttf", 62)
    else:
        font = ImageFont.load_default()
    
    lines = textwrap.wrap(headline, width=22)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        text_width = bbox[2] - bbox[0]
        x_text = (1080 - text_width) / 2
        # লেখার নিচে হালকা কালো শ্যাডো যাতে স্পষ্ট পড়া যায়
        draw.text((x_text + 3, y_text + 3), line, font=font, fill=(0, 0, 0))
        draw.text((x_text, y_text), line, font=font, fill=(255, 255, 255))
        y_text += 85

    img.save(output_path, quality=95)

async def create_voiceover(script_text, audio_path="voice.mp3"):
    communicate = edge_tts.Communicate(script_text, "bn-BD-PradeepNeural", rate="+5%")
    await communicate.save(audio_path)

def create_reel_video(image_path="reel_bg.jpg", audio_path="voice.mp3", output_video="reel.mp4"):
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
    url = f"https://graph.facebook.com/{FB_PAGE_ID}/photos"
    with open(image_path, "rb") as img:
        payload = {"caption": caption, "access_token": FB_ACCESS_TOKEN}
        files = {"source": img}
        r = requests.post(url, data=payload, files=files)
        print("Photo Post Response:", r.json())

def post_video_to_fb(video_path, description):
    url = f"https://graph.facebook.com/{FB_PAGE_ID}/videos"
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

    print("নিউজ পাওয়া গেছে:", article.title)
    content = generate_bangla_content(article.title, article.get("summary", ""))
    
    # ১. ফটো কার্ড তৈরি ও পোস্ট
    create_photo_card(content["headline"], "card.jpg", is_vertical=False)
    post_photo_to_fb("card.jpg", f"{content['caption']}\n\nমূল সূত্র কমেন্টে অথবা আমাদের পেইজে দেখুন।")

    # ২. রিলস ভিডিও তৈরি ও পোস্ট
    create_photo_card(content["headline"], "reel_bg.jpg", is_vertical=True)
    await create_voiceover(content["reel_script"], "voice.mp3")
    create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
    post_video_to_fb("reel.mp4", f"{content['headline']}\n\n{content['caption']}")

    # পোস্ট হওয়া লিংক সেভ করে রাখা
    with open(POSTED_FILE, "a", encoding="utf-8") as f:
        f.write(article.link + "\n")

if __name__ == "__main__":
    asyncio.run(main())
