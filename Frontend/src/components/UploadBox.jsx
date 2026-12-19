import { useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  RefreshCw,
  UploadCloud,
  X,
} from 'lucide-react';
import { extractErrorMessage, uploadPdf } from '../services/api';
import { formatBytes } from '../utils/formatters';

const MAX_SIZE_BYTES = 200 * 1024 * 1024; // Matches backend default MAX_UPLOAD_SIZE_MB=200

export function UploadBox({ onUploaded, disabled = false }) {
  const inputRef = useRef(null);
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [validationError, setValidationError] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [uploadedJob, setUploadedJob] = useState(null);

  const validateFile = (file) => {
    if (!file) return 'Please choose a PDF file.';
    const lowerName = (file.name || '').toLowerCase();
    const validExt = lowerName.endsWith('.pdf');
    const validType =
      !file.type ||
      file.type === 'application/pdf' ||
      file.type === 'application/x-pdf' ||
      file.type === 'application/octet-stream';

    if (!validExt || !validType) {
      return 'Only valid PDF (.pdf) documents are supported.';
    }
    if (file.size <= 0) {
      return 'The selected PDF file appears to be empty.';
    }
    if (file.size > MAX_SIZE_BYTES) {
      return `File size (${formatBytes(file.size)}) exceeds the 200 MB limit.`;
    }
    return '';
  };

  const handleSelectFile = (file) => {
    setUploadError('');
    setUploadedJob(null);
    setUploadProgress(0);

    const err = validateFile(file);
    if (err) {
      setSelectedFile(null);
      setValidationError(err);
      return;
    }
    setValidationError('');
    setSelectedFile(file);
  };

  const handleDrop = (evt) => {
    evt.preventDefault();
    evt.stopPropagation();
    setDragActive(false);
    if (disabled || uploading) return;
    const file = evt.dataTransfer?.files?.[0];
    if (file) handleSelectFile(file);
  };

  const handleUpload = async () => {
    if (!selectedFile || uploading) return;
    const err = validateFile(selectedFile);
    if (err) {
      setValidationError(err);
      return;
    }

    setUploading(true);
    setUploadError('');
    setUploadProgress(0);

    try {
      const result = await uploadPdf(selectedFile, (pct) => setUploadProgress(pct));
      setUploadProgress(100);
      setUploadedJob(result);
      onUploaded?.(result);
    } catch (errResponse) {
      setUploadError(extractErrorMessage(errResponse, 'Failed to upload PDF.'));
    } finally {
      setUploading(false);
    }
  };

  const clearSelection = () => {
    setSelectedFile(null);
    setValidationError('');
    setUploadError('');
    setUploadProgress(0);
    setUploadedJob(null);
    if (inputRef.current) inputRef.current.value = '';
  };

  return (
    <div className="space-y-4">
      <div
        onDragEnter={(e) => {
          e.preventDefault();
          e.stopPropagation();
          if (!disabled && !uploading) setDragActive(true);
        }}
        onDragOver={(e) => {
          e.preventDefault();
          e.stopPropagation();
        }}
        onDragLeave={(e) => {
          e.preventDefault();
          e.stopPropagation();
          setDragActive(false);
        }}
        onDrop={handleDrop}
        className={`relative flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-all ${
          dragActive
            ? 'border-indigo-500 bg-indigo-50/70'
            : 'border-slate-300 bg-slate-50/60 hover:border-indigo-300 hover:bg-indigo-50/30'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          disabled={disabled || uploading}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleSelectFile(f);
          }}
          className="hidden"
          id="pdf-upload-input"
        />

        <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-purple-600 text-white shadow-md">
          <UploadCloud className="h-7 w-7" />
        </div>

        <h3 className="mt-4 text-base font-semibold text-slate-900">
          Drag and drop your book PDF here
        </h3>
        <p className="mt-1.5 max-w-md text-sm text-slate-500">
          Native or scanned PDFs up to 200 MB. Chapter ordering, embedded images, and original manuscript text are preserved.
        </p>

        <button
          type="button"
          disabled={disabled || uploading}
          onClick={() => inputRef.current?.click()}
          className="mt-5 inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow-2xs transition-colors hover:border-indigo-300 hover:text-indigo-700 disabled:opacity-50"
        >
          Browse PDF File
        </button>
      </div>

      {validationError && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{validationError}</span>
        </div>
      )}

      {selectedFile && (
        <div className="saas-card p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                <FileText className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-slate-900">
                  {selectedFile.name}
                </p>
                <p className="text-xs text-slate-500">
                  {formatBytes(selectedFile.size)} • PDF Document
                </p>
              </div>
            </div>

            {!uploading && !uploadedJob && (
              <button
                type="button"
                onClick={clearSelection}
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
                aria-label="Remove selected file"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          {(uploading || uploadProgress > 0) && (
            <div className="mt-4">
              <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-slate-600">
                <span>{uploading ? 'Uploading PDF to server...' : 'Upload complete'}</span>
                <span>{uploadProgress}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-indigo-600 to-purple-600 transition-all duration-200"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}

          {uploadError && (
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{uploadError}</span>
              </div>
              <button
                type="button"
                onClick={handleUpload}
                className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-2.5 py-1 font-semibold text-white hover:bg-rose-700"
              >
                <RefreshCw className="h-3 w-3" />
                Retry
              </button>
            </div>
          )}

          {uploadedJob ? (
            <div className="mt-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
              <span>
                Uploaded cleanly (Job ID: <code className="font-mono">{uploadedJob.job_id}</code>)
              </span>
            </div>
          ) : (
            <div className="mt-4 flex flex-wrap justify-end gap-3">
              <button
                type="button"
                onClick={clearSelection}
                disabled={uploading}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Change File
              </button>
              <button
                type="button"
                onClick={handleUpload}
                disabled={uploading || disabled}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-5 py-2 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700 disabled:opacity-60"
              >
                {uploading ? (
                  <>
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                    Uploading...
                  </>
                ) : (
                  <>
                    <UploadCloud className="h-4 w-4" />
                    Upload &amp; Create Job
                  </>
                )}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
