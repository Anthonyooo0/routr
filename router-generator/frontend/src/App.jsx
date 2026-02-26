import { useState } from 'react'
import useRouterGeneration from './hooks/useRouterGeneration'
import UploadScreen from './components/UploadScreen'
import RouterTable from './components/RouterTable'
import ComparisonView from './components/ComparisonView'
import DatabaseDashboard from './components/DatabaseDashboard'

export default function App() {
  const gen = useRouterGeneration()
  const [screen, setScreen] = useState('upload') // upload | review | comparison | kb

  const handleGenerate = async (file, batchSize, companyName, shopRates) => {
    await gen.generate(file, batchSize, companyName, shopRates)
    setScreen('review')
  }

  const handleDemo = async () => {
    await gen.loadDemo()
    setScreen('review')
  }

  const handleReset = () => {
    gen.reset()
    setScreen('upload')
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Header */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur-sm sticky top-0 z-50">
        <div className="max-w-[1400px] mx-auto px-6 py-3 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-500 to-cyan-400 flex items-center justify-center font-bold text-sm">
              R
            </div>
            <div>
              <h1 className="text-sm font-semibold text-white">AI Manufacturing Router Generator</h1>
              <p className="text-xs text-slate-400">Powered by Google Gemini</p>
            </div>
          </div>
          <div className="flex items-center gap-4">
            <nav className="flex gap-1 bg-slate-800 rounded-lg p-1">
              {gen.state === 'done' && (
                <>
                  <button
                    onClick={() => setScreen('review')}
                    className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                      screen === 'review' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    Router Review
                  </button>
                  <button
                    onClick={() => setScreen('comparison')}
                    className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                      screen === 'comparison' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    Optimization
                  </button>
                </>
              )}
              <button
                onClick={() => setScreen('kb')}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                  screen === 'kb' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Knowledge Base
              </button>
            </nav>
            {gen.state === 'done' && (
              <button
                onClick={handleReset}
                className="px-3 py-1.5 text-xs font-medium text-slate-400 hover:text-white border border-slate-700 rounded-lg hover:border-slate-500 transition-colors"
              >
                New Analysis
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-[1400px] mx-auto px-6 py-6">
        {screen !== 'kb' && (gen.state === 'idle' || gen.state === 'processing' || gen.state === 'error') && (
          <UploadScreen
            onGenerate={handleGenerate}
            onDemo={handleDemo}
            state={gen.state}
            currentStep={gen.currentStep}
            steps={gen.steps}
            elapsed={gen.elapsed}
            error={gen.error}
            onReset={handleReset}
          />
        )}

        {gen.state === 'done' && screen === 'review' && (
          <RouterTable
            result={gen.result}
            onViewOptimization={() => setScreen('comparison')}
          />
        )}

        {gen.state === 'done' && screen === 'comparison' && (
          <ComparisonView result={gen.result} />
        )}

        {(gen.state === 'done' || gen.state === 'idle') && screen === 'kb' && (
          <DatabaseDashboard
            sessionId={gen.result?.drawing_session_id}
            result={gen.result}
          />
        )}
      </main>
    </div>
  )
}
