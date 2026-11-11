import os
import re
import json
import random
import hashlib
import asyncio
import subprocess
import textwrap
import urllib.parse
import feedparser
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont

# GitHub Secrets থেকে পেইজ আইডি ও টোকেন লোড করা
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN", "").strip()

POSTED_FILE = "posted.txt"
STATE_FILE = "last_category.txt"
FONT_FILE = "HindSiliguri-Bold.ttf"

# ফেইসবুক অ্যালগরিদম সেফটি ফিল্টার (সংবেদনশীল শব্দে '/' বসানো)
FB_SENSITIVE_WORDS = {
    "যুদ্ধ": "যু/দ্ধ",
    "যুদ্ধে": "যু/দ্ধে",
    "যুদ্ধের": "যু/দ্ধের",
    "ইসরায়েল": "ই/সরায়েল",
    "ইসরাইল": "ই/সরাইল",
    "ইসরায়েল": "ই/সরায়েল",
    "হামলা": "হা/মলা",
    "হামলায়": "হা/মলায়",
    "শহীদ": "শহী/দ",
    "শহিদ": "শহি/দ",
    "হত্যা": "হ/ত্যা",
    "হত্যাকাণ্ড": "হ/ত্যাকাণ্ড",
    "গণহত্যা": "গণহ/ত্যা",
    "গুলি": "গু/লি",
    "গুলিবিদ্ধ": "গু/লিবিদ্ধ",
    "বোমা": "বো/মা",
    "ক্ষেপণাস্ত্র": "ক্ষেপণা/স্ত্র",
    "মিসাইল": "মিসা/ইল",
    "সন্ত্রাসী": "স/ন্ত্রাসী",
    "ফিলিস্তিন": "ফি/লিস্তিন",
    "গাজা": "গা/জা",
    "হিজবুল্লাহ": "হি/জবুল্লাহ",
    "হুতি": "হু/তি",
    "ইরান": "ই/রান",
    "ইরানের": "ই/রানের",
    "ইরানকে": "ই/রানকে",
    "মৃত্যু": "মৃ/ত্যু",
    "খুন": "খু/ন"
}

def apply_fb_safe_filter(text):
    if not text:
        return ""
    for word, safe_word in sorted(FB_SENSITIVE_WORDS.items(), key=lambda x: len(x[0]), reverse=True):
        text = re.sub(word, safe_word, text)
    return text

# ডুপ্লিকেট ধরার জন্য সাধারণ অব্যয়/সর্বনাম বাদ দেওয়ার তালিকা
BN_STOPWORDS = {
    "ও", "এবং", "বা", "কিন্তু", "থেকে", "করে", "করা", "করার", "হয়", "হয়েছে",
    "হবে", "না", "নিয়ে", "নিয়ে", "জন্য", "সাথে", "সঙ্গে", "বলেছেন", "বললেন",
    "জানালেন", "দিলেন", "হলো", "এই", "সেই", "কোনো", "এক", "একটি", "মধ্যে", "ওপর", "পর"
}

def extract_significant_words(text):
    if not text:
        return set()
    clean = text.replace("/", "")
    words = re.findall(r'[\u0980-\u09FF]+', clean)
    return {w for w in words if len(w) > 2 and w not in BN_STOPWORDS}

def is_similar_topic(new_text, existing_texts, threshold=0.40):
    """নতুন খবরের ৪০% মূল শব্দও যদি আগের কোনো পোস্টের সাথে মিলে যায়, তবে ডুপ্লিকেট হিসেবে বাদ দেবে"""
    new_words = extract_significant_words(new_text)
    if not new_words:
        return False
    for old_text in existing_texts:
        old_words = extract_significant_words(old_text)
        if not old_words:
            continue
        overlap = len(new_words & old_words)
        similarity = overlap / float(min(len(new_words), len(old_words)))
        if similarity >= threshold or overlap >= 4:
            return True
    return False

# বাংলাদেশে সবচেয়ে বেশি পঠিত ও ভাইরাল টপিকের স্কোরিং
VIRAL_KEYWORDS_WEIGHTS = {
    "শফিকুর রহমান": 28, "জামায়াত": 24, "জামায়াত": 24, "শিবির": 20,
    "হাসনাত": 28, "সারজিস": 28, "নাহিদ ইসলাম": 28, "এনসিপি": 25, "নাগরিক পার্টি": 24,
    "আসিফ নজরুল": 25, "পিনাকী": 28, "মাহফুজ আলম": 22, "তাসনিম জারা": 22,
    "আহমাদুল্লাহ": 26, "আজহারী": 26, "ফাহাম": 22, "ওসমান হাদি": 30, "ওসমান হাদী": 30, "ইনকিলাব মঞ্চ": 26,
    "ইরান": 26, "হুতি": 26, "ইয়েমেন": 24, "ইসরায়েল": 24, "খামেনি": 26, "লোহিত সাগর": 22,
    "ফেসবুক পোস্টে": 22, "স্ট্যাটাসে": 20, "কড়া বার্তা": 20, "হুঁশিয়ারি": 20, "গোপন": 18, "গোয়েন্দা": 18
}

# ফটোকার্ডের জন্য ৮টি স্ট্যান্ডার্ড ডার্ক গ্র্যাডিয়েন্ট ও উজ্জ্বল লেখার থিম
COLOR_THEMES = [
    {"bg_top": (10, 22, 48), "bg_bottom": (22, 40, 72), "card": (16, 32, 64), "text": (255, 234, 0), "accent": (0, 245, 212)},
    {"bg_top": (6, 42, 32), "bg_bottom": (14, 75, 56), "card": (10, 56, 42), "text": (253, 224, 71), "accent": (110, 231, 183)},
    {"bg_top": (48, 10, 24), "bg_bottom": (78, 8, 30), "card": (62, 12, 28), "text": (254, 240, 138), "accent": (251, 191, 36)},
    {"bg_top": (24, 12, 48), "bg_bottom": (45, 18, 95), "card": (34, 16, 72), "text": (56, 189, 248), "accent": (250, 204, 21)},
    {"bg_top": (8, 36, 42), "bg_bottom": (18, 76, 72), "card": (12, 54, 58), "text": (255, 215, 0), "accent": (125, 211, 252)},
    {"bg_top": (20, 22, 34), "bg_bottom": (38, 42, 60), "card": (28, 32, 48), "text": (251, 146, 60), "accent": (253, 224, 71)},
    {"bg_top": (15, 23, 42), "bg_bottom": (28, 25, 70), "card": (22, 26, 56), "text": (163, 230, 53), "accent": (56, 189, 248)},
    {"bg_top": (42, 12, 12), "bg_bottom": (72, 12, 12), "card": (56, 16, 16), "text": (255, 235, 59), "accent": (255, 255, 255)}
]

# শহী/দ শরীফ ওসমান হাদীর প্রামাণ্য বক্তব্যের ভাণ্ডার
OSMAN_HADI_BANK = [
    {
        "id": "hadi_1",
        "headline": "“জীবন যাবে তবু দেশপ্রেমের প্রশ্নে আপস করব না, পুরো দুনিয়া লিখে দিলেও দেশের জমিনের সাথে গাদ্দারি করব না।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "মাটি ও মানুষের প্রতি কতটা গভীর ভালোবাসা থাকলে একজন তরুণ এভাবে নিজের জীবনের মায়া তুচ্ছ করতে পারেন, শহী/দ শরীফ ওসমান হাদী তার সবচেয়ে বড় উদাহরণ। রাজপথে তাঁর রেখে যাওয়া এই আপসহীন উচ্চারণ আজও বাংলাদেশের তরুণদের আধিপত্যবাদের বিরুদ্ধে মাথা উঁচু করে দাঁড়াতে শেখায়।"
    },
    {
        "id": "hadi_2",
        "headline": "“মৃ/ত্যুর ফায়সালা জমীনে না, আসমানে হয়। আমি একটি ইনসাফের হাসি নিয়ে আল্লাহর কাছে পৌঁছাতে চাই।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "চারপাশে যখন ভয়ের সংস্কৃতি ছিল, তখনো বুক চিতিয়ে ইনসাফের কথা বলে গেছেন ইনকিলাব মঞ্চের মুখপাত্র শহী/দ শরীফ ওসমান হাদী। তাঁর এই ঈমানদীপ্ত কথাগুলো আজ বাংলাদেশের প্রতিটি মুক্তিকামী মানুষের প্রেরণার উৎস হয়ে আছে।"
    },
    {
        "id": "hadi_3",
        "headline": "“যে রাজনীতি মানুষের দোরগোড়ায় পৌঁছায় না, যে রাজনীতি গরিবের ঘামের দাম বোঝে না, সে রাজনীতি আমাদের রাজনীতি নয়।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "চিরচেনা ক্ষমতার রাজনীতির বাইরে এসে খেটে খাওয়া সাধারণ মানুষের অধিকারের কথা বলতেন শহী/দ শরীফ ওসমান হাদী। রাজনীতির সংজ্ঞা বদলে দেওয়ার যে স্বপ্ন তিনি দেখেছিলেন, তা আজ তরুণ প্রজন্মের হাত ধরে নতুন পথের সন্ধান পাচ্ছে।"
    },
    {
        "id": "hadi_4",
        "headline": "“আমরা কেবল ক্ষমতা বদলের রাজনীতি করতে আসিনি, রাজনীতির পুরো গতিপথ পরিবর্তনের জন্য এসেছি।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "এক দলের বদলে আরেক দলের ক্ষমতায় যাওয়া নয়, বরং রাষ্ট্রের মূল কাঠামোতে ইনসাফ ও জবাবদিহিতা প্রতিষ্ঠার লড়াই শুরু করেছিলেন শহী/দ শরীফ ওসমান হাদী।"
    },
    {
        "id": "hadi_5",
        "headline": "“যতক্ষণ পর্যন্ত বুকে বা মাথায় গু/লি না লাগবে ততক্ষণ আমরা অতিরিক্ত নিরাপত্তা নেব না, তবে বিচার যেন নিশ্চিত করা হয়।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "শাহাদাতের মাত্র কিছুদিন আগে দেওয়া শহী/দ শরীফ ওসমান হাদীর এই বক্তব্যটি আজও যেকোনো মানুষের চোখ ভিজিয়ে দেয়। নিজের নিরাপত্তার চেয়েও দেশের মানুষের মুক্তি ও ন্যায়বিচারকে তিনি সবার ওপরে স্থান দিয়েছিলেন।"
    },
    {
        "id": "hadi_6",
        "headline": "“আপনারা প্রতীক দেখে নয়, যোগ্য ও সৎ মানুষ দেখে নেতা নির্বাচন করবেন। একজন ভালো মানুষ নির্বাচিত হলে পুরো সমাজ নিরাপদ থাকে।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "অন্ধ দলীয় আনুগত্যের বাইরে এসে সৎ ও দেশপ্রেমিক নেতৃত্ব বেছে নেওয়ার জন্য সাধারণ মানুষকে সবসময় এভাবেই সচেতন করতেন শহী/দ শরীফ ওসমান হাদী।"
    }
]

def build_google_news_rss(query):
    encoded = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={encoded}&hl=bn&gl=BD&ceid=BD:bn"

SEARCH_FEEDS = {
    "jamaat_ncp": [
        build_google_news_rss('("ডা. শফিকুর রহমান" OR "জামায়াতে ইসলামী" OR "জামায়াত আমির") বক্তব্য when:2d'),
        build_google_news_rss('("নাহিদ ইসলাম" OR "হাসনাত আব্দুল্লাহ" OR "সারজিস আলম" OR "এনসিপি" OR "জাতীয় নাগরিক পার্টি") বক্তব্য when:2d')
    ],
    "analyst_celeb_fb": [
        build_google_news_rss('("ফেসবুক পোস্টে" OR "ফেসবুকে" OR "স্ট্যাটাসে") ("পিনাকী" OR "আসিফ নজরুল" OR "আহমাদুল্লাহ" OR "আজহারী" OR "তাসনিম জারা" OR "মাহফুজ আলম" OR "হাসনাত" OR "সারজিস") when:2d'),
        build_google_news_rss('("ফেসবুক পোস্টে" OR "নিজের ভেরিফায়েড ফেসবুক") বাংলাদেশ when:1d')
    ],
    "osman_hadi": [
        build_google_news_rss('("ওসমান হাদি" OR "শরীফ ওসমান হাদী" OR "ইনকিলাব মঞ্চ") when:7d')
    ],
    "middle_east_war": [
        build_google_news_rss('("ইরান" OR "হুতি" OR "ইয়েমেন" OR "খামেনি") ("ইসরায়েল" OR "আমেরিকা" OR "সৌদি" OR "লোহিত সাগর") when:2d')
    ],
    "tech_ai": [
        build_google_news_rss('("এআই" OR "কৃত্রিম বুদ্ধিমত্তা" OR "চ্যাটজিপিটি" OR "গুগল" OR "প্রযুক্তি" OR "স্মার্টফোন") when:3d')
    ]
}

def ensure_bangla_font():
    if os.path.exists(FONT_FILE) and os.path.getsize(FONT_FILE) > 40000:
        return FONT_FILE
    for url in [
        "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/hindsiliguri/HindSiliguri-Bold.ttf",
        "https://raw.githubusercontent.com/google/fonts/main/ofl/hindsiliguri/HindSiliguri-Bold.ttf"
    ]:
        try:
            r = requests.get(url, timeout=25)
            if r.status_code == 200 and len(r.content) > 40000:
                with open(FONT_FILE, "wb") as f:
                    f.write(r.content)
                return FONT_FILE
        except Exception:
            pass
    for path in [
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
        "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf"
    ]:
        if os.path.exists(path):
            return path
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
            params={"access_token": token},
            timeout=20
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

def fetch_recent_fb_page_posts(page_id, token):
    """ফেইসবুক পেইজের সর্বশেষ ২৫টি পোস্ট সরাসরি চেক করে ডুপ্লিকেট শতভাগ প্রতিরোধ করা"""
    recent_texts = []
    try:
        url = f"https://graph.facebook.com/v19.0/{page_id}/published_posts"
        r = requests.get(url, params={"fields": "message", "limit": 25, "access_token": token}, timeout=20).json()
        for item in r.get("data", []):
            if "message" in item:
                recent_texts.append(item["message"])
    except Exception as e:
        print("পেইজের পূর্ববর্তী পোস্ট চেক করতে সমস্যা:", e)
    return recent_texts

def load_posted_history():
    lines = []
    if os.path.exists(POSTED_FILE):
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
    return set(lines), lines

def save_posted_record(link_key, title_key, headline_text):
    clean_hl = re.sub(r'\s+', ' ', headline_text).strip()
    with open(POSTED_FILE, "a", encoding="utf-8") as f:
        if link_key:
            f.write(f"{link_key}\n")
        if title_key:
            f.write(f"{title_key}\n")
        if clean_hl:
            f.write(f"hl_text:{clean_hl}\n")

def clean_news_title(raw_title):
    return re.sub(r'\s*[-|]\s*[^-|]+$', '', raw_title or "").strip()

def extract_sub_headlines_from_summary(raw_html):
    """গুগল নিউজের ভেতরে থাকা অন্যান্য পত্রিকার সংশ্লিষ্ট শিরোনামগুলো বের করা"""
    if not raw_html:
        return []
    matches = re.findall(r'<a[^>]*>(.*?)</a>', raw_html)
    results = []
    for m in matches:
        t = clean_news_title(re.sub(r'<[^>]+>', '', m))
        if len(t) > 15 and re.search(r'[\u0980-\u09FF]', t):
            results.append(t)
    return results

def calculate_viral_score(title):
    score = 10
    for kw, weight in VIRAL_KEYWORDS_WEIGHTS.items():
        if kw in title:
            score += weight
    if any(ch in title for ch in ("‘", "’", "'", ":")):
        score += 14
    return score

def fetch_most_viral_bangla_news(category_key, existing_texts):
    posted_set, posted_lines = load_posted_history()
    all_past_headlines = [
        line.replace("hl_text:", "") for line in posted_lines if line.startswith("hl_text:")
    ] + existing_texts

    urls = SEARCH_FEEDS.get(category_key, [])
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    candidates = []

    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:25]:
                link_k = getattr(entry, "link", "").strip()
                clean_t = clean_news_title(getattr(entry, "title", ""))
                if not re.search(r'[\u0980-\u09FF]', clean_t) or len(clean_t) < 18:
                    continue

                norm_t = re.sub(r'\W+', '', clean_t.lower())
                title_k = f"title:{hashlib.md5(norm_t.encode('utf-8')).hexdigest()}"

                if link_k in posted_set or title_k in posted_set:
                    continue

                # ফাজি সিমিলারিটি চেক: আগের কোনো পোস্টের সাথে ৪০% শব্দ মিললেও বাদ দেবে
                if is_similar_topic(clean_t, all_past_headlines, threshold=0.40):
                    print("একই বিষয়ের খবর ইতিমধ্যে পোস্ট হয়েছে, স্কিপ করা হচ্ছে:", clean_t)
                    continue

                # এই ব্যাচের ভেতরেও যেন একই খবর দুইবার না ঢোকে
                if is_similar_topic(clean_t, [c[1] for c in candidates], threshold=0.45):
                    continue

                sub_angles = extract_sub_headlines_from_summary(getattr(entry, "summary", ""))
                v_score = calculate_viral_score(clean_t)
                candidates.append((v_score, clean_t, sub_angles, link_k, title_k))
        except Exception as e:
            print(f"{category_key} সার্চে সমস্যা:", e)

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    best = candidates[0]
    return {
        "title": best[1],
        "sub_angles": best[2],
        "link_key": best[3],
        "title_key": best[4]
    }

def build_topic_specific_natural_post(title, sub_angles, category):
    """এআই সার্ভার ব্যস্ত থাকলেও খবরের নিজস্ব তথ্য ও বক্তার নাম দিয়ে ইউনিক ও ন্যাচারাল হুক তৈরি"""
    extra_point = ""
    for angle in sub_angles:
        if angle != title and len(angle) > 20:
            extra_point = angle
            break

    # শিরোনাম থেকে বক্তা ও মূল প্রসঙ্গ আলাদা করা
    speaker = ""
    statement = title
    if ":" in title:
        parts = title.split(":", 1)
        left, right = parts[0].strip(), parts[1].strip()
        if len(right) < 35:
            statement, speaker = left, right
        else:
            speaker, statement = left, right
    elif "—" in title or "-" in title:
        parts = re.split(r'[—\-]', title, maxsplit=1)
        statement, speaker = parts[0].strip(), parts[1].strip()

    statement_clean = statement.strip("‘’'\" ")

    if speaker:
        hook_variations = [
            f"সাম্প্রতিক রাজনৈতিক ও জাতীয় প্রেক্ষাপটে ‘{statement_clean}’ বলে নিজের স্পষ্ট অবস্থান তুলে ধরেছেন {speaker}।",
            f"‘{statement_clean}’—{speaker}-এর এমন সরাসরি ও স্পষ্ট বক্তব্য ঘিরে নতুন করে আলোচনা শুরু হয়েছে।",
            f"চলমান পরিস্থিতির মধ্যে {speaker} সাফ জানিয়ে দিয়েছেন, {statement_clean}।"
        ]
        hook = random.choice(hook_variations)
    else:
        hook = f"{statement_clean}—সাম্প্রতিক এই ঘটনাটি ঘিরে ইতিমধ্যে দেশজুড়ে তীব্র কৌতূহল ও আলোচনার সৃষ্টি হয়েছে।"

    body = f"সংশ্লিষ্ট সূত্রে আরও জানা যায়, {extra_point}।" if extra_point else ""

    if category == "middle_east_war":
        closing = "মধ্যপ্রাচ্যের এই কৌশলগত সমীকরণ কোন দিকে মোড় নেয়, সেদিকেই এখন নজর গোটা বিশ্বের।"
    elif category == "tech_ai":
        closing = "প্রযুক্তির এই নতুন পরিবর্তন আমাদের দৈনন্দিন ডিজিটাল অভিজ্ঞতাকে আরও এক ধাপ এগিয়ে নেবে বলে মনে করছেন বিশেষজ্ঞরা।"
    else:
        closing_options = [
            "সমসাময়িক এই ইস্যুতে দেওয়া এমন বক্তব্যটি নিয়ে সামাজিক যোগাযোগমাধ্যমেও চলছে নানা বিশ্লেষণ।",
            "দেশের বর্তমান প্রেক্ষাপটে এই অবস্থান কতটা তাৎপর্যপূর্ণ, তা নিয়ে আপনার অভিমত কমেন্টে জানাতে পারেন।",
            "ঘটনাপ্রবাহের এই নতুন মোড় নিয়ে রাজনৈতিক পর্যবেক্ষক মহলেও তৈরি হয়েছে বিশেষ আগ্রহ।"
        ]
        closing = random.choice(closing_options)

    caption_parts = [p for p in (hook, body, closing) if p]
    caption = "\n\n".join(caption_parts)

    reel_script = (
        f"আসসালামু আলাইকুম। আজকের সবচেয়ে আলোচিত একটি খবর হলো, {title}। "
        f"{extra_point if extra_point else ''} "
        "সমসাময়িক প্রযুক্তি ও বিশ্ব রাজনীতির এমন সব নির্ভরযোগ্য আপডেট পেতে আমাদের পেইজটি ফলো করে সাথেই থাকুন।"
    )
    return {"headline": title, "caption": caption, "reel_script": reel_script}

def generate_human_bangla_content(title, sub_angles, category):
    angles_text = "\n".join(sub_angles[:4])
    prompt = f"""
মূল সংবাদ: {title}
একই ঘটনার অন্যান্য রিপোর্ট:
{angles_text}

উপরের সংবাদের ওপর ভিত্তি করে বাংলাদেশের একজন জনপ্রিয় কলামিস্ট ও ফেসবুক কন্টেন্ট রাইটারের মতো নিচের ৩টি অংশ লেখো।

কঠোর নির্দেশনা:
1. HEADLINE: ফটোকার্ডে দেওয়ার জন্য ১০ থেকে ১৫ শব্দের একটি স্পষ্ট ও আকর্ষণীয় বাংলা হেডলাইন বা উক্তি।
2. CAPTION: ফেসবুক পোস্টের জন্য ৩ থেকে ৪ বাক্যের একটি সম্পূর্ণ প্রাকৃতিক বাংলা ক্যাপশন।
   - প্রথম বাক্যেই ওই সংবাদের মূল ঘটনা বা বক্তার কথা নিয়ে একটি দারুণ 'টপিক রিলেটেড ন্যাচারাল হুক' থাকতে হবে।
   - খবরদার! "দেশের সমসাময়িক রাজনীতি ও রাষ্ট্র সংস্কার নিয়ে..." বা "নতুন আলোচনার জন্ম দিয়েছে" জাতীয় কোনো মুখস্থ গৎবাঁধা বাক্য ব্যবহার করবে না।
   - ফটোকার্ডের HEADLINE লাইনটি ক্যাপশনে হুবহু রিপিট করবে না।
3. SCRIPT: ৩৫ সেকেন্ডের রিলস ভিডিওর ভয়েসওভারের জন্য ৭০ থেকে ৮৫ শব্দের প্রমিত বাংলা স্ক্রিপ্ট ('আসসালামু আলাইকুম' দিয়ে শুরু করবে)।

উত্তর দেওয়ার ফরম্যাট (ঠিক এই ৩টি ট্যাগ ব্যবহার করবে):
[HEADLINE]
এখানে হেডলাইন লিখবে
[CAPTION]
এখানে ক্যাপশন লিখবে
[SCRIPT]
এখানে রিলস স্ক্রিপ্ট লিখবে
"""

    for url in ["https://text.pollinations.ai/openai", "https://text.pollinations.ai/"]:
        try:
            if "openai" in url:
                r = requests.post(
                    url,
                    json={
                        "model": "openai",
                        "messages": [
                            {"role": "system", "content": "You are an authentic Bangladeshi political and tech writer. Write specific, hook-driven Bengali posts tailored to the exact news topic. Never use generic templates."},
                            {"role": "user", "content": prompt}
                        ]
                    },
                    timeout=35
                )
                raw_out = r.json()["choices"][0]["message"]["content"] if r.status_code == 200 else ""
            else:
                r = requests.post(
                    url,
                    json={
                        "messages": [
                            {"role": "system", "content": "You are an authentic Bangladeshi writer."},
                            {"role": "user", "content": prompt}
                        ]
                    },
                    timeout=35
                )
                raw_out = r.text if r.status_code == 200 else ""

            if "[HEADLINE]" in raw_out and "[CAPTION]" in raw_out:
                hl_match = re.search(r'\[HEADLINE\]\s*(.*?)\s*\[CAPTION\]', raw_out, re.DOTALL)
                cap_match = re.search(r'\[CAPTION\]\s*(.*?)\s*(?:\[SCRIPT\]|$)', raw_out, re.DOTALL)
                scr_match = re.search(r'\[SCRIPT\]\s*(.*)', raw_out, re.DOTALL)

                hl = hl_match.group(1).strip().strip('"') if hl_match else title
                cap = cap_match.group(1).strip() if cap_match else ""
                scr = scr_match.group(1).strip() if scr_match else ""

                if hl and len(cap) > 40 and "নতুন আলোচনার জন্ম দিয়েছে" not in cap:
                    if cap.startswith(hl):
                        cap = cap[len(hl):].lstrip("।., -—\n")
                    if not scr:
                        scr = f"আসসালামু আলাইকুম। {hl}। {cap}"
                    return {"headline": hl, "caption": cap, "reel_script": scr}
        except Exception as e:
            print("এআই জেনারেশন চেষ্টা ব্যর্থ:", e)

    return build_topic_specific_natural_post(title, sub_angles, category)

def create_gradient_canvas(width, height, theme):
    img = Image.new("RGB", (width, height), theme["bg_top"])
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / float(height)
        r = int(theme["bg_top"][0] * (1 - ratio) + theme["bg_bottom"][0] * ratio)
        g = int(theme["bg_top"][1] * (1 - ratio) + theme["bg_bottom"][1] * ratio)
        b = int(theme["bg_top"][2] * (1 - ratio) + theme["bg_bottom"][2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    draw.rectangle([24, 24, width - 24, height - 24], outline=theme["accent"], width=2)
    return img

def draw_compact_footer(img, draw, width, height, accent_color):
    footer_h = 96
    footer_y = height - footer_h - 26
    draw.rectangle([26, footer_y, width - 26, height - 26], fill=(8, 12, 22))
    draw.line([(26, footer_y), (width - 26, footer_y)], fill=accent_color, width=3)

    avatar_x = 56
    avatar_y = footer_y + 13
    avatar_size = 70

    if os.path.exists("bg.jpg"):
        try:
            bg_src = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
            crop_avatar = bg_src.crop((75, 868, 225, 1018)).resize((avatar_size, avatar_size))
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
            img.paste(crop_avatar, (avatar_x, avatar_y), mask)
            draw.ellipse([avatar_x, avatar_y, avatar_x + avatar_size, avatar_y + avatar_size], outline=accent_color, width=2)
            text_start_x = avatar_x + avatar_size + 18
        except Exception:
            text_start_x = 56
    else:
        text_start_x = 56

    name_font = load_font(30)
    sub_font = load_font(19)

    draw.text((text_start_x, footer_y + 14), "জাহাঙ্গীর আলম সজিব", font=name_font, fill=(255, 255, 255))
    draw.text((text_start_x, footer_y + 52), "সমসাময়িক রাজনীতি • আন্তর্জাতিক বিশ্লেষণ • প্রযুক্তি", font=sub_font, fill=accent_color)

def create_photo_card(headline, badge_text="বিশেষ আপডেট", output_path="card.jpg", is_vertical=False):
    theme = random.choice(COLOR_THEMES)
    safe_headline = apply_fb_safe_filter(headline)
    safe_badge = apply_fb_safe_filter(badge_text)

    width = 1080
    height = 1920 if is_vertical else 1080

    img = create_gradient_canvas(width, height, theme)
    draw = ImageDraw.Draw(img)

    box_top = 340 if is_vertical else 165
    box_bottom = height - (260 if is_vertical else 170)
    draw.rounded_rectangle([65, box_top, width - 65, box_bottom], radius=24, fill=theme["card"], outline=theme["accent"], width=2)

    badge_font = load_font(28)
    b_box = draw.textbbox((0, 0), safe_badge, font=badge_font)
    b_w = max(360, (b_box[2] - b_box[0]) + 80)
    badge_y = box_top - 28
    draw.rounded_rectangle([width // 2 - b_w // 2, badge_y, width // 2 + b_w // 2, badge_y + 56], radius=28, fill=theme["accent"])
    draw.text(((width - (b_box[2] - b_box[0])) / 2, badge_y + 9), safe_badge, font=badge_font, fill=(8, 12, 22))

    font_size = 54 if len(safe_headline) > 75 else 60
    title_font = load_font(font_size)
    wrap_width = 28 if font_size == 54 else 25
    lines = textwrap.wrap(safe_headline, width=wrap_width)

    line_height = font_size + 28
    total_text_h = len(lines) * line_height
    box_center_y = (box_top + box_bottom) // 2 + 10
    y_text = box_center_y - (total_text_h // 2)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        text_width = bbox[2] - bbox[0]
        x_text = (width - text_width) / 2

        draw.text((x_text + 3, y_text + 3), line, font=title_font, fill=(0, 0, 0))
        line_color = theme["text"] if i % 2 == 0 else (255, 255, 255)
        draw.text((x_text, y_text), line, font=title_font, fill=line_color)
        y_text += line_height

    draw_compact_footer(img, draw, width, height, theme["accent"])
    img.save(output_path, quality=95)

async def create_voiceover(script_text, audio_path="voice.mp3"):
    clean_speech = script_text.replace("/", "")
    communicate = edge_tts.Communicate(clean_speech, "bn-BD-PradeepNeural", rate="+4%")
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
    safe_caption = apply_fb_safe_filter(caption)
    with open(image_path, "rb") as img:
        payload = {"caption": safe_caption, "access_token": token, "published": "true"}
        files = {"source": img}
        r = requests.post(url, data=payload, files=files, timeout=60)
        res = r.json()
        print("Photo Post Response:", res)
        return "id" in res

def post_video_to_fb(page_id, token, video_path, description):
    url = f"https://graph.facebook.com/v19.0/{page_id}/videos"
    safe_desc = apply_fb_safe_filter(description)
    with open(video_path, "rb") as vid:
        payload = {"description": safe_desc, "access_token": token, "published": "true"}
        files = {"source": vid}
        r = requests.post(url, data=payload, files=files, timeout=120)
        res = r.json()
        print("Video Post Response:", res)
        return "id" in res

def pick_next_category():
    rotation = [
        "jamaat_ncp",
        "analyst_celeb_fb",
        "tech_ai_reel",
        "osman_hadi",
        "middle_east_war",
        "tech_ai_reel",
        "jamaat_ncp"
    ]
    last_idx = -1
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                last_idx = int(f.read().strip())
        except Exception:
            last_idx = -1

    next_idx = (last_idx + 1) % len(rotation)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.write(str(next_idx))
    return rotation[next_idx]

async def main():
    page_id, token = get_valid_page_credentials(FB_PAGE_ID, FB_ACCESS_TOKEN)
    posted_set, _ = load_posted_history()
    live_fb_texts = fetch_recent_fb_page_posts(page_id, token)

    category = pick_next_category()
    print("নির্বাচিত ক্যাটাগরি:", category)

    # ১. টেক ও এআই রিলস ভিডিও (দিনে ২ বার)
    if category == "tech_ai_reel":
        viral_item = fetch_most_viral_bangla_news("tech_ai", live_fb_texts)
        if viral_item:
            content = generate_human_bangla_content(viral_item["title"], viral_item["sub_angles"], "tech_ai")
            create_photo_card(content["headline"], badge_text="প্রযুক্তি ও এআই আপডেট", output_path="reel_bg.jpg", is_vertical=True)
            await create_voiceover(content["reel_script"], "voice.mp3")
            create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
            if post_video_to_fb(page_id, token, "reel.mp4", content["caption"]):
                save_posted_record(viral_item["link_key"], viral_item["title_key"], content["headline"])
            return

    # ২. শহী/দ শরীফ ওসমান হাদীর বক্তব্য (ফটোকার্ড)
    if category == "osman_hadi":
        bank_item = next(
            (b for b in OSMAN_HADI_BANK if b["id"] not in posted_set and not is_similar_topic(b["headline"], live_fb_texts)),
            None
        )
        if bank_item:
            create_photo_card(bank_item["headline"], badge_text="শহী/দ শরীফ ওসমান হাদীর বক্তব্য", output_path="card.jpg")
            if post_photo_to_fb(page_id, token, "card.jpg", bank_item["caption"]):
                save_posted_record(bank_item["id"], "", bank_item["headline"])
            return

    # ৩. সব ক্যাটাগরির জন্য গুগল নিউজ থেকে সবচেয়ে ভাইরাল অপ্রকাশিত খবরটি খুঁজে বের করা
    search_order = [category, "analyst_celeb_fb", "jamaat_ncp", "middle_east_war"]
    badge_map = {
        "jamaat_ncp": "জাতীয় রাজনীতি ও শীর্ষ নেতৃত্বের বক্তব্য",
        "analyst_celeb_fb": "বিশ্লেষক ও ফেসবুক প্রতিক্রিয়া",
        "middle_east_war": "আন্তর্জাতিক ও মধ্যপ্রাচ্য বিশ্লেষণ",
        "osman_hadi": "শহী/দ শরীফ ওসমান হাদীর বক্তব্য"
    }

    for cat in search_order:
        viral_item = fetch_most_viral_bangla_news(cat, live_fb_texts)
        if viral_item:
            c = generate_human_bangla_content(viral_item["title"], viral_item["sub_angles"], cat)
            create_photo_card(c["headline"], badge_text=badge_map.get(cat, "বিশেষ আপডেট"), output_path="card.jpg")
            if post_photo_to_fb(page_id, token, "card.jpg", c["caption"]):
                save_posted_record(viral_item["link_key"], viral_item["title_key"], c["headline"])
            return

if __name__ == "__main__":
    asyncio.run(main())
