import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Loader2,
  Sparkles,
} from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { MetadataForm } from '../components/MetadataForm';
import { StatusBadge } from '../components/StatusBadge';
import { useJobStatus } from '../hooks/useJobStatus';
import { useToast } from '../hooks/useToast';
import {
  extractErrorMessage,
  generateMetadata,
  getMetadata,
  updateMetadata,
} from '../services/api';

export function Metadata() {
  const { jobId } = useParams();
  const toast = useToast();
  const { job, loading: jobLoading, error: jobError } = useJobStatus(jobId);

  const [metadata, setMetadata] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [notFound, setNotFound] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const data = await getMetadata(jobId);
      setMetadata(data);
      setNotFound(false);
    } catch (err) {
      if (err?.response?.status === 404) {
        setNotFound(true);
      } else {
        setLoadError(extractErrorMessage(err, 'Failed to load metadata.'));
      }
    } finally {
      setLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    load();
  }, [load]);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const res = await generateMetadata(jobId, { force: false });
      setMetadata(res.metadata);
      setNotFound(false);
      toast.success('AI metadata generated successfully.', 'Metadata');
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Metadata generation failed.'), 'Metadata');
    } finally {
      setGenerating(false);
    }
  };

  const handleSave = async (updated) => {
    setSaving(true);
    try {
      const saved = await updateMetadata(jobId, updated);
      setMetadata(saved);
      toast.success('Metadata saved. You can now generate the EPUB.', 'Metadata');
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Failed to save metadata.'), 'Metadata');
    } finally {
      setSaving(false);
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

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              to={`/processing/${jobId}`}
              className="rounded-xl p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
              aria-label="Back to processing"
            >
              <ArrowLeft className="h-5 w-5" />
            </Link>
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-xl font-bold text-slate-900">Book Metadata</h1>
                <StatusBadge value={job?.status} kind="job" />
              </div>
              <p className="mt-0.5 truncate text-sm text-slate-500">
                {job?.original_filename} • Review and edit before EPUB generation
              </p>
            </div>
          </div>

          {metadata && (
            <Link
              to={`/preview/${jobId}`}
              className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-sm font-semibold text-indigo-700 transition-colors hover:bg-indigo-100"
            >
              Continue to Preview
              <ArrowRight className="h-4 w-4" />
            </Link>
          )}
        </div>

        {loading ? (
          <div className="flex h-64 items-center justify-center">
            <Loader2 className="h-8 w-8 animate-spin text-indigo-600" />
          </div>
        ) : loadError ? (
          <div className="saas-card mx-auto max-w-lg p-8 text-center">
            <AlertCircle className="mx-auto h-10 w-10 text-rose-500" />
            <p className="mt-4 text-sm text-slate-600">{loadError}</p>
            <button
              type="button"
              onClick={load}
              className="mt-5 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700"
            >
              Retry
            </button>
          </div>
        ) : notFound || !metadata ? (
          <div className="saas-card mx-auto max-w-xl p-10 text-center">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
              <Sparkles className="h-7 w-7" />
            </div>
            <h2 className="mt-4 text-lg font-semibold text-slate-900">
              No Metadata Yet
            </h2>
            <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-500">
              PDF extraction must complete before AI metadata can be generated. Once the
              document analysis checkpoint is done, generate metadata here.
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <button
                type="button"
                onClick={handleGenerate}
                disabled={generating || !job?.checkpoints?.document_analysis?.completed}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {generating ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Sparkles className="h-4 w-4" />
                )}
                {generating ? 'Generating...' : 'Generate AI Metadata'}
              </button>
              <Link
                to={`/processing/${jobId}`}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                <BookOpen className="h-4 w-4" />
                Go to Pipeline
              </Link>
            </div>
            {!job?.checkpoints?.document_analysis?.completed && (
              <p className="mt-4 text-xs text-amber-600">
                Document analysis is not complete yet — run PDF extraction first on the
                processing page.
              </p>
            )}
          </div>
        ) : (
          <MetadataForm
            value={metadata}
            onChange={setMetadata}
            onSubmit={handleSave}
            saving={saving}
            submitLabel={metadata.generation_mode === 'user_edited' ? 'Update Metadata' : 'Save Metadata Changes'}
          />
        )}
      </div>
    </DashboardLayout>
  );
}
