import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, api, authApi } from '../api'
import { ROLE_LABEL, store } from '../format'
import { loadSession, telegramStaffLogin, type StaffSession as Session } from '../staffSession'
import { tg } from '../telegram'
import Icon, { BrandMark } from '../components/Icon'
import Admin from './Admin'
import Courier from './Courier'
import Washer from './Washer'

/** Xodimlar bo'limi: kirish, rolga qarab panel, akkaunt menyusi. */
export default function Staff() {
  const [session, setSession] = useState<Session | null>(loadSession)
  const [pwOpen, setPwOpen] = useState(false)
  // Telegram ichida: avval Telegram ID orqali parolsiz kirishga urinamiz
  const [tgTrying, setTgTrying] = useState(() => !loadSession() && Boolean(tg()))

  useEffect(() => {
    if (!tgTrying) return
    telegramStaffLogin()
      .then((s) => s && setSession(s))
      .finally(() => setTgTrying(false))
  }, [tgTrying])

  const logout = useCallback(() => {
    store('ls_staff', '')
    setSession(null)
  }, [])

  // Saqlangan sessiya hali amal qiladimi va rol o'zgarmaganmi — serverdan tekshiramiz
  useEffect(() => {
    if (!session) return
    authApi(session.token)
      .me()
      .then((user) => {
        if (user.role !== session.user.role || user.full_name !== session.user.full_name) {
          const next = { ...session, user }
          store('ls_staff', JSON.stringify(next))
          setSession(next)
        }
      })
      .catch((e) => e instanceof ApiError && e.status === 401 && logout())
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.token])

  if (!session && tgTrying) return <div className="page narrow"><div className="skeleton" /></div>
  if (!session)
    return (
      <Login
        onLogin={(s) => {
          store('ls_staff', JSON.stringify(s))
          setSession(s)
        }}
      />
    )

  const { token, user } = session
  return (
    <div className="page wide">
      <div className="account-bar">
        <div className="who">
          <div className="avatar" aria-hidden>{user.full_name.slice(0, 1).toUpperCase()}</div>
          <div>
            <strong>{user.full_name}</strong>
            <span className={`role r-${user.role}`}>{ROLE_LABEL[user.role]}</span>
          </div>
        </div>
        <div className="row-btns">
          <button className="btn ghost sm" onClick={() => setPwOpen((v) => !v)}>
            <Icon name="key" size={15} /> <span className="hide-sm">Parolni o'zgartirish</span>
          </button>
          <button
            className="btn ghost sm"
            onClick={() => {
              authApi(token).logout().catch(() => undefined)
              logout()
            }}
          >
            <Icon name="logout" size={15} /> <span className="hide-sm">Chiqish</span>
          </button>
        </div>
      </div>
      {pwOpen && <ChangePassword token={token} onDone={logout} onClose={() => setPwOpen(false)} />}
      {user.role === 'admin' ? (
        <Admin token={token} meId={user.id} onAuthError={logout} />
      ) : user.role === 'courier' ? (
        <Courier token={token} meId={user.id} onAuthError={logout} />
      ) : (
        <Washer token={token} onAuthError={logout} />
      )}
    </div>
  )
}

function Login({ onLogin }: { onLogin: (s: Session) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const navigate = useNavigate()

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const s = await api.login(username.trim().toLowerCase(), password)
      onLogin(s)
      navigate('/admin')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page narrow">
      <form className="card login" onSubmit={submit}>
        <div className="login-mark"><BrandMark size={52} /></div>
        <h1>Xodimlar uchun kirish</h1>
        <p className="muted">Admin, kir yuvuvchi yoki kuryer login va paroli bilan kiring.</p>
        <label className="field">
          <span>Login</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" autoFocus />
        </label>
        <label className="field">
          <span>Parol</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
        </label>
        {error && <div className="alert error">{error}</div>}
        <button className="btn primary block" disabled={!username.trim() || !password || busy}>
          {busy ? 'Tekshirilmoqda…' : 'Kirish'}
        </button>
      </form>
    </div>
  )
}

function ChangePassword({ token, onDone, onClose }: { token: string; onDone: () => void; onClose: () => void }) {
  const [oldP, setOldP] = useState('')
  const [newP, setNewP] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const mismatch = repeat.length > 0 && newP !== repeat

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      await authApi(token).changePassword(oldP, newP)
      window.alert("Parol o'zgartirildi. Yangi parol bilan qayta kiring.")
      onDone()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card pw-card" onSubmit={submit}>
      <div className="three">
        <label className="field"><span>Joriy parol</span><input type="password" value={oldP} onChange={(e) => setOldP(e.target.value)} autoComplete="current-password" /></label>
        <label className="field"><span>Yangi parol</span><input type="password" value={newP} onChange={(e) => setNewP(e.target.value)} autoComplete="new-password" /></label>
        <label className="field"><span>Yangi parol (takror)</span><input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} aria-invalid={mismatch} autoComplete="new-password" /></label>
      </div>
      {error && <div className="alert error">{error}</div>}
      {mismatch && <p className="hint">Parollar bir xil emas</p>}
      <div className="row-btns end">
        <button type="button" className="btn ghost sm" onClick={onClose}>Bekor qilish</button>
        <button className="btn primary sm" disabled={!oldP || newP.length < 6 || newP !== repeat || busy}>Saqlash</button>
      </div>
    </form>
  )
}
