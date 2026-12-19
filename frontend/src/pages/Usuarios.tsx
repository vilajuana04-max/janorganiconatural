import { useState, useEffect } from 'react'
import { api } from '../api'
import { useAuth } from '../context/AuthContext'
import {
  Plus, ShieldCheck, KeyRound, UserCheck, UserX, RefreshCw, X,
} from 'lucide-react'

const DARK   = '#1E2B1A'
const ACCENT = '#C4875A'

type Row = {
  id: number
  username: string
  role: 'admin' | 'caja' | 'caja_diaria'
  active: boolean
  created_at: string | null
}

const ROLE_LABEL: Record<string, string> = {
  admin:       'Administradora',
  caja:        'Caja',
  caja_diaria: 'Caja Diaria',
}
const ROLE_COLOR: Record<string, string> = {
  admin:       '#C4875A',
  caja:        '#22c55e',
  caja_diaria: '#06b6d4',
}
const ROLES = ['admin', 'caja', 'caja_diaria'] as const

function fmtDate(s: string | null) {
  if (!s) return '—'
  try { return new Date(s).toLocaleDateString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric' }) }
  catch { return '—' }
}

export default function Usuarios() {
  const { user: me } = useAuth()
  const [rows, setRows]       = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError]     = useState('')
  const [busy, setBusy]       = useState<number | null>(null)

  // form nuevo usuario
  const [adding, setAdding] = useState(false)
  const [form, setForm]     = useState({ username: '', password: '', role: 'caja' as Row['role'] })
  const [saving, setSaving] = useState(false)

  useEffect(() => { load() }, [])

  async function load() {
    setLoading(true); setError('')
    try {
      setRows(await api.get<Row[]>('/users'))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error al cargar usuarios')
    } finally { setLoading(false) }
  }

  async function createUser() {
    if (!form.username.trim() || form.password.length < 4) {
      setError('Usuario obligatorio y contraseña de 4+ caracteres'); return
    }
    setSaving(true); setError('')
    try {
      const created = await api.post<Row>('/users', {
        username: form.username.trim(), password: form.password, role: form.role,
      })
      setRows(prev => [...prev, created])
      setForm({ username: '', password: '', role: 'caja' })
      setAdding(false)
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^\d+:\s*/, '') : 'Error al crear usuario')
    } finally { setSaving(false) }
  }

  async function patch(id: number, body: { role?: string; active?: boolean }) {
    setBusy(id); setError('')
    try {
      const updated = await api.put<Row>(`/users/${id}`, body)
      setRows(prev => prev.map(r => r.id === id ? updated : r))
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^\d+:\s*/, '') : 'Error al actualizar')
    } finally { setBusy(null) }
  }

  async function resetPassword(r: Row) {
    const pw = window.prompt(`Nueva contraseña para "${r.username}" (mínimo 4 caracteres):`)
    if (pw === null) return
    if (pw.length < 4) { setError('La contraseña debe tener 4+ caracteres'); return }
    setBusy(r.id); setError('')
    try {
      await api.post(`/users/${r.id}/reset-password`, { password: pw })
      alert(`Contraseña de "${r.username}" actualizada.`)
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^\d+:\s*/, '') : 'Error al resetear')
    } finally { setBusy(null) }
  }

  function toggleActive(r: Row) {
    if (r.active && !confirm(`¿Desactivar el acceso de "${r.username}"? No podrá iniciar sesión.`)) return
    patch(r.id, { active: !r.active })
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Usuarios</h1>
          <p className="text-gray-400 text-sm mt-0.5">Gestión de accesos al sistema — solo administradores</p>
        </div>
        <div className="flex gap-2">
          <button onClick={load}
            className="flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-xl border border-gray-200 text-gray-500 hover:bg-gray-50">
            <RefreshCw size={13} /> Actualizar
          </button>
          <button onClick={() => { setAdding(a => !a); setError('') }}
            className="flex items-center gap-1.5 text-xs font-bold px-4 py-2 rounded-xl text-white"
            style={{ background: DARK }}>
            <Plus size={14} /> Nuevo usuario
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 bg-red-50 border border-red-200 text-red-600 text-sm rounded-xl px-4 py-2.5">
          <span className="flex-1">{error}</span>
          <button onClick={() => setError('')}><X size={14} /></button>
        </div>
      )}

      {/* Form nuevo usuario */}
      {adding && (
        <div className="bg-white rounded-2xl border border-gray-200 px-4 py-4 flex flex-wrap gap-3 items-end">
          <div className="flex-1 min-w-40">
            <p className="text-[10px] text-gray-400 mb-1 uppercase tracking-wide">Usuario</p>
            <input autoFocus value={form.username}
              onChange={e => setForm(f => ({ ...f, username: e.target.value }))}
              placeholder="Ej: Cecilia"
              className="w-full text-sm border-b border-gray-200 outline-none py-0.5 focus:border-amber-400" />
          </div>
          <div className="flex-1 min-w-40">
            <p className="text-[10px] text-gray-400 mb-1 uppercase tracking-wide">Contraseña</p>
            <input type="text" value={form.password}
              onChange={e => setForm(f => ({ ...f, password: e.target.value }))}
              placeholder="mínimo 4 caracteres"
              className="w-full text-sm border-b border-gray-200 outline-none py-0.5 focus:border-amber-400" />
          </div>
          <div>
            <p className="text-[10px] text-gray-400 mb-1 uppercase tracking-wide">Rol</p>
            <select value={form.role}
              onChange={e => setForm(f => ({ ...f, role: e.target.value as Row['role'] }))}
              className="text-sm border border-gray-200 rounded-lg px-2 py-1.5 outline-none bg-white">
              {ROLES.map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </select>
          </div>
          <div className="flex gap-2">
            <button onClick={createUser} disabled={saving}
              className="text-xs font-bold px-4 py-2 rounded-xl text-white disabled:opacity-60"
              style={{ background: DARK }}>
              {saving ? 'Creando…' : 'Crear'}
            </button>
            <button onClick={() => { setAdding(false); setError('') }}
              className="text-xs font-bold px-3 py-2 rounded-xl border border-gray-200 text-gray-500">Cancelar</button>
          </div>
        </div>
      )}

      {loading ? (
        <div className="text-center py-16 text-gray-400">Cargando…</div>
      ) : (
        <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
          <div className="px-5 py-3 border-b border-gray-100" style={{ background: DARK }}>
            <p className="text-white/60 text-[11px] font-bold tracking-[2px] uppercase">
              {rows.length} usuarios
            </p>
          </div>
          <div className="divide-y divide-gray-50">
            {rows.map(r => {
              const isMe = me?.id === r.id
              return (
                <div key={r.id}
                  className={`flex flex-wrap items-center gap-3 px-5 py-3 ${r.active ? '' : 'opacity-50'}`}>
                  <div className="flex-1 min-w-40">
                    <div className="flex items-center gap-2">
                      <p className="text-sm font-bold text-gray-800">{r.username}</p>
                      {isMe && <span className="text-[9px] font-bold text-gray-400 uppercase">(vos)</span>}
                      {!r.active && <span className="text-[9px] font-bold text-red-400 uppercase">inactivo</span>}
                    </div>
                    <p className="text-[11px] text-gray-400">Creado {fmtDate(r.created_at)}</p>
                  </div>

                  {/* Rol */}
                  <select value={r.role} disabled={busy === r.id}
                    onChange={e => patch(r.id, { role: e.target.value })}
                    className="text-xs font-bold rounded-full px-2.5 py-1 outline-none border cursor-pointer"
                    style={{ color: ROLE_COLOR[r.role], borderColor: `${ROLE_COLOR[r.role]}55`, background: `${ROLE_COLOR[r.role]}12` }}>
                    {ROLES.map(role => <option key={role} value={role} className="text-gray-800">{ROLE_LABEL[role]}</option>)}
                  </select>

                  {/* Reset password */}
                  <button onClick={() => resetPassword(r)} disabled={busy === r.id}
                    title="Resetear contraseña"
                    className="flex items-center gap-1 text-[11px] font-semibold text-gray-500 hover:text-gray-800 border border-gray-200 rounded-lg px-2.5 py-1.5">
                    <KeyRound size={13} /> Contraseña
                  </button>

                  {/* Activar / desactivar */}
                  <button onClick={() => toggleActive(r)} disabled={busy === r.id || isMe}
                    title={isMe ? 'No podés desactivar tu propio usuario' : r.active ? 'Desactivar' : 'Activar'}
                    className={`flex items-center gap-1 text-[11px] font-semibold rounded-lg px-2.5 py-1.5 border disabled:opacity-40 ${
                      r.active ? 'text-red-500 border-red-200 hover:bg-red-50' : 'text-green-600 border-green-200 hover:bg-green-50'
                    }`}>
                    {r.active ? <><UserX size={13} /> Desactivar</> : <><UserCheck size={13} /> Activar</>}
                  </button>

                  {busy === r.id && <RefreshCw size={13} className="text-gray-300 animate-spin" />}
                </div>
              )
            })}
          </div>
        </div>
      )}

      <p className="flex items-center gap-1.5 text-[11px] text-gray-400">
        <ShieldCheck size={13} /> El sistema siempre mantiene al menos un administrador activo.
      </p>
    </div>
  )
}
