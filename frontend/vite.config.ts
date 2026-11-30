import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // Dev rejimda /api so'rovlari FastAPI'ga yo'naltiriladi — CORS muammosi bo'lmaydi
    proxy: { '/api': process.env.API_PROXY ?? 'http://localhost:8000' },
    // Telegram Mini App'ni HTTPS tunnel (cloudflared / ngrok) orqali sinash uchun
    allowedHosts: ['.trycloudflare.com', '.ngrok-free.app'],
  },
})
