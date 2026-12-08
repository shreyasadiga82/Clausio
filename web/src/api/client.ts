import type {
  ActivityEvent,
  AppSettings,
  AskableSummary,
  AskResponse,
  AuthStatus,
  AuthUser,
  ConsistencyReport,
  DocumentDetail,
  DocumentSummary,
  EvalResults,
  ExtractedItem,
  ExtractionReport,
  KBView,
  Provenance,
  QAHistoryItem,
  RequirementResult,
  Rule,
  RuleWhyNotResponse,
  TeachRuleResponse,
  UserRole,
  WhatIfResponse,
} from '../types/clausio'

const BASE_URL = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    credentials: 'same-origin',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  if (!res.ok) {
    const text = await res.text()
    try {
      const parsed = JSON.parse(text) as { detail?: unknown }
      if (typeof parsed.detail === 'string') {
        throw new Error(parsed.detail)
      }
      if (parsed.detail && typeof parsed.detail === 'object') {
        const d = parsed.detail as { message?: string }
        if (d.message) throw new Error(d.message)
      }
    } catch (e) {
      if (e instanceof Error && e.message && !text.startsWith('{')) throw e
      if (e instanceof Error && text.startsWith('{') && e.message !== text) throw e
    }
    throw new Error(`HTTP ${res.status}: ${text}`)
  }
  return (await res.json()) as T
}

export const api = {
  // Authentication & OAuth & Email OTP
  getAuthStatus: () => requestJson<AuthStatus>('/auth/status'),
  bootstrapAdmin: (payload: { email: string; name: string; password: string }) =>
    requestJson<{ user: AuthUser }>('/auth/bootstrap-admin', { method: 'POST', body: JSON.stringify(payload) }),
  registerUser: (payload: { email: string; name: string; password: string }) =>
    requestJson<{ user: AuthUser }>('/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  loginPassword: (payload: { email: string; password: string }) =>
    requestJson<{ user: AuthUser }>('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  logout: () => requestJson<{ status: string }>('/auth/logout', { method: 'POST' }),
  requestOtp: (email: string, purpose: 'login' | 'verify' | 'reset') =>
    requestJson<{ status: string; expires_in: number }>('/auth/otp/request', {
      method: 'POST',
      body: JSON.stringify({ email, purpose }),
    }),
  verifyOtp: (email: string, code: string, purpose: 'login' | 'verify' | 'reset') =>
    requestJson<{ verified: boolean; user?: AuthUser }>('/auth/otp/verify', {
      method: 'POST',
      body: JSON.stringify({ email, code, purpose }),
    }),
  resetPassword: (email: string, code: string, new_password: string) =>
    requestJson<{ status: string }>('/auth/password/reset', {
      method: 'POST',
      body: JSON.stringify({ email, code, new_password }),
    }),
  oauthLoginUrl: (provider: 'google' | 'github') => `${BASE_URL}/auth/oauth/${provider}/login`,
  eventsStreamUrl: `${BASE_URL}/events/stream`,

  // Admin user & SMTP management
  adminListUsers: () => requestJson<AuthUser[]>('/admin/users'),
  adminUpdateUserRole: (userId: string, role: UserRole) =>
    requestJson<AuthUser>(`/admin/users/${encodeURIComponent(userId)}/role`, {
      method: 'PATCH',
      body: JSON.stringify({ role }),
    }),
  adminDeleteUser: (userId: string) =>
    requestJson<{ status: string; user_id: string }>(`/admin/users/${encodeURIComponent(userId)}`, {
      method: 'DELETE',
    }),
  adminTestSmtp: () => requestJson<{ status: string; recipient: string }>('/admin/smtp/test', { method: 'POST' }),

  // Documents
  getDocuments: () => requestJson<DocumentSummary[]>('/documents'),
  getDocument: (docId: string) => requestJson<DocumentDetail>(`/documents/${encodeURIComponent(docId)}`),
  uploadDocument: async (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch(`${BASE_URL}/documents`, {
      method: 'POST',
      body: fd,
      credentials: 'same-origin',
    })
    if (!res.ok) throw new Error(await res.text())
    return (await res.json()) as { document: DocumentDetail; extraction: ExtractionReport; kb_version: number }
  },
  deleteDocument: (docId: string) =>
    requestJson<{ deleted: boolean; doc_id: string; kb_version: number }>(
      `/documents/${encodeURIComponent(docId)}`,
      { method: 'DELETE' },
    ),
  getAskableSummary: () => requestJson<AskableSummary>('/kb/askable'),
  getKB: () => requestJson<KBView>('/kb'),
  getRules: () => requestJson<{ version: number; rules: Rule[]; dsl_text: string }>('/rules'),
  updateRules: (dsl_text: string, replace_all = false) =>
    requestJson<{ version: number; rules_count: number; validation: { valid: boolean; errors: { message: string }[]; warnings: { message: string }[] }; diff: Record<string, unknown> }>(
      '/rules',
      { method: 'PUT', body: JSON.stringify({ dsl_text, replace_all }) },
    ),
  testRule: (dsl_text: string, goal_query: string, facts_dsl: string[]) =>
    requestJson<{ valid_syntax: boolean; error?: string; answer?: string; solutions: Record<string, string>[] }>(
      '/rules/test',
      { method: 'POST', body: JSON.stringify({ dsl_text, goal_query, facts_dsl }) },
    ),
  getExtractionReport: () => requestJson<Record<string, ExtractionReport>>('/extraction/report'),
  getReviewQueue: () => requestJson<ExtractedItem[]>('/review'),
  reviewItem: (itemId: string, action: 'accept' | 'reject' | 'edit', dsl_text?: string) =>
    requestJson<{ item: ExtractedItem; kb_version: number }>(`/review/${encodeURIComponent(itemId)}`, {
      method: 'POST',
      body: JSON.stringify({ action, dsl_text }),
    }),
  getActivity: () => requestJson<ActivityEvent[]>('/activity'),
  exportKB: () => requestJson<{ version: number; facts: unknown[]; rules: unknown[]; concepts: unknown[] }>('/kb/export'),
  importKB: (payload: { facts: unknown[]; rules: unknown[] }) =>
    requestJson<{ version: number; rules: number; facts: number }>('/kb/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  resetWorkspace: () => requestJson<{ status: string; kb_version: number }>('/workspace/reset', { method: 'POST' }),
  loadSamples: () =>
    requestJson<{ status: string; documents: number; rules: number; facts: number; kb_version: number }>(
      '/workspace/load-samples',
      { method: 'POST' },
    ),
  getHistory: (limit = 100) => requestJson<QAHistoryItem[]>(`/history?limit=${limit}`),
  toggleHistoryBookmark: (turnId: string) =>
    requestJson<{ id: string; bookmarked: boolean }>(`/history/${encodeURIComponent(turnId)}/bookmark`, {
      method: 'POST',
    }),
  reportPackUrl: `${BASE_URL}/eval/report-pack.zip`,
  ask: (question: string, session_id = 'default') =>
    requestJson<AskResponse>('/ask', {
      method: 'POST',
      body: JSON.stringify({ question, session_id }),
    }),
  retractFact: (session_id: string, predicate: string) =>
    requestJson<{ session_id: string; retracted: boolean; session_facts: AskResponse['session_facts'] }>(
      `/ask/session/${encodeURIComponent(session_id)}/retract`,
      { method: 'POST', body: JSON.stringify({ predicate }) },
    ),
  whatIf: (payload: {
    goal_predicate: string
    subject?: string
    target_outcome?: string
    scenario_facts: { predicate: string; subject?: string; value: number | string | boolean; unit?: string }[]
    compute_counterfactual?: boolean
  }) => requestJson<WhatIfResponse>('/whatif', { method: 'POST', body: JSON.stringify(payload) }),
  requirement: (payload: {
    goal_predicate: string
    target_predicate: string
    subject?: string
    expected_outcome?: string
    domain_min?: number
    domain_max?: number
    scenario_facts: { predicate: string; subject?: string; value: number | string | boolean; unit?: string }[]
  }) => requestJson<RequirementResult>('/requirement', { method: 'POST', body: JSON.stringify(payload) }),
  getConsistency: () => requestJson<ConsistencyReport>('/consistency'),
  getEvalResults: () => requestJson<EvalResults>('/eval/results'),
  runEval: () => requestJson<EvalResults>('/eval/run', { method: 'POST' }),
  getSettings: () => requestJson<AppSettings>('/settings'),
  updateSettings: (settings: AppSettings) =>
    requestJson<AppSettings>('/settings', { method: 'PUT', body: JSON.stringify(settings) }),
  formatCitationLabel: (c: Provenance) => `${c.doc_id || 'doc'} · Cl. ${c.clause_id} (p.${c.page})`,
  explainRule: (payload: {
    rule_id: string
    goal_predicate?: string
    subject?: string
    expected_outcome?: string
    session_id?: string
  }) =>
    requestJson<RuleWhyNotResponse>('/explain/rule', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  teachRule: (payload: { dsl_text: string; question: string; session_id?: string }) =>
    requestJson<TeachRuleResponse>('/rules/teach', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}
