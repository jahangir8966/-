import os
import re
import json
import random
import hashlib
import asyncio
import subprocess
import textwrap
import feedparser
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont

# GitHub Secrets থেকে পেইজ আইডি ও টোকেন লোড করা
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN", "").strip()

# পর্যাপ্ত নতুন সংবাদের জন্য বিশ্বস্ত আন্তর্জাতিক ও টেক আরএসএস ফিড
RSS_FEEDS = [
    "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://www.wired.com/feed/rss",
    "https://arstechnica.com/feed/",
    "https://www.aljazeera.com/xml/rss/all.xml",
    "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",
    "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"
]

POSTED_FILE = "posted.txt"
FONT_FILE = "HindSiliguri-Bold.ttf"

# ফটোকার্ডের জন্য ৮টি স্ট্যান্ডার্ড ব্যাকগ্রাউন্ড ও উজ্জ্বল টেক্সট কালার থিম
COLOR_THEMES = [
    {"bg_top": (11, 19, 43), "bg_bottom": (28, 37, 65), "text": (255, 234, 0), "accent": (0, 245, 212)},      # Royal Navy + Bright Yellow
    {"bg_top": (6, 40, 30), "bg_bottom": (15, 76, 58), "text": (110, 231, 183), "accent": (253, 224, 71)},    # Deep Emerald + Bright Mint
    {"bg_top": (45, 10, 22), "bg_bottom": (76, 5, 25), "text": (254, 240, 138), "accent": (251, 191, 36)},    # Rich Maroon + Lemon Gold
    {"bg_top": (23, 11, 43), "bg_bottom": (46, 16, 101), "text": (56, 189, 248), "accent": (250, 204, 21)},   # Midnight Purple + Electric Cyan
    {"bg_top": (8, 32, 38), "bg_bottom": (19, 78, 74), "text": (255, 215, 0), "accent": (125, 211, 252)},     # Dark Teal + Bright Gold
    {"bg_top": (20, 20, 28), "bg_bottom": (39, 39, 52), "text": (251, 146, 60), "accent": (253, 224, 71)},    # Charcoal Slate + Bright Orange
    {"bg_top": (15, 23, 42), "bg_bottom": (30, 27, 75), "text": (163, 230, 53), "accent": (56, 189, 248)},    # Deep Indigo + Bright Lime
    {"bg_top": (38, 12, 12), "bg_bottom": (69, 10, 10), "text": (255, 255, 255), "accent": (250, 204, 21)}    # Dark Crimson + Crisp White & Gold
]

def ensure_bangla_font():
    """বাংলা ফন্ট না থাকলে স্বয়ংক্রিয়ভাবে ডাউনলোড করে নেবে"""
    if os.path.exists(FONT_FILE) and os.path.getsize(FONT_FILE) > 50000:
        return FONT_FILE

    font_urls = [
        "https://github.com/google/fonts/raw/main/ofl/hindsiliguri/HindSiliguri-Bold.ttf",
        "https://github.com/google/fonts/raw/main/ofl/notosansbengali/NotoSansBengali%5Bwdth%2Cwght%5D.ttf"
    ]
    for url in font_urls:
        try:
            r = requests.get(url, timeout=30)
            if r.status_code == 200 and len(r.content) > 50000:
                with open(FONT_FILE, "wb") as f:
                    f.write(r.content)
                return FONT_FILE
        except Exception as e:
            print("ফন্ট ডাউনলোডে সমস্যা:", e)

    system_fonts = [
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
        "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf"
    ]
    for sf in system_fonts:
        if os.path.exists(sf):
            return sf
    return None

def load_font(size):
    font_path = ensure_bangla_font()
    if font_path:
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass
    return ImageFont.load_default()

def get_valid_page_credentials(page_id, token):
    try:
        r = requests.get(
            "https://graph.facebook.com/v19.0/me/accounts",
            params={"access_token": token}
        ).json()
        if "data" in r and len(r["data"]) > 0:
            for page in r["data"]:
                if page["id"] == page_id:
                    return page["id"], page["access_token"]
            first_page = r["data"][0]
            return first_page["id"], first_page["access_token"]
    except Exception as e:
        print("পেইজ টোকেন যাচাইয়ে সমস্যা:", e)
    return page_id, token

def make_article_keys(entry):
    link = entry.link.strip()
    norm_title = re.sub(r'\W+', '', entry.title.lower())
    title_hash = hashlib.md5(norm_title.encode("utf-8")).hexdigest()
    return link, f"title:{title_hash}"

def get_unposted_articles(count=3):
    if os.path.exists(POSTED_FILE):
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            posted_items = set(line.strip() for line in f if line.strip())
    else:
        posted_items = set()

    all_entries = []
    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            all_entries.extend(feed.entries[:8])
        except Exception:
            continue

    selected = []
    seen_in_batch = set()
    for entry in all_entries:
        if not hasattr(entry, "link") or not hasattr(entry, "title"):
            continue
        link_key, title_key = make_article_keys(entry)
        if link_key not in posted_items and title_key not in posted_items and title_key not in seen_in_batch:
            selected.append(entry)
            seen_in_batch.add(title_key)
            if len(selected) >= count:
                break
    return selected

def mark_article_posted(entry):
    link_key, title_key = make_article_keys(entry)
    with open(POSTED_FILE, "a", encoding="utf-8") as f:
        f.write(f"{link_key}\n{title_key}\n")

def parse_json_safely(text):
    text = text.strip()
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    return json.loads(text)

def translate_to_bangla(text):
    try:
        tr_url = "https://translate.googleapis.com/translate_a/single"
        params = {"client": "gtx", "sl": "en", "tl": "bn", "dt": "t", "q": text[:450]}
        res = requests.get(tr_url, params=params, timeout=20).json()
        return "".join([item[0] for item in res[0] if item[0]])
    except Exception:
        return text

def clean_summary(raw_html):
    clean = re.sub(r'<[^>]+>', '', raw_html or "")
    return re.sub(r'\s+', ' ', clean).strip()

def generate_bangla_content(title, summary):
    clean_sum = clean_summary(summary)
    prompt = f"""
    News Title: {title}
    News Summary: {clean_sum}
    
    উপরের তথ্য থেকে নিচের ৪টি অংশ প্রাকৃতিক ও মানসম্মত বাংলায় তৈরি করো এবং শুধুমাত্র JSON ফরম্যাটে উত্তর দাও:
    1. "headline": ফটো কার্ডের জন্য ৭ থেকে ১০ শব্দের একটি চমকপ্রদ ও স্পষ্ট বাংলা হেডলাইন।
    2. "caption": ফটো কার্ডের ক্যাপশনের জন্য ৩ লাইনের সংক্ষিপ্ত তথ্যবহুল বিবরণ।
    3. "text_post": ফেইসবুক স্ট্যাটাস পোস্টের জন্য ৪ থেকে ৬ লাইনের একটি সুন্দর ও তথ্যবহুল বাংলা পোস্ট।
    4. "reel_script": ৩০ থেকে ৪০ সেকেন্ডের রিলস ভয়েসওভারের জন্য ৬৫ থেকে ৮০ শব্দের একটি আকর্ষণীয় বাংলা স্ক্রিপ্ট।
    
    JSON format:
    {{"headline": "...", "caption": "...", "text_post": "...", "reel_script": "..."}}
    """

    try:
        r = requests.post(
            "https://text.pollinations.ai/",
            json={
                "messages": [
                    {"role": "system", "content": "You are a professional Bengali tech and world news writer. Respond ONLY in valid JSON with keys: headline, caption, text_post, reel_script."},
                    {"role": "user", "content": prompt}
                ],
                "jsonMode": True
            },
            timeout=45
        )
        if r.status_code == 200:
            data = parse_json_safely(r.text)
            if all(k in data for k in ("headline", "caption", "text_post", "reel_script")):
                return data
    except Exception as e:
        print("প্রাথমিক এআই সার্ভারে সমস্যা, বিকল্প অনুবাদ ব্যবহার হচ্ছে:", e)

    bn_title = translate_to_bangla(title)
    bn_sum = translate_to_bangla(clean_sum) if clean_sum else bn_title
    return {
        "headline": bn_title,
        "caption": f"{bn_title}।\n\n{bn_sum}\n\nনিয়মিত প্রযুক্তি ও বিশ্বসংবাদের আপডেট পেতে সাথেই থাকুন।",
        "text_post": f"আজকের গুরুত্বপূর্ণ আপডেট:\n\n{bn_title}।\n\n{bn_sum}\n\nপ্রযুক্তি ও সমসাময়িক বিশ্বের নির্ভরযোগ্য খবরের জন্য পেইজটি ফলো করে রাখুন।",
        "reel_script": f"আসসালামু আলাইকুম। প্রযুক্তি ও আন্তর্জাতিক অঙ্গনের একটি গুরুত্বপূর্ণ খবর হলো, {bn_title}। {bn_sum}। প্রতিদিন এমন সব জরুরি তথ্য ও প্রযুক্তির আপডেট জানতে আমাদের পেইজটি ফলো করে সাথেই থাকুন।"
    }

def create_gradient_canvas(width, height, top_color, bottom_color, accent_color):
    img = Image.new("RGB", (width, height), top_color)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / float(height)
        r = int(top_color[0] * (1 - ratio) + bottom_color[0] * ratio)
        g = int(top_color[1] * (1 - ratio) + bottom_color[1] * ratio)
        b = int(top_color[2] * (1 - ratio) + bottom_color[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # হালকা আধুনিক গ্রিড ডিজাইন
    grid_color = (
        min(255, top_color[0] + 18),
        min(255, top_color[1] + 18),
        min(255, top_color[2] + 25)
    )
    for x in range(0, width, 90):
        draw.line([(x, 0), (x, height)], fill=grid_color, width=1)
    for y in range(0, height, 90):
        draw.line([(0, y), (width, y)], fill=grid_color, width=1)

    # উপরের ও চারপাশের চিকন প্রিমিয়াম বর্ডার
    draw.rectangle([28, 28, width - 28, height - 28], outline=accent_color, width=2)
    return img

def draw_compact_footer(img, draw, width, height, accent_color):
    footer_h = 110
    footer_y = height - footer_h - 28
    draw.rectangle([30, footer_y, width - 30, height - 30], fill=(8, 12, 22))
    draw.line([(30, footer_y), (width - 30, footer_y)], fill=accent_color, width=3)

    avatar_x = 65
    avatar_y = footer_y + 17
    avatar_size = 76

    # bg.jpg থাকলে সেখান থেকে আপনার ছোট গোল ছবিটি কেটে নেওয়া হবে
    if os.path.exists("bg.jpg"):
        try:
            bg_src = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
            crop_avatar = bg_src.crop((75, 868, 225, 1018)).resize((avatar_size, avatar_size))
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
            img.paste(crop_avatar, (avatar_x, avatar_y), mask)
            draw.ellipse([avatar_x, avatar_y, avatar_x + avatar_size, avatar_y + avatar_size], outline=accent_color, width=3)
            text_start_x = avatar_x + avatar_size + 22
        except Exception:
            text_start_x = 65
    else:
        text_start_x = 65

    name_font = load_font(34)
    sub_font = load_font(21)

    # ছোট ও পরিষ্কার ফন্টে পেইজের নাম ও ট্যাগলাইন
    draw.text((text_start_x, footer_y + 16), "জাহাঙ্গীর আলম সজিব", font=name_font, fill=(255, 255, 255))
    draw.text((text_start_x, footer_y + 60), "প্রযুক্তি • বিশ্বসংবাদ • জানা-অজানা তথ্য", font=sub_font, fill=accent_color)

def create_photo_card(headline, output_path="card.jpg", is_vertical=False, theme=None):
    if theme is None:
        theme = random.choice(COLOR_THEMES)

    width = 1080
    height = 1920 if is_vertical else 1080

    img = create_gradient_canvas(width, height, theme["bg_top"], theme["bg_bottom"], theme["accent"])
    draw = ImageDraw.Draw(img)

    # উপরে ছোট ক্যাটাগরি ব্যাজ
    badge_font = load_font(28)
    badge_y = 220 if is_vertical else 95
    draw.rounded_rectangle([width // 2 - 170, badge_y, width // 2 + 170, badge_y + 54], radius=27, fill=theme["accent"])
    badge_text = "আজকের বিশেষ আপডেট"
    b_box = draw.textbbox((0, 0), badge_text, font=badge_font)
    draw.text(((width - (b_box[2] - b_box[0])) / 2, badge_y + 8), badge_text, font=badge_font, fill=(10, 15, 25))

    # মূল হেডলাইন (উজ্জ্বল রঙের বড় ও স্পষ্ট ফন্ট)
    title_font = load_font(64 if not is_vertical else 68)
    lines = textwrap.wrap(headline, width=19)
    total_text_h = len(lines) * 92
    usable_center_y = (height - 140) // 2 + 20
    y_text = usable_center_y - (total_text_h // 2)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        text_width = bbox[2] - bbox[0]
        x_text = (width - text_width) / 2

        # কালো শ্যাডো যাতে উজ্জ্বল লেখা আরও স্পষ্টভাবে ফুটে ওঠে
        draw.text((x_text + 4, y_text + 4), line, font=title_font, fill=(0, 0, 0))
        # প্রথম ও মূল লাইনগুলো উজ্জ্বল থিম কালারে এবং মাঝে সাদা/অ্যাকসেন্ট ভ্যারিয়েশন
        line_color = theme["text"] if i % 2 == 0 else (255, 255, 255)
        draw.text((x_text, y_text), line, font=title_font, fill=line_color)
        y_text += 92

    # নিচে ছোট করে নাম ও প্রোফাইল ব্যাজ
    draw_compact_footer(img, draw, width, height, theme["accent"])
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

def post_text_to_fb(page_id, token, message):
    url = f"https://graph.facebook.com/v19.0/{page_id}/feed"
    payload = {"message": message, "access_token": token, "published": "true"}
    r = requests.post(url, data=payload)
    res = r.json()
    print("Text Post Response:", res)
    return "id" in res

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
    # প্রতিটি রানে ৩টি সম্পূর্ণ আলাদা নতুন নিউজ নেওয়া হবে (টেক্সট, ফটোকার্ড ও রিলসের জন্য)
    articles = get_unposted_articles(count=3)
    if not articles:
        print("নতুন কোনো অপ্রকাশিত নিউজ পাওয়া যায়নি।")
        return

    page_id, token = get_valid_page_credentials(FB_PAGE_ID, FB_ACCESS_TOKEN)
    any_success = False

    # ১. টেক্সট স্ট্যাটাস পোস্ট (১ম নিউজ)
    if len(articles) >= 1:
        art1 = articles[0]
        c1 = generate_bangla_content(art1.title, art1.get("summary", ""))
        if post_text_to_fb(page_id, token, c1["text_post"]):
            mark_article_posted(art1)
            any_success = True

    # ২. রঙিন ফটোকার্ড পোস্ট (২য় নিউজ)
    if len(articles) >= 2:
        art2 = articles[1]
        c2 = generate_bangla_content(art2.title, art2.get("summary", ""))
        theme_photo = random.choice(COLOR_THEMES)
        create_photo_card(c2["headline"], "card.jpg", is_vertical=False, theme=theme_photo)
        if post_photo_to_fb(page_id, token, "card.jpg", c2["caption"]):
            mark_article_posted(art2)
            any_success = True

    # ৩. রিলস ভিডিও পোস্ট (৩য় নিউজ)
    if len(articles) >= 3:
        art3 = articles[2]
        c3 = generate_bangla_content(art3.title, art3.get("summary", ""))
        theme_reel = random.choice(COLOR_THEMES)
        create_photo_card(c3["headline"], "reel_bg.jpg", is_vertical=True, theme=theme_reel)
        await create_voiceover(c3["reel_script"], "voice.mp3")
        create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
        if post_video_to_fb(page_id, token, "reel.mp4", f"{c3['headline']}\n\n{c3['caption']}"):
            mark_article_posted(art3)
            any_success = True

    if not any_success:
        raise RuntimeError("ফেইসবুকে পোস্ট করা যায়নি! টোকেন ও পেইজ আইডি যাচাই করুন।")

if __name__ == "__main__":
    asyncio.run(main())
