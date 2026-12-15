import { apiClient } from './client';
import type { ConversationSession, Message } from '../types/chat';

export async function fetchChatSessions(limit = 50): Promise<ConversationSession[]> {
  const res = await apiClient<{ sessions: ConversationSession[] }>(
    `/chat/sessions?limit=${limit}`
  );
  return res.sessions || [];
}

export async function upsertChatSession(
  session: ConversationSession
): Promise<ConversationSession> {
  const res = await apiClient<{ session: ConversationSession }>(
    `/chat/sessions/${encodeURIComponent(session.id)}`,
    {
      method: 'PUT',
      body: JSON.stringify({
        id: session.id,
        title: session.title,
        summary: session.summary,
        createdAt: session.createdAt,
        updatedAt: session.updatedAt,
        messages: session.messages,
      }),
    }
  );
  return res.session;
}

export async function persistChatMessage(
  sessionId: string,
  message: Message,
  sessionMeta?: { session_title?: string; session_summary?: string }
): Promise<Message> {
  const res = await apiClient<{ message: Message }>(
    `/chat/sessions/${encodeURIComponent(sessionId)}/messages`,
    {
      method: 'POST',
      body: JSON.stringify({
        id: message.id,
        role: message.role,
        content: message.content,
        timestamp: message.timestamp,
        sources: message.sources,
        grounding: message.grounding,
        detected_domain: message.detected_domain,
        retrieval_status: message.retrieval_status,
        model: message.model,
        model_tier: message.model_tier,
        isError: message.isError,
        session_title: sessionMeta?.session_title,
        session_summary: sessionMeta?.session_summary,
      }),
    }
  );
  return res.message;
}

export async function deleteChatSession(sessionId: string): Promise<void> {
  await apiClient<{ deleted: boolean; id: string }>(
    `/chat/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: 'DELETE',
    }
  );
}
