import { useState } from 'react'

async function doExport(endpoint, router, exportType, companyName) {
  const resp = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      router,
      export_type: exportType,
      company_name: companyName,
    }),
  })
  if (!resp.ok) throw new Error(`Export failed: ${resp.statusText}`)

  const blob = await resp.blob()
  const disposition = resp.headers.get('content-disposition') || ''
  const match = disposition.match(/filename=(.+)/)
  const filename = match ? match[1] : `export_${Date.now()}`

  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export default function ExportPanel({ baselineRouter, optimizedRouter, companyName = 'Manufacturing Corp' }) {
  const [exporting, setExporting] = useState(null)

  const handleExport = async (type) => {
    setExporting(type)
    try {
      const router = type.includes('optimized') ? optimizedRouter : baselineRouter
      const exportType = type.includes('optimized') ? 'optimized' : 'standard'

      if (type.includes('pdf')) {
        await doExport('/api/export/pdf', router, exportType, companyName)
      } else if (type.includes('csv')) {
        await doExport('/api/export/csv', router, exportType, companyName)
      } else if (type.includes('sap')) {
        await doExport('/api/export/sap-json', router, exportType, companyName)
      }
    } catch (err) {
      alert(err.message)
    } finally {
      setExporting(null)
    }
  }

  const ExportButton = ({ type, label, icon }) => (
    <button
      onClick={() => handleExport(type)}
      disabled={exporting === type}
      className="flex items-center gap-2 px-4 py-2.5 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-xl text-sm font-medium text-white transition-colors disabled:opacity-50"
    >
      {exporting === type ? (
        <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
          <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" className="opacity-25" />
          <path d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" fill="currentColor" className="opacity-75" />
        </svg>
      ) : (
        <span>{icon}</span>
      )}
      {label}
    </button>
  )

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
      <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">Export</h3>
      <div className="flex flex-wrap gap-3">
        <ExportButton type="standard-pdf" label="Standard PDF" icon="&#128196;" />
        <ExportButton type="optimized-pdf" label="Optimized PDF" icon="&#128196;" />
        <ExportButton type="standard-csv" label="CSV" icon="&#128202;" />
        <ExportButton type="optimized-sap" label="SAP JSON" icon="&#128268;" />
      </div>
    </div>
  )
}
