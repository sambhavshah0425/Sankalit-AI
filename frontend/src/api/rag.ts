import { apiClient, getStoredToken, clearStoredTokens } from './client';
import type { KnowledgeDomain, RAGQueryResponse } from '../types/chat';
import type { HealthStatus, RAGStats } from '../types/document';

export interface StreamCallbacks {
  onMetadata?: (meta: {
    sources?: any[];
    detected_domain?: string;
    classification?: string;
    retrieval_status?: 'success' | 'insufficient_context' | 'error' | 'generating';
    model?: string;
    model_tier?: 'fast' | 'deep';
  }) => void;
  onDelta?: (delta: string) => void;
  onDone?: (data?: any) => void;
  onError?: (err: Error) => void;
}

export interface ChatHistoryPayload {
  role: 'user' | 'assistant';
  content: string;
}

export async function fetchKnowledgeDomains(): Promise<KnowledgeDomain[]> {
  try {
    const res = await apiClient<{ domains: KnowledgeDomain[]; total: number }>('/knowledge/domains', {
      method: 'GET',
    });
    return res.domains || [];
  } catch (err) {
    console.error('Failed to fetch knowledge domains', err);
    return [];
  }
}

export async function fetchModelTiers(): Promise<{ models: any[]; default: string }> {
  try {
    return await apiClient<{ models: any[]; default: string }>('/rag/models', {
      method: 'GET',
    });
  } catch (err) {
    console.error('Failed to fetch model tiers', err);
    return {
      models: [
        { id: 'fast', name: 'Fast (1.7B)', tag: 'qwen3:1.7b', speed: 'Fast (~16 t/s)' },
        { id: 'deep', name: 'Deep Reasoning (3B)', tag: 'qwen2.5:3b', speed: 'Moderate (~9 t/s)' },
      ],
      default: 'fast',
    };
  }
}

export async function askKnowledgeBase(
  query: string,
  history?: ChatHistoryPayload[],
  top_k = 5,
  min_score = 0.25,
  response_mode?: string,
  domain_slug?: string,
  domain_id?: number,
  model_tier?: string,
  reference_content?: string,
  reference_sources?: any[]
): Promise<RAGQueryResponse> {
  return apiClient<RAGQueryResponse>('/rag/query', {
    method: 'POST',
    body: JSON.stringify({
      query,
      history,
      top_k,
      min_score,
      detailed: true, // Request citation metadata for UI drawer
      response_mode,
      domain_slug: domain_slug || undefined,
      domain_id: domain_id || undefined,
      model_tier: model_tier || undefined,
      reference_content: reference_content || undefined,
      reference_sources: reference_sources && reference_sources.length > 0 ? reference_sources : undefined,
    }),
  });
}

export async function askKnowledgeBaseStream(
  query: string,
  callbacks: StreamCallbacks,
  history?: ChatHistoryPayload[],
  top_k = 5,
  min_score = 0.25,
  response_mode?: string,
  domain_slug?: string,
  domain_id?: number,
  model_tier?: string,
  reference_content?: string,
  reference_sources?: any[]
): Promise<void> {
  const token = getStoredToken();
  const response = await fetch('/rag/query/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      query,
      history,
      top_k,
      min_score,
      detailed: true,
      response_mode,
      domain_slug: domain_slug || undefined,
      domain_id: domain_id || undefined,
      model_tier: model_tier || undefined,
      reference_content: reference_content || undefined,
      reference_sources: reference_sources && reference_sources.length > 0 ? reference_sources : undefined,
    }),
  });

  if (!response.ok) {
    if (response.status === 401) {
      clearStoredTokens();
      throw new Error('Authentication expired. Please log in.');
    }
    const errText = await response.text();
    throw new Error(errText || `Server error: ${response.status}`);
  }

  if (!response.body) {
    throw new Error('No readable stream available in response.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n\n');
    buffer = lines.pop() || '';

    for (const chunk of lines) {
      if (!chunk.trim()) continue;
      const eventMatch = chunk.match(/^event:\s*(\w+)/m);
      const dataMatch = chunk.match(/^data:\s*(.+)$/m);
      if (!eventMatch || !dataMatch) continue;

      const eventType = eventMatch[1];
      try {
        const payload = JSON.parse(dataMatch[1]);
        if (eventType === 'metadata') {
          callbacks.onMetadata?.(payload);
        } else if (eventType === 'delta') {
          callbacks.onDelta?.(payload.text || '');
        } else if (eventType === 'done') {
          callbacks.onDone?.(payload);
        } else if (eventType === 'error') {
          callbacks.onError?.(new Error(payload.error || 'Stream error'));
        }
      } catch (e) {
        console.error('Failed to parse SSE payload', e);
      }
    }
  }

  if (buffer.trim()) {
    const eventMatch = buffer.match(/^event:\s*(\w+)/m);
    const dataMatch = buffer.match(/^data:\s*(.+)$/m);
    if (eventMatch && dataMatch) {
      try {
        const payload = JSON.parse(dataMatch[1]);
        if (eventMatch[1] === 'delta') {
          callbacks.onDelta?.(payload.text || '');
        } else if (eventMatch[1] === 'done') {
          callbacks.onDone?.(payload);
        }
      } catch (e) {
        // ignore
      }
    }
  }
}

export async function checkOllamaHealth(): Promise<HealthStatus> {
  try {
    const res = await apiClient<{ status: string; model: string }>('/health/ollama', {
      method: 'GET',
    });
    return {
      status: res.status === 'connected' ? 'connected' : 'unavailable',
      model: res.model,
    };
  } catch (err: any) {
    return {
      status: 'unavailable',
      detail: err.message || 'Ollama unavailable',
    };
  }
}

export async function getRAGStats(): Promise<RAGStats> {
  return apiClient<RAGStats>('/rag/stats', {
    method: 'GET',
  });
}
