import { useRef, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Download,
  ImagePlus,
  Layers,
  Palette,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { getCoverPreviewUrl } from '../services/api';
import { formatBytes } from '../utils/formatters';

const COVER_THEMES = [
  { id: 'midnight', label: 'Midnight Navy' },
  { id: 'ivory', label: 'Ivory Classic' },
  { id: 'forest', label: 'Forest Emerald' },
  { id: 'crimson', label: 'Crimson Editorial' },
  { id: 'slate', label: 'Modern Slate' },
];

export function BookPreview({
  jobId,
  job,
  metadata,
  extraction,
  validation,
  coverCacheBust,
  onRegenerateCover,
  onUploadCover,
  onGenerateEpub,
  onValidateEpub,
  onDownloadEpub,
  busyAction,
}) {
  const fileInputRef = useRef(null);
  const [selectedTheme, setSelectedTheme] = useState('midnight');
  const [coverBroken, setCoverBroken] = useState(false);

  const hasCover = Boolean(job?.artifacts?.cover_ready);
  const hasEpub = Boolean(job?.artifacts?.epub_ready);
  const chapters = extraction?.chapters_summary || [];
  const headings = extraction?.headings || [];

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Cover Review & Replacement Card */}
        <div className="saas-card p-6 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Book Cover</h2>
            {hasCover && (
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
                1600×2560 Ready
              </span>
            )}
          </div>

          <div className="mt-4 flex aspect-[5/8] w-full items-center justify-center overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
            {hasCover && !coverBroken ? (
              <img
                src={getCoverPreviewUrl(jobId, coverCacheBust)}
                alt={metadata?.title ? `Cover for ${metadata.title}` : 'Generated book cover'}
                onError={() => setCoverBroken(true)}
                onLoad={() => setCoverBroken(false)}
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="px-6 text-center text-slate-400">
                <BookOpen className="mx-auto h-10 w-10 text-slate-300" />
                <p className="mt-2 text-xs font-medium">
                  No cover generated yet. Select a theme below or upload your own cover image.
                </p>
              </div>
            )}
          </div>

          <div className="mt-4 space-y-3">
            <div>
              <label
                htmlFor="cover-theme-select"
                className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-slate-700"
              >
                <Palette className="h-3.5 w-3.5 text-indigo-600" />
                Cover Theme
              </label>
              <div className="flex gap-2">
                <select
                  id="cover-theme-select"
                  value={selectedTheme}
                  onChange={(e) => setSelectedTheme(e.target.value)}
                  className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
                >
                  {COVER_THEMES.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() => {
                    setCoverBroken(false);
                    onRegenerateCover(selectedTheme);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${busyAction === 'cover' ? 'animate-spin' : ''}`} />
                  {hasCover ? 'Regenerate' : 'Generate'}
                </button>
              </div>
            </div>

            <div>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,image/tiff"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) {
                    setCoverBroken(false);
                    onUploadCover(file);
                  }
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={() => fileInputRef.current?.click()}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                <ImagePlus className="h-4 w-4 text-purple-600" />
                {busyAction === 'cover-upload' ? 'Uploading Cover...' : 'Replace with Custom Cover'}
              </button>
            </div>
          </div>
        </div>

        {/* Metadata, Actions, Validation, & Chapters */}
        <div className="space-y-6 lg:col-span-7">
          <div className="saas-card p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600">
                  Kindle eBook Summary
                </p>
                <h1 className="mt-1 text-2xl font-bold text-slate-900">
                  {metadata?.title || job?.original_filename || 'Untitled Book'}
                </h1>
                {metadata?.subtitle && (
                  <p className="mt-1 text-sm font-medium text-slate-600">{metadata.subtitle}</p>
                )}
                <p className="mt-2 text-sm text-slate-700">
                  Author:{' '}
                  <span className="font-semibold">
                    {metadata?.author || 'Not specified (author omitted)'}
                  </span>
                </p>
              </div>
            </div>

            {metadata?.description && (
              <p className="mt-4 rounded-xl bg-slate-50 p-4 text-sm leading-relaxed text-slate-700">
                {metadata.description}
              </p>
            )}

            {/* EPUB Actions */}
            <div className="mt-5 flex flex-wrap gap-3 border-t border-slate-100 pt-5">
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={onGenerateEpub}
                className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-100 disabled:opacity-50"
              >
                <Layers className="h-4 w-4" />
                {busyAction === 'epub'
                  ? 'Building EPUB...'
                  : hasEpub
                    ? 'Rebuild EPUB 3'
                    : 'Generate EPUB 3'}
              </button>

              <button
                type="button"
                disabled={!hasEpub || Boolean(busyAction)}
                onClick={onValidateEpub}
                className="inline-flex items-center gap-2 rounded-xl border border-purple-200 bg-purple-50 px-4 py-2.5 text-sm font-semibold text-purple-700 transition hover:bg-purple-100 disabled:opacity-50"
              >
                <ShieldCheck className="h-4 w-4" />
                {busyAction === 'validate' ? 'Validating...' : 'Validate EPUB'}
              </button>

              <button
                type="button"
                disabled={!hasEpub || Boolean(busyAction)}
                onClick={onDownloadEpub}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:from-indigo-700 hover:to-purple-700 disabled:opacity-50"
              >
                <Download className="h-4 w-4" />
                {busyAction === 'download' ? 'Downloading...' : 'Download EPUB'}
              </button>
            </div>
          </div>

          {/* Validation Status */}
          <div className="saas-card p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">EPUB Validation Status</h2>
              {validation ? (
                validation.passed ? (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Validation Passed
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-3 py-1 text-xs font-semibold text-rose-700">
                    <AlertCircle className="h-3.5 w-3.5" />
                    Validation Failed
                  </span>
                )
              ) : (
                <span className="text-xs font-medium text-slate-500">Not validated yet</span>
              )}
            </div>

            {validation ? (
              <div className="mt-4 space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-slate-500">EPUB Archive</p>
                    <p className="mt-0.5 font-semibold text-slate-900">
                      {validation.epub_valid ? 'Valid' : 'Invalid'}
                    </p>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-slate-500">Cover Asset</p>
                    <p className="mt-0.5 font-semibold text-slate-900">
                      {validation.cover_valid ? 'Valid' : 'Needs Review'}
                    </p>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-slate-500">Chapters Found</p>
                    <p className="mt-0.5 font-semibold text-slate-900">
                      {validation.checks?.chapter_files_found ?? 0}
                    </p>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-slate-500">Cover Size</p>
                    <p className="mt-0.5 font-semibold text-slate-900">
                      {validation.checks?.cover_check?.file_size_bytes
                        ? formatBytes(validation.checks.cover_check.file_size_bytes)
                        : '—'}
                    </p>
                  </div>
                </div>

                {validation.errors?.length > 0 && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-800">
                    <p className="font-semibold">Errors</p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {validation.errors.map((err, i) => (
                        <li key={i}>{err}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {validation.warnings?.length > 0 && (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-800">
                    <p className="font-semibold">Warnings</p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {validation.warnings.map((warn, i) => (
                        <li key={i}>{warn}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {validation.external_validator?.note && (
                  <p className="text-[11px] text-slate-500">
                    External validator note: {validation.external_validator.note}
                  </p>
                )}
              </div>
            ) : (
              <p className="mt-2 text-xs text-slate-500">
                Generate your EPUB 3 package and click &ldquo;Validate EPUB&rdquo; to verify OCF/OPF structure, chapters, images, and cover compliance before KDP publishing.
              </p>
            )}
          </div>

          {/* Chapters & Table of Contents */}
          <div className="saas-card p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                Chapter List &amp; Table of Contents ({chapters.length})
              </h2>
              {extraction?.word_count > 0 && (
                <span className="text-xs font-medium text-slate-500">
                  {extraction.word_count.toLocaleString()} words • {extraction.total_pages} pages
                </span>
              )}
            </div>

            {chapters.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No chapter breakdown loaded yet. Ensure PDF extraction completed.
              </p>
            ) : (
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Chapters
                  </p>
                  <ul className="max-h-64 space-y-1.5 overflow-y-auto pr-1 text-xs">
                    {chapters.map((ch) => (
                      <li
                        key={ch.chapter_index}
                        className="flex items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 px-3 py-2"
                      >
                        <span className="truncate font-medium text-slate-800">
                          {ch.chapter_index}. {ch.title}
                        </span>
                        <span className="shrink-0 text-[11px] text-slate-500">
                          pp. {ch.start_page}–{ch.end_page} ({ch.word_count}w)
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Detected Headings / TOC ({headings.length})
                  </p>
                  {headings.length === 0 ? (
                    <p className="rounded-xl bg-slate-50 p-3 text-xs text-slate-500">
                      TOC generated automatically from chapter titles.
                    </p>
                  ) : (
                    <ul className="max-h-64 space-y-1.5 overflow-y-auto pr-1 text-xs">
                      {headings.map((h, idx) => (
                        <li
                          key={`${h.page_number}-${idx}`}
                          className="flex items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 px-3 py-2"
                        >
                          <span
                            className="truncate text-slate-700"
                            style={{ paddingLeft: `${Math.max(0, (h.level - 1) * 10)}px` }}
                          >
                            {h.title}
                          </span>
                          <span className="shrink-0 text-[11px] text-slate-400">
                            p. {h.page_number}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
