import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  Bell,
  BookOpen,
  CheckCircle2,
  Menu,
  Sparkles,
  User,
} from 'lucide-react';
import { checkHealth, extractErrorMessage, listJobs } from '../services/api';
import { formatDateTime } from '../utils/formatters';

export function Navbar({ variant = 'dashboard', onOpenMobileMenu }) {
  const [health, setHealth] = useState(null);
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [recentJobs, setRecentJobs] = useState([]);
  const notifRef = useRef(null);
  const profileRef = useRef(null);

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch((error) => {
        if (active) {
          setHealth({
            status: 'offline',
            database_ok: false,
            error: extractErrorMessage(error, 'Backend health check failed.'),
          });
        }
      });

    if (variant === 'dashboard') {
      listJobs({ limit: 5, offset: 0 })
        .then((res) => {
          if (active) setRecentJobs(res.jobs || []);
        })
        .catch(() => {});
    }

    return () => {
      active = false;
    };
  }, [variant]);

  useEffect(() => {
    const handleClickOutside = (evt) => {
      if (notifRef.current && !notifRef.current.contains(evt.target)) {
        setNotifOpen(false);
      }
      if (profileRef.current && !profileRef.current.contains(evt.target)) {
        setProfileOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  if (variant === 'landing') {
    return (
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-purple-600 text-white shadow-sm">
              <BookOpen className="h-5 w-5" />
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-slate-900">
                BookFlow <span className="text-indigo-600">AI</span>
              </span>
            </div>
          </Link>

          <nav className="hidden items-center gap-7 text-sm font-medium text-slate-600 md:flex">
            <a href="#how-it-works" className="transition-colors hover:text-indigo-600">
              How It Works
            </a>
            <a href="#features" className="transition-colors hover:text-indigo-600">
              Features
            </a>
            <a href="#workflow" className="transition-colors hover:text-indigo-600">
              Workflow
            </a>
            <a href="#benefits" className="transition-colors hover:text-indigo-600">
              Benefits
            </a>
          </nav>

          <div className="flex items-center gap-3">
            <Link
              to="/dashboard"
              className="rounded-xl px-3.5 py-2 text-sm font-semibold text-slate-700 transition-colors hover:bg-slate-100 hover:text-slate-900"
            >
              Dashboard
            </Link>
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700 hover:shadow"
            >
              <Sparkles className="h-4 w-4" />
              Upload PDF
            </Link>
          </div>
        </div>
      </header>
    );
  }

  const backendStatusLabel =
    health?.status === 'degraded'
      ? 'Degraded'
      : health?.status === 'offline'
        ? 'Offline'
        : 'Connected';

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/95 backdrop-blur-md">
      <div className="flex h-16 items-center justify-between px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="rounded-xl p-2 text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 lg:hidden"
            aria-label="Open navigation sidebar"
          >
            <Menu className="h-5 w-5" />
          </button>

          <Link to="/dashboard" className="flex items-center gap-2.5 lg:hidden">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-purple-600 text-white">
              <BookOpen className="h-4 w-4" />
            </div>
            <span className="font-bold text-slate-900">
              BookFlow <span className="text-indigo-600">AI</span>
            </span>
          </Link>

          <div
            className="hidden items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600 sm:inline-flex"
            title={
              health?.error ||
              (health?.status === 'degraded'
                ? 'The API responded, but the database is unavailable.'
                : undefined)
            }
          >
            <Activity
              className={`h-3.5 w-3.5 ${health?.status === 'ok' ? 'text-emerald-600' : 'text-amber-500'}`}
            />
            <span>
              API: {health === null ? 'Checking...' : backendStatusLabel}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          {/* Notifications Dropdown */}
          <div className="relative" ref={notifRef}>
            <button
              type="button"
              onClick={() => setNotifOpen((prev) => !prev)}
              className="relative rounded-xl border border-slate-200 bg-white p-2 text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
              {recentJobs.some((j) => ['paused_for_auth', 'awaiting_confirmation', 'failed'].includes(j.status)) && (
                <span className="absolute top-1.5 right-1.5 h-2 w-2 rounded-full bg-purple-600" />
              )}
            </button>

            {notifOpen && (
              <div className="absolute right-0 mt-2 w-80 rounded-2xl border border-slate-200 bg-white p-3 shadow-xl">
                <div className="mb-2 flex items-center justify-between px-1">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Recent Workflow Activity
                  </span>
                  <Link
                    to="/history"
                    onClick={() => setNotifOpen(false)}
                    className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
                  >
                    View all
                  </Link>
                </div>
                {recentJobs.length === 0 ? (
                  <p className="rounded-xl bg-slate-50 p-3 text-xs text-slate-500">
                    No jobs recorded yet. Upload a PDF to begin.
                  </p>
                ) : (
                  <ul className="space-y-1.5">
                    {recentJobs.map((j) => (
                      <li key={j.job_id}>
                        <Link
                          to={`/processing/${j.job_id}`}
                          onClick={() => setNotifOpen(false)}
                          className="flex items-start justify-between gap-2 rounded-xl p-2 text-left transition-colors hover:bg-slate-50"
                        >
                          <div className="min-w-0">
                            <p className="truncate text-xs font-semibold text-slate-900">
                              {j.original_filename}
                            </p>
                            <p className="mt-0.5 text-[11px] text-slate-500">
                              Stage: {String(j.current_stage).replace(/_/g, ' ')} • {Math.round(j.progress || 0)}%
                            </p>
                          </div>
                          <span className="shrink-0 text-[10px] text-slate-400">
                            {formatDateTime(j.created_at)}
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          {/* User Profile Popover */}
          <div className="relative" ref={profileRef}>
            <button
              type="button"
              onClick={() => setProfileOpen((prev) => !prev)}
              className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white py-1.5 pr-3 pl-1.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-purple-600 text-white">
                <User className="h-4 w-4" />
              </div>
              <span className="hidden sm:inline">Publisher Workspace</span>
            </button>

            {profileOpen && (
              <div className="absolute right-0 mt-2 w-64 rounded-2xl border border-slate-200 bg-white p-3 shadow-xl">
                <div className="border-b border-slate-100 pb-2.5">
                  <p className="text-sm font-semibold text-slate-900">BookFlow Studio</p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Local Playwright KDP Session
                  </p>
                </div>
                <div className="mt-2 space-y-1 text-xs text-slate-600">
                  <div className="flex items-center justify-between rounded-lg px-2 py-1.5">
                    <span>Gemini Metadata</span>
                    <span className="inline-flex items-center gap-1 font-medium text-slate-900">
                      <CheckCircle2
                        className={`h-3.5 w-3.5 ${
                          health?.dependencies?.gemini_configured
                            ? 'text-emerald-600'
                            : 'text-amber-500'
                        }`}
                      />
                      {health?.dependencies?.gemini_configured ? 'Ready' : 'Key Unset'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between rounded-lg px-2 py-1.5">
                    <span>Playwright KDP</span>
                    <span className="font-medium text-slate-900">
                      {health?.dependencies?.playwright_available ? 'Installed' : 'Unavailable'}
                    </span>
                  </div>
                </div>
                <div className="mt-2 border-t border-slate-100 pt-2">
                  <Link
                    to="/settings"
                    onClick={() => setProfileOpen(false)}
                    className="block rounded-lg px-2 py-1.5 text-xs font-semibold text-indigo-600 transition-colors hover:bg-indigo-50"
                  >
                    Open Workspace Settings
                  </Link>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
