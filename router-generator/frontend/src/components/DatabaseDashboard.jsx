import { useState, useEffect } from 'react'
import API_URL from '../config'

function SimilarPartsPanel({ sessionId }) {
  const [similar, setSimilar] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    fetch(`${API_URL}/api/kb/similar/${sessionId}`)
      .then(r => r.json())
      .then(d => { setSimilar(d.similar || []); setLoading(false) })
      .catch(() => setLoading(false))
  }, [sessionId])

  if (loading) return <p className="text-xs text-slate-500 py-2">Searching knowledge base...</p>
  if (similar.length === 0) return <p className="text-xs text-slate-500 py-2">No similar parts found in knowledge base yet.</p>

  return (
    <div className="space-y-2">
      {similar.map((entry, i) => (
        <div key={i} className="flex items-center justify-between px-3 py-2.5 bg-slate-800 rounded-lg border border-slate-700">
          <div>
            <p className="text-xs font-semibold text-white">{entry.part_number} <span className="text-slate-500 font-normal">Rev {entry.revision_level}</span></p>
            <p className="text-[10px] text-slate-400">{entry.material_spec} · {entry.num_operations} ops · ${entry.per_piece_cost?.toFixed(2)}/pc</p>
          </div>
          <span className={`text-sm font-bold ${entry.similarity_pct >= 70 ? 'text-green-400' : entry.similarity_pct >= 40 ? 'text-yellow-400' : 'text-slate-500'}`}>
            {entry.similarity_pct}%
          </span>
        </div>
      ))}
    </div>
  )
}

export default function DatabaseDashboard({ sessionId, result, onBack }) {
  const [entries, setEntries] = useState([])
  const [stats, setStats] = useState(null)
  const [saving, setSaving] = useState(false)
  const [savedMsg, setSavedMsg] = useState(null)
  const [tab, setTab] = useState('library') // library | similar | rules
  const [rules, setRules] = useState(null)
  const [rulesSaving, setRulesSaving] = useState(false)
  const [rulesSaved, setRulesSaved] = useState(false)

  const loadData = () => {
    fetch(`${API_URL}/api/kb/all`)
      .then(r => r.json())
      .then(d => { setEntries(d.entries || []); setStats(d.stats) })
      .catch(() => {})
  }

  const loadRules = () => {
    fetch(`${API_URL}/api/rules`)
      .then(r => r.json())
      .then(d => setRules(d))
      .catch(() => {})
  }

  useEffect(() => { loadData(); loadRules() }, [])

  const handleSave = async () => {
    if (!sessionId) return
    setSaving(true)
    setSavedMsg(null)
    try {
      const resp = await fetch(`${API_URL}/api/kb/save?session_id=${sessionId}&company_name=${encodeURIComponent(result?.extraction_summary?.material_spec || '')}`, {
        method: 'POST',
      })
      if (!resp.ok) throw new Error('Failed to save')
      setSavedMsg('Router saved to knowledge base.')
      loadData()
    } catch (err) {
      setSavedMsg('Error: ' + err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (partNumber, rev) => {
    await fetch(`${API_URL}/api/kb/delete?part_number=${encodeURIComponent(partNumber)}&revision_level=${encodeURIComponent(rev)}`, {
      method: 'DELETE',
    })
    loadData()
  }

  const handleSaveRules = async () => {
    setRulesSaving(true)
    try {
      await fetch(`${API_URL}/api/rules`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(rules),
      })
      setRulesSaved(true)
      setTimeout(() => setRulesSaved(false), 2000)
    } catch {}
    setRulesSaving(false)
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-white">Company Knowledge Base</h2>
          <p className="text-sm text-slate-400 mt-0.5">Historical routers, similar parts, and shop rules</p>
        </div>
        <div className="flex items-center gap-3">
          {sessionId && (
            <button onClick={handleSave} disabled={saving}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-green-600 hover:bg-green-500 disabled:opacity-50 text-sm text-white font-medium transition-colors">
              {saving ? 'Saving...' : 'Save Current Router'}
            </button>
          )}
          {savedMsg && <span className="text-xs text-green-400">{savedMsg}</span>}
        </div>
      </div>

      {/* Stats row */}
      {stats && (
        <div className="grid grid-cols-3 gap-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <p className="text-xs text-slate-500 mb-1">Parts in Library</p>
            <p className="text-2xl font-bold text-white">{stats.total_parts}</p>
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <p className="text-xs text-slate-500 mb-1">Avg Cost / Piece</p>
            <p className="text-2xl font-bold text-white">${stats.avg_cost?.toFixed(2)}</p>
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <p className="text-xs text-slate-500 mb-1">Materials</p>
            <p className="text-sm font-medium text-white leading-relaxed">{stats.materials?.slice(0, 3).join(', ') || '—'}</p>
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 bg-slate-800 rounded-lg p-1 w-fit">
        {[['library', 'Part Library'], ['similar', 'Similar Parts'], ['rules', 'Shop Rules']].map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
                  className={`px-4 py-1.5 rounded-md text-xs font-medium transition-colors ${
                    tab === key ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}>
            {label}
          </button>
        ))}
      </div>

      {/* Library tab */}
      {tab === 'library' && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
          {entries.length === 0 ? (
            <div className="p-8 text-center">
              <p className="text-slate-400 text-sm">No routers saved yet.</p>
              <p className="text-slate-500 text-xs mt-1">Analyze a drawing and click "Save Current Router" to add it to the library.</p>
            </div>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-800">
                  {['Part Number', 'Rev', 'Material', 'Ops', '$/pc', 'Saved', ''].map(h => (
                    <th key={h} className="px-4 py-3 text-left text-[10px] font-bold uppercase tracking-wider text-slate-500">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {entries.map((e, i) => (
                  <tr key={i} className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors">
                    <td className="px-4 py-3 font-mono font-semibold text-white">{e.part_number}</td>
                    <td className="px-4 py-3 text-slate-400">{e.revision_level}</td>
                    <td className="px-4 py-3 text-slate-300 max-w-[180px] truncate">{e.material_spec}</td>
                    <td className="px-4 py-3 text-slate-400">{e.num_operations}</td>
                    <td className="px-4 py-3 text-green-400 font-mono">${e.per_piece_cost?.toFixed(2)}</td>
                    <td className="px-4 py-3 text-slate-500">{e.saved_at ? new Date(e.saved_at).toLocaleDateString() : '—'}</td>
                    <td className="px-4 py-3">
                      <button onClick={() => handleDelete(e.part_number, e.revision_level)}
                              className="text-slate-600 hover:text-red-400 transition-colors">
                        <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                        </svg>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {/* Similar Parts tab */}
      {tab === 'similar' && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3">Parts Similar to Current Drawing</h3>
          {sessionId ? (
            <SimilarPartsPanel sessionId={sessionId} />
          ) : (
            <p className="text-xs text-slate-500">Analyze a drawing first to find similar historical parts.</p>
          )}
        </div>
      )}

      {/* Shop Rules tab */}
      {tab === 'rules' && rules && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
          <h3 className="text-sm font-semibold text-white">Shop-Specific Rules</h3>
          <p className="text-xs text-slate-500">These rules are applied to every generated router automatically.</p>

          <div className="space-y-3">
            <div className="flex items-center justify-between py-2 border-b border-slate-800">
              <div>
                <p className="text-xs font-medium text-slate-300">Minimum Setup Time (min)</p>
                <p className="text-[10px] text-slate-500">Any op with setup below this will be bumped up</p>
              </div>
              <input type="number" min="0" value={rules.min_setup_minutes || 0}
                     onChange={e => setRules(r => ({ ...r, min_setup_minutes: parseInt(e.target.value) || 0 }))}
                     className="w-20 px-2 py-1 bg-slate-800 border border-slate-700 rounded text-white text-sm text-right focus:outline-none focus:ring-1 focus:ring-blue-500" />
            </div>

            <div className="flex items-center justify-between py-2 border-b border-slate-800">
              <div>
                <p className="text-xs font-medium text-slate-300">Price Markup %</p>
                <p className="text-[10px] text-slate-500">Applied to all op costs (e.g. 25 = 25% markup)</p>
              </div>
              <input type="number" min="0" max="200" value={rules.markup_percent || 0}
                     onChange={e => setRules(r => ({ ...r, markup_percent: parseFloat(e.target.value) || 0 }))}
                     className="w-20 px-2 py-1 bg-slate-800 border border-slate-700 rounded text-white text-sm text-right focus:outline-none focus:ring-1 focus:ring-blue-500" />
            </div>

            <div className="flex items-center justify-between py-2 border-b border-slate-800">
              <div>
                <p className="text-xs font-medium text-slate-300">Always add deburr after milling</p>
                <p className="text-[10px] text-slate-500">Inserts DEBURR_MANUAL op if not present</p>
              </div>
              <button onClick={() => setRules(r => ({ ...r, always_add_deburr_after_milling: !r.always_add_deburr_after_milling }))}
                      className={`w-10 h-5 rounded-full transition-colors relative ${rules.always_add_deburr_after_milling ? 'bg-blue-600' : 'bg-slate-700'}`}>
                <span className={`absolute top-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform ${rules.always_add_deburr_after_milling ? 'translate-x-5' : 'translate-x-0.5'}`} />
              </button>
            </div>

            <div className="flex items-center justify-between py-2">
              <div>
                <p className="text-xs font-medium text-slate-300">Always add final inspection</p>
                <p className="text-[10px] text-slate-500">Appends INSPECT_MANUAL op if none present</p>
              </div>
              <button onClick={() => setRules(r => ({ ...r, always_add_final_inspection: !r.always_add_final_inspection }))}
                      className={`w-10 h-5 rounded-full transition-colors relative ${rules.always_add_final_inspection ? 'bg-blue-600' : 'bg-slate-700'}`}>
                <span className={`absolute top-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform ${rules.always_add_final_inspection ? 'translate-x-5' : 'translate-x-0.5'}`} />
              </button>
            </div>
          </div>

          <button onClick={handleSaveRules} disabled={rulesSaving}
                  className="mt-2 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-sm text-white font-medium transition-colors">
            {rulesSaved ? 'Saved!' : rulesSaving ? 'Saving...' : 'Save Rules'}
          </button>
        </div>
      )}
    </div>
  )
}
