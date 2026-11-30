import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
import './styles.css'
import './theme.css'
import { initTelegram, tg } from './telegram'
import { BrandMark } from './components/Icon'
import { loadSession, telegramStaffLogin } from './staffSession'
import NewOrder from './pages/NewOrder'
import Track from './pages/Track'
import Staff from './pages/Staff'

initTelegram()

function Shell() {
  const inTelegram = Boolean(tg())
  // Telegram ichida «Xodimlar» faqat xodimga ko'rinadi (Telegram ID bog'langan bo'lsa)
  const [staffTab, setStaffTab] = useState(() => !inTelegram || Boolean(loadSession()))
  useEffect(() => {
    if (staffTab) return
    telegramStaffLogin().then((s) => s && setStaffTab(true))
  }, [staffTab])
  return (
    <>
      <header className="topbar">
        <NavLink to="/" className="brand">
          <BrandMark size={34} />
          <span className="brand-text">
            Toza Kir
            <small>kir yuvish xizmati</small>
          </span>
        </NavLink>
        <nav className="tabs">
          <NavLink to="/" end>
            Buyurtma
          </NavLink>
          <NavLink to="/track">Kuzatish</NavLink>
          {staffTab && <NavLink to="/admin">{inTelegram ? 'Panel' : 'Xodimlar'}</NavLink>}
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<NewOrder />} />
          <Route path="/track" element={<Track />} />
          <Route path="/admin/*" element={<Staff />} />
        </Routes>
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  </StrictMode>,
)
