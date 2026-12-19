import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen, Search, UploadCloud } from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { BookCard } from '../components/BookCard';
import { extractErrorMessage, listJobs } from '../services/api';
import { useToast } from '../hooks/useToast';

const FILTERS = [
  { id: 'all', label: 'All Books' },
  { id: 'active', label: 'In Progress' },
  { id: 'ready', label: 'Ready for Publishing' },
  { id: 'submitted', label: 'Submitted' },
  { id: 'failed', label: 'Failed / Cancelled' },
];

function matchesFilter(job, filter) {
  switch (filter) {
    case 'active':
      return ['running', 'paused_for_auth', 'awaiting_confirmation', 'pending'].includes(job.status);
    case 'ready':
      return Boolean(job.checkpoints?.validation?.completed) && job.submission_status !== 'submitted';
    case 'submitted':
      return job.submission_status === 'submitted';
    case 'failed':
      return ['failed', 'cancelled'].includes(job.status) || job.submission_status === 'failed';
    default:
      return true;
  }
}

export function Books() {
  const toast = useToast();
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');

  useEffect(() => {
    let active = true;
    listJobs({ limit: 200, offset: 0 })
      .then((res) => {
        if (active) setJobs(res.jobs || []);
      })
      .catch((err) => {
        if (active) {
          const msg = extractErrorMessage(err, 'Failed to load books.');
          setError(msg);
          toast.error(msg, 'My Books');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [toast]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return jobs.filter((job) => {
      if (!matchesFilter(job, filter)) return false;
      if (!q) return true;
      return (
        (job.original_filename || '').toLowerCase().includes(q) ||
        (job.job_id || '').toLowerCase().includes(q)
      );
    });
  }, [jobs, filter, search]);

  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">My Books</h1>
            <p className="mt-1 text-sm text-slate-500">
              {jobs.length} total job{jobs.length === 1 ? '' : 's'} in your workspace.
            </p>
          </div>
          <Link
            to="/upload"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700"
          >
            <UploadCloud className="h-4 w-4" />
            Upload PDF
          </Link>
        </div>

        {/* Filters + search */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilter(f.id)}
                className={`rounded-full border px-4 py-1.5 text-xs font-semibold transition-colors ${
                  filter === f.id
                    ? 'border-indigo-300 bg-indigo-50 text-indigo-700'
                    : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
          <div className="relative">
            <Search className="absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by filename or job ID…"
              className="w-64 rounded-xl border border-slate-200 bg-white py-2 pr-3 pl-9 text-sm text-slate-900 shadow-2xs focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            />
          </div>
        </div>

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="saas-card h-44 animate-pulse bg-slate-100/60" />
            ))}
          </div>
        ) : error ? (
          <div className="saas-card p-10 text-center">
            <p className="text-sm font-medium text-rose-600">{error}</p>
          </div>
        ) : filtered.length === 0 ? (
          <div className="saas-card flex flex-col items-center gap-4 p-12 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
              <BookOpen className="h-7 w-7" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                {search || filter !== 'all' ? 'No matching books' : 'No books yet'}
              </h3>
              <p className="mt-1 text-sm text-slate-500">
                {search || filter !== 'all'
                  ? 'Try adjusting your filters or search query.'
                  : 'Upload a PDF to start your first publishing pipeline.'}
              </p>
            </div>
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700"
            >
              <UploadCloud className="h-4 w-4" />
              Upload PDF
            </Link>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {filtered.map((job) => (
              <BookCard key={job.job_id} job={job} />
            ))}
          </div>
        )}

        {filtered.length > 0 && (
          <p className="text-center text-xs text-slate-400">
            Showing {filtered.length} of {jobs.length} jobs
            {filter !== 'all' &&
              ` • Filter: ${FILTERS.find((f) => f.id === filter)?.label}`}
          </p>
        )}
      </div>
    </DashboardLayout>
  );
}
