import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FileText,
  Image as ImageIcon,
  Layers,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';

const STEPS = [
  {
    icon: UploadCloud,
    step: 'Step 1',
    title: 'Upload Your PDF',
    description:
      'Drag and drop any PDF manuscript — native or scanned. BookFlow validates structure, extracts text, images, and detects chapters automatically.',
  },
  {
    icon: Sparkles,
    step: 'Step 2',
    title: 'AI Metadata & EPUB Build',
    description:
      'Gemini generates Kindle-ready title, description, keywords, and categories. The pipeline then builds a standards-compliant EPUB 3 with cover and table of contents.',
  },
  {
    icon: ShieldCheck,
    step: 'Step 3',
    title: 'Validate & Publish to KDP',
    description:
      'Every EPUB is validated before publishing. Playwright automation drives Amazon KDP with human-in-the-loop OTP, rights confirmation, and final submit approval.',
  },
];

const FEATURES = [
  {
    icon: FileText,
    title: 'Smart PDF Extraction',
    description:
      'Preserves original manuscript text, embedded images, headings, and chapter ordering. OCR fallback for scanned pages.',
  },
  {
    icon: Sparkles,
    title: 'AI Metadata Generation',
    description:
      'Gemini-powered title, subtitle, description, keywords, and BISAC categories — always editable before publishing.',
  },
  {
    icon: Layers,
    title: 'EPUB 3 Generation',
    description:
      'Kindle-compatible EPUB with title page, copyright, TOC, chapters, images, and closing section.',
  },
  {
    icon: ImageIcon,
    title: 'Professional Covers',
    description:
      'Generate a 1600×2560 cover from curated themes or upload your own artwork.',
  },
  {
    icon: ShieldCheck,
    title: 'Validation Gate',
    description:
      'Structural OCF/OPF/XHTML checks ensure only valid eBooks reach Amazon KDP.',
  },
  {
    icon: BookOpen,
    title: 'Human-in-the-Loop KDP',
    description:
      'You approve OTP sign-in, rights disclosure, and the final submit. BookFlow never claims success until Amazon confirms.',
  },
];

const BENEFITS = [
  'Reduce hours of manual EPUB formatting to a guided pipeline',
  'Resume interrupted jobs safely from persisted checkpoints',
  'Real-time progress tracking with per-stage timing reports',
  'Full control over metadata, cover art, and KDP submission',
  'Designed for the 120-minute end-to-end publishing target',
];

export function Landing() {
  return (
    <div className="min-h-screen bg-white text-slate-900">
      <Navbar variant="landing" />

      {/* Hero */}
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(99,102,241,0.08),_transparent_60%)]" />
        <div className="relative mx-auto max-w-7xl px-4 py-20 text-center sm:px-6 sm:py-28 lg:px-8">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-3.5 py-1.5 text-xs font-semibold text-indigo-700">
            <Sparkles className="h-3.5 w-3.5" />
            PDF to Kindle Publishing Automation
          </span>
          <h1 className="mx-auto mt-6 max-w-3xl text-4xl font-extrabold tracking-tight text-slate-900 sm:text-5xl lg:text-6xl">
            Turn Your PDF Into a Published{' '}
            <span className="bg-gradient-to-r from-indigo-600 to-purple-600 bg-clip-text text-transparent">
              Kindle eBook
            </span>
            .
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-slate-600">
            BookFlow AI automates the entire publishing workflow — extraction, AI metadata,
            EPUB 3 generation, cover design, validation, and Amazon KDP submission — with
            human approval at every critical step.
          </p>
          <div className="mt-9 flex flex-wrap items-center justify-center gap-4">
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-7 py-3.5 text-base font-semibold text-white shadow-lg shadow-indigo-600/20 transition-all hover:from-indigo-700 hover:to-purple-700 hover:shadow-xl"
            >
              <UploadCloud className="h-5 w-5" />
              Upload Your PDF
            </Link>
            <Link
              to="/dashboard"
              className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-7 py-3.5 text-base font-semibold text-slate-700 transition-colors hover:border-indigo-300 hover:text-indigo-700"
            >
              Open Dashboard
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
          <p className="mt-5 text-xs text-slate-400">
            Free to run locally • Your manuscript never leaves your machine except to Amazon KDP
          </p>
        </div>
      </section>

      {/* How it works */}
      <section id="how-it-works" className="border-t border-slate-100 bg-slate-50/60 py-20">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="text-center">
            <h2 className="text-3xl font-bold tracking-tight text-slate-900">How It Works</h2>
            <p className="mx-auto mt-3 max-w-xl text-slate-600">
              A guided seven-stage pipeline that takes a raw PDF to a validated Kindle eBook.
            </p>
          </div>
          <div className="mt-14 grid gap-6 md:grid-cols-3">
            {STEPS.map((s, i) => (
              <div key={s.title} className="saas-card saas-card-hover relative p-7">
                <span className="absolute top-5 right-5 text-4xl font-extrabold text-slate-100">
                  {i + 1}
                </span>
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-purple-600 text-white shadow-md">
                  <s.icon className="h-6 w-6" />
                </div>
                <p className="mt-4 text-xs font-semibold uppercase tracking-wider text-indigo-600">
                  {s.step}
                </p>
                <h3 className="mt-1.5 text-lg font-semibold text-slate-900">{s.title}</h3>
                <p className="mt-2.5 text-sm leading-relaxed text-slate-600">{s.description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="py-20">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="text-center">
            <h2 className="text-3xl font-bold tracking-tight text-slate-900">
              Everything Between PDF and Published
            </h2>
            <p className="mx-auto mt-3 max-w-xl text-slate-600">
              One workspace for the entire Kindle publishing workflow.
            </p>
          </div>
          <div className="mt-14 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title} className="saas-card saas-card-hover p-6">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                  <f.icon className="h-5 w-5" />
                </div>
                <h3 className="mt-4 font-semibold text-slate-900">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-600">{f.description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Workflow visualization */}
      <section id="workflow" className="border-y border-slate-100 bg-slate-50/60 py-20">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="text-center">
            <h2 className="text-3xl font-bold tracking-tight text-slate-900">
              The Seven-Stage Pipeline
            </h2>
            <p className="mx-auto mt-3 max-w-xl text-slate-600">
              Every stage reports real backend progress — nothing is simulated.
            </p>
          </div>
          <div className="mx-auto mt-12 max-w-3xl">
            {[
              ['PDF Upload', 'Validated & stored in isolated job workspace'],
              ['PDF Extraction', 'Text, images, OCR, chapter structure'],
              ['AI Metadata', 'Gemini-generated KDP catalog fields'],
              ['EPUB Generation', 'Kindle-compatible EPUB 3 package'],
              ['Cover Generation', '1600×2560 themed or custom cover'],
              ['EPUB Validation', 'OCF/OPF/XHTML integrity checks'],
              ['KDP Publishing', 'Playwright automation with approval gates'],
            ].map(([name, desc], i) => (
              <div key={name} className="relative flex gap-5 pb-8 last:pb-0">
                {i < 6 && (
                  <div className="absolute top-11 left-[15px] h-full w-0.5 bg-gradient-to-b from-indigo-200 to-purple-200" />
                )}
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-600 to-purple-600 text-xs font-bold text-white shadow-sm">
                  {i + 1}
                </div>
                <div className="saas-card flex-1 px-5 py-4">
                  <p className="text-sm font-semibold text-slate-900">{name}</p>
                  <p className="mt-0.5 text-xs text-slate-500">{desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Benefits */}
      <section id="benefits" className="py-20">
        <div className="mx-auto grid max-w-7xl items-center gap-12 px-4 sm:px-6 lg:grid-cols-2 lg:px-8">
          <div>
            <h2 className="text-3xl font-bold tracking-tight text-slate-900">
              Built for Serious Self-Publishers
            </h2>
            <p className="mt-4 leading-relaxed text-slate-600">
              BookFlow AI keeps you in control. Amazon passwords are never requested — you
              complete sign-in, OTP, and CAPTCHA yourself in the browser, review every piece
              of metadata, and explicitly approve the final submission.
            </p>
            <ul className="mt-8 space-y-3.5">
              {BENEFITS.map((b) => (
                <li key={b} className="flex items-start gap-3 text-sm text-slate-700">
                  <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
                  {b}
                </li>
              ))}
            </ul>
            <div className="mt-9">
              <Link
                to="/upload"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-7 py-3.5 text-base font-semibold text-white shadow-lg shadow-indigo-600/20 transition-all hover:from-indigo-700 hover:to-purple-700"
              >
                Start Publishing Now
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
          <div className="saas-card grid grid-cols-2 gap-4 p-8">
            {[
              ['7', 'Pipeline Stages'],
              ['100%', 'Checkpoint Resume'],
              ['SSE', 'Live Progress'],
              ['OTP', 'Human Approval'],
            ].map(([num, label]) => (
              <div
                key={label}
                className="rounded-2xl border border-slate-100 bg-gradient-to-br from-indigo-50/60 to-purple-50/60 p-6 text-center"
              >
                <p className="text-3xl font-extrabold text-indigo-700">{num}</p>
                <p className="mt-1.5 text-xs font-medium text-slate-600">{label}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-200 bg-slate-50/60">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 py-10 sm:flex-row sm:px-6 lg:px-8">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-purple-600 text-white">
              <BookOpen className="h-4 w-4" />
            </div>
            <span className="font-bold text-slate-900">
              BookFlow <span className="text-indigo-600">AI</span>
            </span>
          </div>
          <p className="text-xs text-slate-500">
            PDF to Kindle Publishing Automation • Built with React, FastAPI &amp; Playwright
          </p>
          <div className="flex gap-6 text-xs font-medium text-slate-500">
            <Link to="/dashboard" className="transition-colors hover:text-indigo-600">
              Dashboard
            </Link>
            <Link to="/upload" className="transition-colors hover:text-indigo-600">
              Upload
            </Link>
            <Link to="/settings" className="transition-colors hover:text-indigo-600">
              Settings
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
