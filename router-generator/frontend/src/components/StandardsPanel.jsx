import { useState } from 'react'

const SEVERITY_CONFIG = {
  critical: {
    bg: 'bg-red-500/10',
    border: 'border-red-500/30',
    badge: 'bg-red-500/20 text-red-400 border-red-500/30',
    icon: 'text-red-400',
    label: 'CRITICAL',
  },
  warn: {
    bg: 'bg-amber-500/10',
    border: 'border-amber-500/30',
    badge: 'bg-amber-500/20 text-amber-400 border-amber-500/30',
    icon: 'text-amber-400',
    label: 'WARNING',
  },
  info: {
    bg: 'bg-slate-800/60',
    border: 'border-slate-700/50',
    badge: 'bg-slate-700 text-slate-300 border-slate-600',
    icon: 'text-slate-400',
    label: 'INFO',
  },
}

const CATEGORY_LABELS = {
  material:       'Material',
  thread:         'Thread',
  surface_finish: 'Surface Finish',
  gdt:            'GD&T',
  compliance:     'Compliance',
}

const CATEGORY_COLORS = {
  material:       'bg-blue-500/10 text-blue-400 border-blue-500/20',
  thread:         'bg-purple-500/10 text-purple-400 border-purple-500/20',
  surface_finish: 'bg-cyan-500/10 text-cyan-400 border-cyan-500/20',
  gdt:            'bg-orange-500/10 text-orange-400 border-orange-500/20',
  compliance:     'bg-red-500/10 text-red-400 border-red-500/20',
}

function FlagCard({ flag }) {
  const [expanded, setExpanded] = useState(false)
  const cfg = SEVERITY_CONFIG[flag.severity] || SEVERITY_CONFIG.info

  return (
    <div className={`border rounded-xl overflow-hidden ${cfg.border} ${cfg.bg}`}>
      <button
        className="w-full flex items-start gap-3 px-4 py-3 text-left"
        onClick={() => setExpanded(e => !e)}
      >
        {/* Severity icon */}
        <div className="flex-shrink-0 mt-0.5">
          {flag.severity === 'critical' || flag.severity === 'warn' ? (
            <svg className={`w-4 h-4 ${cfg.icon}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
          ) : (
            <svg className={`w-4 h-4 ${cfg.icon}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          )}
        </div>

        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${cfg.badge}`}>
              {cfg.label}
            </span>
            <span className={`text-[10px] font-medium px-1.5 py-0.5 rounded border ${CATEGORY_COLORS[flag.category] || 'bg-slate-700 text-slate-300 border-slate-600'}`}>
              {CATEGORY_LABELS[flag.category] || flag.category}
            </span>
            <span className="text-[10px] font-mono text-slate-400 truncate max-w-[200px]">{flag.standard}</span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">{flag.description}</p>
        </div>

        <svg
          className={`w-4 h-4 text-slate-500 flex-shrink-0 mt-0.5 transition-transform ${expanded ? 'rotate-180' : ''}`}
          fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {expanded && (
        <div className="px-4 pb-3 pt-0 border-t border-slate-700/50">
          <div className="flex gap-2 mt-2">
            <svg className="w-3.5 h-3.5 text-green-400 flex-shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <p className="text-[11px] text-green-300/80 leading-relaxed">{flag.recommendation}</p>
          </div>
        </div>
      )}
    </div>
  )
}

export default function StandardsPanel({ standardsFlags }) {
  const [open, setOpen] = useState(true)
  const [activeCategory, setActiveCategory] = useState('all')

  if (!standardsFlags || standardsFlags.length === 0) return null

  const criticals = standardsFlags.filter(f => f.severity === 'critical')
  const warnings  = standardsFlags.filter(f => f.severity === 'warn')
  const infos     = standardsFlags.filter(f => f.severity === 'info')

  const categories = ['all', ...new Set(standardsFlags.map(f => f.category))]
  const visible = activeCategory === 'all'
    ? standardsFlags
    : standardsFlags.filter(f => f.category === activeCategory)

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
      {/* Header */}
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-5 py-3.5 border-b border-slate-800 hover:bg-slate-800/50 transition-colors text-left"
      >
        <div className="flex items-center gap-3">
          <h3 className="text-sm font-semibold text-white">Standards Compliance</h3>
          <div className="flex items-center gap-1.5">
            {criticals.length > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-red-500/20 text-red-400 text-[10px] font-bold border border-red-500/30">
                {criticals.length} critical
              </span>
            )}
            {warnings.length > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-400 text-[10px] font-bold border border-amber-500/30">
                {warnings.length} warning{warnings.length > 1 ? 's' : ''}
              </span>
            )}
            {infos.length > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-slate-700 text-slate-400 text-[10px] font-bold border border-slate-600">
                {infos.length} info
              </span>
            )}
          </div>
        </div>
        <svg
          className={`w-4 h-4 text-slate-500 transition-transform ${open ? 'rotate-180' : ''}`}
          fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {open && (
        <div className="p-5">
          {/* Category filter tabs */}
          {categories.length > 2 && (
            <div className="flex gap-1 flex-wrap mb-4">
              {categories.map(cat => (
                <button
                  key={cat}
                  onClick={() => setActiveCategory(cat)}
                  className={`px-3 py-1 rounded-full text-[10px] font-medium border transition-colors ${
                    activeCategory === cat
                      ? 'bg-blue-600 text-white border-blue-600'
                      : 'bg-slate-800 text-slate-400 border-slate-700 hover:text-white'
                  }`}
                >
                  {cat === 'all' ? `All (${standardsFlags.length})` : `${CATEGORY_LABELS[cat] || cat} (${standardsFlags.filter(f => f.category === cat).length})`}
                </button>
              ))}
            </div>
          )}

          <div className="space-y-2.5">
            {visible.map((flag, i) => (
              <FlagCard key={i} flag={flag} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
