"""Clean, on-topic hashtags shared by trends and clip metadata.

The previous builder simply removed spaces from a phrase, so a list like
``["fortnite", "gaming gameplay infinite mode world first"]`` turned into one
unreadable ``#fortnitegaminggameplayinfinitemodeworldfirst``. This module keeps
every tag short: at most two meaningful words, no filler, no wrong alphabet.
"""
from __future__ import annotations

import re

_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+")
_CYR_RE = re.compile(r"[А-Яа-яЁё]")
_LAT_RE = re.compile(r"[A-Za-z]")

MAX_TAG_LEN = 30

# Function words: never part of a hashtag.
STOP = {
    "be", "is", "of", "to", "in", "on", "at", "by", "as", "or", "if",
    "we", "he", "she", "it", "my", "me", "us", "do", "did", "does",
    "been", "being",
    "the", "and", "for", "that", "this", "with", "you", "your", "are", "was",
    "were", "have", "has", "had", "not", "but", "from", "they", "them", "their",
    "there", "here", "what", "when", "where", "which", "who", "will", "would",
    "can", "could", "should", "just", "very", "really", "like", "about", "into",
    "over", "out", "all", "any", "some", "more", "most", "than", "then", "now",
    "also", "how", "why", "get", "got", "one", "two", "its", "it's", "i'm",
    "don't", "you're", "we're", "they're", "isn't", "wasn't", "aren't",
    "that's", "what's", "let's", "going", "know", "think", "actually",
    "basically", "simply", "probably", "maybe", "perhaps", "anyway", "else",
    "even", "ever", "never", "always", "often", "sometimes", "usually",
    "again", "around", "without", "within", "while", "during", "because",
    "since", "though", "although", "however", "therefore", "might", "must",
    "shall", "every", "before", "after", "still", "said", "says", "say",
    "make", "makes", "made", "making", "want", "wants", "need", "needs",
    "keep", "keeps", "take", "takes", "give", "gives", "look", "looks",
    "come", "comes", "went", "first", "last", "next", "good", "best",
    "better", "much", "many", "way", "thing", "things", "something",
    "anything", "nothing", "people", "time", "times", "part", "parts", "lot",
    "right", "well", "back", "down", "only", "other", "another", "same",
    "own", "use", "used", "using", "based", "form", "add", "adds", "added",
    # russian
    "и", "в", "во", "не", "на", "что", "с", "со", "по", "это", "как", "он",
    "она", "они", "мы", "вы", "ты", "я", "но", "да", "нет", "так", "же",
    "ли", "бы", "то", "вот", "все", "всё", "еще", "ещё", "уже", "только",
    "даже", "если", "чтобы", "когда", "где", "там", "тут", "этот", "эта",
    "эти", "тот", "та", "те", "свой", "своя", "свои", "его", "её", "их",
    "наш", "ваш", "мой", "твой", "себе", "себя", "был", "была", "было",
    "были", "быть", "есть", "будет", "можно", "нужно", "надо", "очень",
    "просто", "вообще", "типа", "короче", "такой", "такая", "такие",
    "которые", "который", "которая", "которое", "потому", "поэтому",
    "значит", "конечно", "ладно", "окей", "ок", "ага", "ой", "ах", "эм",
    "мм", "ну", "блин", "кажется", "например", "почему", "зачем", "разве",
    "будто", "почти", "через", "после", "перед", "между", "также", "теперь",
    "сегодня", "вчера", "завтра", "сейчас", "потом", "снова", "опять",
    "здесь", "делает", "делают", "делал", "делать", "сделать", "находит",
    "находят", "найти", "много", "какой", "какая", "какие", "каких", "каким",
    "какими", "кого", "чего", "кому", "чему", "кем", "чем", "этом", "этого",
    "этому", "этим", "этих", "этой", "тех", "тем", "теми", "него", "неё",
    "нее", "нему", "ней", "ним", "ними", "них", "нас", "вас", "меня", "тебя",
    "которых", "которым", "которыми", "которой", "которого", "которому",
    "своих", "своего", "своему", "своей", "своими", "наши", "наших", "ваши",
    "ваших", "буду", "будешь", "хочу", "хочешь", "хочет", "хотим", "хотят",
    "может", "можешь", "можем", "могут", "стал", "стала", "стало", "стали",
    "самый", "самая", "самое", "самые", "самых", "сказано", "поговорим",
    "интересно", "называется", "получается", "нравится", "хочется",
}

# Generic labels: useless alone, allowed only as a suffix to a real topic
# ("Fortnite" + "gameplay" -> #FortniteGameplay).
GENERIC = {
    "shorts", "short", "shortvideo", "shortsvideo", "shortsfeed", "reels",
    "reel", "tiktok", "fyp", "foryou", "foryoupage", "viral", "trend",
    "trending", "video", "videos", "youtube", "subscribe", "like", "likes",
    "watch", "clip", "clips", "stream", "streams", "streaming", "gaming",
    "game", "games", "gameplay", "highlights", "highlight", "funny",
    "moments", "podcast", "interview", "reaction", "vlog", "live", "letsplay",
    "walkthrough", "challenge", "compilation",
    "шортс", "шорт", "видео", "ютуб", "рек", "реки", "рекомендации",
    "рекомендация", "тренд", "тренды", "подписка", "подпишись", "лайк",
    "лайки", "смотри", "клип", "клипы", "нарезка", "стрим", "стримы",
    "игра", "игры", "геймплей", "хайлайты", "моменты", "смешное", "юмор",
    "подкаст", "интервью", "реакция", "влог", "эфир", "прохождение",
    "челлендж", "подборка",
}

# Too vague on their own: a hashtag like #World or #Today says nothing.
VAGUE = {
    "world", "today", "yesterday", "tomorrow", "day", "days", "thing",
    "things", "stuff", "real", "life", "people", "moment", "moments",
    "part", "episode", "channel", "content", "new", "first", "last",
    "best", "top", "one", "two", "time",
    "мир", "день", "сегодня", "вчера", "завтра", "жизнь", "люди", "штука",
    "вещь", "часть", "эпизод", "канал", "контент", "новое", "первый",
    "лучший", "топ", "время",
}

# Suffixes that turn a bare topic into a useful combined tag.
FORMAT_WORDS_EN = ("gameplay", "stream", "highlights", "clips", "live")
FORMAT_WORDS_RU = ("геймплей", "стрим", "хайлайты", "нарезка", "эфир")


def _is_cyrillic(word: str) -> bool:
    return bool(_CYR_RE.search(word))


def _is_latin(word: str) -> bool:
    return bool(_LAT_RE.search(word))


def _script(word: str) -> str:
    return "cyr" if _is_cyrillic(word) else "lat" if _is_latin(word) else "other"


def _words(value: str) -> list[str]:
    return [w for w in _WORD_RE.findall(str(value or "")) if len(w) >= 2 and not w.isdigit()]


def make_tag(candidate: str, lang: str = "ru") -> str:
    """Turn one phrase into a short ``#Hashtag`` or return an empty string."""
    lang = "en" if str(lang).lower() == "en" else "ru"
    raw = str(candidate or "").strip()

    # Already a hashtag: keep a good CamelCase token as it is instead of
    # lowercasing it on the second pass through the pipeline.
    if raw.startswith("#"):
        tokens = _WORD_RE.findall(raw)
        if len(tokens) == 1:
            token = tokens[0]
            low = token.lower()
            if (len(token) < 2 or len(token) > MAX_TAG_LEN or token.isdigit()
                    or low in GENERIC or low in VAGUE or low in STOP):
                return ""
            if _is_cyrillic(token):
                if _is_latin(token) or lang == "en":
                    return ""
                return "#" + token.lower()
            if token.isupper() and len(token) <= 4:
                return "#" + token
            parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+", token)
            if not parts:
                return ""
            fixed = "".join(p[:1].upper() + p[1:].lower() for p in parts)
            return "#" + fixed

    words = []
    for word in _words(candidate):
        low = word.lower()
        if low in STOP:
            continue
        if lang == "en" and _is_cyrillic(word):
            continue
        # A single token mixing alphabets is almost always broken text.
        if _is_cyrillic(word) and _is_latin(word):
            continue
        words.append(word)
    if not words:
        return ""

    specific = [w for w in words if w.lower() not in GENERIC]
    if not specific:
        return ""
    first = specific[0]
    chosen = [first]
    first_script = _script(first)
    # Add one more word: prefer a real term ("New Weapons" -> #NewWeapons),
    # otherwise a format word ("Fortnite" + "gameplay" -> #FortniteGameplay).
    rest = [w for w in words if w != first and _script(w) == first_script]
    rest.sort(key=lambda w: w.lower() in GENERIC)
    if rest:
        chosen.append(rest[0])

    # Prefer CamelCase for Latin tags, lowercase for Cyrillic ones.
    if first_script == "cyr":
        tag = "".join(w.lower() for w in chosen)
    else:
        tag = "".join(w[:1].upper() + w[1:].lower() for w in chosen)

    if len(tag) > MAX_TAG_LEN:
        first_word = first.lower() if first_script == "cyr" else first[:1].upper() + first[1:].lower()
        if len(first_word) > MAX_TAG_LEN:
            return ""
        tag = first_word
    tag = tag.strip("_")
    if len(tag) < 2 or tag.lower() in GENERIC:
        return ""
    if len(tag.split()) == 1 and tag.lower() in VAGUE:
        return ""
    return "#" + tag


def _expand_candidate(candidate: str, lang: str) -> list[str]:
    """Split a long phrase into a few useful tags instead of one giant one."""
    words = [w for w in _words(candidate)
             if w.lower() not in STOP and not (lang == "en" and _is_cyrillic(w))]
    if len(words) <= 2:
        return [candidate]
    specific = [w for w in words if w.lower() not in GENERIC]
    if not specific:
        return [candidate]
    first = specific[0]
    script = _script(first)
    out = [first]
    rest = [w for w in specific[1:] if _script(w) == script]
    if rest:
        out.append(f"{first} {rest[0]}")
    fmt = next((w for w in words if w.lower() in GENERIC and _script(w) == script), "")
    if fmt:
        out.append(f"{first} {fmt}")
    return out


def build_hashtags(candidates, lang: str = "ru", limit: int = 6,
                   extra=()) -> list[str]:
    """Normalize candidates, deduplicate and return at most ``limit`` tags."""
    if isinstance(candidates, str):
        candidates = [candidates]
    if isinstance(extra, str):
        extra = [extra]
    out: list[str] = []
    seen: set[str] = set()
    cyr_stems: set[str] = set()
    for candidate in list(candidates or []) + list(extra or []):
        for part in _expand_candidate(str(candidate), lang):
            tag = make_tag(part, lang)
            if not tag:
                continue
            key = tag.lower()
            if key in seen:
                continue
            # Drop a tag that is already part of a longer one
            # ("unlovable" inside "FeelUnlovable").
            if len(key) >= 4 and any(key[1:] in old[1:] for old in seen):
                continue
            # Russian words inflect ("котики"/"котиками"): merge close forms.
            if _is_cyrillic(key):
                stem = key[:5]
                if stem in cyr_stems:
                    continue
                cyr_stems.add(stem)
            seen.add(key)
            out.append(tag)
            if len(out) >= max(1, limit):
                return out
    return out


def clean_name(value: str, lang: str = "ru") -> str:
    """Topic name without ``#`` for reports and headings."""
    return make_tag(value, lang).lstrip("#")


def topic_formats(topics, videos, lang: str = "ru", limit: int = 4) -> list[str]:
    """Combined topic + format tags from the actual source queries."""
    lang = "en" if str(lang).lower() == "en" else "ru"
    found_en: list[str] = []
    found_ru: list[str] = []
    for video in videos or []:
        query = str(video.get("query") or "").lower()
        for fmt in FORMAT_WORDS_EN:
            if re.search(rf"(?<!\w){re.escape(fmt)}(?!\w)", query) and fmt not in found_en:
                found_en.append(fmt)
        for fmt in FORMAT_WORDS_RU:
            if re.search(rf"(?<!\w){re.escape(fmt)}(?!\w)", query) and fmt not in found_ru:
                found_ru.append(fmt)
    out: list[str] = []
    for topic in topics or []:
        raw_topic = str(topic or "").strip()
        if not raw_topic:
            continue
        # Only combine a single-word topic: "Fortnite" + "gameplay" reads
        # well, while "New Weapons" + "stream" becomes a long mess.
        if len(_WORD_RE.findall(raw_topic)) != 1:
            continue
        # A Latin brand keeps English format words even in a Russian report.
        formats = found_ru if _is_cyrillic(raw_topic) else found_en
        for fmt in formats[:2]:
            tag = make_tag(f"{raw_topic} {fmt}", lang)
            if tag and tag not in out:
                out.append(tag)
            if len(out) >= limit:
                return out
    return out
