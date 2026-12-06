"""Per-user search query building for scrapers.

Everything is derived from the current user's career profile
(user_settings.get_career_profile). The legacy owner keeps the original
config.py query engine (build_smart_queries / JOB_SEARCH_QUERIES /
HASHTAG_FEEDS / JOB_EXP_LEVELS) so their scraping is unchanged.

Users with no target roles get EMPTY query lists — scrapers then search
nothing rather than defaulting to someone else's career.
"""

from __future__ import annotations

import random
import re

from user_settings import get_career_profile

MAX_QUERIES = 150
_ACTION_STEMS = ["hiring", "job opening", "looking for", "we're hiring", "join our team"]
_GENERIC_HASHTAGS = ["hiring", "wearehiring", "nowhiring", "jobopening", "jobalert"]

# LinkedIn f_E experience filter codes: 1 intern, 2 entry, 3 associate,
# 4 mid-senior, 5 director, 6 executive.
_SENIORITY_TO_LINKEDIN = {
    "intern": "1", "entry": "2", "junior": "2%2C3", "mid": "3%2C4", "senior": "4",
    "lead": "4%2C5", "manager": "4%2C5", "director": "5", "executive": "6",
}
_SENIORITY_TO_EXP_STEMS = {
    "intern": ["internship", "intern"], "entry": ["entry level", "graduate"],
    "junior": ["junior", "0-3 years"], "mid": ["mid level", "3-5 years"],
    "senior": ["senior", "5+ years"], "lead": ["lead", "senior"],
    "manager": ["manager"], "director": ["director", "head of"],
    "executive": ["executive", "VP"],
}


def _cp(cp: dict | None) -> dict:
    return cp if cp is not None else get_career_profile()


def _years_to_seniority(years) -> str:
    if years in (None, ""):
        return ""
    if years < 1:
        return "entry"
    if years < 3:
        return "junior"
    if years < 6:
        return "mid"
    if years < 10:
        return "senior"
    return "lead"


def _seniority(cp: dict) -> str:
    return cp.get("seniority") or _years_to_seniority(cp.get("years_experience"))


def build_search_queries(cp: dict | None = None, max_queries: int = MAX_QUERIES) -> list[str]:
    """Ranked, deduplicated, shuffled LinkedIn post-search queries for this user."""
    cp = _cp(cp)
    if cp.get("_legacy"):
        from config import build_smart_queries
        return build_smart_queries()

    roles = cp.get("target_roles") or []
    if not roles:
        return []
    domains = cp.get("domains") or []
    locations = list(cp.get("locations") or [])
    if cp.get("remote_pref") in ("remote", "any", "hybrid"):
        locations.append("remote")
    exp_stems = _SENIORITY_TO_EXP_STEMS.get(_seniority(cp), [""])

    tier1, tier2, tier3 = [], [], []
    for role in roles:
        for domain in domains:
            tier1.append(f"{role} {domain} hiring")
        for action in _ACTION_STEMS:
            tier2.append(f"{role} {action}")
        for loc in locations:
            exp = random.choice(exp_stems)
            tier3.append(" ".join(p for p in (role, "hiring", loc, exp) if p))
    for t in (tier1, tier2, tier3):
        random.shuffle(t)

    seen, out = set(), []
    for q in tier1 + tier2 + tier3:
        key = " ".join(sorted(q.lower().split()))
        if key not in seen:
            seen.add(key)
            out.append(q)
        if len(out) >= max_queries:
            break
    return out


def job_search_queries(cp: dict | None = None) -> list[str]:
    """Queries for LinkedIn's Job Search (titles, optionally + industry)."""
    cp = _cp(cp)
    if cp.get("_legacy"):
        from config import JOB_SEARCH_QUERIES
        return list(JOB_SEARCH_QUERIES)
    roles = cp.get("target_roles") or []
    domains = cp.get("domains") or []
    out = [f"{r} {d}" for r in roles for d in domains[:3]] + list(roles)
    return list(dict.fromkeys(out))


def linkedin_exp_levels(cp: dict | None = None) -> str:
    """LinkedIn f_E filter value; empty string = no experience filter."""
    cp = _cp(cp)
    if cp.get("_legacy"):
        from config import JOB_EXP_LEVELS
        return JOB_EXP_LEVELS
    return _SENIORITY_TO_LINKEDIN.get(_seniority(cp), "")


def hashtag_feeds(cp: dict | None = None) -> list[str]:
    """LinkedIn hashtag feeds: generic hiring tags + tags from roles/industries."""
    cp = _cp(cp)
    if cp.get("_legacy"):
        from config import HASHTAG_FEEDS
        return list(HASHTAG_FEEDS)
    tags = list(_GENERIC_HASHTAGS)
    for term in (cp.get("target_roles") or []) + (cp.get("domains") or []):
        tag = re.sub(r"[^A-Za-z0-9]", "", term)
        if tag:
            tags.append(tag.lower())
            tags.append(f"{tag.lower()}jobs")
    return list(dict.fromkeys(tags))


def web_search_queries(cp: dict | None = None, region_hint: str = "") -> list[str]:
    """Generic web (DuckDuckGo etc.) queries; None for the legacy owner so the
    caller keeps its original hand-tuned list."""
    cp = _cp(cp)
    if cp.get("_legacy"):
        return None  # type: ignore[return-value]
    roles = cp.get("target_roles") or []
    domains = cp.get("domains") or []
    locs = (cp.get("locations") or [])[:3] or ([region_hint] if region_hint else [])
    out = []
    for r in roles:
        out.append(f"{r} hiring")
        out.append(f"{r} job opening")
        out += [f"{r} {d} hiring" for d in domains[:5]]
        out += [f"{r} hiring {l}" for l in locs]
    out = list(dict.fromkeys(out))
    random.shuffle(out)
    return out


def role_search_terms(cp: dict | None = None, legacy_default: list[str] | None = None) -> list[str]:
    """Plain role titles for job-board APIs (search_terms). Legacy owner gets
    `legacy_default` (the scraper's original list) to keep behaviour unchanged."""
    cp = _cp(cp)
    if cp.get("_legacy") and legacy_default is not None:
        # Owner keeps the scraper's original list, plus any target roles they
        # added in Settings (e.g. Forward Deployed Engineer).
        out = list(legacy_default)
        if cp.get("_stored"):
            seen = {t.lower() for t in out}
            out += [r for r in (cp.get("target_roles") or []) if r and r.lower() not in seen]
        return out
    return list(cp.get("target_roles") or [])


_JOB_TYPE_TO_LINKEDIN = {"full_time": "F", "part_time": "P", "contract": "C",
                         "temporary": "T", "internship": "I", "freelance": "C"}


def linkedin_job_types(cp: dict | None = None) -> str:
    """LinkedIn f_JT filter value; empty = no job-type filter."""
    cp = _cp(cp)
    if cp.get("_legacy"):
        from config import JOB_TYPE
        return JOB_TYPE
    codes = [_JOB_TYPE_TO_LINKEDIN[j] for j in (cp.get("job_types") or []) if j in _JOB_TYPE_TO_LINKEDIN]
    return "%2C".join(dict.fromkeys(codes))


def role_title_keywords(cp: dict | None = None, legacy_default=None) -> set[str]:
    """Lower-case substrings a job title must contain to be kept by company-board
    scrapers (Greenhouse/Lever/Ashby). Non-owner: target roles + aliases.
    Empty profile → empty set (scraper keeps nothing rather than guessing)."""
    cp = _cp(cp)
    if cp.get("_legacy") and legacy_default is not None:
        if not cp.get("_stored"):
            return set(legacy_default)
        kws = set(legacy_default) | {r.lower() for r in (cp.get("target_roles") or [])}
        for aliases in (cp.get("role_keywords") or {}).values():
            kws.update(a.lower() for a in aliases if a)
        return kws
    kws = {r.lower() for r in (cp.get("target_roles") or [])}
    for aliases in (cp.get("role_keywords") or {}).values():
        kws.update(a.lower() for a in aliases if a)
    return kws


def remoteok_tags(cp: dict | None = None, legacy_default: list[str] | None = None) -> list[str]:
    cp = _cp(cp)
    if cp.get("_legacy") and legacy_default is not None:
        return list(legacy_default)
    return [re.sub(r"[^a-z0-9]+", "-", r.lower()).strip("-") for r in (cp.get("target_roles") or [])]
