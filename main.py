import os
import re
import json
import glob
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

# বাংলাদেশে বিভিন্ন লোকেশনে ২১ বছরের তরুণীর ন্যাচারাল কাজের দৃশ্য তৈরির এআই প্রম্পট
BD_WOMAN_SCENE_PROMPTS = [
    "Photorealistic vertical shot of a graceful 21 year old Bangladeshi woman in modest traditional salwar kameez walking naturally along a green tree-lined lakeside path in Dhaka during golden hour, soft natural smile, cinematic depth of field, 85mm DSLR photography, ultra realistic",
    "Photorealistic vertical shot of a beautiful 21 year old Bangladeshi woman sitting by a rain-soaked window in a cozy Dhaka cafe holding a clay cup of tea, thoughtful peaceful expression, warm indoor lighting, natural skin texture, 8k DSLR",
    "Photorealistic vertical shot of a 21 year old Bangladeshi woman in a pastel cotton saree standing on a serene riverbank in rural Bangladesh at sunset, gentle breeze moving her dupatta, natural candid posture, cinematic lighting, 85mm lens",
    "Photorealistic vertical shot of a young 21 year old Bangladeshi woman walking through a lush green tea garden in Sylhet Bangladesh in morning mist, wearing modest elegant kurti, calm inspiring look, ultra realistic photography",
    "Photorealistic vertical shot of a 21 year old Bangladeshi woman sitting on a rooftop garden in Dhaka at dusk with warm fairy lights in background, writing in a notebook, natural serene expression, DSLR portrait",
    "Photorealistic vertical shot of a 21 year old Bangladeshi woman walking down a quiet university campus corridor in Bangladesh holding books, soft morning sunlight filtering through trees, natural candid motion, 8k photorealistic"
]

# পারিবারিক ইস্যু, সফলতা ও আত্মউন্নয়ন নিয়ে মানুষের স্বাভাবিক টোনের উক্তি ও ভয়েস স্ক্রিপ্ট ভাণ্ডার
LIFE_QUOTES_BANK = [
    {
        "id": "life_1",
        "topic": "পারিবারিক বাস্তবতা",
        "quote": "পকেট ভর্তি টাকা থাকলে পুরো দুনিয়া চেনে, আর পকেট খালি হলে নিজের মানুষগুলোও অচেনা হয়ে যায়।",
        "voice_script": "আসসালামু আলাইকুম। জীবনের খুব কঠিন কিন্তু সত্যি একটি বাস্তবতা হলো, আপনার পকেট যখন ভর্তি থাকবে তখন চারপাশে আপন মানুষের অভাব হবে না। কিন্তু খারাপ সময়ে যখন সত্যিকারের পাশে থাকার মানুষ খুঁজবেন, তখন দেখবেন সবচেয়ে কাছের মানুষগুলোও কেমন যেন অচেনা হয়ে গেছে। তাই অন্যের ওপর ভরসা না করে নিজের পায়ে দাঁড়াতে শিখুন। আপনার পরিশ্রম আর যোগ্যতাই আপনার সবচেয়ে বড় আপনজন।",
        "caption": "সময় খারাপ গেলে মানুষ চেনা সহজ হয়ে যায়। পারিবারিক কিংবা সামাজিক জীবনে নিজের অবস্থান শক্ত না হলে কেউ মূল্যায়ন করে না। তাই অভিমান না করে নীরবে নিজের লক্ষ্যের দিকে এগিয়ে যান।"
    },
    {
        "id": "life_2",
        "topic": "পারিবারিক দায়িত্ব ও মধ্যবিত্ত",
        "quote": "পরিবারের বড় সন্তান হওয়া মানে নিজের হাজারো শখ হাসিমুখে মাটিচাপা দিয়ে সবার মুখে হাসি ফোটানো।",
        "voice_script": "আসসালামু আলাইকুম। মধ্যবিত্ত পরিবারের দায়িত্বশীল মানুষগুলোর গল্পটা সবসময় অদেখাই থেকে যায়। নিজের শখ, নিজের ক্লান্তি কিংবা নিজের না পাওয়াগুলোকে বুকের ভেতর লুকিয়ে রেখে এরা সারাদিন লড়ে যায় শুধু মা-বাবা আর পরিবারের মুখে একটু হাসি ফোটানোর জন্য। দিনশেষে কেউ খোঁজ না নিলেও, পরিবারের মানুষগুলোর ভালো থাকাই এদের সবচেয়ে বড় প্রশান্তি।",
        "caption": "পরিবারের দায়িত্ব কাঁধে তুলে নেওয়া মানুষগুলো কখনো নিজের কষ্টের কথা কাউকে বলে না। পৃথিবীর সকল দায়িত্বশীল মানুষের ত্যাগ ও পরিশ্রম সার্থক হোক।"
    },
    {
        "id": "life_3",
        "topic": "আত্মসম্মান ও ব্যক্তিত্ব",
        "quote": "যেখানে আপনার উপস্থিতির কোনো মূল্য নেই, সেখানে জোর করে থেকে নিজের আত্মসম্মান নষ্ট করবেন না।",
        "voice_script": "আসসালামু আলাইকুম। একটা কথা সবসময় মনে রাখবেন, কোনো সম্পর্ক বা কোনো জায়গায় যদি আপনার কথার কিংবা আপনার উপস্থিতির কোনো মূল্য না থাকে, তবে সেখান থেকে নীরবে সরে আসাই বুদ্ধিমানের কাজ। জোর করে হয়তো কোনো মানুষের কাছে থাকা যায়, কিন্তু কখনোই সম্মান বা ভালোবাসা পাওয়া যায় না। নিজের আত্মসম্মান সবসময় সবার ওপরে রাখুন।",
        "caption": "জীবনে সুখী হতে চাইলে কোথায় থামতে হবে আর কোথা থেকে নীরবে সরে আসতে হবে তা জানা খুব জরুরি। আত্মসম্মান বিসর্জন দিয়ে কখনো ভালো থাকা যায় না।"
    },
    {
        "id": "life_4",
        "topic": "সফলতা ও ধৈর্য",
        "quote": "মানুষ আপনার সংগ্রামের দিনগুলো দেখবে না, তারা শুধু আপনার সফলতার হিসাব নেবে।",
        "voice_script": "আসসালামু আলাইকুম। আজ আপনি কত রাত না ঘুমিয়ে পরিশ্রম করছেন, কতবার হেরে গিয়ে আবার নতুন করে শুরু করছেন, তা কিন্তু কেউ মনে রাখবে না। পৃথিবী শুধু আপনার শেষ ফলাফলটাই দেখবে। তাই মানুষ কী বলল সেদিকে কান না দিয়ে নিজের কাজের ওপর বিশ্বাস রাখুন। ধৈর্য ধরে লেগে থাকলে সফলতা একদিন আপনার কাছে ধরা দেবেই।",
        "caption": "নীরবে পরিশ্রম করে যান। আজ যারা আপনার সামর্থ্য নিয়ে কথা শোনাচ্ছে, কাল আপনার সফলতাই তাদের সব কথার জবাব দেবে।"
    },
    {
        "id": "life_5",
        "topic": "পারিবারিক শান্তি ও ক্ষমা",
        "quote": "রক্তের সম্পর্কগুলো কখনো ইগো বা জেদের কাছে হেরে যেতে দেবেন না, কারণ দিনশেষে পরিবারই আমাদের শেষ আশ্রয়।",
        "voice_script": "আসসালামু আলাইকুম। সামান্য অভিমান বা জেদের বশে আমরা অনেক সময় নিজের পরিবারের মানুষগুলোর সাথেই কথা বলা বন্ধ করে দিই। অথচ জীবনের যেকোনো ঝড়ঝাপটায় বাইরের সবাই যখন মুখ ফিরিয়ে নেয়, তখন এই পরিবারের মানুষগুলোই সবার আগে বুক পেতে দেয়। তাই ছোটখাটো ভুলগুলো ক্ষমা করে পারিবারিক বন্ধনগুলো যত্নে রাখুন।",
        "caption": "ইগো বা রাগের চেয়ে সম্পর্কের মূল্য অনেক বেশি। পরিবারের মানুষগুলোর সাথে দূরত্ব না বাড়িয়ে ভালোবাসা ও শ্রদ্ধার জায়গাটা অটুট রাখুন।"
    },
    {
        "id": "life_6",
        "topic": "আত্মউন্নয়ন ও মানসিক শান্তি",
        "quote": "সব কথার জবাব দিতে নেই, কিছু মানুষের ভুল ভাঙানোর চেয়ে নীরব থেকে মানসিক শান্তি বাঁচানো অনেক ভালো।",
        "voice_script": "আসসালামু আলাইকুম। বয়স ও অভিজ্ঞতা বাড়ার সাথে সাথে আপনি বুঝতে পারবেন, পৃথিবীর সব তর্কে জেতার প্রয়োজন নেই। যারা আপনাকে ভুল বোঝার জন্য আগে থেকেই মনস্থির করে রেখেছে, তাদের হাজারটা যুক্তি দিয়েও আপনি বোঝাতে পারবেন না। তার চেয়ে মৃদু হেসে নীরব থাকুন এবং নিজের মানসিক শান্তিকে সবার আগে গুরুত্ব দিন।",
        "caption": "নীরবতা সবসময় দুর্বলতা নয়, অনেক সময় এটি সবচেয়ে বড় পরিণতবোধের পরিচয়। নিজের মানসিক শান্তি নষ্ট করে অযথা তর্কে জড়াবেন না।"
    },
    {
        "id": "life_7",
        "topic": "মা-বাবার দোয়া ও সফলতা",
        "quote": "পৃথিবীতে সবকিছু আবার নতুন করে পাওয়া গেলেও মা-বাবার ছায়া একবার হারালে আর কখনো ফিরে পাওয়া যায় না।",
        "voice_script": "আসসালামু আলাইকুম। আমরা ব্যস্ততার অজুহাতে প্রায়ই ভুলে যাই যে আমাদের সফলতার পেছনে সবচেয়ে বড় অবদান আমাদের মা-বাবার। আমরা যতই বড় হই না কেন, আমাদের বয়স বাড়ার সাথে সাথে তাঁদের বয়সও কিন্তু ফুরিয়ে আসছে। তাই শত ব্যস্ততার মাঝেও মা-বাবাকে সময় দিন, তাঁদের খোঁজ নিন। মা-বাবার মুখের হাসি আর দোয়াই জীবনের সবচেয়ে বড় সম্পদ।",
        "caption": "জীবনের প্রতিটি সফলতার পেছনে থাকে মা-বাবার নীরব ত্যাগ ও জায়নামাজের দোয়া। আল্লাহ আমাদের সবার মা-বাবাকে সুস্থ ও নেক হায়াত দান করুন।"
    },
    {
        "id": "life_8",
        "topic": "নিজের পরিবর্তন ও লক্ষ্য",
        "quote": "অন্যের সাথে নিজের তুলনা করা বন্ধ করুন, আপনার প্রতিযোগিতা হোক গতকালের আপনার সাথে।",
        "voice_script": "আসসালামু আলাইকুম। সোশ্যাল মিডিয়ায় অন্যের সাজানো জীবন দেখে নিজের জীবনকে কখনো ছোট মনে করবেন না। প্রতিটি মানুষের জীবনযাত্রা ও সময়ের ঘড়ি আলাদা। অন্যের সাথে পাল্লা না দিয়ে প্রতিদিন নিজেকে গতকালের চেয়ে একটু হলেও উন্নত করার চেষ্টা করুন। দেখবেন খুব অল্প সময়েই আপনার জীবনে বড় পরিবর্তন চলে এসেছে।",
        "caption": "প্রতিদিন একটু একটু করে নিজেকে গড়ে তুলুন। অন্যের সাথে তুলনা কেবল হতাশা বাড়ায়, আর নিজের ওপর মনোযোগ দিলে আসে সফলতা।"
    }
]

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

COLOR_PALETTES = [
    {"name": "crimson", "bg1": (75, 6, 18), "bg2": (28, 2, 8), "box": (98, 10, 26), "hl": (255, 224, 51), "text": (255, 255, 255), "accent": (255, 195, 0), "badge_text": (20, 5, 5)},
    {"name": "navy_orange", "bg1": (10, 20, 48), "bg2": (4, 8, 22), "box": (18, 34, 72), "hl": (255, 183, 3), "text": (255, 255, 255), "accent": (251, 133, 0), "badge_text": (255, 255, 255)},
    {"name": "purple_gold", "bg1": (42, 8, 78), "bg2": (16, 2, 34), "box": (60, 14, 108), "hl": (253, 240, 105), "text": (255, 255, 255), "accent": (0, 245, 212), "badge_text": (10, 10, 20)},
    {"name": "charcoal", "bg1": (24, 26, 32), "bg2": (10, 11, 14), "box": (38, 41, 50), "hl": (250, 204, 21), "text": (255, 255, 255), "accent": (163, 230, 53), "badge_text": (10, 12, 15)},
    {"name": "bronze", "bg1": (58, 26, 6), "bg2": (24, 10, 2), "box": (82, 38, 10), "hl": (254, 215, 102), "text": (255, 255, 255), "accent": (245, 158, 11), "badge_text": (15, 8, 2)},
    {"name": "ocean_coral", "bg1": (6, 38, 62), "bg2": (2, 16, 28), "box": (12, 56, 88), "hl": (76, 201, 240), "text": (255, 255, 255), "accent": (255, 77, 109), "badge_text": (255, 255, 255)},
    {"name": "burgundy", "bg1": (64, 8, 36), "bg2": (26, 2, 14), "box": (88, 14, 50), "hl": (255, 209, 102), "text": (255, 255, 255), "accent": (6, 214, 160), "badge_text": (10, 15, 12)},
    {"name": "indigo", "bg1": (22, 18, 68), "bg2": (8, 6, 30), "box": (34, 28, 96), "hl": (255, 230, 109), "text": (255, 255, 255), "accent": (247, 37, 133), "badge_text": (255, 255, 255)}
]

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

TOPIC_POOLS = [
    {
        "code": "woman_life_reel",
        "badge": "জীবনবোধ ও আত্মউন্নয়ন",
        "queries": []
    },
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
        "code": "woman_life_reel",
        "badge": "পারিবারিক শিক্ষা ও সফলতা",
        "queries": []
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
    posted_set = set()
    past_headlines = []
    recent_speakers = []
    state = {"pool_idx": -1, "layout_idx": -1, "palette_idx": -1, "scene_idx": -1}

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

def save_persistent_memory(link_key, title_key, headline_text, speaker_name, pool_idx, layout_idx, palette_idx, scene_idx=0):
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
        f.write(f"state:scene_idx={scene_idx}\n")

def clean_news_title(raw_title):
    return re.sub(r'\s*[-|]\s*[^-|]+$', '', raw_title or "").strip()

def split_quote_and_speaker(headline):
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

    if not speaker:
        detected = detect_speaker_entity(text)
        if detected:
            speaker = detected

    quote = quote.strip("‘’'\"“” ")
    return quote, speaker

def wrap_text_by_pixel_width(draw, text, font, max_pixel_width):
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
    draw.text((text_start_x, footer_y + 50), "পারিবারিক জীবনবোধ • সমসাময়িক বিশ্লেষণ • আত্মউন্নয়ন", font=sub_font, fill=palette["hl"])

def generate_ai_woman_scene_with_quote(quote_text, topic_badge, scene_idx, output_path="woman_reel_bg.jpg"):
    """বাংলাদেশের লোকেশনে ২১ বছরের তরুণীর ন্যাচারাল এআই ছবি তৈরি এবং তার নিচে সিনেমাটিক সাবটাইটেল কার্ড বসানো"""
    prompt = BD_WOMAN_SCENE_PROMPTS[scene_idx % len(BD_WOMAN_SCENE_PROMPTS)]
    seed = random.randint(1000, 999999)
    encoded_prompt = urllib.parse.quote(prompt)
    img_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1080&height=1920&seed={seed}&nologo=true&model=flux"

    base_img = None
    try:
        r = requests.get(img_url, timeout=45)
        if r.status_code == 200 and len(r.content) > 30000:
            with open("temp_woman.jpg", "wb") as f:
                f.write(r.content)
            base_img = Image.open("temp_woman.jpg").convert("RGB").resize((1080, 1920))
    except Exception as e:
        print("এআই ছবি ডাউনলোডে সমস্যা, ব্যাকআপ গ্র্যাডিয়েন্ট ব্যবহার হচ্ছে:", e)

    if base_img is None:
        base_img = Image.new("RGB", (1080, 1920), (16, 24, 40))

    # নিচের অংশে ডার্ক সিনেমাটিক শেড (যাতে তরুণীর মুখ ও দৃশ্য উপরে স্পষ্ট থাকে এবং নিচে বাংলা উক্তি ঝকঝকে দেখায়)
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    for y in range(1050, 1920):
        alpha = int(min(235, ((y - 1050) / 870.0) * 245))
        ov_draw.line([(0, y), (1080, y)], fill=(8, 12, 22, alpha))

    # উক্তির বক্স
    ov_draw.rounded_rectangle([55, 1180, 1025, 1740], radius=26, fill=(12, 18, 32, 200), outline=(255, 215, 0, 230), width=3)
    combined = Image.alpha_composite(base_img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(combined)

    # টপিক ব্যাজ
    b_font = load_font(28)
    b_box = draw.textbbox((0, 0), topic_badge, font=b_font)
    bw = (b_box[2] - b_box[0]) + 70
    draw.rounded_rectangle([540 - bw // 2, 1152, 540 + bw // 2, 1208], radius=28, fill=(255, 215, 0))
    draw.text(((1080 - (b_box[2] - b_box[0])) / 2, 1161), topic_badge, font=b_font, fill=(10, 12, 18))

    # উক্তিটি সুন্দর ও চওড়া করে বসানো
    q_font = load_font(52)
    lines = wrap_text_by_pixel_width(draw, f"“{quote_text}”", q_font, 880)
    line_h = 76
    total_h = len(lines) * line_h
    y_text = 1460 - (total_h // 2)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=q_font)
        lw = bbox[2] - bbox[0]
        x_text = (1080 - lw) / 2
        draw.text((x_text + 3, y_text + 3), line, font=q_font, fill=(0, 0, 0))
        col = (255, 230, 80) if i % 2 == 0 else (255, 255, 255)
        draw.text((x_text, y_text), line, font=q_font, fill=col)
        y_text += line_h

    draw_compact_footer(combined, draw, 1080, 1920, COLOR_PALETTES[0])
    combined.save(output_path, quality=95)

async def create_female_voiceover(script_text, audio_path="voice.mp3"):
    """২১ বছরের বাংলাদেশি তরুণীর মতো স্বাভাবিক কণ্ঠ + গুগল টিটিএস ব্যাকআপ"""
    clean_speech = script_text.replace("/", "")
    try:
        # bn-BD-NabanitaNeural হলো বাংলাদেশি তরুণীর ন্যাচারাল ভয়েস
        communicate = edge_tts.Communicate(clean_speech, "bn-BD-NabanitaNeural", rate="-2%", pitch="+2Hz")
        await communicate.save(audio_path)
        if os.path.exists(audio_path) and os.path.getsize(audio_path) > 5000:
            return
    except Exception as e:
        print("নবানিতা ভয়েসে সমস্যা, গুগল ভয়েস ব্যবহার করা হচ্ছে:", e)

    # Google TTS Fallback
    tr_url = "https://translate.google.com/translate_tts"
    params = {"ie": "UTF-8", "tl": "bn", "client": "tw-ob", "q": clean_speech[:200]}
    r = requests.get(tr_url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
    with open(audio_path, "wb") as f:
        f.write(r.content)

def create_natural_woman_reel_video(image_path="woman_reel_bg.jpg", audio_path="voice.mp3", output_video="reel.mp4"):
    """যদি clips/ ফোল্ডারে আসল হাঁটাচলার ভিডিও থাকে তবে সেটি নিবে, নতুবা এআই ছবিতে ন্যাচারাল ক্যামেরা মোশন দিবে"""
    clip_files = glob.glob("clips/*.mp4")
    if clip_files:
        chosen_clip = random.choice(clip_files)
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", chosen_clip,
            "-i", audio_path,
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p", "-shortest", output_video
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", image_path,
            "-i", audio_path,
            "-vf", "scale=1080:1920,zoompan=z='min(zoom+0.0004,1.12)':d=1250:x='iw/2-(iw/zoom/2)':y='ih/3-(ih/zoom/3)':s=1080x1920",
            "-c:v", "libx264", "-tune", "stillimage", "-c:a", "aac",
            "-b:a", "192k", "-pix_fmt", "yuv420p", "-shortest", output_video
        ]
    subprocess.run(cmd, check=True)

def create_diverse_photo_card(headline, badge_text, layout_idx, palette_idx, output_path="card.jpg"):
    palette = COLOR_PALETTES[palette_idx % len(COLOR_PALETTES)]
    layout = layout_idx % 6

    quote_raw, speaker_raw = split_quote_and_speaker(headline)
    safe_quote = apply_fb_safe_filter(quote_raw)
    safe_speaker = apply_fb_safe_filter(speaker_raw)
    safe_badge = apply_fb_safe_filter(badge_text)

    width, height = 1080, 1080
    img = Image.new("RGB", (width, height), palette["bg1"])
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / float(height)
        r = int(palette["bg1"][0] * (1 - ratio) + palette["bg2"][0] * ratio)
        g = int(palette["bg1"][1] * (1 - ratio) + palette["bg2"][1] * ratio)
        b = int(palette["bg1"][2] * (1 - ratio) + palette["bg2"][2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    top_offset = 55
    bottom_limit = height - 135

    if layout == 0:
        draw.rectangle([0, top_offset, width, top_offset + 76], fill=palette["accent"])
        b_font = load_font(34)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, top_offset + 14), safe_badge, font=b_font, fill=palette["badge_text"])
        card_top = top_offset + 115
        draw.rounded_rectangle([60, card_top, width - 60, bottom_limit], radius=20, fill=palette["box"])
        draw.rectangle([60, card_top + 25, 78, bottom_limit - 25], fill=palette["hl"])
    elif layout == 1:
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
        draw.ellipse([-120, top_offset - 120, 280, top_offset + 280], outline=palette["accent"], width=3)
        card_top = top_offset + 65
        draw.rounded_rectangle([68, card_top, width - 68, bottom_limit], radius=28, fill=palette["box"], outline=palette["accent"], width=3)
        b_font = load_font(28)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        bw = (b_box[2] - b_box[0]) + 80
        draw.rounded_rectangle([width // 2 - bw // 2, card_top + 30, width // 2 + bw // 2, card_top + 84], radius=27, fill=palette["bg2"], outline=palette["hl"], width=2)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top + 39), safe_badge, font=b_font, fill=palette["hl"])
    elif layout == 3:
        card_top = top_offset + 35
        draw.rounded_rectangle([55, card_top, width - 55, bottom_limit], radius=24, fill=palette["box"], outline=palette["hl"], width=2)
        draw.rounded_rectangle([55, card_top, width - 55, card_top + 88], radius=24, fill=palette["accent"])
        b_font = load_font(32)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top + 20), safe_badge, font=b_font, fill=palette["badge_text"])
        card_top += 95
    elif layout == 4:
        for i in range(-height, width, 110):
            draw.line([(i, 0), (i + height, height)], fill=palette["box"], width=2)
        card_top = top_offset + 50
        draw.rectangle([50, card_top, width - 50, bottom_limit], fill=palette["bg2"], outline=palette["accent"], width=3)
        b_font = load_font(30)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top + 28), f"★  {safe_badge}  ★", font=b_font, fill=palette["hl"])
        card_top += 95
    else:
        card_top = top_offset + 45
        draw.rounded_rectangle([60, card_top, width - 60, bottom_limit], radius=30, fill=palette["box"], outline=palette["accent"], width=3)
        b_font = load_font(28)
        b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
        bw = (b_box[2] - b_box[0]) + 70
        draw.rounded_rectangle([width // 2 - bw // 2, card_top - 24, width // 2 + bw // 2, card_top + 32], radius=28, fill=palette["hl"])
        draw.text(((width - (b_box[2] - b_box[0])) / 2, card_top - 15), safe_badge, font=b_font, fill=(10, 10, 15))
        card_top += 45

    char_count = len(safe_quote)
    font_size = 64 if char_count <= 55 else (56 if char_count <= 90 else 48)
    title_font = load_font(font_size)
    lines = wrap_text_by_pixel_width(draw, f"“{safe_quote}”", title_font, 860)

    line_height = font_size + 26
    speaker_extra_h = 85 if safe_speaker else 0
    total_block_h = (len(lines) * line_height) + speaker_extra_h
    y_text = ((card_top + bottom_limit) // 2 + 10) - (total_block_h // 2)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        line_w = bbox[2] - bbox[0]
        x_text = 115 if layout in (0, 1) else (width - line_w) / 2
        draw.text((x_text + 3, y_text + 4), line, font=title_font, fill=(0, 0, 0))
        col = palette["hl"] if i % 2 == 0 else palette["text"]
        draw.text((x_text, y_text), line, font=title_font, fill=col)
        y_text += line_height

    if safe_speaker:
        sp_font = load_font(34)
        sp_label = f"- {safe_speaker}"
        s_box = draw.textbbox((0, 0), sp_label, font=sp_font)
        sp_w = (s_box[2] - s_box[0]) + 56
        sp_y = y_text + 18
        sp_x = 115 if layout in (0, 1) else (width - sp_w) // 2
        draw.rounded_rectangle([sp_x, sp_y, sp_x + sp_w, sp_y + 56], radius=14, fill=palette["accent"])
        draw.text((sp_x + 28, sp_y + 8), sp_label, font=sp_font, fill=palette["badge_text"])

    draw_compact_footer(img, draw, width, height, palette)
    img.save(output_path, quality=95)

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
                if is_duplicate_topic(clean_t, all_past_texts):
                    continue

                sp = detect_speaker_entity(clean_t)
                if sp and sp in blocked_speakers:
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
        except Exception:
            pass

    if not candidates:
        return None
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[0]

def generate_natural_news_content(title, sub_angles):
    extra_info = next((s for s in sub_angles if not is_duplicate_topic(s, [title]) and len(s) > 20), "")
    quote_part, sp_part = split_quote_and_speaker(title)
    if sp_part and extra_info:
        cap = f"{extra_info}। এই প্রসঙ্গে নিজের অবস্থান স্পষ্ট করতে গিয়ে {sp_part} এই মন্তব্য করেছেন, যা নিয়ে ইতিমধ্যে সচেতন মহলে বেশ আলোচনা তৈরি হয়েছে।\n\nএ বিষয়ে আপনার মতামত কী? কমেন্টে জানান।"
    elif sp_part:
        cap = f"চলমান পরিস্থিতির প্রেক্ষাপটে {sp_part}-এর এই সরাসরি বক্তব্যটি সামনে আসার পর থেকেই সামাজিক যোগাযোগমাধ্যমে বিষয়টি নিয়ে নানা বিশ্লেষণ চলছে।\n\nআপনার অভিমত কমেন্টে শেয়ার করতে পারেন।"
    elif extra_info:
        cap = f"{extra_info}। সাম্প্রতিক এই ঘটনাপ্রবাহ কোন দিকে মোড় নেয়, এখন সেদিকেই দৃষ্টি রাখছেন বিশ্লেষকরা।"
    else:
        cap = "আজকের অন্যতম আলোচিত এই বিষয়টি ঘিরে দেশজুড়ে তৈরি হয়েছে ব্যাপক কৌতূহল। সমসাময়িক প্রতিটি গুরুত্বপূর্ণ খবরের বিশ্লেষণ পেতে সাথেই থাকুন।"
    return {"headline": title, "caption": cap}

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

    live_speakers = [detect_speaker_entity(t) for t in live_fb_texts[:4] if detect_speaker_entity(t)]
    blocked_speakers = set(recent_speakers[-3:] + live_speakers[:3])

    next_pool_idx = (state["pool_idx"] + 1) % len(TOPIC_POOLS)
    next_layout_idx = (state["layout_idx"] + 1) % 6
    next_palette_idx = (state["palette_idx"] + 1) % len(COLOR_PALETTES)
    next_scene_idx = (state.get("scene_idx", -1) + 1) % len(BD_WOMAN_SCENE_PROMPTS)

    selected_pool = TOPIC_POOLS[next_pool_idx]

    # ১. পারিবারিক ইস্যু, সফলতা ও আত্মউন্নয়ন নিয়ে ২১ বছরের বাংলাদেশি নারীর রিলস ভিডিও
    if selected_pool["code"] == "woman_life_reel":
        chosen_quote = None
        for item in LIFE_QUOTES_BANK:
            if item["id"] not in posted_set and not is_duplicate_topic(item["quote"], all_past_texts):
                chosen_quote = item
                break
        if not chosen_quote:
            chosen_quote = random.choice(LIFE_QUOTES_BANK)

        generate_ai_woman_scene_with_quote(
            chosen_quote["quote"], chosen_quote["topic"],
            next_scene_idx, output_path="woman_reel_bg.jpg"
        )
        await create_female_voiceover(chosen_quote["voice_script"], "voice.mp3")
        create_natural_woman_reel_video("woman_reel_bg.jpg", "voice.mp3", "reel.mp4")

        if post_video_to_fb(page_id, token, "reel.mp4", chosen_quote["caption"]):
            save_persistent_memory(
                chosen_quote["id"], "", chosen_quote["quote"],
                "জীবনবোধ_রিলস", next_pool_idx, next_layout_idx, next_palette_idx, next_scene_idx
            )
        return

    # ২. শহী/দ শরীফ ওসমান হাদীর বাণী
    if selected_pool["code"] == "osman_hadi" and "ওসমান হাদী" not in blocked_speakers:
        for item in OSMAN_HADI_BANK:
            if item["id"] not in posted_set and not is_duplicate_topic(item["quote"], all_past_texts):
                full_hl = f"{item['quote']}: {item['speaker']}"
                create_diverse_photo_card(full_hl, selected_pool["badge"], next_layout_idx, next_palette_idx, "card.jpg")
                if post_photo_to_fb(page_id, token, "card.jpg", item["caption"]):
                    save_persistent_memory(item["id"], "", full_hl, "ওসমান হাদী", next_pool_idx, next_layout_idx, next_palette_idx, next_scene_idx)
                return

    # ৩. জাতীয় ও আন্তর্জাতিক রাজনীতির ফটোকার্ড
    for offset in range(len(TOPIC_POOLS)):
        try_idx = (next_pool_idx + offset) % len(TOPIC_POOLS)
        pool = TOPIC_POOLS[try_idx]
        if pool["code"] == "woman_life_reel":
            continue

        news_item = fetch_fresh_diverse_news(pool["queries"], posted_set, all_past_texts, blocked_speakers)
        if news_item:
            content = generate_natural_news_content(news_item["title"], news_item["sub_angles"])
            create_diverse_photo_card(content["headline"], pool["badge"], next_layout_idx, next_palette_idx, "card.jpg")
            if post_photo_to_fb(page_id, token, "card.jpg", content["caption"]):
                save_persistent_memory(
                    news_item["link_key"], news_item["title_key"],
                    content["headline"], news_item["speaker"] or detect_speaker_entity(content["headline"]),
                    try_idx, next_layout_idx, next_palette_idx, next_scene_idx
                )
            return

if __name__ == "__main__":
    asyncio.run(main())
