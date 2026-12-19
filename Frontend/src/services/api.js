import axios from 'axios';

export const API_BASE_URL =
  (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 300000,
});

export function extractErrorMessage(error, fallback = 'Unexpected server error') {
  if (!error) return fallback;
  if (error.response?.data?.detail) {
    const detail = error.response.data.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => item?.msg || JSON.stringify(item))
        .join('; ');
    }
    return JSON.stringify(detail);
  }
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return `Request to ${API_BASE_URL} timed out.`;
  }
  if (error.code === 'ERR_NETWORK' || error.message === 'Network Error') {
    return `Cannot reach backend at ${API_BASE_URL}. Check the API URL, backend availability, and CORS configuration.`;
  }
  return error.message || fallback;
}

export async function checkHealth() {
  const { data } = await apiClient.get('/api/health');
  if (
    !data ||
    !['ok', 'degraded'].includes(data.status) ||
    typeof data.database_ok !== 'boolean'
  ) {
    throw new Error('Backend health endpoint returned an invalid response.');
  }
  return data;
}

export async function uploadPdf(file, onUploadProgress) {
  const formData = new FormData();
  formData.append('file', file);
  const { data } = await apiClient.post('/api/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (evt) => {
      if (onUploadProgress && evt.total) {
        onUploadProgress(Math.round((evt.loaded * 100) / evt.total));
      }
    },
  });
  return data;
}

export async function extractPdf(jobId, options = { ocr_mode: 'auto', force: false, background: false }) {
  const { data } = await apiClient.post(`/api/extract/${encodeURIComponent(jobId)}`, options);
  return data;
}

export async function generateMetadata(jobId, payload = { force: false }) {
  const { data } = await apiClient.post(`/api/metadata/${encodeURIComponent(jobId)}`, payload);
  return data;
}

export async function getMetadata(jobId) {
  const { data } = await apiClient.get(`/api/metadata/${encodeURIComponent(jobId)}`);
  return data;
}

export async function updateMetadata(jobId, metadata) {
  const { data } = await apiClient.put(`/api/metadata/${encodeURIComponent(jobId)}`, metadata);
  return data;
}

export async function generateCover(jobId, payload = { theme: 'midnight', force: false }) {
  const { data } = await apiClient.post(`/api/cover/${encodeURIComponent(jobId)}`, payload);
  return data;
}

export function getCoverPreviewUrl(jobId, cacheBust) {
  const qs = cacheBust ? `?t=${encodeURIComponent(cacheBust)}` : '';
  return `${API_BASE_URL}/api/cover/${encodeURIComponent(jobId)}${qs}`;
}

export async function uploadCustomCover(jobId, file, onUploadProgress) {
  const formData = new FormData();
  formData.append('file', file);
  const { data } = await apiClient.post(`/api/cover/${encodeURIComponent(jobId)}/upload`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (evt) => {
      if (onUploadProgress && evt.total) {
        onUploadProgress(Math.round((evt.loaded * 100) / evt.total));
      }
    },
  });
  return data;
}

export async function generateEpub(jobId, payload = { force: false }) {
  const { data } = await apiClient.post(`/api/epub/${encodeURIComponent(jobId)}`, payload);
  return data;
}

export async function validateEpub(jobId) {
  const { data } = await apiClient.post(`/api/validate/${encodeURIComponent(jobId)}`);
  return data;
}

export function getEpubDownloadUrl(jobId) {
  return `${API_BASE_URL}/api/books/${encodeURIComponent(jobId)}/download`;
}

export async function downloadEpub(jobId, suggestedFilename = 'book.epub') {
  const response = await apiClient.get(`/api/books/${encodeURIComponent(jobId)}/download`, {
    responseType: 'blob',
  });
  const blobUrl = window.URL.createObjectURL(new Blob([response.data], { type: 'application/epub+zip' }));
  const anchor = document.createElement('a');
  anchor.href = blobUrl;
  anchor.setAttribute('download', suggestedFilename);
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(blobUrl);
}

export async function startKdpPublish(jobId, payload) {
  const { data } = await apiClient.post(`/api/publish/${encodeURIComponent(jobId)}`, payload);
  return data;
}

export async function resumeKdpAuth(jobId) {
  const { data } = await apiClient.post(`/api/publish/${encodeURIComponent(jobId)}/resume-auth`);
  return data;
}

export async function confirmKdpSubmit(jobId, payload) {
  const { data } = await apiClient.post(`/api/publish/${encodeURIComponent(jobId)}/confirm-submit`, payload);
  return data;
}

export async function getKdpStatus(jobId) {
  const { data } = await apiClient.get(`/api/publish/${encodeURIComponent(jobId)}/status`);
  return data;
}

export async function listJobs(params = { limit: 50, offset: 0 }) {
  const { data } = await apiClient.get('/api/jobs', { params });
  return data;
}

export async function getJob(jobId) {
  const { data } = await apiClient.get(`/api/jobs/${encodeURIComponent(jobId)}`);
  return data;
}

export async function cleanupJobTemp(jobId) {
  const { data } = await apiClient.post(`/api/jobs/${encodeURIComponent(jobId)}/cleanup`);
  return data;
}

export function subscribeJobEvents(jobId, handlers = {}) {
  const url = `${API_BASE_URL}/api/jobs/${encodeURIComponent(jobId)}/events`;
  const source = new EventSource(url);

  const eventNames = [
    'snapshot',
    'stage_started',
    'stage_progress',
    'stage_completed',
    'kdp_progress',
    'job_completed',
    'job_failed',
    'job_cancelled',
    'heartbeat',
  ];

  eventNames.forEach((evtName) => {
    source.addEventListener(evtName, (event) => {
      try {
        const parsed = JSON.parse(event.data);
        handlers.onEvent?.(evtName, parsed);
      } catch {
        // Ignore malformed SSE payload
      }
    });
  });

  source.onerror = (err) => {
    handlers.onError?.(err);
  };

  return () => {
    source.close();
  };
}
