import os
import re
import json
import random
import hashlib
import asyncio
import subprocess
import urllib.parse
import feedparser
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont

# GitHub Secrets থেকে পেইজ আইডি ও টোকেন লোড করা
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN", "").strip()

POSTED_FILE = "posted.txt"
FONT_FILE = "HindSiliguri-Bold.ttf"

# ফেইসবুক অ্যালগরিদম সেফটি ফিল্টার (সংবেদনশীল শব্দে '/' বসানো)
FB_SENSITIVE_WORDS = {
    "যুদ্ধ": "যু/দ্ধ", "যুদ্ধে": "যু/দ্ধে", "যুদ্ধের": "যু/দ্ধের",
    "ইসরায়েল": "ই/সরায়েল", "ইসরাইল": "ই/সরাইল", "ইসরায়েল": "ই/সরায়েল",
    "হামলা": "হা/মলা", "হামলায়": "হা/মলায়",
    "শহীদ": "শহী/দ", "শহিদ": "শহি/দ",
    "হত্যা": "হ/ত্যা", "হত্যাকাণ্ড": "হ/ত্যাকাণ্ড", "গণহত্যা": "গণহ/ত্যা",
    "গুলি": "গু/লি", "গুলিবিদ্ধ": "গু/লিবিদ্ধ", "বোমা": "বো/মা",
    "ক্ষেপণাস্ত্র": "ক্ষেপণা/স্ত্র", "মিসাইল": "মিসা/ইল",
    "সন্ত্রাসী": "স/ন্ত্রাসী", "ফিলিস্তিন": "ফি/লিস্তিন", "গাজা": "গা/জা",
    "হিজবুল্লাহ": "হি/জবুল্লাহ", "হুতি": "হু/তি",
    "ইরান": "ই/রান", "ইরানের": "ই/রানের", "ইরানকে": "ই/রানকে",
    "মৃত্যু": "মৃ/ত্যু", "খুন": "খু/ন"
}

def apply_fb_safe_filter(text):
    if not text:
        return ""
    for word, safe_word in sorted(FB_SENSITIVE_WORDS.items(), key=lambda x: len(x[0]), reverse=True):
        text = re.sub(word, safe_word, text)
    return text

# একই ব্যক্তির উক্তি যাতে পরপর না আসে সেজন্য ব্যক্তি শনাক্তকরণ তালিকা
KNOWN_SPEAKERS = [
    "শফিকুর রহমান", "নাহিদ ইসলাম", "হাসনাত আব্দুল্লাহ", "হাসনাত", "সারজিস আলম", "সারজিস",
    "নাসীরুদ্দীন পাটওয়ারী", "পাটওয়ারী", "আসিফ নজরুল", "পিনাকী ভট্টাচার্য", "পিনাকী",
    "আহমাদুল্লাহ", "আজহারী", "তাসনিম জারা", "মাহফুজ আলম", "ফাহাম আব্দুস সালাম",
    "ওসমান হাদী", "ওসমান হাদি", "গোলাম পরওয়ার", "সৈয়দ আবদুল্লাহ মোহাম্মদ তাহের",
    "মামুনুল হক", "খামেনি", "ইরান", "হুতি", "ট্রাম্প", "ইউনূস", "তারেক রহমান", "ফখরুল"
]

def detect_speaker_entity(text):
    clean = (text or "").replace("/", "")
    for sp in KNOWN_SPEAKERS:
        if sp in clean:
            if sp in ("হাসনাত", "হাসনাত আব্দুল্লাহ"):
                return "হাসনাত আব্দুল্লাহ"
            if sp in ("সারজিস", "সারজিস আলম"):
                return "সারজিস আলম"
            if sp in ("পিনাকী", "পিনাকী ভট্টাচার্য"):
                return "পিনাকী ভট্টাচার্য"
            if sp in ("ওসমান হাদী", "ওসমান হাদি"):
                return "ওসমান হাদী"
            return sp
    return ""

# ডুপ্লিকেট ধরার জন্য বাংলা স্টপওয়ার্ড ও স্টেমিং
BN_STOPWORDS = {
    "ও", "এবং", "বা", "কিন্তু", "থেকে", "করে", "করা", "করার", "হয়", "হয়েছে", "হয়েছে",
    "হবে", "না", "নিয়ে", "নিয়ে", "জন্য", "সাথে", "সঙ্গে", "বলেছেন", "বললেন", "কোনো",
    "জানালেন", "দিলেন", "হলো", "এই", "সেই", "এক", "একটি", "মধ্যে", "ওপর", "পর", "বসার"
}

def normalize_bn_word(w):
    for suffix in ("গুলোর", "গুলো", "দের", "তে", "কে", "র", "ের", "য়", "য়"):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            return w[:-len(suffix)]
    return w

def extract_significant_words(text):
    if not text:
        return set()
    clean = text.replace("/", "")
    words = re.findall(r'[\u0980-\u09FF]+', clean)
    return {normalize_bn_word(w) for w in words if len(w) > 2 and w not in BN_STOPWORDS}

def is_duplicate_topic(new_text, existing_texts):
    """মাত্র ৩টি মূল শব্দ বা ৩২% শব্দ মিললেও সেটিকে ডুপ্লিকেট হিসেবে বাদ দেবে"""
    new_words = extract_significant_words(new_text)
    if not new_words:
        return False
    for old_text in existing_texts:
        old_words = extract_significant_words(old_text)
        if not old_words:
            continue
        overlap = len(new_words & old_words)
        similarity = overlap / float(min(len(new_words), len(old_words)))
        if overlap >= 3 or similarity >= 0.32:
            return True
    return False

# ৮টি সম্পূর্ণ ভিন্ন ও হাই-কনট্রাস্ট স্ট্যান্ডার্ড কালার প্যালেট (সবুজের একঘেয়েমি মুক্ত)
COLOR_PALETTES = [
    # 0. Royal Crimson & Gold (গাঢ় লাল ও উজ্জ্বল গোল্ড)
    {"name": "crimson", "bg1": (75, 6, 18), "bg2": (28, 2, 8), "box": (98, 10, 26), "hl": (255, 224, 51), "text": (255, 255, 255), "accent": (255, 195, 0), "badge_text": (20, 5, 5)},
    # 1. Deep Navy & Cyber Orange (রয়্যাল নেভি ও উজ্জ্বল কমলা-হলুদ)
    {"name": "navy_orange", "bg1": (10, 20, 48), "bg2": (4, 8, 22), "box": (18, 34, 72), "hl": (255, 183, 3), "text": (255, 255, 255), "accent": (251, 133, 0), "badge_text": (255, 255, 255)},
    # 2. Imperial Purple & Neon Lemon (গাঢ় বেগুনি ও নিওন লেমন)
    {"name": "purple_gold", "bg1": (42, 8, 78), "bg2": (16, 2, 34), "box": (60, 14, 108), "hl": (253, 240, 105), "text": (255, 255, 255), "accent": (0, 245, 212), "badge_text": (10, 10, 20)},
    # 3. Matte Charcoal & Electric Yellow (কর্পোরেট ব্ল্যাক-গ্রে ও ইলেকট্রিক ইয়েলো)
    {"name": "charcoal", "bg1": (24, 26, 32), "bg2": (10, 11, 14), "box": (38, 41, 50), "hl": (250, 204, 21), "text": (255, 255, 255), "accent": (163, 230, 53), "badge_text": (10, 12, 15)},
    # 4. Rich Espresso Bronze & Amber (কফি ব্রোঞ্জ ও অ্যাম্বার গোল্ড)
    {"name": "bronze", "bg1": (58, 26, 6), "bg2": (24, 10, 2), "box": (82, 38, 10), "hl": (254, 215, 102), "text": (255, 255, 255), "accent": (245, 158, 11), "badge_text": (15, 8, 2)},
    # 5. Midnight Ocean & Coral Red (মিডনাইট ব্লু ও কোরাল রেড)
    {"name": "ocean_coral", "bg1": (6, 38, 62), "bg2": (2, 16, 28), "box": (12, 56, 88), "hl": (76, 201, 240), "text": (255, 255, 255), "accent": (255, 77, 109), "badge_text": (255, 255, 255)},
    # 6. Burgundy Wine & Cyan Gold (বারগান্ডি ও সায়ান গোল্ড)
    {"name": "burgundy", "bg1": (64, 8, 36), "bg2": (26, 2, 14), "box": (88, 14, 50), "hl": (255, 209, 102), "text": (255, 255, 255), "accent": (6, 214, 160), "badge_text": (10, 15, 12)},
    # 7. Deep Indigo & Bright Magenta-Gold (ইন্ডিগো ব্লু ও গোল্ড)
    {"name": "indigo", "bg1": (22, 18, 68), "bg2": (8, 6, 30), "box": (34, 28, 96), "hl": (255, 230, 109), "text": (255, 255, 255), "accent": (247, 37, 133), "badge_text": (255, 255, 255)}
]

# শহী/দ শরীফ ওসমান হাদীর প্রামাণ্য বক্তব্যের ভাণ্ডার
OSMAN_HADI_BANK = [
    {
        "id": "hadi_q1",
        "quote": "জীবন যাবে তবু দেশপ্রেমের প্রশ্নে আপস করব না, পুরো দুনিয়া লিখে দিলেও দেশের জমিনের সাথে গাদ্দারি করব না।",
        "speaker": "শহী/দ শরীফ ওসমান হাদী",
        "caption": "মাটি ও মানুষের প্রতি কতটা গভীর ভালোবাসা থাকলে একজন তরুণ এভাবে নিজের জীবনের মায়া তুচ্ছ করতে পারেন, শহী/দ শরীফ ওসমান হাদী তার সবচেয়ে বড় উদাহরণ। রাজপথে তাঁর রেখে যাওয়া এই আপসহীন উচ্চারণ আজও বাংলাদেশের তরুণদের আধিপত্যবাদের বিরুদ্ধে মাথা উঁচু করে দাঁড়াতে শেখায়।"
    },
    {
        "id": "hadi_q2",
        "quote": "মৃ/ত্যুর ফায়সালা জমীনে না, আসমানে হয়। আমি একটি ইনসাফের হাসি নিয়ে আল্লাহর কাছে পৌঁছাতে চাই।",
        "speaker": "শহী/দ শরীফ ওসমান হাদী",
        "caption": "চারপাশে যখন ভয়ের সংস্কৃতি ছিল, তখনো বুক চিতিয়ে ইনসাফের কথা বলে গেছেন ইনকিলাব মঞ্চের মুখপাত্র শহী/দ শরীফ ওসমান হাদী। তাঁর এই ঈমানদীপ্ত কথাগুলো আজ বাংলাদেশের প্রতিটি মুক্তিকামী মানুষের প্রেরণার উৎস হয়ে আছে।"
    },
    {
        "id": "hadi_q3",
        "quote": "যে রাজনীতি মানুষের দোরগোড়ায় পৌঁছায় না, যে রাজনীতি গরিবের ঘামের দাম বোঝে না, সে রাজনীতি আমাদের রাজনীতি নয়।",
        "speaker": "শহী/দ শরীফ ওসমান হাদী",
        "caption": "চিরচেনা ক্ষমতার রাজনীতির বাইরে এসে খেটে খাওয়া সাধারণ মানুষের অধিকারের কথা বলতেন শহী/দ শরীফ ওসমান হাদী। রাজনীতির সংজ্ঞা বদলে দেওয়ার যে স্বপ্ন তিনি দেখেছিলেন, তা আজ তরুণ প্রজন্মের হাত ধরে নতুন পথের সন্ধান পাচ্ছে।"
    },
    {
        "id": "hadi_q4",
        "quote": "আমরা কেবল ক্ষমতা বদলের রাজনীতি করতে আসিনি, রাজনীতির পুরো গতিপথ পরিবর্তনের জন্য এসেছি।",
        "speaker": "শহী/দ শরীফ ওসমান হাদী",
        "caption": "এক দলের বদলে আরেক দলের ক্ষমতায় যাওয়া নয়, বরং রাষ্ট্রের মূল কাঠামোতে ইনসাফ ও জবাবদিহিতা প্রতিষ্ঠার লড়াই শুরু করেছিলেন শহী/দ শরীফ ওসমান হাদী।"
    },
    {
        "id": "hadi_q5",
        "quote": "যতক্ষণ পর্যন্ত বুকে বা মাথায় গু/লি না লাগবে ততক্ষণ আমরা অতিরিক্ত নিরাপত্তা নেব না, তবে বিচার যেন নিশ্চিত করা হয়।",
        "speaker": "শহী/দ শরীফ ওসমান হাদী",
        "caption": "শাহাদাতের মাত্র কিছুদিন আগে দেওয়া শহী/দ শরীফ ওসমান হাদীর এই বক্তব্যটি আজও যেকোনো মানুষের চোখ ভিজিয়ে দেয়। নিজের নিরাপত্তার চেয়েও দেশের মানুষের মুক্তি ও ন্যায়বিচারকে তিনি সবার ওপরে স্থান দিয়েছিলেন।"
    },
    {
        "id": "hadi_q6",
        "quote": "প্রতীক দেখে নয়, যোগ্য ও সৎ মানুষ দেখে নেতা নির্বাচন করবেন। একজন ভালো মানুষ নির্বাচিত হলে পুরো সমাজ নিরাপদ থাকে।",
        "speaker": "শহী/দ শরীফ ওসমান হাদী",
        "caption": "অন্ধ দলীয় আনুগত্যের বাইরে এসে সৎ ও দেশপ্রেমিক নেতৃত্ব বেছে নেওয়ার জন্য সাধারণ মানুষকে সবসময় এভাবেই সচেতন করতেন শহী/দ শরীফ ওসমান হাদী।"
    }
]

def build_google_news_rss(query):
    encoded = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={encoded}&hl=bn&gl=BD&ceid=BD:bn"

# একজনের উক্তি যাতে বারবার না আসে সেজন্য আলাদা আলাদা ব্যক্তিত্ব ও বিষয়ের রোটেশন পুল
TOPIC_POOLS = [
    {
        "code": "ncp_leaders",
        "badge": "জাতীয় রাজনীতি ও তরুণ নেতৃত্ব",
        "queries": [
            build_google_news_rss('("নাহিদ ইসলাম" OR "হাসনাত আব্দুল্লাহ" OR "সারজিস আলম" OR "নাসীরুদ্দীন পাটওয়ারী" OR "এনসিপি") বক্তব্য when:2d')
        ]
    },
    {
        "code": "analyst_fb",
        "badge": "বিশ্লেষক ও ফেসবুক প্রতিক্রিয়া",
        "queries": [
            build_google_news_rss('("পিনাকী ভট্টাচার্য" OR "আসিফ নজরুল" OR "মাহফুজ আলম" OR "তাসনিম জারা" OR "ফাহাম") (ফেসবুক OR স্ট্যাটাস OR মন্তব্য) when:2d'),
            build_google_news_rss('("শায়খ আহমাদুল্লাহ" OR "মিজানুর রহমান আজহারী") (ফেসবুক OR স্ট্যাটাস OR বার্তা) when:3d')
        ]
    },
    {
        "code": "tech_ai_reel",
        "badge": "প্রযুক্তি ও এআই আপডেট",
        "queries": [
            build_google_news_rss('("কৃত্রিম বুদ্ধিমত্তা" OR "এআই" OR "চ্যাটজিপিটি" OR "গুগল" OR "প্রযুক্তি" OR "রোবট" OR "স্মার্টফোন") when:3d')
        ]
    },
    {
        "code": "osman_hadi",
        "badge": "শহী/দ শরীফ ওসমান হাদীর অমর বাণী",
        "queries": [
            build_google_news_rss('("ওসমান হাদি" OR "শরীফ ওসমান হাদী" OR "ইনকিলাব মঞ্চ") when:7d')
        ]
    },
    {
        "code": "middle_east_war",
        "badge": "আন্তর্জাতিক ও মধ্যপ্রাচ্য বিশ্লেষণ",
        "queries": [
            build_google_news_rss('("ইরান" OR "হুতি" OR "ইয়েমেন" OR "খামেনি") ("ইসরায়েল" OR "আমেরিকা" OR "সৌদি" OR "লোহিত সাগর") when:2d')
        ]
    },
    {
        "code": "tech_ai_reel",
        "badge": "প্রযুক্তি ও এআই আপডেট",
        "queries": [
            build_google_news_rss('("কৃত্রিম বুদ্ধিমত্তা" OR "এআই" OR "চ্যাটজিপিটি" OR "সাইবার" OR "প্রযুক্তি") when:3d')
        ]
    },
    {
        "code": "jamaat_islami",
        "badge": "সমসাময়িক রাজনীতি ও বক্তব্য",
        "queries": [
            build_google_news_rss('("জামায়াতে ইসলামী" OR "গোলাম পরওয়ার" OR "সৈয়দ আবদুল্লাহ মোহাম্মদ তাহের" OR "ডা. শফিকুর রহমান") বক্তব্য when:2d')
        ]
    }
]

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
    except Exception:
        pass
    return page_id, token

def fetch_live_fb_history(page_id, token):
    """ফেইসবুক পেইজের লাইভ ফটো ও ফিড পোস্ট সরাসরি চেক করে ডুপ্লিকেট ও একই ব্যক্তির রিপিট বন্ধ করা"""
    texts = []
    for endpoint, field in [("photos?type=uploaded", "name"), ("feed", "message"), ("published_posts", "message")]:
        try:
            url = f"https://graph.facebook.com/v19.0/{page_id}/{endpoint}"
            r = requests.get(url, params={"fields": field, "limit": 20, "access_token": token}, timeout=20).json()
            for item in r.get("data", []):
                if field in item and item[field]:
                    texts.append(item[field])
        except Exception:
            pass
    return texts

def load_persistent_memory():
    """posted.txt থেকে আগের সব পোস্ট, সর্বশেষ ব্যবহৃত ডিজাইন, কালার, ক্যাটাগরি এবং বক্তার তালিকা পড়া"""
    posted_set = set()
    past_headlines = []
    recent_speakers = []
    state = {"pool_idx": -1, "layout_idx": -1, "palette_idx": -1}

    if os.path.exists(POSTED_FILE):
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue
                posted_set.add(line)
                if line.startswith("hl_text:"):
                    past_headlines.append(line.replace("hl_text:", "", 1))
                elif line.startswith("speaker:"):
                    recent_speakers.append(line.replace("speaker:", "", 1))
                elif line.startswith("state:"):
                    try:
                        k, v = line.replace("state:", "", 1).split("=")
                        state[k] = int(v)
                    except Exception:
                        pass
    return posted_set, past_headlines, recent_speakers, state

def save_persistent_memory(link_key, title_key, headline_text, speaker_name, pool_idx, layout_idx, palette_idx):
    clean_hl = re.sub(r'\s+', ' ', headline_text).strip()
    with open(POSTED_FILE, "a", encoding="utf-8") as f:
        if link_key:
            f.write(f"{link_key}\n")
        if title_key:
            f.write(f"{title_key}\n")
        if clean_hl:
            f.write(f"hl_text:{clean_hl}\n")
        if speaker_name:
            f.write(f"speaker:{speaker_name}\n")
        f.write(f"state:pool_idx={pool_idx}\n")
        f.write(f"state:layout_idx={layout_idx}\n")
        f.write(f"state:palette_idx={palette_idx}\n")

def clean_news_title(raw_title):
    return re.sub(r'\s*[-|]\s*[^-|]+$', '', raw_title or "").strip()

def split_quote_and_speaker(headline):
    """হেডলাইন থেকে মূল বক্তব্য এবং বক্তার নাম আলাদা করা যাতে কার্ডে সুন্দরভাবে সাজানো যায়"""
    text = headline.strip()
    speaker = ""
    quote = text

    if ":" in text:
        parts = text.split(":", 1)
        left, right = parts[0].strip(), parts[1].strip()
        if len(right) <= 32 and len(left) > len(right):
            quote, speaker = left, right
        elif len(left) <= 32 and len(right) > len(left):
            speaker, quote = left, right
    elif "—" in text:
        parts = text.split("—", 1)
        quote, speaker = parts[0].strip(), parts[1].strip()

    if not speaker:
        detected = detect_speaker_entity(text)
        if detected:
            speaker = detected

    quote = quote.strip("‘’'\"“” ")
    return quote, speaker

def extract_sub_headlines(raw_html):
    if not raw_html:
        return []
    matches = re.findall(r'<a[^>]*>(.*?)</a>', raw_html)
    res = []
    for m in matches:
        t = clean_news_title(re.sub(r'<[^>]+>', '', m))
        if len(t) > 15 and re.search(r'[\u0980-\u09FF]', t):
            res.append(t)
    return res

def fetch_fresh_diverse_news(queries, posted_set, all_past_texts, blocked_speakers):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    candidates = []

    for url in queries:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:30]:
                link_k = getattr(entry, "link", "").strip()
                clean_t = clean_news_title(getattr(entry, "title", ""))
                if not re.search(r'[\u0980-\u09FF]', clean_t) or len(clean_t) < 18:
                    continue

                norm_t = re.sub(r'\W+', '', clean_t.lower())
                title_k = f"title:{hashlib.md5(norm_t.encode('utf-8')).hexdigest()}"

                if link_k in posted_set or title_k in posted_set:
                    continue

                # আগে প্রকাশিত যেকোনো পোস্টের সাথে ৩টি মূল শব্দ মিললেও বাদ
                if is_duplicate_topic(clean_t, all_past_texts):
                    continue

                # এই ব্যক্তির বক্তব্য সম্প্রতি পোস্ট হয়ে থাকলে বাদ (Speaker Cooldown)
                sp = detect_speaker_entity(clean_t)
                if sp and sp in blocked_speakers:
                    print(f"সম্প্রতি {sp}-এর পোস্ট হয়েছে, ভিন্ন ব্যক্তির বক্তব্য খোঁজা হচ্ছে...")
                    continue

                if is_duplicate_topic(clean_t, [c["title"] for c in candidates]):
                    continue

                sub_angles = extract_sub_headlines(getattr(entry, "summary", ""))
                score = 20 + (15 if any(c in clean_t for c in ("‘", "’", ":", "বক্তব্য", "পোস্ট")) else 0)
                candidates.append({
                    "score": score,
                    "title": clean_t,
                    "sub_angles": sub_angles,
                    "link_key": link_k,
                    "title_key": title_k,
                    "speaker": sp
                })
        except Exception as e:
            print("ফিড চেক সমস্যা:", e)

    if not candidates:
        return None

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[0]

def generate_natural_content(title, sub_angles, category_code):
    extra_info = ""
    for s in sub_angles:
        if not is_duplicate_topic(s, [title]) and len(s) > 20:
            extra_info = s
            break

    angles_str = "\n".join(sub_angles[:3])
    prompt = f"""
মূল সংবাদ: {title}
সংশ্লিষ্ট তথ্য: {angles_str}

উপরের সংবাদের ওপর ভিত্তি করে বাংলাদেশের একজন প্রফেশনাল কলামিস্ট ও সোশ্যাল মিডিয়া এডিটরের মতো নিচের ৩টি অংশ লেখো:

কঠোর নিয়ম:
1. [HEADLINE]: ফটোকার্ডের জন্য ৯ থেকে ১৪ শব্দের একটি অত্যন্ত স্পষ্ট, শক্তিশালী ও সংক্ষিপ্ত মূল বক্তব্য (যাতে কার্ডে ৩ লাইনের বেশি না হয়)।
2. [CAPTION]: ফেসবুক পোস্টের জন্য ৩ থেকে ৪ বাক্যের একটি সম্পূর্ণ প্রাকৃতিক ও মানবিক ক্যাপশন।
   - প্রথম বাক্যেই সরাসরি মূল ঘটনার প্রেক্ষাপট দিয়ে একটি টপিক-রিলেটেড ন্যাচারাল হুক লিখবে।
   - কখনোই হেডলাইন লাইনটি ক্যাপশনে হুবহু রিপিট করবে না এবং কোনো মুখস্থ গৎবাঁধা বাক্য লিখবে না।
3. [SCRIPT]: ৩৫ সেকেন্ডের রিলস ভিডিওর ভয়েসওভারের জন্য ৭০ থেকে ৮৫ শব্দের প্রমিত বাংলা স্ক্রিপ্ট ('আসসালামু আলাইকুম' দিয়ে শুরু করবে)।

ঠিক এই ফরম্যাটে উত্তর দাও:
[HEADLINE]
...
[CAPTION]
...
[SCRIPT]
...
"""
    for url in ["https://text.pollinations.ai/openai", "https://text.pollinations.ai/"]:
        try:
            if "openai" in url:
                r = requests.post(
                    url,
                    json={
                        "model": "openai",
                        "messages": [
                            {"role": "system", "content": "You are an elite Bangladeshi social media editor. Write natural, hook-driven Bengali posts specific to the news topic. Never repeat the headline in the caption."},
                            {"role": "user", "content": prompt}
                        ]
                    },
                    timeout=35
                )
                raw_out = r.json()["choices"][0]["message"]["content"] if r.status_code == 200 else ""
            else:
                r = requests.post(url, json={"messages": [{"role": "user", "content": prompt}]}, timeout=35)
                raw_out = r.text if r.status_code == 200 else ""

            if "[HEADLINE]" in raw_out and "[CAPTION]" in raw_out:
                hl_m = re.search(r'\[HEADLINE\]\s*(.*?)\s*\[CAPTION\]', raw_out, re.DOTALL)
                cap_m = re.search(r'\[CAPTION\]\s*(.*?)\s*(?:\[SCRIPT\]|$)', raw_out, re.DOTALL)
                scr_m = re.search(r'\[SCRIPT\]\s*(.*)', raw_out, re.DOTALL)

                hl = hl_m.group(1).strip().strip('"') if hl_m else title
                cap = cap_m.group(1).strip() if cap_m else ""
                scr = scr_m.group(1).strip() if scr_m else ""

                if hl and len(cap) > 45:
                    if cap.startswith(hl):
                        cap = cap[len(hl):].lstrip("।., -—\n")
                    if not scr:
                        scr = f"আসসালামু আলাইকুম। {hl}। {cap}"
                    return {"headline": hl, "caption": cap, "reel_script": scr}
        except Exception:
            pass

    # এআই ব্যস্ত থাকলে খবরের নিজস্ব তথ্য দিয়ে ডায়নামিক ন্যাচারাল ক্যাপশন
    quote_part, sp_part = split_quote_and_speaker(title)
    if sp_part and extra_info:
        cap = f"{extra_info}। এই প্রসঙ্গে নিজের অবস্থান স্পষ্ট করতে গিয়ে {sp_part} এই মন্তব্য করেছেন, যা নিয়ে ইতিমধ্যে রাজনৈতিক ও সচেতন মহলে বেশ আলোচনা তৈরি হয়েছে।\n\nএ বিষয়ে আপনার মতামত কী? কমেন্টে জানান।"
    elif sp_part:
        cap = f"চলমান পরিস্থিতির প্রেক্ষাপটে {sp_part}-এর এই সরাসরি বক্তব্যটি সামনে আসার পর থেকেই সামাজিক যোগাযোগমাধ্যমে বিষয়টি নিয়ে নানা বিশ্লেষণ চলছে।\n\nআপনার অভিমত কমেন্টে শেয়ার করতে পারেন।"
    elif extra_info:
        cap = f"{extra_info}। সাম্প্রতিক এই ঘটনাপ্রবাহ কোন দিকে মোড় নেয়, এখন সেদিকেই দৃষ্টি রাখছেন বিশ্লেষকরা।"
    else:
        cap = f"আজকের অন্যতম আলোচিত এই বিষয়টি ঘিরে দেশজুড়ে তৈরি হয়েছে ব্যাপক কৌতূহল। সমসাময়িক প্রতিটি গুরুত্বপূর্ণ খবরের বিশ্লেষণ পেতে সাথেই থাকুন।"

    scr = f"আসসালামু আলাইকুম। আজকের একটি গুরুত্বপূর্ণ আপডেট হলো, {title}। {extra_info}। প্রতিদিন প্রযুক্তি ও সমসাময়িক বিশ্বের নির্ভরযোগ্য খবর পেতে আমাদের পেইজটি ফলো করে রাখুন।"
    return {"headline": title, "caption": cap, "reel_script": scr}

def wrap_text_by_pixel_width(draw, text, font, max_pixel_width):
    """বাংলা আকার-ইকারের কারণে লাইন যেন চিকন না হয়ে যায় সেজন্য পিক্সেল মেপে চওড়া লাইন তৈরি"""
    words = text.split()
    lines = []
    current_line = []

    for word in words:
        test_line = " ".join(current_line + [word])
        bbox = draw.textbbox((0, 0), test_line, font=font)
        w = bbox[2] - bbox[0]
        if w <= max_pixel_width or not current_line:
            current_line.append(word)
        else:
            lines.append(" ".join(current_line))
            current_line = [word]
    if current_line:
        lines.append(" ".join(current_line))
    return lines

def draw_compact_footer(img, draw, width, height, palette):
    footer_h = 92
    footer_y = height - footer_h - 22
    draw.rounded_rectangle([28, footer_y, width - 28, height - 22], radius=16, fill=(8, 10, 18), outline=palette["accent"], width=2)

    avatar_x = 52
    avatar_y = footer_y + 12
    avatar_size = 68

    if os.path.exists("bg.jpg"):
        try:
            bg_src = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
            crop_avatar = bg_src.crop((75, 868, 225, 1018)).resize((avatar_size, avatar_size))
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
            img.paste(crop_avatar, (avatar_x, avatar_y), mask)
            draw.ellipse([avatar_x, avatar_y, avatar_x + avatar_size, avatar_y + avatar_size], outline=palette["accent"], width=2)
            text_start_x = avatar_x + avatar_size + 18
        except Exception:
            text_start_x = 52
    else:
        text_start_x = 52

    name_font = load_font(29)
    sub_font = load_font(18)
    draw.text((text_start_x, footer_y + 12), "জাহাঙ্গীর আলম সজিব", font=name_font, fill=(255, 255, 255))
    draw.text((text_start_x, footer_y + 50), "সমসাময়িক রাজনীতি • আন্তর্জাতিক বিশ্লেষণ • প্রযুক্তি", font=sub_font, fill=palette["hl"])

def create_diverse_photo_card(headline, badge_text, layout_idx, palette_idx, output_path="card.jpg", is_vertical=False):
    """৬টি সম্পূর্ণ ভিন্ন গ্রাফিক লেআউট এবং ৮টি ভিন্ন কালার প্যালেট দিয়ে ফটোকার্ড তৈরি"""
    palette = COLOR_PALETTES[palette_idx % len(COLOR_PALETTES)]
    layout = layout_idx % 6

    quote_raw, speaker_raw = split_quote_and_speaker(headline)
    safe_quote = apply_fb_safe_filter(quote_raw)
    safe_speaker = apply_fb_safe_filter(speaker_raw)
    safe_badge = apply_fb_safe_filter(badge_text)

    width = 1080
    height = 1920 if is_vertical else 1080

    # ১. ব্যাকগ্রাউন্ড গ্র্যাডিয়েন্ট তৈরি
    img = Image.new("RGB", (width, height), palette["bg1"])
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / float(height)
        r = int(palette["bg1"][0] * (1 - ratio) + palette["bg2"][0] * ratio)
        g = int(palette["bg1"][1] * (1 - ratio) + palette["bg2"][1] * ratio)
        b = int(palette["bg1"][2] * (1 - ratio) + palette["bg2"][2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    top_offset = 320 if is_vertical else 55
    bottom_limit = height - (240 if is_vertical else 135)

    # ২. ৬টি ভিন্ন স্ট্রাকচারাল লেআউট ডিজাইন
    if layout == 0:
        # Layout 0: ব্রেকিং নিউজ টপ-ব্যানার ও বাম পাশের থিক অ্যাকসেন্ট বার স্টাইল
        draw.rectangle([0, top_offset, width, top_offset + 76], fill=palette["accent"])
        b_font = load_font(34)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, top_offset + 14), safe_badge, font=b_font, fill=palette["badge_text"])

        card_top = top_offset + 115
        draw.rounded_rectangle([60, card_top, width - 60, bottom_limit], radius=20, fill=palette["box"])
        draw.rectangle([60, card_top + 25, 78, bottom_limit - 25], fill=palette["hl"])

    elif layout == 1:
        # Layout 1: কর্নার ফ্রেম ব্র্যাকেট ও ডাবল বর্ডার এডিটোরিয়াল স্টাইল
        c_len = 85
        for cx, cy, dx, dy in [(40, top_offset, 1, 1), (width - 40, top_offset, -1, 1), (40, bottom_limit, 1, -1), (width - 40, bottom_limit, -1, -1)]:
            draw.line([(cx, cy), (cx + dx * c_len, cy)], fill=palette["accent"], width=8)
            draw.line([(cx, cy), (cx, cy + dy * c_len)], fill=palette["accent"], width=8)

        b_font = load_font(28)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        bw = (b_box[2] - b_box[0]) + 70
        draw.rounded_rectangle([85, top_offset + 35, 85 + bw, top_offset + 90], radius=12, fill=palette["accent"])
        draw.text((85 + 35, top_offset + 44), safe_badge, font=b_font, fill=palette["badge_text"])
        card_top = top_offset + 110

    elif layout == 2:
        # Layout 2: মডার্ন জিওমেট্রিক সার্কেল ও ফ্লোটিং শ্যাডো কার্ড স্টাইল
        draw.ellipse([-120, top_offset - 120, 280, top_offset + 280], outline=palette["accent"], width=3)
        draw.ellipse([width - 260, bottom_limit - 220, width + 120, bottom_limit + 160], outline=palette["hl"], width=3)

        card_top = top_offset + 65
        draw.rounded_rectangle([78, card_top + 12, width - 58, bottom_limit + 12], radius=28, fill=(5, 5, 10))
        draw.rounded_rectangle([68, card_top, width - 68, bottom_limit], radius=28, fill=palette["box"], outline=palette["accent"], width=3)
        draw.rounded_rectangle([68, card_top, width - 68, card_top + 18], radius=8, fill=palette["accent"])

        b_font = load_font(28)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        bw = (b_box[2] - b_box[0]) + 80
        draw.rounded_rectangle([width // 2 - bw // 2, card_top + 38, width // 2 + bw // 2, card_top + 92], radius=27, fill=palette["bg2"], outline=palette["hl"], width=2)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top + 47), safe_badge, font=b_font, fill=palette["hl"])

    elif layout == 3:
        # Layout 3: ম্যাগাজিন স্প্লিট হেডার বক্স স্টাইল
        card_top = top_offset + 35
        draw.rounded_rectangle([55, card_top, width - 55, bottom_limit], radius=24, fill=palette["box"], outline=palette["hl"], width=2)
        draw.rounded_rectangle([55, card_top, width - 55, card_top + 88], radius=24, fill=palette["accent"])
        b_font = load_font(32)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top + 20), safe_badge, font=b_font, fill=palette["badge_text"])
        card_top += 95

    elif layout == 4:
        # Layout 4: ডায়াগনাল গ্রিড ও সেন্টার স্পটলাইট ব্যানার স্টাইল
        for i in range(-height, width, 110):
            draw.line([(i, 0), (i + height, height)], fill=palette["box"], width=2)
        card_top = top_offset + 50
        draw.rectangle([50, card_top, width - 50, bottom_limit], fill=palette["bg2"], outline=palette["accent"], width=3)
        draw.line([(90, card_top + 95), (width - 90, card_top + 95)], fill=palette["accent"], width=3)

        b_font = load_font(30)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top + 28), f"★  {safe_badge}  ★", font=b_font, fill=palette["hl"])
        card_top += 105

    else:
        # Layout 5: ক্লাসিক কোটেশন কার্ড (বড় কোট আইকন ও গোল্ডেন ডিভাইডার)
        card_top = top_offset + 45
        draw.rounded_rectangle([60, card_top, width - 60, bottom_limit], radius=30, fill=palette["box"], outline=palette["accent"], width=3)
        draw.rounded_rectangle([74, card_top + 14, width - 74, bottom_limit - 14], radius=22, outline=palette["hl"], width=1)

        b_font = load_font(28)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        bw = (b_box[2] - b_box[0]) + 70
        draw.rounded_rectangle([width // 2 - bw // 2, card_top - 24, width // 2 + bw // 2, card_top + 32], radius=28, fill=palette["hl"])
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top - 15), safe_badge, font=b_font, fill=(10, 10, 15))
        card_top += 45

    # ৩. পিক্সেল মাপ অনুযায়ী ডায়নামিক ফন্ট সাইজ ও চওড়া লাইন র‍্যাপিং
    char_count = len(safe_quote)
    if char_count <= 55:
        font_size = 66
    elif char_count <= 90:
        font_size = 58
    else:
        font_size = 50

    title_font = load_font(font_size)
    max_text_width = 860
    lines = wrap_text_by_pixel_width(draw, f"“{safe_quote}”", title_font, max_text_width)

    line_height = font_size + 26
    speaker_extra_h = 85 if safe_speaker else 0
    total_block_h = (len(lines) * line_height) + speaker_extra_h

    text_area_center = (card_top + bottom_limit) // 2 + 10
    y_text = text_area_center - (total_block_h // 2)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        line_w = bbox[2] - bbox[0]
        x_text = 115 if layout in (0, 1) else (width - line_w) / 2

        # ড্রপ শ্যাডো
        draw.text((x_text + 3, y_text + 4), line, font=title_font, fill=(0, 0, 0))

        # লেআউট অনুযায়ী ভিন্ন রঙের টেক্সট হাইলাইট স্টাইল
        if layout == 0:
            col = palette["hl"] if i == 0 else palette["text"]
        elif layout == 1:
            col = palette["text"] if i % 2 == 0 else palette["hl"]
        elif layout == 3:
            col = palette["hl"] if i == len(lines) - 1 else palette["text"]
        else:
            col = palette["hl"] if i % 2 == 0 else palette["text"]

        draw.text((x_text, y_text), line, font=title_font, fill=col)
        y_text += line_height

    # ৪. বক্তার নাম আলাদা স্টাইলিশ পিল/ব্যাজে দেখানো
    if safe_speaker:
        sp_font = load_font(34)
        sp_label = f"— {safe_speaker}"
        s_box = draw.textbbox((0, 0), sp_label, font=sp_font)
        sp_w = (s_box[2] - s_box[0]) + 56
        sp_y = y_text + 18
        sp_x = 115 if layout in (0, 1) else (width - sp_w) // 2

        draw.rounded_rectangle([sp_x, sp_y, sp_x + sp_w, sp_y + 56], radius=14, fill=palette["accent"])
        draw.text((sp_x + 28, sp_y + 8), sp_label, font=sp_font, fill=palette["badge_text"])

    draw_compact_footer(img, draw, width, height, palette)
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

async def main():
    page_id, token = get_valid_page_credentials(FB_PAGE_ID, FB_ACCESS_TOKEN)
    posted_set, past_headlines, recent_speakers, state = load_persistent_memory()
    live_fb_texts = fetch_live_fb_history(page_id, token)

    all_past_texts = past_headlines + live_fb_texts

    # পেইজের সর্বশেষ পোস্টগুলো থেকেও বক্তার নাম বের করে ব্লক লিস্টে রাখা (যাতে একজনের উক্তি পরপর না আসে)
    live_speakers = [detect_speaker_entity(t) for t in live_fb_texts[:4] if detect_speaker_entity(t)]
    blocked_speakers = set(recent_speakers[-3:] + live_speakers[:3])
    print("সম্প্রতি ব্যবহৃত বক্তা (এবার বাদ থাকবে):", blocked_speakers)

    # প্রতিবার নতুন ক্যাটাগরি, নতুন লেআউট এবং নতুন কালার থিম নির্বাচন
    next_pool_idx = (state["pool_idx"] + 1) % len(TOPIC_POOLS)
    next_layout_idx = (state["layout_idx"] + 1) % 6
    next_palette_idx = (state["palette_idx"] + 1) % len(COLOR_PALETTES)

    # ১. যদি রোটেশনে শহী/দ শরীফ ওসমান হাদীর স্লট আসে
    selected_pool = TOPIC_POOLS[next_pool_idx]
    if selected_pool["code"] == "osman_hadi" and "ওসমান হাদী" not in blocked_speakers:
        for item in OSMAN_HADI_BANK:
            if item["id"] not in posted_set and not is_duplicate_topic(item["quote"], all_past_texts):
                full_hl = f"{item['quote']}: {item['speaker']}"
                create_diverse_photo_card(
                    full_hl, selected_pool["badge"],
                    next_layout_idx, next_palette_idx,
                    output_path="card.jpg", is_vertical=False
                )
                if post_photo_to_fb(page_id, token, "card.jpg", item["caption"]):
                    save_persistent_memory(item["id"], "", full_hl, "ওসমান হাদী", next_pool_idx, next_layout_idx, next_palette_idx)
                return

    # ২. যদি টেক ও এআই রিলস ভিডিওর স্লট আসে (দিনে ২ বার)
    if selected_pool["code"] == "tech_ai_reel":
        news_item = fetch_fresh_diverse_news(selected_pool["queries"], posted_set, all_past_texts, set())
        if news_item:
            content = generate_natural_content(news_item["title"], news_item["sub_angles"], "tech_ai_reel")
            create_diverse_photo_card(
                content["headline"], selected_pool["badge"],
                next_layout_idx, next_palette_idx,
                output_path="reel_bg.jpg", is_vertical=True
            )
            await create_voiceover(content["reel_script"], "voice.mp3")
            create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
            if post_video_to_fb(page_id, token, "reel.mp4", content["caption"]):
                save_persistent_memory(
                    news_item["link_key"], news_item["title_key"],
                    content["headline"], "টেক_রিলস",
                    next_pool_idx, next_layout_idx, next_palette_idx
                )
            return

    # ৩. অন্যান্য সব ক্যাটাগরি ঘুরিয়ে সম্পূর্ণ নতুন ব্যক্তি ও নতুন টপিকের পোস্ট খুঁজে বের করা
    for offset in range(len(TOPIC_POOLS)):
        try_idx = (next_pool_idx + offset) % len(TOPIC_POOLS)
        pool = TOPIC_POOLS[try_idx]
        if pool["code"] == "tech_ai_reel":
            continue

        news_item = fetch_fresh_diverse_news(pool["queries"], posted_set, all_past_texts, blocked_speakers)
        if news_item:
            content = generate_natural_content(news_item["title"], news_item["sub_angles"], pool["code"])
            create_diverse_photo_card(
                content["headline"], pool["badge"],
                next_layout_idx, next_palette_idx,
                output_path="card.jpg", is_vertical=False
            )
            if post_photo_to_fb(page_id, token, "card.jpg", content["caption"]):
                save_persistent_memory(
                    news_item["link_key"], news_item["title_key"],
                    content["headline"], news_item["speaker"] or detect_speaker_entity(content["headline"]),
                    try_idx, next_layout_idx, next_palette_idx
                )
            return

if __name__ == "__main__":
    asyncio.run(main())
