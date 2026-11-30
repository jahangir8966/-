import os
import re
import glob
import shutil
import base64
import random
import hashlib
import asyncio
import subprocess
import urllib.parse
import multiprocessing
from datetime import datetime, timezone, timedelta
import feedparser
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont

# GitHub Secrets থেকে কী লোড করা (কখনোই সরাসরি কোডে কোনো কী বসাবেন না)
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "").strip()
FB_ACCESS_TOKEN = os.environ.get("FB_ACCESS_TOKEN", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()

POSTED_FILE = "posted.txt"
FONT_FILE = "HindSiliguri-Bold.ttf"

# ফেইসবুক অ্যালগরিদম সেফটি ফিল্টার (সংবেদনশীল শব্দে '/' বসানো)
FB_SENSITIVE_WORDS = {
    "যুদ্ধ": "যু/দ্ধ", "যুদ্ধে": "যু/দ্ধে", "যুদ্ধের": "যু/দ্ধের",
    "ইসরায়েল": "ই/সরায়েল", "ইসরাইল": "ই/সরাইল", "ইসরায়েল": "ই/সরায়েল",
    "হামলা": "হা/মলা", "হামলায়": "হা/মলায়", "শহীদ": "শহী/দ", "শহিদ": "শহি/দ",
    "হত্যা": "হ/ত্যা", "হত্যাকাণ্ড": "হ/ত্যাকাণ্ড", "গণহত্যা": "গণহ/ত্যা",
    "গুলি": "গু/লি", "গুলিবিদ্ধ": "গু/লিবিদ্ধ", "বোমা": "বো/মা",
    "ক্ষেপণাস্ত্র": "ক্ষেপণা/স্ত্র", "মিসাইল": "মিসা/ইল", "সন্ত্রাসী": "স/ন্ত্রাসী",
    "ফিলিস্তিন": "ফি/লিস্তিন", "গাজা": "গা/জা", "হিজবুল্লাহ": "হি/জবুল্লাহ",
    "হুতি": "হু/তি", "ইরান": "ই/রান", "ইরানের": "ই/রানের", "ইরানকে": "ই/রানকে",
    "মৃত্যু": "মৃ/ত্যু", "খুন": "খু/ন", "অগ্নিসন্ত্রাস": "অগ্নিস/ন্ত্রাস"
}

def apply_fb_safe_filter(text):
    if not text:
        return ""
    for word, safe_word in sorted(FB_SENSITIVE_WORDS.items(), key=lambda x: len(x[0]), reverse=True):
        text = re.sub(word, safe_word, text)
    return text

NEGATIVE_BLOCKLIST = [
    "ঘি ঢালছে", "জামায়াতের ষড়যন্ত্র", "জামায়াতের ষড়যন্ত্র", "এনসিপির চাঁদাবাজি",
    "জামায়াতকে বয়কট", "জামায়াতের ভণ্ডামি", "এনসিপির ভণ্ডামি", "মৌলবাদী জামায়াত"
]

def is_stance_acceptable(text):
    clean = (text or "").replace("/", "")
    return not any(bad in clean for bad in NEGATIVE_BLOCKLIST)

def call_gemini_auto(prompt):
    """পাবলিক রিপোতে নিরাপদ রাখতে URL-এর বদলে x-goog-api-key হেডার ব্যবহার করা হয়েছে"""
    if not GEMINI_API_KEY:
        return ""
    headers = {"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"}
    try:
        r_list = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers=headers, timeout=15)
        active_models = []
        if r_list.status_code == 200:
            for m in r_list.json().get("models", []):
                name = m.get("name", "")
                methods = m.get("supportedGenerationMethods", [])
                if "generateContent" in methods and "gemini" in name.lower():
                    if not any(skip in name.lower() for skip in ("tts", "image", "vision", "embedding", "aqa")):
                        active_models.append(name)

        if not active_models:
            active_models = ["models/gemini-2.0-flash", "models/gemini-1.5-flash-latest", "models/gemini-pro-latest"]
        else:
            active_models.sort(key=lambda x: (0 if "flash" in x.lower() else 1))

        for model_path in active_models[:4]:
            url = f"https://generativelanguage.googleapis.com/v1beta/{model_path}:generateContent"
            r = requests.post(url, headers=headers, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
            if r.status_code == 200:
                candidates = r.json().get("candidates", [])
                if candidates:
                    return candidates[0]["content"]["parts"][0]["text"]
    except Exception:
        pass
    return ""

def call_free_ai_fallback(prompt):
    for model_name in ["openai", "mistral", "llama"]:
        try:
            r = requests.post(
                "https://text.pollinations.ai/openai",
                json={
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": "You are an authentic Bangladeshi journalist and writer. Write natural, engaging Bengali without em-dashes."},
                        {"role": "user", "content": prompt}
                    ]
                },
                timeout=30
            )
            if r.status_code == 200:
                res_json = r.json()
                if "choices" in res_json and res_json["choices"]:
                    return res_json["choices"][0]["message"]["content"]
        except Exception:
            pass
    try:
        r = requests.post("https://text.pollinations.ai/", json={"messages": [{"role": "user", "content": prompt}]}, timeout=25)
        if r.status_code == 200 and len(r.text) > 40:
            return r.text
    except Exception:
        pass
    return ""

BD_SINGLE_AVATAR_PROMPTS = [
    "Photorealistic medium close-up portrait from chest up of a graceful 21 year old Bangladeshi Muslim woman in modest salwar kameez and hijab looking directly at camera, Dhaka park background, 85mm DSLR",
    "Photorealistic medium close-up portrait of a 21 year old Bangladeshi Muslim woman in pastel kurti and hijab sitting in a cafe looking directly at camera, warm lighting, 8k DSLR",
    "Photorealistic medium close-up portrait of a 21 year old Bangladeshi Muslim woman in modest outfit standing by a river looking directly at camera, sunset light, DSLR"
]

LIFE_QUOTES_BANK = [
    {
        "id": "life_v1",
        "topic": "পারিবারিক বাস্তবতা",
        "quote": "পকেট ভর্তি টাকা থাকলে পুরো দুনিয়া চেনে, আর পকেট খালি হলে নিজের মানুষগুলোও অচেনা হয়ে যায়।",
        "voice_script": "আসসালামু আলাইকুম। জীবনের কঠিন একটি বাস্তবতা হলো, আপনার সুসময়ে চারপাশে মানুষের অভাব হবে না। কিন্তু পকেট খালি থাকলে সবচেয়ে কাছের মানুষগুলোও দূরত্ব বজায় রাখে। তাই অন্যের ওপর ভরসা না করে নিজের পায়ে দাঁড়াতে শিখুন।",
        "caption": "বাস্তবতা বড়ই অদ্ভুত। সুসময়ে যারা ছায়ার মতো পাশে থাকে, একটু দুঃসময় এলেই তাদের খুঁজে পাওয়া কঠিন হয়ে পড়ে। তাই কারো ওপর অভিমান না করে নীরবে নিজের ক্যারিয়ার ও অবস্থান তৈরি করুন।"
    },
    {
        "id": "life_v2",
        "topic": "দায়িত্ব ও মধ্যবিত্ত জীবন",
        "quote": "পরিবারের দায়িত্ব কাঁধে তুলে নেওয়া মানুষগুলো নিজের হাজারো শখ হাসিমুখে মাটিচাপা দিয়ে দেয়।",
        "voice_script": "আসসালামু আলাইকুম। আমাদের চারপাশে এমন অনেক মানুষ আছে, যারা পরিবারের সবার মুখে হাসি ফোটাতে গিয়ে নিজের শখ আর স্বপ্নগুলোকে নীরবে বিসর্জন দেয়। মাস শেষে সবার আবদার পূরণ করার পর নিজের জন্য আর কিছুই বাকি থাকে না।",
        "caption": "নিজের শখ বিসর্জন দিয়ে যারা দিনরাত পরিবারের জন্য লড়ে যান, তারা কখনো নিজেদের ক্লান্তির গল্প কাউকে বলেন না। প্রতিটি পরিবারের এমন নীরব যোদ্ধাদের প্রতি রইল গভীর শ্রদ্ধা।"
    },
    {
        "id": "life_v3",
        "topic": "আত্মসম্মান ও ব্যক্তিত্ব",
        "quote": "যেখানে আপনার উপস্থিতির কোনো মূল্য নেই, সেখানে জোর করে থেকে নিজের আত্মসম্মান নষ্ট করবেন না।",
        "voice_script": "আসসালামু আলাইকুম। কোনো সম্পর্ক বা আড্ডায় যদি বুঝতে পারেন আপনার কথার কিংবা উপস্থিতির কোনো গুরুত্ব নেই, তবে সেখান থেকে নীরবে সরে আসাই বুদ্ধিমানের কাজ। জোর করে কারো সাথে থাকা যায়, কিন্তু সম্মান পাওয়া যায় না।",
        "caption": "জোর করে কখনো কারো প্রিয় হওয়া যায় না। জীবনে মানসিক প্রশান্তি ধরে রাখতে চাইলে কোথায় কথা বলতে হবে আর কোথা থেকে নীরবে সরে আসতে হবে, তা বুঝতে শেখাটা জরুরি।"
    },
    {
        "id": "life_v4",
        "topic": "সফলতা ও ধৈর্য",
        "quote": "মানুষ আপনার সংগ্রামের দিনগুলো মনে রাখবে না, তারা শুধু আপনার সফলতার ফলাফলটুকুই দেখবে।",
        "voice_script": "আসসালামু আলাইকুম। আজ আপনি কত রাত না ঘুমিয়ে পরিশ্রম করছেন, কতবার ব্যর্থ হয়ে আবার ঘুরে দাঁড়ানোর চেষ্টা করছেন, তার খবর কেউ রাখবে না। সমাজ শুধু আপনার শেষ সফলতাটুকুই বিচার করবে। তাই নিজের লক্ষ্যে অবিচল থাকুন।",
        "caption": "আজ যারা আপনার ব্যর্থতা দেখে বাঁকা হাসি হাসছে, আগামীকাল আপনার সফলতাই তাদের সব কথার জবাব দেবে। মানুষের কথায় মনোবল না হারিয়ে নিজের কাজে ডুবে থাকুন।"
    },
    {
        "id": "life_v5",
        "topic": "পারিবারিক বন্ধন",
        "quote": "রক্তের সম্পর্কগুলো কখনো ইগো বা জেদের কাছে হেরে যেতে দেবেন না, কারণ দিনশেষে পরিবারই আমাদের শেষ আশ্রয়।",
        "voice_script": "আসসালামু আলাইকুম। সামান্য অভিমান বা রাগের মাথায় আমরা অনেক সময় নিজের পরিবারের মানুষগুলোর সাথে কথা বলা বন্ধ করে দিই। অথচ জীবনের বড় কোনো বিপদে বাইরের সবাই সরে দাঁড়ালেও পরিবারই সবার আগে পাশে এসে দাঁড়ায়।",
        "caption": "জেদ আর অহংকার মানুষের সম্পর্কগুলোকে ভেতর থেকে নষ্ট করে দেয়। বাইরের হাজারটা চাকচিক্যের ভিড়েও দিনশেষে নিজের পরিবারই মানুষের সবচেয়ে নিরাপদ আশ্রয়স্থল।"
    },
    {
        "id": "life_v6",
        "topic": "মা-বাবার দোয়া",
        "quote": "পৃথিবীতে সবকিছু আবার নতুন করে অর্জন করা গেলেও মা-বাবার ছায়া একবার হারালে আর কখনো ফিরে পাওয়া যায় না।",
        "voice_script": "আসসালামু আলাইকুম। জীবিকার ব্যস্ততায় আমরা প্রায়ই ভুলে যাই যে আমাদের আজকের অবস্থানের পেছনে সবচেয়ে বড় অবদান আমাদের মা-বাবার। তাই শত ব্যস্ততার মাঝেও প্রতিদিন অন্তত কিছুক্ষণ মা-বাবার খোঁজ নিন, তাঁদের সেবা করুন।",
        "caption": "পৃথিবীর সবচেয়ে নিঃস্বার্থ ভালোবাসার নাম মা-বাবা। তাঁরা বেঁচে থাকতেই তাঁদের কদর করুন, কারণ মা-বাবার সন্তুষ্টি ও দোয়াই জীবনের সবচেয়ে বড় বরকত।"
    },
    {
        "id": "life_v7",
        "topic": "মানসিক প্রশান্তি",
        "quote": "সব তর্কে জিততে নেই, কিছু মানুষের ভুল ভাঙানোর চেয়ে নীরব থেকে নিজের মানসিক শান্তি বাঁচানো অনেক ভালো।",
        "voice_script": "আসসালামু আলাইকুম। বয়স বাড়ার সাথে সাথে আপনি বুঝতে পারবেন, পৃথিবীর সব তর্কে জেতার প্রয়োজন নেই। যারা আপনাকে ভুল বোঝার জন্য আগেই মনস্থির করে রেখেছে, তাদের যুক্তি দিয়ে বোঝানো যাবে না। তাই নিজের মানসিক শান্তিকে গুরুত্ব দিন।",
        "caption": "নীরবতা সবসময় দুর্বলতা নয়, অনেক সময় এটি সবচেয়ে বড় পরিণতবোধের পরিচয়। নিজের মানসিক শান্তি নষ্ট করে অযথা তর্কে জড়াবেন না।"
    },
    {
        "id": "life_v8",
        "topic": "আত্মউন্নয়ন ও লক্ষ্য",
        "quote": "অন্যের সাজানো জীবন দেখে হতাশ হবেন না, আপনার প্রতিযোগিতা হোক গতকালের আপনার সাথে।",
        "voice_script": "আসসালামু আলাইকুম। সোশ্যাল মিডিয়ায় অন্যের চাকচিক্যময় জীবন দেখে নিজের জীবনকে কখনো ছোট মনে করবেন না। অন্যের সাথে পাল্লা না দিয়ে প্রতিদিন নিজেকে গতকালের চেয়ে একটু হলেও উন্নত করার চেষ্টা করুন।",
        "caption": "প্রতিদিন একটু একটু করে নিজেকে গড়ে তুলুন। অন্যের সাথে তুলনা কেবল হতাশা বাড়ায়, আর নিজের ওপর মনোযোগ দিলে আসে কাঙ্ক্ষিত সফলতা।"
    }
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
    }
]

KNOWN_SPEAKERS = [
    "শফিকুর রহমান", "নাহিদ ইসলাম", "হাসনাত আব্দুল্লাহ", "হাসনাত", "সারজিস আলম", "সারজিস",
    "নাসীরুদ্দীন পাটওয়ারী", "পাটওয়ারী", "আসিফ নজরুল", "পিনাকী ভট্টাচার্য", "পিনাকী",
    "আহমাদুল্লাহ", "আজহারী", "তাসনিম জারা", "মাহফুজ আলম", "ফাহাম আব্দুস সালাম",
    "ওসমান হাদী", "ওসমান হাদি", "গোলাম পরওয়ার", "সৈয়দ আবদুল্লাহ মোহাম্মদ তাহের",
    "মামুনুল হক", "খামেনি", "ইরান", "হুতি", "ট্রাম্প", "ইউনূস", "রাশেদ খাঁন"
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
    "জানালেন", "দিলেন", "হলো", "এই", "সেই", "এক", "একটি", "মধ্যে", "ওপর", "পর",
    "বাংলাদেশ", "বাংলাদেশের", "সরকার", "নির্বাচন", "রাজনীতি", "নেতা", "বক্তব্য", "মন্তব্য",
    "ফেসবুক", "পোস্ট", "স্ট্যাটাস", "দেশের", "মানুষ", "জনগণ", "আজ", "কাল", "সময়", "কথা"
}

def normalize_bn_word(w):
    for sfx in ("গুলোর", "গুলো", "দের", "তে", "কে", "র", "ের", "য়", "য়"):
        if len(w) > len(sfx) + 2 and w.endswith(sfx):
            return w[:-len(sfx)]
    return w

def extract_significant_words(text):
    if not text:
        return set()
    short_text = " ".join(text.replace("/", "").split()[:15])
    words = re.findall(r'[\u0980-\u09FF]+', short_text)
    return {normalize_bn_word(w) for w in words if len(w) > 2 and w not in BN_STOPWORDS}

def is_duplicate_topic(new_text, existing_headlines):
    new_words = extract_significant_words(new_text)
    if len(new_words) < 2:
        return False
    for old_text in existing_headlines:
        old_words = extract_significant_words(old_text)
        if len(old_words) < 2:
            continue
        overlap = len(new_words & old_words)
        union = len(new_words | old_words)
        jaccard = overlap / float(union) if union else 0
        if overlap >= 5 or jaccard >= 0.50:
            return True
    return False

COLOR_PALETTES = [
    {"bg1": (75, 6, 18), "bg2": (28, 2, 8), "box": (98, 10, 26), "hl": (255, 224, 51), "text": (255, 255, 255), "accent": (255, 195, 0), "badge_text": (20, 5, 5)},
    {"bg1": (10, 20, 48), "bg2": (4, 8, 22), "box": (18, 34, 72), "hl": (255, 183, 3), "text": (255, 255, 255), "accent": (251, 133, 0), "badge_text": (255, 255, 255)},
    {"bg1": (42, 8, 78), "bg2": (16, 2, 34), "box": (60, 14, 108), "hl": (253, 240, 105), "text": (255, 255, 255), "accent": (0, 245, 212), "badge_text": (10, 10, 20)},
    {"bg1": (24, 26, 32), "bg2": (10, 11, 14), "box": (38, 41, 50), "hl": (250, 204, 21), "text": (255, 255, 255), "accent": (163, 230, 53), "badge_text": (10, 12, 15)},
    {"bg1": (58, 26, 6), "bg2": (24, 10, 2), "box": (82, 38, 10), "hl": (254, 215, 102), "text": (255, 255, 255), "accent": (245, 158, 11), "badge_text": (15, 8, 2)},
    {"bg1": (6, 38, 62), "bg2": (2, 16, 28), "box": (12, 56, 88), "hl": (76, 201, 240), "text": (255, 255, 255), "accent": (255, 77, 109), "badge_text": (255, 255, 255)},
    {"bg1": (64, 8, 36), "bg2": (26, 2, 14), "box": (88, 14, 50), "hl": (255, 209, 102), "text": (255, 255, 255), "accent": (6, 214, 160), "badge_text": (10, 15, 12)},
    {"bg1": (22, 18, 68), "bg2": (8, 6, 30), "box": (34, 28, 96), "hl": (255, 230, 109), "text": (255, 255, 255), "accent": (247, 37, 133), "badge_text": (255, 255, 255)}
]

def build_search_feeds(query):
    enc = urllib.parse.quote(query)
    return [
        f"https://www.bing.com/news/search?q={enc}&format=rss&setlang=bn-BD&cc=BD",
        f"https://news.google.com/rss/search?q={enc}+when:4d&hl=bn&gl=BD&ceid=BD:bn"
    ]

CARD_POOLS = [
    {"code": "jamaat_ncp", "badge": "জাতীয় রাজনীতি ও শীর্ষ নেতৃত্বের বক্তব্য", "queries": build_search_feeds('"ডা. শফিকুর রহমান" OR "জামায়াতে ইসলামী" OR "নাহিদ ইসলাম" OR "হাসনাত আব্দুল্লাহ" OR "সারজিস আলম" OR "এনসিপি"')},
    {"code": "analyst_fb", "badge": "বিশ্লেষক ও ফেসবুক প্রতিক্রিয়া", "queries": build_search_feeds('"পিনাকী ভট্টাচার্য" OR "আসিফ নজরুল" OR "মাহফুজ আলম" OR "তাসনিম জারা" OR "আহমাদুল্লাহ" OR "আজহারী"')},
    {"code": "osman_hadi", "badge": "শহী/দ শরীফ ওসমান হাদীর অমর বাণী", "queries": build_search_feeds('"ওসমান হাদি" OR "শরীফ ওসমান হাদী" OR "ইনকিলাব মঞ্চ"')}
]

TEXT_POST_QUERIES = build_search_feeds('"ইরান" OR "হুতি" OR "খামেনি" OR "ইয়েমেন" OR "লোহিত সাগর" OR "ডা. শফিকুর রহমান" OR "পিনাকী ভট্টাচার্য"')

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
    for p in ["font.ttf", "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf", "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf"]:
        if os.path.exists(p):
            return p
    return None

def load_font(size):
    fp = ensure_bangla_font()
    if fp:
        try:
            return ImageFont.truetype(fp, size)
        except Exception:
            pass
    return ImageFont.load_default()

def get_valid_page_credentials(page_id, token):
    """পেইজ টোকেন অটো-ফেচ এবং পাবলিক লগে মাস্কিং নিশ্চিত করা"""
    try:
        r = requests.get(
            "https://graph.facebook.com/v19.0/me/accounts",
            headers={"Authorization": f"Bearer {token}"},
            timeout=20
        ).json()
        if "data" in r and len(r["data"]) > 0:
            selected_page = r["data"][0]
            for page in r["data"]:
                if page["id"] == page_id:
                    selected_page = page
                    break
            derived_token = selected_page.get("access_token", token)
            if derived_token:
                print(f"::add-mask::{derived_token}", flush=True)
            return selected_page["id"], derived_token
    except Exception:
        pass
    return page_id, token

def fetch_live_fb_history(page_id, token):
    texts = []
    headers = {"Authorization": f"Bearer {token}"}
    for ep, fld in [("photos?type=uploaded", "name"), ("published_posts", "message")]:
        try:
            url = f"https://graph.facebook.com/v19.0/{page_id}/{ep}"
            r = requests.get(url, headers=headers, params={"fields": fld, "limit": 15}, timeout=20).json()
            for item in r.get("data", []):
                if fld in item and item[fld]:
                    texts.append(item[fld].splitlines()[0].strip())
        except Exception:
            pass
    return texts

def load_persistent_memory():
    posted_set, past_headlines, recent_speakers = set(), [], []
    state = {"card_pool_idx": -1, "layout_idx": -1, "palette_idx": -1, "scene_idx": -1}
    daily_counts = {"reel": 0, "text": 0, "card": 0}
    bd_today = datetime.now(timezone(timedelta(hours=6))).strftime("%Y-%m-%d")

    if os.path.exists(POSTED_FILE):
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line:
                    continue
                posted_set.add(line)
                if line.startswith("hl_text:"):
                    past_headlines.append(line.replace("hl_text:", "", 1))
                elif line.startswith("speaker:"):
                    recent_speakers.append(line.replace("speaker:", "", 1))
                elif line.startswith(f"daily:{bd_today}:"):
                    ptype = line.split(":")[-1]
                    if ptype in daily_counts:
                        daily_counts[ptype] += 1
                elif line.startswith("state:"):
                    try:
                        k, v = line.replace("state:", "", 1).split("=")
                        state[k] = int(v)
                    except Exception:
                        pass
    return posted_set, past_headlines, recent_speakers, state, daily_counts, bd_today

def save_persistent_memory(link_key, title_key, headline_text, speaker_name, post_type, bd_today, card_pool_idx, layout_idx, palette_idx, scene_idx):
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
        f.write(f"daily:{bd_today}:{post_type}\n")
        f.write(f"state:card_pool_idx={card_pool_idx}\n")
        f.write(f"state:layout_idx={layout_idx}\n")
        f.write(f"state:palette_idx={palette_idx}\n")
        f.write(f"state:scene_idx={scene_idx}\n")

def decide_scheduled_post_type(daily_counts):
    """
    বাংলাদেশ প্রাইম টাইম স্লট:
    - সকাল ৮:২৫ (hour 7-9)   -> card (ফটোকার্ড ১)
    - সকাল ১০:৫৫ (hour 10-12)-> reel (রিলস ১)
    - দুপুর ১:২৫ (hour 13-14) -> text (টেক্সট স্ট্যাটাস ১)
    - বিকাল ৪:২৫ (hour 15-17) -> reel (রিলস ২)
    - সন্ধ্যা ৬:৪০ (hour 18-19)-> card (ফটোকার্ড ২)
    - রাত ৮:২৫ (hour 20-21)  -> reel (রিলস ৩)
    - রাত ১০:১০ (hour 22-23) -> card (ফটোকার্ড ৩)
    """
    bd_hour = datetime.now(timezone(timedelta(hours=6))).hour
    if 7 <= bd_hour <= 9:
        preferred = "card"
    elif 10 <= bd_hour <= 12:
        preferred = "reel"
    elif 13 <= bd_hour <= 14:
        preferred = "text"
    elif 15 <= bd_hour <= 17:
        preferred = "reel"
    elif 18 <= bd_hour <= 19:
        preferred = "card"
    elif 20 <= bd_hour <= 21:
        preferred = "reel"
    elif 22 <= bd_hour <= 23:
        preferred = "card"
    else:
        preferred = "card"

    quotas = {"reel": 3, "text": 1, "card": 3}
    if daily_counts.get(preferred, 0) < quotas[preferred]:
        return preferred

    for fallback_type in ["reel", "card", "text"]:
        if daily_counts.get(fallback_type, 0) < quotas[fallback_type]:
            return fallback_type
    return preferred

def clean_news_title(raw_title):
    return re.sub(r'\s*[-|]\s*[^-|]+$', '', raw_title or "").strip()

def split_quote_and_speaker(headline):
    text = headline.strip()
    speaker, quote = "", text
    if ":" in text:
        left, right = [p.strip() for p in text.split(":", 1)]
        if len(right) <= 32 and len(left) > len(right):
            quote, speaker = left, right
        elif len(left) <= 32 and len(right) > len(left):
            speaker, quote = left, right
    if not speaker:
        speaker = detect_speaker_entity(text)
    return quote.strip("‘’'\"“” "), speaker

def extract_clean_article_snippet(entry):
    raw_sum = getattr(entry, "summary", "") or getattr(entry, "description", "")
    links = re.findall(r'<a[^>]*>(.*?)</a>', raw_sum)
    if links:
        pts = [clean_news_title(re.sub(r'<[^>]+>', '', l)) for l in links]
        pts = [t for t in pts if len(t) > 18 and re.search(r'[\u0980-\u09FF]', t)]
        return "। ".join(pts[:3])
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', raw_sum)).strip()

def fetch_fresh_diverse_news(queries, posted_set, all_past_headlines, blocked_speakers):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    candidates = []
    for url in queries:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:35]:
                link_k = getattr(entry, "link", "").strip()
                clean_t = clean_news_title(getattr(entry, "title", ""))
                if not re.search(r'[\u0980-\u09FF]', clean_t) or len(clean_t) < 16:
                    continue
                if not is_stance_acceptable(clean_t):
                    continue
                norm_t = re.sub(r'\W+', '', clean_t.lower())
                title_k = f"title:{hashlib.md5(norm_t.encode('utf-8')).hexdigest()}"
                if link_k in posted_set or title_k in posted_set:
                    continue
                if is_duplicate_topic(clean_t, all_past_headlines):
                    continue
                sp = detect_speaker_entity(clean_t)
                if sp and sp in blocked_speakers:
                    continue
                if is_duplicate_topic(clean_t, [c["title"] for c in candidates]):
                    continue
                snippet = extract_clean_article_snippet(entry)
                score = 20 + (20 if len(snippet) > 40 else 0) + (15 if any(c in clean_t for c in ("‘", "’", ":")) else 0)
                candidates.append({"score": score, "title": clean_t, "snippet": snippet, "link_key": link_k, "title_key": title_k, "speaker": sp})
        except Exception:
            pass
    if not candidates:
        return None
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[0]

def generate_authentic_human_post(title, snippet, pool_code):
    prompt = f"""
সংবাদ শিরোনাম: {title}
সংবাদের বিস্তারিত তথ্য: {snippet}
বিভাগ: {pool_code}

উপরের সংবাদের মূল ঘটনা ও প্রেক্ষাপট তুলে ধরে নিচের ২টি অংশ একদম মানুষের স্বাভাবিক, ঝরঝরে বাংলায় লেখো:
1. [HEADLINE]: ফটোকার্ডে বসানোর জন্য ৮ থেকে ১৪ শব্দের একটি স্পষ্ট ও শক্তিশালী বাংলা হেডলাইন বা উক্তি।
2. [CAPTION]: ফেসবুক পোস্টের জন্য ৩ থেকে ৪ বাক্যের একটি সম্পূর্ণ ইউনিক ও তথ্যবহুল ক্যাপশন।
   - প্রথম বাক্যেই সরাসরি ওই সংবাদের মূল ঘটনা দিয়ে একটি প্রাকৃতিক হুক লিখবে।
   - কখনোই কোনো ড্যাশ চিহ্ন বা মুখস্থ গৎবাঁধা বাক্য ব্যবহার করবে না।
   - ফটোকার্ডের HEADLINE লাইনটি ক্যাপশনে হুবহু রিপিট করবে না।

ফরমেট:
[HEADLINE]
এখানে হেডলাইন
[CAPTION]
এখানে ক্যাপশন
"""
    raw_response = call_gemini_auto(prompt)
    if "[CAPTION]" not in raw_response:
        raw_response = call_free_ai_fallback(prompt)

    if "[HEADLINE]" in raw_response and "[CAPTION]" in raw_response:
        hl_m = re.search(r'\[HEADLINE\]\s*(.*?)\s*\[CAPTION\]', raw_response, re.DOTALL)
        cap_m = re.search(r'\[CAPTION\]\s*(.*)', raw_response, re.DOTALL)
        hl = hl_m.group(1).strip().strip('"') if hl_m else title
        cap = cap_m.group(1).strip() if cap_m else ""
        if hl and len(cap) > 35:
            if cap.startswith(hl):
                cap = cap[len(hl):].lstrip("।., -\n")
            return {"headline": hl, "caption": cap}

    clean_snip = snippet.strip() if snippet and len(snippet) > 25 else ""
    if clean_snip and clean_snip != title:
        return {"headline": title, "caption": clean_snip}
    return {"headline": title, "caption": f"{title}।"}

def generate_human_text_status(title, snippet):
    prompt = f"""
বিষয়: {title}
তথ্য: {snippet}

তুমি বাংলাদেশের একজন জনপ্রিয় রাজনৈতিক ও আন্তর্জাতিক বিশ্লেষক। উপরের বিষয়টি নিয়ে ফেসবুকে পোস্ট করার জন্য ৪ থেকে ৫ বাক্যের একটি অত্যন্ত প্রাকৃতিক, চিন্তাশীল ও পাঠকপ্রিয় বাংলা স্ট্যাটাস লেখো।
নিয়মাবলী:
- প্রথম বাক্যেই সরাসরি মূল বিষয়টি নিয়ে পাঠকের আগ্রহ তৈরি করবে।
- ইরান ও হুতিদের প্রতিরোধ এবং বাংলাদেশের সার্বভৌমত্ব ও ইনসাফের পক্ষে ইতিবাচক ও প্রাজ্ঞ দৃষ্টিভঙ্গি রাখবে।
- কোনো ড্যাশ চিহ্ন বা রোবটিক শব্দ ব্যবহার করবে না।
"""
    out = call_gemini_auto(prompt)
    if len(out.strip()) < 50:
        out = call_free_ai_fallback(prompt)
    if len(out.strip()) >= 50:
        return out.strip()
    return f"{title}।\n\n{snippet}" if snippet else f"{title}।"

def generate_fresh_life_script(past_headlines):
    recent_samples = "\n".join(past_headlines[-8:])
    prompt = f"""
তুমি বাংলাদেশের একজন জনপ্রিয় লাইফ কোচ ও স্ক্রিপ্ট রাইটার। পারিবারিক বাস্তবতা, মধ্যবিত্তের সংগ্রাম, মা-বাবার গুরুত্ব, আত্মসম্মান বা সফলতা নিয়ে সম্পূর্ণ নতুন একটি রিলস কন্টেন্ট তৈরি করো।

আগের পোস্ট করা বিষয়গুলো (এগুলোর পুনরাবৃত্তি করবে না):
{recent_samples}

নিয়মাবলী:
1. [TOPIC]: ২ থেকে ৩ শব্দের বিষয়।
2. [QUOTE]: ভিডিওর স্ক্রিনে দেখানোর জন্য ১২ থেকে ১৬ শব্দের একটি বাস্তবসম্মত উক্তি।
3. [VOICE]: ১৩ থেকে ১৬ সেকেন্ডের ভয়েসওভারের জন্য ৩৫ থেকে ৪৫ শব্দের স্বাভাবিক বাংলা স্ক্রিপ্ট ('আসসালামু আলাইকুম' দিয়ে শুরু করবে)।
4. [CAPTION]: ফেসবুক রিলসের ক্যাপশনের জন্য ৩ বাক্যের একটি প্রাসঙ্গিক লেখা (QUOTE লাইনটি ক্যাপশনে হুবহু রিপিট করবে না)।

ঠিক এই ফরম্যাটে উত্তর দাও:
[TOPIC]
...
[QUOTE]
...
[VOICE]
...
[CAPTION]
...
"""
    raw_out = call_gemini_auto(prompt)
    if "[VOICE]" not in raw_out:
        raw_out = call_free_ai_fallback(prompt)

    if "[QUOTE]" in raw_out and "[VOICE]" in raw_out:
        t_m = re.search(r'\[TOPIC\]\s*(.*?)\s*\[QUOTE\]', raw_out, re.DOTALL)
        q_m = re.search(r'\[QUOTE\]\s*(.*?)\s*\[VOICE\]', raw_out, re.DOTALL)
        v_m = re.search(r'\[VOICE\]\s*(.*?)\s*\[CAPTION\]', raw_out, re.DOTALL)
        c_m = re.search(r'\[CAPTION\]\s*(.*)', raw_out, re.DOTALL)

        topic = t_m.group(1).strip() if t_m else "জীবনবোধ ও আত্মউন্নয়ন"
        quote = q_m.group(1).strip().strip('“”"') if q_m else ""
        voice = v_m.group(1).strip() if v_m else ""
        caption = c_m.group(1).strip() if c_m else ""

        if quote and len(voice) > 30:
            uid = f"life_ai_{hashlib.md5(quote.encode('utf-8')).hexdigest()[:8]}"
            return {"id": uid, "topic": topic, "quote": quote, "voice_script": voice, "caption": caption or quote}
    return None

def wrap_text_by_pixel_width(draw, text, font, max_pixel_width):
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_pixel_width or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines

def draw_compact_footer(img, draw, width, height, palette):
    footer_h = 92
    footer_y = height - footer_h - 22
    draw.rounded_rectangle([28, footer_y, width - 28, height - 22], radius=16, fill=(8, 10, 18), outline=palette["accent"], width=2)
    avatar_x, avatar_y, avatar_size = 52, footer_y + 12, 68
    text_start_x = 52
    if os.path.exists("bg.jpg"):
        try:
            bg_src = Image.open("bg.jpg").convert("RGB").resize((1080, 1080))
            crop_av = bg_src.crop((75, 868, 225, 1018)).resize((avatar_size, avatar_size))
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
            img.paste(crop_av, (avatar_x, avatar_y), mask)
            draw.ellipse([avatar_x, avatar_y, avatar_x + avatar_size, avatar_y + avatar_size], outline=palette["accent"], width=2)
            text_start_x = avatar_x + avatar_size + 18
        except Exception:
            pass
    draw.text((text_start_x, footer_y + 12), "জাহাঙ্গীর আলম সজিব", font=load_font(29), fill=(255, 255, 255))
    draw.text((text_start_x, footer_y + 50), "পারিবারিক জীবনবোধ • সমসাময়িক বিশ্লেষণ • আত্মউন্নয়ন", font=load_font(18), fill=palette["hl"])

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

    c_len = len(safe_quote)
    font_size = 74 if c_len <= 35 else (64 if c_len <= 65 else (56 if c_len <= 95 else 48))
    title_font = load_font(font_size)
    lines = wrap_text_by_pixel_width(draw, f"“{safe_quote}”", title_font, 850)
    line_height = font_size + 28
    speaker_extra_h = 90 if safe_speaker else 0
    total_text_h = (len(lines) * line_height) + speaker_extra_h

    canvas_center_y = 495
    box_top = max(145, canvas_center_y - (total_text_h // 2) - 85)
    box_bottom = min(915, canvas_center_y + (total_text_h // 2) + 85)

    if layout == 0:
        draw.rounded_rectangle([60, box_top, width - 60, box_bottom], radius=24, fill=palette["box"], outline=palette["accent"], width=2)
        draw.rectangle([60, box_top + 24, 80, box_bottom - 24], fill=palette["hl"])
    elif layout == 1:
        draw.rounded_rectangle([60, box_top, width - 60, box_bottom], radius=24, fill=palette["box"])
        for cx, cy, dx, dy in [(55, box_top - 5, 1, 1), (width - 55, box_top - 5, -1, 1), (55, box_bottom + 5, 1, -1), (width - 55, box_bottom + 5, -1, -1)]:
            draw.line([(cx, cy), (cx + dx * 75, cy)], fill=palette["accent"], width=8)
            draw.line([(cx, cy), (cx, cy + dy * 75)], fill=palette["accent"], width=8)
    elif layout == 2:
        draw.ellipse([-90, -90, 260, 260], outline=palette["accent"], width=3)
        draw.rounded_rectangle([72, box_top + 10, width - 52, box_bottom + 10], radius=28, fill=(5, 5, 10))
        draw.rounded_rectangle([62, box_top, width - 62, box_bottom], radius=28, fill=palette["box"], outline=palette["accent"], width=3)
    elif layout == 3:
        draw.rounded_rectangle([58, box_top, width - 58, box_bottom], radius=26, fill=palette["box"], outline=palette["hl"], width=3)
    elif layout == 4:
        for i in range(-height, width, 110):
            draw.line([(i, 0), (i + height, height)], fill=palette["box"], width=2)
        draw.rounded_rectangle([60, box_top, width - 60, box_bottom], radius=20, fill=palette["bg2"], outline=palette["accent"], width=3)
    else:
        draw.rounded_rectangle([60, box_top, width - 60, box_bottom], radius=30, fill=palette["box"], outline=palette["accent"], width=3)
        draw.rounded_rectangle([74, box_top + 14, width - 74, box_bottom - 14], radius=22, outline=palette["hl"], width=1)

    b_font = load_font(28)
    b_box = draw.textbbox((0, 0), safe_badge, font=b_font)
    bw = (b_box[2] - b_box[0]) + 76
    badge_y = box_top - 28
    draw.rounded_rectangle([width // 2 - bw // 2, badge_y, width // 2 + bw // 2, badge_y + 56], radius=28, fill=palette["accent"])
    draw.text(((width - (b_box[2] - b_box[0])) / 2, badge_y + 9), safe_badge, font=b_font, fill=palette["badge_text"])

    y_text = canvas_center_y - (total_text_h // 2) + 8
    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=title_font)
        x_text = (width - (bbox[2] - bbox[0])) / 2
        draw.text((x_text + 3, y_text + 4), line, font=title_font, fill=(0, 0, 0))
        col = palette["hl"] if i % 2 == 0 else palette["text"]
        draw.text((x_text, y_text), line, font=title_font, fill=col)
        y_text += line_height

    if safe_speaker:
        sp_font = load_font(34)
        sp_label = f"- {safe_speaker}"
        s_box = draw.textbbox((0, 0), sp_label, font=sp_font)
        sp_w = (s_box[2] - s_box[0]) + 60
        sp_y, sp_x = y_text + 16, (width - sp_w) // 2
        draw.rounded_rectangle([sp_x, sp_y, sp_x + sp_w, sp_y + 56], radius=14, fill=palette["accent"])
        draw.text((sp_x + 30, sp_y + 8), sp_label, font=sp_font, fill=palette["badge_text"])

    draw_compact_footer(img, draw, width, height, palette)
    img.save(output_path, quality=95)

def create_transparent_quote_overlay(quote_text, topic_badge, overlay_path="overlay.png"):
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for y in range(1180, 1920):
        alpha = int(min(215, ((y - 1180) / 740.0) * 225))
        draw.line([(0, y), (1080, y)], fill=(8, 12, 22, alpha))

    q_font = load_font(46)
    lines = wrap_text_by_pixel_width(draw, f"“{quote_text}”", q_font, 860)
    line_h = 66
    total_h = len(lines) * line_h
    box_top = 1500 - (total_h // 2) - 48
    box_bottom = 1500 + (total_h // 2) + 40
    draw.rounded_rectangle([55, box_top, 1025, box_bottom], radius=24, fill=(12, 18, 32, 180), outline=(255, 215, 0, 230), width=3)

    b_font = load_font(26)
    b_box = draw.textbbox((0, 0), topic_badge, font=b_font)
    bw = (b_box[2] - b_box[0]) + 64
    draw.rounded_rectangle([540 - bw // 2, box_top - 27, 540 + bw // 2, box_top + 25], radius=26, fill=(255, 215, 0, 255))
    draw.text(((1080 - (b_box[2] - b_box[0])) / 2, box_top - 19), topic_badge, font=b_font, fill=(10, 12, 18, 255))

    y_text = 1500 - (total_h // 2)
    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=q_font)
        x_text = (1080 - (bbox[2] - bbox[0])) / 2
        draw.text((x_text + 3, y_text + 3), line, font=q_font, fill=(0, 0, 0, 240))
        col = (255, 230, 80, 255) if i % 2 == 0 else (255, 255, 255, 255)
        draw.text((x_text, y_text), line, font=q_font, fill=col)
        y_text += line_h

    draw_compact_footer(overlay, draw, 1080, 1920, COLOR_PALETTES[0])
    overlay.save(overlay_path)

async def create_female_voiceover(script_text, audio_path="voice.mp3"):
    clean_speech = script_text.replace("/", "")
    if GEMINI_API_KEY:
        headers = {"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"}
        try:
            r_list = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers=headers, timeout=15)
            tts_models = [m["name"] for m in r_list.json().get("models", []) if "tts" in m.get("name", "").lower()] if r_list.status_code == 200 else []
            if not tts_models:
                tts_models = ["models/gemini-2.5-flash-preview-tts", "models/gemini-2.0-flash-exp"]
            for tm in tts_models[:2]:
                tts_url = f"https://generativelanguage.googleapis.com/v1beta/{tm}:generateContent"
                payload = {
                    "contents": [{"parts": [{"text": f"স্পষ্ট ও স্বাভাবিক বাংলাদেশি তরুণীর কণ্ঠে বলো: {clean_speech}"}]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Aoede"}}}
                    }
                }
                r = requests.post(tts_url, headers=headers, json=payload, timeout=30)
                if r.status_code == 200:
                    b64_audio = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
                    with open("raw_google_vids.pcm", "wb") as f:
                        f.write(base64.b64decode(b64_audio))
                    subprocess.run([
                        "ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1",
                        "-i", "raw_google_vids.pcm",
                        "-af", "adelay=150|150,apad=pad_dur=0.4",
                        "-c:a", "libmp3lame", "-b:a", "192k", audio_path
                    ], check=True)
                    if os.path.exists(audio_path) and os.path.getsize(audio_path) > 10000:
                        return
        except Exception:
            pass

    raw_tts = "raw_edge.mp3"
    communicate = edge_tts.Communicate(clean_speech, "bn-BD-NabanitaNeural", rate="-3%", pitch="+1Hz")
    await communicate.save(raw_tts)
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_tts,
        "-af", "equalizer=f=250:width_type=h:width=100:g=3,acompressor=threshold=-18dB:ratio=2.5:attack=15:release=200,apad=pad_dur=0.4",
        "-c:a", "libmp3lame", "-b:a", "192k", audio_path
    ], check=True)

def get_user_uploaded_clips():
    all_mp4 = glob.glob("clips/*.mp4") + glob.glob("*.mp4")
    excluded_prefixes = ("reel", "merged_", "norm_", "cdn_", "walk_", "raw_", "lipsync_", "pexels_", "gen_", "pingpong_", "looped_", "clean_", "single_")
    valid_clips, seen = [], set()
    for f in sorted(all_mp4):
        bname = os.path.basename(f)
        if not bname.startswith(excluded_prefixes) and bname not in seen:
            valid_clips.append(f)
            seen.add(bname)
    return valid_clips

def get_media_duration(media_path):
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", media_path
        ], text=True).strip()
        return float(out)
    except Exception:
        return 10.0

def _connect_gradio_space(space_name):
    from gradio_client import Client
    if HF_TOKEN:
        try:
            return Client(space_name, hf_token=HF_TOKEN)
        except TypeError:
            return Client(space_name, token=HF_TOKEN)
    return Client(space_name)

def _run_modern_lipsync_worker(video_path, audio_path, synced_out):
    from gradio_client import handle_file
    modern_spaces = [
        "fffiloni/LatentSync",
        "ymo2017/latentsync-16-zero",
        "ByteDance/LatentSync-1.5",
        "TMElyralab/MuseTalk",
        "henrybit/musetalk-1-5"
    ]
    for sp in modern_spaces:
        try:
            print(f"Modern Lip-Sync চেষ্টা চলছে ({sp})...", flush=True)
            client = _connect_gradio_space(sp)
            try:
                res = client.predict(handle_file(video_path), handle_file(audio_path), api_name="/predict")
            except Exception:
                res = client.predict(handle_file(video_path), handle_file(audio_path), fn_index=0)

            vid_res = res[0] if isinstance(res, (list, tuple)) else res
            if isinstance(vid_res, dict) and "video" in vid_res:
                vid_res = vid_res["video"]
            if vid_res and os.path.exists(str(vid_res)) and os.path.getsize(str(vid_res)) > 30000:
                shutil.copy(str(vid_res), synced_out)
                print(f"সফলভাবে লিপ-সিঙ্ক সম্পন্ন হয়েছে ({sp})", flush=True)
                return synced_out
        except Exception:
            continue
    return None

def sync_lips_with_timeout(video_path, audio_path, synced_out="lipsynced_raw.mp4", max_seconds=65):
    """আলাদা প্রসেসে Lip-Sync চালাবে এবং সময় শেষ হলে সাথে সাথে প্রসেসটি বন্ধ করবে যাতে স্ক্রিপ্ট হ্যাং না হয়"""
    if os.path.exists(synced_out):
        os.remove(synced_out)

    p = multiprocessing.Process(
        target=_run_modern_lipsync_worker,
        args=(video_path, audio_path, synced_out),
        daemon=True
    )
    p.start()
    p.join(timeout=max_seconds)

    if p.is_alive():
        print(f"Lip-Sync সার্ভার {max_seconds} সেকেন্ডে সাড়া না দেওয়ায় প্রসেসটি বন্ধ করে পরবর্তী ধাপে যাওয়া হচ্ছে।", flush=True)
        p.terminate()
        p.join(timeout=5)
        if p.is_alive():
            p.kill()
            p.join(timeout=3)
        return None

    if os.path.exists(synced_out) and os.path.getsize(synced_out) > 30000:
        return synced_out
    return None

def build_single_scene_lipsync_reel(quote_text, topic_badge, scene_idx, audio_path="voice.mp3", output_video="reel.mp4"):
    create_transparent_quote_overlay(quote_text, topic_badge, "overlay.png")
    audio_dur = get_media_duration(audio_path)
    local_clips = get_user_uploaded_clips()
    base_video = "single_base.mp4"

    if local_clips:
        chosen_clip = local_clips[scene_idx % len(local_clips)]
        print(f"নির্বাচিত ভিডিও ক্লিপ: {os.path.basename(chosen_clip)}", flush=True)
        clip_dur = max(4.0, get_media_duration(chosen_clip))
        target_dur = audio_dur + 0.4
        speed_factor = min(1.55, max(1.0, target_dur / clip_dur))

        subprocess.run([
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", chosen_clip,
            "-t", str(target_dur),
            "-vf", f"setpts={speed_factor}*PTS,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=25",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", base_video
        ], check=True)
    else:
        p = BD_SINGLE_AVATAR_PROMPTS[scene_idx % len(BD_SINGLE_AVATAR_PROMPTS)]
        u = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(p)}?width=1080&height=1920&seed={random.randint(1000,999999)}&nologo=true&model=flux"
        ip = "single_avatar.jpg"
        try:
            r = requests.get(u, timeout=30)
            if r.status_code == 200 and len(r.content) > 25000:
                with open(ip, "wb") as f:
                    f.write(r.content)
            else:
                Image.new("RGB", (1080, 1920), COLOR_PALETTES[0]["bg1"]).save(ip)
        except Exception:
            Image.new("RGB", (1080, 1920), COLOR_PALETTES[0]["bg1"]).save(ip)

        subprocess.run([
            "ffmpeg", "-y", "-loop", "1", "-i", ip, "-t", str(audio_dur + 0.4),
            "-vf", "scale=1080:1920,zoompan=z='min(zoom+0.0004,1.08)':d=750:x='iw/2-(iw/zoom/2)':y='ih/3-(ih/zoom/3)':s=1080x1920:fps=25",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", base_video
        ], check=True)

    synced_vid = sync_lips_with_timeout(base_video, audio_path, "lipsynced_raw.mp4", max_seconds=65)
    final_visual = synced_vid if (synced_vid and os.path.exists(synced_vid)) else base_video

    subprocess.run([
        "ffmpeg", "-y", "-i", final_visual, "-i", "overlay.png", "-i", audio_path,
        "-filter_complex", "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=25[bg];[bg][1:v]overlay=0:0[outv]",
        "-map", "[outv]", "-map", "2:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p", "-shortest", output_video
    ], check=True)

def post_text_to_fb(page_id, token, message):
    url = f"https://graph.facebook.com/v19.0/{page_id}/feed"
    r = requests.post(url, data={"message": apply_fb_safe_filter(message), "access_token": token, "published": "true"}, timeout=40)
    res = r.json()
    print("Text Post Status:", "OK" if "id" in res else res.get("error", {}).get("message", "Failed"), flush=True)
    return "id" in res

def post_photo_to_fb(page_id, token, image_path, caption):
    url = f"https://graph.facebook.com/v19.0/{page_id}/photos"
    with open(image_path, "rb") as img:
        r = requests.post(url, data={"caption": apply_fb_safe_filter(caption), "access_token": token, "published": "true"}, files={"source": img}, timeout=60)
        res = r.json()
        print("Photo Post Status:", "OK" if "id" in res else res.get("error", {}).get("message", "Failed"), flush=True)
        return "id" in res

def post_video_to_fb(page_id, token, video_path, description):
    url = f"https://graph.facebook.com/v19.0/{page_id}/videos"
    with open(video_path, "rb") as vid:
        r = requests.post(url, data={"description": apply_fb_safe_filter(description), "access_token": token, "published": "true"}, files={"source": vid}, timeout=120)
        res = r.json()
        print("Video Post Status:", "OK" if "id" in res else res.get("error", {}).get("message", "Failed"), flush=True)
        return "id" in res

async def main():
    if not FB_PAGE_ID or not FB_ACCESS_TOKEN:
        raise RuntimeError("GitHub Secrets এ FB_PAGE_ID অথবা FB_ACCESS_TOKEN সেট করা হয়নি!")

    page_id, token = get_valid_page_credentials(FB_PAGE_ID, FB_ACCESS_TOKEN)
    posted_set, past_headlines, recent_speakers, state, daily_counts, bd_today = load_persistent_memory()
    live_fb_headlines = fetch_live_fb_history(page_id, token)
    all_past_headlines = past_headlines + live_fb_headlines

    live_speakers = [detect_speaker_entity(t) for t in live_fb_headlines[:4] if detect_speaker_entity(t)]
    blocked_speakers = set(recent_speakers[-2:] + live_speakers[:2])

    next_card_pool_idx = (state.get("card_pool_idx", -1) + 1) % len(CARD_POOLS)
    next_layout_idx = (state.get("layout_idx", -1) + 1) % 6
    next_palette_idx = (state.get("palette_idx", -1) + 1) % len(COLOR_PALETTES)
    next_scene_idx = (state.get("scene_idx", -1) + 1) % 50

    post_type = decide_scheduled_post_type(daily_counts)
    print(f"আজকের হিসাব ({bd_today}): {daily_counts} | এখন পোস্ট হবে: {post_type}", flush=True)

    if post_type == "reel":
        chosen_quote = next(
            (item for item in LIFE_QUOTES_BANK if item["id"] not in posted_set and not is_duplicate_topic(item["quote"], all_past_headlines)),
            None
        )
        if not chosen_quote:
            chosen_quote = generate_fresh_life_script(all_past_headlines) or random.choice(LIFE_QUOTES_BANK)

        await create_female_voiceover(chosen_quote["voice_script"], "voice.mp3")
        build_single_scene_lipsync_reel(chosen_quote["quote"], chosen_quote["topic"], next_scene_idx, "voice.mp3", "reel.mp4")
        if post_video_to_fb(page_id, token, "reel.mp4", chosen_quote["caption"]):
            save_persistent_memory(chosen_quote["id"], "", chosen_quote["quote"], "জীবনবোধ_রিলস", "reel", bd_today, next_card_pool_idx, next_layout_idx, next_palette_idx, next_scene_idx)
            return

    if post_type == "text":
        news_item = fetch_fresh_diverse_news(TEXT_POST_QUERIES, posted_set, all_past_headlines, set())
        if news_item:
            status_text = generate_human_text_status(news_item["title"], news_item["snippet"])
            if post_text_to_fb(page_id, token, status_text):
                save_persistent_memory(news_item["link_key"], news_item["title_key"], news_item["title"], news_item["speaker"], "text", bd_today, next_card_pool_idx, next_layout_idx, next_palette_idx, next_scene_idx)
                return
        fb_hadi = random.choice(OSMAN_HADI_BANK)
        status_fallback = f"“{fb_hadi['quote']}”\n- {fb_hadi['speaker']}\n\n{fb_hadi['caption']}"
        if post_text_to_fb(page_id, token, status_fallback):
            save_persistent_memory("", "", fb_hadi["quote"], "ওসমান হাদী", "text", bd_today, next_card_pool_idx, next_layout_idx, next_palette_idx, next_scene_idx)
            return

    for offset in range(len(CARD_POOLS)):
        try_idx = (next_card_pool_idx + offset) % len(CARD_POOLS)
        pool = CARD_POOLS[try_idx]

        if pool["code"] == "osman_hadi":
            for item in OSMAN_HADI_BANK:
                if item["id"] not in posted_set and not is_duplicate_topic(item["quote"], all_past_headlines):
                    full_hl = f"{item['quote']}: {item['speaker']}"
                    create_diverse_photo_card(full_hl, pool["badge"], next_layout_idx, next_palette_idx, "card.jpg")
                    if post_photo_to_fb(page_id, token, "card.jpg", item["caption"]):
                        save_persistent_memory(item["id"], "", full_hl, "ওসমান হাদী", "card", bd_today, try_idx, next_layout_idx, next_palette_idx, next_scene_idx)
                        return

        news_item = fetch_fresh_diverse_news(pool["queries"], posted_set, all_past_headlines, blocked_speakers)
        if news_item:
            content = generate_authentic_human_post(news_item["title"], news_item["snippet"], pool["code"])
            create_diverse_photo_card(content["headline"], pool["badge"], next_layout_idx, next_palette_idx, "card.jpg")
            if post_photo_to_fb(page_id, token, "card.jpg", content["caption"]):
                save_persistent_memory(
                    news_item["link_key"], news_item["title_key"],
                    content["headline"], news_item["speaker"] or detect_speaker_entity(content["headline"]),
                    "card", bd_today, try_idx, next_layout_idx, next_palette_idx, next_scene_idx
                )
                return

    fallback_item = random.choice(OSMAN_HADI_BANK)
    full_hl = f"{fallback_item['quote']}: {fallback_item['speaker']}"
    create_diverse_photo_card(full_hl, "সমসাময়িক রাজনীতি ও দেশপ্রেম", next_layout_idx, next_palette_idx, "card.jpg")
    if post_photo_to_fb(page_id, token, "card.jpg", fallback_item["caption"]):
        save_persistent_memory("", "", full_hl, "ওসমান হাদী", "card", bd_today, next_card_pool_idx, next_layout_idx, next_palette_idx, next_scene_idx)

if __name__ == "__main__":
    asyncio.run(main())
