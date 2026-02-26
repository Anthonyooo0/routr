import { useState, useRef, useCallback } from 'react'
import API_URL from '../config'

const STEPS = [
  'Reading drawing zones...',
  'Extracting GD&T & tolerances...',
  'Applying manufacturing sequencing rules...',
  'Calculating operation costs...',
  'Running cost optimization...',
  'Scoring confidence...',
]

export default function useRouterGeneration() {
  const [state, setState] = useState('idle') // idle | uploading | processing | done | error
  const [currentStep, setCurrentStep] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const timerRef = useRef(null)
  const stepTimerRef = useRef(null)

  const startTimer = useCallback(() => {
    const start = Date.now()
    timerRef.current = setInterval(() => {
      setElapsed(((Date.now() - start) / 1000).toFixed(1))
    }, 100)
  }, [])

  const stopTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current)
    if (stepTimerRef.current) clearInterval(stepTimerRef.current)
  }, [])

  const startStepAnimation = useCallback(() => {
    let step = 0
    setCurrentStep(0)
    // Progress through steps at ~intervals based on typical processing time
    const intervals = [1500, 3000, 4000, 3000, 2500, 2000]
    const advanceStep = () => {
      step++
      if (step < STEPS.length) {
        setCurrentStep(step)
        stepTimerRef.current = setTimeout(advanceStep, intervals[step] || 2000)
      }
    }
    stepTimerRef.current = setTimeout(advanceStep, intervals[0])
  }, [])

  const generate = useCallback(async (file, batchSize, companyName, shopRates = {}) => {
    setState('processing')
    setError(null)
    setResult(null)
    setElapsed(0)
    startTimer()
    startStepAnimation()

    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('batch_size', batchSize)
      formData.append('company_name', companyName)
      const cleanRates = Object.fromEntries(Object.entries(shopRates).filter(([, v]) => v != null && v !== ''))
      if (Object.keys(cleanRates).length > 0) {
        formData.append('shop_rates', JSON.stringify(cleanRates))
      }

      const resp = await fetch(`${API_URL}/api/analyze`, {
        method: 'POST',
        body: formData,
      })

      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({ detail: resp.statusText }))
        throw new Error(errData.detail || `Server error ${resp.status}`)
      }

      const data = await resp.json()
      stopTimer()
      setCurrentStep(STEPS.length - 1)
      setResult(data)
      setState('done')
    } catch (err) {
      stopTimer()
      setError(err.message)
      setState('error')
    }
  }, [startTimer, stopTimer, startStepAnimation])

  const loadDemo = useCallback(async () => {
    setState('processing')
    setError(null)
    setResult(null)
    setElapsed(0)
    startTimer()
    startStepAnimation()
    try {
      const resp = await fetch(`${API_URL}/api/demo`)
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({ detail: resp.statusText }))
        throw new Error(errData.detail || `Server error ${resp.status}`)
      }
      const data = await resp.json()
      stopTimer()
      setCurrentStep(STEPS.length - 1)
      setResult(data)
      setState('done')
    } catch (err) {
      stopTimer()
      setError(err.message)
      setState('error')
    }
  }, [startTimer, stopTimer, startStepAnimation])

  const reset = useCallback(() => {
    stopTimer()
    setState('idle')
    setCurrentStep(0)
    setElapsed(0)
    setResult(null)
    setError(null)
  }, [stopTimer])

  return {
    state,
    currentStep,
    steps: STEPS,
    elapsed,
    result,
    error,
    generate,
    loadDemo,
    reset,
  }
}
