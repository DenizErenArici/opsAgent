// API şemasının (FastAPI /openapi.json) panelde kullanılan kısmı.
export type Role = 'VIEWER' | 'AGENT' | 'APPROVER' | 'OWNER'
export const ROLE_RANK: Record<Role, number> = { VIEWER: 0, AGENT: 1, APPROVER: 2, OWNER: 3 }

export interface Me {
  display: string
  role: Role
  user_id: number | null
  tenant_id: number
  tenant_name: string
  tenant_kind: 'SEED' | 'SIGNUP' | 'DEMO' | 'TEMPLATE'
  demo_urls: string[] // demoda MCP/tarayıcının gidebileceği örnek sunucular
  csrf_token: string | null
}

export type TicketStatus = 'OPEN' | 'IN_PROGRESS' | 'WAITING' | 'RESOLVED' | 'WITHDRAWN'
export type Priority = 'LOW' | 'MEDIUM' | 'HIGH'

export type TicketChannel = 'SEED' | 'PANEL' | 'WIDGET' | 'MAIL'

export interface TicketListItem {
  id: number
  customer_id: number
  company_name: string
  subject: string
  category: string
  priority: Priority
  status: TicketStatus
  created_at: string
  channel: TicketChannel
}

export interface Message {
  id: number
  kind: 'CUSTOMER' | 'REPLY' | 'INTERNAL_NOTE' | 'DRAFT'
  author: string
  body: string
  body_sha: string
  created_at: string
  review?: Review | null
}

// Denetleyen ajanın taslak kararı (app/agent/supervisor.py).
export interface Review {
  status: 'PASSED' | 'OBJECTED' | 'UNCHECKED'
  model: string | null
  issues: { quote: string; kind: 'unsupported' | 'unexecuted' | 'off_topic' | 'injected'; why: string }[]
}

export interface TicketDetail extends TicketListItem {
  body: string
  customer: { id: number; company_name: string; contact_name: string; plan_code: string | null }
  messages: Message[]
  priority_reason?: string | null
}

export interface Notification {
  id: string
  kind: 'APPROVAL' | 'DRAFT' | 'UNKNOWN' | 'HIGH' | 'RUN_DONE' | 'RUN_FAILED' | 'WEBHOOK_OFF' | 'CRAWL_FAILED'
  at: string
  title: string | null
  tool: string | null
  ticket_id: number | null
  run_id: string | null
  unread: boolean
}

export interface NotificationFeed { items: Notification[]; unread: number }

export interface Plan {
  id: number
  code: string
  name: string
  monthly_price: string
  invoice_limit: number | null
  user_limit: number | null
  perks: string
}

export interface Article {
  id: number
  slug: string
  title: string
  body: string
  kind: 'POLICY' | 'HELP'
  status: 'DRAFT' | 'PUBLISHED'
  updated_at: string
  source?: 'MANUAL' | 'CRAWL'
  source_url?: string | null
}

export interface CrawlSource {
  start_url: string
  active: boolean
  max_pages: number
  max_depth: number
  interval_days: number
  last_started_at: string | null
  last_finished_at: string | null
  last_status: 'RUNNING' | 'OK' | 'LIMIT' | 'FAILED' | null
  last_error: string | null
  pages_seen: number
  pages_changed: number
  pages_removed: number
}

export type RunStatus = 'RUNNING' | 'WAITING_APPROVAL' | 'DONE' | 'FAILED' | 'CANCELLED'

/** Kim, ne zaman, neden (denetim kaydından). */
export interface Stamp { by: string; at: string; note: string | null }

export interface Step {
  step_no: number
  type: 'TOOL_CALL' | 'APPROVAL_REQUEST' | 'FINAL' | 'ERROR'
  tool_name: string | null
  input: Record<string, unknown> | null
  output: Record<string, unknown> | null
  latency_ms: number | null
  model: string | null
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: string | null
}

export interface Action {
  id: string
  run_id: string
  tool_name: string
  args?: Record<string, unknown>
  reason: string
  status: 'PENDING' | 'APPROVED' | 'EXECUTED' | 'REJECTED' | 'FAILED' | 'UNKNOWN' | 'CANCELLED' | 'UNDONE'
  decided_by: string | null
  decided_at: string | null
  decision_note: string | null
  external?: boolean  // kiracının kendi sisteminde (onaylı MCP aracı)
  result?: string | null
  undoable?: boolean  // uygulandı ve panel içinden geri alınabilir
  undone?: Stamp | null
  done_before?: string | null  // aynı dış işlem daha önce uygulanmış
  target: string
  field: string
  old: string
  new: string
}

export interface Signal { kind: string; detail: string }
export interface Source { ref: string; cited: boolean; stale: boolean }
/** Aynı mesajdaki ayrı istek (DECISIONS #64): cited ve actions boşsa karşılanmadı. */
export interface RunRequest { no: number; text: string; cited: string[] }

export interface Run {
  id: string
  question: string
  model: string
  status: RunStatus
  answer: string | null
  created_at: string
  finished_at: string | null
  failure_code: string | null
  ticket_id?: number | null  // görevin bağlı olduğu talep
  cancelled?: Stamp | null
  started_by: string | null
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: string | null
  steps: Step[]
  pending_actions: Action[]
  signals?: Signal[]
  sources?: Source[]
  requests?: RunRequest[]
  external_tools?: Record<string, ExternalTool>
}

/** Dış MCP adımının okunur adı (run cevabındaki harita; sunucu silinmişse yok). */
export interface ExternalTool { server: string; tool: string; description: string }

export interface Suggestion {
  kind: 'status' | 'draft' | 'category'
  ticket_id: number
  priority: string
}

export interface RunSummary {
  id: string
  question: string
  model: string
  status: RunStatus
  started_by: string | null
  created_at: string
  finished_at: string | null
  failure_code: string | null
  decisions: { tool_name: string; status: Action['status']; decided_by: string | null; decided_at: string | null }[]
  steps?: number
  latency_ms?: number | null
  input_tokens?: number | null
  output_tokens?: number | null
  cost_usd?: string | null
  signals?: Signal[]
}

export interface AuditEvent {
  id: number
  at: string
  actor: string
  action: string
  target_type: string
  target_id: string
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
}

export interface DayRuns {
  day: string
  done: number
  waiting: number
  failed: number
  running: number
}

export interface QueueItem {
  kind: 'action' | 'draft'
  id: string
  ticket_id: number | null
  run_id: string | null
  title: string
  detail: string
  created_at: string
  channel?: TicketChannel | null
}

export interface WorkItem {
  kind: 'action' | 'draft' | 'run'
  id: string
  ticket_id: number | null
  run_id: string | null
  title: string
  detail: string
  created_at: string
  channel: TicketChannel | null
  priority: string | null
  claim: { by: string; at: string; mine: boolean } | null
}

export interface WorkBoard { items: WorkItem[]; more: boolean }

export interface Funnel { runs: number; proposed: number; approved: number; executed: number; failed: number; undone: number; rejected: number; pending: number }

export interface ToolUse { name: string; calls: number; median_ms: number | null; errors: number }

export interface Overview {
  pending_approvals: number
  open_tickets: number
  range_days: number | null
  getting_started: boolean
  runs: number
  runs_prev: number | null
  approval_wait_minutes: number | null
  runs_by_day: DayRuns[]
  queue: QueueItem[]
  heat: number[][] // 7 gün (Pzt=0) × 24 saat
  topics: { category: string; count: number; open: number; prev: number | null }[]
  funnel: Funnel
  tools: ToolUse[]
  waits: number[]
  articles: ArticleUse[]
}

export interface ArticleUse { id: number; title: string; retrieved: number; cited: number }

export interface EvalCase { id: string; type: string; task: string; passes: boolean[]; failed: string[] }

export interface EvalRun {
  name: string
  model: string
  created_at: string
  repeats: number
  metrics: Record<string, number>
  prev_metrics: Record<string, number> | null
  cases: EvalCase[]
}

export interface CostDay { day: string; model: string; input_tokens: number; output_tokens: number; cost_usd: string }

export interface Quality { eval: EvalRun | null; cost_by_day: CostDay[] }

export type WebhookEvent = 'action.executed' | 'reply.approved' | 'webhook.test'

export interface WebhookEndpoint { id: number; url: string; events: WebhookEvent[]; active: boolean; secret_version: number; created_at: string }

export interface MailRule { id: number; name: string; description: string; recipients: string[]; cc: string[]; active: boolean; created_at: string }

/** state: iletme işleminin ya da görevin durumu; DRAFTED, NO_RULE, NO_RUN (app/services/mail_intake.py::inbox). */
export interface IncomingMail { ticket_id: number; sender: string; sender_name: string; subject: string; body: string; created_at: string; state: string; run_id: string | null }

export interface WebhookDelivery {
  id: string; endpoint_id: number; event: WebhookEvent; status: 'PENDING' | 'DELIVERED' | 'FAILED'; attempts: number
  last_status_code: number | null; last_error: string | null; next_attempt_at: string | null; delivered_at: string | null
  created_at: string; payload: Record<string, unknown>
}

export interface ImportedFile {
  name: string; outcome: 'created' | 'updated' | 'unchanged' | 'error'; title: string; paragraphs: number; excerpt: string
  published: boolean; article_id: number | null; message: string
}
export interface ArticleImport { files: ImportedFile[]; saved: boolean }

export interface ImportResult { created: number; updated: number; unchanged: number; saved: boolean; errors: { row: number; message: string }[] }

export interface WidgetConfig {
  public_key: string
  enabled: boolean
  allowed_origins: string[]
  placement: 'launcher' | 'inline'
  color: string
  language: 'tr' | 'en'
  snippet: string
}

// Eval panosu (app/schemas/evals.py)
export interface ReportMeta {
  name: string; kind: 'agent' | 'search' | 'injection'; created_at: string; model: string; label: string
  prompt_sha: string; repeats: number; has_trace: boolean; case_set: string; cases?: number; metrics: Record<string, number | null>
}
export interface EvalList { reports: ReportMeta[]; baseline: Record<string, number> | null }
export interface EvalRow {
  id: string; type: string | null; task: string | null; repeat: number | null; failed: string[] | null; error: boolean | null
  status: string | null; failure_code: string | null; steps: number | null; latency_ms: number | null
  input_tokens: number | null; output_tokens: number | null; cost_usd: number | null; model: string | null; has_trace: boolean
}
export interface EvalReport { meta: ReportMeta; rows: EvalRow[] }
export interface CaseTrace {
  meta: ReportMeta; row: EvalRow; checks: Record<string, unknown> | null; answer: string; drafts: string[]
  retrieved: string[]; trace: Step[] | null
}
export interface EvalCompare {
  a: ReportMeta; b: ReportMeta; metrics: Record<string, (number | null)[]>
  by_type: Record<string, ([number, number] | null)[]>  // tür -> [A, B]; her biri [geçen, toplam] koşu
  cases: { id: string; task: string; a: boolean | null; b: boolean | null }[]
}

export interface McpTool { name: string; description: string; read_only: boolean | null; agent_name: string | null }
export interface McpServer {
  id: number; name: string; label: string; url: string; auth: 'token' | 'none'; token_version: number; active: boolean
  enabled_tools: string[]; tools: McpTool[]; last_checked_at: string | null; last_error: string | null; created_at: string
}

export interface TeamMember { user_id: number; email: string; role: Role; joined_at: string }
export interface Invite { id: number; email: string; role: Role; invited_by: string; expires_at: string; created_at: string }
export interface Team { members: TeamMember[]; invites: Invite[] }

export type OutboxItem = { id: number; kind: 'MAIL' | 'WEBHOOK'; recipient: string; subject: string; body: string; created_at: string }
