import ExportPanel from './ExportPanel'

const WC_LABELS = {
  CNC_MILL_3AXIS: '3-Axis Mill', CNC_MILL_5AXIS: '5-Axis Mill', CNC_LATHE: 'CNC Lathe',
  CNC_MILL_TURN: 'Mill-Turn', MANUAL_LATHE: 'Manual Lathe', MANUAL_MILL: 'Manual Mill',
  SURFACE_GRINDER: 'Surface Grind', CYLINDRICAL_GRINDER: 'Cyl. Grind',
  EDM_WIRE: 'Wire EDM', EDM_SINKER: 'Sinker EDM',
  WELDER_GTAW: 'TIG Weld', WELDER_GMAW: 'MIG Weld', WELDER_SMAW: 'Stick Weld',
  INSPECT_CMM: 'CMM Inspect', INSPECT_MANUAL: 'Inspection',
  HEAT_TREAT_FURNACE: 'Heat Treat', DEBURR_MANUAL: 'Deburr',
  DEBURR_VIBRATORY: 'Vib. Deburr', CLEAN: 'Clean', PACK: 'Packaging',
  MARK: 'Marking', OUTSIDE_PROCESSING: 'Outside Processing',
}
function wcLabel(wc) {
  return WC_LABELS[wc] ?? wc.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
}

function ChangeIcon({ type }) {
  if (type === 'SETUP_REDUCTION') return <span className="text-lg">&#9201;</span>
  if (type === 'OPERATION_COMBINED') return <span className="text-lg">&#128257;</span>
  if (type === 'OUTSOURCE_RECOMMENDED') return <span className="text-lg">&#127981;</span>
  return <span className="text-lg">&#9881;</span>
}

function ChangeLabel({ type }) {
  const labels = {
    SETUP_REDUCTION: 'Setup Reduction',
    OPERATION_COMBINED: 'Operation Combined',
    OUTSOURCE_RECOMMENDED: 'Outsource Recommended',
  }
  const colors = {
    SETUP_REDUCTION: 'bg-cyan-500/10 text-cyan-400 border-cyan-500/20',
    OPERATION_COMBINED: 'bg-purple-500/10 text-purple-400 border-purple-500/20',
    OUTSOURCE_RECOMMENDED: 'bg-orange-500/10 text-orange-400 border-orange-500/20',
  }
  return (
    <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-medium border ${colors[type] || 'bg-slate-800 text-slate-400 border-slate-700'}`}>
      {labels[type] || type}
    </span>
  )
}

function MiniOpRow({ op, highlight }) {
  const bg = highlight === 'combined'
    ? 'bg-yellow-500/5 border-l-2 border-l-yellow-500'
    : highlight === 'removed'
    ? 'bg-red-500/5 border-l-2 border-l-red-500 line-through opacity-50'
    : highlight === 'added'
    ? 'bg-green-500/5 border-l-2 border-l-green-500'
    : 'border-l-2 border-l-transparent'

  return (
    <tr className={`${bg} text-xs`}>
      <td className="px-2 py-1.5 font-mono text-slate-400">{op.op_number}</td>
      <td className="px-2 py-1.5">
        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] whitespace-nowrap">{wcLabel(op.work_center)}</span>
      </td>
      <td className="px-2 py-1.5 text-slate-300 max-w-xs truncate">{op.description?.slice(0, 80)}</td>
      <td className="px-2 py-1.5 text-right font-mono text-slate-400">${op.op_cost?.toFixed(2)}</td>
    </tr>
  )
}

export default function ComparisonView({ result }) {
  const baseline = result.baseline_router
  const optimized = result.optimized_router
  const changes = result.changes || []
  const savingsDollars = result.total_savings_dollars || 0
  const savingsPercent = result.total_savings_percent || 0
  const perPieceSavings = baseline.batch_size > 0 ? savingsDollars / baseline.batch_size : 0

  // Figure out which ops in optimized were combined
  const combinedOpNums = new Set()
  changes.forEach(c => {
    if (c.type === 'SETUP_REDUCTION' || c.type === 'OPERATION_COMBINED') {
      c.ops_affected?.forEach(n => combinedOpNums.add(n))
    }
  })

  return (
    <div className="space-y-6">
      {/* Hero Savings */}
      <div className="bg-gradient-to-br from-green-600/10 via-emerald-600/10 to-cyan-600/10 border border-green-500/20 rounded-2xl p-8 text-center">
        <p className="text-sm font-semibold text-green-400 uppercase tracking-wider mb-2">Total Batch Savings</p>
        <div className="text-6xl font-black text-white mb-2 font-mono">
          ${savingsDollars.toFixed(2)}
        </div>
        <div className="flex items-center justify-center gap-4 text-slate-300">
          <span className="text-2xl font-bold text-green-400">{savingsPercent.toFixed(1)}% cost reduction</span>
        </div>
        <div className="mt-3 text-sm text-slate-400">
          ${perPieceSavings.toFixed(2)} saved per piece &middot; Batch of {baseline.batch_size}
        </div>
        <div className="mt-4 flex items-center justify-center gap-8 text-sm">
          <div>
            <span className="text-slate-500">Baseline</span>
            <span className="block text-white font-bold font-mono text-lg">${baseline.total_cost?.toFixed(2)}</span>
          </div>
          <svg className="w-6 h-6 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
          </svg>
          <div>
            <span className="text-slate-500">Optimized</span>
            <span className="block text-green-400 font-bold font-mono text-lg">${optimized.total_cost?.toFixed(2)}</span>
          </div>
        </div>
      </div>

      {/* Side-by-side tables */}
      <div className="grid grid-cols-2 gap-4">
        {/* Baseline */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Standard Router</h3>
            <span className="text-xs font-mono text-slate-400">{baseline.operations.length} ops &middot; ${baseline.per_piece_cost?.toFixed(2)}/pc</span>
          </div>
          <div className="overflow-y-auto max-h-[400px]">
            <table className="w-full">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] text-slate-500 uppercase">
                  <th className="px-2 py-2 text-left">Op</th>
                  <th className="px-2 py-2 text-left">WC</th>
                  <th className="px-2 py-2 text-left">Description</th>
                  <th className="px-2 py-2 text-right">Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/30">
                {baseline.operations.map((op, i) => (
                  <MiniOpRow key={i} op={op} />
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Optimized */}
        <div className="bg-slate-900 border border-green-500/20 rounded-2xl overflow-hidden">
          <div className="px-4 py-3 border-b border-green-500/20 flex items-center justify-between bg-green-500/5">
            <h3 className="text-sm font-semibold text-green-400">Optimized Router</h3>
            <span className="text-xs font-mono text-green-400/70">{optimized.operations.length} ops &middot; ${optimized.per_piece_cost?.toFixed(2)}/pc</span>
          </div>
          <div className="overflow-y-auto max-h-[400px]">
            <table className="w-full">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] text-slate-500 uppercase">
                  <th className="px-2 py-2 text-left">Op</th>
                  <th className="px-2 py-2 text-left">WC</th>
                  <th className="px-2 py-2 text-left">Description</th>
                  <th className="px-2 py-2 text-right">Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/30">
                {optimized.operations.map((op, i) => {
                  const isCombined = op.description?.includes('COMBINED') || op.description?.includes('CONSOLIDATED')
                  const isOutsource = op.description?.includes('OUTSOURCE')
                  const highlight = isCombined ? 'combined' : isOutsource ? 'added' : undefined
                  return <MiniOpRow key={i} op={op} highlight={highlight} />
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Changes detail */}
      {changes.length > 0 && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">Optimization Details</h3>
          <div className="space-y-3">
            {changes.map((change, i) => (
              <div key={i} className="flex items-start gap-4 p-4 bg-slate-800/50 rounded-xl">
                <div className="flex-shrink-0 w-10 h-10 rounded-lg bg-slate-800 flex items-center justify-center">
                  <ChangeIcon type={change.type} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <ChangeLabel type={change.type} />
                    <span className="text-xs text-slate-500">Ops: {change.ops_affected?.join(', ')}</span>
                  </div>
                  <p className="text-sm text-slate-300">{change.description}</p>
                </div>
                <div className="flex-shrink-0 text-right">
                  <span className="text-green-400 font-bold font-mono text-lg">${change.dollar_savings?.toFixed(2)}</span>
                  <span className="block text-xs text-slate-500">saved</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Export */}
      <ExportPanel
        baselineRouter={baseline}
        optimizedRouter={optimized}
      />
    </div>
  )
}
