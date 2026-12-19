import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Loader2,
  Rocket,
} from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { BookPreview } from '../components/BookPreview';
import { StatusBadge } from '../components/StatusBadge';
import { useJobStatus } from '../hooks/useJobStatus';
import { useToast } from '../hooks/useToast';
import {
  downloadEpub,
  extractErrorMessage,
  extractPdf,
  generateCover,
  generateEpub,
  getMetadata,
  uploadCustomCover,
  validateEpub,
} from '../services/api';

export function Preview() {
  const { jobId } = useParams();
  const toast = useToast();
  const { job, loading: jobLoading, error: jobError, refresh } = useJobStatus(jobId);

  const [metadata, setMetadata] = useState(null);
  const [extraction, setExtraction] = useState(null);
  const [validation, setValidation] = useState(null);
  const [coverCacheBust, setCoverCacheBust] = useState(null);
  const [busyAction, setBusyAction] = useState('');
  const autoValidatedRef = useRef(false);

  // Load metadata once
  useEffect(() => {
    let active = true;
    getMetadata(jobId)
      .then((data) => {
        if (active) setMetadata(data);
      })
      .catch(() => {
        // Metadata may not exist yet — page still renders with job info.
      });
    return () => {
      active = false;
    };
  }, [jobId]);

  // Load chapter/TOC data — POST /extract resumes from checkpoint server-side.
  useEffect(() => {
    if (!job?.artifacts?.extraction_ready) return undefined;
    let active = true;
    extractPdf(jobId, { ocr_mode: 'auto', force: false, background: false })
      .then((data) => {
        if (active) setExtraction(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [jobId, job?.artifacts?.extraction_ready]);

  // Auto-validate once when an EPUB exists and no validation checkpoint yet.
  useEffect(() => {
    if (
      autoValidatedRef.current ||
      !job?.artifacts?.epub_ready ||
      job?.checkpoints?.validation?.completed
    ) {
      return;
    }
    autoValidatedRef.current = true;
    validateEpub(jobId)
      .then(setValidation)
      .catch(() => {});
  }, [jobId, job?.artifacts?.epub_ready, job?.checkpoints?.validation?.completed]);

  const runBusy = useCallback(
    async (key, fn, successMsg) => {
      setBusyAction(key);
      try {
        const result = await fn();
        if (result) setValidation((prev) => (key === 'validate' ? result : prev));
        toast.success(successMsg, 'EPUB Studio');
        await refresh();
        return result;
      } catch (err) {
        toast.error(extractErrorMessage(err, 'Action failed.'), 'EPUB Studio');
        return null;
      } finally {
        setBusyAction('');
      }
    },
    [refresh, toast],
  );

  const handleRegenerateCover = (theme) =>
    runBusy(
      'cover',
      () => generateCover(jobId, { theme, force: true }),
      `Cover regenerated with theme "${theme}".`,
    ).then((res) => {
      if (res) setCoverCacheBust(Date.now());
    });

  const handleUploadCover = (file) =>
    runBusy(
      'cover-upload',
      () => uploadCustomCover(jobId, file),
      'Custom cover uploaded successfully.',
    ).then((res) => {
      if (res) setCoverCacheBust(Date.now());
    });

  const handleGenerateEpub = () =>
    runBusy('epub', () => generateEpub(jobId, { force: false }), 'EPUB 3 generated.');

  const handleValidateEpub = () =>
    runBusy('validate', () => validateEpub(jobId), 'EPUB validation finished.');

  const handleDownloadEpub = () =>
    runBusy(
      'download',
      async () => {
        const stem = (metadata?.title || job?.original_filename || 'book')
          .replace(/[^\w\- ]+/g, '')
          .trim()
          .replace(/\s+/g, '-');
        await downloadEpub(jobId, `${stem || 'book'}.epub`);
        return true;
      },
      'EPUB download started.',
    );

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

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              to={`/book/${jobId}`}
              className="rounded-xl p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
              aria-label="Back to metadata editor"
            >
              <ArrowLeft className="h-5 w-5" />
            </Link>
            <div>
              <div className="flex items-center gap-2.5">
                <BookOpen className="h-5 w-5 text-indigo-600" />
                <h1 className="text-xl font-bold text-slate-900">EPUB Preview &amp; Studio</h1>
                <StatusBadge value={job?.status} kind="job" />
              </div>
              <p className="mt-0.5 truncate text-sm text-slate-500">
                {job?.original_filename} • Job {jobId.slice(0, 12)}…
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Link
              to={`/publishing/${jobId}`}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700"
            >
              <Rocket className="h-4 w-4" />
              Go to KDP Publishing
            </Link>
          </div>
        </div>

        <BookPreview
          jobId={jobId}
          job={job}
          metadata={metadata}
          extraction={extraction}
          validation={validation}
          coverCacheBust={coverCacheBust}
          onRegenerateCover={handleRegenerateCover}
          onUploadCover={handleUploadCover}
          onGenerateEpub={handleGenerateEpub}
          onValidateEpub={handleValidateEpub}
          onDownloadEpub={handleDownloadEpub}
          busyAction={busyAction}
        />
      </div>
    </DashboardLayout>
  );
}
