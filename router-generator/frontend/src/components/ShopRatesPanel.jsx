import { useState } from 'react'

const WORK_CENTERS = [
  { key: 'CNC_MILL_3AXIS',      label: '3-Axis CNC Mill',      default: 75 },
  { key: 'CNC_MILL_5AXIS',      label: '5-Axis CNC Mill',      default: 145 },
  { key: 'CNC_LATHE',           label: 'CNC Lathe',            default: 65 },
  { key: 'CNC_MILL_TURN',       label: 'Mill-Turn',            default: 120 },
  { key: 'SURFACE_GRINDER',     label: 'Surface Grinder',      default: 80 },
  { key: 'CYLINDRICAL_GRINDER', label: 'Cylindrical Grinder',  default: 95 },
  { key: 'EDM_WIRE',            label: 'EDM Wire',             default: 60 },
  { key: 'EDM_SINKER',          label: 'EDM Sinker',           default: 70 },
  { key: 'WELDER_GTAW',         label: 'GTAW Welder',          default: 55 },
  { key: 'INSPECT_CMM',         label: 'CMM Inspection',       default: 120 },
  { key: 'DEBURR_MANUAL',       label: 'Deburr Manual',        default: 35 },
  { key: 'MANUAL_LATHE',        label: 'Manual Lathe',         default: 35 },
  { key: 'MANUAL_MILL',         label: 'Manual Mill',          default: 40 },
]

export default function ShopRatesPanel({ rates, onChange }) {
  const [open, setOpen] = useState(false)

  const handleRate = (key, val) => {
    const num = parseFloat(val)
    onChange({ ...rates, [key]: isNaN(num) ? undefined : num })
  }

  const reset = () => onChange({})

  const overrideCount = Object.keys(rates).filter(k => rates[k] != null).length

  return (
    <div className="mt-4 border border-slate-700 rounded-xl overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-4 py-3 bg-slate-800 hover:bg-slate-750 transition-colors text-left"
      >
        <div className="flex items-center gap-2">
          <svg className="w-4 h-4 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4" />
          </svg>
          <span className="text-sm font-medium text-slate-300">Shop Rates</span>
          {overrideCount > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-blue-600 text-white text-[10px] font-bold">
              {overrideCount} override{overrideCount > 1 ? 's' : ''}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-slate-500">Customize $/hr per work center</span>
          <svg className={`w-4 h-4 text-slate-500 transition-transform ${open ? 'rotate-180' : ''}`}
               fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
          </svg>
        </div>
      </button>

      {open && (
        <div className="bg-slate-900 p-4">
          <p className="text-xs text-slate-500 mb-3">
            Leave blank to use system defaults. Enter your shop's actual machine hourly rates.
          </p>
          <div className="grid grid-cols-2 gap-x-6 gap-y-2">
            {WORK_CENTERS.map(wc => (
              <div key={wc.key} className="flex items-center justify-between gap-2">
                <label className="text-xs text-slate-400 flex-1">{wc.label}</label>
                <div className="relative flex items-center">
                  <span className="absolute left-2 text-slate-500 text-xs">$</span>
                  <input
                    type="number"
                    min="0"
                    step="5"
                    placeholder={wc.default}
                    value={rates[wc.key] ?? ''}
                    onChange={e => handleRate(wc.key, e.target.value)}
                    className="w-20 pl-5 pr-2 py-1 bg-slate-800 border border-slate-700 rounded text-white text-xs focus:outline-none focus:ring-1 focus:ring-blue-500"
                  />
                </div>
              </div>
            ))}
          </div>
          {overrideCount > 0 && (
            <button
              type="button"
              onClick={reset}
              className="mt-3 text-xs text-slate-500 hover:text-red-400 transition-colors"
            >
              Reset all to defaults
            </button>
          )}
        </div>
      )}
    </div>
  )
}
