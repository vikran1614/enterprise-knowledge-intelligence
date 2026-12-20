export type Role = "Admin" | "Manager" | "Employee" | "Guest";
export type Department = "HR" | "Finance" | "Legal" | "Engineering" | "General";
export type Sensitivity = "Public" | "Internal" | "Confidential" | "Restricted";
export type IngestionStatus = "Queued" | "Parsing" | "Embedding" | "Indexed" | "Failed";
export type RetrievalMode = "dense_only" | "bm25_only" | "hybrid" | "hybrid_rerank";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  department: Department;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface DocumentItem {
  id: string;
  title: string;
  filename: string;
  file_type: string;
  owner_id: string | null;
  department: Department;
  sensitivity: Sensitivity;
  allowed_roles: string[];
  current_version: number;
  status: IngestionStatus;
  description: string | null;
  tags: string[];
  created_at: string;
  updated_at: string;
  chunk_count: number;
  page_count: number;
  ocr_used: boolean;
}

export interface DocumentVersion {
  id: string;
  document_id: string;
  version: number;
  filename: string;
  sha256_hash: string;
  file_size_bytes: number;
  mime_type: string;
  page_count: number;
  ocr_used: boolean;
  created_at: string;
}

export interface Citation {
  citation_index: number;
  document_id: string;
  chunk_id?: string | null;
  doc_title: string;
  page_number: number;
  section_heading?: string | null;
  snippet: string;
  score: number;
  department?: string | null;
  sensitivity?: string | null;
  chunk_type?: string | null;
}

export interface ClaimVerification {
  claim_text: string;
  label: "Supported" | "Partially" | "Unsupported" | string;
  confidence: number;
  evidence_chunk_id?: string | null;
  doc_title?: string | null;
  page_number?: number | null;
  rationale: string;
}

export interface ChatAskResponse {
  conversation_id: string;
  message_id: string;
  answer: string;
  retrieval_mode: RetrievalMode;
  model_used: string;
  verification_status: string | null;
  verification_confidence: number | null;
  faithfulness_score: number | null;
  stripped_unsupported_count: number;
  blocked_chunks_count: number;
  injection_flagged: boolean;
  citations: Citation[];
  claims: ClaimVerification[];
  latency_ms: Record<string, number>;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface WorkflowStep {
  id: string;
  step_order: number;
  tool_name: string;
  description: string;
  requires_approval: boolean;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown> | null;
  status: string;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface ApprovalRequest {
  id: string;
  workflow_id: string;
  step_id: string;
  action_summary: string;
  payload_preview: Record<string, unknown>;
  status: string;
  decision_comment: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface Workflow {
  id: string;
  user_id: string;
  title: string;
  goal: string;
  status: string;
  plan_json: Array<Record<string, unknown>>;
  final_output: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  steps: WorkflowStep[];
  approvals: ApprovalRequest[];
}

export interface AuditLog {
  id: string;
  user_email: string | null;
  user_role: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  query_text: string | null;
  retrieval_mode: string | null;
  model_used: string | null;
  retrieved_chunk_ids: string[];
  blocked_count: number;
  latency_ms: number;
  stage_latencies: Record<string, number>;
  status: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EvaluationRun {
  id: string;
  name: string;
  config_name: string;
  retrieval_mode: string;
  rbac_enabled: boolean;
  verification_enabled: boolean;
  total_queries: number;
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
  answer_faithfulness: number;
  citation_accuracy: number;
  unauthorized_block_rate: number;
  leak_count: number;
  answer_completeness: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  stage_latencies: Record<string, number>;
  metadata_json: Record<string, unknown>;
  created_at: string;
}
