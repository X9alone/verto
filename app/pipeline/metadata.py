"""Automatic YouTube description and tags for a rendered clip.

A local Ollama model is used when it is available (``use_llm`` is on). On the
public CPU build there is no LLM, so a keyword-based writer produces a clean,
on-topic description and tags from the clip's own transcript. Both paths return
the same structure, so the uploader always has something sensible to publish.
"""
from __future__ import annotations

import json
import re

from ..hashtags import FORMAT_WORDS_EN, FORMAT_WORDS_RU, build_hashtags
from ..i18n import tr

_STOP = {
    # russian
    "и", "в", "во", "не", "на", "что", "с", "со", "по", "это", "как", "он", "она",
    "они", "мы", "вы", "ты", "я", "но", "да", "нет", "так", "же", "ли", "бы", "то",
    "вот", "все", "всё", "еще", "ещё", "уже", "только", "даже", "если", "чтобы",
    "когда", "где", "там", "тут", "этот", "эта", "эти", "тот", "та", "те", "свой",
    "своя", "свои", "его", "её", "их", "наш", "ваш", "мой", "твой", "себе", "себя",
    "был", "была", "было", "были", "быть", "есть", "будет", "можно", "нужно",
    "надо", "очень", "просто", "вообще", "типа", "короче", "такой", "такая",
    "такие", "которые", "который", "которая", "которое", "потому", "поэтому",
    "значит", "конечно", "ладно", "окей", "ок", "ага", "ой", "ах", "эм", "мм",
    "ну", "блин", "вообще-то", "кажется", "например", "почему", "зачем", "разве",
    "будто", "почти", "через", "после", "перед", "между", "также", "теперь",
    "сегодня", "вчера", "завтра", "сейчас", "потом", "снова", "опять", "здесь",
    "делает", "делают", "делал", "делать", "сделать", "находит", "находят",
    "найти", "много", "лучший", "лучшие", "лучших", "подписывайтесь",
    "подписывайся", "подпишись", "смотрите", "смотреть", "посмотрите",
    "разбираем", "разберём", "разберем", "расскажу", "рассказываю", "покажу",
    "показываю", "будем", "будут", "хотите", "хорошо", "плохо", "вообще",
    "какой", "какая", "какие", "каких", "каким", "какими", "кого", "чего",
    "кому", "чему", "кем", "чем", "этом", "этого", "этому", "этим", "этих",
    "этой", "тех", "тем", "теми", "него", "неё", "нее", "нему", "ней", "ним",
    "ними", "них", "нас", "вас", "меня", "тебя", "которых", "которым",
    "которыми", "которой", "которого", "которому", "своих", "своего", "своему",
    "своей", "своими", "наши", "наших", "ваши", "ваших", "буду", "будешь",
    "хочу", "хочешь", "хочет", "хотим", "хотят", "может", "можешь", "можем",
    "могут", "стал", "стала", "стало", "стали", "самый", "самая", "самое",
    "самые", "самых", "приятное", "сказано", "поговорим", "длинный",
    "длинная", "длинное", "длинные", "посмотреть", "интересный", "интересная",
    "интересное", "интересные", "интересно", "пишутся", "пишется",
    "называется", "получается", "нравится", "хочется",
    # english
    "be", "is", "of", "to", "in", "on", "at", "by", "as", "or", "if",
    "we", "he", "she", "it", "my", "me", "us", "do", "did", "does",
    "been", "being",
    "the", "and", "for", "that", "this", "with", "you", "your", "are", "was",
    "were", "have", "has", "had", "not", "but", "from", "they", "them", "their",
    "there", "here", "what", "when", "where", "which", "who", "will", "would",
    "can", "could", "should", "just", "very", "really", "like", "about", "into",
    "over", "out", "all", "any", "some", "more", "most", "than", "then", "now",
    "also", "how", "why", "get", "got", "one", "two", "yeah", "okay", "ok",
    "its", "it's", "i'm", "don't", "you're", "we're", "they're", "isn't",
    "wasn't", "aren't", "that's", "what's", "let's", "going", "know", "think",
    "actually", "basically", "simply", "probably", "maybe", "perhaps", "anyway",
    "else", "even", "ever", "never", "always", "often", "sometimes", "usually",
    "again", "around", "without", "within", "while", "during", "because",
    "since", "though", "although", "however", "therefore", "might", "must",
    "shall", "every", "before", "after", "still", "said", "says", "say", "make",
    "makes", "made", "making", "want", "wants", "need", "needs", "keep", "keeps",
    "take", "takes", "give", "gives", "look", "looks", "come", "comes", "went",
    "first", "last", "next", "good", "best", "better", "much", "many", "way",
    "thing", "things", "something", "anything", "nothing", "people", "time",
    "times", "part", "parts", "lot", "right", "well", "back", "down", "only",
    "other", "another", "same", "own", "use", "used", "using", "based", "form",
    "add", "adds", "added", "short", "каждого", "длинном", "добавляет",
}

_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9\-]{2,}")


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+|\n+", re.sub(r"\s+", " ", text or ""))
    return [p.strip() for p in parts if p.strip()]


def _shorten(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    dot = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"), cut.rfind("…"))
    if dot >= limit * 0.55:
        return cut[: dot + 1].strip()
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else cut).rstrip(" ,—-") + "…"


def _keywords(text: str, limit: int = 12, latin_only: bool = False,
              min_count: int = 1) -> list[str]:
    words: dict[str, int] = {}
    for raw in _WORD_RE.findall((text or "").lower()):
        word = raw.strip("-_")
        if len(word) < 4 or word in _STOP or word.isdigit():
            continue
        if latin_only and not re.fullmatch(r"[a-z0-9\-]+", word):
            continue
        words[word] = words.get(word, 0) + 1
    ranked = sorted(words.items(), key=lambda kv: -kv[1])
    return [w for w, count in ranked if count >= min_count][:limit]


def _clean_tag(value: str) -> str:
    tag = re.sub(r"^#+", "", str(value or "")).strip()
    tag = re.sub(r"\s+", " ", tag)
    return tag[:40]


def _dedupe(values) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        tag = _clean_tag(value)
        if not tag:
            continue
        key = tag.lower()
        # Russian words inflect ("монтаж"/"монтажа"): merge close forms so the
        # tag list does not repeat the same idea with different endings.
        stem = key[:6] if len(key) >= 7 else key
        if stem not in seen:
            seen.add(stem)
            out.append(tag)
    return out


RU_BASE_TAGS = ["shorts", "нарезка", "стрим"]
EN_BASE_TAGS = ["shorts", "stream highlights", "gaming", "funny moments", "viral"]
_DEFAULT_RU_TAGS = ", ".join(RU_BASE_TAGS)


def _lang(cfg: dict) -> str:
    """Target language for YouTube metadata: ``ru`` (default) or ``en``."""
    return "en" if str(cfg.get("youtube_language") or "").lower() == "en" else "ru"


def _has_cyrillic(text: str) -> bool:
    return bool(re.search(r"[А-Яа-яЁё]", str(text or "")))


def _base_tags(cfg: dict) -> list[str]:
    raw = str(cfg.get("youtube_tags") or "").strip()
    if not raw or raw == _DEFAULT_RU_TAGS:
        tags = list(EN_BASE_TAGS if _lang(cfg) == "en" else RU_BASE_TAGS)
    else:
        tags = [_clean_tag(v) for v in re.split(r"[,;\n]+", raw)]
        if _lang(cfg) == "en":
            # A custom list may still contain Russian tags; keep only Latin ones
            # so an English listing stays English.
            latin = [t for t in tags if t and not _has_cyrillic(t)]
            tags = latin or list(EN_BASE_TAGS)
    tags = _dedupe([t for t in tags if t])
    if "shorts" not in {t.lower() for t in tags}:
        tags.insert(0, "shorts")
    return tags


def base_tags(cfg: dict) -> list[str]:
    """Base tags in the selected YouTube language (public helper)."""
    return _base_tags(cfg)


def _strip_hashtags(text: str) -> str:
    """Drop any hashtag block the model wrote, so we can add a clean one."""
    text = re.sub(r"(?<!\w)#[\w\u0400-\u04FF]+", " ", str(text or ""))
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip(" \n,;—-")


def _append_hashtags(description: str, hashtags: list[str], lang: str = "ru") -> str:
    description = _strip_hashtags(description)
    clean = build_hashtags(hashtags, lang=lang, limit=5)
    if clean:
        description = description.rstrip() + "\n\n" + " ".join(clean)
    if "#shorts" not in description.lower():
        description = description.rstrip() + "\n\n#shorts"
    return description.strip()


def _phrases(text: str, limit: int = 5) -> list[str]:
    """Adjacent word pairs from a title: they carry the actual topic."""
    out: list[str] = []
    for segment in re.split(r"[,:;|/—–()\[\]!?]+", text or ""):
        # Keep short prepositions here so a pair never jumps across them
        # ("победа в новом" must not become #ПобедаНовом).
        words = re.findall(r"[A-Za-zА-Яа-яЁё0-9-]+", segment)
        for first, second in zip(words, words[1:]):
            if (len(first) < 2 or len(second) < 2
                    or first.isdigit() or second.isdigit()
                    or first.lower() in _STOP or second.lower() in _STOP):
                continue
            pair = f"{first} {second}"
            if pair not in out:
                out.append(pair)
            if len(out) >= limit:
                return out
    return out


def _topic_token(text: str, latin_only: bool = False) -> str:
    words = [w for w in _WORD_RE.findall(text or "")
             if len(w) >= 3 and w.lower() not in _STOP and not w.isdigit()]
    if latin_only:
        words = [w for w in words if re.fullmatch(r"[A-Za-z0-9\-]+", w)]
    return max(words, key=len) if words else ""


def _format_hints(text: str, lang: str) -> list[str]:
    low = " " + (text or "").lower() + " "
    formats = FORMAT_WORDS_EN if lang == "en" else FORMAT_WORDS_RU
    return [f for f in formats if re.search(rf"(?<!\w){re.escape(f)}(?!\w)", low)]


def _clip_hashtags(text: str, title: str, project_title: str, lang: str) -> list[str]:
    """Build 3–5 readable tags from the clip title and its transcript."""
    latin_only = lang == "en"
    topic = _topic_token(project_title, latin_only) or _topic_token(title, latin_only)
    formats = _format_hints(f"{title} {text}", lang)
    candidates: list[str] = []
    if topic:
        candidates.append(topic)
        for fmt in formats[:2]:
            candidates.append(f"{topic} {fmt}")
    candidates.extend(_phrases(project_title, 3))
    candidates.extend(_phrases(title, 3))
    candidates.extend(_keywords(project_title, 3, latin_only=latin_only))
    candidates.extend(_keywords(title, 4, latin_only=latin_only))
    candidates.extend(_keywords(text, 8, latin_only=latin_only, min_count=2))
    return build_hashtags(candidates, lang=lang, limit=5)


def _heuristic(text: str, title: str, project_title: str, cfg: dict) -> dict:
    lang = _lang(cfg)
    body = re.sub(r"\s+", " ", text or "").strip()
    sentences = _sentences(body)
    summary = " ".join(sentences[:3]) if sentences else ""
    summary = _shorten(summary, 420) if summary else ""

    if lang == "en":
        # An English listing must not contain a Russian paragraph. Keep the
        # transcript summary only when the fragment itself is English;
        # otherwise use a neutral English intro and let the tags carry the topic.
        if not summary or _has_cyrillic(summary):
            summary = "A highlight from the stream, cut into a short vertical clip."
        keywords = _dedupe(
            _keywords(title, 6, latin_only=True) + _keywords(body, 12, latin_only=True)
        )[:12]
        tags = _dedupe(_base_tags(cfg) + keywords)[:24]
        hashtags = _clip_hashtags(body, title, project_title, "en")

        parts = [summary]
        source = str(project_title or "").strip()
        if source and not _has_cyrillic(source):
            parts.append(f"From the stream «{_shorten(source, 90)}».")
        if "subscrib" not in summary.lower():
            parts.append("Subscribe for more clips.")
        description = _append_hashtags("\n\n".join(parts), hashtags, "en")
        return {"description": description[:4900], "tags": tags, "hashtags": hashtags}

    if not summary:
        summary = title or "Новый короткий клип со стрима."

    # The generated title is a clean, on-topic phrase, so its words go first:
    # they describe the clip better than the most frequent filler in speech.
    keywords = _dedupe(_keywords(title, 6) + _keywords(body, 12))[:12]
    tags = _dedupe(_base_tags(cfg) + keywords)[:24]
    hashtags = _clip_hashtags(body, title, project_title, "ru")

    parts = [summary]
    source = str(project_title or "").strip()
    if source:
        parts.append(f"Из стрима «{_shorten(source, 90)}».")
    if "подпис" not in summary.lower():
        parts.append("Подписывайся, чтобы не пропустить новые клипы.")
    description = _append_hashtags("\n\n".join(parts), hashtags, "ru")
    return {"description": description[:4900], "tags": tags, "hashtags": hashtags}


def _ollama_json(cfg: dict, prompt: str, timeout: float = 75.0) -> dict | None:
    try:
        import httpx

        url = str(cfg.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
        model = str(cfg.get("ollama_model") or "")
        if not model:
            return None
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "think": False,
            "options": {"temperature": 0.5, "num_predict": 600, "num_ctx": 4096},
        }
        r = httpx.post(url + "/api/generate", json=payload, timeout=timeout)
        if r.status_code != 200:
            return None
        text = (r.json().get("response") or "").strip()
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        data = json.loads(match.group(0))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _llm(text: str, title: str, project_title: str, cfg: dict) -> dict | None:
    lang = _lang(cfg)
    snippet = re.sub(r"\s+", " ", text or "")[:1500]
    if lang == "en":
        prompt = (
            "You are an SMM editor for YouTube Shorts. Based on the stream fragment "
            "transcript, write an English title, description and tags for publishing. "
            "If the transcript is in another language, translate the gist into natural "
            "English. Do not invent facts.\n"
            "Requirements:\n"
            "- title: one short catchy English title (up to 90 characters), no quotes;\n"
            "- description: 2–4 sentences (up to 500 characters), on the topic, with a "
            "light call to watch to the end or subscribe;\n"
            "- tags: 8–12 short topical tags in English, no #;\n"
            "- hashtags: 3–5 short topical hashtags in English, no #, each one word "
            "or two words in CamelCase, never a long phrase.\n"
            'Reply strictly in JSON: {"title": "...", "description": "...", '
            '"tags": ["..."], "hashtags": ["..."]}\n\n'
            f"Title: {title or 'stream fragment'}\n"
            f"Stream: {project_title or 'unknown'}\n"
            f"Text: {snippet}"
        )
    else:
        prompt = (
            "Ты — SMM-редактор YouTube Shorts. По тексту фрагмента стрима придумай "
            "описание и теги для публикации. Пиши по-русски, живо и по теме, без выдуманных фактов.\n"
            "Требования:\n"
            "- description: 2–4 предложения (до 500 символов), по сути фрагмента, с лёгким призывом "
            "досмотреть или подписаться;\n"
            "- tags: 8–12 коротких тегов по теме (можно русские и английские), без решётки;\n"
            "- hashtags: 3–5 коротких хэштегов по теме, без решётки; каждый — одно слово "
            "или два слова слитно, без длинных фраз.\n"
            'Ответ строго в JSON: {"description": "...", "tags": ["..."], "hashtags": ["..."]}\n\n'
            f"Заголовок: {title or 'фрагмент стрима'}\n"
            f"Стрим: {project_title or 'неизвестно'}\n"
            f"Текст: {snippet}"
        )
    data = _ollama_json(cfg, prompt)
    if not data:
        return None
    desc = str(data.get("description") or "").strip()
    if len(desc) < 20:
        return None
    raw_tags = data.get("tags")
    raw_hashtags = data.get("hashtags")
    tags = raw_tags if isinstance(raw_tags, list) else re.split(r"[,;\n]+", str(raw_tags or ""))
    hashtags = raw_hashtags if isinstance(raw_hashtags, list) else re.split(r"[,;\n]+", str(raw_hashtags or ""))
    # Small models sometimes return a whole sentence as one hashtag or mix
    # scripts; force both into short, valid, on-topic tags.
    tags = [_clean_tag(t) for t in tags if _clean_tag(t)]
    if lang == "en":
        tags = [t for t in tags if not _has_cyrillic(t)]
    hashtags = build_hashtags(hashtags, lang=lang, limit=5)
    out = {"description": desc, "tags": tags, "hashtags": hashtags}
    if lang == "en":
        yt_title = re.sub(r"\s+", " ", str(data.get("title") or "")).strip().strip('"«»')
        if 3 <= len(yt_title) <= 100:
            out["title"] = yt_title
    return out


def generate_for_clip(text: str, title: str, cfg: dict | None = None,
                      project_title: str = "", ctx=None) -> dict:
    """Return ``{"description": str, "tags": list[str]}`` for one clip."""
    cfg = cfg or {}
    result: dict | None = None
    if cfg.get("use_llm") and cfg.get("ollama_model"):
        try:
            if ctx:
                ctx.log(tr("AI пишет описание и теги для YouTube…",
                           "AI is writing the YouTube description and tags…"))
            result = _llm(text, title, project_title, cfg)
        except Exception:
            result = None
    if not result:
        result = _heuristic(text, title, project_title, cfg)

    tags = _dedupe(_base_tags(cfg) + list(result.get("tags") or []))[:30]
    if _lang(cfg) == "en":
        tags = [t for t in tags if not _has_cyrillic(t)]
    hashtags = build_hashtags(result.get("hashtags") or [], lang=_lang(cfg), limit=5)
    description = _append_hashtags(str(result.get("description") or ""), hashtags, _lang(cfg))
    out = {"description": description[:4900], "tags": tags, "language": _lang(cfg)}
    title_en = str(result.get("title") or "").strip()
    if title_en:
        out["title"] = title_en[:100]
    return out
