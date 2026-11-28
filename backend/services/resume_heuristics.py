"""Non-LLM fallback for career-profile suggestions.

Used when the user has no AI key configured (or the provider fails). Pure
keyword/regex heuristics over the resume text — deliberately conservative: it
only returns things that literally appear in the resume. Field-agnostic word
lists (tech, healthcare, HR, sales, finance, ops...) so it doesn't assume a
tech career.
"""

from __future__ import annotations

import re

# Job-title heads; matched with an optional seniority/qualifier prefix.
_TITLE_HEADS = (
    "software engineer", "software developer", "backend engineer", "frontend engineer",
    "full stack developer", "full stack engineer", "data scientist", "data analyst",
    "data engineer", "machine learning engineer", "ml engineer", "ai engineer",
    "devops engineer", "site reliability engineer", "cloud engineer", "qa engineer",
    "test engineer", "mobile developer", "android developer", "ios developer",
    "web developer", "product manager", "project manager", "program manager",
    "engineering manager", "business analyst", "ux designer", "ui designer",
    "product designer", "graphic designer", "security engineer", "solutions architect",
    "research scientist", "research engineer", "hr generalist", "hr manager",
    "recruiter", "talent acquisition specialist", "sales executive", "account executive",
    "account manager", "business development manager", "marketing manager",
    "digital marketing specialist", "content writer", "accountant", "financial analyst",
    "operations manager", "customer success manager", "customer support specialist",
    "registered nurse", "nurse", "pharmacist", "physician", "medical officer",
    "clinical research associate", "lab technician", "teacher", "consultant",
)
_TITLE_PREFIX = r"(?:(?:senior|sr\.?|junior|jr\.?|lead|principal|staff|associate|head of)\s+)?"

_SKILLS = (
    # tech
    "python", "java", "javascript", "typescript", "c++", "c#", "go", "rust", "sql",
    "react", "node.js", "django", "flask", "fastapi", "spring", "aws", "azure", "gcp",
    "docker", "kubernetes", "terraform", "linux", "git", "postgresql", "mysql",
    "mongodb", "redis", "kafka", "spark", "pandas", "numpy", "pytorch", "tensorflow",
    "scikit-learn", "machine learning", "deep learning", "nlp", "computer vision",
    "llm", "data analysis", "tableau", "power bi", "excel", "figma", "rest api",
    "graphql", "ci/cd", "agile", "scrum", "jira",
    # healthcare
    "hl7", "fhir", "dicom", "ehr", "emr", "patient care", "clinical research",
    # business / people
    "recruiting", "onboarding", "payroll", "employee relations", "sales", "crm",
    "salesforce", "hubspot", "seo", "content marketing", "social media",
    "negotiation", "budgeting", "forecasting", "accounting", "financial modeling",
    "project management", "stakeholder management", "customer service",
    "communication", "leadership",
)

_LOCATIONS = (
    "bangalore", "bengaluru", "mumbai", "delhi", "new delhi", "gurgaon", "gurugram",
    "noida", "hyderabad", "chennai", "pune", "kolkata", "ahmedabad", "kochi",
    "london", "manchester", "edinburgh", "dublin", "berlin", "munich", "amsterdam",
    "paris", "new york", "san francisco", "seattle", "boston", "austin", "chicago",
    "los angeles", "toronto", "vancouver", "sydney", "melbourne", "singapore",
    "dubai", "india", "united kingdom", "uk", "usa", "united states", "germany",
    "canada", "australia", "remote",
)


def _find(text_l: str, term: str) -> int:
    """Count whole-word occurrences of `term` (handles c++, node.js, ci/cd)."""
    pat = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9+#])"
    return len(re.findall(pat, text_l))


def _years(text_l: str):
    nums = [int(n) for n in re.findall(r"(\d{1,2})\+?\s*(?:years|yrs)", text_l)]
    nums = [n for n in nums if 0 < n <= 50]
    return max(nums) if nums else None


def extract_suggestions(text: str) -> dict:
    """Career-profile suggestions from plain resume text. Only fields with values."""
    text_l = (text or "").lower()
    out: dict = {}

    roles = []
    for head in _TITLE_HEADS:
        for m in re.finditer(r"(?<![a-z])" + _TITLE_PREFIX + re.escape(head) + r"(?![a-z])", text_l):
            title = m.group(0).strip().title().replace("Sr.", "Senior").replace("Jr.", "Junior")
            if title.lower() not in {r.lower() for r in roles}:
                roles.append(title)
    # Prefer longer (more specific) titles; drop ones contained in another.
    roles.sort(key=len, reverse=True)
    deduped = [r for i, r in enumerate(roles)
               if not any(r.lower() in o.lower() for o in roles[:i])]
    if deduped:
        out["target_roles"] = deduped[:6]

    skills = {}
    for s in _SKILLS:
        n = _find(text_l, s)
        if n:
            skills[s] = 5 if n >= 4 else 4 if n >= 3 else 3 if n == 2 else 2
    if skills:
        top = sorted(skills.items(), key=lambda kv: -kv[1])[:25]
        out["skills"] = dict(top)

    locs = []
    for loc in _LOCATIONS:
        if loc != "remote" and _find(text_l, loc):
            locs.append(loc.upper() if loc in ("uk", "usa") else loc.title())
    if locs:
        out["locations"] = locs[:5]
    if _find(text_l, "remote"):
        out["remote_pref"] = "remote"

    yrs = _years(text_l)
    if yrs is not None:
        out["years_experience"] = yrs
    return out
