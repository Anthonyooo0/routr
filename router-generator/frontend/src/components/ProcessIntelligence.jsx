import { useState } from 'react'

const PART_TYPE_META = {
  FLAT_PROFILE:  { label: 'Flat Profile',    icon: '▬', color: 'cyan'   },
  PRISMATIC:     { label: 'Prismatic Block',  icon: '⬛', color: 'blue'   },
  ROTATIONAL:    { label: 'Rotational Part',  icon: '⬤', color: 'purple' },
  SHEET_METAL:   { label: 'Sheet Metal',      icon: '▤', color: 'orange' },
  COMPLEX_3D:    { label: 'Complex 3D',       icon: '✦', color: 'pink'   },
}

const PROCESS_LABELS = {
  LASER_CUT:                'Laser Cutting',
  WATERJET_CUT:             'Waterjet Cutting',
  PLASMA_CUT:               'Plasma Cutting',
  STAMP_FORM:               'Stamping & Forming',
  CNC_MILL_3AXIS:           '3-Axis CNC Milling',
  CNC_MILL_5AXIS:           '5-Axis CNC Milling',
  CNC_LATHE:                'CNC Turning',
  SAND_CAST_MACHINE:        'Sand Casting + Machining',
  INVESTMENT_CAST_MACHINE:  'Investment Casting + Machining',
  DIE_CAST_MACHINE:         'Die Casting + Machining',
  FORGE_MACHINE:            'Forging + Machining',
  SWISS_SCREW_MACHINE:      'Swiss Screw Machine',
  CNC_LATHE_CENTERLESS_GRIND: 'CNC Turn + Centerless Grind',
  LASER_CUT_BRAKE_PRESS:    'Laser Cut + Brake Press',
  METAL_ADDITIVE_DMLS:      'Metal Additive (DMLS/SLM)',
}

function colorClass(color, variant) {
  const map = {
    cyan:   { bg: 'bg-cyan-500/10',   border: 'border-cyan-500/20',   text: 'text-cyan-400',   badge: 'bg-cyan-500/10 text-cyan-400 border-cyan-500/20'   },
    blue:   { bg: 'bg-blue-500/10',   border: 'border-blue-500/20',   text: 'text-blue-400',   badge: 'bg-blue-500/10 text-blue-400 border-blue-500/20'   },
    purple: { bg: 'bg-purple-500/10', border: 'border-purple-500/20', text: 'text-purple-400', badge: 'bg-purple-500/10 text-purple-400 border-purple-500/20' },
    orange: { bg: 'bg-orange-500/10', border: 'border-orange-500/20', text: 'text-orange-400', badge: 'bg-orange-500/10 text-orange-400 border-orange-500/20' },
    pink:   { bg: 'bg-pink-500/10',   border: 'border-pink-500/20',   text: 'text-pink-400',   badge: 'bg-pink-500/10 text-pink-400 border-pink-500/20'   },
  }
  return map[color]?.[variant] ?? map.blue[variant]
}

function SectionHeader({ children }) {
  return <h4 className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-3">{children}</h4>
}

function CostBar({ label, cost, maxCost, highlight }) {
  const pct = maxCost > 0 ? Math.min((cost / maxCost) * 100, 100) : 0
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs">
        <span className={highlight ? 'text-green-400 font-semibold' : 'text-slate-400'}>{label}</span>
        <span className={highlight ? 'text-green-400 font-bold font-mono' : 'text-slate-300 font-mono'}>${cost.toFixed(0)}</span>
      </div>
      <div className="w-full bg-slate-800 rounded-full h-1.5">
        <div
          className={`h-1.5 rounded-full transition-all duration-700 ${highlight ? 'bg-green-500' : 'bg-slate-600'}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  )
}

export default function ProcessIntelligence({ ps }) {
  const [openSection, setOpenSection] = useState('recommendation')
  if (!ps) return null

  const meta = PART_TYPE_META[ps.part_type] ?? PART_TYPE_META.PRISMATIC
  const processLabel = PROCESS_LABELS[ps.primary_process] ?? ps.primary_process
  const allCosts = [ps.estimated_cost_primary, ...ps.alternative_processes.map(a => a.estimated_cost)]
  const maxCost = Math.max(...allCosts, 1)
  const totalTolSavings = ps.tolerance_relaxations.reduce((s, t) => s + t.savings_per_piece, 0)

  const toggle = (key) => setOpenSection(openSection === key ? null : key)

  const Section = ({ id, title, badge, badgeColor, children }) => (
    <div className="border border-slate-800 rounded-xl overflow-hidden">
      <button
        onClick={() => toggle(id)}
        className="w-full flex items-center justify-between px-4 py-3 hover:bg-slate-800/50 transition-colors"
      >
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-white">{title}</span>
          {badge && (
            <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${badgeColor ?? 'bg-slate-700 text-slate-300 border-slate-600'}`}>
              {badge}
            </span>
          )}
        </div>
        <svg className={`w-4 h-4 text-slate-500 transition-transform ${openSection === id ? 'rotate-180' : ''}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
        </svg>
      </button>
      {openSection === id && <div className="px-4 pb-4 border-t border-slate-800">{children}</div>}
    </div>
  )

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
      {/* Header */}
      <div className={`px-5 py-4 ${colorClass(meta.color, 'bg')} border-b ${colorClass(meta.color, 'border')}`}>
        <div className="flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className={`text-lg ${colorClass(meta.color, 'text')}`}>{meta.icon}</span>
              <span className={`text-xs font-bold uppercase tracking-widest ${colorClass(meta.color, 'text')}`}>
                {meta.label}
              </span>
            </div>
            <h3 className="text-xl font-bold text-white">{processLabel}</h3>
            <p className="text-xs text-slate-400 mt-0.5">Recommended primary process</p>
          </div>
          <div className="text-right">
            <div className="text-[10px] text-slate-500 uppercase tracking-wider">Est. cost</div>
            <div className="text-2xl font-black text-white font-mono">${ps.estimated_cost_primary.toFixed(0)}</div>
            <div className="text-[10px] text-slate-500 mt-0.5">{ps.estimated_lead_time_days} day lead time</div>
          </div>
        </div>
      </div>

      <div className="p-4 space-y-3">

        {/* Recommendation rationale */}
        <Section id="recommendation" title="Why This Process">
          <p className="text-sm text-slate-300 leading-relaxed mt-3">{ps.process_rationale}</p>
          {ps.secondary_processes.length > 0 && (
            <div className="mt-3">
              <SectionHeader>Secondary Operations</SectionHeader>
              <div className="space-y-1">
                {ps.secondary_processes.map((s, i) => (
                  <div key={i} className="flex items-center gap-2 text-xs text-slate-400">
                    <span className="text-blue-400">→</span> {s}
                  </div>
                ))}
              </div>
            </div>
          )}
        </Section>

        {/* Process comparison */}
        {ps.alternative_processes.length > 0 && (
          <Section
            id="alternatives"
            title="Process Comparison"
            badge={`${ps.alternative_processes.length + 1} options`}
            badgeColor="bg-slate-700 text-slate-300 border-slate-600"
          >
            <div className="mt-3 space-y-4">
              <CostBar
                label={`${processLabel} (Recommended)`}
                cost={ps.estimated_cost_primary}
                maxCost={maxCost}
                highlight
              />
              {ps.alternative_processes.map((alt, i) => (
                <div key={i}>
                  <CostBar
                    label={PROCESS_LABELS[alt.process] ?? alt.process}
                    cost={alt.estimated_cost}
                    maxCost={maxCost}
                  />
                  <p className="text-[11px] text-slate-500 mt-1 pl-1">{alt.note}</p>
                </div>
              ))}
            </div>
          </Section>
        )}

        {/* Cost drivers */}
        {ps.cost_drivers.length > 0 && (
          <Section id="drivers" title="Cost Drivers">
            <ul className="mt-3 space-y-2">
              {ps.cost_drivers.map((d, i) => (
                <li key={i} className="flex gap-2.5">
                  <span className="mt-0.5 flex-shrink-0 w-4 h-4 rounded-full bg-slate-800 flex items-center justify-center">
                    <span className="text-[8px] text-slate-400 font-bold">{i + 1}</span>
                  </span>
                  <span className="text-xs text-slate-300 leading-relaxed">{d}</span>
                </li>
              ))}
            </ul>
            {ps.optimization_opportunities.length > 0 && (
              <div className="mt-4 border-t border-slate-800 pt-3 space-y-2">
                <SectionHeader>Optimization Opportunities</SectionHeader>
                {ps.optimization_opportunities.map((o, i) => (
                  <div key={i} className="flex gap-2.5">
                    <span className="mt-0.5 flex-shrink-0 text-green-400 text-sm">✓</span>
                    <span className="text-xs text-green-300/80 leading-relaxed">{o}</span>
                  </div>
                ))}
              </div>
            )}
          </Section>
        )}

        {/* Tolerance relaxations */}
        {ps.tolerance_relaxations.length > 0 && (
          <Section
            id="tolerances"
            title="Tolerance Relaxation Opportunities"
            badge={`Save ~$${totalTolSavings.toFixed(0)}/pc`}
            badgeColor="bg-green-500/10 text-green-400 border-green-500/20"
          >
            <div className="mt-3 space-y-3">
              {ps.tolerance_relaxations.map((t, i) => (
                <div key={i} className="bg-slate-800/60 rounded-xl p-3">
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-xs font-semibold text-white">{t.feature_description || t.feature_id}</span>
                    <span className="text-xs font-bold text-green-400 font-mono">~${t.savings_per_piece.toFixed(2)}/pc</span>
                  </div>
                  <div className="flex items-center gap-2 mb-2">
                    <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-red-500/10 text-red-400 border border-red-500/20">
                      {t.current_tolerance}
                    </span>
                    <svg className="w-3 h-3 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                    </svg>
                    <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-green-500/10 text-green-400 border border-green-500/20">
                      {t.suggested_tolerance}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400 leading-relaxed">{t.rationale}</p>
                </div>
              ))}
            </div>
          </Section>
        )}

        {/* Material optimizations */}
        {ps.material_optimizations.length > 0 && (
          <Section
            id="material"
            title="Material Optimization"
            badge={`${ps.material_optimizations[0].cost_reduction_percent.toFixed(0)}% potential savings`}
            badgeColor="bg-orange-500/10 text-orange-400 border-orange-500/20"
          >
            <div className="mt-3 space-y-3">
              {ps.material_optimizations.map((m, i) => (
                <div key={i} className="bg-slate-800/60 rounded-xl p-3">
                  <div className="flex items-center justify-between mb-1.5">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-700 text-slate-400 border border-slate-600">
                        {m.current_material}
                      </span>
                      <svg className="w-3 h-3 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                      </svg>
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-orange-500/10 text-orange-400 border border-orange-500/20">
                        {m.suggested_material}
                      </span>
                    </div>
                    <span className="text-xs font-bold text-orange-400">-{m.cost_reduction_percent.toFixed(0)}%</span>
                  </div>
                  <p className="text-[11px] text-slate-300 leading-relaxed mb-2">{m.rationale}</p>
                  <div className="flex gap-1.5 items-start">
                    <span className="mt-0.5 flex-shrink-0 text-amber-400 text-xs">⚠</span>
                    <p className="text-[11px] text-amber-300/70 leading-relaxed">{m.risks}</p>
                  </div>
                </div>
              ))}
            </div>
          </Section>
        )}

      </div>
    </div>
  )
}
