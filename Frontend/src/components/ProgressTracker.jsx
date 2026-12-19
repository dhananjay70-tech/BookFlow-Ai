import {
  AlertCircle,
  CheckCircle2,
  Circle,
  Clock,
  Loader2,
  PauseCircle,
} from 'lucide-react';
import { formatDuration } from '../utils/formatters';

const WORKFLOW_STAGES = [
  {
    id: 'upload',
    label: '1. PDF Upload',
    description: 'Validated file type, size, and PDF structure.',
    checkpointKeys: ['upload'],
    activeStages: ['uploaded'],
    timingKeys: ['pdf_upload'],
  },
  {
    id: 'extraction',
    label: '2. PDF Extraction',
    description: 'Text, images, OCR for scanned pages, and chapter structure.',
    checkpointKeys: ['extraction', 'document_analysis'],
    activeStages: ['extracting', 'ocr', 'analyzing'],
    timingKeys: ['extraction', 'ocr', 'document_analysis'],
  },
  {
    id: 'metadata',
    label: '3. AI Metadata Generation',
    description: 'Structured title, description, keywords, and categories via Gemini.',
    checkpointKeys: ['metadata'],
    activeStages: ['generating_metadata'],
    timingKeys: ['ai_processing'],
  },
  {
    id: 'epub',
    label: '4. EPUB Generation',
    description: 'Kindle-compatible EPUB 3 package with TOC, chapters, and images.',
    checkpointKeys: ['epub'],
    activeStages: ['generating_epub'],
    timingKeys: ['epub_generation'],
  },
  {
    id: 'cover',
    label: '5. Cover Generation',
    description: '1600×2560 Pillow cover design or custom uploaded cover.',
    checkpointKeys: ['cover'],
    activeStages: ['generating_cover'],
    timingKeys: ['cover_generation'],
  },
  {
    id: 'validation',
    label: '6. EPUB Validation',
    description: 'Checks OCF/OPF/XHTML integrity, chapters, images, and cover.',
    checkpointKeys: ['validation'],
    activeStages: ['validating'],
    timingKeys: ['validation'],
  },
  {
    id: 'publishing',
    label: '7. KDP Publishing',
    description: 'Playwright automation with interactive auth & final confirmation.',
    checkpointKeys: ['kdp_submitted'],
    activeStages: ['publishing', 'awaiting_kdp_login', 'awaiting_final_approval'],
    timingKeys: ['kdp_automation'],
  },
];

function computeStageState(stage, job) {
  const checkpoints = job?.checkpoints || {};
  const isCompleted = stage.checkpointKeys.every((k) => Boolean(checkpoints[k]?.completed));
  if (isCompleted) return 'completed';

  const currentStage = job?.current_stage || '';
  const jobStatus = job?.status || '';

  if (stage.activeStages.includes(currentStage)) {
    if (jobStatus === 'paused_for_auth' || jobStatus === 'awaiting_confirmation') {
      return 'paused';
    }
    if (jobStatus === 'failed') {
      return 'failed';
    }
    return 'running';
  }

  // Detect if failure happened while this was the next unfinished stage
  if (jobStatus === 'failed' || currentStage === 'failed') {
    const firstUnfinished = WORKFLOW_STAGES.find(
      (s) => !s.checkpointKeys.every((k) => Boolean(checkpoints[k]?.completed)),
    );
    if (firstUnfinished?.id === stage.id) {
      return 'failed';
    }
  }

  return 'pending';
}

function getStageDuration(stage, job) {
  const timings = job?.stage_timings || {};
  let total = 0;
  let found = false;
  for (const key of stage.timingKeys) {
    if (timings[key] && typeof timings[key].duration_seconds === 'number') {
      total += timings[key].duration_seconds;
      found = true;
    }
  }
  return found ? total : null;
}

export function ProgressTracker({ job, liveElapsedSeconds }) {
  if (!job) return null;

  const progressPct = Math.min(100, Math.max(0, Number(job.progress || 0)));
  const elapsed = Number(
    liveElapsedSeconds ?? job.time_report?.wall_elapsed_seconds ?? job.elapsed_seconds ?? 0,
  );
  const withinBudget = job.time_report?.within_120_min_target !== false;

  return (
    <div className="saas-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-5">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Workflow Progress</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            Current stage:{' '}
            <span className="font-semibold text-indigo-700 capitalize">
              {String(job.current_stage || '').replace(/_/g, ' ')}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-700">
            <Clock className="h-4 w-4 text-indigo-600" />
            <span>Elapsed: {formatDuration(elapsed)}</span>
            <span className="text-slate-400">•</span>
            <span className={withinBudget ? 'text-emerald-700' : 'text-amber-700'}>
              {withinBudget ? 'Within 120m target' : 'Over 120m target'}
            </span>
          </div>
          <div className="rounded-xl bg-indigo-50 px-3.5 py-2 text-sm font-bold text-indigo-700">
            {Math.round(progressPct)}%
          </div>
        </div>
      </div>

      {/* Real backend progress bar */}
      <div className="mt-5">
        <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
          <div
            className={`h-full rounded-full transition-all duration-300 ${
              job.status === 'failed'
                ? 'bg-rose-500'
                : 'bg-gradient-to-r from-indigo-600 via-blue-600 to-purple-600'
            }`}
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      {job.error_message && (
        <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <div>
            <p className="font-semibold">Stage Error</p>
            <p className="mt-0.5 text-xs leading-relaxed text-rose-700">{job.error_message}</p>
          </div>
        </div>
      )}

      {/* 7 workflow stages */}
      <ol className="mt-6 space-y-3">
        {WORKFLOW_STAGES.map((stage) => {
          const state = computeStageState(stage, job);
          const duration = getStageDuration(stage, job);

          const icon =
            state === 'completed' ? (
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
            ) : state === 'running' ? (
              <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            ) : state === 'paused' ? (
              <PauseCircle className="h-5 w-5 text-amber-600" />
            ) : state === 'failed' ? (
              <AlertCircle className="h-5 w-5 text-rose-600" />
            ) : (
              <Circle className="h-5 w-5 text-slate-300" />
            );

          const rowStyle =
            state === 'completed'
              ? 'border-emerald-200/80 bg-emerald-50/40'
              : state === 'running'
                ? 'border-indigo-300 bg-indigo-50/50'
                : state === 'paused'
                  ? 'border-amber-200 bg-amber-50/50'
                  : state === 'failed'
                    ? 'border-rose-200 bg-rose-50/50'
                    : 'border-slate-200/80 bg-white';

          return (
            <li
              key={stage.id}
              className={`flex items-center justify-between gap-4 rounded-xl border px-4 py-3 transition-colors ${rowStyle}`}
            >
              <div className="flex items-start gap-3">
                <div className="mt-0.5 shrink-0">{icon}</div>
                <div>
                  <p className="text-sm font-semibold text-slate-900">{stage.label}</p>
                  <p className="text-xs text-slate-500">{stage.description}</p>
                </div>
              </div>

              <div className="shrink-0 text-right">
                <span className="block text-xs font-semibold capitalize text-slate-700">
                  {state === 'paused' ? 'Needs Action' : state}
                </span>
                <span className="block text-[11px] text-slate-500">
                  {duration !== null ? formatDuration(duration) : '—'}
                </span>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
