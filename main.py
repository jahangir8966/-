import os
import re
import json
import asyncio
import subprocess
import textwrap
import feedparser
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont

# GitHub Secrets থেকে নিরাপদভাবে তথ্য লোড করা
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN", "").strip()

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://feeds.bbci.co.uk/news/world/rss.xml"
]

POSTED_FILE = "posted.txt"

def get_valid_page_credentials(page_id, token):
    """User Token দেওয়া থাকলেও স্বয়ংক্রিয়ভাবে সঠিক Page ID ও Page Token বের করে নেবে"""
    try:
        r = requests.get(
            "https://graph.facebook.com/v19.0/me/accounts",
            params={"access_token": token}
        ).json()
        if "data" in r and len(r["data"]) > 0:
            for page in r["data"]:
                if page["id"] == page_id:
                    print(f"পেইজ শনাক্ত হয়েছে: {page.get('name')}")
                    return page["id"], page["access_token"]
            first_page = r["data"][0]
            print(f"স্বয়ংক্রিয়ভাবে পেইজ নির্বাচন করা হয়েছে: {first_page.get('name')}")
            return first_page["id"], first_page["access_token"]
    except Exception as e:
        print("পেইজ টোকেন যাচাইয়ে সমস্যা:", e)

    return page_id, token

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
        if r.status_code == 200:
            return parse_json_safely(r.text)
    except Exception as e:
        print("প্রাথমিক এআই সার্ভারে সমস্যা, বিকল্প পদ্ধতি ব্যবহার হচ্ছে:", e)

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

def post_photo_to_fb(page_id, token, image_path, caption):
    url = f"https://graph.facebook.com/v19.0/{page_id}/photos"
    with open(image_path, "rb") as img:
        payload = {"caption": caption, "access_token": token, "published": "true"}
        files = {"source": img}
        r = requests.post(url, data=payload, files=files)
        res = r.json()
        print("Photo Post Response:", res)
        return "id" in res

def post_video_to_fb(page_id, token, video_path, description):
    url = f"https://graph.facebook.com/v19.0/{page_id}/videos"
    with open(video_path, "rb") as vid:
        payload = {"description": description, "access_token": token, "published": "true"}
        files = {"source": vid}
        r = requests.post(url, data=payload, files=files)
        res = r.json()
        print("Video Post Response:", res)
        return "id" in res

async def main():
    article = get_new_article()
    if not article:
        print("নতুন কোনো নিউজ পাওয়া যায়নি।")
        return

    page_id, token = get_valid_page_credentials(FB_PAGE_ID, FB_ACCESS_TOKEN)

    print("নিউজ পাওয়া গেছে:", article.title)
    content = generate_bangla_content(article.title, article.get("summary", ""))
    
    create_photo_card(content["headline"], "card.jpg", is_vertical=False)
    photo_ok = post_photo_to_fb(page_id, token, "card.jpg", f"{content['caption']}\n\nনিয়মিত আপডেট পেতে আমাদের পেইজে যুক্ত থাকুন।")

    create_photo_card(content["headline"], "reel_bg.jpg", is_vertical=True)
    await create_voiceover(content["reel_script"], "voice.mp3")
    create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
    video_ok = post_video_to_fb(page_id, token, "reel.mp4", f"{content['headline']}\n\n{content['caption']}")

    # শুধুমাত্র সফলভাবে পোস্ট হলেই লিংক সেভ করবে
    if photo_ok or video_ok:
        with open(POSTED_FILE, "a", encoding="utf-8") as f:
            f.write(article.link + "\n")
    else:
        raise RuntimeError("ফেইসবুকে পোস্ট করা যায়নি! FB_PAGE_ID এবং FB_ACCESS_TOKEN আবার চেক করুন।")

if __name__ == "__main__":
    asyncio.run(main())
