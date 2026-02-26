import { useState, useRef, useEffect } from 'react'
import API_URL from '../config'

const CONFIDENCE_COLORS = {
  high:   { pin: 'bg-green-500 border-green-400',  ring: 'ring-green-500/30', text: 'text-green-400' },
  review: { pin: 'bg-yellow-500 border-yellow-400', ring: 'ring-yellow-500/30', text: 'text-yellow-400' },
  low:    { pin: 'bg-red-500 border-red-400',       ring: 'ring-red-500/30',   text: 'text-red-400'   },
}

function confidenceTier(score) {
  if (score >= 90) return 'high'
  if (score >= 60) return 'review'
  return 'low'
}

// Match a feature ID (e.g. "F001") to an operation from the router
function findLinkedOp(featureId, operations) {
  if (!featureId || !operations) return null
  const id = featureId.toUpperCase()
  return operations.find(op =>
    op.description?.toUpperCase().includes(id) ||
    op.drawing_ref?.toUpperCase().includes(id) ||
    op.confidence_rationale?.toUpperCase().includes(id)
  ) || null
}

function PinPopup({ feature, linkedOp, onClose }) {
  const tier = linkedOp ? confidenceTier(linkedOp.confidence_score) : 'review'
  const colors = CONFIDENCE_COLORS[tier]

  const parseRationale = (raw) => {
    if (!raw) return { why: [], warnings: [], positives: [] }
    const why = [], warnings = [], positives = []
    for (const line of raw.split('\n')) {
      const t = line.trim()
      if (!t) continue
      if (t.startsWith('WHY:')) why.push(t.slice(4).trim())
      else if (t.startsWith('WARN:')) warnings.push(t.slice(5).trim())
      else if (t.startsWith('GOOD:')) positives.push(t.slice(5).trim())
      else why.push(t)
    }
    return { why, warnings, positives }
  }

  const { why, warnings, positives } = parseRationale(linkedOp?.confidence_rationale)

  return (
    <div className="absolute z-50 w-80 bg-slate-900 border border-slate-700 rounded-xl shadow-2xl shadow-black/60 overflow-hidden"
         style={{ pointerEvents: 'all' }}>

      {/* Header */}
      <div className="flex items-start justify-between px-4 pt-3 pb-2 border-b border-slate-800">
        <div>
          <div className="flex items-center gap-2 mb-0.5">
            <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">{feature.id}</span>
            <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] border border-slate-700">
              {feature.type?.replace(/_/g, ' ')}
            </span>
          </div>
          {feature.tolerance && (
            <p className="text-xs text-slate-500 font-mono">tol: {feature.tolerance}</p>
          )}
        </div>
        <button onClick={onClose} className="text-slate-500 hover:text-white ml-2 flex-shrink-0 mt-0.5">
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>

      {/* Feature info */}
      {feature.process_implication && (
        <div className="px-4 py-2 border-b border-slate-800">
          <p className="text-[11px] text-slate-400 leading-relaxed">{feature.process_implication}</p>
        </div>
      )}

      {/* Linked operation */}
      {linkedOp ? (
        <div className="px-4 py-3">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[10px] font-bold uppercase tracking-widest text-slate-500">Linked Operation</span>
            <span className={`text-xl font-black font-mono ${colors.text}`}>{linkedOp.confidence_score}</span>
          </div>

          <p className="text-xs font-semibold text-white mb-1">
            {linkedOp.op_number} — {linkedOp.work_center?.replace(/_/g, ' ')}
          </p>

          {/* Confidence bar */}
          <div className="w-full bg-slate-800 rounded-full h-1 mb-3">
            <div
              className={`h-1 rounded-full ${tier === 'high' ? 'bg-green-500' : tier === 'review' ? 'bg-yellow-500' : 'bg-red-500'}`}
              style={{ width: `${linkedOp.confidence_score}%` }}
            />
          </div>

          {/* Rationale */}
          <div className="space-y-1.5">
            {why.map((item, i) => (
              <div key={i} className="flex gap-2">
                <span className="flex-shrink-0 mt-0.5 w-3.5 h-3.5 rounded-full bg-slate-700 flex items-center justify-center">
                  <svg className="w-2 h-2 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                </span>
                <p className="text-[11px] text-slate-400 leading-relaxed">{item}</p>
              </div>
            ))}
            {warnings.map((item, i) => (
              <div key={i} className="flex gap-2">
                <span className="flex-shrink-0 mt-0.5 w-3.5 h-3.5 rounded-full bg-amber-500/20 flex items-center justify-center">
                  <svg className="w-2 h-2 text-amber-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                  </svg>
                </span>
                <p className="text-[11px] text-amber-300/80 leading-relaxed">{item}</p>
              </div>
            ))}
            {positives.map((item, i) => (
              <div key={i} className="flex gap-2">
                <span className="flex-shrink-0 mt-0.5 w-3.5 h-3.5 rounded-full bg-green-500/20 flex items-center justify-center">
                  <svg className="w-2 h-2 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                  </svg>
                </span>
                <p className="text-[11px] text-green-300/80 leading-relaxed">{item}</p>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="px-4 py-3">
          <p className="text-[11px] text-slate-500 italic">No operation directly references this feature ID.</p>
        </div>
      )}
    </div>
  )
}

function DrawingPreviewModal({ label, url, downloadName, onClose }) {
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState(false)

  return (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/85 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="relative bg-slate-900 border border-slate-700 rounded-2xl overflow-hidden flex flex-col"
        style={{ maxWidth: '90vw', maxHeight: '90vh', width: '100%' }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal header */}
        <div className="flex items-center justify-between px-5 py-3 border-b border-slate-700 flex-shrink-0">
          <h3 className="text-sm font-semibold text-white">{label}</h3>
          <div className="flex items-center gap-3">
            <a
              href={url}
              download={downloadName}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-xs text-white font-medium transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
              </svg>
              Download
            </a>
            <button onClick={onClose} className="text-slate-400 hover:text-white transition-colors">
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
        </div>

        {/* Image area */}
        <div className="overflow-auto flex-1 bg-slate-950 flex items-center justify-center min-h-0">
          {!loaded && !error && (
            <div className="flex flex-col items-center gap-3 py-16">
              <div className="w-8 h-8 border-2 border-slate-600 border-t-blue-400 rounded-full animate-spin" />
              <p className="text-xs text-slate-500">Generating preview...</p>
            </div>
          )}
          {error && (
            <div className="py-16 text-center">
              <p className="text-sm text-red-400">Failed to load preview.</p>
              <p className="text-xs text-slate-500 mt-1">Check that the backend is running.</p>
            </div>
          )}
          <img
            src={url}
            alt={label}
            className={`w-full h-auto block transition-opacity duration-300 ${loaded ? 'opacity-100' : 'opacity-0 absolute'}`}
            onLoad={() => setLoaded(true)}
            onError={() => { setError(true); setLoaded(false) }}
          />
        </div>
      </div>
    </div>
  )
}

export default function DrawingViewer({ sessionId, features, uncertaintyFlags, operations }) {
  const [imgSize, setImgSize] = useState({ w: 1, h: 1 })
  const [activePin, setActivePin] = useState(null) // { feature, linkedOp, pinX, pinY }
  const [preview, setPreview] = useState(null) // { label, url, downloadName } | null
  const imgRef = useRef(null)
  const containerRef = useRef(null)

  const drawingUrl = `${API_URL}/api/drawing/${sessionId}`

  useEffect(() => {
    const updateSize = () => {
      if (imgRef.current) {
        setImgSize({ w: imgRef.current.offsetWidth, h: imgRef.current.offsetHeight })
      }
    }
    const img = imgRef.current
    if (img) {
      img.addEventListener('load', updateSize)
      updateSize()
    }
    window.addEventListener('resize', updateSize)
    return () => {
      window.removeEventListener('resize', updateSize)
      img?.removeEventListener('load', updateSize)
    }
  }, [sessionId])

  const handlePinClick = (e, feature) => {
    e.stopPropagation()
    const linkedOp = findLinkedOp(feature.id, operations)
    const pinX = (feature.zone_region?.x_pct ?? 0.5) * imgSize.w
    const pinY = (feature.zone_region?.y_pct ?? 0.5) * imgSize.h

    if (activePin?.feature?.id === feature.id) {
      setActivePin(null)
      return
    }
    setActivePin({ feature, linkedOp, pinX, pinY })
  }

  const closePopup = () => setActivePin(null)

  if (!sessionId) return null

  return (
    <>
      <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">Drawing Review</h3>
          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-500">Click any pin to see AI reasoning</span>
            <button
              onClick={() => setPreview({
                label: 'Annotated Drawing',
                url: `${API_URL}/api/annotated-drawing/${sessionId}`,
                downloadName: `annotated_${sessionId.slice(0, 8)}.png`,
              })}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-300 hover:text-white transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
              </svg>
              View Annotated
            </button>
            <button
              onClick={() => setPreview({
                label: 'Redline Markup — Proposed Changes',
                url: `${API_URL}/api/redline-drawing/${sessionId}`,
                downloadName: `redline_${sessionId.slice(0, 8)}.png`,
              })}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-red-900/40 hover:bg-red-900/60 border border-red-700/50 text-xs text-red-400 hover:text-red-300 transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
              </svg>
              View Redline
            </button>
          </div>
        </div>

        <div
          ref={containerRef}
          className="relative w-full overflow-hidden bg-slate-950 cursor-default select-none"
          onClick={closePopup}
        >
          {/* Drawing image */}
          <img
            ref={imgRef}
            src={drawingUrl}
            alt="Engineering drawing"
            className="w-full h-auto block"
            onLoad={() => {
              if (imgRef.current) {
                setImgSize({ w: imgRef.current.offsetWidth, h: imgRef.current.offsetHeight })
              }
            }}
          />

          {/* Feature pins */}
          {features?.map((feature) => {
            if (!feature.zone_region) return null
            const linkedOp = findLinkedOp(feature.id, operations)
            const tier = linkedOp ? confidenceTier(linkedOp.confidence_score) : 'review'
            const colors = CONFIDENCE_COLORS[tier]
            const x = (feature.zone_region.x_pct ?? 0.5) * 100
            const y = (feature.zone_region.y_pct ?? 0.5) * 100
            const isActive = activePin?.feature?.id === feature.id

            return (
              <button
                key={feature.id}
                className={`absolute -translate-x-1/2 -translate-y-1/2 z-10 group`}
                style={{ left: `${x}%`, top: `${y}%` }}
                onClick={(e) => handlePinClick(e, feature)}
              >
                {/* Pulse ring when active */}
                {isActive && (
                  <span className={`absolute inset-0 rounded-full ${colors.pin} opacity-30 animate-ping`} />
                )}
                {/* Pin dot */}
                <span className={`
                  relative flex items-center justify-center
                  w-6 h-6 rounded-full border-2 text-white
                  text-[9px] font-bold shadow-lg
                  transition-transform duration-150
                  ${colors.pin}
                  ${isActive ? 'scale-125 ring-4 ' + colors.ring : 'group-hover:scale-110'}
                `}>
                  {feature.id?.replace('F', '')}
                </span>
              </button>
            )
          })}

          {/* Uncertainty flag pins (red diamond shape) */}
          {uncertaintyFlags?.map((flag, i) => {
            // Uncertainty flags don't have coordinates — spread them along the bottom
            const x = 10 + (i / Math.max(uncertaintyFlags.length, 1)) * 80
            const y = 95
            return (
              <button
                key={`uf-${i}`}
                className="absolute -translate-x-1/2 -translate-y-1/2 z-10 group"
                style={{ left: `${x}%`, top: `${y}%` }}
                onClick={(e) => {
                  e.stopPropagation()
                  setActivePin({
                    feature: {
                      id: `Flag ${i + 1}`,
                      type: flag.type,
                      process_implication: flag.description,
                      zone_region: { x_pct: x / 100, y_pct: y / 100 },
                    },
                    linkedOp: null,
                    pinX: (x / 100) * imgSize.w,
                    pinY: (y / 100) * imgSize.h,
                  })
                }}
              >
                <span className="relative flex items-center justify-center w-6 h-6 rounded-sm rotate-45 bg-red-500 border-2 border-red-400 shadow-lg group-hover:scale-110 transition-transform">
                  <span className="-rotate-45 text-white text-[8px] font-bold">!</span>
                </span>
              </button>
            )
          })}

          {/* Popup — positioned near the clicked pin */}
          {activePin && (
            <div
              className="absolute z-50"
              style={{
                left: Math.min(activePin.pinX + 16, imgSize.w - 330),
                top: Math.max(activePin.pinY - 40, 8),
              }}
              onClick={(e) => e.stopPropagation()}
            >
              <PinPopup
                feature={activePin.feature}
                linkedOp={activePin.linkedOp}
                onClose={closePopup}
              />
            </div>
          )}
        </div>
      </div>

      {/* Preview modal */}
      {preview && (
        <DrawingPreviewModal
          label={preview.label}
          url={preview.url}
          downloadName={preview.downloadName}
          onClose={() => setPreview(null)}
        />
      )}
    </>
  )
}
