import { Link, NavLink, useParams } from 'react-router-dom';
import {
  Activity,
  BookCopy,
  BookOpen,
  Edit3,
  Eye,
  History,
  LayoutDashboard,
  Rocket,
  Settings,
  UploadCloud,
  X,
} from 'lucide-react';
import { getLastJobId } from '../utils/formatters';

const PRIMARY_NAV = [
  { label: 'Overview', to: '/dashboard', icon: LayoutDashboard },
  { label: 'My Books', to: '/books', icon: BookCopy },
  { label: 'Upload PDF', to: '/upload', icon: UploadCloud },
  { label: 'Publishing History', to: '/history', icon: History },
  { label: 'Settings', to: '/settings', icon: Settings },
];

export function Sidebar({ mobileOpen, onCloseMobile }) {
  const { jobId: paramJobId } = useParams();
  const activeJobId = paramJobId || getLastJobId();

  const workflowNav = activeJobId
    ? [
        { label: 'Processing', to: `/processing/${activeJobId}`, icon: Activity },
        { label: 'Metadata Editor', to: `/book/${activeJobId}`, icon: Edit3 },
        { label: 'EPUB & Cover Preview', to: `/preview/${activeJobId}`, icon: Eye },
        { label: 'KDP Publishing', to: `/publishing/${activeJobId}`, icon: Rocket },
      ]
    : [];

  const navLinkClass = ({ isActive }) =>
    `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all ${
      isActive
        ? 'bg-gradient-to-r from-indigo-50 to-purple-50 text-indigo-700 shadow-2xs ring-1 ring-indigo-200/70'
        : 'text-slate-600 hover:bg-slate-100/80 hover:text-slate-900'
    }`;

  const content = (
    <div className="flex h-full flex-col justify-between bg-white px-4 py-5">
      <div>
        <div className="flex items-center justify-between px-2 pb-6">
          <Link to="/" onClick={onCloseMobile} className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-purple-600 text-white shadow-sm">
              <BookOpen className="h-5 w-5" />
            </div>
            <div>
              <span className="text-base font-bold tracking-tight text-slate-900">
                BookFlow <span className="text-indigo-600">AI</span>
              </span>
              <p className="text-[11px] font-medium text-slate-400">KDP Automation</p>
            </div>
          </Link>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600 lg:hidden"
              aria-label="Close sidebar"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <nav className="space-y-1">
          {PRIMARY_NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={onCloseMobile}
                className={navLinkClass}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        {workflowNav.length > 0 && (
          <div className="mt-7 border-t border-slate-100 pt-5">
            <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Active Book Pipeline
            </p>
            <p className="mb-2.5 truncate px-3 font-mono text-[11px] text-slate-500">
              Job: {activeJobId.slice(0, 12)}…
            </p>
            <nav className="space-y-1">
              {workflowNav.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={onCloseMobile}
                    className={navLinkClass}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </nav>
          </div>
        )}
      </div>

      <div className="rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50/80 to-purple-50/70 p-3.5">
        <p className="text-xs font-semibold text-slate-900">120-Minute Pipeline Target</p>
        <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
          Human-in-the-loop OTP, rights, and final KDP approval enforced on every submission.
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-200/80 bg-white lg:block">
        <div className="sticky top-0 h-screen overflow-y-auto">{content}</div>
      </aside>

      {/* Mobile slide-over sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/40 backdrop-blur-xs"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 w-72 max-w-[85vw] border-r border-slate-200 bg-white shadow-2xl">
            {content}
          </aside>
        </div>
      )}
    </>
  );
}
