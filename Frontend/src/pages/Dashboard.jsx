import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock,
  FileCheck2,
  UploadCloud,
} from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { BookCard } from '../components/BookCard';
import { StatusBadge } from '../components/StatusBadge';
import { extractErrorMessage, listJobs } from '../services/api';
import { formatDuration } from '../utils/formatters';
import { useToast } from '../hooks/useToast';

export function Dashboard() {
  const toast = useToast();
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    listJobs({ limit: 50, offset: 0 })
      .then((res) => {
        if (active) setJobs(res.jobs || []);
      })
      .catch((err) => {
        if (active) {
          const msg = extractErrorMessage(err, 'Failed to load jobs.');
          setError(msg);
          toast.error(msg, 'Dashboard');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [toast]);

  const stats = useMemo(() => {
    const total = jobs.length;
    const ready = jobs.filter(
      (j) =>
        (j.checkpoints?.validation?.completed || j.artifacts?.epub_ready) &&
        j.submission_status !== 'submitted',
    ).length;
    const submitted = jobs.filter((j) => j.submission_status === 'submitted').length;
    const durations = jobs
      .map((j) => j.time_report?.wall_elapsed_seconds ?? j.elapsed_seconds ?? 0)
      .filter((d) => d > 0);
    const avg =
      durations.length > 0 ? durations.reduce((a, b) => a + b, 0) / durations.length : 0;
    return { total, ready, submitted, avg };
  }, [jobs]);

  const activeJobs = jobs.filter((j) =>
    ['running', 'paused_for_auth', 'awaiting_confirmation'].includes(j.status),
  );
  const recentJobs = jobs.slice(0, 6);

  const statCards = [
    {
      label: 'Total Books Processed',
      value: stats.total,
      icon: BookOpen,
      accent: 'from-indigo-500 to-indigo-600',
    },
    {
      label: 'Ready for Publishing',
      value: stats.ready,
      icon: FileCheck2,
      accent: 'from-purple-500 to-purple-600',
    },
    {
      label: 'Submitted to KDP',
      value: stats.submitted,
      icon: CheckCircle2,
      accent: 'from-emerald-500 to-emerald-600',
    },
    {
      label: 'Avg Processing Time',
      value: stats.avg > 0 ? formatDuration(stats.avg) : '—',
      icon: Clock,
      accent: 'from-blue-500 to-blue-600',
    },
  ];

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {/* Welcome */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Welcome back to BookFlow AI
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              Convert your PDF manuscripts into published Kindle eBooks.
            </p>
          </div>
          <Link
            to="/upload"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700"
          >
            <UploadCloud className="h-4 w-4" />
            Upload New Book
          </Link>
        </div>

        {/* Stats */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {statCards.map((card) => (
            <div key={card.label} className="saas-card p-5">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs font-medium text-slate-500">{card.label}</p>
                  <p className="mt-2 text-2xl font-bold text-slate-900">{card.value}</p>
                </div>
                <div
                  className={`flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br ${card.accent} text-white shadow-sm`}
                >
                  <card.icon className="h-5 w-5" />
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Active jobs needing attention */}
        {activeJobs.length > 0 && (
          <div className="saas-card border-amber-200/80 bg-amber-50/40 p-5">
            <h2 className="text-sm font-semibold text-slate-900">
              Publishing Activity Requiring Attention
            </h2>
            <ul className="mt-3 space-y-2">
              {activeJobs.map((j) => (
                <li
                  key={j.job_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200/70 bg-white px-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-slate-900">
                      {j.original_filename}
                    </p>
                    <p className="text-xs text-slate-500">
                      {String(j.current_stage || '').replace(/_/g, ' ')} •{' '}
                      {Math.round(j.progress || 0)}%
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <StatusBadge value={j.status} kind="job" />
                    <Link
                      to={`/processing/${j.job_id}`}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                    >
                      Open <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Recent books */}
        <div>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-lg font-semibold text-slate-900">Recent Books</h2>
            <Link
              to="/books"
              className="inline-flex items-center gap-1 text-sm font-semibold text-indigo-600 hover:text-indigo-700"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {loading ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="saas-card h-44 animate-pulse bg-slate-100/60" />
              ))}
            </div>
          ) : error ? (
            <div className="saas-card flex flex-col items-center gap-3 p-10 text-center">
              <p className="text-sm font-medium text-rose-600">{error}</p>
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                Retry
              </button>
            </div>
          ) : recentJobs.length === 0 ? (
            <div className="saas-card flex flex-col items-center gap-4 p-12 text-center">
              <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
                <BookOpen className="h-7 w-7" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-slate-900">No books yet</h3>
                <p className="mt-1 text-sm text-slate-500">
                  Upload your first PDF to start the publishing pipeline.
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
              {recentJobs.map((job) => (
                <BookCard key={job.job_id} job={job} />
              ))}
            </div>
          )}
        </div>
      </div>
    </DashboardLayout>
  );
}
