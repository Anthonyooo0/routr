import { useState } from 'react'
import API_URL from '../config'
import ConfidencePanel from './ConfidencePanel'
import CostSummary from './CostSummary'
import ProcessIntelligence from './ProcessIntelligence'
import DrawingViewer from './DrawingViewer'
import DFMPanel from './DFMPanel'
import StandardsPanel from './StandardsPanel'
import QuoteModal from './QuoteModal'

// ── Work center label + category mapping ──────────────────────────────────────
const WORK_CENTER_META = {
  CNC_MILL_3AXIS:      { label: '3-Axis Mill',      category: 'machining' },
  CNC_MILL_5AXIS:      { label: '5-Axis Mill',      category: 'machining' },
  CNC_LATHE:           { label: 'CNC Lathe',         category: 'machining' },
  CNC_MILL_TURN:       { label: 'Mill-Turn',         category: 'machining' },
  MANUAL_LATHE:        { label: 'Manual Lathe',      category: 'machining' },
  MANUAL_MILL:         { label: 'Manual Mill',       category: 'machining' },
  SURFACE_GRINDER:     { label: 'Surface Grind',     category: 'precision' },
  CYLINDRICAL_GRINDER: { label: 'Cyl. Grind',        category: 'precision' },
  JIG_BORE:            { label: 'Jig Bore',          category: 'precision' },
  EDM_WIRE:            { label: 'Wire EDM',          category: 'precision' },
  EDM_SINKER:          { label: 'Sinker EDM',        category: 'precision' },
  WELDER_GTAW:         { label: 'TIG Weld',          category: 'welding'   },
  WELDER_GMAW:         { label: 'MIG Weld',          category: 'welding'   },
  WELDER_SMAW:         { label: 'Stick Weld',        category: 'welding'   },
  INSPECT_CMM:         { label: 'CMM Inspection',    category: 'inspect'   },
  INSPECT_MANUAL:      { label: 'Manual Inspection', category: 'inspect'   },
  HEAT_TREAT_FURNACE:  { label: 'Heat Treat',        category: 'finish'    },
  DEBURR_MANUAL:       { label: 'Deburr',            category: 'support'   },
  DEBURR_VIBRATORY:    { label: 'Vib. Deburr',       category: 'support'   },
  CLEAN:               { label: 'Clean & Wash',      category: 'support'   },
  PACK:                { label: 'Packaging',         category: 'support'   },
  MARK:                { label: 'Marking',           category: 'support'   },
  OUTSIDE_PROCESSING:  { label: 'Outside Processing',category: 'outside'   },
}

const CATEGORY_STYLES = {
  machining: 'bg-blue-500/10 text-blue-300 border-blue-500/20',
  precision: 'bg-purple-500/10 text-purple-300 border-purple-500/20',
  welding:   'bg-orange-500/10 text-orange-300 border-orange-500/20',
  inspect:   'bg-green-500/10 text-green-300 border-green-500/20',
  finish:    'bg-amber-500/10 text-amber-300 border-amber-500/20',
  support:   'bg-slate-700/80 text-slate-400 border-slate-600/60',
  outside:   'bg-cyan-500/10 text-cyan-300 border-cyan-500/20',
}

function wcInfo(wc) {
  if (WORK_CENTER_META[wc]) return WORK_CENTER_META[wc]
  // Graceful fallback: title-case the enum string
  const label = wc.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
  return { label, category: 'support' }
}

function WorkCenterBadge({ wc }) {
  const { label, category } = wcInfo(wc)
  return (
    <span className={`inline-flex whitespace-nowrap px-2 py-0.5 rounded text-xs font-medium border ${CATEGORY_STYLES[category]}`}>
      {label}
    </span>
  )
}

function ConfidenceBadge({ score }) {
  if (score >= 90) return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-green-500/10 text-green-400 border border-green-500/20">
      High &#10003;
    </span>
  )
  if (score >= 60) return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-yellow-500/10 text-yellow-400 border border-yellow-500/20">
      Review
    </span>
  )
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-red-500/10 text-red-400 border border-red-500/20">
      Expert Review
    </span>
  )
}

function ComplianceIcon({ flag }) {
  if (flag === 'HOLD_POINT') return <span title="HOLD POINT" className="text-amber-400">&#128274;</span>
  if (flag === 'WITNESS_POINT') return <span title="WITNESS POINT" className="text-blue-400">&#128065;</span>
  return null
}

// First sentence / 100 chars for table preview
function shortDesc(desc) {
  if (!desc) return ''
  const first = desc.split(/\.\s+|\n/)[0]
  return first.length <= 100 ? first : first.slice(0, 97) + '…'
}

function DetailField({ label, children }) {
  return (
    <div>
      <h4 className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-1.5">{label}</h4>
      {children}
    </div>
  )
}

function OperationRow({ op }) {
  const [expanded, setExpanded] = useState(false)

  const isHold = op.compliance_flag === 'HOLD_POINT'
  const isWitness = op.compliance_flag === 'WITNESS_POINT'

  const rowBg = isHold
    ? 'bg-amber-500/5 hover:bg-amber-500/10 border-l-2 border-l-amber-500'
    : isWitness
    ? 'bg-blue-500/5 hover:bg-blue-500/10 border-l-2 border-l-blue-500'
    : 'hover:bg-slate-800/50 border-l-2 border-l-transparent'

  return (
    <>
      <tr
        className={`${rowBg} cursor-pointer transition-colors`}
        onClick={() => setExpanded(!expanded)}
      >
        <td className="px-3 py-3 text-sm font-mono text-slate-300 whitespace-nowrap">
          <div className="flex items-center gap-2">
            <ComplianceIcon flag={op.compliance_flag} />
            {op.op_number}
          </div>
        </td>
        <td className="px-3 py-3 whitespace-nowrap">
          <WorkCenterBadge wc={op.work_center} />
        </td>
        <td className="px-3 py-3 text-sm text-slate-300 max-w-sm">
          <p className="truncate leading-snug">{shortDesc(op.description)}</p>
        </td>
        <td className="px-3 py-3 text-sm text-slate-400 text-right font-mono tabular-nums">{op.setup_time_min.toFixed(0)}</td>
        <td className="px-3 py-3 text-sm text-slate-400 text-right font-mono tabular-nums">{op.cycle_time_min.toFixed(0)}</td>
        <td className="px-3 py-3 text-sm text-white text-right font-mono font-semibold tabular-nums">${op.op_cost.toFixed(2)}</td>
        <td className="px-3 py-3 text-right">
          <ConfidenceBadge score={op.confidence_score} />
        </td>
        <td className="px-3 py-3 text-center">
          <svg
            className={`w-4 h-4 text-slate-500 transition-transform ${expanded ? 'rotate-180' : ''}`}
            fill="none" viewBox="0 0 24 24" stroke="currentColor"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
          </svg>
        </td>
      </tr>

      {expanded && (
        <tr className="bg-slate-900/80">
          <td colSpan={8} className="px-6 py-5">
            <div className="grid grid-cols-2 gap-8">

              {/* Left column */}
              <div className="space-y-4">
                <DetailField label="Description">
                  <p className="text-sm text-slate-300 leading-relaxed">{op.description}</p>
                </DetailField>

                {op.tooling?.length > 0 && (
                  <DetailField label="Tooling">
                    <div className="flex flex-wrap gap-1.5">
                      {op.tooling.map((t, i) => (
                        <span key={i} className="px-2 py-0.5 bg-slate-800 border border-slate-700 rounded text-xs text-slate-300">
                          {t}
                        </span>
                      ))}
                    </div>
                  </DetailField>
                )}

                {op.fixtures && (
                  <DetailField label="Fixtures">
                    <p className="text-sm text-slate-300">{op.fixtures}</p>
                  </DetailField>
                )}

                {op.quality_requirements && (
                  <DetailField label="Quality Check">
                    <p className="text-sm text-slate-300">{op.quality_requirements}</p>
                  </DetailField>
                )}
              </div>

              {/* Right column */}
              <div className="space-y-3">
                {op.compliance_flag && op.compliance_flag !== 'NONE' && (
                  <div className={`p-3 rounded-lg ${isHold ? 'bg-amber-500/10 border border-amber-500/20' : 'bg-blue-500/10 border border-blue-500/20'}`}>
                    <h4 className={`text-xs font-semibold uppercase tracking-wider mb-1 ${isHold ? 'text-amber-400' : 'text-blue-400'}`}>
                      {op.compliance_flag.replace(/_/g, ' ')}
                    </h4>
                    <p className="text-sm text-slate-300">{op.compliance_note}</p>
                  </div>
                )}

                {op.pre_coat_compensation && (
                  <div className="p-3 rounded-lg bg-purple-500/10 border border-purple-500/20">
                    <h4 className="text-xs font-semibold text-purple-400 uppercase tracking-wider mb-1">
                      Pre-Coat Compensation
                    </h4>
                    <p className="text-sm text-slate-300">{op.pre_coat_compensation}</p>
                  </div>
                )}

                <ConfidencePanel score={op.confidence_score} rationale={op.confidence_rationale} />

                <div className="grid grid-cols-3 gap-2">
                  {[
                    { label: 'Queue', value: op.queue_time_min },
                    { label: 'Wait',  value: op.wait_time_min  },
                    { label: 'Move',  value: op.move_time_min  },
                  ].map(({ label, value }) => (
                    <div key={label} className="bg-slate-800 rounded-lg p-2.5 text-center">
                      <span className="block text-[10px] text-slate-500 uppercase tracking-wider mb-1">{label}</span>
                      <span className="text-sm text-white font-mono font-semibold">{value}<span className="text-slate-500 text-xs font-normal ml-0.5">m</span></span>
                    </div>
                  ))}
                </div>
              </div>

            </div>
          </td>
        </tr>
      )}
    </>
  )
}

export default function RouterTable({ result, onViewOptimization }) {
  const [showQuote, setShowQuote] = useState(false)
  const router = result.baseline_router
  const extraction = result.extraction_summary
  const processingTime = result.processing_time_seconds
  const ps = result.process_selection
  const sessionId = result.drawing_session_id

  return (
    <div className="space-y-6">

      {/* Annotated drawing viewer */}
      {result.drawing_session_id && (
        <DrawingViewer
          sessionId={result.drawing_session_id}
          features={extraction.features}
          uncertaintyFlags={extraction.uncertainty_flags}
          operations={router.operations}
        />
      )}

      {/* Header card */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
        <div className="flex items-start justify-between">
          <div>
            <div className="flex items-center gap-3 mb-1.5">
              <h2 className="text-2xl font-bold text-white">{router.part_number || 'Part'}</h2>
              <span className="px-2 py-0.5 bg-slate-800 rounded text-xs text-slate-400 font-mono">
                Rev {router.revision_level}
              </span>
            </div>
            <p className="text-sm text-slate-400">
              Material: <span className="text-slate-200">{router.material_spec}</span>
            </p>
            <div className="flex items-center gap-2 mt-3 flex-wrap">
              {router.compliance_badges?.map((badge, i) => (
                <span key={i} className="px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
                  {badge}
                </span>
              ))}
              {extraction.uncertainty_flags?.length > 0 && (
                <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-red-500/10 text-red-400 border border-red-500/20">
                  ⚠ {extraction.uncertainty_flags.length} Drawing {extraction.uncertainty_flags.length > 1 ? 'Ambiguities' : 'Ambiguity'}
                </span>
              )}
            </div>
          </div>
          <div className="flex flex-col items-end gap-3">
            <div className="text-right">
              <div className="text-xs text-slate-500 uppercase tracking-wider mb-1">Generated in</div>
              <div className="text-3xl font-bold text-cyan-400 font-mono">{processingTime}s</div>
              <div className="text-xs text-slate-500 mt-1">vs. ~30 min manual</div>
            </div>
            <div className="flex items-center gap-2">
              {sessionId && (
                <a
                  href={`${API_URL}/api/setup-sheet/${sessionId}`}
                  download={`setup_sheets_${sessionId.slice(0,8)}.pdf`}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-300 hover:text-white transition-colors"
                >
                  <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                  </svg>
                  Setup Sheets
                </a>
              )}
              <button
                onClick={() => setShowQuote(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-green-700/40 hover:bg-green-700/60 border border-green-600/40 text-xs text-green-400 hover:text-green-300 transition-colors"
              >
                <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 14l6-6m-5.5.5h.01m4.99 5h.01M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16l3.5-2 3.5 2 3.5-2 3.5 2z" />
                </svg>
                Generate Quote
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Operations Table */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">
            {router.operations.length} Operations
          </h3>
          <span className="text-xs text-slate-500">Click any row to expand</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-slate-800">
                <th className="px-3 py-3 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">Op #</th>
                <th className="px-3 py-3 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">Work Center</th>
                <th className="px-3 py-3 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">Description</th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-slate-400 uppercase tracking-wider">
                  Setup <span className="text-slate-600 font-normal normal-case">min</span>
                </th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-slate-400 uppercase tracking-wider">
                  Cycle <span className="text-slate-600 font-normal normal-case">min</span>
                </th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-slate-400 uppercase tracking-wider">Cost</th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-slate-400 uppercase tracking-wider">Confidence</th>
                <th className="px-3 py-3 w-8"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/50">
              {router.operations.map((op, i) => (
                <OperationRow key={i} op={op} />
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* DFM Analysis */}
      <DFMPanel dfmIssues={result.dfm_issues} />

      {/* Standards Compliance */}
      <StandardsPanel standardsFlags={result.standards_flags} />

      {/* Process Intelligence */}
      {ps && <ProcessIntelligence ps={ps} />}

      {/* Cost Summary + Optimization CTA */}
      <div className="grid grid-cols-3 gap-6">
        <div className="col-span-2">
          <CostSummary router={router} />
        </div>
        <div className="bg-gradient-to-br from-blue-600/20 to-cyan-600/20 border border-blue-500/20 rounded-2xl p-6 flex flex-col justify-between">
          <div>
            <h3 className="text-lg font-bold text-white mb-2">Cost Optimization Available</h3>
            <p className="text-sm text-slate-300">
              Save <span className="text-cyan-400 font-bold text-lg">${result.total_savings_dollars?.toFixed(2)}</span> per batch
              &nbsp;({result.total_savings_percent?.toFixed(1)}% reduction) with SMED grouping, operation consolidation, and make-vs-buy analysis.
            </p>
          </div>
          <button
            onClick={onViewOptimization}
            className="mt-4 w-full py-2.5 bg-blue-600 hover:bg-blue-500 rounded-xl text-white font-semibold transition-colors"
          >
            View Optimization &rarr;
          </button>
        </div>
      </div>

      {showQuote && (
        <QuoteModal router={router} onClose={() => setShowQuote(false)} />
      )}
    </div>
  )
}
