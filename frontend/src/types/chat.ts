export type ResponseMode =
  | 'auto'
  | 'commercial'
  | 'technical'
  | 'table'
  | 'comparison'
  | 'sop'
  | 'boq'
  | 'email'
  | 'specs'
  | 'executive'
  | 'compliance';

export type ModelTier = 'fast' | 'deep';

export interface ModelOption {
  id: ModelTier;
  name: string;
  tag: string;
  description: string;
  speed: string;
  ttft: string;
  icon: string;
}

export type GroundingStatus =
  | 'SUPPORTED'
  | 'PARTIALLY_SUPPORTED'
  | 'CONTRADICTED'
  | 'UNSUPPORTED'
  | 'NOT_VERIFIABLE';

export interface GroundingClaim {
  claim_id: string;
  claim_text: string;
  nature: string;
  is_verifiable: boolean;
  status: GroundingStatus;
  confidence: number;
  evidence_chunk_id?: number | null;
  source_document?: string | null;
  document_title?: string | null;
  domain_slug?: string | null;
  page_number?: number | null;
  chunk_index?: number | null;
  relevant_excerpt?: string;
  contradiction_details?: string | null;
}

export interface GroundingSummary {
  total_sentences: number;
  verifiable_claims_count: number;
  supported_count: number;
  partially_supported_count: number;
  contradicted_count: number;
  unsupported_count: number;
  not_verifiable_count: number;
  grounding_score: number | null;
  formula: string;
  claims: GroundingClaim[];
}

export interface SourceCitation {
  filename: string;
  chunk_index: number;
  similarity: number;
  document_title?: string;
  domain_slug?: string;
  content?: string;
  retrieval_method?: 'hybrid' | 'vector' | 'bm25';
}

export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  sources?: SourceCitation[];
  detected_domain?: string;
  retrieval_status?: 'success' | 'insufficient_context' | 'error' | 'generating';
  isError?: boolean;
  grounding?: GroundingSummary;
  model?: string;
  model_tier?: ModelTier;
}

export interface KnowledgeDomain {
  id: number;
  name: string;
  slug: string;
  description?: string;
  category_count?: number;
  document_count?: number;
  is_active?: boolean;
}

export interface ConversationSession {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  summary?: string;
  messages: Message[];
}

export interface RAGQueryResponse {
  answer: string;
  query?: string;
  question?: string;
  normalized_query?: string;
  classification?: string;
  detected_domain?: string;
  sources?: SourceCitation[];
  citations?: Array<{ filename: string; chunk_index: number }>;
  retrieval_status?: 'success' | 'insufficient_context' | 'error' | 'generating';
  model?: string;
  session_summary?: string;
  grounding?: GroundingSummary;
}

