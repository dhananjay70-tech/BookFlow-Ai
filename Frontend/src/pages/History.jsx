import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { History as HistoryIcon, Rocket, Search } from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { StatusBadge } from '../components/StatusBadge';
import { extractErrorMessage, listJobs } from '../services/api';
import { useToast } from '../hooks/useToast';
import { formatDateTime, formatDuration } from '../utils/formatters';

export function History() {
  const toast = useToast();
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');

  useEffect(() => {
    let active = true;
    listJobs({ limit: 200, offset: 0 })
      .then((res) => {
        if (active) setJobs(res.jobs || []);
      })
      .catch((err) => {
        if (active) {
          const msg = extractErrorMessage(err, 'Failed to load publishing history.');
          setError(msg);
          toast.error(msg, 'Publishing History');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [toast]);

  const publishedJobs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return jobs.filter((job) => {
      const isPublished =
        job.submission_status === 'submitted' ||
        job.submission_status === 'cancelled' ||
        job.submission_status === 'failed' ||
        job.checkpoints?.kdp_submitted?.completed ||
        Boolean(job.kdp_result_path);
      if (!isPublished) return false;
      if (!q) return true;
      return (
        (job.original_filename || '').toLowerCase().includes(q) ||
        (job.job_id || '').toLowerCase().includes(q)
      );
    });
  }, [jobs, search]);

  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Publishing History
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              KDP submission outcomes and confirmation records.
            </p>
          </div>
          <div className="relative">
            <Search className="absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search history…"
              className="w-64 rounded-xl border border-slate-200 bg-white py-2 pr-3 pl-9 text-sm text-slate-900 shadow-2xs focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            />
          </div>
        </div>

        {loading ? (
          <div className="space-y-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="saas-card h-20 animate-pulse bg-slate-100/60" />
            ))}
          </div>
        ) : error ? (
          <div className="saas-card p-10 text-center">
            <p className="text-sm font-medium text-rose-600">{error}</p>
          </div>
        ) : publishedJobs.length === 0 ? (
          <div className="saas-card flex flex-col items-center gap-4 p-12 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
              <HistoryIcon className="h-7 w-7" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                No publishing history yet
              </h3>
              <p className="mt-1 text-sm text-slate-500">
                Books appear here once a KDP publishing workflow has run.
              </p>
            </div>
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700"
            >
              Upload a Book
            </Link>
          </div>
        ) : (
          <div className="saas-card overflow-hidden">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/60 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-5 py-3.5">Book</th>
                  <th className="px-5 py-3.5">Submission</th>
                  <th className="px-5 py-3.5">Approval</th>
                  <th className="px-5 py-3.5">Time</th>
                  <th className="px-5 py-3.5">Created</th>
                  <th className="px-5 py-3.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {publishedJobs.map((job) => {
                  const elapsed =
                    job.time_report?.wall_elapsed_seconds ?? job.elapsed_seconds ?? 0;
                  return (
                    <tr key={job.job_id} className="transition-colors hover:bg-slate-50/70">
                      <td className="max-w-0 px-5 py-3.5">
                        <p className="truncate font-medium text-slate-900">
                          {job.original_filename}
                        </p>
                        <p className="font-mono text-[11px] text-slate-400">
                          {job.job_id.slice(0, 12)}…
                        </p>
                      </td>
                      <td className="px-5 py-3.5">
                        <StatusBadge value={job.submission_status} kind="submission" />
                      </td>
                      <td className="px-5 py-3.5">
                        <StatusBadge value={job.amazon_approval_status} kind="approval" />
                      </td>
                      <td className="px-5 py-3.5 text-slate-600">
                        {formatDuration(elapsed)}
                      </td>
                      <td className="px-5 py-3.5 text-slate-600">
                        {formatDateTime(job.created_at)}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <Link
                          to={`/publishing/${job.job_id}`}
                          className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                        >
                          <Rocket className="h-3.5 w-3.5" />
                          View
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
