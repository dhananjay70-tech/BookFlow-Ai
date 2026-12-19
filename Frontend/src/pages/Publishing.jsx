import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  FileCheck2,
  Image as ImageIcon,
  Loader2,
  Lock,
  Rocket,
  ShieldCheck,
  Store,
} from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { StatusBadge } from '../components/StatusBadge';
import { useJobStatus } from '../hooks/useJobStatus';
import { useToast } from '../hooks/useToast';
import {
  checkHealth,
  confirmKdpSubmit,
  extractErrorMessage,
  getKdpStatus,
  getMetadata,
  resumeKdpAuth,
  startKdpPublish,
} from '../services/api';
import {
  APPROVAL_STATUS_META,
  SUBMISSION_STATUS_META,
  formatDateTime,
  formatDuration,
} from '../utils/formatters';

export function Publishing() {
  const { jobId } = useParams();
  const toast = useToast();
  const { job, loading: jobLoading, error: jobError, refresh, liveElapsedSeconds, lastEvent } =
    useJobStatus(jobId);

  const [kdpStatus, setKdpStatus] = useState(null);
  const [metadata, setMetadata] = useState(null);
  const [health, setHealth] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [declineOpen, setDeclineOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);

  // Publishing options
  const [royaltyPlan, setRoyaltyPlan] = useState('70%');
  const [listPrice, setListPrice] = useState('9.99');
  const [territories, setTerritories] = useState('worldwide');
  const [rightsConfirmed, setRightsConfirmed] = useState(false);
  const [aiDisclosureConfirmed, setAiDisclosureConfirmed] = useState(false);
  const [adultContent, setAdultContent] = useState(null);

  useEffect(() => {
    let active = true;
    getKdpStatus(jobId)
      .then((res) => {
        if (active) setKdpStatus(res);
      })
      .catch(() => {});
    getMetadata(jobId)
      .then((res) => {
        if (active) setMetadata(res);
      })
      .catch(() => {});
    checkHealth()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch((error) => {
        if (active) {
          toast.error(
            extractErrorMessage(error, 'Backend health check failed.'),
            'Backend status unavailable',
          );
        }
      });
    return () => {
      active = false;
    };
  }, [jobId, toast]);

  // Refresh persisted KDP attempt result whenever job/submission state changes,
  // so a stale failure is replaced by the latest attempt's real outcome.
  useEffect(() => {
    if (!job) return undefined;
    let active = true;
    getKdpStatus(jobId)
      .then((res) => {
        if (active) setKdpStatus(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [jobId, job?.status, job?.submission_status]);

  // Keep KDP status in sync with live job updates
  useEffect(() => {
    if (!job) return;
    setKdpStatus((prev) =>
      prev
        ? {
            ...prev,
            status: job.status,
            current_stage: job.current_stage,
            submission_status: job.submission_status,
            amazon_approval_status: job.amazon_approval_status,
            requires_user_action:
              job.status === 'paused_for_auth' || job.status === 'awaiting_confirmation',
          }
        : prev,
    );
  }, [job]);

  const submissionStatus = job?.submission_status || kdpStatus?.submission_status || 'not_started';
  const approvalStatus = job?.amazon_approval_status || kdpStatus?.amazon_approval_status || 'not_submitted';
  const submissionMeta = SUBMISSION_STATUS_META[submissionStatus] || SUBMISSION_STATUS_META.not_started;
  const approvalMeta = APPROVAL_STATUS_META[approvalStatus] || APPROVAL_STATUS_META.not_submitted;

  const validationPassed = Boolean(job?.checkpoints?.validation?.completed);
  const hasEpub = Boolean(job?.artifacts?.epub_ready);
  const hasCover = Boolean(job?.artifacts?.cover_ready);
  const hasMetadata = Boolean(job?.artifacts?.metadata_ready);
  const playwrightAvailable = health?.dependencies?.playwright_available;
  const kdpActive =
    job?.status === 'running' ||
    job?.status === 'paused_for_auth' ||
    job?.status === 'awaiting_confirmation' ||
    ['draft_created', 'manuscript_uploaded', 'cover_uploaded', 'ready_for_approval', 'awaiting_final_confirmation'].includes(
      submissionStatus,
    );

  const handleStartPublish = async () => {
    setConfirmOpen(false);
    setBusy(true);
    try {
      const price = parseFloat(listPrice);
      await startKdpPublish(jobId, {
        confirm_start: true,
        dry_run: false,
        marketplace: 'Amazon.com',
        territories,
        royalty_plan: royaltyPlan,
        list_price_usd: Number.isFinite(price) ? price : 9.99,
        rights_confirmed: rightsConfirmed,
        ai_disclosure_confirmed: aiDisclosureConfirmed,
        is_adult_content: adultContent,
      });
      toast.success(
        'KDP automation started. Complete any sign-in prompts in the browser window.',
        'Publishing Started',
      );
      await refresh();
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Failed to start KDP publishing.'), 'Publishing');
    } finally {
      setBusy(false);
    }
  };

  const handleResumeAuth = async () => {
    setBusy(true);
    try {
      await resumeKdpAuth(jobId);
      toast.success('Resume signal sent — automation is continuing.', 'KDP Sign-In');
      await refresh();
    } catch (err) {
      toast.error(extractErrorMessage(err, 'No active session waiting for auth.'), 'KDP Sign-In');
    } finally {
      setBusy(false);
    }
  };

  const handleApproveSubmit = async () => {
    setSubmitOpen(false);
    setBusy(true);
    try {
      await confirmKdpSubmit(jobId, { confirm_final_submit: true });
      toast.success(
        'Final submission approved — submitting to Amazon KDP.',
        'Final Confirmation',
      );
      await refresh();
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Confirmation failed.'), 'Final Confirmation');
    } finally {
      setBusy(false);
    }
  };

  const handleDeclineSubmit = async () => {
    setDeclineOpen(false);
    setBusy(true);
    try {
      await confirmKdpSubmit(jobId, { confirm_final_submit: false });
      toast.success(
        'Submission declined — book remains an unpublished KDP draft.',
        'Final Confirmation',
      );
      await refresh();
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Confirmation failed.'), 'Final Confirmation');
    } finally {
      setBusy(false);
    }
  };

  if (jobLoading && !job) {
    return (
      <DashboardLayout>
        <div className="flex h-64 items-center justify-center">
          <Loader2 className="h-8 w-8 animate-spin text-indigo-600" />
        </div>
      </DashboardLayout>
    );
  }

  if (jobError && !job) {
    return (
      <DashboardLayout>
        <div className="saas-card mx-auto mt-10 max-w-lg p-8 text-center">
          <AlertCircle className="mx-auto h-10 w-10 text-rose-500" />
          <p className="mt-4 text-sm text-slate-600">{jobError}</p>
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

  const readinessItems = [
    { label: 'Metadata generated', ok: hasMetadata },
    { label: 'EPUB generated', ok: hasEpub },
    { label: 'Cover ready', ok: hasCover },
    { label: 'EPUB validation passed', ok: validationPassed },
    { label: 'Playwright KDP available', ok: playwrightAvailable === true },
  ];

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              to={`/preview/${jobId}`}
              className="rounded-xl p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
              aria-label="Back to preview"
            >
              <ArrowLeft className="h-5 w-5" />
            </Link>
            <div>
              <div className="flex items-center gap-2.5">
                <Rocket className="h-5 w-5 text-indigo-600" />
                <h1 className="text-xl font-bold text-slate-900">Amazon KDP Publishing</h1>
                <StatusBadge value={job?.status} kind="job" />
              </div>
              <p className="mt-0.5 truncate text-sm text-slate-500">
                {job?.original_filename} • {formatDuration(liveElapsedSeconds)} elapsed
              </p>
            </div>
          </div>
          <StatusBadge value={submissionStatus} kind="submission" />
        </div>

        {/* KDP connection status */}
        <div className="saas-card flex flex-wrap items-center justify-between gap-4 p-5">
          <div className="flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-amber-400 to-orange-500 text-white shadow-sm">
              <Store className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-900">Amazon KDP Connection</p>
              <p className="text-xs text-slate-500">
                {playwrightAvailable === true
                  ? 'Playwright automation available — a real browser session will open for sign-in.'
                  : playwrightAvailable === false
                    ? 'Playwright is not installed on the backend.'
                    : 'Checking backend capabilities…'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600">
              Approval:{' '}
              <span className="font-semibold text-slate-800">{approvalMeta.label}</span>
            </span>
          </div>
        </div>

        {/* Failure / actionable error banner */}
        {(job?.status === 'failed' || submissionStatus === 'failed') && (
          <div className="saas-card border-rose-300 bg-rose-50/70 p-5">
            <div className="flex items-start gap-3.5">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-rose-900">
                  KDP Submission Failed
                </h2>
                <p className="mt-1 text-sm leading-relaxed break-words text-rose-800">
                  {kdpStatus?.message || job?.error_message ||
                    'The publishing workflow stopped with an error. Resolve the issue below and retry — all completed stages are preserved.'}
                </p>
                <p className="mt-2 text-xs text-rose-700">
                  Completed checkpoints (extraction, metadata, EPUB, validation) are kept —
                  retrying resumes directly at the KDP step.
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Auth / OTP waiting state */}
        {job?.status === 'paused_for_auth' && (
          <div className="saas-card border-amber-300 bg-amber-50/70 p-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-start gap-3.5">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-600">
                  <Lock className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    {lastEvent?.payload?.auth_state === 'captcha'
                      ? 'CAPTCHA Verification Required'
                      : lastEvent?.payload?.auth_state === 'otp'
                        ? 'OTP / Two-Step Verification Required'
                        : lastEvent?.payload?.auth_state === 'page'
                          ? 'KDP Page Verification Required'
                          : 'Amazon Sign-In Required'}
                  </h2>
                  <p className="mt-1 max-w-xl text-sm leading-relaxed text-slate-600">
                    {lastEvent?.payload?.action_prompt ||
                      'A browser window is open on the backend machine. Sign in to your Amazon KDP account and complete any OTP, CAPTCHA, or two-factor verification there.'}{' '}
                    <strong>BookFlow never asks for your Amazon password.</strong>
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={handleResumeAuth}
                disabled={busy}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-amber-500 to-orange-500 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-amber-600 hover:to-orange-600 disabled:opacity-60"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                I&apos;ve Completed Sign-In — Resume
              </button>
            </div>
          </div>
        )}

        {/* Final confirmation gate */}
        {(job?.status === 'awaiting_confirmation' ||
          job?.current_stage === 'awaiting_final_approval') && (
          <div className="saas-card border-purple-300 bg-purple-50/60 p-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-start gap-3.5">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-purple-100 text-purple-600">
                  <AlertTriangle className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    Final Submission Approval Required
                  </h2>
                  <p className="mt-1 max-w-xl text-sm leading-relaxed text-slate-600">
                    The KDP draft is fully configured. Review everything carefully — clicking
                    submit publishes your book for Amazon review. You can also keep it as an
                    unpublished draft.
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() => setDeclineOpen(true)}
                  disabled={busy}
                  className="rounded-xl border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  Keep as Draft
                </button>
                <button
                  type="button"
                  onClick={() => setSubmitOpen(true)}
                  disabled={busy}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:from-indigo-700 hover:to-purple-700 disabled:opacity-60"
                >
                  <Rocket className="h-4 w-4" />
                  Approve &amp; Submit to KDP
                </button>
              </div>
            </div>
          </div>
        )}

        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left: book details + readiness */}
          <div className="space-y-6 lg:col-span-7">
            <div className="saas-card p-6">
              <h2 className="text-base font-semibold text-slate-900">Book Details</h2>
              <div className="mt-4 space-y-3 text-sm">
                <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-3">
                  <span className="text-slate-500">Title</span>
                  <span className="text-right font-medium text-slate-900">
                    {metadata?.title || job?.original_filename || '—'}
                  </span>
                </div>
                {metadata?.subtitle && (
                  <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-3">
                    <span className="text-slate-500">Subtitle</span>
                    <span className="text-right font-medium text-slate-900">{metadata.subtitle}</span>
                  </div>
                )}
                <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-3">
                  <span className="text-slate-500">Author</span>
                  <span className="text-right font-medium text-slate-900">
                    {metadata?.author || 'Not specified'}
                  </span>
                </div>
                <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-3">
                  <span className="text-slate-500">Language</span>
                  <span className="text-right font-medium text-slate-900 uppercase">
                    {metadata?.language || 'en'}
                  </span>
                </div>
                <div className="flex items-start justify-between gap-4">
                  <span className="text-slate-500">Description</span>
                  <span className="max-w-xs text-right text-xs leading-relaxed text-slate-600">
                    {metadata?.description
                      ? `${metadata.description.slice(0, 160)}${metadata.description.length > 160 ? '…' : ''}`
                      : '—'}
                  </span>
                </div>
              </div>
              <Link
                to={`/book/${jobId}`}
                className="mt-4 inline-flex text-xs font-semibold text-indigo-600 hover:text-indigo-700"
              >
                Edit metadata →
              </Link>
            </div>

            {/* Readiness checklist */}
            <div className="saas-card p-6">
              <h2 className="text-base font-semibold text-slate-900">Publishing Readiness</h2>
              <ul className="mt-4 space-y-2.5">
                {readinessItems.map((item) => (
                  <li key={item.label} className="flex items-center gap-3 text-sm">
                    {item.ok ? (
                      <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
                    ) : (
                      <AlertCircle className="h-5 w-5 shrink-0 text-slate-300" />
                    )}
                    <span className={item.ok ? 'text-slate-800' : 'text-slate-400'}>
                      {item.label}
                    </span>
                  </li>
                ))}
              </ul>
              {!validationPassed && (
                <Link
                  to={`/preview/${jobId}`}
                  className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  Complete EPUB generation &amp; validation in Preview →
                </Link>
              )}
            </div>
          </div>

          {/* Right: submission status + start form */}
          <div className="space-y-6 lg:col-span-5">
            {/* Submission progress */}
            <div className="saas-card p-6">
              <h2 className="text-base font-semibold text-slate-900">Submission Status</h2>
              <div className="mt-3 rounded-xl border border-indigo-100 bg-indigo-50/50 px-4 py-3">
                <p className="text-sm font-semibold text-indigo-900">{submissionMeta.label}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-indigo-700/80">
                  {submissionMeta.description}
                </p>
              </div>
              <div className="mt-4 space-y-2.5">
                {[
                  { key: 'draft_created', label: 'KDP Draft Created', icon: FileCheck2 },
                  { key: 'manuscript_uploaded', label: 'Manuscript (EPUB) Uploaded', icon: BookOpen },
                  { key: 'cover_uploaded', label: 'Cover Image Uploaded', icon: ImageIcon },
                  { key: 'awaiting_final_confirmation', label: 'Awaiting Final Confirmation', icon: ShieldCheck },
                  { key: 'submitted', label: 'Submitted to Amazon', icon: Rocket },
                ].map((step) => {
                  const order = [
                    'not_started',
                    'draft_created',
                    'manuscript_uploaded',
                    'cover_uploaded',
                    'ready_for_approval',
                    'awaiting_final_confirmation',
                    'submitted',
                  ];
                  const currentIdx = order.indexOf(submissionStatus);
                  const stepIdx = order.indexOf(step.key);
                  const done = currentIdx > stepIdx || submissionStatus === 'submitted';
                  const active = currentIdx === stepIdx;
                  return (
                    <div
                      key={step.key}
                      className={`flex items-center gap-3 rounded-xl border px-3.5 py-2.5 text-sm ${
                        done
                          ? 'border-emerald-200 bg-emerald-50/50 text-emerald-800'
                          : active
                            ? 'border-purple-300 bg-purple-50 text-purple-800'
                            : 'border-slate-100 bg-slate-50/60 text-slate-400'
                      }`}
                    >
                      {done ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0" />
                      ) : (
                        <step.icon className="h-4 w-4 shrink-0" />
                      )}
                      <span className={done || active ? 'font-medium' : ''}>{step.label}</span>
                      {active && (
                        <span className="ml-auto text-[10px] font-semibold uppercase tracking-wide">
                          Current
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
              {kdpStatus?.attempt_started_at && (
                <p className="mt-3 text-xs text-slate-500">
                  Latest attempt{kdpStatus.attempt_id ? ` #${kdpStatus.attempt_id}` : ''} —
                  started {formatDateTime(kdpStatus.attempt_started_at)}
                  {kdpStatus.attempt_finished_at &&
                    ` • finished ${formatDateTime(kdpStatus.attempt_finished_at)}`}
                </p>
              )}
              {kdpStatus?.confirmation_reference && (
                <p className="mt-3 text-xs text-slate-500">
                  Confirmation ref:{' '}
                  <code className="font-mono text-slate-700">
                    {kdpStatus.confirmation_reference}
                  </code>
                </p>
              )}
              {kdpStatus?.kdp_title_id && (
                <p className="mt-1 text-xs text-slate-500">
                  KDP Title ID:{' '}
                  <code className="font-mono text-slate-700">{kdpStatus.kdp_title_id}</code>
                </p>
              )}
            </div>

            {/* Start publishing form */}
            {!kdpActive && submissionStatus === 'not_started' && (
              <div className="saas-card p-6">
                <h2 className="text-base font-semibold text-slate-900">Start KDP Publishing</h2>
                <p className="mt-1 text-xs leading-relaxed text-slate-500">
                  Configure pricing and confirm rights before launching the browser
                  automation. A final confirmation gate always pauses before submit.
                </p>

                <div className="mt-4 space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        Royalty Plan
                      </label>
                      <select
                        value={royaltyPlan}
                        onChange={(e) => setRoyaltyPlan(e.target.value)}
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                      >
                        <option value="70%">70% (KDP Select eligible)</option>
                        <option value="35%">35%</option>
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        List Price (USD)
                      </label>
                      <input
                        type="number"
                        min="0.99"
                        max="200"
                        step="0.01"
                        value={listPrice}
                        onChange={(e) => setListPrice(e.target.value)}
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">
                      Territories
                    </label>
                    <select
                      value={territories}
                      onChange={(e) => setTerritories(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                    >
                      <option value="worldwide">Worldwide</option>
                      <option value="individual">Individual territories</option>
                    </select>
                  </div>

                  <div className="space-y-2.5 rounded-xl border border-slate-100 bg-slate-50/60 p-4">
                    <fieldset>
                      <legend className="mb-2 text-xs font-semibold text-slate-700">
                        Does the cover or interior contain sexually explicit images, or does the title
                        contain sexually explicit language?
                      </legend>
                      <p className="mb-2 text-xs text-slate-500">
                        KDP also uses this same answer for its Adult-only category gate.
                      </p>
                      <div className="flex gap-5">
                        <label className="flex items-center gap-2 text-xs text-slate-700">
                          <input
                            type="radio"
                            name="adultContent"
                            checked={adultContent === false}
                            onChange={() => setAdultContent(false)}
                            className="h-4 w-4 border-slate-300 text-indigo-600 focus:ring-indigo-500"
                          />
                          No
                        </label>
                        <label className="flex items-center gap-2 text-xs text-slate-700">
                          <input
                            type="radio"
                            name="adultContent"
                            checked={adultContent === true}
                            onChange={() => setAdultContent(true)}
                            className="h-4 w-4 border-slate-300 text-indigo-600 focus:ring-indigo-500"
                          />
                          Yes
                        </label>
                      </div>
                    </fieldset>
                    <label className="flex items-start gap-2.5 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={rightsConfirmed}
                        onChange={(e) => setRightsConfirmed(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>
                        I confirm I hold the necessary publishing rights for this book.
                      </span>
                    </label>
                    <label className="flex items-start gap-2.5 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={aiDisclosureConfirmed}
                        onChange={(e) => setAiDisclosureConfirmed(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>
                        I confirm the AI-content disclosure answers are accurate
                        {metadata?.ai_disclosure?.ai_generated_text
                          ? ' (AI-generated text declared)'
                          : ''}
                        .
                      </span>
                    </label>
                  </div>

                  <button
                    type="button"
                    disabled={
                      busy ||
                      adultContent === null ||
                      !rightsConfirmed ||
                      !aiDisclosureConfirmed ||
                      !validationPassed ||
                      playwrightAvailable !== true
                    }
                    onClick={() => setConfirmOpen(true)}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {busy ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Rocket className="h-4 w-4" />
                    )}
                    Start KDP Publishing Workflow
                  </button>
                  {(!validationPassed || playwrightAvailable !== true) && (
                    <p className="text-center text-[11px] text-amber-600">
                      {!validationPassed
                        ? 'EPUB validation must pass before publishing.'
                        : 'Playwright must be available on the backend.'}
                    </p>
                  )}
                </div>
              </div>
            )}

            {kdpActive && !['awaiting_confirmation'].includes(job?.status) && (
              <div className="saas-card p-6">
                <div className="flex items-center gap-3">
                  <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">
                      Publishing Workflow Active
                    </h2>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {lastEvent?.payload?.action_prompt ||
                        (job?.status === 'paused_for_auth'
                          ? 'Waiting for Amazon sign-in / OTP in the browser.'
                          : job?.status === 'awaiting_confirmation'
                            ? 'Waiting for your final submission approval.'
                            : `Stage: ${String(job?.current_stage || '').replace(/_/g, ' ')}`)}
                    </p>
                  </div>
                </div>
                <div className="mt-4 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-indigo-600 to-purple-600 transition-all"
                    style={{ width: `${Math.min(100, Math.max(0, job?.progress || 0))}%` }}
                  />
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Confirm start dialog */}
      <ConfirmDialog
        open={confirmOpen}
        title="Start Amazon KDP Publishing?"
        description={`This opens a Playwright browser session to create a KDP eBook draft for "${metadata?.title || job?.original_filename || 'this book'}" (${royaltyPlan} royalty, $${listPrice} list price, ${territories}). You will be asked to sign in and approve the final submission yourself.`}
        confirmLabel="Start Publishing"
        loading={busy}
        onConfirm={handleStartPublish}
        onCancel={() => setConfirmOpen(false)}
      />

      {/* Final submit approval dialog */}
      <ConfirmDialog
        open={declineOpen}
        title="Keep as Unpublished Draft?"
        description="Declining keeps the book as a draft on your Amazon KDP account. You can publish it manually later from KDP. No submission will occur."
        confirmLabel="Keep as Draft"
        variant="danger"
        loading={busy}
        onConfirm={handleDeclineSubmit}
        onCancel={() => setDeclineOpen(false)}
      />

      {/* Final submit approval dialog */}
      <ConfirmDialog
        open={submitOpen}
        title="Submit This Book to Amazon KDP?"
        description={`This is the final irreversible step. Amazon will review "${metadata?.title || job?.original_filename || 'this book'}" (${royaltyPlan} royalty, $${listPrice} list price, ${territories}). Submission cannot be undone once Amazon accepts it.`}
        confirmLabel="Yes, Submit to KDP"
        loading={busy}
        onConfirm={handleApproveSubmit}
        onCancel={() => setSubmitOpen(false)}
      />
    </DashboardLayout>
  );
}
