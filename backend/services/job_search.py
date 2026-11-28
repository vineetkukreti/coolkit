"""Browser-free job search for /api/search.

Queries public, unauthenticated job APIs (no login, no credentialed scraping)
in parallel for arbitrary keywords + location, filters by keyword/location,
dedupes, and scores each posting against the current user's career profile.

Every provider is isolated: a timeout or HTTP error in one provider is reported
in `providers[]` and never breaks the others.

Provider contract: fn(keywords: str, location: str, limit: int) -> list[dict]
with job dicts: title, company, location, url, description, posted, platform.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import quote_plus

import requests

API_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json",
}
REQUEST_TIMEOUT = 10       # per HTTP call
OVERALL_TIMEOUT = 25       # whole search budget
PORTALS_FILE = Path(__file__).resolve().parents[2] / "config" / "portals.yml"

_STOP = {"and", "or", "the", "a", "an", "of", "for", "in", "at", "to", "with", "job", "jobs", "role"}
# Small, conservative synonym table so common abbreviations match spelled-out titles.
_SYNONYMS = {
    "hr": ["hr", "human resources", "people", "talent"],
    "hrbp": ["hrbp", "hr business partner", "people partner"],
    "swe": ["swe", "software engineer"],
    "ml": ["ml", "machine learning"],
    "ai": ["ai", "artificial intelligence"],
    "sr": ["sr", "senior"],
    "pm": ["pm", "product manager"],
}
_REMOTE_WORDS = ("remote", "anywhere", "worldwide", "global", "work from home", "wfh", "distributed")
_UNRESTRICTED = ("worldwide", "anywhere", "global")
_REGION_ALIASES = {
    "india": ["india", "apac", "asia", "bengaluru", "bangalore", "pune", "mumbai", "hyderabad",
              "delhi", "gurgaon", "gurugram", "noida", "chennai", "kolkata", "ahmedabad"],
    "usa": ["usa", "united states", "us", "americas", "north america"],
    "uk": ["uk", "united kingdom", "england", "london", "emea", "europe"],
}


# ─── Matching ────────────────────────────────────────────────────────────────

def _clean(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def keyword_terms(keywords: str) -> list[list[str]]:
    """Keyword string -> list of alternatives per significant token."""
    toks = [t for t in re.findall(r"[a-z0-9+#.]+", (keywords or "").lower()) if t not in _STOP]
    return [_SYNONYMS.get(t, [t]) for t in toks]


def _has(text: str, alts: list[str]) -> bool:
    return any(re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", text) for a in alts)


def keyword_relevance(job: dict, terms: list[list[str]]) -> float:
    """0 = no match. 1.0 = every term in the title. 0.5 = all terms in title+description
    with at least one in the title."""
    if not terms:
        return 1.0
    title = (job.get("title") or "").lower()
    body = f"{title} {(job.get('description') or '').lower()}"
    in_title = sum(_has(title, alts) for alts in terms)
    if in_title == len(terms):
        return 1.0
    if in_title >= 1 and all(_has(body, alts) for alts in terms):
        return 0.5
    return 0.0


def is_remote(loc: str) -> bool:
    l = (loc or "").lower()
    return any(w in l for w in _REMOTE_WORDS)


def location_ok(job_loc: str, wanted: str, job_remote: bool = False) -> bool:
    """`wanted` may hold several options ("Pune, India / Remote")."""
    wants = [w.strip().lower() for w in re.split(r"[,/|;]", wanted or "") if w.strip()]
    if not wants:
        return True
    jl = (job_loc or "").lower()
    remote = job_remote or is_remote(jl)
    accept_remote = any(w in _REMOTE_WORDS for w in wants)
    places = [w for w in wants if w not in _REMOTE_WORDS]
    if accept_remote and remote:
        return True
    for p in places:
        aliases = _REGION_ALIASES.get(p, [p])
        if any(re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", jl) for a in aliases):
            return True
        # Remote role open worldwide / unrestricted is reachable from anywhere.
        if remote and (any(u in jl for u in _UNRESTRICTED) or jl.strip() in ("remote", "")):
            return True
    return False


def _job(title, company, location, url, description="", posted="", platform="", remote=False):
    loc = (location or "").strip()
    if remote and not is_remote(loc):
        loc = f"{loc} · Remote" if loc else "Remote"
    return {
        "title": (title or "").strip(), "company": (company or "").strip(),
        "location": loc,
        "url": (url or "").strip(), "description": _clean(description)[:1500],
        "posted": str(posted or ""), "platform": platform, "remote": bool(remote),
    }


def _get(url: str, **kw):
    r = requests.get(url, headers={**API_HEADERS, **kw.pop("headers", {})}, timeout=REQUEST_TIMEOUT, **kw)
    r.raise_for_status()
    return r


# ─── Providers ───────────────────────────────────────────────────────────────

def p_remotive(keywords, location, limit):
    data = _get(f"https://remotive.com/api/remote-jobs?search={quote_plus(keywords)}&limit=100").json()
    return [_job(j.get("title"), j.get("company_name"), j.get("candidate_required_location") or "Remote",
                 j.get("url"), j.get("description"), j.get("publication_date"), "Remotive", True)
            for j in data.get("jobs", [])]


def p_himalayas(keywords, location, limit):
    out = []
    jobs = []
    for page in (1, 2):
        jobs += _get(f"https://himalayas.app/jobs/api/search?q={quote_plus(keywords)}&page={page}").json().get("jobs", [])
    for j in jobs:
        locs = j.get("locationRestrictions") or []
        loc = ", ".join(locs) if isinstance(locs, list) else str(locs)
        url = j.get("applicationLink") or j.get("guid") or ""
        out.append(_job(j.get("title"), j.get("companyName"), f"Remote ({loc})" if loc else "Remote (Worldwide)",
                        url, j.get("excerpt") or j.get("description"), j.get("pubDate"), "Himalayas", True))
    return out


def p_remoteok(keywords, location, limit):
    data = _get("https://remoteok.com/api").json()
    return [_job(j.get("position"), j.get("company"), j.get("location") or "Remote",
                 j.get("url") or (f"https://remoteok.com/remote-jobs/{j['id']}" if j.get("id") else ""),
                 j.get("description"), j.get("date"), "RemoteOK", True)
            for j in data if isinstance(j, dict) and j.get("position")]


def p_workingnomads(keywords, location, limit):
    data = _get("https://www.workingnomads.com/api/exposed_jobs/").json()
    return [_job(j.get("title"), j.get("company_name"), j.get("location") or "Remote", j.get("url"),
                 j.get("description"), j.get("pub_date"), "Working Nomads", True)
            for j in data if isinstance(j, dict)]


def p_arbeitnow(keywords, location, limit):
    data = _get("https://www.arbeitnow.com/api/job-board-api").json()
    return [_job(j.get("title"), j.get("company_name"), j.get("location"), j.get("url"),
                 j.get("description"), j.get("created_at"), "Arbeitnow", bool(j.get("remote")))
            for j in data.get("data", [])]


def p_hn(keywords, location, limit):
    threads = _get("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=5").json()
    thread = next((h for h in threads.get("hits", []) if "who is hiring" in (h.get("title") or "").lower()), None)
    if not thread:
        return []
    data = _get(f"https://hn.algolia.com/api/v1/search?tags=comment,story_{thread['objectID']}"
                f"&query={quote_plus(keywords)}&hitsPerPage=100").json()
    out = []
    for c in data.get("hits", []):
        text = _clean(c.get("comment_text"))
        first = text.split(". ")[0][:300]
        parts = [p.strip() for p in first.split("|")]
        company = parts[0][:80] if parts else "HN poster"
        loc = next((p for p in parts[1:] if is_remote(p) or re.search(r"[A-Z][a-z]+,? ?[A-Z]", p)), "")
        title = next((p for p in parts[1:] if keyword_relevance({"title": p}, keyword_terms(keywords))), first[:120])
        out.append(_job(title, company, loc, f"https://news.ycombinator.com/item?id={c.get('objectID')}",
                        text, c.get("created_at"), "HN Who is Hiring", is_remote(first)))
    return out


# SmartRecruiters company identifiers verified (Nov 2026) to return public postings,
# several with India openings. Keyword search is server-side (q=).
SMARTRECRUITERS_COMPANIES = ["BoschGroup", "ServiceNow", "Freshworks", "Swiggy", "NielsenIQ",
                             "Experian", "AbbVie", "Continental", "WesternDigital", "Linkedin3"]


def p_smartrecruiters(keywords, location, limit):
    def one(company):
        try:
            data = _get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings"
                        f"?q={quote_plus(keywords)}&limit=100").json()
        except Exception:
            return None
        out = []
        for j in data.get("content", []):
            loc = j.get("location") or {}
            loc_s = ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country", "").upper()) if x)
            out.append(_job(j.get("name"), (j.get("company") or {}).get("name") or company, loc_s,
                            f"https://jobs.smartrecruiters.com/{company}/{j.get('id')}", "",
                            j.get("releasedDate"), "SmartRecruiters", bool(loc.get("remote"))))
        return out
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(one, SMARTRECRUITERS_COMPANIES))
    if all(r is None for r in results):
        raise RuntimeError("all SmartRecruiters boards failed")
    return [j for r in results if r for j in r]


def _generic_api_provider(key: str, cfg: dict):
    def run(keywords, location, limit):
        from scrapers.generic_scrapers import _get_nested
        fields = cfg["fields"]
        targets = ([cfg["url_template"].format(company=c, query=quote_plus(keywords)) for c in cfg["companies"]]
                   if cfg.get("companies") else [cfg["url"].format(query=quote_plus(keywords))])
        out = []
        for url in targets:
            data = _get(url, headers=cfg.get("headers", {})).json()
            items = data
            for k in (cfg.get("jobs_path") or "").split("."):
                if k and isinstance(items, dict):
                    items = items.get(k, [])
            for j in items if isinstance(items, list) else []:
                loc = _get_nested(j, fields.get("location", "location"))
                country = _get_nested(j, "location.country") if key == "smartrecruiters" else None
                loc = ", ".join(str(x) for x in (loc, country) if x)
                remote = bool(_get_nested(j, "location.remote")) if key == "smartrecruiters" else False
                url_ = _get_nested(j, fields.get("url", "url")) or ""
                if key == "smartrecruiters" and j.get("id"):
                    url_ = f"https://jobs.smartrecruiters.com/{(j.get('company') or {}).get('identifier', '')}/{j['id']}"
                out.append(_job(_get_nested(j, fields.get("title", "title")),
                                _get_nested(j, fields.get("company", "company")),
                                loc, url_, "", _get_nested(j, fields.get("date", "")) if fields.get("date") else "",
                                cfg["label"], remote))
        return out
    return run


# Extra public boards (verified Nov 2026 to have open postings), mostly India-based,
# so non-tech / India searches aren't limited to US tech companies.
EXTRA_BOARDS = {
    "greenhouse": ["druva", "hackerrank", "groww", "razorpaysoftwareprivatelimited"],
    "lever": ["cred", "zeta"],
    "ashby": ["atlan", "sarvam", "notion"],
}


def _ats_boards() -> dict[str, list[tuple[str, str]]]:
    """(display_name, api_url) per ATS from api_scrapers.ATS_COMPANIES + config/portals.yml."""
    from scrapers.api_scrapers import ATS_COMPANIES
    gh = list(dict.fromkeys(ATS_COMPANIES["greenhouse"] + EXTRA_BOARDS["greenhouse"]))
    lv = list(dict.fromkeys(ATS_COMPANIES["lever"] + EXTRA_BOARDS["lever"]))
    ab = list(dict.fromkeys(ATS_COMPANIES["ashby"] + EXTRA_BOARDS["ashby"]))
    boards = {
        "greenhouse": [(c, f"https://boards-api.greenhouse.io/v1/boards/{c}/jobs") for c in gh],
        "lever": [(c, f"https://api.lever.co/v0/postings/{c}?mode=json") for c in lv],
        "ashby": [(c, f"https://api.ashbyhq.com/posting-api/job-board/{c}") for c in ab],
    }
    try:
        name = None
        for line in PORTALS_FILE.read_text().splitlines():
            m = re.match(r"\s*-\s*name:\s*(.+)", line)
            if m:
                name = m.group(1).strip().strip("'\"")
                continue
            m = re.match(r"\s*api:\s*(\S.*)", line)
            if m and name:
                url = m.group(1).strip().split("?")[0].replace(" ", "%20")
                kind = ("greenhouse" if "greenhouse" in url else "lever" if "lever.co" in url
                        else "ashby" if "ashbyhq" in url else None)
                if kind and url not in {u.split("?")[0] for _, u in boards[kind]}:
                    boards[kind].append((name, url + ("?mode=json" if kind == "lever" else "")))
    except OSError:
        pass
    return boards


def _parse_board(kind: str, name: str, data) -> list[dict]:
    company = name.replace("-", " ").title() if name.islower() else name
    out = []
    if kind == "greenhouse":
        for j in data.get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            out.append(_job(j.get("title"), company, loc, j.get("absolute_url"), "", j.get("updated_at"),
                            "Greenhouse", is_remote(loc)))
    elif kind == "lever":
        for j in data if isinstance(data, list) else []:
            cat = j.get("categories") or {}
            loc = cat.get("location") or ""
            out.append(_job(j.get("text"), company, loc, j.get("hostedUrl"), j.get("descriptionPlain"),
                            j.get("createdAt"), "Lever", j.get("workplaceType") == "remote" or is_remote(loc)))
    elif kind == "ashby":
        for j in data.get("jobs", []):
            loc = j.get("location") or ""
            out.append(_job(j.get("title"), company, loc, j.get("jobUrl"), j.get("descriptionPlain"),
                            j.get("publishedAt"), "Ashby", bool(j.get("isRemote")) or is_remote(loc)))
    return out


def _ats_provider(kind: str):
    def run(keywords, location, limit):
        boards = _ats_boards()[kind]
        out, errors = [], 0

        def one(item):
            name, url = item
            try:
                return _parse_board(kind, name, _get(url).json())
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=12) as ex:
            for res in ex.map(one, boards):
                if res is None:
                    errors += 1
                else:
                    out.extend(res)
        if boards and errors == len(boards):
            raise RuntimeError(f"all {len(boards)} boards failed")
        return out
    return run


def default_providers() -> dict:
    from config_sources import GENERIC_API_SOURCES
    providers = {
        "Remotive": p_remotive,
        "Himalayas": p_himalayas,
        "RemoteOK": p_remoteok,
        "Working Nomads": p_workingnomads,
        "Arbeitnow": p_arbeitnow,
        "SmartRecruiters": p_smartrecruiters,
        "HN Who is Hiring": p_hn,
        "Greenhouse boards": _ats_provider("greenhouse"),
        "Lever boards": _ats_provider("lever"),
        "Ashby boards": _ats_provider("ashby"),
    }
    for key, cfg in GENERIC_API_SOURCES.items():
        if cfg.get("enabled") is False or key == "smartrecruiters":  # dedicated provider above
            continue
        # Skip APIs that need a key we don't have (e.g. USAJobs Authorization-Key).
        if any(v == "" for v in (cfg.get("headers") or {}).values()):
            continue
        if "{query}" not in (cfg.get("url") or cfg.get("url_template") or ""):
            continue
        providers[cfg["label"]] = _generic_api_provider(key, cfg)
    return providers


# ─── Scoring ─────────────────────────────────────────────────────────────────

_DIM_LABEL = {"role_match": "Role", "skill_match": "Skills", "domain_relevance": "Domain",
              "experience_fit": "Experience", "quality_signals": "Posting quality", "location_fit": "Location"}


def score(job: dict, cp: dict) -> dict:
    from services.smart_filter import score_job
    content = f"{job['title']} at {job['company']}. {job.get('description', '')} Location: {job['location']}"
    try:
        s = score_job(content, role=job["title"], company=job["company"], location=job["location"], career=cp)
    except Exception:
        s = {"smart_score": None, "breakdown": {}}
    top = ""
    bd = s.get("breakdown") or {}
    if bd:
        dim, v = max(bd.items(), key=lambda kv: kv[1]["score"] * kv[1]["weight"])
        top = f"{_DIM_LABEL.get(dim, dim)}: {v['reason']}"
    elif s.get("verdict") == "NEEDS_SETUP":
        top = "Complete your career profile to see fit"
    return {"fit": s.get("smart_score"), "verdict": s.get("verdict"), "top_reason": top}


# ─── Aggregation ─────────────────────────────────────────────────────────────

def _norm_key(j: dict) -> str:
    url = re.sub(r"[?#].*$", "", j["url"].lower()).rstrip("/")
    return url or f"{j['title'].lower()}|{j['company'].lower()}"


def search(keywords: str, location: str, max_jobs: int = 50, cp: dict | None = None,
           providers: dict | None = None, overall_timeout: float = OVERALL_TIMEOUT) -> dict:
    providers = providers if providers is not None else default_providers()
    terms = keyword_terms(keywords)
    stats = {name: {"name": name, "count": 0} for name in providers}
    collected: list[tuple[str, dict, float]] = []

    ex = ThreadPoolExecutor(max_workers=max(1, len(providers)))
    futs = {ex.submit(fn, keywords, location, max_jobs): name for name, fn in providers.items()}
    done, pending = wait(futs, timeout=overall_timeout)
    ex.shutdown(wait=False, cancel_futures=True)

    for f in pending:
        stats[futs[f]]["error"] = f"timed out after {overall_timeout:.0f}s"
    order = {name: i for i, name in enumerate(providers)}
    for f in done:
        name = futs[f]
        try:
            raw = f.result() or []
        except requests.HTTPError as e:
            stats[name]["error"] = f"HTTP {e.response.status_code if e.response is not None else '?'}"
            continue
        except Exception as e:  # per-provider isolation
            stats[name]["error"] = str(e)[:120] or type(e).__name__
            continue
        stats[name]["fetched"] = len(raw)
        for j in raw:
            if not j.get("title") or not j.get("url"):
                continue
            rel = keyword_relevance(j, terms)
            if rel <= 0 or not location_ok(j["location"], location, j.get("remote", False)):
                continue
            j["provider"] = name
            collected.append((name, j, rel))

    # Dedupe (URL, then title+company) keeping the most relevant copy.
    seen: dict[str, tuple[str, dict, float]] = {}
    tc_seen: set[str] = set()
    # Ties go to the provider listed first, so the result is deterministic.
    for item in sorted(collected, key=lambda t: (-t[2], order[t[0]])):
        k = _norm_key(item[1])
        tc = f"{item[1]['title'].lower()}|{item[1]['company'].lower()}"
        if k in seen or tc in tc_seen:
            continue
        seen[k] = item
        tc_seen.add(tc)

    cp = cp if cp is not None else _career_profile()
    jobs = []
    for name, j, rel in seen.values():
        j.update(score(j, cp))
        j["relevance"] = rel
        jobs.append(j)
    jobs.sort(key=lambda j: (j["fit"] if j["fit"] is not None else -1, j["relevance"]), reverse=True)
    jobs = jobs[:max_jobs]
    for j in jobs:
        stats[j["provider"]]["count"] += 1
    return {"jobs": jobs, "providers": list(stats.values())}


def _career_profile() -> dict:
    from user_settings import get_career_profile
    return get_career_profile()


def search_links(keywords: str, location: str) -> list[dict]:
    """Sites we don't scrape — offered as 'open search on site' links only."""
    kw = re.sub(r"\s+", "-", keywords.strip().lower())
    loc = re.sub(r"\s+", "-", (location or "india").strip().lower())
    return [
        {"name": "Naukri", "url": f"https://www.naukri.com/{kw}-jobs-in-{loc}"},
        {"name": "Wellfound", "url": f"https://wellfound.com/jobs?query={quote_plus(keywords)}"
                                     f"&location={quote_plus(location)}"},
    ]
