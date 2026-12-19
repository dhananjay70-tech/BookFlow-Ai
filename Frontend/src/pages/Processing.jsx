import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FileText,
  Layers,
  Loader2,
  Palette,
  Rocket,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { ProgressTracker } from '../components/ProgressTracker';
import { StatusBadge } from '../components/StatusBadge';
import { useJobStatus } from '../hooks/useJobStatus';
import { useToast } from '../hooks/useToast';
import {
  extractErrorMessage,
  extractPdf,
  generateCover,
  generateEpub,
  generateMetadata,
  validateEpub,
} from '../services/api';
import { getSavedPreferences } from '../utils/formatters';

export function Processing() {
  const { jobId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const { job, loading, error, sseConnected, liveElapsedSeconds, refresh } =
    useJobStatus(jobId);
  const [busyAction, setBusyAction] = useState('');

  const prefs = getSavedPreferences();
  const checkpoints = job?.checkpoints || {};

  const runAction = async (key, fn, successMsg, redirectTo) => {
    setBusyAction(key);
    try {
      await fn();
      toast.success(successMsg, 'Pipeline Step');
      await refresh();
      if (redirectTo) {
        navigate(redirectTo);
      }
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Pipeline step failed.'), 'Pipeline Step');
      await refresh();
    } finally {
      setBusyAction('');
    }
  };

  const actions = [
    {
      key: 'extract',
      label: 'Run PDF Extraction',
      desc: 'Extract text, images, OCR pages, and chapter structure.',
      icon: FileText,
      enabled: !checkpoints.extraction?.completed,
      visible: Boolean(job?.checkpoints?.upload?.completed || job),
      run: () =>
        runAction(
          'extract',
          () => extractPdf(jobId, { ocr_mode: prefs.defaultOcrMode, force: false, background: true }),
          'Extraction started. Progress updates live below.',
        ),
    },
    {
      key: 'metadata',
      label: 'Generate AI Metadata',
      desc: 'Create title, description, keywords, and categories with Gemini.',
      icon: Sparkles,
      enabled: Boolean(checkpoints.document_analysis?.completed) && !checkpoints.metadata?.completed,
      run: () =>
        runAction(
          'metadata',
          () => generateMetadata(jobId, { force: false }),
          'Metadata generated. Redirecting to the editor.',
          `/book/${jobId}`,
        ),
    },
    {
      key: 'cover',
      label: 'Generate Book Cover',
      desc: 'Create a 1600×2560 Kindle cover from the selected theme.',
      icon: Palette,
      enabled: Boolean(checkpoints.metadata?.completed) && !checkpoints.cover?.completed,
      run: () =>
        runAction(
          'cover',
          () => generateCover(jobId, { theme: prefs.defaultCoverTheme, force: false }),
          'Cover generated successfully.',
        ),
    },
    {
      key: 'epub',
      label: 'Generate EPUB 3',
      desc: 'Build the Kindle-compatible eBook package.',
      icon: Layers,
      enabled:
        Boolean(checkpoints.metadata?.completed && checkpoints.cover?.completed) &&
        !checkpoints.epub?.completed,
      run: () =>
        runAction(
          'epub',
          () => generateEpub(jobId, { force: false }),
          'EPUB generated. You can now validate and publish.',
        ),
    },
    {
      key: 'validate',
      label: 'Validate EPUB',
      desc: 'Run structural OCF/OPF/XHTML checks before publishing.',
      icon: ShieldCheck,
      enabled: Boolean(checkpoints.epub?.completed) && !checkpoints.validation?.completed,
      run: () =>
        runAction('validate', () => validateEpub(jobId), 'EPUB validation completed.'),
    },
  ];

  const nextAction = actions.find((a) => a.enabled);
  const pipelineDone = Boolean(checkpoints.validation?.completed || checkpoints.kdp_submitted?.completed);

  if (loading && !job) {
    return (
      <DashboardLayout>
        <div className="flex h-64 items-center justify-center">
          <Loader2 className="h-8 w-8 animate-spin text-indigo-600" />
        </div>
      </DashboardLayout>
    );
  }

  if (error && !job) {
    return (
      <DashboardLayout>
        <div className="saas-card mx-auto mt-10 max-w-lg p-8 text-center">
          <AlertCircle className="mx-auto h-10 w-10 text-rose-500" />
          <h2 className="mt-4 text-lg font-semibold text-slate-900">Job Not Found</h2>
          <p className="mt-2 text-sm text-slate-500">{error}</p>
          <Link
            to="/dashboard"
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            Back to Dashboard
          </Link>
        </div>
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-50 to-purple-100 text-indigo-600">
                <BookOpen className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <h1 className="truncate text-xl font-bold text-slate-900">
                  {job?.original_filename || 'Processing Job'}
                </h1>
                <p className="font-mono text-xs text-slate-500">Job ID: {jobId}</p>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <StatusBadge value={job?.status} kind="job" />
            <StatusBadge value={job?.submission_status} kind="submission" />
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                sseConnected
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                  : 'border-slate-200 bg-slate-50 text-slate-500'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  sseConnected ? 'animate-pulse bg-emerald-500' : 'bg-slate-400'
                }`}
              />
              {sseConnected ? 'Live' : 'Polling'}
            </span>
          </div>
        </div>

        {/* Progress tracker — real backend data only */}
        <ProgressTracker job={job} liveElapsedSeconds={liveElapsedSeconds} />

        {/* Next pipeline action */}
        {job && (
          <div className="saas-card p-6">
            <h2 className="text-base font-semibold text-slate-900">Pipeline Actions</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Stages run sequentially. Each action calls the real backend endpoint and updates
              progress live via SSE.
            </p>

            {pipelineDone ? (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-emerald-200 bg-emerald-50/60 px-5 py-4">
                <div className="flex items-center gap-3">
                  <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                  <div>
                    <p className="text-sm font-semibold text-emerald-800">
                      EPUB validated and ready for KDP publishing
                    </p>
                    <p className="text-xs text-emerald-700">
                      Review the cover and metadata, then start the publishing workflow.
                    </p>
                  </div>
                </div>
                <div className="flex gap-3">
                  <Link
                    to={`/preview/${jobId}`}
                    className="rounded-xl border border-emerald-300 bg-white px-4 py-2 text-sm font-semibold text-emerald-700 hover:bg-emerald-50"
                  >
                    Preview EPUB
                  </Link>
                  <Link
                    to={`/publishing/${jobId}`}
                    className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:from-indigo-700 hover:to-purple-700"
                  >
                    <Rocket className="h-4 w-4" />
                    Publish to KDP
                  </Link>
                </div>
              </div>
            ) : (
              <div className="mt-4 space-y-2.5">
                {actions
                  .filter((a) => a.visible !== false)
                  .map((a) => {
                    const isNext = nextAction?.key === a.key;
                    const isDone =
                      (a.key === 'extract' && checkpoints.extraction?.completed) ||
                      (a.key === 'metadata' && checkpoints.metadata?.completed) ||
                      (a.key === 'cover' && checkpoints.cover?.completed) ||
                      (a.key === 'epub' && checkpoints.epub?.completed) ||
                      (a.key === 'validate' && checkpoints.validation?.completed);
                    return (
                      <div
                        key={a.key}
                        className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 transition-colors ${
                          isDone
                            ? 'border-emerald-200 bg-emerald-50/50'
                            : isNext
                              ? 'border-indigo-300 bg-indigo-50/50'
                              : 'border-slate-200 bg-white opacity-70'
                        }`}
                      >
                        <div className="flex items-center gap-3">
                          {isDone ? (
                            <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                          ) : (
                            <a.icon className="h-5 w-5 text-indigo-600" />
                          )}
                          <div>
                            <p className="text-sm font-semibold text-slate-900">
                              {a.label}
                              {isDone && (
                                <span className="ml-2 text-xs font-medium text-emerald-600">
                                  Completed
                                </span>
                              )}
                            </p>
                            <p className="text-xs text-slate-500">{a.desc}</p>
                          </div>
                        </div>
                        {isDone ? (
                          a.key === 'metadata' && (
                            <Link
                              to={`/book/${jobId}`}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                            >
                              Edit <ArrowRight className="h-3 w-3" />
                            </Link>
                          )
                        ) : (
                          <button
                            type="button"
                            disabled={!a.enabled || Boolean(busyAction) || job?.status === 'running'}
                            onClick={a.run}
                            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-colors ${
                              isNext
                                ? 'bg-gradient-to-r from-indigo-600 to-purple-600 text-white shadow-sm hover:from-indigo-700 hover:to-purple-700'
                                : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                            } disabled:cursor-not-allowed disabled:opacity-50`}
                          >
                            {busyAction === a.key ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : null}
                            {a.enabled ? 'Run Now' : 'Locked'}
                          </button>
                        )}
                      </div>
                    );
                  })}
              </div>
            )}

            {job?.status === 'failed' && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3">
                <p className="text-sm text-rose-800">
                  This job failed at stage{' '}
                  <span className="font-semibold capitalize">
                    {String(job.current_stage || '').replace(/_/g, ' ')}
                  </span>
                  . Completed checkpoints are preserved — retry the failed step above.
                </p>
                <button
                  type="button"
                  onClick={refresh}
                  className="rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                >
                  Refresh Status
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
