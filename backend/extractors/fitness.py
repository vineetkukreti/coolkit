"""Fitness checks — is a job post relevant to the user's profile?"""

import re

from user_settings import get_career_profile


# Legacy owner only (AI/ML career) — other users are matched against their own
# career profile target roles. See _is_relevant_for_profile().
# Roles that ARE relevant (whitelist)
KEEP_ROLES = [
    "ai engineer", "ml engineer", "machine learning engineer",
    "genai engineer", "generative ai", "llm engineer", "llm", "nlp",
    "deep learning engineer", "computer vision",
    "ai/ml", "ai & ml", "artificial intelligence",
    "ai researcher", "applied scientist",
    "mlops", "ml ops",
    "agentic ai", "ai agent", "agent developer", "autonomous agent",
    "multi-agent", "agent framework",
    "ai backend", "backend ai", "ai full stack", "full stack ai",
    "cv engineer",
    "clinical ai", "healthcare ai", "medical ai", "health ai",
    "biomedical ai", "clinical ml",
    # Python developer roles
    "python developer", "python engineer",
    "not specified",
]

# Roles that look relevant but are actually irrelevant
FALSE_POSITIVE_ROLES = [
    "java", "ruby", "golang", "go developer", "c++", "c#", ".net",
    "ios", "android", "mobile", "flutter", "react native",
    "frontend", "front end", "backend", "full stack", "fullstack",
    "devops", "sre", "cloud engineer", "infrastructure",
    "hardware", "embedded", "firmware", "electrical",
    "sales", "marketing", "hr", "recruiter", "talent",
    "product manager", "project manager", "scrum",
    "qa", "quality assurance", "sdet",
    "ui designer", "ux designer", "graphic design",
    "sme", "n/a",
    "nurse", "doctor", "physician", "therapist", "technician",
    "pharmacist", "radiologist", "pathologist", "surgeon",
    "dietitian", "physiotherapist", "dentist", "optometrist",
    "data scientist", "data science", "data analyst", "data analytics",
    "business analyst", "analytics engineer", "bi analyst",
    "data engineer", "etl engineer", "data architect", "data platform",
    "research analyst", "statistician",
]


_GENERIC_WORDS = {"and", "or", "of", "the", "a", "an", "for", "in", "at", "to", "&", "/", "-",
                  "senior", "junior", "sr", "jr", "lead", "head", "associate", "principal",
                  "staff", "intern", "trainee", "i", "ii", "iii"}


def _is_relevant_for_profile(role: str, cp: dict) -> bool:
    """Generic relevance: the title matches a target role, an alias, or shares
    at least half of a target role's meaningful words. No target roles → keep
    everything (neutral; the user hasn't told us what they want)."""
    targets = cp.get("target_roles") or []
    if not targets:
        return True
    role_lower = (role or "").lower()
    if not role_lower or role_lower in ("not specified", "n/a"):
        return True  # unknown title: don't drop, let scoring decide
    for t in targets:
        if t.lower() in role_lower:
            return True
    for aliases in (cp.get("role_keywords") or {}).values():
        if any(a and a.lower() in role_lower for a in aliases):
            return True
    rtoks = set(re.findall(r"[a-z0-9+#]+", role_lower)) - _GENERIC_WORDS
    for t in targets:
        ttoks = set(re.findall(r"[a-z0-9+#]+", t.lower())) - _GENERIC_WORDS
        if ttoks and len(rtoks & ttoks) / len(ttoks) >= 0.5:
            return True
    return False


def is_relevant_role(role: str, cp: dict | None = None) -> bool:
    """Check if the role is relevant to the current user's career profile.

    Non-owner users: matched against their own target roles (see
    _is_relevant_for_profile). Legacy owner: the original AI/ML rules below.

    Direct keep-list matches are checked first. As a fallback, any role that
    contains a core AI/ML term (ai, ml, llm, nlp, cv, genai, machine learning,
    computer vision, deep learning) together with an engineering/research term
    is considered relevant, unless it also contains a strong non-technical
    false-positive signal.
    """
    cp = cp if cp is not None else get_career_profile()
    if not cp.get("_legacy"):
        return _is_relevant_for_profile(role, cp)
    role_lower = role.lower()

    # 1. Explicit keep-list matches (e.g. "AI Engineer", "MLOps Engineer")
    if any(keep in role_lower for keep in KEEP_ROLES):
        return True

    # 2. Generic AI/ML + role-term fallback for compound titles like
    #    "AI Backend Engineer", "Python AI Developer", "LLM Research Scientist".
    has_core = bool(
        re.search(r'\b(ai|ml|llm|nlp|cv|genai)\b', role_lower)
        or 'machine learning' in role_lower
        or 'computer vision' in role_lower
        or 'deep learning' in role_lower
        or 'artificial intelligence' in role_lower
    )
    has_role = bool(re.search(r'\b(engineer|developer|scientist|researcher|specialist|architect)\b', role_lower))

    if has_core and has_role:
        strong_fps = [
            'product manager', 'project manager', 'program manager',
            'sales', 'marketing', 'business development',
            'hr ', 'human resources', 'recruiter', 'talent',
            'nurse', 'doctor', 'physician', 'therapist',
        ]
        if any(fp in role_lower for fp in strong_fps):
            return False
        return True

    # 3. Explicit false-positive list (e.g. "Java Developer", "Data Scientist")
    if any(fp in role_lower for fp in FALSE_POSITIVE_ROLES):
        return False

    return False


def experience_to_years(exp: str) -> tuple[int | None, int | None]:
    """Parse experience string to (min_years, max_years). None if not mentioned."""
    if not exp:
        return None, None
    exp = exp.lower()
    # Check range pattern first (e.g. "0-2 years") before fresher check
    m = re.search(r'(\d+)\s*[-\u2013to]+\s*(\d+)', exp)
    if m:
        return int(m.group(1)), int(m.group(2))
    if "fresher" in exp or (exp.startswith("0") and "+" not in exp):
        return 0, 0
    m = re.search(r'(\d+)\+?', exp)
    if m:
        n = int(m.group(1))
        return n, n + 2 if "+" in exp else n
    return None, None


def is_good_fit(role: str, experience: str) -> tuple[bool, str]:
    """Check if a post fits the current user's target roles and seniority.
    Returns (keep, reason)."""
    cp = get_career_profile()
    if not is_relevant_role(role, cp):
        return False, f"irrelevant-role:{role[:25]}"

    years = cp.get("years_experience")
    min_yr, max_yr = experience_to_years(experience)
    if min_yr is not None and years not in (None, ""):
        if max_yr == 0 and years >= 1:
            return False, "fresher-only"
        if min_yr >= years + 4:
            return False, f"too-senior:{min_yr}yr+"

    return True, "ok"
