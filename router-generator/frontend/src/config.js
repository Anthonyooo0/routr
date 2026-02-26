// API base URL — set VITE_API_URL in .env.production for Railway deployment
// Empty string in dev → Vite proxy handles /api/* → localhost:8000
const API_URL = import.meta.env.VITE_API_URL || ''

export default API_URL
