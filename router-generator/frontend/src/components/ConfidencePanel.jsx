function parseRationale(raw) {
  if (!raw) return { why: [], warnings: [], positives: [] }
  const why = [], warnings = [], positives = []
  for (const line of raw.split('\n')) {
    const trimmed = line.trim()
    if (!trimmed) continue
    if (trimmed.startsWith('WHY:')) why.push(trimmed.slice(4))
    else if (trimmed.startsWith('WARN:')) warnings.push(trimmed.slice(5))
    else if (trimmed.startsWith('GOOD:')) positives.push(trimmed.slice(5))
    else why.push(trimmed) // legacy fallback for pipe-separated old format
  }
  // Handle legacy pipe format
  if (why.length === 1 && why[0].includes(' | ')) {
    const parts = why[0].split(' | ')
    why.length = 0
    for (const p of parts) {
      if (p.includes('required') || p.includes('confidence') || p.includes('uncertainty')) warnings.push(p)
      else why.push(p)
    }
  }
  return { why, warnings, positives }
}

export default function ConfidencePanel({ score, rationale }) {
  const color = score >= 90 ? 'green' : score >= 60 ? 'yellow' : 'red'
  const c = {
    green:  { ring: 'ring-green-500/20',  bg: 'bg-green-500/5',  label: 'text-green-400',  bar: 'bg-green-500',  badge: 'High Confidence' },
    yellow: { ring: 'ring-yellow-500/20', bg: 'bg-yellow-500/5', label: 'text-yellow-400', bar: 'bg-yellow-500', badge: 'Review Recommended' },
    red:    { ring: 'ring-red-500/20',    bg: 'bg-red-500/5',    label: 'text-red-400',    bar: 'bg-red-500',    badge: 'Expert Review Required' },
  }[color]

  const { why, warnings, positives } = parseRationale(rationale)

  return (
    <div className={`rounded-xl ring-1 ${c.ring} ${c.bg} overflow-hidden`}>
      {/* Score header */}
      <div className="flex items-center justify-between px-4 pt-3 pb-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-widest text-slate-500 mb-0.5">Confidence</p>
          <p className={`text-sm font-bold ${c.label}`}>{c.badge}</p>
        </div>
        <div className={`text-3xl font-black font-mono ${c.label}`}>{score}</div>
      </div>

      {/* Score bar */}
      <div className="px-4 pb-3">
        <div className="w-full bg-slate-800 rounded-full h-1.5">
          <div
            className={`${c.bar} h-1.5 rounded-full transition-all duration-500`}
            style={{ width: `${score}%` }}
          />
        </div>
      </div>

      {/* Rationale sections */}
      {(why.length > 0 || warnings.length > 0 || positives.length > 0) && (
        <div className="border-t border-slate-800/60 px-4 py-3 space-y-2.5">

          {/* Why this operation exists */}
          {why.map((item, i) => (
            <div key={i} className="flex gap-2.5">
              <span className="mt-0.5 flex-shrink-0 w-4 h-4 rounded-full bg-slate-700 flex items-center justify-center">
                <svg className="w-2.5 h-2.5 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
              </span>
              <p className="text-xs text-slate-400 leading-relaxed">{item}</p>
            </div>
          ))}

          {/* Warnings */}
          {warnings.map((item, i) => (
            <div key={i} className="flex gap-2.5">
              <span className="mt-0.5 flex-shrink-0 w-4 h-4 rounded-full bg-amber-500/20 flex items-center justify-center">
                <svg className="w-2.5 h-2.5 text-amber-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                </svg>
              </span>
              <p className="text-xs text-amber-300/80 leading-relaxed">{item}</p>
            </div>
          ))}

          {/* Positives */}
          {positives.map((item, i) => (
            <div key={i} className="flex gap-2.5">
              <span className="mt-0.5 flex-shrink-0 w-4 h-4 rounded-full bg-green-500/20 flex items-center justify-center">
                <svg className="w-2.5 h-2.5 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                </svg>
              </span>
              <p className="text-xs text-green-300/80 leading-relaxed">{item}</p>
            </div>
          ))}

        </div>
      )}
    </div>
  )
}
