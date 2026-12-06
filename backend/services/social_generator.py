"""Social Studio draft generator.

Uses the shared LLM path (`llm.client.call_cloud_llm`, which honours the user's
active AI engine from Agent Hub) to turn ONE source item into strict JSON:
    {"caption": str, "hashtags": [str], "slides": [str]}
The output is validated and repaired; anything containing numbers that are not
in the source (invented metrics) is rejected and a plain template is used instead.
"""

from __future__ import annotations

import json
import logging
import re
import time

log = logging.getLogger("social_studio")

CAPTION_MAX = 2200
HASHTAGS_MIN, HASHTAGS_MAX = 5, 15
SLIDES_MIN, SLIDES_MAX = 1, 7
SLIDE_CHARS = 220

SYSTEM = (
    "You write short, honest Instagram posts for a person sharing their own projects and learning. "
    "HARD RULES: use ONLY facts in the SOURCE. Never invent metrics, numbers, users, employers, results, "
    "dates or tools. If the source has no numbers, your output must contain no numbers. "
    "Reply with a single JSON object and nothing else."
)

PROMPT = """SOURCE ({source_type}):
\"\"\"
{text}
\"\"\"

Write an Instagram {kind_label} about this. Return JSON exactly in this shape:
{{"caption": "...", "hashtags": ["#tag", ...], "slides": ["...", ...]}}

- caption: under 1800 characters. The FIRST LINE is a short hook (under 90 characters). Then 2-5 short
  paragraphs explaining what it is / what was learned, first person, plain words, no hashtags inside.
- hashtags: {hmin}-{hmax} relevant hashtags, each starting with #, no spaces.
- slides: {slide_rule} Each slide is at most {slide_chars} characters, one idea per slide. Slide 1 is the hook.
"""

_HASHTAG_RE = re.compile(r"^#[\w]{1,60}$", re.UNICODE)
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _slide_rule(kind: str) -> str:
    if kind == "image":
        return "exactly 1 slide: the main takeaway."
    if kind == "carousel":
        return "3-7 slides that tell the story step by step."
    return "3-7 slides for a short video slideshow (a few seconds each)."


def _kind_label(kind: str) -> str:
    return {"image": "single-image post", "carousel": "carousel post", "reel": "short reel"}.get(kind, "post")


def _extract_json(raw: str) -> dict | None:
    if not raw:
        return None
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.MULTILINE)
    candidates = [raw]
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start:end + 1])
    for c in candidates:
        for attempt in (c, re.sub(r",\s*([}\]])", r"\1", c)):   # repair trailing commas
            try:
                val = json.loads(attempt)
                if isinstance(val, dict):
                    return val
            except (ValueError, TypeError):
                continue
    return None


def clean_hashtags(tags) -> list[str]:
    if isinstance(tags, str):
        tags = re.split(r"[\s,]+", tags)
    out, seen = [], set()
    for t in tags or []:
        t = re.sub(r"[^\w#]", "", str(t).strip(), flags=re.UNICODE)
        if not t:
            continue
        t = "#" + t.lstrip("#")
        if _HASHTAG_RE.match(t) and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:HASHTAGS_MAX]


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM_RE.findall(text or "")}


def is_grounded(draft: dict, source_text: str) -> bool:
    """Every number in caption/slides must appear in the source. Single digits are
    allowed only as slide/step markers, so '1.' or '2/5' do not trip the check."""
    allowed = numbers_in(source_text)
    used = numbers_in(draft.get("caption", "")) | numbers_in(" ".join(draft.get("slides", [])))
    return all(n in allowed or (len(n) == 1) for n in used)


def normalize_draft(data: dict, kind: str) -> dict | None:
    """Validate + repair a model reply. Returns None if unusable."""
    if not isinstance(data, dict):
        return None
    caption = str(data.get("caption") or "").strip()
    slides = data.get("slides") or []
    if isinstance(slides, str):
        slides = [s for s in slides.split("\n") if s.strip()]
    slides = [_clip(str(s), SLIDE_CHARS) for s in slides if str(s).strip()]
    if not caption or not slides:
        return None
    if kind == "image":
        slides = slides[:1]
    else:
        slides = slides[:SLIDES_MAX]
        if kind == "carousel" and len(slides) < 2:
            return None
    hashtags = clean_hashtags(data.get("hashtags"))
    return {"caption": caption, "hashtags": hashtags, "slides": slides}


def finalize_caption(caption: str, hashtags: list[str]) -> str:
    """Caption + hashtags as posted; trimmed to IG's 2200-char limit."""
    tags = " ".join(hashtags)
    room = CAPTION_MAX - (len(tags) + 2 if tags else 0)
    body = _clip(caption, max(room, 100))
    return f"{body}\n\n{tags}".strip() if tags else body


def _pad_hashtags(tags: list[str], topic: str, source_type: str) -> list[str]:
    base = {"github": ["#github", "#opensource", "#coding"], "study": ["#learning", "#todayilearned", "#study"],
            "project": ["#buildinpublic", "#sideproject", "#tech"], "manual": ["#learning", "#tech"]}
    extra = base.get(source_type, []) + ["#developer", "#programming", "#softwareengineering", "#buildinpublic", "#tech"]
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9]{2,20}", topic or "")][:3]
    return clean_hashtags(list(tags) + ["#" + w.lower() for w in words] + extra)


def template_draft(candidate: dict, kind: str) -> dict:
    """LLM-free fallback built only from the source text."""
    topic = (candidate.get("topic") or "Something I worked on").strip()
    lines = [l.split(":", 1)[-1].strip() for l in (candidate.get("text") or "").splitlines()[1:] if l.strip()]
    hook = {"github": f"New on my GitHub: {topic}", "study": f"Today I learned: {topic}",
            "project": f"A project I built: {topic}"}.get(candidate.get("source_type"), topic)
    hook = _clip(hook, 90)
    body = "\n\n".join(lines[:4]) or topic
    caption = f"{hook}\n\n{body}\n\nWhat would you add?"
    if kind == "image":
        slides = [hook]
    else:
        slides = [hook] + [_clip(l, SLIDE_CHARS) for l in lines[:5]]
        if len(slides) < 2:
            slides.append("Follow along for more.")
    return {"caption": _clip(caption, 1800), "hashtags": _pad_hashtags([], topic, candidate.get("source_type")),
            "slides": slides[:SLIDES_MAX]}


def generate_draft(candidate: dict, kind: str, llm=None) -> dict:
    """Return {caption, hashtags, slides, engine, fallback_reason?}. Never raises."""
    if llm is None:
        from llm.client import call_cloud_llm as llm
    prompt = PROMPT.format(source_type=candidate.get("source_type"), text=candidate.get("text", "")[:4000],
                           kind_label=_kind_label(kind), hmin=HASHTAGS_MIN, hmax=HASHTAGS_MAX,
                           slide_rule=_slide_rule(kind), slide_chars=SLIDE_CHARS)
    t0 = time.monotonic()
    reason = ""
    try:
        raw = llm(prompt, system_prompt=SYSTEM, max_tokens=1500, temperature=0.6)
        draft = normalize_draft(_extract_json(raw), kind)
        if draft is None:
            reason = "AI reply was not valid post JSON"
        elif not is_grounded(draft, candidate.get("text", "")):
            reason = "AI added numbers that are not in your source"
        else:
            if len(draft["hashtags"]) < HASHTAGS_MIN:
                draft["hashtags"] = _pad_hashtags(draft["hashtags"], candidate.get("topic", ""), candidate.get("source_type"))
            log.info("social draft generated in %.1fs", time.monotonic() - t0)
            return {**draft, "engine": "ai"}
    except Exception as e:   # provider down / not configured
        reason = f"AI unavailable ({e.__class__.__name__}: {str(e)[:120]})"
    log.warning("social draft fell back to template after %.1fs: %s", time.monotonic() - t0, reason)
    return {**template_draft(candidate, kind), "engine": "template", "fallback_reason": reason}
