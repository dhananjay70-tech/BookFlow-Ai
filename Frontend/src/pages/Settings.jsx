import { useEffect, useState } from 'react';
import { CheckCircle2, Settings as SettingsIcon } from 'lucide-react';
import { DashboardLayout } from '../components/DashboardLayout';
import { checkHealth, extractErrorMessage } from '../services/api';
import { getSavedPreferences, savePreferences } from '../utils/formatters';
import { useToast } from '../hooks/useToast';

const OCR_MODES = [
  { id: 'auto', label: 'Auto', desc: 'OCR only for scanned pages' },
  { id: 'always', label: 'Always', desc: 'Run OCR on every page' },
  { id: 'never', label: 'Never', desc: 'Skip OCR entirely' },
];

const COVER_THEMES = [
  { id: 'midnight', label: 'Midnight Navy' },
  { id: 'ivory', label: 'Ivory Classic' },
  { id: 'forest', label: 'Forest Emerald' },
  { id: 'crimson', label: 'Crimson Editorial' },
  { id: 'slate', label: 'Modern Slate' },
];

const ROYALTY_PLANS = ['35%', '70%'];

export function Settings() {
  const toast = useToast();
  const [prefs, setPrefs] = useState(getSavedPreferences);
  const [health, setHealth] = useState(null);
  const [healthError, setHealthError] = useState('');
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
          setHealthError('');
        }
      })
      .catch((error) => {
        if (active) {
          setHealth(null);
          setHealthError(extractErrorMessage(error, 'Backend health check failed.'));
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const update = (patch) => {
    setPrefs((prev) => ({ ...prev, ...patch }));
    setSaved(false);
  };

  const handleSave = () => {
    savePreferences(prefs);
    setSaved(true);
    toast.success('Workspace preferences saved locally.', 'Settings');
  };

  const inputCls =
    'w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none';
  const labelCls = 'mb-1.5 block text-sm font-semibold text-slate-800';

  return (
    <DashboardLayout>
      <div className="mx-auto max-w-3xl space-y-6">
        <div>
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <SettingsIcon className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">Settings</h1>
              <p className="mt-0.5 text-sm text-slate-500">
                Workspace defaults and backend status.
              </p>
            </div>
          </div>
        </div>

        {/* Backend status */}
        <div className="saas-card p-6">
          <h2 className="text-base font-semibold text-slate-900">Backend Status</h2>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {[
              {
                label: 'API Server',
                ok: health?.status === 'ok' || health?.status === 'degraded',
                detail: healthError || (health ? `v${health.version} • ${health.environment}` : 'Checking…'),
              },
              {
                label: 'Database',
                ok: health?.database_ok === true,
                detail: health ? (health.database_ok ? 'Connected' : 'Unavailable') : '—',
              },
              {
                label: 'Gemini Metadata',
                ok: health?.dependencies?.gemini_configured === true,
                detail: health?.dependencies?.gemini_configured ? 'API key configured' : 'API key not set',
              },
              {
                label: 'Playwright KDP',
                ok: health?.dependencies?.playwright_available === true,
                detail: health?.dependencies?.playwright_available ? 'Installed' : 'Unavailable',
              },
            ].map((item) => (
              <div
                key={item.label}
                className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50/60 px-4 py-3"
              >
                <div>
                  <p className="text-sm font-medium text-slate-800">{item.label}</p>
                  <p className="break-words text-xs text-slate-500">{item.detail}</p>
                </div>
                <CheckCircle2
                  className={`h-5 w-5 ${item.ok ? 'text-emerald-600' : 'text-slate-300'}`}
                />
              </div>
            ))}
          </div>
        </div>

        {/* Pipeline defaults */}
        <div className="saas-card p-6">
          <h2 className="text-base font-semibold text-slate-900">Pipeline Defaults</h2>
          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <div>
              <label className={labelCls}>Default OCR Mode</label>
              <div className="space-y-2">
                {OCR_MODES.map((mode) => (
                  <label
                    key={mode.id}
                    className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3.5 py-2.5 text-sm transition-colors ${
                      prefs.defaultOcrMode === mode.id
                        ? 'border-indigo-300 bg-indigo-50/60 text-indigo-900'
                        : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    <input
                      type="radio"
                      name="ocrMode"
                      checked={prefs.defaultOcrMode === mode.id}
                      onChange={() => update({ defaultOcrMode: mode.id })}
                      className="h-4 w-4 text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>
                      <span className="font-medium">{mode.label}</span>
                      <span className="ml-1.5 text-xs text-slate-500">{mode.desc}</span>
                    </span>
                  </label>
                ))}
              </div>
            </div>

            <div className="space-y-5">
              <div>
                <label className={labelCls}>Default Cover Theme</label>
                <select
                  value={prefs.defaultCoverTheme}
                  onChange={(e) => update({ defaultCoverTheme: e.target.value })}
                  className={inputCls}
                >
                  {COVER_THEMES.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className={labelCls}>Default Royalty Plan</label>
                <select
                  value={prefs.defaultRoyaltyPlan}
                  onChange={(e) => update({ defaultRoyaltyPlan: e.target.value })}
                  className={inputCls}
                >
                  {ROYALTY_PLANS.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className={labelCls}>Default List Price (USD)</label>
                <input
                  type="number"
                  min="0.99"
                  max="200"
                  step="0.01"
                  value={prefs.defaultListPriceUsd}
                  onChange={(e) =>
                    update({ defaultListPriceUsd: parseFloat(e.target.value) || 9.99 })
                  }
                  className={inputCls}
                />
              </div>
            </div>
          </div>

          <label className="mt-6 flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/60 px-4 py-3 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={Boolean(prefs.autoNavigateOnUpload)}
              onChange={(e) => update({ autoNavigateOnUpload: e.target.checked })}
              className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            Automatically open the processing page after a successful upload
          </label>
        </div>

        <div className="flex items-center justify-end gap-3">
          {saved && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600">
              <CheckCircle2 className="h-4 w-4" /> Saved
            </span>
          )}
          <button
            type="button"
            onClick={handleSave}
            className="rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-6 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700"
          >
            Save Preferences
          </button>
        </div>
      </div>
    </DashboardLayout>
  );
}
