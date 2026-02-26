import { useState, useRef, useCallback } from 'react'
import ShopRatesPanel from './ShopRatesPanel'

export default function UploadScreen({ onGenerate, onDemo, state, currentStep, steps, elapsed, error, onReset }) {
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [batchSize, setBatchSize] = useState(50)
  const [companyName, setCompanyName] = useState('Manufacturing Corp')
  const [dragActive, setDragActive] = useState(false)
  const [shopRates, setShopRates] = useState({})
  const inputRef = useRef(null)

  const handleFile = useCallback((f) => {
    if (!f) return
    setFile(f)
    if (f.type.startsWith('image/')) {
      const reader = new FileReader()
      reader.onload = (e) => setPreview(e.target.result)
      reader.readAsDataURL(f)
    } else {
      setPreview(null)
    }
  }, [])

  const handleDrop = useCallback((e) => {
    e.preventDefault()
    setDragActive(false)
    if (e.dataTransfer.files?.[0]) handleFile(e.dataTransfer.files[0])
  }, [handleFile])

  const handleSubmit = () => {
    if (!file) return
    onGenerate(file, batchSize, companyName, shopRates)
  }

  if (state === 'processing') {
    return (
      <div className="flex items-center justify-center min-h-[70vh]">
        <div className="w-full max-w-lg">
          <div className="text-center mb-8">
            <div className="inline-flex items-center gap-2 px-4 py-2 bg-blue-500/10 border border-blue-500/20 rounded-full mb-4">
              <div className="w-2 h-2 bg-blue-400 rounded-full animate-pulse" />
              <span className="text-blue-400 text-sm font-medium">Processing</span>
            </div>
            <h2 className="text-2xl font-bold text-white mb-2">Analyzing Drawing</h2>
            <div className="text-3xl font-mono font-bold text-cyan-400">{elapsed}s</div>
          </div>

          <div className="space-y-3">
            {steps.map((step, i) => (
              <div key={i} className="flex items-center gap-3">
                <div className={`w-6 h-6 rounded-full flex items-center justify-center flex-shrink-0 transition-all duration-300 ${
                  i < currentStep ? 'bg-green-500' :
                  i === currentStep ? 'bg-blue-500 animate-pulse' :
                  'bg-slate-700'
                }`}>
                  {i < currentStep ? (
                    <svg className="w-3.5 h-3.5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                    </svg>
                  ) : i === currentStep ? (
                    <div className="w-2 h-2 bg-white rounded-full" />
                  ) : (
                    <div className="w-2 h-2 bg-slate-500 rounded-full" />
                  )}
                </div>
                <span className={`text-sm transition-colors ${
                  i < currentStep ? 'text-green-400' :
                  i === currentStep ? 'text-white font-medium' :
                  'text-slate-500'
                }`}>
                  {step}
                </span>
              </div>
            ))}
          </div>

          <div className="mt-6 w-full bg-slate-800 rounded-full h-2">
            <div
              className="bg-gradient-to-r from-blue-500 to-cyan-400 h-2 rounded-full transition-all duration-500"
              style={{ width: `${((currentStep + 1) / steps.length) * 100}%` }}
            />
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex items-center justify-center min-h-[70vh]">
      <div className="w-full max-w-xl">
        <div className="text-center mb-8">
          <h2 className="text-3xl font-bold text-white mb-2">
            Generate Manufacturing Router
          </h2>
          <p className="text-slate-400">
            Upload an engineering drawing to generate a complete, cost-optimized manufacturing router in seconds
          </p>
        </div>

        {error && (
          <div className="mb-6 p-4 bg-red-500/10 border border-red-500/20 rounded-xl">
            <div className="flex items-center gap-2 mb-1">
              <svg className="w-4 h-4 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 16.5c-.77.833.192 2.5 1.732 2.5z" />
              </svg>
              <span className="text-red-400 text-sm font-medium">Error</span>
            </div>
            <p className="text-red-300 text-sm">{error}</p>
            <button onClick={onReset} className="mt-2 text-xs text-red-400 hover:text-red-300 underline">
              Try again
            </button>
          </div>
        )}

        {/* Drop Zone */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragActive(true) }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          className={`relative border-2 border-dashed rounded-2xl p-10 text-center cursor-pointer transition-all duration-200 ${
            dragActive ? 'border-blue-400 bg-blue-500/5' :
            file ? 'border-green-500/50 bg-green-500/5' :
            'border-slate-700 hover:border-slate-500 bg-slate-900/50'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".png,.jpg,.jpeg,.webp,.pdf"
            onChange={(e) => handleFile(e.target.files?.[0])}
            className="hidden"
          />

          {file ? (
            <div className="space-y-3">
              {preview && (
                <img src={preview} alt="Preview" className="mx-auto max-h-48 rounded-lg shadow-lg" />
              )}
              <div className="flex items-center justify-center gap-2">
                <svg className="w-5 h-5 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <span className="text-green-400 font-medium">{file.name}</span>
              </div>
              <p className="text-xs text-slate-500">{(file.size / 1024).toFixed(0)} KB &middot; Click to change</p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="mx-auto w-12 h-12 rounded-xl bg-slate-800 flex items-center justify-center">
                <svg className="w-6 h-6 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                </svg>
              </div>
              <div>
                <p className="text-white font-medium">Drop engineering drawing here</p>
                <p className="text-sm text-slate-400 mt-1">PNG, JPG, WEBP, or PDF &middot; Max 20MB</p>
              </div>
            </div>
          )}
        </div>

        {/* Settings */}
        <div className="grid grid-cols-2 gap-4 mt-6">
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Batch Size</label>
            <input
              type="number"
              value={batchSize}
              onChange={(e) => setBatchSize(Math.max(1, parseInt(e.target.value) || 1))}
              className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Company Name</label>
            <input
              type="text"
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              className="w-full px-3 py-2 bg-slate-800 border border-slate-700 rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>
        </div>

        {/* Shop Rates */}
        <ShopRatesPanel rates={shopRates} onChange={setShopRates} />

        {/* Generate Button */}
        <button
          onClick={handleSubmit}
          disabled={!file}
          className={`w-full mt-6 py-3.5 rounded-xl text-white font-semibold text-base transition-all duration-200 ${
            file
              ? 'bg-gradient-to-r from-blue-600 to-cyan-500 hover:from-blue-500 hover:to-cyan-400 shadow-lg shadow-blue-500/20'
              : 'bg-slate-800 text-slate-500 cursor-not-allowed'
          }`}
        >
          Generate Router
        </button>

        {/* Demo Button */}
        <button
          onClick={onDemo}
          className="w-full mt-3 py-2.5 rounded-xl text-slate-400 text-sm font-medium border border-slate-700 hover:border-slate-500 hover:text-white transition-all duration-200"
        >
          Load Demo (Z005002A017)
        </button>
      </div>
    </div>
  )
}
