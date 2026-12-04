import os
import secrets

from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./dkb.db")

LANGUAGES = {
    "ko": "한국어",
    "zh": "中文",
    "ja": "日本語",
    "en": "English",
    "other": "기타",
}

# 번역 대상 언어 (기타는 영어로 번역)
TRANSLATE_LANGS = {
    "ko": "Korean",
    "zh": "Simplified Chinese",
    "ja": "Japanese",
    "en": "English",
}

GRADES = ["1학년", "2학년", "3학년", "4학년", "대학원", "어학연수", "교환학생"]

STAY_PERIODS = {
    "under6": "6개월 이하",
    "6to12": "6개월~1년",
    "over12": "1년 이상",
}

HOT_LIKE_THRESHOLD = 10
PAGE_SIZE = 20
