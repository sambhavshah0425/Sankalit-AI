import { apiClient } from './client';
import type { DocumentItem } from '../types/document';

export async function fetchDocuments(): Promise<DocumentItem[]> {
  const res = await apiClient<{ documents: DocumentItem[]; count: number }>('/documents', {
    method: 'GET',
  });
  return res.documents;
}

export async function uploadDocument(
  file: File,
  visibility = 'COMPANY',
  confidentialityLevel = 'INTERNAL',
  documentTitle?: string,
  domainId?: number
): Promise<any> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('visibility', visibility);
  formData.append('confidentiality_level', confidentialityLevel);
  if (documentTitle) formData.append('document_title', documentTitle);
  if (domainId) formData.append('domain_id', String(domainId));

  return apiClient('/documents/upload', {
    method: 'POST',
    body: formData,
  });
}

export async function deleteDocument(documentId: number): Promise<void> {
  await apiClient(`/documents/${documentId}`, {
    method: 'DELETE',
  });
}

export async function updateDocument(
  documentId: number,
  data: {
    document_title?: string;
    domain_id?: number;
    category_id?: number;
    confidentiality_level?: string;
  }
): Promise<any> {
  return apiClient(`/documents/${documentId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  });
}
