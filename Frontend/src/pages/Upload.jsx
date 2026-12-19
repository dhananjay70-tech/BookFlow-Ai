import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft, BookOpen, FileText, Sparkles } from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { UploadBox } from '../components/UploadBox';
import { setLastJobId, getSavedPreferences } from '../utils/formatters';
import { useToast } from '../hooks/useToast';

export function Upload() {
  const navigate = useNavigate();
  const toast = useToast();
  const prefs = getSavedPreferences();

  const handleUploaded = (result) => {
    setLastJobId(result.job_id);
    toast.success(
      `"${result.original_filename}" uploaded successfully.`,
      'Upload Complete',
    );
    if (prefs.autoNavigateOnUpload) {
      navigate(`/processing/${result.job_id}`);
    }
  };

  return (
    <DashboardLayout>
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="flex items-center gap-3">
          <Link
            to="/dashboard"
            className="rounded-xl p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
            aria-label="Back to dashboard"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Upload PDF</h1>
            <p className="mt-1 text-sm text-slate-500">
              Add a new manuscript to begin the automated Kindle publishing pipeline.
            </p>
          </div>
        </div>

        <div className="saas-card p-6 sm:p-8">
          <UploadBox onUploaded={handleUploaded} />
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          {[
            {
              icon: FileText,
              title: 'PDF Only',
              desc: 'Accepts .pdf files up to 200 MB.',
            },
            {
              icon: Sparkles,
              title: 'Automatic Extraction',
              desc: 'Text, images, and chapters detected on upload.',
            },
            {
              icon: BookOpen,
              title: 'Resume Anytime',
              desc: 'Progress is checkpointed per stage.',
            },
          ].map((item) => (
            <div key={item.title} className="saas-card p-5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                <item.icon className="h-5 w-5" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-slate-900">{item.title}</h3>
              <p className="mt-1 text-xs leading-relaxed text-slate-500">{item.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </DashboardLayout>
  );
}
