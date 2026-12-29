export type AnswerMode = 'auto' | 'practical' | 'strict' | 'advisory';

export type ThemeId = 'ivory' | 'midnight' | 'parchment' | 'high-contrast';

export interface KeyCiteStatus {
  status: 'valid' | 'superseded' | 'has_proviso' | 'hierarchy_override' | 'review_overdue' | string;
  tier_label?: string;
  tier_priority?: number;
  superseded_by_doc_id?: string | null;
  proviso_refs?: string[];
  addendum_notes?: string[];
}

export interface OcrBbox {
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  bbox?: [number, number, number, number] | number[];
  text?: string;
}

export interface ClaimLedgerEntry {
  claim: string;
  doc_id: string;
  chunk_id: number;
  page: number;
  printed_page?: string;
  quote_span?: string;
  bbox?: number[] | null;
  entailed: boolean;
  polarity_ok: boolean;
}

export interface AnnotationItem {
  id: string;
  doc_id: string;
  notebook_id: string;
  page_no: number;
  parent_key?: string;
  quote_selector: string;
  bbox_json?: string;
  color: 'brass' | 'prussian' | 'rose' | string;
  note: string;
  owner_id?: string;
  created_at: string;
  updated_at?: string;
}

export interface DocVersionItem {
  id: string;
  doc_id: string;
  version_no: number;
  content_hash: string;
  note: string;
  diff_summary: string;
  created_at: string;
}

export interface TwinVaultSyncResult {
  ok: boolean;
  imported_docs: number;
  updated_docs: number;
  conflicts: Array<{ doc_id?: string; path?: string; reason?: string }>;
}

export interface TripleContextGraph {
  nodes: Array<{
    id: string;
    label: string;
    kind: 'doc' | 'article' | 'bible' | 'form' | 'resolution' | string;
    meta?: Record<string, unknown>;
  }>;
  edges: Array<{
    source: string;
    target: string;
    relation: string;
  }>;
}

export interface BlastRadiusReport {
  confirmed_refs: Array<{ doc_id: string; doc_title: string; page?: number; clause?: string; snippet?: string }>;
  semantic_suspects: Array<{ doc_id: string; doc_title: string; page?: number; score?: number; snippet?: string }>;
  impacted_forms: Array<{ id: string; title: string; doc_title?: string }>;
  impacted_boards: Array<{ id: string; title: string; status?: string; masked?: boolean }>;
  impacted_lectures: Array<{ id: string; title: string; drift_status?: string }>;
  deontic_warnings: Array<{ severity?: string; clause?: string; message: string; category?: string }>;
}

export interface SealVerificationResult {
  valid: boolean;
  seal_sha256: string;
  prev_seal_sha256?: string;
  chain_depth?: number;
  status?: string;
  message?: string;
}

export interface ResolutionLedgerItem {
  id: string;
  meeting_id: string;
  meeting_date: string;
  title: string;
  summary: string;
  article_refs_json?: string;
  visibility: 'public' | 'admin_only' | string;
  status: 'active' | 'superseded' | 'expired' | string;
  effective_from?: string;
  sunset_date?: string;
  supersedes_id?: string;
  superseded_by_id?: string;
  seal_sha256?: string;
  created_at: string;
}

export interface TriPillarGraph {
  scripture?:
    | Array<{ ref?: string; canonical?: string; text?: string; testament?: string }>
    | { ref?: string; canonical?: string; text?: string; testament?: string }
    | null;
  scriptures?: Array<{ ref?: string; canonical?: string; text?: string; testament?: string }>;
  book_hits?: Array<{ doc_id: string; title?: string; doc_title?: string; page: number; snippet?: string; excerpt?: string }>;
  polity_hits?: Array<{ doc_id: string; title?: string; doc_title?: string; heading?: string; page: number; snippet?: string; excerpt?: string }>;
  resolutions?: Array<{ id: string; title: string; meeting_date?: string; summary?: string }>;
  hymns?: Array<{ number: number | string; title: string; theme?: string }>;
}

export interface LecternBroadcastState {
  plan_id: string;
  active_block_idx: number;
  active_block_id?: string;
  black_screen: boolean;
  pushed_citation?: {
    title?: string;
    page?: number;
    excerpt?: string;
    ref?: string;
  } | null;
  updated_at?: string;
}

export interface DeviceSessionInfo {
  session_id: string;
  device_id: string;
  device_name: string;
  owner_id: string;
  role: string;
  approved: number | boolean;
  revoked_at: string;
  created_at: string;
  last_seen_at: string;
}

export interface WatchtowerLight {
  id: string;
  label: string;
  status: 'green' | 'amber' | 'red' | string;
  detail: string;
}

export interface WatchtowerStatus {
  ok: boolean;
  lights: WatchtowerLight[];
  summary?: string;
  checked_at?: string;
}

export interface AuthState {
  authenticated: boolean;
  role?: 'member' | 'admin';
  label?: string;
  owner_id?: string;
  can_create_group?: boolean;
  is_default_pin?: boolean;
  local_auto_login?: boolean;
  default_double_verify?: boolean;
  token?: string;
}

export interface Notebook {
  id: string;
  name: string;
  description: string;
  system_rules: string;
  doc_count: number;
  form_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentItem {
  id: string;
  notebook_id: string;
  title: string;
  original_filename: string;
  file_type: string;
  category: string;
  priority: number;
  folder_id?: string;
  sort_order?: number;
  page_count: number;
  ocr_pages: number;
  total_chars: number;
  chunk_count: number;
  form_count: number;
  is_pinned_default?: number;
  tags?: string[];
  content_hash?: string;
  effective_from?: string;
  effective_to?: string;
  superseded_by?: string;
  next_review_at?: string;
  page_offset?: number;
  status: string;
  error_msg: string;
  created_at: string;
}

export interface LibraryFolder {
  id: string;
  notebook_id: string;
  parent_id: string;
  name: string;
  sort_order: number;
  recursive_include: boolean;
  inherit_rules: boolean;
  default_category: string;
  default_priority: number | null;
  auto_pin: boolean | null;
  exclude_patterns: string;
  max_depth: number;
  depth: number;
  path: string;
  child_count: number;
  direct_doc_count: number;
  recursive_doc_count: number;
  created_at: string;
  updated_at: string;
}

export interface PdfPackItem {
  pack_id: string;
  code_prefix: string;
  code_hint: string;
  doc_id: string;
  title: string;
  category: string;
  priority: number;
  description: string;
  page_count: number;
  form_count: number;
  size_bytes: number;
  sha256: string;
  filename: string;
  download_url: string;
  updated_at: string;
  installed?: boolean;
}

export interface PendingPdfPacksRequest {
  catalog_url?: string;
  items: Array<{ pack_id: string; code: string }>;
}

export interface PdfPackCatalogResponse {
  ok: boolean;
  error?: string;
  catalog_url: string;
  default_catalog_url: string;
  updated_at?: string;
  fallback_local?: boolean;
  warning?: string;
  packs: PdfPackItem[];
  hosted_packs?: PdfPackItem[];
  pending_installer_request?: PendingPdfPacksRequest | null;
  gh_available?: boolean;
}

export interface Citation {
  chunk_id: number;
  doc_id: string;
  doc_title: string;
  doc_category: string;
  heading: string;
  section_path: string;
  page_start: number;
  page_end: number;
  excerpt: string;
  score: number;
  via_xref?: string;
  keycite?: KeyCiteStatus;
  printed_page?: string;
  bboxes?: OcrBbox[];
  full_excerpt_len?: number;
}

export interface HierarchyConflictItem {
  topic: string;
  kind: string;
  higher_doc: string;
  higher_doc_id: string;
  higher_page: number;
  higher_tier: string;
  higher_value: string;
  lower_doc: string;
  lower_doc_id: string;
  lower_page: number;
  lower_tier: string;
  lower_value: string;
  prevailing_rule: string;
  summary: string;
}

export interface QaSynthesisMatrix {
  documents: Array<{ doc_id: string; doc_title: string; category: string; priority: number }>;
  rows: Array<{
    axis: string;
    key: string;
    has_diff: boolean;
    cells: Array<{ doc_id: string; value: string; page_start: number }>;
  }>;
}

export interface VerificationResult {
  status: 'verified' | 'partial' | 'unverified' | 'no_evidence';
  verified_count: number;
  unverified_refs?: string[];
  checked_refs?: string[];
  unverified_numbers?: string[];
  hierarchy_notes?: string[];
  hierarchy_conflicts?: HierarchyConflictItem[];
  summary: string;
  double_verified?: boolean;
  cache_hit?: boolean;
  quality_score?: number;
  claim_ledger?: ClaimLedgerEntry[];
}

export interface RetrievalEngineMeta {
  elapsed_ms?: number;
  confidence?: number;
  used_neural_dense?: boolean;
  used_reranker?: boolean;
  xref_hops?: number;
  followup_rewritten?: boolean;
  effective_query?: string;
}

export interface EngineStatus {
  version: string;
  kiwi_active: boolean;
  stats: {
    documents: number;
    chunks: number;
    parent_articles: number;
    cross_refs: number;
    structured_tables: number;
    forms: number;
  };
  cache: {
    entries: number;
    hits: number;
    misses: number;
  };
  neural: {
    embed_installed: boolean;
    rerank_installed: boolean;
    active: boolean;
    embed_model: string;
    rerank_model: string;
    disk_mb: number;
    embedded_chunks: number;
    total_chunks: number;
    install_state: {
      status: 'idle' | 'downloading' | 'indexing' | 'ready' | 'error';
      progress: number;
      message: string;
      error: string;
    };
  };
}

export interface FormItem {
  id: string;
  doc_id: string;
  doc_title: string;
  title: string;
  category: string;
  form_type: 'form' | 'table';
  page_start: number;
  page_end: number;
  has_table?: number;
  sample_text?: string;
  fields: string[];
}

export interface ChatSession {
  id: string;
  notebook_id: string;
  user_label: string;
  owner_id?: string;
  is_shared?: number | boolean;
  group_id?: string;
  group_name?: string;
  title: string;
  message_count?: number;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  mode: AnswerMode | 'instant';
  citations: Citation[];
  forms: FormItem[];
  verification?: VerificationResult;
  synthesis_matrix?: QaSynthesisMatrix | null;
  provider?: string;
  author_label?: string;
  author_owner_id?: string;
  hasEvidence?: boolean;
  streaming?: boolean;
  statusText?: string;
  engineMeta?: RetrievalEngineMeta;
}

export type AiConnectionMode = 'auto' | 'cli' | 'api';

export interface CliProviderInfo {
  id: string;
  name: string;
  available: boolean;
  binary_path: string;
  description: string;
}

export interface ApiProviderInfo {
  id: string;
  name: string;
  description: string;
  default_base_url: string;
  default_model: string;
  presets: string[];
  requires_key: boolean;
  has_key: boolean;
  key_source: 'saved' | 'env' | 'none';
  key_masked: string;
  configured: boolean;
  is_selected: boolean;
}

export interface CliSettings {
  connection_mode: AiConnectionMode;
  provider: string;
  model: string;
  api_provider: string;
  api_model: string;
  api_base_url: string;
  active_engine_summary: string;
  max_concurrent: number;
  custom_public_url: string;
  cli_failover_enabled: boolean;
  default_double_verify: boolean;
  default_chat_shared: boolean;
  audit_log_enabled: boolean;
  local_auto_login: boolean;
  keep_tray_on_close: boolean;
  is_default_pin: boolean;
  queue: { active: number; queued: number; max_concurrent: number };
  providers: CliProviderInfo[];
  api_providers: ApiProviderInfo[];
}

export interface AiTestResult {
  ok: boolean;
  mode: string;
  provider: string;
  model: string;
  latency_ms: number;
  reply_preview: string;
  message: string;
}

export interface OllamaRecommendedModel {
  id: string;
  name: string;
  size_label: string;
  min_ram_gb: number;
  badge: string;
  desc: string;
}

export interface OllamaSetupState {
  status: 'idle' | 'installing' | 'starting' | 'pulling' | 'ready' | 'error';
  progress: number;
  model: string;
  message: string;
  error: string;
}

export interface OllamaStatus {
  installed: boolean;
  binary_path: string;
  running: boolean;
  host: string;
  openai_base_url: string;
  ram_gb: number;
  recommended_default: string;
  installed_models: Array<{ name: string; size_gb: number }>;
  recommended_models: OllamaRecommendedModel[];
  setup_state: OllamaSetupState;
}

export interface UpdateAssetInfo {
  name: string;
  url: string;
  sha256: string;
  size_bytes: number;
}

export interface UpdateManifest {
  version: string;
  published_at: string;
  title: string;
  highlights: string[];
  notes_md: string;
  release_url: string;
  assets: {
    win_patch_zip?: UpdateAssetInfo | null;
    win_installer_exe?: UpdateAssetInfo | null;
    android_apk?: UpdateAssetInfo | null;
  };
}

export interface UpdateProgress {
  status: 'idle' | 'checking' | 'downloading' | 'verifying' | 'ready' | 'applying' | 'error';
  progress_pct: number;
  downloaded_bytes: number;
  total_bytes: number;
  target_version: string;
  staged_ready: boolean;
  staged_file_count: number;
  message: string;
  error: string;
}

export interface UpdateSettings {
  channel: 'github' | 'custom';
  github_repo: string;
  custom_url: string;
  auto_check: boolean;
  skipped_version: string;
}

export interface UpdateCheckResponse {
  ok: boolean;
  offline: boolean;
  error: string;
  current_version: string;
  install_mode: 'frozen_installed' | 'frozen_portable' | 'source';
  update_available: boolean;
  should_notify: boolean;
  is_skipped: boolean;
  last_checked_at: string;
  settings: UpdateSettings;
  latest: UpdateManifest | null;
  progress: UpdateProgress;
}

export interface AuditLogItem {
  id: number;
  event_type: string;
  actor_role: string;
  actor_label: string;
  client_ip: string;
  detail: string;
  created_at: string;
}

export interface BackupItem {
  name: string;
  size_bytes: number;
  created_at: string;
}

export interface LanOptionItem {
  ip: string;
  label: string;
  url: string;
  is_wifi?: boolean;
  has_gateway?: boolean;
  recommended?: boolean;
  selected?: boolean;
}

export interface NetworkReachability {
  ok: boolean;
  access_scope: 'public_https' | 'lan_only';
  lan: { ok: boolean; url: string; latency_ms: number; version?: string; error: string };
  public: { ok: boolean; url: string; latency_ms: number; version?: string; error: string } | null;
}

export interface NetworkSummary {
  port: number;
  local_url: string;
  lan_ip?: string;
  lan_url: string;
  lan_qr: string;
  lan_options?: LanOptionItem[];
  access_scope?: 'public_https' | 'lan_only';
  has_public_https?: boolean;
  public_https_url?: string;
  tailscale: {
    installed: boolean;
    logged_in?: boolean;
    ip: string;
    dns_name: string;
    funnel_active: boolean;
    funnel_wrong_port?: boolean;
    funnel_url: string;
    suggested_funnel_url: string;
  };
  tailscale_url: string;
  tailscale_qr?: string;
  cloudflare: {
    installed: boolean;
    active: boolean;
    url: string;
  };
  custom_public_url: string;
  primary_external_url: string;
  primary_external_qr: string;
  apk_available: boolean;
  apk_url: string;
  apk_qr: string;
  apk_connect_url?: string;
  apk_connect_qr?: string;
  smart_connect_url?: string;
  smart_connect_qr?: string;
  windows_startup?: {
    supported: boolean;
    enabled: boolean;
    path?: string;
  };
  keep_tray_on_close?: boolean;
  tailscale_download_page?: string;
}

export interface StructuredFormDraft {
  document_title: string;
  fields: Array<{ label: string; value: string }>;
  body_paragraphs: string[];
  date_line: string;
  signer_line: string;
  recipient_line: string;
}

export type FeedbackCategory = 'bug' | 'ux' | 'feature' | 'doc';
export type FeedbackStatus = 'open' | 'reviewing' | 'resolved';

export interface FeedbackItem {
  id: number;
  category: FeedbackCategory;
  title: string;
  description: string;
  reporter_label: string;
  reporter_role: string;
  client_ip: string;
  device_info: string;
  app_version: string;
  context_info: string;
  status: FeedbackStatus;
  creator_note: string;
  relayed_remote: number;
  created_at: string;
  updated_at: string;
}

export interface FeedbackInboxResponse {
  items: FeedbackItem[];
  open_count: number;
  has_custom_creator_pin: boolean;
  creator_relay_token: string;
  creator_relay_url: string;
  creator_relay_token_out: string;
}

export type StdBoardStatus = 'collecting' | 'voting' | 'published';

export interface StdBoard {
  id: string;
  title: string;
  category: string;
  work_type: string;
  description: string;
  guidelines: string;
  status: StdBoardStatus;
  deadline: string;
  vote_visibility: 'named' | 'anonymous';
  submission_anonymous: number;
  allow_vote_change: number;
  auto_route_enabled: number;
  group_id?: string;
  group_name?: string;
  quorum_target?: number;
  can_manage?: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
  submission_count: number;
  proposal_count: number;
  publication_count: number;
  pending_memory_count: number;
}

export interface StdSubmissionMeta {
  is_image?: boolean;
  is_pptx?: boolean;
  width?: number;
  height?: number;
  format?: string;
  ocr_applied?: boolean;
  ocr_chars?: number;
  slide_count?: number;
  table_count?: number;
  embedded_ocr_count?: number;
  page_count?: number;
  ocr_pages?: number;
  sheet_count?: number;
  rel_folder?: string;
}

export interface StdSubmission {
  id: string;
  board_id: string;
  title: string;
  notes: string;
  author_label: string;
  owner_id: string;
  is_anonymous: number;
  file_name: string;
  file_type: string;
  stored_path: string;
  extracted_text: string;
  extracted_text_len?: number;
  char_len: number;
  file_hash?: string;
  file_size?: number;
  meta?: StdSubmissionMeta;
  ai_summary: string;
  ai_tags: string[];
  ai_cluster_key: string;
  source_origin: 'direct' | 'moved' | 'copied' | 'merged';
  origin_submission_id: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface StdCrossMemory {
  id: string;
  submission_id: string;
  source_board_id: string;
  target_board_id: string;
  suggested_category: string;
  action_type: 'move' | 'copy' | 'merge' | 'deferred';
  confidence: number;
  reason: string;
  status: 'pending' | 'applied' | 'auto_applied' | 'dismissed' | 'reverted';
  applied_submission_id: string;
  submission_title: string;
  submission_file_name: string;
  submission_summary: string;
  source_board_title: string;
  source_board_category: string;
  target_board_title: string;
  created_at: string;
  updated_at: string;
}

export interface StdProposalOption {
  id: string;
  proposal_id: string;
  label: string;
  title: string;
  content_md: string;
  source_submission_ids: string[];
  is_ai_improved: number;
  text_version?: number;
  is_stale?: boolean;
  vote_count: number;
  vote_pct: number;
  voters: Array<{ voter_label: string; comment: string; updated_at: string }>;
}

export interface StdProposal {
  id: string;
  board_id: string;
  cluster_title: string;
  category_tag: string;
  summary: string;
  status: 'open' | 'closed' | 'adopted';
  winning_option_id: string;
  total_votes: number;
  my_vote_option_id: string;
  options: StdProposalOption[];
  created_at: string;
  updated_at: string;
}

export interface StdComment {
  id: number;
  board_id: string;
  proposal_id: string;
  submission_id: string;
  author_label: string;
  owner_id: string;
  content: string;
  kind: 'improvement' | 'question' | 'decision';
  created_at: string;
}

export interface StdDiffRow {
  article: string;
  status: '신설' | '개정' | '삭제' | string;
  before: string;
  after: string;
}

export interface StdDiffReport {
  prev_version?: string;
  curr_version?: string;
  added_count?: number;
  modified_count?: number;
  removed_count?: number;
  unchanged_count?: number;
  rows?: StdDiffRow[];
}

export interface StdManuscriptArticle {
  number: string;
  title: string;
  body: string;
  points?: string[];
  practical_tip?: string;
}

export interface StdManuscriptChapter {
  title: string;
  summary?: string;
  articles: StdManuscriptArticle[];
  table?: { headers: string[]; rows: string[][] };
}

export interface StdManuscriptForm {
  title: string;
  purpose?: string;
  fields: string[];
}

export interface StdManuscriptDraft {
  title: string;
  subtitle?: string;
  executive_summary?: string;
  chapters: StdManuscriptChapter[];
  standard_forms?: StdManuscriptForm[];
  checklists?: Array<{ title: string; items: string[] }>;
}

export interface StdPublication {
  id: string;
  board_id: string;
  version_label: string;
  title: string;
  pdf_path: string;
  docx_path: string;
  hwpx_path?: string;
  committee_report: {
    ai_engine?: string;
    pdf_engine?: string;
    approval_preset_name?: string;
    approval_slots?: string[];
    submission_count?: number;
    proposal_count?: number;
    comment_count?: number;
    chapter_count?: number;
    form_count?: number;
    image_count?: number;
    diff_change_count?: number;
    pdf_bytes?: number;
    has_hwpx?: boolean;
  };
  law_audit: Array<{ source: string; status: string; note: string }>;
  diff_report?: StdDiffReport;
  published_doc_id: string;
  forms_registered?: number;
  effective_date?: string;
  superseded_by_pub_id?: string;
  meeting_id?: string;
  seal_sha256?: string;
  prev_seal_sha256?: string;
  is_active?: number;
  created_by: string;
  created_at: string;
}

export interface StdBulkJobStatus {
  id: string;
  kind?: string;
  status: string;
  progress: number;
  processed?: number;
  total?: number;
  succeeded?: number;
  skipped_duplicates?: number;
  failed?: number;
  skipped_count?: number;
  skipped_items?: Array<{ path: string; reason: string }>;
  current_file?: string;
  message: string;
  error: string;
}

export interface StdBoardDetail {
  board: StdBoard;
  can_manage?: boolean;
  submissions: StdSubmission[];
  duplicate_count?: number;
  proposals: StdProposal[];
  comments: StdComment[];
  memories: StdCrossMemory[];
  publications: StdPublication[];
}

export interface StdCategoryItem {
  name: string;
  keywords: string[];
  approval_preset_id: string;
}

export interface StdApprovalPreset {
  id: string;
  name: string;
  slots: string[];
  basis: string;
}

export interface StdPdfTemplate {
  denomination_header: string;
  church_name: string;
  committee_label: string;
  footer_left: string;
  footer_right: string;
  default_recipient: string;
  default_submit_statement: string;
  accent_color: string;
  default_approval_preset_id: string;
  show_cover_approval_box: boolean;
  show_delegation_footnote: boolean;
  delegation_footnote: string;
}

export interface StdConfig {
  categories: StdCategoryItem[];
  work_types: string[];
  approval_presets: StdApprovalPreset[];
  pdf_template: StdPdfTemplate;
}

export interface CollabGroupMember {
  owner_id: string;
  member_label: string;
  role: 'leader' | 'member';
  joined_at: string;
}

export interface CollabGroup {
  id: string;
  name: string;
  description: string;
  invite_code: string;
  created_by_owner_id: string;
  created_by_label: string;
  created_at: string;
  updated_at: string;
  member_count: number;
  members: CollabGroupMember[];
  is_member?: boolean;
  my_role?: string;
}

export interface MemberDirectoryItem {
  owner_id: string;
  label: string;
  role: 'admin' | 'member';
  can_create_group: boolean | number;
  has_recovery_code?: number;
  group_count?: number;
  last_seen_at: string;
}

export interface GroupsResponse {
  groups: CollabGroup[];
  can_create_group: boolean;
  has_recovery_code: boolean;
  members_directory: MemberDirectoryItem[];
}

export interface QuickSearchResult {
  documents: DocumentItem[];
  forms: FormItem[];
  sessions: ChatSession[];
  boards: StdBoard[];
}

// ---- Lecture Preparation Studio v2 ----

export type LectureBlockType =
  | 'thesis'
  | 'quote'
  | 'scripture'
  | 'discussion'
  | 'illustration'
  | 'application'
  | 'private_note';

export type LectureBlockOrigin = 'book_quote' | 'ai_draft' | 'human_edited' | 'human_authored';
export type LecturePlanStatus = 'unwritten' | 'draft' | 'confirmed' | 'completed';

export interface LectureBoundDoc {
  doc_id: string;
  title: string;
}

export interface LectureCitation {
  doc_id: string;
  book_title: string;
  page: number;
  excerpt: string;
  verified: boolean;
}

export interface LectureVisualAsset {
  id: string;
  kind: string;
  preset_id: string;
  preset_label: string;
  style_id: string;
  style_label: string;
  mood_id?: string;
  mood_label?: string;
  ratio: string;
  width: number;
  height: number;
  title: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  engine: string;
  url: string;
  created_at: string;
}

export interface LectureMediaPresets {
  presets: Array<{ id: string; label: string; ratio: string; width: number; height: number; desc: string }>;
  styles: Array<{
    id: string;
    label: string;
    tagline?: string;
    bg: string;
    surface: string;
    ink: string;
    muted: string;
    accent: string;
    accent_soft: string;
  }>;
  infographic_templates: Array<{ id: string; label: string; desc?: string }>;
  infographic_palettes: Array<{ id: string; label: string; primary?: string; accent?: string }>;
  creative_addons: Array<{ id: string; label: string; desc: string }>;
}

export interface LectureBlock {
  id: string;
  type: LectureBlockType;
  order: number;
  title: string;
  body: string;
  quote: string;
  minutes: number;
  citations: LectureCitation[];
  origin: LectureBlockOrigin;
  locked_by_human: boolean;
  private: boolean;
  image_asset_id?: string;
  image_url?: string;
  image_caption?: string;
}

export interface LectureSnapshot {
  id: string;
  plan_id: string;
  label: string;
  trigger_kind: string;
  blocks: LectureBlock[];
  meta: Record<string, unknown>;
  created_at: string;
}

export interface LectureAiDiff {
  block_id: string;
  action: string;
  original_title: string;
  original_body: string;
  proposed_title: string;
  proposed_body: string;
  proposed_quote: string;
  proposed_citations: LectureCitation[];
  summary: string;
  ai_engine: string;
}

export interface LecturePageParagraph {
  id: string;
  page: number;
  kind: 'verse' | 'prose';
  ref: string;
  text: string;
}

export interface LecturePageContent {
  doc_id: string;
  book_title: string;
  page_no: number;
  total_pages: number;
  running_header: string;
  paragraphs: LecturePageParagraph[];
  raw_text: string;
  scriptures: string[];
  has_pdf_image: boolean;
}

export interface LectureCrossHit {
  doc_id: string;
  book_title: string;
  page: number;
  snippet: string;
  score: number;
}

export interface LectureModeOption {
  id: string;
  label: string;
  desc: string;
}

export interface LectureMetaResponse {
  lecture_modes: LectureModeOption[];
  density_modes: LectureModeOption[];
  generation_modes: LectureModeOption[];
  block_types: Array<{ id: LectureBlockType; label: string }>;
  export_themes: Record<string, Array<{ id: string; label: string }>>;
  export_variants: Array<{ id: string; label: string }>;
  audience_presets: Array<{ id: string; label: string; tone: string }>;
}

export interface LectureBookSummary {
  doc_id: string;
  title: string;
  category: string;
  folder_id: string;
  page_count: number;
  file_type: string;
  has_blueprint: boolean;
  blueprint_status: string;
  chapter_count: number;
  analyzed_chapters: number;
  toc_source: string;
  toc_locked: boolean;
  ai_engine: string;
  updated_at: string;
}

export interface BookBlueprintChapter {
  index: number;
  title: string;
  part?: string;
  page_start: number;
  page_end: number;
  summary: string;
  author_purpose: string;
  key_concepts: string[];
  scriptures: string[];
  key_quotes: Array<{ quote: string; page: number; source_basis?: string }>;
  analyzed: boolean;
}

export interface BookBlueprint {
  id: string;
  doc_id: string;
  notebook_id: string;
  book_title: string;
  author_name: string;
  analysis_mode: string;
  author_intent: string;
  core_thesis: string;
  target_readers: string;
  common_misconceptions: string[];
  narrative_arc: Array<{ stage: string; chapter_title: string; pages: string; flow: string }>;
  chapters: BookBlueprintChapter[];
  scripture_index: string[];
  key_quotes: Array<{ quote: string; page: number; source_basis?: string }>;
  analyzed_pages: number;
  total_pages: number;
  status: string;
  ai_engine: string;
  toc_source: string;
  toc_locked: boolean;
  page_offset: number;
  created_at: string;
  updated_at: string;
}

export interface LectureWorksheetItem {
  no: number;
  prompt_with_blank: string;
  answer: string;
  page_ref: number;
  source_basis?: string;
}

export interface QualityCriterionIssue {
  id: string;
  domain: string;
  label: string;
  score: number;
  advice: string;
}

export interface QualityAuditReport {
  deliverable_type: string;
  criteria_count: number;
  overall_score: number;
  passed_95: boolean;
  domain_scores: Record<string, number>;
  criteria_scores: Record<string, number>;
  below_95: QualityCriterionIssue[];
  source_kind?: string;
  source_label?: string;
}

export interface LecturePlan {
  id: string;
  course_id: string;
  week_no: number;
  doc_id: string;
  doc_title: string;
  bound_docs: LectureBoundDoc[];
  title: string;
  subtitle: string;
  prep_mode: string;
  lecture_mode: string;
  density: string;
  audience_preset: string;
  duration_minutes: number;
  page_start: number;
  page_end: number;
  chapter_title: string;
  author_intent_note: string;
  core_summary_3lines: string[];
  blocks: LectureBlock[];
  schema_version: number;
  status: LecturePlanStatus;
  scheduled_date: string;
  forked_from_id: string;
  forked_from_author: string;
  last_opened_at: string;
  private_notes_hidden?: number;
  worksheet: {
    title?: string;
    instructions?: string;
    items?: LectureWorksheetItem[];
    reflection_questions?: string[];
  };
  homework: {
    theme?: string;
    memory_verse?: string;
    daily_missions?: string[];
    next_week_share_prompt?: string;
  };
  infographic: Record<string, unknown>;
  kakao_cards: {
    pre_notice?: string;
    post_review?: string;
  };
  group_id: string;
  is_shared: boolean;
  owner_id: string;
  owner_label: string;
  version: number;
  drift_status?: 'verified' | 'shifted' | 'missing' | string;
  source_pub_id?: string;
  ai_engine: string;
  quality_report?: QualityAuditReport;
  visual_assets?: LectureVisualAsset[];
  created_at: string;
  updated_at: string;
}

export interface LectureCourseChapterRef {
  doc_id: string;
  book_title: string;
  chapter_index: number;
  title: string;
  page_start: number;
  page_end: number;
}

export interface LectureCourseWeek {
  week_no: number;
  title: string;
  status: LecturePlanStatus;
  scheduled_date: string;
  chapter_refs: LectureCourseChapterRef[];
  page_start: number;
  page_end: number;
  core_goal: string;
  prev_recap: string;
  next_preview: string;
  plan_id: string;
}

export interface LectureCourse {
  id: string;
  title: string;
  doc_id: string;
  doc_title: string;
  bound_docs: LectureBoundDoc[];
  course_type: string;
  lecture_mode: string;
  audience_preset: string;
  total_weeks: number;
  duration_minutes: number;
  start_date: string;
  forked_from_id: string;
  forked_from_author: string;
  description: string;
  curriculum: LectureCourseWeek[];
  group_id: string;
  is_shared: boolean;
  owner_id: string;
  owner_label: string;
  created_at: string;
  updated_at: string;
}

// ---- Phase 2: Church Profile Whitelabel, OCR Cleaner, Admin Meeting & Diff OS ----

export interface ChurchProfile {
  church_name: string;
  app_title: string;
  denomination: string;
  short_mark: string;
  primary_color: string;
  tagline: string;
  hierarchy: Array<{ key: string; label: string; priority: number; category: string }>;
  departments: string[];
  approval_slots: string[];
  discipleship_tracks: string[];
}

export interface OcrCleanReport {
  doc_id: string;
  doc_title: string;
  pages_fixed: number;
  chunks_fixed: number;
  total_fixes: number;
}

export interface MeetingAgendaItem {
  title: string;
  result: '가결' | '부결' | '보류' | string;
  summary: string;
  resolution: string;
}

export interface MeetingQuorumAudit {
  meeting_type: string;
  status: string;
  quorum_rule: string;
  notice_rule: string;
  effective_present: number;
  checks: Array<{ item: string; status: string; detail: string }>;
  citations: Array<{ doc_id: string; doc_title: string; heading: string; page: number; excerpt: string }>;
}

export interface MeetingRecord {
  id: string;
  meeting_type: string;
  title: string;
  meeting_date: string;
  location: string;
  chairperson: string;
  secretary: string;
  total_members: number;
  present_members: number;
  proxy_members: number;
  resolution_kind: 'general' | 'officer_election' | 'bylaw_amendment' | string;
  agenda: MeetingAgendaItem[];
  quorum_audit: MeetingQuorumAudit;
  notes: string;
  published_doc_id: string;
  owner_id: string;
  owner_label: string;
  created_at: string;
  updated_at: string;
}

export interface RegulationDiffResponse {
  old_doc: { id: string; title: string };
  new_doc: { id: string; title: string };
  summary: {
    added: number;
    modified: number;
    removed: number;
    unchanged: number;
    total_old: number;
    total_new: number;
  };
  rows: Array<{ article: string; status: '신설' | '개정' | '삭제' | string; before: string; after: string }>;
}

export interface ScriptureParsed {
  order: number;
  book: string;
  abbr: string;
  code: string;
  testament: 'OT' | 'NT';
  chapter: number;
  verse_start: number | null;
  verse_end: number | null;
  canonical: string;
  short: string;
  raw: string;
}

export interface ScriptureLookupHit {
  doc_id: string;
  doc_title: string;
  page_start: number;
  page_end: number;
  snippet: string;
  matched_refs: string[];
}

export interface ScriptureLookupResponse {
  ok: boolean;
  parsed: ScriptureParsed | null;
  query: string;
  hits: ScriptureLookupHit[];
  total: number;
}

export type AdminStudioArtifactType =
  | 'briefing'
  | 'faq'
  | 'study_guide'
  | 'timeline'
  | 'matrix'
  | 'audio_overview'
  | 'mindmap'
  | 'visual_deck'
  | 'governance_brief';

export type LectureStudioArtifactType =
  | 'lecture_workbook'
  | 'lecture_smallgroup'
  | 'lecture_devotional'
  | 'lecture_illustration'
  | 'lecture_qa_prep'
  | 'lecture_glossary'
  | 'lecture_liturgy'
  | 'lecture_quiz'
  | 'lecture_timeline'
  | 'lecture_matrix'
  | 'lecture_audio'
  | 'lecture_mindmap'
  | 'lecture_slides'
  | 'lecture_cuecard';

export type StudioArtifactType = AdminStudioArtifactType | LectureStudioArtifactType;

export interface StudioArtifactTypeInfo {
  id: StudioArtifactType;
  label: string;
  short_label: string;
  desc: string;
  badge: string;
  exports: Array<'md' | 'docx' | 'xlsx' | 'pptx' | 'svg' | 'html' | 'pdf' | 'ics' | 'wav'>;
}

export interface StudioCustomizeFormat {
  id: string;
  label: string;
  desc: string;
  badge?: string;
}

export interface StudioCustomizeSource {
  id: string;
  title: string;
  category: string;
  page_count: number;
  selected: boolean;
}

export interface StudioAiStatus {
  configured: boolean;
  provider_id: string;
  provider_label: string;
  model_label: string;
  estimated_tokens: number;
  usage_pct: number;
  offline_fallback_ready: boolean;
}

export interface StudioCustomizeMeta {
  artifact_type: StudioArtifactType;
  formats: StudioCustomizeFormat[];
  tones: string[];
  lengths: string[];
  prompt_label: string;
  prompt_placeholder: string;
  suggested_topics: string[];
  sources: StudioCustomizeSource[];
  ai_status: StudioAiStatus;
}

export interface StudioGenerateOptions {
  format_id?: string;
  tone?: string;
  length?: string;
  focus_prompt?: string;
  use_ai?: boolean;
}

export interface StudioCitation {
  index: number;
  chunk_id: number;
  doc_id: string;
  doc_title: string;
  category: string;
  priority: number;
  page_start: number;
  page_end: number;
  heading: string;
  section_path: string;
  excerpt: string;
}

export interface StudioArtifactSummary {
  id: string;
  notebook_id: string;
  artifact_type: StudioArtifactType;
  title: string;
  topic: string;
  doc_ids: string[];
  doc_count: number;
  grounding_score: number;
  verified_citations: number;
  generation_ms: number;
  mode: string;
  pinned: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface StudioArtifactDetail extends StudioArtifactSummary {
  payload: Record<string, unknown>;
  markdown_text: string;
  citations: StudioCitation[];
}
