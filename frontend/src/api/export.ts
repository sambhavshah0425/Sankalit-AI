import { getStoredToken } from './client';
import type { GroundingSummary, SourceCitation } from '../types/chat';

export interface ExportPayload {
  query: string;
  content: string;
  sources?: SourceCitation[];
  grounding?: GroundingSummary;
  response_mode?: string;
  include_sources?: boolean;
}

export async function downloadExportFile(
  format: 'pdf' | 'docx' | 'markdown',
  payload: ExportPayload
): Promise<void> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };

  const bodyData = {
    ...payload,
    include_sources: payload.include_sources ?? false,
  };

  // Primary endpoint with automatic fallback
  let response = await fetch(`/export/${format}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(bodyData),
  });

  if (response.status === 404) {
    // Try alternate routed path
    response = await fetch(`/api/export/${format}`, {
      method: 'POST',
      headers,
      body: JSON.stringify(bodyData),
    });
  }

  if (!response.ok) {
    if (response.status === 401) {
      throw new Error('Your session has expired. Please refresh the page or log in again.');
    }
    let errDetail = `Export failed with status ${response.status}`;
    try {
      const errJson = await response.json();
      if (errJson && errJson.detail) {
        errDetail = errJson.detail;
      }
    } catch {
      const errText = await response.text();
      if (errText) errDetail = errText;
    }
    throw new Error(errDetail);
  }

  const blob = await response.blob();
  const ext = format === 'markdown' ? 'md' : format;
  const contentDisp = response.headers.get('Content-Disposition');
  let filename = `Sankalit_${format.toUpperCase()}_${Date.now()}.${ext}`;
  if (contentDisp && contentDisp.includes('filename=')) {
    const match = contentDisp.match(/filename="?([^"]+)"?/);
    if (match && match[1]) {
      filename = match[1];
    }
  }

  const blobUrl = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = blobUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(blobUrl);
}
