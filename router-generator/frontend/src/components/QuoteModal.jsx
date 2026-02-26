import { useState } from 'react'
import API_URL from '../config'

const DEFAULT_QTY_BREAKS = '1, 10, 50, 100, 500'

export default function QuoteModal({ router, onClose }) {
  const [customerName, setCustomerName] = useState('')
  const [customerContact, setCustomerContact] = useState('')
  const [qtyBreaksStr, setQtyBreaksStr] = useState(DEFAULT_QTY_BREAKS)
  const [leadTime, setLeadTime] = useState(14)
  const [validDays, setValidDays] = useState(30)
  const [notes, setNotes] = useState('')
  const [companyName, setCompanyName] = useState('Manufacturing Corp')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const parseQtyBreaks = () => {
    return qtyBreaksStr
      .split(/[,\s]+/)
      .map(s => parseInt(s.trim()))
      .filter(n => !isNaN(n) && n > 0)
  }

  const handleGenerate = async () => {
    const qty_breaks = parseQtyBreaks()
    if (qty_breaks.length === 0) {
      setError('Enter at least one quantity.')
      return
    }
    setLoading(true)
    setError(null)
    try {
      const resp = await fetch(`${API_URL}/api/export/quote-pdf`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          router,
          company_name: companyName,
          customer_name: customerName,
          customer_contact: customerContact,
          qty_breaks,
          lead_time_days: leadTime,
          valid_days: validDays,
          notes,
        }),
      })
      if (!resp.ok) throw new Error('Failed to generate quote')
      const blob = await resp.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `quote_${router.part_number || 'part'}.pdf`
      a.click()
      URL.revokeObjectURL(url)
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/80 backdrop-blur-sm p-4"
         onClick={onClose}>
      <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-lg overflow-hidden"
           onClick={e => e.stopPropagation()}>
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-700">
          <div>
            <h2 className="text-sm font-semibold text-white">Generate Customer Quote</h2>
            <p className="text-xs text-slate-500 mt-0.5">{router.part_number} Rev {router.revision_level}</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white transition-colors">
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Form */}
        <div className="p-5 space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Your Company Name</label>
              <input value={companyName} onChange={e => setCompanyName(e.target.value)}
                     className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Customer Name</label>
              <input value={customerName} onChange={e => setCustomerName(e.target.value)}
                     placeholder="Acme Corp"
                     className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Customer Contact</label>
            <input value={customerContact} onChange={e => setCustomerContact(e.target.value)}
                   placeholder="Jane Smith / jane@acme.com"
                   className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Quantity Breaks (comma separated)</label>
            <input value={qtyBreaksStr} onChange={e => setQtyBreaksStr(e.target.value)}
                   className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Lead Time (days)</label>
              <input type="number" value={leadTime} min={1}
                     onChange={e => setLeadTime(parseInt(e.target.value) || 14)}
                     className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">Quote Valid (days)</label>
              <input type="number" value={validDays} min={1}
                     onChange={e => setValidDays(parseInt(e.target.value) || 30)}
                     className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Additional Notes</label>
            <textarea value={notes} onChange={e => setNotes(e.target.value)} rows={2}
                      placeholder="Any special terms, exclusions, or notes..."
                      className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm resize-none focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>

          {error && <p className="text-xs text-red-400">{error}</p>}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-3 px-5 py-4 border-t border-slate-700">
          <button onClick={onClose}
                  className="px-4 py-2 rounded-lg text-sm text-slate-400 hover:text-white border border-slate-700 hover:border-slate-500 transition-colors">
            Cancel
          </button>
          <button onClick={handleGenerate} disabled={loading}
                  className="px-4 py-2 rounded-lg text-sm text-white font-medium bg-blue-600 hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed transition-colors flex items-center gap-2">
            {loading ? (
              <><div className="w-3.5 h-3.5 border border-white/30 border-t-white rounded-full animate-spin" />Generating...</>
            ) : (
              <><svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
              </svg>Download Quote PDF</>
            )}
          </button>
        </div>
      </div>
    </div>
  )
}
