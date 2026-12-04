"""Generate styled ASS subtitles with per-word highlighting."""
from __future__ import annotations

import re
from pathlib import Path

from .utils import clean_text

PRESETS = {
    "bold_white": {
        "primary": "&H00FFFFFF", "active": "&H0000D4FF", "outline": "&H00000000",
        "border_style": 1, "outline_w": 5.5, "shadow": 2.0, "back": "&H80000000",
        "hook": "&H0000D4FF",
        "font": "montserrat", "weight": "extrabold", "spacing": 0.4,
        "text_color": "#ffffff", "active_color": "#ffd400", "outline_color": "#000000",
        "box_enabled": False, "box_color": "#000000", "box_opacity": 55, "box_padding": 14,
        "glow": 0.0, "anim": "pop",
    },
    "neon": {
        "primary": "&H00FFFFFF", "active": "&H00FF3CC0", "outline": "&H00400080",
        "border_style": 1, "outline_w": 6.0, "shadow": 3.0, "back": "&H80000000",
        "hook": "&H00FF3CC0",
        "font": "montserrat", "weight": "black", "spacing": 0.4,
        "text_color": "#ffffff", "active_color": "#ff3cc0", "outline_color": "#400080",
        "box_enabled": False, "box_color": "#12001f", "box_opacity": 55, "box_padding": 14,
        "glow": 3.0, "anim": "bounce",
    },
    "minimal": {
        "primary": "&H00FFFFFF", "active": "&H00FFFFFF", "outline": "&H00000000",
        "border_style": 1, "outline_w": 2.4, "shadow": 1.2, "back": "&H80000000",
        "hook": "&H00FFFFFF",
        "font": "montserrat", "weight": "semibold", "spacing": 0.4,
        "text_color": "#ffffff", "active_color": "#ffffff", "outline_color": "#000000",
        "box_enabled": False, "box_color": "#000000", "box_opacity": 45, "box_padding": 10,
        "glow": 0.0, "anim": "fade",
    },
    "box": {
        "primary": "&H00FFFFFF", "active": "&H0000D4FF", "outline": "&H00000000",
        "border_style": 3, "outline_w": 14.0, "shadow": 0.0, "back": "&H99000000",
        "hook": "&H0000D4FF",
        "font": "montserrat", "weight": "extrabold", "spacing": 0.4,
        "text_color": "#ffffff", "active_color": "#ffd400", "outline_color": "#000000",
        "box_enabled": True, "box_color": "#000000", "box_opacity": 60, "box_padding": 14,
        "glow": 0.0, "anim": "pop",
    },
}

# family -> {weight: font full name}
FONT_FAMILIES = {
    "montserrat": {"black": "Montserrat Black", "extrabold": "Montserrat ExtraBold",
                   "semibold": "Montserrat SemiBold", "bold": "Montserrat SemiBold",
                   "regular": "Montserrat SemiBold"},
    "impact": {"*": "Impact"},
    "arial_black": {"*": "Arial Black"},
    "segoe": {"*": "Segoe UI"},
    "bahnschrift": {"*": "Bahnschrift"},
    "trebuchet": {"*": "Trebuchet MS"},
    "verdana": {"*": "Verdana"},
    "georgia": {"*": "Georgia"},
    "comic": {"*": "Comic Sans MS"},
}

# families that expose a real bold face through the Bold flag
_SYNTH_BOLD = {"segoe", "trebuchet", "verdana", "georgia", "comic"}


def _has_cyrillic(text: str) -> bool:
    return any("\u0400" <= ch <= "\u04FF" for ch in text or "")


def _clamp(v, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except Exception:
        return lo


def _ass_color(value: str, alpha: int = 0) -> str:
    """#rrggbb (or &H AABBGGRR) -> ASS &HAABBGGRR."""
    s = str(value or "#ffffff").strip()
    if s.upper().startswith("&H"):
        return s
    s = s.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) < 6:
        s = "ffffff"
    try:
        r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except Exception:
        r = g = b = 255
    return f"&H{max(0, min(255, int(alpha))):02X}{b:02X}{g:02X}{r:02X}"


def _font_name(family: str, weight: str) -> tuple[str, int]:
    fam = FONT_FAMILIES.get(str(family or "montserrat").lower()) or FONT_FAMILIES["montserrat"]
    key = str(weight or "extrabold").lower()
    name = fam.get(key) or fam.get("*") or fam.get("extrabold") or "Montserrat ExtraBold"
    bold = 1 if (str(family).lower() in _SYNTH_BOLD and key not in ("regular",)) else 0
    return name, bold


def _anim_tags(anim: str, color: str) -> str:
    """Opening override tags for the highlighted word."""
    a = str(anim or "pop").lower()
    if a == "bounce":
        return (f"{{\\1c{color}\\fscx120\\fscy120"
                f"\\t(0,70,\\fscx100\\fscy100)\\t(70,150,\\fscx106\\fscy106)"
                f"\\t(150,230,\\fscx100\\fscy100)}}")
    if a == "fade":
        return f"{{\\1c{color}\\1a&HFF&\\t(0,130,\\1a&H00&)}}"
    if a == "slide":
        return f"{{\\1c{color}\\fad(120,0)}}"
    if a == "karaoke":
        return f"{{\\1c{color}}}"
    if a == "none":
        return f"{{\\1c{color}}}"
    # pop (default)
    return f"{{\\1c{color}\\fscx110\\fscy110\\t(0,90,\\fscx100\\fscy100)}}"

TERMINAL = ".!?…"
# never end a subtitle line on a bare preposition/conjunction
WEAK_TAIL = {
    "в", "во", "и", "а", "но", "с", "со", "на", "по", "к", "ко", "у", "о", "об",
    "обо", "из", "от", "до", "за", "для", "что", "чтобы", "как", "или", "либо",
    "не", "ни", "же", "ли", "бы", "при", "про", "над", "под", "без", "через",
    "между", "когда", "если", "потому", "поэтому", "это", "этот", "эта", "эти",
}


def _weak_tail(text: str) -> bool:
    tok = re.sub(r"[^\w\-]", "", (text or "").lower())
    return tok in WEAK_TAIL


def _esc(text: str) -> str:
    text = text.replace("\\", "＼").replace("{", "(").replace("}", ")")
    text = text.replace("\n", " ")
    return text.strip()


def _fmt_time(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _build_chunks(words: list[dict], max_words: int, max_dur: float) -> list[list[dict]]:
    """Split words into readable subtitle chunks without cutting a sentence mid-thought.

    Chunks close on terminal punctuation, a clear pause, a new sentence that starts
    with a capital letter, or a comma after the soft word limit. Hard limits remain
    as a fallback for long run-on speech.
    """
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    soft = max(1, max_words - 1)
    hard = max(1, max_words)
    for i, w in enumerate(words):
        cur.append(w)
        text = (w.get("w") or "").strip()
        dur = w["e"] - cur[0]["s"]
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt["s"] - w["e"]) if nxt else 99.0
        next_cap = bool(nxt) and bool((nxt.get("w") or "").strip()[:1].isupper())
        sentence_break = bool(text) and text[-1] in TERMINAL
        clause_break = bool(text) and text[-1] in ",;:—"
        cap_break = next_cap and gap > 0.15 and len(cur) >= 2
        pause_break = gap > 0.8 and len(cur) >= 2
        hard_break = len(cur) >= hard or dur >= max_dur
        if hard_break and len(cur) > 2 and _weak_tail(text):
            moved = cur.pop()
            chunks.append(cur)
            cur = [moved]
            continue
        if (
            sentence_break
            or cap_break
            or pause_break
            or nxt is None
            or (len(cur) >= soft and clause_break)
            or len(cur) >= hard
            or dur >= max_dur
        ):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _split_lines(words: list[str]) -> str:
    if len(words) <= 3:
        return " ".join(words)
    mid = (len(words) + 1) // 2
    return " ".join(words[:mid]) + "\\N" + " ".join(words[mid:])


def _best_mid(words: list[str]) -> int:
    """Split point that keeps both lines as short as possible."""
    best, best_cost = (len(words) + 1) // 2, 10 ** 9
    for k in range(1, len(words)):
        left = sum(len(w) + 1 for w in words[:k])
        right = sum(len(w) + 1 for w in words[k:])
        cost = max(left, right)
        if cost < best_cost:
            best_cost, best = cost, k
    return best


def _arrange_lines(parts: list[str], mid: int) -> str:
    """Join a subtitle chunk into one or two balanced lines."""
    if len(parts) > 3:
        return " ".join(parts[:mid]) + "\\N" + " ".join(parts[mid:])
    return " ".join(parts)


def build_ass(words: list[dict], clip_start: float, clip_end: float, hook_title: str,
              cfg: dict, out_path: Path, speech_end: float | None = None,
              video_top: float = 0.0, video_height: float | None = None) -> Path:
    style_name = cfg.get("subtitle_style", "bold_white")
    preset = PRESETS.get(style_name, PRESETS["bold_white"])

    def opt(name, default):
        v = cfg.get("subtitle_" + name)
        return preset.get(name, default) if v is None else v

    play_h = int(cfg.get("video_height", 1920) or 1920)
    play_w = 1080 if play_h >= 1600 else 720
    scale = play_h / 1920.0
    font_size = max(28, int(opt("font_size", 78) * scale))
    max_words = int(opt("max_words", 5))
    uppercase = bool(cfg.get("subtitle_uppercase", False))

    family = str(opt("font", "montserrat"))
    weight = str(opt("weight", "extrabold"))
    # Impact has no Cyrillic glyphs; fall back to Arial Black for Russian text
    # (the browser preview uses the same stack, so it matches).
    sample_text = (hook_title or "") + " " + " ".join(str(w.get("w", "")) for w in words)
    if family.lower() == "impact" and _has_cyrillic(sample_text):
        family = "arial_black"
    font_name, bold = _font_name(family, weight)
    spacing = round(_clamp(opt("letter_spacing", 0.4), -4, 16), 2)
    outline_w = round(_clamp(opt("outline_width", 5.5), 0, 16), 2)
    shadow = round(_clamp(opt("shadow", 2.0), 0, 12), 2)
    glow = round(_clamp(opt("glow", 0.0), 0, 12), 2)
    anim = str(opt("anim", "pop"))

    text_col = _ass_color(opt("text_color", "#ffffff"))
    active_col = _ass_color(opt("active_color", "#ffd400"))
    outline_col = _ass_color(opt("outline_color", "#000000"))

    box_on = bool(cfg.get("subtitle_box", preset.get("box_enabled", False)))
    box_opacity = _clamp(opt("box_opacity", 55), 0, 100)
    box_padding = _clamp(opt("box_padding", 14), 0, 60)
    box_alpha = int(round(255 * (1.0 - box_opacity / 100.0)))
    box_col = _ass_color(opt("box_color", "#000000"), box_alpha)

    border_style = 3 if box_on else 1
    outline_val = round(box_padding, 2) if box_on else outline_w
    margin_v = int(play_h * _clamp(cfg.get("subtitle_margin_v", 16), 3, 50) / 100.0)
    hook_margin = int(round(140 * scale))

    # In "full frame" mode the picture sits between two blurred strips. Centre
    # the subtitles in the lower strip and the hook in the upper one so neither
    # covers the actual video.
    if video_height is not None and video_height < play_h - 2:
        top = max(0.0, min(float(video_top), play_h - 1.0))
        height = max(1.0, min(float(video_height), play_h - top))
        bar_bottom = play_h - (top + height)
        inset = max(8, int(round(height * 0.03)))
        # Alignment 2: MarginV is the gap from the bottom edge to the text.
        margin_v = int(max(inset, bar_bottom * 0.5 - font_size * 0.55))
        # Alignment 8: MarginV is the gap from the top edge to the text.
        hook_margin = int(max(inset, top * 0.5 - font_size * 0.34))

    # With BorderStyle=3 libass paints the box with OutlineColour, so use the
    # configured box colour there instead of the text outline colour.
    style_outline = box_col if box_on else outline_col
    hook_box = _ass_color("#000000", 150)

    # Glow is a separate blurred copy drawn *behind* the sharp text. Blurring
    # the text layer itself (the old approach) made every glyph look out of
    # focus, especially with high glow values.
    glow_on = glow > 0.01
    glow_col = active_col
    glow_blur = round(min(10.0, glow * 0.8), 2)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_w}
PlayResY: {play_h}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font_name},{font_size},{text_col},{active_col},{style_outline},{box_col},{bold},0,0,0,100,100,{spacing},0,{border_style},{outline_val},{shadow},2,50,50,{margin_v},1
Style: Hook,{font_name},{int(font_size*0.62)},{active_col},&H00FFFFFF,{hook_box},&HFF000000,{bold},0,0,0,100,100,{spacing},0,3,10,0,8,60,60,{hook_margin},1
Style: Glow,{font_name},{font_size},&H00FFFFFF,&H00FFFFFF,{glow_col},&HFF000000,{bold},0,0,0,100,100,{spacing},0,1,0,0,2,50,50,{margin_v},1
Style: HookGlow,{font_name},{int(font_size*0.62)},&H00FFFFFF,&H00FFFFFF,{glow_col},&HFF000000,{bold},0,0,0,100,100,{spacing},0,1,0,0,8,60,60,{hook_margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = [header]

    # words within the clip window, relative to clip start
    # speech_end is the planned sentence end; using it avoids pulling in the
    # first word of the next sentence when word timestamps overlap slightly
    last_word_end = speech_end if speech_end else clip_end
    ws = []
    for w in words:
        if w["e"] <= clip_start + 0.01 or w["s"] >= last_word_end - 0.01:
            continue
        ws.append({
            "w": _esc(w["w"]),
            "s": max(0.0, w["s"] - clip_start),
            "e": max(0.0, w["e"] - clip_start),
        })
    total = clip_end - clip_start

    # Fit the hook into one line instead of letting long titles run off screen.
    hook_text = ""
    hook_size = max(24, int(font_size * 0.62))
    if hook_title and cfg.get("hook_title", True):
        hook_text = _esc(hook_title)[:80]
        if uppercase:
            hook_text = hook_text.upper()
        avail = max(160, play_w - 120)
        est = len(hook_text) * hook_size * 0.56
        if est > avail:
            hook_size = max(24, int(avail / max(1, len(hook_text) * 0.56)))
        max_chars = max(8, int(avail / (24 * 0.56)))
        if len(hook_text) > max_chars:
            hook_text = hook_text[:max_chars - 1].rstrip() + "…"

    def add_hook():
        if not hook_text:
            return
        start_t, end_t = 0.15, max(1.2, total - 0.2)
        prefix = f"\\fs{hook_size}\\fad(250,250)"
        if glow_on:
            lines.append(
                f"Dialogue: 2,{_fmt_time(start_t)},{_fmt_time(end_t)},HookGlow,,0,0,0,,"
                f"{{{prefix}\\blur{glow_blur}\\1c{glow_col}\\3c{glow_col}\\4a&HFF&\\shad0}}"
                f"{hook_text}\n"
            )
        lines.append(
            f"Dialogue: 3,{_fmt_time(start_t)},{_fmt_time(end_t)},Hook,,0,0,0,,"
            f"{{{prefix}}}{hook_text}\n"
        )

    if not ws:
        add_hook()
        out_path.write_text("".join(lines), encoding="utf-8")
        return out_path

    # re-attach clitics whisper split off ("что" + "-то")
    merged: list[dict] = []
    for w in ws:
        if merged and w["w"].startswith("-") and len(w["w"]) > 1:
            merged[-1]["w"] += w["w"]
            merged[-1]["e"] = w["e"]
        else:
            merged.append(w)
    ws = merged

    chunks = _build_chunks(ws, max_words, 2.6)
    for ci, chunk in enumerate(chunks):
        if not chunk:
            continue
        words_text = [w["w"] for w in chunk]
        if uppercase:
            words_text = [w.upper() for w in words_text]
        chunk_start = chunk[0]["s"]
        next_start = chunks[ci + 1][0]["s"] if ci + 1 < len(chunks) else None
        # split into two lines to keep it readable
        if len(words_text) > 3:
            mid = _best_mid(words_text)
        else:
            mid = len(words_text)
        # Whisper sometimes gives a word zero duration (or two words the same
        # start). Drawing an event for those produced two texts at once, which
        # looked like flickering/ghosted subtitles, so skip them.
        shown = [i for i, w in enumerate(chunk) if w["e"] - w["s"] >= 0.04]
        if not shown:
            shown = [0]
        cursor = 0.0
        for pos, i in enumerate(shown):
            w = chunk[i]
            ev_start = max(chunk_start, w["s"], cursor)
            if pos + 1 < len(shown):
                ev_end = chunk[shown[pos + 1]]["s"]
            else:
                ev_end = chunk[-1]["e"] + 0.06
                # give very short one-word flashes enough time to be read
                if ev_end - chunk_start < 0.55:
                    limit = chunk_start + 0.9
                    if next_start is not None:
                        limit = min(limit, next_start - 0.02)
                    ev_end = max(ev_end, limit)
                # never overlap the next chunk: two chunks on screen at once
                # looked like doubled/ghosted text
                if next_start is not None:
                    ev_end = min(ev_end, next_start - 0.02)
            if ev_end <= ev_start:
                ev_end = ev_start + 0.04
                if next_start is not None:
                    ev_end = min(ev_end, next_start - 0.02)
            if ev_end <= ev_start:
                continue
            ev_end = min(total, ev_end)
            cursor = ev_end

            main_parts = []
            glow_parts = []
            for j, txt in enumerate(words_text):
                if j == i:
                    main_parts.append(
                        f"{_anim_tags(anim, active_col)}{txt}"
                        f"{{\\1c{text_col}\\1a&H00&}}"
                    )
                    glow_parts.append(
                        f"{_anim_tags(anim, glow_col)}{txt}"
                        f"{{\\1c{glow_col}\\3c{glow_col}}}"
                    )
                else:
                    main_parts.append(txt)
                    glow_parts.append(txt)

            text = _arrange_lines(main_parts, mid)
            main_prefix = "\\fad(80,0)" if i == 0 else ""
            if main_prefix:
                text = "{" + main_prefix + "}" + text

            if glow_on:
                glow_text = _arrange_lines(glow_parts, mid)
                glow_prefix = (f"\\blur{glow_blur}\\1c{glow_col}\\3c{glow_col}"
                               f"\\4a&HFF&\\shad0")
                if i == 0:
                    glow_prefix = "\\fad(80,0)" + glow_prefix
                glow_text = "{" + glow_prefix + "}" + glow_text
                lines.append(
                    f"Dialogue: 0,{_fmt_time(ev_start)},{_fmt_time(ev_end)},Glow,,0,0,0,,{glow_text}\n"
                )
            lines.append(
                f"Dialogue: 1,{_fmt_time(ev_start)},{_fmt_time(ev_end)},Sub,,0,0,0,,{text}\n"
            )

    add_hook()

    out_path.write_text("".join(lines), encoding="utf-8")
    return out_path
