// Career profile contract: GET/PUT /api/settings/career-profile.
// Field names mirror backend/user_settings.py (CAREER_FIELDS); unknown fields are rejected on PUT.
// Every career-related default is empty — nothing assumes a particular job, industry or country.

export const EMPTY_CAREER_PROFILE = {
  headline: '',
  target_roles: [],
  seniority: '',
  years_experience: '',
  skills: {},
  domains: [],
  domain_keywords: [],
  locations: [],
  remote_pref: '',
  min_salary: '',
  salary_currency: '',
  summary: '',
  excluded_companies: [],
  job_types: [],
  languages: [],
}

export const SENIORITY = [
  { value: 'intern', label: 'Intern' },
  { value: 'entry', label: 'Entry level' },
  { value: 'junior', label: 'Junior' },
  { value: 'mid', label: 'Mid level' },
  { value: 'senior', label: 'Senior' },
  { value: 'lead', label: 'Lead / Principal' },
  { value: 'manager', label: 'Manager' },
  { value: 'director', label: 'Director' },
  { value: 'executive', label: 'Executive' },
]

export const REMOTE_PREFS = [
  { value: 'remote', label: 'Remote' },
  { value: 'hybrid', label: 'Hybrid' },
  { value: 'onsite', label: 'On-site' },
  { value: 'any', label: 'Open to any' },
]

export const JOB_TYPES = [
  { value: 'full_time', label: 'Full-time' },
  { value: 'part_time', label: 'Part-time' },
  { value: 'contract', label: 'Contract' },
  { value: 'temporary', label: 'Temporary' },
  { value: 'internship', label: 'Internship' },
  { value: 'freelance', label: 'Freelance' },
]

export const CURRENCIES = ['USD', 'EUR', 'GBP', 'INR', 'CAD', 'AUD', 'SGD', 'AED', 'JPY', 'CHF', 'SEK', 'NZD', 'ZAR', 'BRL', 'MXN']

// Broad, cross-industry suggestions (datalist hints only — never defaults).
export const INDUSTRY_SUGGESTIONS = [
  'Healthcare', 'Finance', 'Retail', 'Education', 'Manufacturing', 'Software', 'Hospitality',
  'Logistics', 'Government', 'Non-profit', 'Media', 'Real estate', 'Energy', 'Telecommunications',
  'Consulting', 'Insurance', 'Construction', 'Legal', 'Automotive', 'Pharmaceuticals',
]

/** Normalise an API payload into the editable shape (fills gaps, coerces types). */
export function normalizeCareerProfile(p = {}) {
  const out = { ...EMPTY_CAREER_PROFILE }
  for (const k of Object.keys(EMPTY_CAREER_PROFILE)) {
    const v = p[k]
    if (v === undefined || v === null) continue
    if (Array.isArray(EMPTY_CAREER_PROFILE[k])) out[k] = Array.isArray(v) ? v.filter(Boolean).map(String) : []
    else if (k === 'skills') out[k] = v && typeof v === 'object' && !Array.isArray(v) ? { ...v } : {}
    else out[k] = v
  }
  // Backend stores 0 for "no minimum"; show it as blank.
  if (!out.min_salary) out.min_salary = ''
  if (out.years_experience === null) out.years_experience = ''
  return out
}

/** Payload for PUT: numbers as numbers, blanks as null. */
export function serializeCareerProfile(p) {
  const num = (v) => (v === '' || v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v))
  const out = {}
  for (const k of Object.keys(EMPTY_CAREER_PROFILE)) out[k] = p[k]
  return { ...out, years_experience: num(p.years_experience), min_salary: num(p.min_salary) ?? 0 }
}

/** Client-side completeness (server's `missing` wins when present). */
export function localMissing(p) {
  const m = []
  if (!p.target_roles?.length) m.push('target_roles')
  if (!Object.keys(p.skills || {}).length) m.push('skills')
  if (!p.locations?.length && !['remote', 'any'].includes(p.remote_pref)) m.push('locations_or_remote')
  return m
}

export const MISSING_LABELS = {
  target_roles: 'target roles',
  skills: 'skills',
  locations: 'locations',
  locations_or_remote: 'locations (or choose remote)',
  seniority: 'seniority',
  years_experience: 'years of experience',
  domains: 'industries',
  remote_pref: 'work mode',
  min_salary: 'minimum salary',
  salary_currency: 'currency',
  job_types: 'job types',
}
