"""AI trend analysis for YouTube Shorts.

Collects public YouTube search results (the Shorts shelf) for a set of Russian
niches, enriches the hottest videos with channel names via oEmbed, aggregates
topics/channels and asks the local Ollama model for a written report.

Everything runs locally. Search pages and oEmbed are the only network calls;
no API keys and no YouTube login are required.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from .config import DATA_DIR, settings
from .hashtags import build_hashtags, clean_name, make_tag, topic_formats
from .i18n import is_en, tr

REPORT_FILE = DATA_DIR / "trends_report.json"
PERIOD_DAYS = 120

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}
HEADERS_EN = {
    **HEADERS,
    "Accept-Language": "en-US,en;q=0.9",
}


def _headers() -> dict:
    return HEADERS_EN if is_en() else HEADERS


def _lang_suffix() -> str:
    """YouTube search locale: Russian market by default, US in English mode."""
    return "&hl=en&gl=US" if is_en() else "&hl=ru&gl=RU"

DEFAULT_QUERIES = [
    "смешные моменты", "приколы", "реакции стримеров", "летсплей",
    "стрим", "Minecraft", "Brawl Stars", "Counter-Strike", "Dota 2",
    "футбол", "бокс", "MMA", "готовка", "рецепты", "лайфхаки",
    "психология", "саморазвитие", "мотивация", "бизнес", "финансы",
    "нейросети", "технологии", "животные", "коты", "путешествия",
    "влог", "фитнес", "музыка", "аниме", "мемы", "подкаст",
    "интервью", "история", "наука", "кино", "сериалы", "авто",
    "красота", "макияж", "отношения", "учёба",
]

# Long-form formats that actually contain speech and are fun to cut into
# shorts. Mixed with the best-performing niches when collecting sources.
SOURCE_FORMAT_QUERIES = [
    "подкаст", "интервью", "стрим", "реакция", "влог", "летсплей",
]

# Extra query tails for a user-supplied topic. A game name alone finds Shorts,
# but streams and long videos surface better with a format word attached.
TOPIC_SOURCE_SUFFIXES = ["стрим", "геймплей", "хайлайты", "прохождение", "прямой эфир"]
TOPIC_SOURCE_SUFFIXES_EN = ["stream", "gameplay", "highlights", "walkthrough", "live"]

SOURCE_HARD_BAD = (
    "для детей", "детск", "мульт", "сборник", "все серии", "караоке",
    "lyrics", "фонограмма", "аудиокнига", "сказк",
)
SOURCE_MEDIA_BAD = (
    "сериал", "фильм", "трейлер", "клип", "песн", "музык", "хиты",
    "music", "remix", "микс", "album",
)
SOURCE_GOOD = (
    "подкаст", "интервью", "стрим", "влог", "реакц", "летсплей",
    "разговор", "шоу", "дебат", "обзор", "разбор", "геймплей",
    "челлендж", "мнение", "истори", "коммент", "отвеча", "вопрос",
)

GENERIC_TAGS = {
    "shorts", "short", "шортс", "шорт", "reels", "reel", "tiktok", "тикток",
    "fyp", "foryou", "foryoupage", "длявас", "рекомендации", "реки",
    "viral", "видео", "youtube", "ютуб", "тренд", "trend", "подпишись",
    "лайк", "likes", "subscribe", "рекомендация", "хочуврек", "врек",
    "shortsfeed", "новое", "премьера", "shortvideo", "shortsvideo",
}

TAG_ALIASES = {
    "мем": "мемы", "meme": "мемы", "memes": "мемы", "мемчик": "мемы",
    "прикол": "юмор", "приколы": "юмор", "смешное": "юмор", "смех": "юмор",
    "funny": "юмор", "юмор": "юмор", "humor": "юмор",
    "котик": "коты", "котики": "коты", "кот": "коты", "кошка": "коты",
    "кошки": "коты", "cat": "коты", "cats": "коты", "котёнок": "коты",
    "котенок": "коты",
    "anime": "аниме", "аниме": "аниме",
    "рецепт": "рецепты", "recipe": "рецепты", "recipes": "рецепты",
    "cooking": "готовка", "готовка": "готовка", "еда": "готовка",
    "motivation": "мотивация", "мотивация": "мотивация",
    "travel": "путешествия", "путешествие": "путешествия",
    "fitness": "фитнес", "фитнес": "фитнес", "спорт": "фитнес",
    "gaming": "игры", "game": "игры", "games": "игры", "игры": "игры",
    "animals": "животные", "животные": "животные", "животное": "животные",
    "football": "футбол", "soccer": "футбол", "футбол": "футбол",
    "music": "музыка", "музыка": "музыка",
    "business": "бизнес", "бизнес": "бизнес",
    "finance": "финансы", "финансы": "финансы", "деньги": "финансы",
    "ai": "нейросети", "ии": "нейросети", "нейросети": "нейросети",
    "нейросеть": "нейросети", "нейронки": "нейросети",
    "психология": "психология", "psychology": "психология",
    "лайфхак": "лайфхаки", "лайфхаки": "лайфхаки", "lifehack": "лайфхаки",
    "путешествия": "путешествия", "влог": "влог", "vlog": "влог",
    "макияж": "макияж", "красота": "красота", "beauty": "красота",
    "танцы": "танцы", "dance": "танцы",
    "авто": "авто", "car": "авто", "cars": "авто",
    "кино": "кино", "movie": "кино", "фильм": "кино",
    "сериал": "сериалы", "сериалы": "сериалы", "series": "сериалы",
    "наука": "наука", "science": "наука",
    "история": "история", "history": "история",
    "учёба": "учёба", "учеба": "учёба", "study": "учёба",
    "отношения": "отношения", "relationships": "отношения",
}

# ----------------------------------------------------------------------
# English market data used when app_language == "en".
DEFAULT_QUERIES_EN = [
    "funny moments", "pranks", "streamer reactions", "lets play",
    "livestream", "Minecraft", "Brawl Stars", "Counter-Strike", "Dota 2",
    "football", "boxing", "MMA", "cooking", "recipes", "life hacks",
    "psychology", "self improvement", "motivation", "business", "finance",
    "AI", "technology", "animals", "cats", "travel",
    "vlog", "fitness", "music", "anime", "memes", "podcast",
    "interview", "history", "science", "movies", "series", "cars",
    "beauty", "makeup", "relationships", "study",
]

SOURCE_FORMAT_QUERIES_EN = [
    "podcast", "interview", "livestream", "reaction", "vlog", "lets play",
]

SOURCE_HARD_BAD_EN = (
    "for kids", "kids", "cartoon", "compilation", "all episodes", "karaoke",
    "lyrics", "audiobook", "fairy tale", "nursery",
)
SOURCE_MEDIA_BAD_EN = (
    "series", "movie", "trailer", "music video", "song", "music", "hits",
    "remix", "mix", "album",
)
SOURCE_GOOD_EN = (
    "podcast", "interview", "stream", "vlog", "reaction", "lets play",
    "talk", "show", "debate", "review", "breakdown", "gameplay",
    "challenge", "opinion", "story", "comment", "answering", "question",
)

GENERIC_TAGS_EN = {
    "shorts", "short", "reels", "reel", "tiktok", "fyp", "foryou",
    "foryoupage", "viral", "video", "youtube", "trend", "trending",
    "subscribe", "like", "likes", "shortsfeed", "new", "premiere",
    "shortvideo", "shortsvideo", "recommendations", "recommended",
}

TAG_ALIASES_EN = {
    "meme": "memes", "memes": "memes", "memesdaily": "memes",
    "funny": "humor", "humor": "humor", "comedy": "humor", "lol": "humor",
    "cat": "cats", "cats": "cats", "kitten": "cats", "kittens": "cats",
    "anime": "anime",
    "recipe": "recipes", "recipes": "recipes", "cooking": "cooking",
    "food": "cooking", "baking": "cooking",
    "motivation": "motivation", "mindset": "motivation",
    "travel": "travel", "traveling": "travel", "travelling": "travel",
    "fitness": "fitness", "workout": "fitness", "gym": "fitness", "sport": "fitness",
    "gaming": "gaming", "game": "gaming", "games": "gaming", "gamer": "gaming",
    "animals": "animals", "animal": "animals", "pets": "animals",
    "football": "football", "soccer": "football", "nfl": "football",
    "music": "music", "song": "music",
    "business": "business", "entrepreneur": "business",
    "finance": "finance", "money": "finance", "investing": "finance",
    "ai": "ai", "artificialintelligence": "ai", "chatgpt": "ai",
    "psychology": "psychology", "mentalhealth": "psychology",
    "lifehack": "lifehacks", "lifehacks": "lifehacks", "hacks": "lifehacks",
    "vlog": "vlog", "vlogging": "vlog",
    "makeup": "makeup", "beauty": "beauty", "skincare": "beauty",
    "dance": "dance", "dancing": "dance",
    "car": "cars", "cars": "cars", "automotive": "cars",
    "movie": "movies", "movies": "movies", "film": "movies", "cinema": "movies",
    "series": "series", "tvshow": "series", "netflix": "series",
    "science": "science", "history": "history", "study": "study",
    "relationships": "relationships", "dating": "relationships",
    "technology": "technology", "tech": "technology", "gadgets": "technology",
}


def _default_queries() -> list[str]:
    return DEFAULT_QUERIES_EN if is_en() else DEFAULT_QUERIES


def _source_format_queries() -> list[str]:
    return SOURCE_FORMAT_QUERIES_EN if is_en() else SOURCE_FORMAT_QUERIES


def _topic_source_suffixes() -> list[str]:
    return TOPIC_SOURCE_SUFFIXES_EN if is_en() else TOPIC_SOURCE_SUFFIXES


def _clamp_period(value: Any, default: int) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(365, days))


def _source_words() -> tuple:
    if is_en():
        return SOURCE_HARD_BAD_EN, SOURCE_MEDIA_BAD_EN, SOURCE_GOOD_EN
    return SOURCE_HARD_BAD, SOURCE_MEDIA_BAD, SOURCE_GOOD


class _Canceled(Exception):
    pass


# ----------------------------------------------------------------------
# parsing helpers
def _parse_views(text: str) -> int:
    text = (text or "").replace("\xa0", " ").replace("\u202f", " ")
    m = re.search(r"([\d\s.,]+)\s*(млн|тыс|тысяч|million|thousand|k|m)?", text, re.I)
    if not m:
        return 0
    num = m.group(1).replace(" ", "").replace(",", ".")
    try:
        value = float(num)
    except ValueError:
        return 0
    unit = (m.group(2) or "").lower()
    if unit in ("млн", "million", "m"):
        value *= 1_000_000
    elif unit in ("тыс", "тысяч", "thousand", "k"):
        value *= 1_000
    return int(value)


_AGE_UNIT = (
    r"минут(?:ы|у)?|мин|час(?:а|ов)?|ч|дн(?:я|ей)?|день|дня|недел(?:я|и|ь)?|нед|"
    r"месяц(?:а|ев)?|мес|год(?:а)?|лет|г\.|л\.|"
    r"minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|"
    r"mo|m|h|d|w|y"
)


def _age_unit_hours(n: int, unit: str) -> float:
    u = (unit or "").lower()
    if u.startswith("мин") or u in ("m", "min", "mins", "minute", "minutes"):
        return n / 60
    if u.startswith("час") or u in ("ч", "h", "hr", "hrs", "hour", "hours"):
        return float(n)
    if u.startswith("дн") or u in ("день", "дня", "d", "day", "days"):
        return n * 24.0
    if u.startswith("нед") or u in ("w", "week", "weeks"):
        return n * 24 * 7
    if u.startswith("мес") or u in ("mo", "month", "months"):
        return n * 24 * 30
    return n * 24 * 365


def _parse_age_hours(text: str) -> float | None:
    s = (text or "").lower()
    if "только что" in s or "just now" in s:
        return 0.0
    if "позавчера" in s:
        return 48.0
    if "вчера" in s:
        return 24.0
    # First look for an explicit relative date ("9h ago", "1 day ago",
    # "2 недели назад"). This also covers short English YouTube abbreviations
    # such as h/d/w/mo/y without confusing them with view counts like "1.2m".
    m = re.search(
        r"(\d+)\s*(" + _AGE_UNIT + r")\s*\.?\s*(?:ago|назад)",
        s,
    )
    if m:
        return _age_unit_hours(int(m.group(1)), m.group(2))
    # Fallback for age strings without "ago"/"назад": full words and safe
    # abbreviations only, so numbers inside "1.2m views" are not misread.
    m = re.search(
        r"(\d+)\s*(минут(?:ы|у)?|мин|час(?:а|ов)?|ч|дн(?:я|ей)?|день|дня|"
        r"недел(?:я|и|ь)?|нед|месяц(?:а|ев)?|мес|год(?:а)?|лет|г\.|л\.|"
        r"minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|mo|yr|yrs)",
        s,
    )
    if not m:
        return None
    return _age_unit_hours(int(m.group(1)), m.group(2))


def _extract_shorts(html: str) -> list[dict]:
    """Find all shortsLockupViewModel JSON objects in a YouTube search page."""
    out: list[dict] = []
    for m in re.finditer(r'"shortsLockupViewModel":\{', html):
        start = m.end() - 1
        depth = 0
        in_str = False
        esc = False
        end = None
        for i in range(start, min(len(html), start + 30000)):
            ch = html[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if not end:
            continue
        try:
            obj = json.loads(html[start:end])
        except Exception:
            continue

        endpoint = (
            ((obj.get("onTap") or {}).get("innertubeCommand") or {})
            .get("reelWatchEndpoint") or {}
        )
        vid = endpoint.get("videoId") or (obj.get("entityId") or "").replace(
            "shorts-shelf-item-", ""
        )
        if not vid:
            continue
        title = (
            ((obj.get("overlayMetadata") or {}).get("primaryText") or {}).get("content")
            or ""
        )
        secondary = (
            ((obj.get("overlayMetadata") or {}).get("secondaryText") or {}).get("content")
            or ""
        )
        thumb = ""
        thumbs = (endpoint.get("thumbnail") or {}).get("thumbnails") or []
        if thumbs:
            thumb = thumbs[0].get("url") or ""
        out.append(
            {
                "id": vid,
                "title": title.strip(),
                "views": _parse_views(secondary),
                "age_hours": _parse_age_hours(secondary),
                "sub": secondary,
                "thumb": thumb or f"https://i.ytimg.com/vi/{vid}/frame0.jpg",
            }
        )
    return out


def _has_cyrillic(text: str) -> bool:
    return any("\u0400" <= ch <= "\u04FF" for ch in (text or ""))


def _topic_tag(name: str) -> str:
    """A safe ``#tag`` for prose; never empty because a topic is already valid."""
    lang = "en" if is_en() else "ru"
    return make_tag(name, lang) or ("#Shorts" if lang == "en" else "#шортс")


def _has_latin(text: str) -> bool:
    return any(("a" <= ch <= "z") or ("A" <= ch <= "Z") for ch in (text or ""))


def _clean_tags(title: str) -> list[str]:
    generic = GENERIC_TAGS_EN if is_en() else GENERIC_TAGS
    aliases = TAG_ALIASES_EN if is_en() else TAG_ALIASES
    lang = "en" if is_en() else "ru"
    tags: list[str] = []
    for raw in re.findall(r"#([\w\u0400-\u04FF]+)", title or ""):
        tag = raw.lower().strip("_")
        if len(tag) < 3 or tag in generic:
            continue
        tag = aliases.get(tag, tag)
        clean = clean_name(tag, lang)
        if clean and clean not in tags:
            tags.append(clean)
    return tags


def _human_views(value: int) -> str:
    if is_en():
        if value >= 1_000_000_000:
            return f"{value / 1_000_000_000:.1f}B"
        if value >= 1_000_000:
            return f"{value / 1_000_000:.1f}M"
        if value >= 1_000:
            return f"{value / 1_000:.0f}K"
        return str(value)
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.1f}".replace(".", ",") + " млрд"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".replace(".", ",") + " млн"
    if value >= 1_000:
        return f"{value / 1_000:.0f} тыс"
    return str(value)


def _short(text: str, limit: int = 2) -> list[str]:
    seen: list[str] = []
    for item in text:
        item = (item or "").strip()
        if item and item not in seen:
            seen.append(item)
        if len(seen) >= limit:
            break
    return seen


def _pretty_title(text: str, limit: int = 90) -> str:
    """Readable title for prose: raw Shorts titles are often a wall of tags."""
    raw = (text or "").strip()
    clean = re.sub(r"#[\w\u0400-\u04FF]+", " ", raw)
    clean = re.sub(r"\s+", " ", clean).strip(" -–—|,.;:")
    if not clean:
        clean = raw
    if len(clean) > limit:
        clean = clean[:limit].rstrip(" ,.;:-") + "…"
    return clean


# ----------------------------------------------------------------------
# collection and aggregation
def _fetch_query(query: str, week: bool = False) -> list[dict]:
    # EgQIAxgB = Shorts (<4 min) + uploaded this week; EgIYAQ== = Shorts only.
    sp = "EgQIAxgB" if week else "EgIYAQ%3D%3D"
    url = (
        "https://www.youtube.com/results?search_query="
        + urllib.parse.quote(query)
        + "&sp=" + sp + _lang_suffix()
    )
    for attempt in range(2):
        try:
            r = httpx.get(url, headers=_headers(), timeout=25, follow_redirects=True)
            if r.status_code in (429, 500, 502, 503) and attempt == 0:
                time.sleep(0.8)
                continue
            r.raise_for_status()
            return _extract_shorts(r.text)
        except Exception:
            if attempt == 0:
                time.sleep(0.5)
                continue
            return []
    return []


def _parse_duration(text: str) -> int | None:
    parts = (text or "").strip().split(":")
    if len(parts) < 2 or not all(p.isdigit() for p in parts):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds


def _extract_long_videos(html: str) -> list[dict]:
    """Find regular (long-form) videos in a YouTube search page."""
    out: list[dict] = []
    seen: set[str] = set()
    for m in re.finditer(r'"videoRenderer":\{', html):
        start = m.end() - 1
        depth = 0
        in_str = False
        esc = False
        end = None
        for i in range(start, min(len(html), start + 80000)):
            ch = html[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if not end:
            continue
        try:
            obj = json.loads(html[start:end])
        except Exception:
            continue

        vid = obj.get("videoId")
        if not vid or vid in seen:
            continue
        length = ((obj.get("lengthText") or {}).get("simpleText") or "").strip()
        duration = _parse_duration(length)
        # Long enough to cut into several shorts, but skip multi-hour archives.
        if not duration or duration < 360 or duration > 6 * 3600:
            continue
        title = "".join(r.get("text") or "" for r in ((obj.get("title") or {}).get("runs") or []))
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            continue

        runs = (
            ((obj.get("longBylineText") or {}).get("runs") or [])
            or ((obj.get("ownerText") or {}).get("runs") or [])
        )
        channel = (runs[0].get("text") or "").strip() if runs else ""
        channel_url = ""
        if runs:
            try:
                channel_url = (
                    runs[0].get("navigationEndpoint", {})
                    .get("commandMetadata", {})
                    .get("webCommandMetadata", {})
                    .get("url", "")
                )
            except Exception:
                channel_url = ""
        if channel_url.startswith("/"):
            channel_url = "https://www.youtube.com" + channel_url

        thumbs = ((obj.get("thumbnail") or {}).get("thumbnails") or [])
        thumb = ""
        if thumbs:
            best = max(
                thumbs,
                key=lambda t: (t.get("width") or 0) * (t.get("height") or 0),
            )
            thumb = best.get("url") or ""
        if not thumb:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

        views_text = ((obj.get("viewCountText") or {}).get("simpleText") or "")
        if not views_text:
            views_text = " ".join(
                r.get("text") or ""
                for r in ((obj.get("viewCountText") or {}).get("runs") or [])
            )
        published = ((obj.get("publishedTimeText") or {}).get("simpleText") or "").strip()

        seen.add(vid)
        out.append(
            {
                "id": vid,
                "title": title,
                "channel": channel,
                "channel_url": channel_url,
                "duration": duration,
                "views": _parse_views(views_text),
                "age_hours": _parse_age_hours(published),
                "thumb": thumb,
            }
        )
    return out


def _fetch_long_videos(query: str, week: bool = False) -> list[dict]:
    url = (
        "https://www.youtube.com/results?search_query="
        + urllib.parse.quote(query)
        + ("&sp=EgIIAw%3D%3D" if week else "")
        + _lang_suffix()
    )
    for attempt in range(2):
        try:
            r = httpx.get(url, headers=_headers(), timeout=25, follow_redirects=True)
            if r.status_code in (429, 500, 502, 503) and attempt == 0:
                time.sleep(0.8)
                continue
            r.raise_for_status()
            return _extract_long_videos(r.text)
        except Exception:
            if attempt == 0:
                time.sleep(0.5)
                continue
            return []
    return []


def _source_is_bad(v: dict) -> bool:
    """Kids' cartoons, compilations and lyrics are poor material for cutting."""
    hard_bad, _media_bad, _good = _source_words()
    text = f"{v.get('title') or ''} {v.get('channel') or ''}".lower()
    return any(word in text for word in hard_bad)


def _source_score(v: dict) -> float:
    hard_bad, media_bad, good = _source_words()
    views = float(v.get("views") or 0)
    age_days = (v.get("age_hours") or PERIOD_DAYS * 24) / 24
    duration = v.get("duration") or 0
    if duration < 600:
        factor = 0.7
    elif duration <= 3600:
        factor = 1.0
    elif duration <= 7200:
        factor = 0.85
    else:
        factor = 0.65
    text = f"{v.get('title') or ''} {v.get('channel') or ''}".lower()
    if any(word in text for word in hard_bad):
        factor *= 0.05
    if any(word in text for word in media_bad):
        factor *= 0.2
    if any(word in text for word in good):
        factor *= 1.3
    if is_en():
        if not _has_latin(v.get("title") or ""):
            factor *= 0.5
    elif not _has_cyrillic(v.get("title") or ""):
        factor *= 0.5
    return views * factor / (1 + age_days / 60)


def _parse_iso_duration(text: str) -> int | None:
    m = re.fullmatch(
        r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",
        (text or "").strip(),
    )
    if not m:
        return None
    days, hours, minutes, seconds = (int(x or 0) for x in m.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _fetch_author(video_id: str) -> tuple[str, str | None, str | None]:
    try:
        r = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            headers=_headers(),
            timeout=12,
        )
        if r.status_code == 200:
            data = r.json()
            name = re.sub(r"\s+", " ", data.get("author_name") or "").strip()
            return video_id, name or None, data.get("author_url")
    except Exception:
        pass
    return video_id, None, None


class TrendAnalyzer:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._custom = False
        self._topics: list[str] = []
        self._topic = ""
        self._period_days = PERIOD_DAYS
        self.state: dict[str, Any] = {
            "status": "idle",
            "stage": "idle",
            "message": tr("Готов к анализу", "Ready to analyze"),
            "progress": 0.0,
            "error": None,
            "started_at": None,
            "finished_at": None,
            "stats": {"videos": 0, "recent": 0, "queries": 0, "channels": 0, "sources": 0},
            "topic": "",
            "period_days": PERIOD_DAYS,
            "custom": False,
            "report": None,
        }
        self._load()

    # ------------------------------------------------------------------
    def _load(self) -> None:
        if not REPORT_FILE.exists():
            return
        try:
            report = json.loads(REPORT_FILE.read_text(encoding="utf-8"))
        except Exception:
            return
        if isinstance(report, dict) and report.get("stats"):
            self.state.update(
                status="done",
                stage="done",
                message=tr("Последний отчёт", "Latest report"),
                progress=1.0,
                finished_at=report.get("generated_at"),
                stats=report.get("stats") or self.state["stats"],
                report=report,
            )

    def _save(self, report: dict) -> None:
        try:
            tmp = REPORT_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(REPORT_FILE)
        except Exception:
            pass

    def _set(self, **fields: Any) -> None:
        with self._lock:
            self.state.update(fields)

    def _stats(self, **fields: Any) -> None:
        with self._lock:
            stats = dict(self.state.get("stats") or {})
            stats.update(fields)
            self.state["stats"] = stats

    def snapshot(self) -> dict:
        with self._lock:
            data = dict(self.state)
            data["running"] = self.state["status"] == "running"
            data["model"] = settings.get("ollama_model") or "qwen3.5:2b"
            return data

    # ------------------------------------------------------------------
    def start(self, queries: list[str] | None = None,
              period_days: int | None = None) -> dict:
        requested = list(dict.fromkeys(
            str(q).strip() for q in (queries or []) if str(q).strip()
        ))[:6]
        custom = bool(requested)
        chosen = requested or _default_queries()
        period = _clamp_period(period_days, 7) if custom else PERIOD_DAYS
        topic = ", ".join(requested)
        with self._lock:
            if self.state["status"] == "running":
                return self.snapshot()
            self._custom = custom
            self._topics = requested
            self._topic = topic
            self._period_days = period
            self._cancel.clear()
            self.state.update(
                status="running",
                stage="collect",
                message=(
                    tr(f"Ищем популярные ролики по теме: {topic}…",
                       f"Searching popular videos for: {topic}…")
                    if custom else
                    tr("Собираем Shorts из выдачи YouTube…",
                       "Collecting Shorts from YouTube search…")
                ),
                progress=0.02,
                error=None,
                started_at=time.time(),
                finished_at=None,
                stats={"videos": 0, "recent": 0, "queries": 0, "channels": 0, "sources": 0},
                topic=topic,
                period_days=period,
                custom=custom,
            )
        self._thread = threading.Thread(target=self._run, args=(chosen,), daemon=True)
        self._thread.start()
        return self.snapshot()

    def _period(self) -> int:
        return int(getattr(self, "_period_days", PERIOD_DAYS) or PERIOD_DAYS)

    def _topic_source_queries(self) -> list[str]:
        out: list[str] = []
        for topic in self._topics:
            for suffix in _topic_source_suffixes():
                q = f"{topic} {suffix}".strip()
                if q and q not in out:
                    out.append(q)
        return out

    def cancel(self) -> dict:
        with self._lock:
            if self.state["status"] == "running":
                self.state.update(message=tr("Останавливаем анализ…", "Stopping analysis…"), stage="cancel")
        self._cancel.set()
        return self.snapshot()

    # ------------------------------------------------------------------
    def _run(self, queries: list[str]) -> None:
        try:
            report = self._analyze(queries)
            self._save(report)
            self._set(
                status="done",
                stage="done",
                message=tr("Отчёт готов", "Report ready"),
                progress=1.0,
                finished_at=report.get("generated_at") or time.time(),
                stats=report.get("stats") or {},
                report=report,
                error=None,
            )
        except _Canceled:
            stats = self._saved_stats() or {
                "videos": 0, "recent": 0, "queries": 0, "channels": 0, "sources": 0
            }
            self._set(
                status="canceled",
                stage="cancel",
                message=tr("Анализ отменён", "Analysis canceled"),
                finished_at=time.time(),
                stats=stats,
                progress=1.0 if self.state.get("report") else 0.0,
            )
        except Exception as exc:  # pragma: no cover - defensive
            stats = self._saved_stats() or {
                "videos": 0, "recent": 0, "queries": 0, "channels": 0, "sources": 0
            }
            self._set(
                status="error",
                stage="error",
                message=tr("Не удалось собрать отчёт", "Could not build the report"),
                error=str(exc),
                finished_at=time.time(),
                stats=stats,
            )

    def _saved_stats(self) -> dict:
        with self._lock:
            report = self.state.get("report") or {}
            return dict(report.get("stats") or {})

    # ------------------------------------------------------------------
    def _analyze(self, queries: list[str]) -> dict:
        videos = self._collect(queries)
        if not videos:
            raise RuntimeError(tr(
                "YouTube не вернул Shorts. Проверь интернет или попробуй ещё раз.",
                "YouTube returned no Shorts. Check your connection or try again.",
            ))
        self._check_cancel()
        self._set(stage="enrich", message=tr("Определяем каналы и авторов…",
                                            "Detecting channels and creators…"), progress=0.62)
        enriched = self._enrich(videos)
        self._check_cancel()
        self._set(stage="aggregate", message=tr("Считаем темы и каналы…",
                                               "Counting topics and channels…"), progress=0.78)
        data = self._aggregate(videos, enriched, queries)
        self._check_cancel()
        source_queries = self._pick_source_queries(data, queries)
        sources = self._collect_sources(source_queries)
        if len(sources) < 3:
            self._set(
                stage="sources",
                message=tr("YouTube ограничил выдачу — подбираем видео через API…",
                           "YouTube limited the results — selecting videos via the API…"),
                progress=0.85,
            )
            seen = {s["id"] for s in sources}
            for item in self._api_sources(source_queries):
                if item["id"] not in seen:
                    sources.append(item)
                    seen.add(item["id"])
            sources = sorted(sources, key=_source_score, reverse=True)[:14]
        if len(sources) < 3 and not self._custom:
            with self._lock:
                prev = (self.state.get("report") or {}).get("sources") or []
            seen = {s.get("id") for s in sources}
            sources.extend(s for s in prev if s.get("id") not in seen)
            sources = sources[:14]
        data["sources"] = sources
        data["stats"]["sources"] = len(sources)
        self._stats(sources=len(sources))
        self._check_cancel()
        self._set(stage="llm", message=tr("Пишем отчёт локальной моделью…",
                                         "Writing the report with the local model…"), progress=0.86)
        summary, analysis = self._write_report(data)
        self._check_cancel()
        self._set(message=tr("Собираем финальный отчёт…", "Assembling the final report…"), progress=0.98)
        generated_at = time.time()
        report = {
            "generated_at": generated_at,
            "period_days": self._period(),
            "topic": self._topic,
            "custom": bool(self._custom),
            "stats": data["stats"],
            "summary": summary,
            "analysis": analysis,
            "topics": data["topics"],
            "creators": data["creators"],
            "videos": data["videos"],
            "sources": data["sources"],
            "hashtags": data["hashtags"],
            "model": settings.get("ollama_model") or "qwen3.5:2b",
            "llm_ok": data["llm_ok"],
        }
        return report

    # ------------------------------------------------------------------
    def _collect(self, queries: list[str]) -> list[dict]:
        total = len(queries)
        self._stats(queries=total)
        self._set(message=tr(f"Собираем Shorts: 0/{total} запросов",
                             f"Collecting Shorts: 0/{total} queries"), progress=0.05)
        executor = ThreadPoolExecutor(max_workers=8)
        futures = {
            executor.submit(_fetch_query, q, week=self._custom): q for q in queries
        }
        raw: list[dict] = []
        done = 0
        try:
            pending = set(futures)
            while pending:
                self._check_cancel()
                finished, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
                for fut in finished:
                    query = futures[fut]
                    try:
                        rows = fut.result() or []
                    except Exception:
                        rows = []
                    for row in rows:
                        row["query"] = query
                        raw.append(row)
                    done += 1
                    self._stats(videos=len(raw), queries=done)
                    self._set(
                        message=tr(
                            f"Собираем Shorts: {done}/{total} запросов · {len(raw)} роликов",
                            f"Collecting Shorts: {done}/{total} queries · {len(raw)} videos",
                        ),
                        progress=0.05 + 0.52 * (done / max(1, total)),
                    )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        # dedupe: same short may appear in several niches
        merged: dict[str, dict] = {}
        for row in raw:
            vid = row.get("id")
            if not vid:
                continue
            prev = merged.get(vid)
            if not prev:
                merged[vid] = dict(row)
                continue
            prev["views"] = max(prev.get("views") or 0, row.get("views") or 0)
            if prev.get("age_hours") is None and row.get("age_hours") is not None:
                prev["age_hours"] = row["age_hours"]
            if not prev.get("sub") and row.get("sub"):
                prev["sub"] = row["sub"]

        videos = list(merged.values())
        # Keep the market matching the interface language: Cyrillic titles for
        # the Russian version, Latin titles for the English one. A custom topic
        # is language-neutral (e.g. "Fortnite"), so it must not be filtered.
        if not self._custom:
            if is_en():
                local = [v for v in videos if not _has_cyrillic(v.get("title") or "")]
            else:
                local = [v for v in videos if _has_cyrillic(v.get("title") or "")]
            if len(local) >= 40:
                videos = local
        # A topic search is explicitly about the last N days: prefer fresh
        # results and drop older ones whenever enough fresh videos remain.
        if self._custom:
            cut = self._period() * 24
            # The custom search uses YouTube's "uploaded this week" filter, so
            # a missing date still means the video belongs to the period.
            fresh = [
                v for v in videos
                if v.get("age_hours") is None or v["age_hours"] <= cut
            ]
            if len(fresh) >= 5:
                videos = fresh
            videos.sort(
                key=lambda v: (
                    v.get("age_hours") is None or v["age_hours"] <= cut,
                    v.get("views") or 0,
                ),
                reverse=True,
            )
        else:
            videos.sort(key=lambda v: (v.get("views") or 0), reverse=True)
        self._stats(videos=len(videos))
        if not videos:
            raise RuntimeError(tr("YouTube не вернул Shorts. Попробуй ещё раз чуть позже.",
                                  "YouTube returned no Shorts. Try again a little later."))
        return videos

    def _enrich(self, videos: list[dict]) -> dict[str, tuple[str | None, str | None]]:
        """Fetch author names for the hottest recent videos via oEmbed."""
        recent = [
            v for v in videos
            if v.get("age_hours") is not None and v["age_hours"] <= PERIOD_DAYS * 24
        ]
        if len(recent) < 40:
            recent = [
                v for v in videos
                if v.get("age_hours") is not None and v["age_hours"] <= 365 * 24
            ]
        pool = recent or videos

        def score(v: dict) -> float:
            age_days = (v.get("age_hours") or PERIOD_DAYS * 24) / 24
            return (v.get("views") or 0) / (1 + age_days / 30)

        picked = sorted(pool, key=score, reverse=True)[:80]
        self._set(
            message=tr(f"Определяем каналы: 0/{len(picked)}",
                       f"Detecting channels: 0/{len(picked)}"),
            progress=0.63,
        )
        executor = ThreadPoolExecutor(max_workers=10)
        futures = {executor.submit(_fetch_author, v["id"]): v["id"] for v in picked}
        authors: dict[str, tuple[str | None, str | None]] = {}
        done = 0
        try:
            pending = set(futures)
            while pending:
                self._check_cancel()
                finished, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
                for fut in finished:
                    try:
                        vid, author, url = fut.result()
                    except Exception:
                        continue
                    authors[vid] = (author, url)
                    done += 1
                    if done % 4 == 0 or done == len(picked):
                        self._stats(channels=len({a for a, _ in authors.values() if a}))
                        self._set(
                            message=tr(f"Определяем каналы: {done}/{len(picked)}",
                                       f"Detecting channels: {done}/{len(picked)}"),
                            progress=0.63 + 0.14 * (done / max(1, len(picked))),
                        )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return authors

    def _pick_source_queries(self, data: dict, fallback: list[str]) -> list[str]:
        """Choose the niches that performed best, so long-video suggestions
        stay aligned with the Shorts that are actually getting views."""
        if self._custom:
            # Everything must stay on the chosen game/topic: no generic
            # podcast/reaction niches, just the topic plus stream-like formats.
            return self._topic_source_queries()[:10]
        perf: dict[str, float] = {}
        for v in data.get("videos") or []:
            q = (v.get("query") or "").strip()
            if q:
                perf[q] = perf.get(q, 0.0) + float(v.get("views") or 0)
        ranked = [q for q, _ in sorted(perf.items(), key=lambda kv: kv[1], reverse=True)]
        for q in fallback:
            q = (q or "").strip()
            if q and q not in ranked:
                ranked.append(q)
        # Mix the hottest niches with speech-driven long-form formats: podcasts,
        # interviews, streams, reactions etc. are much better raw material for
        # cutting than music compilations or kids' cartoons.
        out = ranked[:4]
        for q in _source_format_queries():
            if q not in out:
                out.append(q)
        return out[:8]

    def _collect_sources(self, queries: list[str]) -> list[dict]:
        """Pick long-form videos that are worth downloading and cutting up."""
        if not queries:
            return []
        total = len(queries)
        self._set(stage="sources", message=tr(f"Ищем длинные видео: 0/{total}",
                                             f"Finding long videos: 0/{total}"), progress=0.80)
        executor = ThreadPoolExecutor(max_workers=6)
        futures = {
            executor.submit(_fetch_long_videos, q, week=self._custom): q
            for q in queries
        }
        merged: dict[str, dict] = {}
        done = 0
        try:
            pending = set(futures)
            while pending:
                self._check_cancel()
                finished, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
                for fut in finished:
                    try:
                        rows = fut.result() or []
                    except Exception:
                        rows = []
                    query = futures[fut]
                    for row in rows:
                        prev = merged.get(row["id"])
                        if not prev:
                            row["query"] = query
                            merged[row["id"]] = row
                        else:
                            prev["views"] = max(prev.get("views") or 0, row.get("views") or 0)
                    done += 1
                    self._set(
                        message=tr(f"Ищем длинные видео: {done}/{total} · {len(merged)} найдено",
                                   f"Finding long videos: {done}/{total} · {len(merged)} found"),
                        progress=0.80 + 0.05 * (done / max(1, total)),
                    )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        candidates = [v for v in merged.values() if not _source_is_bad(v)]
        fresh_cut = self._period() * 24 if self._custom else 365 * 24
        fresh = [
            v
            for v in candidates
            if v.get("age_hours") is None or v["age_hours"] <= fresh_cut
        ]
        if len(fresh) >= 5:
            candidates = fresh
        if len(candidates) < 3:
            candidates = list(merged.values())
        out = []
        for v in sorted(candidates, key=_source_score, reverse=True)[:14]:
            out.append(
                {
                    "id": v["id"],
                    "title": v.get("title") or "",
                    "channel": v.get("channel") or "",
                    "channel_url": v.get("channel_url") or "",
                    "url": f"https://www.youtube.com/watch?v={v['id']}",
                    "duration": v.get("duration") or 0,
                    "views": v.get("views") or 0,
                    "age_hours": v.get("age_hours"),
                    "thumb": v.get("thumb") or f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg",
                    "query": v.get("query") or "",
                }
            )
        return out

    def _api_sources(self, queries: list[str]) -> list[dict]:
        """Fallback when YouTube blocks HTML search: use the official Data API.

        Only runs when the scraped list is empty, so the daily upload quota is
        barely affected (a search costs 100 units).
        """
        try:
            from . import youtube

            service = youtube._service()
        except Exception:
            return []
        out: list[dict] = []
        now = time.time()
        if self._custom:
            ordered = list(dict.fromkeys(q for q in queries if q))
        else:
            ordered = [q for q in _source_format_queries() if q]
            ordered += [q for q in queries if q not in ordered]
        lookback = self._period() if self._custom else 365
        passes: list[str | None] = [
            datetime.fromtimestamp(now - lookback * 24 * 3600, timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
        ]
        if not self._custom:
            passes.append(None)
        for published_after in passes:
            if len(out) >= 3:
                break
            for query in ordered[:5]:
                self._check_cancel()
                params: dict[str, Any] = dict(
                    part="snippet",
                    q=query,
                    type="video",
                    videoDuration="medium",
                    maxResults=15,
                    order="viewCount",
                    regionCode="US" if is_en() else "RU",
                    relevanceLanguage="en" if is_en() else "ru",
                )
                if published_after:
                    params["publishedAfter"] = published_after
                try:
                    search = service.search().list(**params).execute()
                except Exception:
                    continue
                ids = [
                    (item.get("id") or {}).get("videoId")
                    for item in (search.get("items") or [])
                ]
                ids = [vid for vid in ids if vid]
                if not ids:
                    continue
                try:
                    resp = (
                        service.videos()
                        .list(part="snippet,contentDetails,statistics", id=",".join(ids))
                        .execute()
                    )
                except Exception:
                    continue
                for item in resp.get("items") or []:
                    vid = item.get("id")
                    snippet = item.get("snippet") or {}
                    details = item.get("contentDetails") or {}
                    stats = item.get("statistics") or {}
                    duration = _parse_iso_duration(details.get("duration") or "")
                    if not vid or not duration or duration < 360 or duration > 6 * 3600:
                        continue
                    published = snippet.get("publishedAt") or ""
                    age_hours = None
                    if published:
                        try:
                            dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
                            age_hours = max(0.0, (now - dt.timestamp()) / 3600)
                        except Exception:
                            age_hours = None
                    thumbs = snippet.get("thumbnails") or {}
                    thumb = (
                        (thumbs.get("high") or {}).get("url")
                        or (thumbs.get("medium") or {}).get("url")
                        or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                    )
                    channel_id = snippet.get("channelId") or ""
                    out.append(
                        {
                            "id": vid,
                            "title": snippet.get("title") or "",
                            "channel": snippet.get("channelTitle") or "",
                            "channel_url": (
                                f"https://www.youtube.com/channel/{channel_id}"
                                if channel_id
                                else ""
                            ),
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "duration": duration,
                            "views": int(stats.get("viewCount") or 0),
                            "age_hours": age_hours,
                            "thumb": thumb,
                            "query": query,
                        }
                    )
        merged: dict[str, dict] = {}
        for item in out:
            if _source_is_bad(item):
                continue
            merged.setdefault(item["id"], item)
        items = list(merged.values())
        if is_en():
            local = [v for v in items if not _has_cyrillic(v.get("title") or "")]
        else:
            local = [v for v in items if _has_cyrillic(v.get("title") or "")]
        if len(local) >= 5:
            items = local
        return sorted(items, key=_source_score, reverse=True)[:14]

    # ------------------------------------------------------------------
    def _aggregate(
        self,
        videos: list[dict],
        authors: dict[str, tuple[str | None, str | None]],
        queries: list[str],
    ) -> dict:
        now = time.time()
        recent_cut = self._period() * 24
        recent = [
            v for v in videos
            if (self._custom and v.get("age_hours") is None)
            or (v.get("age_hours") is not None and v["age_hours"] <= recent_cut)
        ]
        if not self._custom and len(recent) < 60:
            recent = [
                v for v in videos
                if v.get("age_hours") is not None and v["age_hours"] <= 365 * 24
            ]
        if not recent:
            recent = videos

        # ---------------- topics ----------------
        topics: dict[str, dict] = {}
        for v in videos:
            for tag in _clean_tags(v.get("title") or ""):
                item = topics.setdefault(
                    tag,
                    {"name": tag, "count": 0, "recent": 0, "views": 0, "examples": []},
                )
                item["count"] += 1
                item["views"] += v.get("views") or 0
                if v.get("age_hours") is not None and v["age_hours"] <= recent_cut:
                    item["recent"] += 1
                item["examples"].append((v.get("views") or 0, v.get("title") or ""))
        topic_list = []
        for item in topics.values():
            if item["count"] < 2:
                continue
            item["examples"].sort(reverse=True)
            item["examples"] = _short([t for _, t in item["examples"]], 3)
            if item["recent"] >= 25 and item["views"] >= 20_000_000:
                item["potential"] = tr("высокий", "high")
            elif item["recent"] >= 8 or item["views"] >= 5_000_000:
                item["potential"] = tr("средний", "medium")
            else:
                item["potential"] = tr("низкий", "low")
            item["why"] = tr(
                f"{item['recent']} свежих роликов и {_human_views(item['views'])} "
                "просмотров: тема регулярно попадает в Shorts-полку.",
                f"{item['recent']} fresh videos and {_human_views(item['views'])} "
                "views: the topic keeps hitting the Shorts shelf.",
            )
            topic_list.append(item)
        topic_list.sort(key=lambda t: (t["recent"], t["views"]), reverse=True)
        topic_list = topic_list[:8]
        if self._custom and self._topics:
            by_name = {t["name"].lower(): t for t in topic_list}
            extra = []
            total_views = sum(int(v.get("views") or 0) for v in videos)
            examples = _short([
                v.get("title") or ""
                for v in sorted(videos, key=lambda x: x.get("views") or 0, reverse=True)
            ], 3)
            for name in self._topics:
                hit = by_name.get(name.lower())
                if hit:
                    hit["name"] = name
                    continue
                extra.append({
                    "name": name,
                    "count": len(videos),
                    "recent": len(recent),
                    "views": total_views,
                    "examples": examples,
                    "potential": tr("высокий", "high") if len(videos) >= 3 else tr("средний", "medium"),
                    "why": tr(
                        f"Тема запроса: {len(recent)} свежих роликов за {self._period()} дней и "
                        f"{_human_views(total_views)} просмотров.",
                        f"Requested topic: {len(recent)} fresh videos in the last "
                        f"{self._period()} days and {_human_views(total_views)} views.",
                    ),
                })
            if extra:
                topic_list = (extra + topic_list)[:8]

        # ---------------- creators ----------------
        channels: dict[str, dict] = {}
        for v in recent:
            author, url = authors.get(v["id"], (None, None))
            if not author:
                continue
            item = channels.setdefault(
                author,
                {"name": author, "url": url, "videos": 0, "views": 0,
                 "best_views": 0, "best_title": "", "age_hours": None},
            )
            item["videos"] += 1
            item["views"] += v.get("views") or 0
            if (v.get("views") or 0) >= item["best_views"]:
                item["best_views"] = v.get("views") or 0
                item["best_title"] = v.get("title") or ""
            if v.get("age_hours") is not None:
                if item["age_hours"] is None or v["age_hours"] < item["age_hours"]:
                    item["age_hours"] = v["age_hours"]
        creator_list = sorted(
            channels.values(),
            key=lambda c: (c["views"], c["best_views"]),
            reverse=True,
        )[:12]
        for item in creator_list:
            item["title"] = item.pop("best_title")
            item["best"] = item.pop("best_views")

        # ---------------- fresh hits ----------------
        pool = [v for v in recent if (v.get("views") or 0) >= 50_000] or recent

        def hot(v: dict) -> float:
            fallback_days = self._period() if self._custom else PERIOD_DAYS
            age_days = (v.get("age_hours") or fallback_days * 24) / 24
            return (v.get("views") or 0) / (1 + age_days / 30)

        hot_videos = sorted(pool, key=hot, reverse=True)[:18]
        video_list = []
        for v in hot_videos:
            author, url = authors.get(v["id"], (None, None))
            video_list.append(
                {
                    "id": v["id"],
                    "title": v.get("title") or "",
                    "views": v.get("views") or 0,
                    "age_hours": v.get("age_hours"),
                    "thumb": v.get("thumb") or f"https://i.ytimg.com/vi/{v['id']}/frame0.jpg",
                    "url": f"https://www.youtube.com/shorts/{v['id']}",
                    "channel": author or "",
                    "channel_url": url or "",
                    "query": v.get("query") or "",
                }
            )

        lang = "en" if is_en() else "ru"
        seeds = ([self._topic] if self._topic else []) + [t["name"] for t in topic_list]
        hashtags: list[str] = []
        for tag in (build_hashtags(seeds, lang=lang, limit=6)
                    + topic_formats(seeds, videos, lang=lang, limit=4)):
            if tag and tag not in hashtags:
                hashtags.append(tag)
        if "#Shorts" not in hashtags:
            hashtags.append("#Shorts")
        stats = {
            "videos": len(videos),
            "recent": len(recent),
            "queries": len(queries),
            "channels": len(channels),
            "topics": len(topic_list),
            "period_days": self._period(),
            "topic": self._topic,
        }
        self._stats(**stats)
        data = {
            "stats": stats,
            "period_days": self._period(),
            "topic": self._topic,
            "custom": bool(self._custom),
            "topics": topic_list,
            "creators": creator_list,
            "videos": video_list,
            "hashtags": hashtags,
            "llm_ok": False,
        }
        self._llm_data = data
        return data

    # ------------------------------------------------------------------
    def _write_report(self, data: dict) -> tuple[str, str]:
        # The factual summary is computed locally: a small local model tends to
        # misread aggregate stats, while the recommendations are exactly what
        # the LLM is good at.
        summary = self._local_summary(data)
        prompt = self._prompt(data)
        text = ""
        try:
            text = self._call_ollama(prompt)
        except _Canceled:
            raise
        except Exception:
            text = ""
        if text:
            data["llm_ok"] = True
            analysis = self._clean_analysis(text, data)
        else:
            data["llm_ok"] = False
            _, analysis = self._fallback_report(data)
        analysis = self._strip_heading(analysis, "Что происходит")
        analysis = self._strip_heading(analysis, "Что выкладывать")
        analysis = self._strip_heading(analysis, "What's happening")
        analysis = self._strip_heading(analysis, "What to post")
        return summary, analysis

    def _local_summary(self, data: dict) -> str:
        stats = data["stats"]
        topics = data["topics"]
        creators = data["creators"]
        videos = data["videos"]
        period = int(data.get("period_days") or PERIOD_DAYS)
        topic = str(data.get("topic") or "").strip()
        if is_en():
            bits = ", ".join(
                f"**{_topic_tag(t['name'])}** ({t['recent']} fresh)" for t in topics[:5]
            )
            if topic:
                lead = (
                    f"Collected **{stats['videos']}** Shorts on **{topic}** in public "
                    f"YouTube search; **{stats['recent']}** of them are from the last "
                    f"{period} days."
                )
            else:
                lead = (
                    f"Collected **{stats['videos']}** Shorts from **{stats['queries']}** "
                    f"niches in public YouTube search; **{stats['recent']}** of them are "
                    f"from the last {period} days."
                )
            lines = [lead]
            if bits:
                lines.append(f"Top topics: {bits}.")
            if creators:
                names = ", ".join(c["name"] for c in creators[:4])
                lines.append(f"Most frequent creators: {names}")
            if videos:
                top = videos[0]
                lines.append(
                    f"Loudest fresh video: “{_pretty_title(top['title'])}” — "
                    f"{_human_views(top['views'])} views."
                )
            lines.append(
                "Views are rounded from public YouTube search: this is a market "
                "snapshot, not one channel's statistics."
            )
            if data.get("sources"):
                lines.append(
                    f"Selected **{len(data['sources'])}** long videos for cutting — "
                    "they are in the “Videos to cut” block."
                )
            return "\n\n".join(lines)
        bits = ", ".join(
            f"**{_topic_tag(t['name'])}** ({t['recent']} свежих)" for t in topics[:5]
        )
        if topic:
            lead = (
                f"По теме **{topic}** за последние {period} дней собрано "
                f"**{stats['videos']}** Shorts в публичной выдаче YouTube; "
                f"**{stats['recent']}** из них — свежие."
            )
        else:
            lead = (
                f"Из публичной выдачи YouTube собрано **{stats['videos']}** Shorts "
                f"из **{stats['queries']}** ниши; **{stats['recent']}** из них — "
                f"за последние {period} дней."
            )
        lines = [lead]
        if bits:
            lines.append(f"В топе: {bits}.")
        if creators:
            names = ", ".join(c["name"] for c in creators[:4])
            lines.append(f"Чаще всего в выборке: {names}")
        if videos:
            top = videos[0]
            lines.append(
                f"Самый громкий свежий ролик: «{_pretty_title(top['title'])}» — "
                f"{_human_views(top['views'])} просмотров."
            )
        lines.append(
            "Просмотры округлены по публичной выдаче YouTube: это срез рынка, "
            "а не статистика одного канала."
        )
        if data.get("sources"):
            lines.append(
                f"Для нарезки подобрано **{len(data['sources'])}** длинных видео — "
                "они в блоке «Видео для нарезки»."
            )
        return "\n\n".join(lines)

    def _strip_heading(self, text: str, title: str) -> str:
        return re.sub(
            rf"^\s*#{{1,3}}\s*{re.escape(title)}\s*\n+", "", (text or "").strip(),
            flags=re.I,
        ).strip()

    def _prompt(self, data: dict) -> str:
        stats = data["stats"]
        period = int(data.get("period_days") or PERIOD_DAYS)
        topic = str(data.get("topic") or "").strip()
        scope_en = (
            f"The data covers the last {period} days for the topic “{topic}”."
            if topic else f"The data covers the last {period} days."
        )
        scope_ru = (
            f"Данные охватывают последние {period} дней по теме «{topic}»."
            if topic else f"Данные охватывают последние {period} дней."
        )
        if is_en():
            topics = [
                {
                    "topic": t["name"],
                    "fresh": t["recent"],
                    "total": t["count"],
                    "views": _human_views(t["views"]),
                    "examples": t["examples"][:2],
                }
                for t in data["topics"][:8]
            ]
            creators = [
                {
                    "channel": c["name"],
                    "videos_in_sample": c["videos"],
                    "total_views": _human_views(c["views"]),
                    "best": _human_views(c["best"]),
                    "example": c["title"][:80],
                }
                for c in data["creators"][:8]
            ]
            videos = [
                {
                    "title": v["title"][:90],
                    "views": _human_views(v["views"]),
                    "days_ago": round((v["age_hours"] or 0) / 24) if v["age_hours"] is not None else None,
                    "channel": v["channel"],
                    "niche": v["query"],
                }
                for v in data["videos"][:18]
            ]
            payload = {
                "videos_collected": stats["videos"],
                "fresh": stats["recent"],
                "niches": stats["queries"],
                "channels": stats["channels"],
                "topic": topic or None,
                "period_days": period,
                "topics": topics,
                "creators": creators,
                "videos": videos,
            }
            return (
                "You are a YouTube Shorts analyst and content strategist for an English-speaking "
                "streamer who cuts long streams into short videos. Below is real data from public "
                "YouTube search for the selected period. Views are rounded.\n\n"
                "Write a detailed Markdown report in English, strictly from this data. "
                + scope_en +
                " Do not write “this month” or “today”. "
                "Do not invent channels, videos or numbers that are not in the list. "
                "Do not restate the statistics — they are already shown separately. Do not use tables.\n\n"
                "Structure (headings are required):\n"
                "## Why it works\n"
                "4–6 bullets: psychology, hook, editing, length, delivery.\n"
                "## What to post\n"
                "6–8 concrete ideas for a clipper: idea, hook for the first 2 seconds, format, "
                "why it will land. Rely on the topics and examples from the data.\n"
                "## 7-day plan\n"
                "7 bullets: day — what to publish.\n"
                "## Hashtags\n"
                "8–10 hashtags separated by spaces, each one or two words.\n\n"
                "DATA:\n"
                + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            )
        topics = [
            {
                "тема": t["name"],
                "свежих": t["recent"],
                "всего": t["count"],
                "просмотры": _human_views(t["views"]),
                "примеры": t["examples"][:2],
            }
            for t in data["topics"][:8]
        ]
        creators = [
            {
                "канал": c["name"],
                "роликов_в_выборке": c["videos"],
                "суммарно": _human_views(c["views"]),
                "лучший": _human_views(c["best"]),
                "пример": c["title"][:80],
            }
            for c in data["creators"][:8]
        ]
        videos = [
            {
                "название": v["title"][:90],
                "просмотры": _human_views(v["views"]),
                "дней_назад": round((v["age_hours"] or 0) / 24) if v["age_hours"] is not None else None,
                "канал": v["channel"],
                "ниша": v["query"],
            }
            for v in data["videos"][:18]
        ]
        payload = {
            "собрано_роликов": stats["videos"],
            "свежих": stats["recent"],
            "ниш": stats["queries"],
            "каналов": stats["channels"],
            "тема": topic or None,
            "дней": period,
            "темы": topics,
            "каналы": creators,
            "видео": videos,
        }
        return (
            "Ты — аналитик YouTube Shorts и контент-стратег для русскоязычного стримера, "
            "который делает нарезки и короткие видео. Ниже реальные данные публичной выдачи "
            "YouTube за выбранный период. Просмотры округлены.\n\n"
            "Напиши подробный отчёт на русском в Markdown, строго по этим данным. "
            + scope_ru +
            " Не пиши «в этом месяце» или «сегодня». "
            "Не придумывай каналы, ролики и цифры, которых нет в списке. "
            "Не пересказывай статистику — она уже показана отдельно. Не используй таблицы.\n\n"
            "Структура (заголовки обязательно):\n"
            "## Почему это работает\n"
            "4–6 пунктов: психология, хук, монтаж, длина, подача.\n"
            "## Что выкладывать\n"
            "6–8 конкретных идей для нарезчика: идея, хук первых 2 секунд, формат, "
            "почему зайдёт. Опирайся на темы и примеры из данных.\n"
            "## План на 7 дней\n"
            "7 пунктов: день — что публиковать.\n"
            "## Хештеги\n"
            "8–10 хештегов через пробел, каждый — одно или два слова.\n\n"
            "ДАННЫЕ:\n"
            + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        )

    def _call_ollama(self, prompt: str) -> str:
        base = (settings.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
        model = settings.get("ollama_model") or "qwen3.5:2b"
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": True,
            "think": False,
            "options": {"temperature": 0.55, "num_predict": 1800},
        }
        timeout = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
        parts: list[str] = []
        with httpx.Client(timeout=timeout) as client:
            with client.stream("POST", base + "/api/generate", json=payload) as resp:
                if resp.status_code >= 400:
                    resp.raise_for_status()
                for line in resp.iter_lines():
                    self._check_cancel()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except Exception:
                        continue
                    chunk = event.get("response") or ""
                    if chunk:
                        parts.append(chunk)
                        if len(parts) % 12 == 0:
                            self._set(
                                message=tr("Пишем отчёт локальной моделью…",
                                           "Writing the report with the local model…"),
                                progress=min(0.97, 0.86 + len(parts) / 4000),
                            )
                    if event.get("done"):
                        break
        return "".join(parts).strip()

    # ------------------------------------------------------------------
    def _fallback_report(self, data: dict) -> tuple[str, str]:
        stats = data["stats"]
        topics = data["topics"]
        videos = data["videos"]
        period = int(data.get("period_days") or PERIOD_DAYS)
        topic = str(data.get("topic") or "").strip()
        if is_en():
            names = ", ".join(_topic_tag(t["name"]) for t in topics[:4]) or "various topics"
            if topic:
                lead = (
                    f"Over the last {period} days I collected **{stats['videos']}** "
                    f"Shorts on **{topic}** in public YouTube search. "
                    f"Top topics: {names}. "
                )
            else:
                lead = (
                    f"Over the last {period} days I collected **{stats['videos']}** "
                    f"English-language Shorts from **{stats['queries']}** niches. "
                    f"Top topics: {names}. "
                )
            if videos:
                top = videos[0]
                lead += (
                    f"Loudest fresh video: “{_pretty_title(top['title'], 80)}” — "
                    f"{_human_views(top['views'])} views."
                )
            summary = "## What's happening\n" + lead + "\n\n### Why it works\n"
            summary += (
                "- A short hook in the first 1–2 seconds decides whether the viewer stays or swipes.\n"
                "- Hits often promise a quick result, an emotion or an unexpected twist.\n"
                "- One video = one idea: no long intros and no extra context.\n"
                "- A vertical frame, a close-up and readable subtitles hold attention.\n"
            )
            if not data.get("llm_ok"):
                summary += (
                    "\n_The local model was unavailable, so below is an automatic "
                    "summary of the collected data._\n"
                )

            analysis = "## What to post\n"
            templates = [
                ("Reaction to a hit", "take the most popular video from the top and react to it"),
                ("Your own take on the format", "repeat the hit's mechanic, but with your face and context"),
                ("Clip from a stream", "pick a moment where the emotion matches the top topic"),
                ("Breakdown / before-after", "show the result in 15–20 seconds without filler"),
                ("Roundup", "3 examples on the topic with quick cuts"),
                ("Challenge", "try to repeat the top format and show your reaction"),
            ]
            for i, (title, idea) in enumerate(templates, 1):
                topic = topics[(i - 1) % len(topics)] if topics else None
                tag = _topic_tag(topic["name"]) if topic else "Shorts"
                example = f" Inspiration example: “{topic['examples'][0][:70]}”." if topic and topic["examples"] else ""
                analysis += (
                    f"{i}. **{title}** ({tag}) — {idea}. "
                    f"Hook: the first line/frame immediately promises emotion.{example}\n"
                )
            analysis += "\n## 7-day plan\n"
            for day in range(1, 8):
                topic = topics[(day - 1) % len(topics)] if topics else None
                tag = _topic_tag(topic["name"]) if topic else "Shorts"
                analysis += f"- **Day {day}** — a video on {tag}: one hook, one idea, 20–35 seconds.\n"
            analysis += "\n## Hashtags\n" + " ".join(data["hashtags"] or ["#Shorts"]) + "\n"
            return summary, analysis

        names = ", ".join(_topic_tag(t["name"]) for t in topics[:4]) or "разные темы"
        if topic:
            lead = (
                f"По теме **{topic}** за последние {period} дней собрано "
                f"**{stats['videos']}** Shorts в публичной выдаче YouTube. "
                f"В топе — {names}. "
            )
        else:
            lead = (
                f"За последние {period} дней собрано **{stats['videos']}** русскоязычных "
                f"Shorts из **{stats['queries']}** ниш. В топе — {names}. "
            )
        if videos:
            top = videos[0]
            lead += (
                f"Самый громкий свежий ролик: «{_pretty_title(top['title'], 80)}» — "
                f"{_human_views(top['views'])} просмотров."
            )
        summary = "## Что происходит\n" + lead + "\n\n### Почему это работает\n"
        summary += (
            "- Короткий хук в первые 1–2 секунды решает, останется зритель или свайпнет.\n"
            "- Хиты часто обещают быстрый результат, эмоцию или неожиданный поворот.\n"
            "- Один ролик = одна мысль: без длинных вступлений и лишнего контекста.\n"
            "- Вертикальный кадр, крупный план и читаемые субтитры удерживают внимание.\n"
        )
        if not data.get("llm_ok"):
            summary += (
                "\n_Локальная модель была недоступна, поэтому ниже — автоматическая "
                "сводка по собранным данным._\n"
            )

        analysis = "## Что выкладывать\n"
        templates = [
            ("Реакция на хит", "возьми самый популярный ролик из топа и отреагируй на него"),
            ("Своя версия формата", "повтори механику хита, но со своим лицом и контекстом"),
            ("Нарезка из стрима", "выбери момент, где эмоция совпадает с топовой темой"),
            ("Разбор/до-после", "покажи результат за 15–20 секунд без лишних слов"),
            ("Подборка", "3 примера по теме с быстрым переключением"),
            ("Челлендж", "попробуй повторить формат из топа и покажи реакцию"),
        ]
        for i, (title, idea) in enumerate(templates, 1):
            topic = topics[(i - 1) % len(topics)] if topics else None
            tag = _topic_tag(topic["name"]) if topic else "Shorts"
            example = f" Пример для вдохновения: «{topic['examples'][0][:70]}»." if topic and topic["examples"] else ""
            analysis += (
                f"{i}. **{title}** ({tag}) — {idea}. "
                f"Хук: первая фраза/кадр сразу обещает эмоцию.{example}\n"
            )
        analysis += "\n## План на 7 дней\n"
        for day in range(1, 8):
            topic = topics[(day - 1) % len(topics)] if topics else None
            tag = _topic_tag(topic["name"]) if topic else "Shorts"
            analysis += f"- **День {day}** — ролик в теме {tag}: один хук, один смысл, 20–35 секунд.\n"
        analysis += "\n## Хештеги\n" + " ".join(data["hashtags"] or ["#шортс"]) + "\n"
        return summary, analysis

    def _clean_analysis(self, analysis: str, data: dict) -> str:
        """Keep the LLM's ideas but always finish with a complete, real
        hashtag block and a 7-day plan (small models often truncate these)."""
        text = analysis.strip()
        # Cut off the model's plan/hashtags anywhere they start: it may run out
        # of tokens mid-sentence, and leaving a half-written day 7 looks broken.
        text = re.split(r"#{1,3}\s*(?:Хештеги|Hashtags)", text, flags=re.I)[0].rstrip()
        text = re.split(r"#{1,3}\s*(?:План(?:\s+на\s+7\s+дней)?|7[- ]day\s+plan)", text,
                        flags=re.I)[0].rstrip()
        if not re.search(r"#{1,3}\s*(?:Что выкладывать|What to post)", text, re.I):
            return self._fallback_report(data)[1]
        fallback_tags = ["#Shorts"] if is_en() else ["#шортс"]
        tags = " ".join(data["hashtags"] or fallback_tags)
        heading = "## Hashtags" if is_en() else "## Хештеги"
        return text + "\n\n" + self._local_plan(data) + "\n\n" + heading + "\n" + tags

    def _local_plan(self, data: dict) -> str:
        topics = data["topics"]
        if is_en():
            ideas = [
                "a reaction to the loudest video in the topic",
                "your own version of the top format",
                "a clip of a moment with a strong emotion",
                "a “before / after” breakdown in 20 seconds",
                "a roundup of three examples on the topic",
                "a challenge: repeat the top format",
                "weekly recap and the best video",
            ]
            lines = ["## 7-day plan"]
            for day in range(1, 8):
                topic = topics[(day - 1) % len(topics)] if topics else None
                tag = _topic_tag(topic["name"]) if topic else "Shorts"
                idea = ideas[(day - 1) % len(ideas)]
                lines.append(f"- **Day {day}** — {tag}: {idea}, 20–35 seconds.")
            return "\n".join(lines)
        ideas = [
            "реакция на самый громкий ролик темы",
            "своя версия формата из топа",
            "нарезка момента с яркой эмоцией",
            "разбор «до / после» за 20 секунд",
            "подборка трёх примеров по теме",
            "челлендж: повтори формат из топа",
            "итоги недели и лучший ролик",
        ]
        lines = ["## План на 7 дней"]
        for day in range(1, 8):
            topic = topics[(day - 1) % len(topics)] if topics else None
            tag = _topic_tag(topic["name"]) if topic else "Shorts"
            idea = ideas[(day - 1) % len(ideas)]
            lines.append(f"- **День {day}** — {tag}: {idea}, 20–35 секунд.")
        return "\n".join(lines)

    def _split_report(self, text: str) -> tuple[str, str]:
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
            text = re.sub(r"\s*```$", "", text).strip()
        marker = re.search(r"\n#{1,3}\s*(?:Что выкладывать|What to post)", text, re.I)
        if marker:
            return text[: marker.start()].strip(), text[marker.start():].strip()
        # no clear split: keep the first part as the summary and derive ideas
        parts = re.split(r"\n#{1,3}\s+", text, maxsplit=1)
        if len(parts) == 2:
            return parts[0].strip(), "## " + parts[1].strip()
        return text, ""

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise _Canceled


analyzer = TrendAnalyzer()
