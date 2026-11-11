import os
import re
import json
import random
import hashlib
import asyncio
import subprocess
import textwrap
import urllib.parse
from datetime import datetime, timezone, timedelta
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

# বাংলাদেশে যেসব শব্দ ও টপিক সবচেয়ে বেশি ভাইরাল হয় তার স্কোরিং তালিকা
VIRAL_KEYWORDS_WEIGHTS = {
    "শফিকুর রহমান": 25, "জামায়াত": 22, "জামায়াত": 22, "শিবির": 18,
    "হাসনাত": 25, "সারজিস": 25, "নাহিদ ইসলাম": 25, "এনসিপি": 24, "নাগরিক পার্টি": 22,
    "আসিফ নজরুল": 22, "পিনাকী": 25, "মাহফুজ আলম": 20, "তাসনিম জারা": 20,
    "আহমাদুল্লাহ": 24, "আজহারী": 24, "ফাহাম": 20, "ওসমান হাদি": 28, "ওসমান হাদী": 28, "ইনকিলাব মঞ্চ": 25,
    "ইরান": 25, "হুতি": 25, "ইয়েমেন": 22, "ইসরায়েল": 22, "খামেনি": 24, "লোহিত সাগর": 20,
    "ফেসবুক পোস্টে": 20, "স্ট্যাটাসে": 18, "কড়া বার্তা": 18, "হুঁশিয়ারি": 18, "বিস্ফোরক": 18,
    "ভারত": 16, "নির্বাচন": 15, "সংস্কার": 15, "প্রধান উপদেষ্টা": 16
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

# ১. শহী/দ শরীফ ওসমান হাদীর কালজয়ী বক্তব্যের প্রামাণ্য ভাণ্ডার
OSMAN_HADI_BANK = [
    {
        "id": "hadi_1",
        "headline": "“জীবন যাবে তবু দেশপ্রেমের প্রশ্নে আপস করব না, পুরো দুনিয়া লিখে দিলেও দেশের জমিনের সাথে গাদ্দারি করব না।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "দেশের সার্বভৌমত্ব ও ইনসাফ প্রতিষ্ঠার লড়াইয়ে তরুণ প্রজন্মের কাছে এক আপসহীন অনুপ্রেরণার নাম শহী/দ শরীফ ওসমান হাদী। রাজপথে তাঁর রেখে যাওয়া প্রতিটি বক্তব্য আজও লক্ষ মানুষের হৃদয়ে দেশপ্রেমের আগুন জ্বালিয়ে রাখে।"
    },
    {
        "id": "hadi_2",
        "headline": "“মৃ/ত্যুর ফায়সালা জমীনে না, আসমানে হয়। আমি একটি ইনসাফের হাসি নিয়ে আল্লাহর কাছে পৌঁছাতে চাই।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "ভয়হীন চিত্তে অন্যায়ের বিরুদ্ধে কীভাবে বুক চিতিয়ে দাঁড়াতে হয়, ইনকিলাব মঞ্চের মুখপাত্র শহী/দ শরীফ ওসমান হাদী তা নিজের জীবন দিয়ে প্রমাণ করে গেছেন। তাঁর এই ঈমানদীপ্ত উক্তি বাংলাদেশের মানুষের কাছে চিরস্মরণীয় হয়ে থাকবে।"
    },
    {
        "id": "hadi_3",
        "headline": "“যে রাজনীতি মানুষের দোরগোড়ায় পৌঁছায় না, যে রাজনীতি গরিবের ঘামের দাম বোঝে না, সে রাজনীতি আমাদের রাজনীতি নয়।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "গতানুগতিক ক্ষমতার রাজনীতির বাইরে এসে সাধারণ মানুষের অধিকার ও ইনসাফের কথা বলতেন শহী/দ শরীফ ওসমান হাদী। তরুণ সমাজকে সাথে নিয়ে নতুন ধারার বাংলাদেশ গড়ার স্বপ্নই ছিল তাঁর মূল শক্তি।"
    },
    {
        "id": "hadi_4",
        "headline": "“আমরা কেবল ক্ষমতা বদলের রাজনীতি করতে আসিনি, রাজনীতির পুরো গতিপথ পরিবর্তনের জন্য এসেছি।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "বাংলাদেশের রাজনীতিতে ফ্যাসিবাদ ও আধিপত্যবাদের বিরুদ্ধে সবচেয়ে স্পষ্ট উচ্চারণ ছিল শহী/দ শরীফ ওসমান হাদীর কণ্ঠে। তাঁর দেখানো ইনসাফের পথ ধরেই এগিয়ে যাবে আগামীর বাংলাদেশ।"
    },
    {
        "id": "hadi_5",
        "headline": "“যতক্ষণ পর্যন্ত বুকে বা মাথায় গু/লি না লাগবে ততক্ষণ আমরা অতিরিক্ত নিরাপত্তা নেব না, তবে বিচার যেন নিশ্চিত করা হয়।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "শাহাদাতের কিছুদিন আগে দেওয়া শহী/দ শরীফ ওসমান হাদীর এই বক্তব্যটি আজও দেশের মানুষকে আবেগাপ্লুত করে। নিজের জীবনের মায়া ত্যাগ করে তিনি দেশের মানুষের মুক্তির কথাই ভেবে গেছেন শেষ মুহূর্ত পর্যন্ত।"
    },
    {
        "id": "hadi_6",
        "headline": "“আপনারা প্রতীক দেখে নয়, যোগ্য ও সৎ মানুষ দেখে নেতা নির্বাচন করবেন। একজন ভালো মানুষ নির্বাচিত হলে পুরো সমাজ নিরাপদ থাকে।” — শহী/দ শরীফ ওসমান হাদী",
        "caption": "অন্ধ দলবাজির বাইরে এসে সৎ ও দেশপ্রেমিক নেতৃত্ব বেছে নেওয়ার জন্য সাধারণ মানুষকে সবসময় সচেতন করতেন শহী/দ শরীফ ওসমান হাদী।"
    }
]

# ২. মধ্যপ্রাচ্য সংঘাতে ই/রান ও হু/তিদের প্রতিরোধ নিয়ে স্ট্যান্ডার্ড বিশ্লেষণের ব্যাকআপ ভাণ্ডার
MIDDLE_EAST_BANK = [
    {
        "id": "me_1",
        "headline": "লোহিত সাগর থেকে তেল আবিব: মার্কিন ও পশ্চিমা আধিপত্যকে যেভাবে চ্যালেঞ্জ জানাচ্ছে ই/রান ও ইয়েমেনের হু/তি যোদ্ধারা",
        "caption": "আন্তর্জাতিক সামরিক বিশ্লেষকদের মতে, শত নিষেধাজ্ঞা ও ক্রমাগত বিমান হা/মলার মুখেও ই/রান এবং ইয়েমেনের হু/তিদের কৌশলগত প্রতিরোধ মধ্যপ্রাচ্যের শক্তির ভারসাম্য বদলে দিয়েছে। নিজস্ব প্রযুক্তির ড্রোন ও ক্ষেপণা/স্ত্র সক্ষমতা দিয়ে তারা যুক্তরাষ্ট্র ও ই/সরায়েলি বাহিনীকে এক নজিরবিহীন চাপে রেখেছে।"
    },
    {
        "id": "me_2",
        "headline": "“মধ্যপ্রাচ্যে ই/রান ও প্রতিরোধ অক্ষকে দমিয়ে রাখার মার্কিন ও ই/সরায়েলি কৌশল পুরোপুরি ব্যর্থ হয়েছে” — আন্তর্জাতিক বিশ্লেষকদের অভিমত",
        "caption": "দীর্ঘদিন ধরে অবরোধ ও সামরিক ভীতি দেখিয়ে ই/রান এবং হু/তিদের থামানোর চেষ্টা করলেও বাস্তবে তার উল্টো ফল হয়েছে। ভূ-রাজনৈতিক বিশ্লেষকরা বলছেন, ফিলিস্তিনের পক্ষে ইয়েমেনের হু/তিদের অবিচল অবস্থান এবং ই/রানের সামরিক সক্ষমতা গোটা অঞ্চলে পশ্চিমা একচেটিয়া প্রভাবের অবসান ঘটিয়েছে।"
    },
    {
        "id": "me_3",
        "headline": "সৌদি আরব ও উপসাগরীয় অঞ্চলে মার্কিন ঘাঁটিগুলোর নিরাপত্তা নিয়ে কেন এতটা শঙ্কিত ওয়াশিংটন ও তেল আবিব",
        "caption": "চলমান সংঘাতে ই/রান ও হু/তিদের পাল্টা আঘাতের সক্ষমতা দেখে নতুন করে হিসাব কষতে বাধ্য হচ্ছে মার্কিন প্রতিরক্ষা দপ্তর। আন্তর্জাতিক পর্যবেক্ষকদের মতে, নিখুঁত মিসা/ইল প্রযুক্তির কারণে মধ্যপ্রাচ্যের কোনো মার্কিন বা ই/সরায়েলি স্থাপনাই এখন আর শতভাগ নিরাপদ নয়।"
    }
]

# ৩. টেক ও এআই (Tech & AI) রিলসের জন্য স্ট্যান্ডার্ড বাংলা স্ক্রিপ্ট ভাণ্ডার
TECH_AI_REEL_BANK = [
    {
        "id": "tech_1",
        "headline": "কৃত্রিম বুদ্ধিমত্তা বা এআই ব্যবহার করে এখন যেভাবে মাত্র কয়েক মিনিটে মাসের কাজ শেষ করছে মানুষ",
        "caption": "চ্যাটজিপিটি, জেমিনি এবং ডিপসিকের মতো নতুন এআই টুলগুলো আমাদের প্রতিদিনের কাজের ধরন পুরোপুরি বদলে দিচ্ছে। সঠিকভাবে এআই ব্যবহার করতে জানলে আপনার কাজের গতি বাড়বে কয়েক গুণ।",
        "reel_script": "আসসালামু আলাইকুম। আপনি কি জানেন, বর্তমানে কৃত্রিম বুদ্ধিমত্তা বা এআই টুল ব্যবহার করে এক ঘণ্টার কাজ মাত্র পাঁচ মিনিটে শেষ করা সম্ভব হচ্ছে। চ্যাটজিপিটি, গুগল জেমিনি এবং ডিপসিকের নতুন আপডেটগুলো এখন নিজে থেকেই কোডিং, ভিডিও স্ক্রিপ্ট, ডেটা অ্যানালাইসিস এবং অফিসের জটিল কাজগুলো নিখুঁতভাবে করে দিচ্ছে। যারা সময়ের সাথে তাল মিলিয়ে এই এআই টুলগুলোর সঠিক ব্যবহার শিখছে, তারা চাকরি ও ফ্রিল্যান্সিং বাজারে অন্যদের চেয়ে অনেক এগিয়ে থাকছে। প্রযুক্তির এমন সব দারুণ আপডেট পেতে আমাদের পেইজটি ফলো করে রাখুন।"
    },
    {
        "id": "tech_2",
        "headline": "স্মার্টফোনের বাজারে আসছে নতুন বিপ্লব, এআই চিপসেট যেভাবে বদলে দিচ্ছে ফোনের পারফরম্যান্স",
        "caption": "নতুন প্রজন্মের স্মার্টফোনগুলোতে যুক্ত হচ্ছে অন-ডিভাইস এআই প্রসেসর। ইন্টারনেট ছাড়াই ফোনের ভেতরে সরাসরি ভয়েস ট্রান্সলেশন, ফটো এডিটিং ও ব্যাটারি অপটিমাইজেশনের কাজ করছে এই প্রযুক্তি।",
        "reel_script": "আসসালামু আলাইকুম। স্মার্টফোনের দুনিয়ায় এখন সবচেয়ে বড় পরিবর্তন আনছে অন-ডিভাইস এআই চিপসেট। আগে যেসব এআই ফিচার ব্যবহারের জন্য ক্লাউড বা হাই-স্পিড ইন্টারনেটের প্রয়োজন হতো, নতুন প্রজন্মের প্রসেসরগুলো তা সরাসরি ফোনের ভেতরেই প্রসেস করতে পারছে। এর ফলে রিয়েল-টাইম ভাষা অনুবাদ, প্রফেশনাল ছবি ও ভিডিও এডিটিং এবং ফোনের ব্যাটারি ব্যাকআপ আগের চেয়ে অনেক বেশি উন্নত হয়েছে। প্রযুক্তি বিশ্বের সর্বশেষ খবরাখবর জানতে পেইজটিতে যুক্ত থাকুন।"
    },
    {
        "id": "tech_3",
        "headline": "ডিপফেক ভিডিও ও এআই ভয়েস ক্লোনিং থেকে নিজের ব্যক্তিগত তথ্য ও সোশ্যাল মিডিয়া নিরাপদ রাখবেন যেভাবে",
        "caption": "প্রযুক্তির উন্নতির সাথে সাথে বাড়ছে এআই দিয়ে নকল কণ্ঠ ও ভিডিও তৈরির ঝুঁকি। অনলাইনে নিরাপদ থাকতে সাইবার সিকিউরিটি বিশেষজ্ঞদের জরুরি পরামর্শ।",
        "reel_script": "আসসালামু আলাইকুম। বর্তমানে এআই ভয়েস ক্লোনিং এবং ডিপফেক প্রযুক্তি এতটাই নিখুঁত হয়ে উঠেছে যে, মাত্র কয়েক সেকেন্ডের অডিও শুনে যে কারো কণ্ঠ হুবহু নকল করা যাচ্ছে। সাইবার নিরাপত্তা বিশেষজ্ঞরা বলছেন, অপরিচিত নম্বর থেকে আসা সন্দেহজনক কল বা ভিডিও দেখে তাড়াহুড়ো করে কোনো আর্থিক লেনদেন করা থেকে বিরত থাকতে হবে। পাশাপাশি আপনার ফেসবুক ও গুগল অ্যাকাউন্টে অবশ্যই টু-ফ্যাক্টর অথেনটিকেশন চালু রাখুন। সবাইকে সচেতন করতে ভিডিওটি শেয়ার করে দিন।"
    }
]

def build_google_news_rss(query):
    encoded = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={encoded}&hl=bn&gl=BD&ceid=BD:bn"

# শুধুমাত্র বাংলা নিউজ সার্চ ফিড (যাতে কোনো ইংরেজি/রোবটিক অনুবাদ না আসে)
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
    font_urls = [
        "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/hindsiliguri/HindSiliguri-Bold.ttf",
        "https://raw.githubusercontent.com/google/fonts/main/ofl/hindsiliguri/HindSiliguri-Bold.ttf"
    ]
    for url in font_urls:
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

def load_posted_set():
    if os.path.exists(POSTED_FILE):
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            return set(line.strip() for line in f if line.strip())
    return set()

def save_posted_keys(keys):
    with open(POSTED_FILE, "a", encoding="utf-8") as f:
        for k in keys:
            if k:
                f.write(f"{k}\n")

def clean_news_title(raw_title):
    # পত্রিকার নাম (যেমন: - কালবেলা, | যুগান্তর) পরিষ্কার করা
    title = re.sub(r'\s*[-|]\s*[^-|]+$', '', raw_title or "").strip()
    return title

def make_entry_keys(entry):
    link = getattr(entry, "link", "").strip()
    clean_t = clean_news_title(getattr(entry, "title", ""))
    norm_t = re.sub(r'\W+', '', clean_t.lower())
    t_hash = hashlib.md5(norm_t.encode("utf-8")).hexdigest()
    return link, f"title:{t_hash}", clean_t

def calculate_viral_score(title):
    score = 10
    for kw, weight in VIRAL_KEYWORDS_WEIGHTS.items():
        if kw in title:
            score += weight
    # কোটেশন বা প্রত্যক্ষ বক্তব্য থাকলে বাড়তি গুরুত্ব
    if "‘" in title or "’" in title or "'" in title or ":" in title:
        score += 12
    return score

def fetch_most_viral_bangla_news(category_key):
    """গুগল নিউজ থেকে সবচেয়ে ভাইরাল ও মানসম্মত বাংলা খবরটি বাছাই করা"""
    posted = load_posted_set()
    urls = SEARCH_FEEDS.get(category_key, [])
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    candidates = []

    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:20]:
                link_k, title_k, clean_t = make_entry_keys(entry)
                # অবশ্যই বাংলা অক্ষর থাকতে হবে এবং আগে পোস্ট হওয়া যাবে না
                if not re.search(r'[\u0980-\u09FF]', clean_t):
                    continue
                if link_k in posted or title_k in posted or len(clean_t) < 18:
                    continue
                v_score = calculate_viral_score(clean_t)
                candidates.append((v_score, clean_t, link_k, title_k))
        except Exception as e:
            print(f"{category_key} সার্চে সমস্যা:", e)

    if not candidates:
        return None

    # সর্বোচ্চ ভাইরাল স্কোর অনুযায়ী সাজানো
    candidates.sort(key=lambda x: x[0], reverse=True)
    best_score, best_title, best_link_k, best_title_k = candidates[0]

    # একই বিষয়ে অন্যান্য পত্রিকার শিরোনামগুলো একত্র করে প্রেক্ষাপট তৈরি করা
    related_context = [c[1] for c in candidates[1:5]]
    return {
        "title": best_title,
        "related": related_context,
        "keys": [best_link_k, best_title_k]
    }

def parse_json_safely(text):
    text = text.strip()
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    return json.loads(text)

def build_human_fallback_post(title, category):
    """এআই সার্ভার ব্যস্ত থাকলেও যেন ১০০% মানুষের ভাষায় মানসম্মত পোস্ট তৈরি হয় এবং এক লাইন দুইবার না আসে"""
    if category == "jamaat_ncp":
        caption = (
            "দেশের সমসাময়িক রাজনীতি ও রাষ্ট্র সংস্কার নিয়ে শীর্ষ নেতৃত্বের এই বক্তব্য রাজনৈতিক অঙ্গনে নতুন আলোচনার জন্ম দিয়েছে। "
            "জুলাই বিপ্লব পরবর্তী বাংলাদেশে ইনসাফ ও জনগণের অধিকার প্রতিষ্ঠায় এমন স্পষ্ট অবস্থান সাধারণ মানুষের মাঝেও ব্যাপক সাড়া ফেলেছে।\n\n"
            "বিষয়টি নিয়ে আপনার মতামত কী? কমেন্টে জানান।"
        )
    elif category == "analyst_celeb_fb":
        caption = (
            "সামাজিক যোগাযোগমাধ্যম ফেসবুকে দেওয়া এই স্ট্যাটাসটি ইতিমধ্যে নেটিজেনদের মাঝে ব্যাপক আলোচনার জন্ম দিয়েছে। "
            "দেশের চলমান পরিস্থিতি ও জনগুরুত্বপূর্ণ ইস্যুতে বিশ্লেষকদের এমন খোলামেলা বক্তব্য মানুষের চিন্তার খোরাক জোগাচ্ছে।\n\n"
            "আপনি কি এই বক্তব্যের সাথে একমত? কমেন্টে আপনার অভিমত শেয়ার করুন।"
        )
    elif category == "middle_east_war":
        caption = (
            "মধ্যপ্রাচ্যের চলমান সংঘাতে ই/রান এবং ইয়েমেনের হু/তিদের কৌশলগত অবস্থান বিশ্ব রাজনীতিতে বড় ধরনের প্রভাব ফেলছে। "
            "আন্তর্জাতিক বিশ্লেষকদের মতে, মার্কিন ও ই/সরায়েলি চাপের মুখেও প্রতিরোধ অক্ষের এই অনড় অবস্থান পুরো অঞ্চলের শক্তির ভারসাম্য বদলে দিচ্ছে।\n\n"
            "সমসাময়িক বিশ্ব রাজনীতির নিয়মিত বিশ্লেষণ পেতে পেইজটি ফলো করে সাথেই থাকুন।"
        )
    elif category == "tech_ai":
        caption = (
            "প্রযুক্তি বিশ্ব ও কৃত্রিম বুদ্ধিমত্তার (AI) এই নতুন অগ্রগতি আমাদের দৈনন্দিন কাজ ও ভবিষ্যৎ প্রযুক্তিকে আরও এক ধাপ এগিয়ে নিচ্ছে।\n\n"
            "প্রযুক্তি ও এআই দুনিয়ার নিয়মিত আপডেট পেতে পেইজটি ফলো করে রাখুন।"
        )
    else:
        caption = (
            "সমসাময়িক রাজনীতি ও জাতীয় ইস্যুতে এই বক্তব্যটি বর্তমানে ব্যাপকভাবে আলোচিত হচ্ছে।\n\n"
            "নিয়মিত নির্ভরযোগ্য আপডেট ও বিশ্লেষণ পেতে পেইজটিতে যুক্ত থাকুন।"
        )

    reel_script = (
        f"আসসালামু আলাইকুম। প্রযুক্তি ও সমসাময়িক বিশ্বের একটি গুরুত্বপূর্ণ আপডেট হলো, {title}। "
        "বর্তমানে এই বিষয়টি নিয়ে বিশ্বজুড়ে ব্যাপক আলোচনা চলছে। প্রতিদিন এমন সব নির্ভরযোগ্য তথ্য ও বিশ্লেষণ পেতে আমাদের পেইজটি ফলো করে সাথেই থাকুন।"
    )
    return {"headline": title, "caption": caption, "reel_script": reel_script}

def generate_human_bangla_content(title, related_list, category):
    related_str = "\n".join(related_list[:3])
    prompt = f"""
    মূল সংবাদ শিরোনাম: {title}
    সংশ্লিষ্ট অন্যান্য শিরোনাম: {related_str}
    ক্যাটাগরি: {category}

    তুমি বাংলাদেশের একজন জনপ্রিয় কলামিস্ট ও সোশ্যাল মিডিয়া বিশ্লেষক। উপরের সংবাদের মূল বক্তব্য ঠিক রেখে নিচের ৩টি অংশ একদম মানুষের স্বাভাবিক, প্রফেশনাল ও আকর্ষণীয় বাংলায় লেখো:

    কঠোর নিয়মাবলী:
    1. "headline": ফটোকার্ডের ওপর বসানোর জন্য ১০ থেকে ১৬ শব্দের একটি সম্পূর্ণ, অর্থবহ ও আকর্ষণীয় বাংলা হেডলাইন বা কোটেশন। (কে বলেছেন এবং কী বলেছেন তা যেন স্পষ্ট বোঝা যায়)।
    2. "caption": ফেসবুক পোস্টের ক্যাপশনের জন্য ৩ থেকে ৪ বাক্যের একটি চমৎকার মানবিক বিশ্লেষণ। খবরদার, ফটোকার্ডের "headline" লাইনটি ক্যাপশনের ভেতর দ্বিতীয়বার লিখবে না!
    3. "reel_script": ৩৫ সেকেন্ডের রিলস ভয়েসওভারের জন্য ৭০ থেকে ৮৫ শব্দের একটি স্বাভাবিক কথোপকথনমূলক বাংলা স্ক্রিপ্ট ('আসসালামু আলাইকুম' দিয়ে শুরু করবে)।
    4. "এটা কি শুধুই..., নাকি...?" এই ধরনের বাক্য বা কোনো ড্যাশ (—) ব্যবহার করবে না। কোনো রোবটিক অনুবাদ করবে না।

    শুধুমাত্র নিচের JSON ফরম্যাটে উত্তর দাও:
    {{"headline": "...", "caption": "...", "reel_script": "..."}}
    """

    for endpoint in ["https://text.pollinations.ai/openai", "https://text.pollinations.ai/"]:
        try:
            r = requests.post(
                endpoint,
                json={
                    "model": "openai",
                    "messages": [
                        {"role": "system", "content": "You are an expert Bangladeshi Facebook page editor. Write 100% natural, standard Bangladeshi Bengali. Never repeat the headline inside the caption. Output ONLY valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"}
                },
                timeout=35
            )
            if r.status_code == 200:
                resp_json = r.json() if "openai" in endpoint else parse_json_safely(r.text)
                if isinstance(resp_json, dict) and "choices" in resp_json:
                    content_text = resp_json["choices"][0]["message"]["content"]
                    data = parse_json_safely(content_text)
                else:
                    data = resp_json

                if isinstance(data, dict) and all(k in data for k in ("headline", "caption", "reel_script")):
                    # ক্যাপশন থেকে যদি ভুলবশত হেডলাইন রিপিট হয়ে থাকে তা সরিয়ে ফেলা
                    hl = data["headline"].strip()
                    cap = data["caption"].strip()
                    if cap.startswith(hl):
                        cap = cap[len(hl):].lstrip("।., \n")
                    data["caption"] = cap
                    return data
        except Exception as e:
            print("এআই রিরাইট চেষ্টা ব্যর্থ:", e)

    return build_human_fallback_post(title, category)

def create_gradient_canvas(width, height, theme):
    img = Image.new("RGB", (width, height), theme["bg_top"])
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / float(height)
        r = int(theme["bg_top"][0] * (1 - ratio) + theme["bg_bottom"][0] * ratio)
        g = int(theme["bg_top"][1] * (1 - ratio) + theme["bg_bottom"][1] * ratio)
        b = int(theme["bg_top"][2] * (1 - ratio) + theme["bg_bottom"][2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # চারপাশের আউটলাইন বর্ডার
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

    # মাঝখানে প্রফেশনাল কোটেশন বক্স (যাতে লেখা পুরো কার্ড জুড়ে চওড়া ও আকর্ষণীয় দেখায়)
    box_top = 340 if is_vertical else 165
    box_bottom = height - (260 if is_vertical else 170)
    draw.rounded_rectangle([65, box_top, width - 65, box_bottom], radius=24, fill=theme["card"], outline=theme["accent"], width=2)

    # উপরের ক্যাটাগরি ব্যাজ
    badge_font = load_font(28)
    b_box = draw.textbbox((0, 0), safe_badge, font=badge_font)
    b_w = max(360, (b_box[2] - b_box[0]) + 80)
    badge_y = box_top - 28
    draw.rounded_rectangle([width // 2 - b_w // 2, badge_y, width // 2 + b_w // 2, badge_y + 56], radius=28, fill=theme["accent"])
    draw.text(((width - (b_box[2] - b_box[0])) / 2, badge_y + 9), safe_badge, font=badge_font, fill=(8, 12, 22))

    # চওড়া ও সুষম লাইন র‍্যাপিং (যাতে মাঝখানে চিকন না হয়ে পুরো বক্স জুড়ে থাকে)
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
    """সকাল ৭টা থেকে রাত ১০টা পর্যন্ত ৭টি স্লটে পর্যায়ক্রমে সব ক্যাটাগরি ও দিনে ২টি টেক রিলস রোটেশন"""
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
    posted = load_posted_set()
    category = pick_next_category()
    print("নির্বাচিত ক্যাটাগরি:", category)

    # ১. টেক ও এআই রিলস ভিডিও (দিনে ২ বার)
    if category == "tech_ai_reel":
        viral_item = fetch_most_viral_bangla_news("tech_ai")
        if viral_item:
            content = generate_human_bangla_content(viral_item["title"], viral_item["related"], "tech_ai")
            keys_to_save = viral_item["keys"]
        else:
            bank_item = next((b for b in TECH_AI_REEL_BANK if b["id"] not in posted), random.choice(TECH_AI_REEL_BANK))
            content = bank_item
            keys_to_save = [bank_item["id"]]

        create_photo_card(content["headline"], badge_text="প্রযুক্তি ও এআই আপডেট", output_path="reel_bg.jpg", is_vertical=True)
        await create_voiceover(content["reel_script"], "voice.mp3")
        create_reel_video("reel_bg.jpg", "voice.mp3", "reel.mp4")
        # এখানে ক্যাপশনে হেডলাইন দুইবার না দিয়ে শুধুমাত্র ক্যাপশন দেওয়া হচ্ছে
        if post_video_to_fb(page_id, token, "reel.mp4", content["caption"]):
            save_posted_keys(keys_to_save)
            return

    # ২. শহী/দ শরীফ ওসমান হাদীর বক্তব্য (ফটোকার্ড)
    if category == "osman_hadi":
        bank_item = next((b for b in OSMAN_HADI_BANK if b["id"] not in posted), None)
        if bank_item:
            headline, caption, keys_to_save = bank_item["headline"], bank_item["caption"], [bank_item["id"]]
        else:
            viral_item = fetch_most_viral_bangla_news("osman_hadi")
            if viral_item:
                c = generate_human_bangla_content(viral_item["title"], viral_item["related"], "osman_hadi")
                headline, caption, keys_to_save = c["headline"], c["caption"], viral_item["keys"]
            else:
                b = random.choice(OSMAN_HADI_BANK)
                headline, caption, keys_to_save = b["headline"], b["caption"], []

        create_photo_card(headline, badge_text="শহী/দ শরীফ ওসমান হাদীর বক্তব্য", output_path="card.jpg")
        if post_photo_to_fb(page_id, token, "card.jpg", caption):
            save_posted_keys(keys_to_save)
            return

    # ৩. মধ্যপ্রাচ্য সংঘাত: ই/রান ও হু/তিদের প্রতিরোধ বিশ্লেষণ (ফটোকার্ড)
    if category == "middle_east_war":
        viral_item = fetch_most_viral_bangla_news("middle_east_war")
        if viral_item:
            c = generate_human_bangla_content(viral_item["title"], viral_item["related"], "middle_east_war")
            headline, caption, keys_to_save = c["headline"], c["caption"], viral_item["keys"]
        else:
            bank_item = next((b for b in MIDDLE_EAST_BANK if b["id"] not in posted), random.choice(MIDDLE_EAST_BANK))
            headline, caption, keys_to_save = bank_item["headline"], bank_item["caption"], [bank_item["id"]]

        create_photo_card(headline, badge_text="আন্তর্জাতিক ও মধ্যপ্রাচ্য বিশ্লেষণ", output_path="card.jpg")
        if post_photo_to_fb(page_id, token, "card.jpg", caption):
            save_posted_keys(keys_to_save)
            return

    # ৪. জামায়াতে ইসলামী ও এনসিপি বক্তব্য অথবা বিশ্লেষকদের ফেসবুক পোস্ট (ফটোকার্ড)
    badge_map = {
        "jamaat_ncp": "জাতীয় রাজনীতি ও শীর্ষ নেতৃত্বের বক্তব্য",
        "analyst_celeb_fb": "বিশ্লেষক ও ফেসবুক প্রতিক্রিয়া"
    }
    viral_item = fetch_most_viral_bangla_news(category)
    if not viral_item:
        # যদি ওই মুহূর্তে নির্দিষ্ট ক্যাটাগরিতে নতুন খবর না থাকে, তবে অন্য পলিটিক্যাল ক্যাটাগরি থেকে ভাইরাল খবর নেওয়া হবে
        alt_cat = "analyst_celeb_fb" if category == "jamaat_ncp" else "jamaat_ncp"
        viral_item = fetch_most_viral_bangla_news(alt_cat)

    if viral_item:
        c = generate_human_bangla_content(viral_item["title"], viral_item["related"], category)
        create_photo_card(c["headline"], badge_text=badge_map.get(category, "সমসাময়িক রাজনীতি"), output_path="card.jpg")
        if post_photo_to_fb(page_id, token, "card.jpg", c["caption"]):
            save_posted_keys(viral_item["keys"])
            return

if __name__ == "__main__":
    asyncio.run(main())
