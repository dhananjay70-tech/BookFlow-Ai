import { useState } from 'react';
import { Plus, ShieldAlert, Sparkles, Tag, X } from 'lucide-react';

const LANGUAGES = [
  { code: 'en', label: 'English (en)' },
  { code: 'es', label: 'Spanish (es)' },
  { code: 'fr', label: 'French (fr)' },
  { code: 'de', label: 'German (de)' },
  { code: 'hi', label: 'Hindi (hi)' },
  { code: 'it', label: 'Italian (it)' },
  { code: 'pt', label: 'Portuguese (pt)' },
  { code: 'ja', label: 'Japanese (ja)' },
];

export function MetadataForm({
  value,
  onChange,
  onSubmit,
  saving = false,
  submitLabel = 'Save Metadata Changes',
}) {
  const [keywordInput, setKeywordInput] = useState('');
  const [categoryInput, setCategoryInput] = useState('');
  const [formError, setFormError] = useState('');

  const updateField = (field, fieldValue) => {
    onChange({ ...value, [field]: fieldValue });
  };

  const addKeyword = () => {
    const cleaned = keywordInput.trim().slice(0, 50);
    if (!cleaned) return;
    const existing = value.keywords || [];
    if (existing.length >= 7) {
      setFormError('Amazon KDP allows up to 7 keywords.');
      return;
    }
    if (existing.some((k) => k.toLowerCase() === cleaned.toLowerCase())) {
      setKeywordInput('');
      return;
    }
    setFormError('');
    updateField('keywords', [...existing, cleaned]);
    setKeywordInput('');
  };

  const removeKeyword = (kw) => {
    updateField(
      'keywords',
      (value.keywords || []).filter((item) => item !== kw),
    );
  };

  const addCategory = () => {
    const cleaned = categoryInput.trim().slice(0, 120);
    if (!cleaned) return;
    const existing = value.suggested_categories || [];
    if (existing.length >= 3) {
      setFormError('Up to 3 BISAC / KDP categories can be selected.');
      return;
    }
    if (existing.some((c) => c.toLowerCase() === cleaned.toLowerCase())) {
      setCategoryInput('');
      return;
    }
    setFormError('');
    updateField('suggested_categories', [...existing, cleaned]);
    setCategoryInput('');
  };

  const removeCategory = (cat) => {
    updateField(
      'suggested_categories',
      (value.suggested_categories || []).filter((item) => item !== cat),
    );
  };

  const handleSubmit = (evt) => {
    evt.preventDefault();
    if (!value.title || !value.title.trim()) {
      setFormError('Book title is required.');
      return;
    }
    if (!value.description || value.description.trim().length < 20) {
      setFormError('Book description must be at least 20 characters.');
      return;
    }
    setFormError('');
    onSubmit(value);
  };

  const verifiedAuthor = value.provenance?.verified_from_pdf?.author;
  const aiFields = value.provenance?.ai_generated_fields || [];

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <div className="saas-card p-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Book Metadata Details</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Review AI-generated catalog metadata alongside verified PDF fields.
            </p>
          </div>
          {value.source_model && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">
              <Sparkles className="h-3.5 w-3.5" />
              {value.generation_mode === 'gemini'
                ? `Generated via ${value.source_model}`
                : `Mode: ${value.generation_mode}`}
            </span>
          )}
        </div>

        {formError && (
          <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700">
            {formError}
          </div>
        )}

        <div className="grid gap-5 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="meta-title" className="text-sm font-semibold text-slate-800">
                Book Title <span className="text-rose-500">*</span>
              </label>
              {aiFields.includes('title') && (
                <span className="text-[11px] font-medium text-indigo-600">AI Suggested</span>
              )}
            </div>
            <input
              id="meta-title"
              type="text"
              required
              maxLength={200}
              value={value.title || ''}
              onChange={(e) => updateField('title', e.target.value)}
              placeholder="Enter book title"
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="meta-subtitle" className="text-sm font-semibold text-slate-800">
                Subtitle
              </label>
              {aiFields.includes('subtitle') && (
                <span className="text-[11px] font-medium text-indigo-600">AI Suggested</span>
              )}
            </div>
            <input
              id="meta-subtitle"
              type="text"
              maxLength={250}
              value={value.subtitle || ''}
              onChange={(e) => updateField('subtitle', e.target.value)}
              placeholder="Optional subtitle"
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            />
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="meta-author" className="text-sm font-semibold text-slate-800">
                Author
              </label>
              <span className="text-[11px] font-medium text-slate-500">
                {verifiedAuthor ? 'Verified from PDF' : 'Leave blank if unknown'}
              </span>
            </div>
            <input
              id="meta-author"
              type="text"
              maxLength={150}
              value={value.author || ''}
              onChange={(e) => updateField('author', e.target.value || null)}
              placeholder="Only enter verified author name"
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              Author details are never fabricated by AI. Only enter the real author if known.
            </p>
          </div>

          <div>
            <label htmlFor="meta-language" className="mb-1.5 block text-sm font-semibold text-slate-800">
              Primary Language
            </label>
            <select
              id="meta-language"
              value={value.language || 'en'}
              onChange={(e) => updateField('language', e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            >
              {LANGUAGES.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {lang.label}
                </option>
              ))}
              {!LANGUAGES.some((l) => l.code === value.language) && value.language && (
                <option value={value.language}>{value.language}</option>
              )}
            </select>
          </div>

          <div className="sm:col-span-2">
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="meta-description" className="text-sm font-semibold text-slate-800">
                Kindle Description <span className="text-rose-500">*</span>
              </label>
              <span className="text-[11px] text-slate-500">
                {(value.description || '').length} / 4000 chars
              </span>
            </div>
            <textarea
              id="meta-description"
              rows={5}
              required
              maxLength={4000}
              value={value.description || ''}
              onChange={(e) => updateField('description', e.target.value)}
              placeholder="Compelling book description for Amazon KDP..."
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm leading-relaxed text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
            />
          </div>

          {/* Keywords */}
          <div className="sm:col-span-2">
            <label className="mb-1.5 block text-sm font-semibold text-slate-800">
              KDP Search Keywords ({(value.keywords || []).length} / 7)
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={keywordInput}
                onChange={(e) => setKeywordInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    addKeyword();
                  }
                }}
                placeholder="Add keyword and press Enter"
                className="flex-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
              />
              <button
                type="button"
                onClick={addKeyword}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
              >
                <Plus className="h-4 w-4" />
                Add
              </button>
            </div>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {(value.keywords || []).map((kw) => (
                <span
                  key={kw}
                  className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-800"
                >
                  <Tag className="h-3 w-3" />
                  {kw}
                  <button
                    type="button"
                    onClick={() => removeKeyword(kw)}
                    className="rounded-full p-0.5 hover:bg-indigo-200/70"
                    aria-label={`Remove ${kw}`}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>

          {/* Categories */}
          <div className="sm:col-span-2">
            <label className="mb-1.5 block text-sm font-semibold text-slate-800">
              Suggested Categories ({(value.suggested_categories || []).length} / 3)
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={categoryInput}
                onChange={(e) => setCategoryInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    addCategory();
                  }
                }}
                placeholder="e.g., Computers / Electronic Publishing"
                className="flex-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
              />
              <button
                type="button"
                onClick={addCategory}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
              >
                <Plus className="h-4 w-4" />
                Add
              </button>
            </div>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {(value.suggested_categories || []).map((cat) => (
                <span
                  key={cat}
                  className="inline-flex items-center gap-1.5 rounded-full border border-purple-200 bg-purple-50 px-3 py-1 text-xs font-medium text-purple-800"
                >
                  {cat}
                  <button
                    type="button"
                    onClick={() => removeCategory(cat)}
                    className="rounded-full p-0.5 hover:bg-purple-200/70"
                    aria-label={`Remove ${cat}`}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* KDP AI-Content Disclosure transparency box */}
      <div className="saas-card border-amber-200/70 bg-amber-50/40 p-5">
        <div className="flex items-start gap-3">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <div className="space-y-2 text-xs text-slate-700">
            <p className="text-sm font-semibold text-slate-900">
              Amazon KDP AI-Content Disclosure
            </p>
            <p className="leading-relaxed text-slate-600">
              {value.ai_disclosure?.disclosure_notes ||
                'Original PDF manuscript text is preserved without AI rewriting.'}
            </p>
            <div className="flex flex-wrap gap-4 pt-1">
              <label className="inline-flex items-center gap-2 font-medium text-slate-800">
                <input
                  type="checkbox"
                  checked={Boolean(value.ai_disclosure?.ai_generated_text)}
                  onChange={(e) =>
                    updateField('ai_disclosure', {
                      ...(value.ai_disclosure || {}),
                      ai_generated_text: e.target.checked,
                    })
                  }
                  className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                />
                Manuscript contains AI-generated text
              </label>
              <label className="inline-flex items-center gap-2 font-medium text-slate-800">
                <input
                  type="checkbox"
                  checked={Boolean(value.ai_disclosure?.ai_generated_images)}
                  onChange={(e) =>
                    updateField('ai_disclosure', {
                      ...(value.ai_disclosure || {}),
                      ai_generated_images: e.target.checked,
                    })
                  }
                  className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                />
                Book or cover contains AI-generated images
              </label>
            </div>
          </div>
        </div>
      </div>

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 px-6 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:from-indigo-700 hover:to-purple-700 disabled:opacity-60"
        >
          {saving && (
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
          )}
          {submitLabel}
        </button>
      </div>
    </form>
  );
}
