const LAST_JOB_KEY = 'bookflow_last_job_id';
const SETTINGS_KEY = 'bookflow_ui_settings';

export function getLastJobId() {
  try {
    return window.localStorage.getItem(LAST_JOB_KEY) || '';
  } catch {
    return '';
  }
}

export function setLastJobId(jobId) {
  try {
    if (jobId) {
      window.localStorage.setItem(LAST_JOB_KEY, jobId);
    } else {
      window.localStorage.removeItem(LAST_JOB_KEY);
    }
  } catch {
    // Ignore storage quota or private browsing errors
  }
}

export function getSavedPreferences() {
  const defaults = {
    defaultOcrMode: 'auto',
    defaultCoverTheme: 'midnight',
    defaultRoyaltyPlan: '70%',
    defaultListPriceUsd: 9.99,
    autoNavigateOnUpload: true,
  };
  try {
    const raw = window.localStorage.getItem(SETTINGS_KEY);
    if (!raw) return defaults;
    return { ...defaults, ...JSON.parse(raw) };
  } catch {
    return defaults;
  }
}

export function savePreferences(prefs) {
  try {
    window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage errors
  }
}

export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const val = bytes / 1024 ** idx;
  return `${val >= 10 || idx === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[idx]}`;
}

export function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '0s';
  if (seconds < 1) return `${Math.round(seconds * 1000)}ms`;
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const totalSec = Math.floor(seconds);
  const mins = Math.floor(totalSec / 60);
  const remSec = totalSec % 60;
  if (mins < 60) return `${mins}m ${remSec}s`;
  const hrs = Math.floor(mins / 60);
  const remMin = mins % 60;
  return `${hrs}h ${remMin}m`;
}

export function formatDateTime(isoString) {
  if (!isoString) return '—';
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const SUBMISSION_STATUS_META = {
  not_started: {
    label: 'Not Started',
    description: 'Publishing workflow has not been initiated yet.',
    tone: 'slate',
  },
  draft_created: {
    label: 'Draft Created',
    description: 'Kindle eBook draft created on Amazon KDP.',
    tone: 'blue',
  },
  manuscript_uploaded: {
    label: 'Manuscript Uploaded',
    description: 'Validated EPUB manuscript uploaded to KDP draft.',
    tone: 'indigo',
  },
  cover_uploaded: {
    label: 'Cover Uploaded',
    description: 'Cover image uploaded to KDP draft.',
    tone: 'purple',
  },
  ready_for_approval: {
    label: 'Ready for Approval',
    description: 'Draft configured and ready for review.',
    tone: 'amber',
  },
  awaiting_final_confirmation: {
    label: 'Awaiting Final Confirmation',
    description: 'Paused before clicking Publish on KDP. Explicit confirmation required.',
    tone: 'amber',
  },
  submitted: {
    label: 'Submitted to KDP',
    description: 'Submission confirmed by Amazon KDP.',
    tone: 'emerald',
  },
  cancelled: {
    label: 'Cancelled (Draft Kept)',
    description: 'User declined final submission; kept as unpublished draft.',
    tone: 'slate',
  },
  failed: {
    label: 'Submission Failed',
    description: 'KDP automation stopped with an error.',
    tone: 'rose',
  },
};

export const APPROVAL_STATUS_META = {
  not_submitted: { label: 'Not Submitted', tone: 'slate' },
  draft_only: { label: 'Draft Only (Unpublished)', tone: 'amber' },
  pending_amazon_review: { label: 'Pending Amazon Review', tone: 'blue' },
};

export const JOB_STATUS_META = {
  pending: { label: 'Ready / Pending', tone: 'indigo' },
  running: { label: 'Processing', tone: 'blue' },
  paused_for_auth: { label: 'Needs KDP Sign-In / OTP', tone: 'amber' },
  awaiting_confirmation: { label: 'Awaiting Final Approval', tone: 'purple' },
  completed: { label: 'Submitted', tone: 'emerald' },
  failed: { label: 'Failed', tone: 'rose' },
  cancelled: { label: 'Cancelled', tone: 'slate' },
};
