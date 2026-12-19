import { Link } from 'react-router-dom';
import { ArrowRight, BookOpen, Clock, FileCheck2 } from 'lucide-react';
import { StatusBadge } from './StatusBadge';
import { formatBytes, formatDateTime, formatDuration } from '../utils/formatters';

function resolvePrimaryDestination(job) {
  if (job.submission_status === 'submitted' || job.checkpoints?.validation?.completed) {
    return { to: `/publishing/${job.job_id}`, label: 'Publishing' };
  }
  if (job.checkpoints?.epub?.completed || job.checkpoints?.cover?.completed) {
    return { to: `/preview/${job.job_id}`, label: 'Preview EPUB' };
  }
  if (job.checkpoints?.metadata?.completed || job.checkpoints?.document_analysis?.completed) {
    return { to: `/book/${job.job_id}`, label: 'Edit Metadata' };
  }
  return { to: `/processing/${job.job_id}`, label: 'Track Progress' };
}

export function BookCard({ job }) {
  const dest = resolvePrimaryDestination(job);
  const metaTitle = job.checkpoints?.metadata?.details?.title;
  const displayTitle = metaTitle || job.original_filename;
  const elapsed = job.time_report?.wall_elapsed_seconds ?? job.elapsed_seconds ?? 0;

  return (
    <div className="saas-card saas-card-hover flex flex-col justify-between p-5">
      <div>
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-50 to-purple-100 text-indigo-600">
              <BookOpen className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h3 className="truncate text-sm font-semibold text-slate-900" title={displayTitle}>
                {displayTitle}
              </h3>
              <p className="truncate text-xs text-slate-500">
                {job.original_filename} • {formatBytes(job.file_size_bytes)}
              </p>
            </div>
          </div>
          <StatusBadge value={job.status} kind="job" />
        </div>

        <div className="mt-4">
          <div className="mb-1.5 flex items-center justify-between text-xs">
            <span className="font-medium capitalize text-slate-600">
              {String(job.current_stage || '').replace(/_/g, ' ')}
            </span>
            <span className="font-semibold text-slate-900">{Math.round(job.progress || 0)}%</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className={`h-full rounded-full ${
                job.status === 'failed'
                  ? 'bg-rose-500'
                  : 'bg-gradient-to-r from-indigo-600 to-purple-600'
              }`}
              style={{ width: `${Math.min(100, Math.max(0, job.progress || 0))}%` }}
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <StatusBadge value={job.submission_status} kind="submission" />
          {job.artifacts?.epub_ready && (
            <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
              <FileCheck2 className="h-3 w-3 text-indigo-600" />
              EPUB Ready
            </span>
          )}
        </div>
      </div>

      <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3.5 text-xs">
        <div className="flex items-center gap-1.5 text-slate-500">
          <Clock className="h-3.5 w-3.5" />
          <span>{formatDuration(elapsed)}</span>
          <span className="text-slate-300">•</span>
          <span>{formatDateTime(job.created_at)}</span>
        </div>

        <Link
          to={dest.to}
          className="inline-flex items-center gap-1 font-semibold text-indigo-600 transition-colors hover:text-indigo-700"
        >
          {dest.label}
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>
    </div>
  );
}
