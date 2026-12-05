"""Pick meaningful 20-30 second clips aligned to sentence boundaries."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

from ..i18n import tr
from .utils import JobContext, clean_text

TERMINAL = ".!?…"
FILLER_START = {
    "ну", "вот", "э", "ээ", "эээ", "как", "короче", "и", "а", "но", "да", "так",
    "значит", "типа", "блин", "во-первых", "во-вторых", "просто", "ну-ка",
}
HOOK_START = {
    "смотри", "смотрите", "представь", "представьте", "знаешь", "знаете",
    "кстати", "самое", "главное", "вообрази", "запомни", "запомните", "внимание",
}
BAD_END = {
    "и", "а", "но", "что", "чтобы", "потому", "если", "когда", "который", "которая",
    "которые", "как", "или", "либо", "но", "же", "ли", "бы",
}
# Предлоги и частицы, на которых нельзя обрывать заголовок.
TRUNC_BAD_TAIL = {
    "с", "со", "в", "во", "на", "к", "ко", "о", "об", "обо", "у", "из", "от", "до",
    "по", "за", "для", "без", "при", "над", "под", "про", "через", "между", "перед",
    "около", "после", "кроме", "вместо", "ради", "сквозь", "среди", "не", "ни",
}
CONTINUATION = {
    "это", "этот", "эта", "эти", "этого", "он", "она", "они", "оно", "его", "её", "ее",
    "тогда", "там", "тут", "поэтому", "потом", "ещё", "еще", "также", "однако", "кстати",
    "вообще", "просто", "конечно", "значит", "дальше", "теперь", "вот",
}
HOOK_WORDS = [
    r"секрет", r"правда", r"ошибк", r"никогда", r"всегда", r"лучш", r"худш",
    r"почему", r"зачем", r"как\s", r"деньг", r"миллион", r"тысяч", r"богат",
    r"провал", r"успех", r"шок", r"жесть", r"срочно", r"бесплатн", r"лайфхак",
    r"никто", r"впервые", r"навсегда", r"проблем", r"ошиб", r"совет", r"способ",
    r"секретн", r"работает", r"не\s+работает", r"запрещ", r"обман", r"развод",
    r"секрет", r"внимание", r"представь", r"смотри", r"главн", r"важн",
]
EMOTION = [
    r"офиг", r"фиг", r"блин", r"ч[её]рт", r"капец", r"жесть", r"вау", r"ого",
    r"хаха", r"ахах", r"лол", r"кринж", r"топ", r"имба", r"база", r"пушка",
    r"смешн", r"ужас", r"кошмар", r"класс", r"круто", r"супер",
]
NUM_RE = re.compile(r"\d")

# English lexicons used when the app language is English. They mirror the
# Russian heuristics above so clip planning keeps the same quality.
FILLER_START_EN = {
    "um", "uh", "erm", "like", "so", "well", "and", "but", "okay", "ok",
    "right", "yeah", "actually", "basically", "literally", "just", "anyway",
}
HOOK_START_EN = {
    "look", "listen", "imagine", "you", "know", "did", "have", "here", "this",
    "watch", "check", "remember", "nobody", "everyone", "stop", "wait",
}
BAD_END_EN = {
    "and", "but", "or", "so", "because", "if", "when", "which", "that", "to",
    "of", "the", "a", "an", "as", "while", "with", "for", "than", "then",
}
TRUNC_BAD_TAIL_EN = {
    "a", "an", "the", "of", "to", "in", "on", "at", "by", "for", "with",
    "from", "into", "onto", "about", "over", "under", "between", "through",
    "and", "or", "but", "nor", "so", "as", "than", "that", "which", "is",
    "are", "was", "were", "be", "been", "am", "do", "does", "did",
}
CONTINUATION_EN = {
    "this", "that", "these", "those", "it", "he", "she", "they", "them",
    "then", "there", "here", "so", "also", "however", "actually", "just",
    "of", "course", "anyway", "now", "next",
}
HOOK_WORDS_EN = [
    r"secret", r"truth", r"mistake", r"never", r"always", r"best", r"worst",
    r"why", r"how", r"money", r"million", r"thousand", r"rich", r"fail",
    r"success", r"shock", r"insane", r"urgent", r"free", r"hack", r"nobody",
    r"first", r"forever", r"problem", r"tip", r"way", r"works", r"doesn'?t work",
    r"banned", r"scam", r"attention", r"imagine", r"look", r"main", r"important",
]
EMOTION_EN = [
    r"wow", r"omg", r"damn", r"hell", r"crazy", r"insane", r"holy", r"lol",
    r"lmao", r"cringe", r"epic", r"goat", r"fire", r"lit", r"wild", r"shocking",
    r"terrible", r"amazing", r"awesome", r"great", r"super", r"unbelievable",
]


def _lexicon(lang: str) -> tuple:
    """Return the word sets and regex lists for the given language."""
    if lang == "en":
        return (FILLER_START_EN, HOOK_START_EN, BAD_END_EN, TRUNC_BAD_TAIL_EN,
                CONTINUATION_EN, HOOK_WORDS_EN, EMOTION_EN)
    return (FILLER_START, HOOK_START, BAD_END, TRUNC_BAD_TAIL,
            CONTINUATION, HOOK_WORDS, EMOTION)


@dataclass
class Sentence:
    start: float
    end: float
    text: str
    words: list[dict] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return max(0.01, self.end - self.start)


@dataclass
class Candidate:
    start: float
    end: float
    text: str
    sentences: list[Sentence]
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def _join_words(words: list[dict]) -> str:
    parts: list[str] = []
    for w in words:
        t = (w.get("w") or "").strip()
        if not t:
            continue
        # Whisper sometimes splits clitics ("что" + "-то", "довольно" + "-таки").
        if parts and t.startswith("-") and len(t) > 1:
            parts[-1] += t
        else:
            parts.append(t)
    text = " ".join(parts)
    text = re.sub(r"\s+([,.!?;:…%])", r"\1", text)
    text = re.sub(r"([(\[{])\s+", r"\1", text)
    text = re.sub(r"\s+([)\]}])", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)
    return clean_text(text)


def build_sentences(words: list[dict], segments: list[dict] | None = None) -> list[Sentence]:
    sentences: list[Sentence] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        text = (w.get("w") or "").strip()
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt["s"] - w["e"]) if nxt else 99.0
        dur = w["e"] - cur[0]["s"]
        ends = bool(text) and text[-1] in TERMINAL
        next_cap = bool(nxt) and bool((nxt.get("w") or "")[:1].isupper())
        split = (
            ends
            or (next_cap and gap > 0.25)
            or dur > 14.0
            or nxt is None
        )
        if split:
            if cur:
                sentences.append(
                    Sentence(start=cur[0]["s"], end=cur[-1]["e"], text=_join_words(cur), words=list(cur))
                )
            cur = []
    if cur:
        sentences.append(Sentence(start=cur[0]["s"], end=cur[-1]["e"], text=_join_words(cur), words=list(cur)))
    return [s for s in sentences if s.text.strip()]


def build_candidates(sentences: list[Sentence], min_len: float, max_len: float) -> list[Candidate]:
    cands: list[Candidate] = []
    n = len(sentences)
    for i in range(n):
        for j in range(i, min(n, i + 12)):
            dur = sentences[j].end - sentences[i].start
            if dur < min_len:
                continue
            if dur > max_len:
                break
            text = " ".join(s.text for s in sentences[i:j + 1])
            cands.append(Candidate(start=sentences[i].start, end=sentences[j].end,
                                   text=text, sentences=sentences[i:j + 1]))
            if dur >= max_len:
                break
    return cands


def _first_word(text: str) -> str:
    m = re.search(r"[А-Яа-яЁёA-Za-z0-9-]+", text or "")
    return m.group(0).lower() if m else ""


def _last_word(text: str) -> str:
    words = re.findall(r"[А-Яа-яЁёA-Za-z0-9-]+", text or "")
    return words[-1].lower() if words else ""


def score_candidate(c: Candidate, energy_mean: float, energy_std: float,
                    min_len: float, max_len: float, target: float,
                    lang: str = "ru") -> float:
    filler_start, hook_start, bad_end, _trunc, continuation, hook_words, emotion = _lexicon(lang)
    text = c.text
    low = text.lower()
    score = 1.0
    reasons: list[str] = []

    # completeness / boundary quality
    if text and text[-1] in TERMINAL:
        score += 1.1
        reasons.append("законченная мысль" if lang != "en" else "complete thought")
    first = _first_word(text)
    if first in filler_start:
        score -= 0.9
        reasons.append("слабый старт" if lang != "en" else "weak start")
    elif first in hook_start:
        score += 0.6
        reasons.append("сильный старт" if lang != "en" else "strong start")
    if first in continuation:
        score -= 0.7
        reasons.append("начало с продолжения" if lang != "en" else "starts mid-thought")
    last = _last_word(text)
    if last in bad_end:
        score -= 1.6
        reasons.append("обрывается на связке" if lang != "en" else "ends on a connector")
    # ending on a bare "Нет." / "No." feels abrupt
    if c.sentences:
        tail = c.sentences[-1]
        short_tails = ("да", "нет", "хорошо", "ладно", "ок", "ага", "угу", "понятно") \
            if lang != "en" else ("yes", "no", "okay", "ok", "sure", "right", "yeah")
        if len(tail.text.split()) <= 2 and _first_word(tail.text) in short_tails:
            score -= 0.6
            reasons.append("слабый финал" if lang != "en" else "weak ending")
    # the first sentence should already be a complete thought
    first_sentence = c.sentences[0] if c.sentences else None
    if first_sentence and first_sentence.text.strip()[-1:] in TERMINAL:
        score += 0.35
    if first_sentence and first_sentence.text.strip()[:1].islower():
        score -= 0.9
        reasons.append("начало с середины" if lang != "en" else "starts mid-sentence")

    # duration preference
    span = max(1e-3, max_len - min_len)
    score += 1.3 * (1.0 - min(1.0, abs(c.duration - target) / (span / 2 + 1e-6)))

    # speech density
    n_words = len(text.split())
    wps = n_words / max(1.0, c.duration)
    if 1.1 <= wps <= 4.6:
        score += 0.5
    elif wps < 0.55:
        score -= 0.9
        reasons.append("мало речи" if lang != "en" else "too little speech")
    if n_words < 8:
        score -= 0.8

    # hooks
    hooks = sum(1 for p in hook_words if re.search(p, low))
    if hooks:
        score += min(1.6, 0.7 * hooks)
        reasons.append("цепляющие слова" if lang != "en" else "hook words")
    if "?" in text:
        score += 0.5
        reasons.append("вопрос" if lang != "en" else "question")
    if NUM_RE.search(text):
        score += 0.35
    if sum(1 for p in emotion if re.search(p, low)):
        score += 0.45
        reasons.append("эмоции" if lang != "en" else "emotion")
    if re.search(r"(ха\s?ха|аха\s?ха|хаха)", low):
        score += 0.5
    if lang == "en" and re.search(r"(ha\s?ha|lol|lmao)", low):
        score += 0.5

    # filler density
    tokens = re.findall(r"[А-Яа-яЁёA-Za-z]+", low)
    if tokens:
        fillers = ("ну", "вот", "типа", "короче", "э", "ээ", "как", "бы") \
            if lang != "en" else ("um", "uh", "like", "so", "well", "just", "actually", "basically")
        filler_ratio = sum(1 for t in tokens if t in fillers) / len(tokens)
        if filler_ratio > 0.12:
            score -= 0.8

    # audio energy
    score += max(-0.9, min(1.3, (energy_mean - 0.45) * 2.2))
    score += min(0.7, energy_std * 1.6)
    if energy_mean > 0.62:
        reasons.append("энергичный момент" if lang != "en" else "energetic moment")

    c.reasons = reasons[:4]
    return score


def _bucket_select(cands: list[Candidate], count: int, duration: float,
                   existing: list[Candidate] | None = None, min_gap: float = 2.0) -> list[Candidate]:
    """Pick at most one candidate per temporal bucket, keeping existing picks."""
    if not cands or count <= 0:
        return []
    count = max(1, count)
    bucket = max(1.0, duration / count)
    picked: list[Candidate] = list(existing or [])
    picked_ids = {id(c) for c in picked}

    def center(c: Candidate) -> float:
        return (c.start + c.end) / 2

    def bucket_of(c: Candidate) -> int:
        return min(count - 1, max(0, int(center(c) // bucket)))

    def overlaps(c: Candidate) -> bool:
        for p in picked:
            if c.start < p.end + min_gap and p.start < c.end + min_gap:
                return True
        return False

    occupied = {bucket_of(p) for p in picked}
    chosen: list[Candidate] = []
    chosen_ids: set[int] = set()
    ordered = sorted(cands, key=lambda c: c.score, reverse=True)
    for b in range(count):
        if b in occupied:
            continue
        for c in ordered:
            if id(c) in picked_ids or id(c) in chosen_ids:
                continue
            if bucket_of(c) == b and not overlaps(c):
                chosen.append(c)
                chosen_ids.add(id(c))
                picked.append(c)
                picked_ids.add(id(c))
                break
    if len(picked) < count:
        for c in ordered:
            if len(picked) >= count:
                break
            if id(c) in picked_ids or id(c) in chosen_ids:
                continue
            if not overlaps(c):
                chosen.append(c)
                chosen_ids.add(id(c))
                picked.append(c)
                picked_ids.add(id(c))
    chosen.sort(key=lambda c: c.start)
    return chosen


# Речь «о словах»: вопросы вида «то есть как?», «как это сказать?» звучат как
# подсказка, а не как хук. Такие фразы годятся только если больше нечего взять.
META_WORDS = [
    r"по-другому", r"сказать", r"скажешь", r"говорит", r"называет", r"называют",
    r"слово", r"слова", r"фраз", r"перевод", r"произнос", r"ударени",
]
QUESTION_ONLY = {
    "то", "есть", "как", "что", "да", "нет", "а", "и", "ну", "вот", "почему",
    "зачем", "где", "когда", "кто", "seriously", "правда", "серьёзно", "серьезно",
    "вообще", "это", "такое", "так", "какой", "какая", "какие",
}


def _content_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-zА-Яа-яЁё0-9-]+", text) if len(w) > 2]


def _heuristic_title(text: str, max_len: int = 48, lang: str = "ru") -> str:
    """Pick the most intriguing complete sentence and trim it to a title."""
    filler_start, _hook_start, bad_end, trunc_bad_tail, _cont, hook_words, _emotion = _lexicon(lang)
    fallback = "Фрагмент стрима" if lang != "en" else "Stream clip"
    raw = clean_text(text)
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", raw) if p.strip()]
    if not parts:
        return fallback
    best, best_score = parts[0], -99.0
    for p in parts:
        low = p.lower()
        score = 0.0
        content = _content_words(p)
        words = p.split()
        question = "?" in p
        meta = sum(1 for m in META_WORDS if re.search(m, low))
        # Короткий переспрос («То есть как?») — не хук, а реплика.
        question_only = question and (
            len(words) <= 4 or not [w for w in content if w.lower() not in QUESTION_ONLY]
        )
        if question:
            if question_only:
                score -= 2.5
            elif len(content) >= 3 and not meta:
                score += 1.6
            else:
                score += 0.4
        score += 0.6 * sum(1 for h in hook_words if re.search(h, low))
        score -= 0.7 * meta
        if NUM_RE.search(p):
            score += 0.5
        # Имя собственное или реалия внутри фразы — признак конкретики.
        proper = r"(?<![.!?…]\s)(?<!^)\b[А-ЯЁ][а-яё]{2,}" if lang != "en" \
            else r"(?<![.!?…]\s)(?<!^)\b[A-Z][a-z]{2,}"
        if re.search(proper, p[1:]):
            score += 0.7
        ln = len(p)
        if 18 <= ln <= 58:
            score += 1.2
        elif ln < 10:
            score -= 3.0
        elif ln < 18:
            score -= 1.4
        elif ln > 90:
            score -= 1.0
        if len(words) < 4:
            score -= 2.0
        elif len(words) >= 6:
            score += 0.4
        if _first_word(p) in filler_start:
            score -= 0.8
        if score > best_score:
            best, best_score = p, score
    if lang == "en":
        lead = r"^(so|well|and|but|like|okay|ok|right|yeah|actually|basically|just|anyway)[,\s]+"
        junk = r"(?i)(?<![\w-])(?:um|uh|erm|like|so|well|just|actually|basically)(?:\s*,\s*|\s+)"
    else:
        lead = r"^(ну|вот|так|и|а|короче|значит|типа|просто|ладно|например|кстати|в общем)[,\s]+"
        junk = r"(?i)(?<![\w-])(?:ну|короче|типа|вот|ээ+|эм+)(?:\s*,\s*|\s+)"
    t = re.sub(lead, "", best.strip(), flags=re.I)
    t = t.strip(" .,—-«»\"")
    if not t:
        t = best.strip()
    # словесный мусор внутри фразы: «люди, ну, например» → «люди, например»
    t = re.sub(junk, " ", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" .,—-«»\"")
    words = t.split()
    out, n = [], 0
    for w in words:
        if n + len(w) > max_len and out:
            break
        out.append(w)
        n += len(w) + 1
    truncated = len(out) < len(words)
    # никогда не заканчиваем заголовок союзом или предлогом — даже если
    # фраза «поместилась» целиком, но в расшифровке оборвана на полуслове
    while out and _last_word(out[-1]) in bad_end | trunc_bad_tail:
        out.pop()
        truncated = True
    title = " ".join(out).strip(" .,—-")
    if truncated:
        title += "…"
    elif best.strip().endswith("?") and not title.endswith("?"):
        title += "?"
    if title:
        for k, ch in enumerate(title):
            if ch.isalpha():
                title = title[:k] + ch.upper() + title[k + 1:]
                break
    return title or fallback


# ----------------------------------------------------------------------
# Ollama (local LLM) assist
def ollama_models(url: str) -> list[str]:
    try:
        import httpx

        r = httpx.get(url.rstrip("/") + "/api/tags", timeout=2.5)
        if r.status_code == 200:
            return [m.get("name") for m in r.json().get("models", [])]
    except Exception:
        pass
    return []


def _ollama_json(url: str, model: str, prompt: str, timeout: float = 90.0) -> dict | None:
    try:
        import httpx

        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "think": False,
            "options": {"temperature": 0.4, "num_predict": 900, "num_ctx": 8192},
        }
        r = httpx.post(url.rstrip("/") + "/api/generate", json=payload, timeout=timeout)
        if r.status_code != 200:
            return None
        data = r.json()
        text = data.get("response") or ""
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        return json.loads(m.group(0))
    except Exception:
        return None


def llm_rank(url: str, model: str, cands: list[Candidate], want: int, ctx: JobContext,
             duration: float = 0.0, lang: str = "ru") -> list[dict]:
    """Ask a local LLM which fragments are the most engaging. Returns [{index}]."""
    if not cands:
        return []
    # keep the prompt small and spread it across the whole stream so the model
    # cannot pick everything from one energetic moment
    duration = duration or max(c.end for c in cands)
    n_buckets = max(2, min(6, want * 2))
    bucket = max(1.0, duration / n_buckets)
    groups: list[list[int]] = [[] for _ in range(n_buckets)]
    for i, c in enumerate(cands):
        b = min(n_buckets - 1, max(0, int(((c.start + c.end) / 2) // bucket)))
        groups[b].append(i)
    per_bucket = max(4, min(20, 60 // n_buckets))
    pool: list[int] = []
    for g in groups:
        g.sort(key=lambda i: cands[i].score, reverse=True)
        pool.extend(g[:per_bucket])
    pool = sorted(pool)[:60]
    lines = []
    for idx, i in enumerate(pool):
        c = cands[i]
        snippet = re.sub(r"\s+", " ", c.text)[:260]
        lines.append(f"{idx}. [{c.duration:.0f}с] {snippet}" if lang != "en"
                     else f"{idx}. [{c.duration:.0f}s] {snippet}")
    if lang == "en":
        prompt = (
            "You are a professional YouTube Shorts editor. Below are transcript fragments "
            f"from a stream. Pick the {want} most interesting, catchy and self-contained fragments "
            "that work without context. Each must carry meaning: a complete thought, intrigue, "
            "a question or emotion. "
            'Reply strictly in JSON: {"picks": [{"i": <fragment number>}]}\n\n'
            "Fragments:\n" + "\n".join(lines)
        )
    else:
        prompt = (
            "Ты — профессиональный редактор YouTube Shorts. Ниже фрагменты расшифровки стрима. "
            f"Выбери {want} самых интересных, цепляющих и понятных фрагментов без контекста. "
            "У каждого должен быть смысл: законченная мысль, интрига, вопрос или эмоция. "
            'Ответ строго в JSON: {"picks": [{"i": <номер фрагмента>}]}\n\n'
            "Фрагменты:\n" + "\n".join(lines)
        )
    ctx.log(tr(f"LLM-ранжирование: {len(pool)} кандидатов через {model}…",
               f"LLM ranking: {len(pool)} candidates via {model}…"))
    ctx.check_cancel()
    data = _ollama_json(url, model, prompt)
    ctx.check_cancel()
    if not data:
        ctx.log(tr("LLM не ответил — используем эвристику.",
                   "LLM did not respond — using heuristics."))
        return []
    picks = data.get("picks") if isinstance(data, dict) else None
    if not isinstance(picks, list):
        return []
    out = []
    for p in picks:
        try:
            k = int(p.get("i") if isinstance(p, dict) else p)
            if 0 <= k < len(pool):
                out.append({"index": pool[k]})
        except Exception:
            continue
    ctx.log(tr(f"LLM выбрал {len(out)} фрагментов.", f"LLM picked {len(out)} fragments."))
    return out


def llm_titles(url: str, model: str, clips: list[dict], ctx: JobContext,
               lang: str = "ru") -> None:
    for c in clips:
        ctx.check_cancel()
        if c.get("title_llm"):
            continue
        if lang == "en":
            prompt = (
                "Write one short catchy English title (up to 45 characters) for a stream clip. "
                "No quotes and no word 'title'. Only the title itself.\n\nText: "
                + re.sub(r"\s+", " ", c.get("text", ""))[:600]
            )
        else:
            prompt = (
                "Придумай один короткий цепляющий заголовок на русском (до 45 символов) для фрагмента стрима. "
                "Без кавычек и без слов 'заголовок'. Только сам заголовок.\n\nТекст: "
                + re.sub(r"\s+", " ", c.get("text", ""))[:600]
            )
        try:
            import httpx

            r = httpx.post(
                url.rstrip("/") + "/api/generate",
                json={"model": model, "prompt": prompt, "stream": False, "think": False,
                      "options": {"temperature": 0.7, "num_predict": 60}},
                timeout=40,
            )
            if r.status_code == 200:
                t = (r.json().get("response") or "").strip().splitlines()[0]
                t = re.sub(r'^["«»\s]+|["«»\s]+$', "", t)
                t = re.sub(r"^(заголовок|title)\s*[:\-]\s*", "", t, flags=re.I)
                if 3 <= len(t) <= 80:
                    c["title"] = t
                    c["title_llm"] = True
        except Exception:
            continue
        ctx.check_cancel()


# ----------------------------------------------------------------------
def plan_clips(transcript: dict, energy: dict, ctx: JobContext, cfg: dict | None = None) -> list[dict]:
    from .analyze import window_stats

    cfg = cfg or {}
    lang = "en" if str(cfg.get("app_language") or "ru").lower() == "en" else "ru"
    min_len = float(cfg.get("clip_min", 18))
    max_len = float(cfg.get("clip_max", 32))
    target = float(cfg.get("clip_target", 24))
    duration = float(transcript.get("duration") or energy.get("duration") or 0)

    words = transcript.get("words") or []
    ctx.set(0.0, "segment", tr("Ищем законченные предложения…", "Looking for complete sentences…"))
    sentences = build_sentences(words, transcript.get("segments"))
    ctx.log(tr(f"Предложений: {len(sentences)}", f"Sentences: {len(sentences)}"))

    if not sentences:
        # no speech: fall back to evenly spaced silent clips
        count = max(1, min(int(cfg.get("max_clips", 20)), int(duration // max(20, target)) or 1))
        out = []
        for i in range(count):
            s = i * target
            if s + 5 >= duration:
                break
            out.append({"start": s, "end": min(duration, s + target), "text": "",
                        "title": tr(f"Фрагмент {i+1}", f"Clip {i+1}"), "score": 0.0, "reasons": []})
        return out

    cands = build_candidates(sentences, min_len, max_len)
    ctx.log(tr(f"Кандидатов: {len(cands)}", f"Candidates: {len(cands)}"))
    if not cands:
        # sentences too long/short: build clips by fixed windows snapped to sentence starts
        cands = build_candidates(sentences, max(8, min_len * 0.6), max_len * 1.4)
    if not cands:
        return []

    want = int(cfg.get("clips_count") or 0)
    if want <= 0:
        want = int(round(duration / 300.0))  # ~1 clip per 5 minutes
        want = max(2, min(int(cfg.get("max_clips", 60)), want))

    # clips must end on a complete sentence when the transcript allows it
    complete = [c for c in cands if (c.text or "").strip()[-1:] in TERMINAL]
    if len(complete) >= max(3, want):
        ctx.log(tr(f"Законченных фрагментов: {len(complete)} из {len(cands)}",
                   f"Complete fragments: {len(complete)} of {len(cands)}"))
        cands = complete
    want = min(want, len(cands))

    for c in cands:
        m, sd = window_stats(energy, c.start, c.end)
        c.score = score_candidate(c, m, sd, min_len, max_len, target, lang=lang)

    ctx.set(0.4, "segment", tr(f"Оцениваем {len(cands)} фрагментов…",
                               f"Scoring {len(cands)} fragments…"))

    # LLM assist (optional)
    llm_picks: list[dict] = []
    use_llm = bool(cfg.get("use_llm", True))
    if use_llm:
        url = cfg.get("ollama_url") or "http://127.0.0.1:11434"
        model = cfg.get("ollama_model") or ""
        if model and ollama_models(url):
            try:
                llm_picks = llm_rank(url, model, cands, want, ctx, duration, lang=lang)
            except Exception as e:
                ctx.log(tr(f"LLM недоступен: {e}", f"LLM unavailable: {e}"))
        else:
            ctx.log(tr("Ollama не найден — работаем на эвристике.",
                       "Ollama not found — using heuristics."))

    selected: list[Candidate] = []
    min_gap = 2.0
    bucket_size = max(1.0, duration / max(1, want))
    seen_buckets: set[int] = set()

    def bucket_of(c: Candidate) -> int:
        return min(want - 1, max(0, int(((c.start + c.end) / 2) // bucket_size)))

    def overlaps(c: Candidate) -> bool:
        for p in selected:
            if c.start < p.end + min_gap and p.start < c.end + min_gap:
                return True
        return False

    # 1) one LLM pick per temporal bucket (keeps the model's relevance order)
    for p in llm_picks:
        if len(selected) >= want:
            break
        idx = p["index"]
        c = cands[idx]
        b = bucket_of(c)
        if b in seen_buckets or overlaps(c):
            continue
        seen_buckets.add(b)
        c.reasons = (c.reasons + [tr("выбор AI", "AI pick")])[:4]
        c.score += 0.6
        selected.append(c)

    # 2) fill empty buckets with the best heuristic candidates
    if len(selected) < want:
        rest = [c for c in cands if all(c is not s for s in selected)]
        selected.extend(_bucket_select(rest, want, duration, existing=selected, min_gap=min_gap))
    selected = selected[:want]

    selected.sort(key=lambda c: c.start)

    # small audio padding, clamped so we never pull in the neighbouring sentence's word
    word_starts = sorted(float(w["s"]) for w in words)
    word_ends = sorted(float(w["e"]) for w in words)

    def _pad_start(t: float) -> float:
        base = max(0.0, t - 0.08)
        prev = [e for e in word_ends if e <= t + 0.001]
        if prev:
            base = max(base, min(t, max(prev)))
        return base

    def _pad_end(t: float) -> float:
        base = t + 0.18
        nxt = [s for s in word_starts if s > t + 0.02]
        if not nxt:
            return base
        return max(t + 0.02, min(base, min(nxt) - 0.03))

    clips = []
    for i, c in enumerate(selected):
        start = _pad_start(c.start)
        end = _pad_end(c.end)
        clips.append({
            "index": i,
            "start": round(start, 3),
            "end": round(end, 3),
            "duration": round(end - start, 3),
            "speech_start": round(c.start, 3),
            "speech_end": round(c.end, 3),
            "text": clean_text(c.text),
            "title": _heuristic_title(c.text, lang=lang),
            "score": round(c.score, 3),
            "reasons": c.reasons,
        })

    (ctx.log_path.parent / "plan.json").write_text(json.dumps(clips, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.log(tr(f"Выбрано фрагментов: {len(clips)} из {want} запрошенных",
               f"Selected {len(clips)} fragments of {want} requested"))
    ctx.set(1.0, "segment", tr(f"Выбрано {len(clips)} фрагментов", f"Selected {len(clips)} fragments"))
    return clips
