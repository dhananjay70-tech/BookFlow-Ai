import {
  APPROVAL_STATUS_META,
  JOB_STATUS_META,
  SUBMISSION_STATUS_META,
} from '../utils/formatters';

const TONE_CLASSES = {
  slate: 'bg-slate-100 text-slate-700 border-slate-200',
  blue: 'bg-blue-50 text-blue-700 border-blue-200',
  indigo: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  purple: 'bg-purple-50 text-purple-700 border-purple-200',
  amber: 'bg-amber-50 text-amber-800 border-amber-200',
  emerald: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  rose: 'bg-rose-50 text-rose-700 border-rose-200',
};

const DOT_CLASSES = {
  slate: 'bg-slate-400',
  blue: 'bg-blue-500',
  indigo: 'bg-indigo-500',
  purple: 'bg-purple-500',
  amber: 'bg-amber-500',
  emerald: 'bg-emerald-500',
  rose: 'bg-rose-500',
};

export function StatusBadge({ value, kind = 'job', labelOverride }) {
  const map =
    kind === 'submission'
      ? SUBMISSION_STATUS_META
      : kind === 'approval'
        ? APPROVAL_STATUS_META
        : JOB_STATUS_META;

  const meta = map[value] || {
    label: value ? String(value).replace(/_/g, ' ') : 'Unknown',
    tone: 'slate',
  };

  const toneClass = TONE_CLASSES[meta.tone] || TONE_CLASSES.slate;
  const dotClass = DOT_CLASSES[meta.tone] || DOT_CLASSES.slate;
  const pulse = value === 'running' || value === 'paused_for_auth' || value === 'awaiting_confirmation';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${toneClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass} ${pulse ? 'animate-pulse' : ''}`} />
      {labelOverride || meta.label}
    </span>
  );
}
