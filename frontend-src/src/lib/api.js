const BASE = (import.meta.env.VITE_API_URL || '') + '/api'

const TOKEN_KEY = 'coolkit_token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

async function request(path, options = {}) {
  const headers = { ...options.headers }
  if (options.body) {
    headers['Content-Type'] = 'application/json'
  }
  const token = tokenStore.get()
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  const res = await fetch(`${BASE}${path}`, {
    headers,
    ...options,
  })
  if (res.status === 401 && !path.startsWith('/auth/')) {
    // Token missing/expired — drop it and bounce to login.
    tokenStore.clear()
    if (window.location.pathname !== '/login') {
      window.location.href = '/login'
    }
    throw new Error('Session expired — please log in again.')
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    const detail = typeof err.detail === 'string' ? err.detail : null
    const e = new Error(detail || err.message || 'Request failed')
    e.status = res.status
    // Machine-readable code, e.g. 'ai_not_configured' or 'resume_unreadable'.
    e.code = err.code || err.error_code || (err.detail && typeof err.detail === 'object' ? err.detail.code : undefined)
    if (!detail && err.detail && typeof err.detail === 'object' && err.detail.message) e.message = err.detail.message
    throw e
  }
  return res.json()
}

/** Multipart upload that carries the auth token (plain fetch() would drop it). */
async function upload(path, file) {
  const form = new FormData()
  form.append('file', file)
  const token = tokenStore.get()
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    body: form,
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    const e = new Error((typeof err.detail === 'string' && err.detail) || 'Upload failed')
    e.status = res.status
    throw e
  }
  return res.json()
}

export const api = {
  // Auth
  register: (data) => request('/auth/register', { method: 'POST', body: JSON.stringify(data) }),
  login: (data) => request('/auth/login', { method: 'POST', body: JSON.stringify(data) }),
  me: () => request('/auth/me'),
  // Getting-started journey + feature gates. Both may 404 on older servers.
  getJourney: () => request('/journey'),          // {steps:[{key,done}], next}
  getCapabilities: () => request('/me/capabilities'), // {browser_automation, mailbox_configured, ai_configured, profile_complete, resume_uploaded}

  // Profile & stats
  getProfile: () => request('/profile'),
  getStats: () => request('/stats'),
  // Job search
  searchJobs: (data) => request('/search', { method: 'POST', body: JSON.stringify(data) }),

  // Browser control
  startBrowser: () => request('/browser/start', { method: 'POST' }),
  // Job-site logins for the setup wizard (LinkedIn, Naukri). Owner-only.
  getJobSites: () => request('/browser/sites'),
  openJobSiteLogin: (site) => request(`/browser/sites/${site}/login`, { method: 'POST' }),
  stopBrowser: () => request('/browser/stop', { method: 'POST' }),
  openLogin: () => request('/browser/login', { method: 'POST' }),
  checkLogin: () => request('/browser/check-login', { method: 'POST' }),
  getBrowserStatus: () => request('/browser/status'),

  // Manual apply/skip
  // Save a job to the tracker (lands in Pipeline). Reuses the extension endpoint.
  saveToPipeline: (job) => request('/pipeline/save-job', { method: 'POST', body: JSON.stringify({ title: job.title || '', company: job.company || '', url: job.url, location: job.location || '', platform: job.provider || job.platform || '', description: job.description || null, fit: job.fit ?? null }) }),
  saveJob: (job) => request('/extension/save-job', { method: 'POST', body: JSON.stringify({ url: job.url, title: job.title || '', company: job.company || '', location: job.location || '', status: 'pending' }) }),
  markApplied: (data) => request('/apply', { method: 'POST', body: JSON.stringify(data) }),
  markSkipped: (data) => request('/skip', { method: 'POST', body: JSON.stringify(data) }),

  // Applications history
  getApplications: () => request('/applications'),

  // DB posts
  getPosts: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request(`/db/posts?${qs}`)
  },
  getDbStats: () => request('/db/stats'),
  getOutreachReady: () => request('/db/outreach-ready'),
  findEmailForPost: (postId) => request(`/db/posts/${postId}/find-email`, { method: 'POST' }),

  // Email
  verifyEmail: (email, company = '') => request('/email/verify', { method: 'POST', body: JSON.stringify({ email, company }) }),
  generateEmail: (data) => request('/email/generate', { method: 'POST', body: JSON.stringify(data) }),
  sendEmail: (data) => request('/email/send', { method: 'POST', body: JSON.stringify(data) }),
  bulkGenerate: (data) => request('/email/bulk-generate', { method: 'POST', body: JSON.stringify(data) }),
  bulkSend: (data = {}) => request('/email/bulk-send', { method: 'POST', body: JSON.stringify(data) }),
  getEmailWorkerStatus: () => request('/email/worker-status'),
  stopEmailWorker: (task) => request(`/email/worker-stop${task ? `?task=${task}` : ''}`, { method: 'POST' }),
  saveDraft: (data) => request('/email/save-draft', { method: 'POST', body: JSON.stringify(data) }),
  pasteExtract: (rawText) => request('/email/paste-extract', { method: 'POST', body: JSON.stringify({ raw_text: rawText }) }),
  getPasteHistory: () => request('/email/paste-history'),
  getSkillDemand: () => request('/email/skill-demand'),
  backfillSkills: () => request('/email/backfill-skills', { method: 'POST' }),
  getEmailHistory: () => request('/email/history'),
  getEmailConfig: () => request('/email/config-status'),

  // Address quality report
  getAddressQuality: () => request('/email/address-quality'),

  // Manual email status update
  updateEmailStatus: (outreachId, status) => request('/email/update-status', { method: 'POST', body: JSON.stringify({ outreach_id: outreachId, status }) }),

  // Scraper
  startScraper: (data) => request('/scraper/start', { method: 'POST', body: JSON.stringify(data) }),
  stopScraper: (source) => request(`/scraper/stop${source ? `?source=${source}` : ''}`, { method: 'POST' }),
  getScraperStatus: () => request('/scraper/status'),
  getScraperSources: () => request('/scraper/sources'),

  // ATS Scanner
  atsCompanies: () => request('/ats/companies'),
  atsScan: () => request('/ats/scan', { method: 'POST' }),

  // Settings
  getAllSettings: () => request('/settings/all'),
  saveProfile: (data) => request('/settings/profile', { method: 'POST', body: JSON.stringify(data) }),
  getSearchConfig: () => request('/settings/search-config'),
  saveSearchConfig: (data) => request('/settings/search-config', { method: 'POST', body: JSON.stringify(data) }),
  saveSMTP: (data) => request('/settings/smtp', { method: 'POST', body: JSON.stringify(data) }),
  saveNvidia: (data) => request('/settings/nvidia', { method: 'POST', body: JSON.stringify(data) }),
  saveGemini: (data) => request('/settings/gemini', { method: 'POST', body: JSON.stringify(data) }),
  testEmail: () => request('/settings/test-email', { method: 'POST' }),
  uploadResume: (file) => upload('/settings/upload-resume', file),
  getResumeStatus: () => request('/settings/resume-status'),
  // Career profile (per-user job preferences). 404 => backend not deployed yet.
  getCareerProfile: () => request('/settings/career-profile').then((r) => ({ ...r, profile: r.career_profile })),
  saveCareerProfile: (profile) => request('/settings/career-profile', { method: 'PUT', body: JSON.stringify(profile) }).then((r) => ({ ...r, profile: r.career_profile })),
  // Optional: parse the uploaded resume into a career-profile draft. May 404.
  careerProfileFromResume: () => request('/settings/career-profile/suggest-from-resume', { method: 'POST', body: JSON.stringify({}) }).then((r) => ({ ...r, profile: r.suggestions })),
  // AI provider keys. Remove = save an empty key. Test may 404 until the backend adds it.
  removeAiKey: (provider) => request(`/settings/${provider}`, { method: 'POST', body: JSON.stringify({ api_key: '' }) }),
  testAiProvider: (provider) => request('/settings/test-ai', { method: 'POST', body: JSON.stringify({ provider }) }),

  // Pipeline
  getPipeline: () => request('/pipeline'),
  getPipelineStats: () => request('/pipeline/stats'),
  getPipelineLead: (id) => request(`/pipeline/lead/${id}`),
  updatePipelineStage: (data) => request('/pipeline/update-stage', { method: 'POST', body: JSON.stringify(data) }),
  addPipelineNote: (data) => request('/pipeline/add-note', { method: 'POST', body: JSON.stringify(data) }),
  syncPipeline: () => request('/pipeline/sync', { method: 'POST' }),

  // Follow-up
  getFollowupStatus: () => request('/followup/status'),
  recordFollowup: (outreachId) => request('/followup/record', { method: 'POST', body: JSON.stringify({ outreach_id: outreachId }) }),
  autoFollowup: () => request('/followup/auto-send', { method: 'POST' }),
  previewFollowup: (outreachId) => request(`/followup/preview/${outreachId}`, { method: 'POST' }),
  getFollowupWorkerStatus: () => request('/followup/worker-status'),
  stopFollowupWorker: () => request('/followup/worker-stop', { method: 'POST' }),

  // Email connections
  getEmailConnections: (postId) => request(`/email/connections/${postId}`),

  // Email Stats & Tracking
  getEmailStats: () => request('/email/stats'),
  classifyFailures: () => request('/email/classify-failures', { method: 'POST' }),

  // IMAP Reply Detection
  checkReplies: () => request('/email/check-replies', { method: 'POST' }),
  startImapPolling: () => request('/email/imap-start', { method: 'POST' }),
  stopImapPolling: () => request('/email/imap-stop', { method: 'POST' }),
  getImapStatus: () => request('/email/imap-status'),
  deepScanReplies: (since = '01-Mar-2026') => request(`/email/deep-scan?since=${encodeURIComponent(since)}`, { method: 'POST' }),
  reclassifyReplies: () => request('/email/reclassify', { method: 'POST' }),
  getReplyBreakdown: () => request('/email/reply-breakdown'),

  // Analytics – Outreach Insights
  getPatterns: () => request('/analytics/patterns'),
  getConversion: () => request('/analytics/conversion'),

  // Server Logs
  getLogs: (level = '', limit = 100, search = '') => request(`/logs?level=${level}&limit=${limit}&search=${encodeURIComponent(search)}`),
  getErrors: (limit = 50) => request(`/logs/errors?limit=${limit}`),
  getLogFile: (lines = 200) => request(`/logs/file?lines=${lines}`),

  // Startup Leads
  getLeads: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request(`/leads?${qs}`)
  },
  getLeadsStats: () => request('/leads/stats'),
  getLeadsSources: () => request('/leads/sources'),
  getLead: (id) => request(`/leads/${id}`),
  updateLead: (id, data) => request(`/leads/${id}/update`, { method: 'POST', body: JSON.stringify(data) }),
  importLeads: () => request('/leads/import', { method: 'POST' }),

  // AI Tools
  getClipboard: () => request('/clipboard'),
  evaluateJob: (jdText) => request('/tools/evaluate', { method: 'POST', body: JSON.stringify({ jd_text: jdText }) }),
  generateOutreach: (data) => request('/tools/outreach', { method: 'POST', body: JSON.stringify(data) }),
  deepDive: (data) => request('/tools/deep-dive', { method: 'POST', body: JSON.stringify(data) }),
  tailorCv: (jdText) => request('/tools/tailor-cv', { method: 'POST', body: JSON.stringify({ jd_text: jdText }) }),
  interviewPrep: (data) => request('/tools/interview-prep', { method: 'POST', body: JSON.stringify(data) }),
  coverLetter: (data) => request('/copilot/cover-letter', { method: 'POST', body: JSON.stringify(data) }),
  salaryEstimate: (data) => request('/copilot/salary', { method: 'POST', body: JSON.stringify(data) }),
  linkedinOptimize: (data) => request('/copilot/linkedin', { method: 'POST', body: JSON.stringify(data) }),
  mockQuestion: (data) => request('/copilot/mock-interview/question', { method: 'POST', body: JSON.stringify(data) }),
  mockGrade: (data) => request('/copilot/mock-interview/grade', { method: 'POST', body: JSON.stringify(data) }),
  getGoals: () => request('/goals'),
  setGoals: (goals) => request('/goals', { method: 'POST', body: JSON.stringify(goals) }),
  getAnswerBank: () => request('/answer-bank'),

  // Resume Builder
  resumeScan: () => request('/resume-builder/scan', { method: 'POST' }),
  resumeScanStatus: () => request('/resume-builder/scan/status'),
  resumeSnapshot: () => request('/resume-builder/snapshot'),
  resumeSaveSnapshot: (id, snapshot) => request(`/resume-builder/snapshot/${id}`, { method: 'PUT', body: JSON.stringify({ snapshot }) }),
  resumeRoles: () => request('/resume-builder/roles'),
  resumeGenerate: (data) => request('/resume-builder/generate', { method: 'POST', body: JSON.stringify(data) }),
  deleteAnswer: (id) => request(`/answer-bank/${id}`, { method: 'DELETE' }),

  // Auto-Apply
  startAutoApply: (data) => request('/auto-apply/start', { method: 'POST', body: JSON.stringify(data) }),
  getAutopilot: () => request('/autopilot'),
  saveAutopilot: (data) => request('/autopilot', { method: 'PUT', body: JSON.stringify(data) }),
  runAutopilotNow: () => request('/autopilot/run-now', { method: 'POST' }),
  stopAutoApply: () => request('/auto-apply/stop', { method: 'POST' }),
  reviewAutoApply: (decision) => request('/auto-apply/review', { method: 'POST', body: JSON.stringify({ decision }) }),
  getAutoApplyStatus: () => request('/auto-apply/status'),
  getAutoApplyQuota: () => request('/auto-apply/quota'),

  // Quality Dashboard & Smart Filter
  getQualityDashboard: () => request('/dashboard/quality'),
  getSmartFilterStats: () => request('/smart-filter/stats'),
  getSmartFilterTop: () => request('/smart-filter/top'),
  scoreAllJobs: () => request('/smart-filter/score-all', { method: 'POST' }),
  getSendTimeStats: () => request('/email/send-time-stats'),
  getAbStats: () => request('/email/ab-stats'),
  scanCompany: (company) => request('/company/scan', { method: 'POST', body: JSON.stringify({ company }) }),
  getConnections: (company) => request('/company/connections', { method: 'POST', body: JSON.stringify({ company }) }),
  getResumeVariants: () => request('/resumes/variants'),
  uploadVariantResume: (variantName, file) => upload(`/resumes/variants/${encodeURIComponent(variantName)}/upload`, file),
  testResumeSelection: (data) => request('/resumes/test-selection', { method: 'POST', body: JSON.stringify(data) }),

  // Lead Enrichment
  startEnrichment: (data = {}) => request('/leads/enrich/start', { method: 'POST', body: JSON.stringify(data) }),
  getEnrichmentStatus: () => request('/leads/enrich/status'),
  stopEnrichment: (target) => request(`/leads/enrich/stop${target ? `?target=${target}` : ''}`, { method: 'POST' }),
  enrichSingleLead: (id) => request(`/leads/enrich/single/${id}`, { method: 'POST' }),

  // Bounce Detection
  checkBounces: () => request('/email/check-bounces', { method: 'POST' }),

  // Smart Filter – Individual Scoring
  smartFilterScore: (data) => request('/smart-filter/score', { method: 'POST', body: JSON.stringify(data) }),

  // Liveness Check
  livenessCheck: (data) => request('/liveness/check', { method: 'POST', body: JSON.stringify(data) }),
  livenessScan: () => request('/liveness/scan', { method: 'POST' }),

  // Resume Selection
  selectResume: (data) => request('/resumes/select', { method: 'POST', body: JSON.stringify(data) }),

  // Orchestrator – Daily Cycle
  startDailyCycle: (data = {}) => request('/orchestrator/start', { method: 'POST', body: JSON.stringify(data) }),
  stopDailyCycle: () => request('/orchestrator/stop', { method: 'POST' }),
  getOrchestratorStatus: () => request('/orchestrator/status'),

  // Application Export
  exportApplications: () => fetch('/api/applications/export').then(res => {
    if (!res.ok) throw new Error('Export failed')
    return res.blob()
  }),

  // Ghost Job Detection
  getGhostStats: () => request('/ghost/stats'),
  scanGhostJobs: (limit = 100) => request(`/ghost/scan?limit=${limit}`, { method: 'POST' }),
  checkGhostScore: (postId) => request(`/ghost/check/${postId}`),

  // ATS Resume Scoring
  getAtsScore: (jdText) => request('/ats/score', { method: 'POST', body: JSON.stringify({ jd_text: jdText }) }),
  getAtsScoreForPost: (postId) => request(`/ats/score/${postId}`),
  extractJdKeywords: (jdText) => request('/ats/extract-keywords', { method: 'POST', body: JSON.stringify({ jd_text: jdText }) }),

  // Quality Gate
  qualityGateCheck: (data) => request('/quality-gate/check', { method: 'POST', body: JSON.stringify(data) }),
  qualityGateBatch: (limit = 50) => request(`/quality-gate/batch?limit=${limit}`),
  qualityGateTiers: () => request('/quality-gate/tiers'),

  // Skills Intelligence
  getSkillsDashboard: () => request('/skills/dashboard'),
  analyzeSkills: (data = {}) => request('/skills/analyze', { method: 'POST', body: JSON.stringify(data) }),
  getAnalysisStatus: () => request('/skills/analysis-status'),
  getSkillsGaps: () => request('/skills/gaps'),
  getSkillsTrends: () => request('/skills/trends'),
  refreshSkillsTrends: () => request('/skills/trends/refresh', { method: 'POST' }),
  getSkillsNews: () => request('/skills/news'),
  refreshSkillsNews: () => request('/skills/news/refresh', { method: 'POST' }),

  // Market Intel (per-role, from the user's own scraped jobs)
  getMarketRoles: () => request('/market/roles'),
  getMarketRole: (role) => request(`/market/role?role=${encodeURIComponent(role)}`),
  marketImproveResume: (data) => request('/market/improve-resume', { method: 'POST', body: JSON.stringify(data) }),
  marketLearningPlan: (data) => request('/market/learning-plan', { method: 'POST', body: JSON.stringify(data) }),
  marketWebTrends: (role) => request('/market/web-trends', { method: 'POST', body: JSON.stringify({ role }) }),

  // Resume Tailor
  tailorResume: (data) => request('/resume-tailor/generate', { method: 'POST', body: JSON.stringify(data) }),
  getResumeBank: () => request('/resume-tailor/bank'),
  saveResumeBank: (bank) => request('/resume-tailor/bank', { method: 'PUT', body: JSON.stringify({ bank }) }),
  saveTailorSettings: (data) => request('/resume-tailor/settings', { method: 'PUT', body: JSON.stringify(data) }),
  // Authenticated file fetch → object URL (iframes/links can't send the bearer token).
  tailoredFileUrl: async (file) => {
    const token = tokenStore.get()
    const res = await fetch(`${BASE}/resume-tailor/file/${file.split('/').map(encodeURIComponent).join('/')}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) throw new Error('Could not load the resume file')
    return URL.createObjectURL(await res.blob())
  },

  // Agent Hub
  getAgentConnectors: () => request('/agents/connectors'),
  saveAgentConnectors: (data) => request('/agents/connectors', { method: 'PUT', body: JSON.stringify(data) }),
  testAgentBrowser: (data = {}) => request('/agents/connectors/test-browser', { method: 'POST', body: JSON.stringify(data) }),
  getAgentCatalog: () => request('/agents/catalog'),
  getAgentSquads: () => request('/agents/squads'),
  spawnAgentSquad: (squad, data = {}) => request(`/agents/squads/${squad}`, { method: 'POST', body: JSON.stringify(data) }),
  createAgentRun: (data) => request('/agents/runs', { method: 'POST', body: JSON.stringify(data) }),
  getAgentRuns: (status = '') => request(`/agents/runs${status ? `?status=${encodeURIComponent(status)}` : ''}`),
  getAgentRun: (id) => request(`/agents/runs/${id}`),
  reviewAgentRun: (id, data) => request(`/agents/runs/${id}/review`, { method: 'POST', body: JSON.stringify(data) }),

  // Inbox Tracker
  scanInbox: (since) => request(`/inbox/scan${since ? '?since=' + encodeURIComponent(since) : ''}`, { method: 'POST' }),
  getJobEmails: (type = '', includeHandled = false) => request(`/inbox/emails?type=${encodeURIComponent(type)}&include_handled=${includeHandled}`),
  setJobEmailHandled: (id, handled = true) => request(`/inbox/emails/${id}/handled`, { method: 'POST', body: JSON.stringify({ handled }) }),
  draftJobEmailReply: (id) => request(`/inbox/emails/${id}/draft-reply`, { method: 'POST' }),
  classifyEmail: (subject, body, from) => request('/inbox/classify', { method: 'POST', body: JSON.stringify({ subject, body, from }) }),

  // Funnel Analytics
  getPipelineFunnel: () => request('/pipeline/funnel'),

  // Social Studio (Instagram drafts; publishing only via approve/schedule)
  getSocialPosts: (status = '') => request(`/social/posts${status ? `?status=${encodeURIComponent(status)}` : ''}`),
  getSocialPost: (id) => request(`/social/posts/${id}`),
  generateSocialPost: (data) => request('/social/generate', { method: 'POST', body: JSON.stringify(data) }),
  editSocialPost: (id, data) => request(`/social/posts/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  approveSocialPost: (id) => request(`/social/posts/${id}/approve`, { method: 'POST' }),
  scheduleSocialPost: (id, scheduledAt) => request(`/social/posts/${id}/schedule`, { method: 'POST', body: JSON.stringify({ scheduled_at: scheduledAt }) }),
  rejectSocialPost: (id) => request(`/social/posts/${id}/reject`, { method: 'POST' }),
  deleteSocialPost: (id) => request(`/social/posts/${id}`, { method: 'DELETE' }),
  getSocialSettings: () => request('/social/settings'),
  saveSocialSettings: (data) => request('/social/settings', { method: 'PUT', body: JSON.stringify(data) }),
  testSocialConnection: () => request('/social/test-connection', { method: 'POST' }),
  getSocialSources: () => request('/social/sources'),
  /** Authenticated media preview as an object URL (caller revokes it). */
  socialMediaUrl: async (id, name) => {
    const token = tokenStore.get()
    const res = await fetch(`${BASE}/social/posts/${id}/media/${encodeURIComponent(name)}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) throw new Error('Could not load media')
    return URL.createObjectURL(await res.blob())
  },
}
