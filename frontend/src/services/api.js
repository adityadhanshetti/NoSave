const BASE_URL = '';

// Health
export async function getHealth() {
  const res = await fetch(`${BASE_URL}/health`);
  if (!res.ok) throw new Error('Health check failed');
  return res.json();
}

// Documents
export async function getDocuments() {
  const res = await fetch(`${BASE_URL}/api/documents`);
  if (!res.ok) throw new Error('Failed to fetch documents');
  return res.json();
} 

export async function getDocumentDetails(documentId) {
  const res = await fetch(`${BASE_URL}/api/documents/${documentId}`);
  if (!res.ok) throw new Error('Failed to fetch document details');
  return res.json();
}

export async function deleteDocument(documentId) {
  const res = await fetch(`${BASE_URL}/api/documents/${documentId}`, {
    method: 'DELETE',
  });
  if (!res.ok) throw new Error('Failed to delete document');
  return res.json();
}

export function ingestFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const formData = new FormData();
    formData.append('file', file);

    if (xhr.upload) {
      xhr.upload.addEventListener('progress', (e) => {
        if (e.lengthComputable && e.total > 0) {
          const percent = Math.min(99, Math.round((e.loaded / e.total) * 100));
          if (onProgress) onProgress(percent, e.loaded, e.total);
        }
      });
    }

    xhr.addEventListener('load', () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        if (onProgress) onProgress(100, file.size, file.size);
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          resolve(xhr.responseText);
        }
      } else {
        try {
          const err = JSON.parse(xhr.responseText);
          reject(new Error(err.detail || `Upload failed (${xhr.status})`));
        } catch {
          reject(new Error(`Upload failed with status ${xhr.status}`));
        }
      }
    });

    xhr.addEventListener('error', () => reject(new Error('Network error during file upload')));
    xhr.addEventListener('abort', () => reject(new Error('Upload was cancelled')));

    xhr.open('POST', `${BASE_URL}/api/ingest/file`);
    xhr.send(formData);
  });
}

// PostgreSQL Persistent Chat Sessions
export async function getChatSessions() {
  const res = await fetch(`${BASE_URL}/api/chats`);
  if (!res.ok) throw new Error('Failed to fetch chat sessions from database');
  return res.json();
}

export async function createChatSession(title = 'New Chat') {
  const res = await fetch(`${BASE_URL}/api/chats`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) throw new Error('Failed to create chat session in database');
  return res.json();
}

export async function getChatSession(sessionId) {
  const res = await fetch(`${BASE_URL}/api/chats/${sessionId}`);
  if (!res.ok) throw new Error('Failed to fetch chat messages from database');
  return res.json();
}

export async function deleteChatSession(sessionId) {
  const res = await fetch(`${BASE_URL}/api/chats/${sessionId}`, {
    method: 'DELETE',
  });
  if (!res.ok) throw new Error('Failed to delete chat session from database');
  return res.json();
}

export async function updateChatSession(sessionId, title) {
  const res = await fetch(`${BASE_URL}/api/chats/${sessionId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) throw new Error('Failed to update chat title in database');
  return res.json();
}

// Queries (Stream & Text with database session persistence)
export async function queryText({ query, sessionId = null, documentId = null }) {
  const formData = new FormData();
  formData.append('query', query);
  if (sessionId) formData.append('session_id', sessionId);
  if (documentId) formData.append('document_id', documentId);

  const res = await fetch(`${BASE_URL}/api/query/text`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || 'Query failed');
  }
  return res.json();
}

export async function streamQueryText({ 
  query, 
  sessionId = null, 
  documentId = null, 
  useDocuments = true,
  useWeb = false,
  onMeta,
  onToken, 
  onDone, 
  onError 
}) {
  const formData = new FormData();
  formData.append('query', query);
  if (sessionId) formData.append('session_id', sessionId);
  if (documentId) formData.append('document_id', documentId);
  formData.append('use_documents', useDocuments ? 'true' : 'false');
  if (useWeb) formData.append('use_web', 'true');

  try {
    const res = await fetch(`${BASE_URL}/api/query/stream`, {
      method: 'POST',
      body: formData,
    });

    if (!res.ok) {
      throw new Error('Streaming query failed');
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() || '';

      for (const block of blocks) {
        const trimmed = block.trim();
        if (!trimmed.startsWith('data: ')) continue;
        const jsonStr = trimmed.slice(6);
        try {
          const parsed = JSON.parse(jsonStr);
          if (parsed.type === 'meta') {
            onMeta?.(parsed);
          } else if (parsed.type === 'token') {
            onToken?.(parsed.token);
          } else if (parsed.type === 'done') {
            onDone?.(parsed);
          } else if (parsed.type === 'error') {
            onError?.(parsed.error);
          }
        } catch (e) {
          console.error('Error parsing SSE event:', e);
        }
      }
    }
  } catch (err) {
    onError?.(err.message || String(err));
  }
}

// ==========================================
// Temporary Chat API (Zero Permanent Storage)
// ==========================================

export async function createTemporaryChatSession(ttlMinutes = 30) {
  const res = await fetch(`${BASE_URL}/api/temp-chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ttl_minutes: ttlMinutes }),
  });
  if (!res.ok) throw new Error('Failed to create temporary chat session');
  return res.json();
}

export async function getTemporaryChatSession(sessionId, sessionToken) {
  if (!sessionId || sessionId === 'undefined' || sessionId === 'null') {
    return null;
  }
  const headers = {};
  if (sessionToken) headers['X-Session-Token'] = sessionToken;
  const res = await fetch(`${BASE_URL}/api/temp-chat/${sessionId}`, { headers });
  if (!res.ok) throw new Error('Failed to fetch temporary chat session');
  return res.json();
}

export async function deleteTemporaryChatSession(sessionId, sessionToken) {
  if (!sessionId || sessionId === 'undefined' || sessionId === 'null') {
    return { success: true };
  }
  const headers = {};
  if (sessionToken) headers['X-Session-Token'] = sessionToken;
  const res = await fetch(`${BASE_URL}/api/temp-chat/${sessionId}`, {
    method: 'DELETE',
    headers,
  });
  if (!res.ok) throw new Error('Failed to delete temporary chat session');
  return res.json();
}

export function uploadTemporaryFile(sessionId, file, sessionToken, onProgress) {
  return new Promise((resolve, reject) => {
    if (!sessionId || sessionId === 'undefined' || sessionId === 'null') {
      return reject(new Error('Invalid temporary session ID.'));
    }
    const xhr = new XMLHttpRequest();
    const formData = new FormData();
    formData.append('file', file);

    if (xhr.upload) {
      xhr.upload.addEventListener('progress', (e) => {
        if (e.lengthComputable && e.total > 0) {
          const percent = Math.min(99, Math.round((e.loaded / e.total) * 100));
          if (onProgress) onProgress(percent, e.loaded, e.total);
        }
      });
    }

    xhr.addEventListener('load', () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        if (onProgress) onProgress(100, file.size, file.size);
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          resolve(xhr.responseText);
        }
      } else {
        try {
          const err = JSON.parse(xhr.responseText);
          reject(new Error(err.detail || `Upload failed (${xhr.status})`));
        } catch {
          reject(new Error(`Upload failed with status ${xhr.status}`));
        }
      }
    });

    xhr.addEventListener('error', () => reject(new Error('Network error during temporary upload')));
    xhr.addEventListener('abort', () => reject(new Error('Temporary upload was cancelled')));

    xhr.open('POST', `${BASE_URL}/api/temp-chat/${sessionId}/upload`);
    if (sessionToken) xhr.setRequestHeader('X-Session-Token', sessionToken);
    xhr.send(formData);
  });
}

export async function streamTemporaryQueryText({
  sessionId,
  sessionToken,
  query,
  documentId = null,
  useDocuments = true,
  onMeta,
  onToken,
  onDone,
  onError
}) {
  if (!sessionId || sessionId === 'undefined' || sessionId === 'null') {
    if (onError) onError(new Error('Invalid temporary session ID.'));
    return;
  }
  const formData = new FormData();
  formData.append('query', query);
  if (documentId) formData.append('document_id', documentId);
  formData.append('use_documents', useDocuments ? 'true' : 'false');

  const headers = {};
  if (sessionToken) headers['X-Session-Token'] = sessionToken;

  try {
    const res = await fetch(`${BASE_URL}/api/temp-chat/${sessionId}/query/stream`, {
      method: 'POST',
      headers,
      body: formData,
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || 'Temporary streaming query failed');
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() || '';

      for (const block of blocks) {
        const trimmed = block.trim();
        if (!trimmed.startsWith('data: ')) continue;
        const jsonStr = trimmed.slice(6);
        try {
          const parsed = JSON.parse(jsonStr);
          if (parsed.type === 'meta') {
            onMeta?.(parsed);
          } else if (parsed.type === 'token') {
            onToken?.(parsed.token);
          } else if (parsed.type === 'done') {
            onDone?.(parsed);
          } else if (parsed.type === 'error') {
            onError?.(parsed.error);
          }
        } catch (e) {
          console.error('Error parsing temporary SSE event:', e);
        }
      }
    }
  } catch (err) {
    onError?.(err.message || String(err));
  }
}


// First-run setup (device check + model download)
export async function getSetupStatus() {
  const res = await fetch(`${BASE_URL}/api/setup/status`);
  if (!res.ok) throw new Error('Could not read setup status');
  return res.json();
}

export async function startSetupDownload() {
  const res = await fetch(`${BASE_URL}/api/setup/start`, { method: 'POST' });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'Could not start the download');
  return data;
}
