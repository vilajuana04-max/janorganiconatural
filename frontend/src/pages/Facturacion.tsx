import { useState, useEffect, useRef } from 'react'
import { api, fmt$ } from '../api'
import {
  Search, Plus, Trash2, X, Check, User, FileText, RefreshCw, ShoppingCart, Printer,
} from 'lucide-react'

const SAGE  = '#3D6B64'
const NAVY  = '#1E2B1A'
const AMBER = '#C4875A'

type Articulo = {
  id: number; codigo: string; nombre: string; descripcion: string
  precio: number; stock: number; categoria: string
}
type ClienteLite = {
  id: number; nombre_completo: string; documento_numero: string
  condicion_iva: string; tipo_cliente: string
}
type Linea = {
  key: string
  producto_id?: number
  codigo: string
  descripcion: string
  cantidad: number
  precio_unit: number
  descuento_pct: number
}
type Comprobante = {
  id: number; numero_str: string; total: number; cliente_nombre: string; estado_pago: string
}

const METODOS = ['Efectivo', 'Transferencia', 'Tarjeta', 'Link de Pago']
let _k = 0
const nextKey = () => `l${++_k}`

function lineSubtotal(l: Linea) {
  return l.cantidad * l.precio_unit * (1 - (l.descuento_pct || 0) / 100)
}

export default function Facturacion() {
  const [lineas, setLineas]       = useState<Linea[]>([])
  const [cliente, setCliente]     = useState<ClienteLite | null>(null)
  const [vendedor, setVendedor]   = useState('')
  const [condicion, setCondicion] = useState<'CONTADO' | 'CUENTA CORRIENTE'>('CONTADO')
  const [metodo, setMetodo]       = useState('Efectivo')
  const [descG, setDescG]         = useState('0')
  const [recG, setRecG]           = useState('0')

  // Búsqueda de artículos
  const [artQ, setArtQ]           = useState('')
  const [artRes, setArtRes]       = useState<Articulo[]>([])
  const [artOpen, setArtOpen]     = useState(false)
  const artBox = useRef<HTMLDivElement>(null)

  // Búsqueda de cliente
  const [cliQ, setCliQ]           = useState('')
  const [cliRes, setCliRes]       = useState<ClienteLite[]>([])
  const [cliOpen, setCliOpen]     = useState(false)

  const [saving, setSaving]       = useState(false)
  const [error, setError]         = useState('')
  const [done, setDone]           = useState<Comprobante | null>(null)

  // ── Búsqueda de artículos (debounce) ───────────────────────────
  useEffect(() => {
    if (!artQ.trim()) { setArtRes([]); return }
    const t = setTimeout(() => {
      api.get<Articulo[]>(`/facturacion/articulos?q=${encodeURIComponent(artQ)}`)
        .then(r => { setArtRes(r); setArtOpen(true) }).catch(() => {})
    }, 250)
    return () => clearTimeout(t)
  }, [artQ])

  useEffect(() => {
    if (!cliQ.trim()) { setCliRes([]); return }
    const t = setTimeout(() => {
      api.get<ClienteLite[]>(`/clientes-jan/?q=${encodeURIComponent(cliQ)}`)
        .then(r => { setCliRes(r.slice(0, 20)); setCliOpen(true) }).catch(() => {})
    }, 250)
    return () => clearTimeout(t)
  }, [cliQ])

  function addArticulo(a: Articulo) {
    setLineas(prev => {
      const ex = prev.find(l => l.producto_id === a.id)
      if (ex) return prev.map(l => l.producto_id === a.id ? { ...l, cantidad: l.cantidad + 1 } : l)
      return [...prev, {
        key: nextKey(), producto_id: a.id, codigo: a.codigo,
        descripcion: a.nombre, cantidad: 1, precio_unit: a.precio, descuento_pct: 0,
      }]
    })
    setArtQ(''); setArtRes([]); setArtOpen(false)
  }

  function addLibre() {
    setLineas(prev => [...prev, {
      key: nextKey(), codigo: '', descripcion: '', cantidad: 1, precio_unit: 0, descuento_pct: 0,
    }])
  }

  function setLinea(key: string, patch: Partial<Linea>) {
    setLineas(prev => prev.map(l => l.key === key ? { ...l, ...patch } : l))
  }
  function removeLinea(key: string) {
    setLineas(prev => prev.filter(l => l.key !== key))
  }

  const subtotal = lineas.reduce((s, l) => s + lineSubtotal(l), 0)
  const dG = parseFloat(descG) || 0
  const rG = parseFloat(recG) || 0
  const total = subtotal * (1 - dG / 100) * (1 + rG / 100)

  function limpiar() {
    setLineas([]); setCliente(null); setVendedor(''); setCondicion('CONTADO')
    setMetodo('Efectivo'); setDescG('0'); setRecG('0'); setError(''); setDone(null)
  }

  async function confirmar() {
    setError('')
    if (lineas.length === 0) { setError('Agregá al menos un artículo'); return }
    if (lineas.some(l => !l.descripcion.trim())) { setError('Hay líneas sin descripción'); return }
    if (condicion === 'CUENTA CORRIENTE' && !cliente) {
      setError('Cuenta corriente requiere elegir un cliente registrado'); return
    }
    setSaving(true)
    try {
      const comp = await api.post<Comprobante>('/facturacion/comprobantes', {
        cliente_id: cliente?.id ?? null,
        cliente_nombre: cliente?.nombre_completo ?? 'CONSUMIDOR FINAL',
        vendedor: vendedor || null,
        condicion_pago: condicion,
        metodo_pago: condicion === 'CONTADO' ? metodo : null,
        descuento_pct: dG,
        recargo_pct: rG,
        items: lineas.map(l => ({
          producto_id: l.producto_id ?? null,
          codigo: l.codigo || null,
          descripcion: l.descripcion.trim(),
          cantidad: l.cantidad,
          precio_unit: l.precio_unit,
          descuento_pct: l.descuento_pct || 0,
        })),
      })
      setDone(comp)
      setLineas([]); setCliente(null); setDescG('0'); setRecG('0')
    } catch (e) {
      setError(e instanceof Error ? e.message.replace(/^\d+:\s*/, '') : 'No se pudo generar el comprobante')
    } finally { setSaving(false) }
  }

  async function imprimir(id: number, numero: string) {
    try { await api.pdf(`/facturacion/comprobantes/${id}/pdf`, `comprobante-${numero}.pdf`) }
    catch (e) { alert(e instanceof Error ? e.message : 'No se pudo generar el PDF') }
  }

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="rounded-2xl px-5 py-3 flex items-center justify-between text-white" style={{ background: NAVY }}>
        <div className="flex items-center gap-2">
          <ShoppingCart size={18} />
          <h1 className="text-lg font-bold">Facturación</h1>
          <span className="text-white/40 text-xs">· Comprobante interno</span>
        </div>
        <span className="text-[11px] font-bold px-3 py-1 rounded-full bg-white/10">PUNTO DE VENTA 0001</span>
      </div>

      {/* Banner de éxito */}
      {done && (
        <div className="rounded-2xl border border-green-200 bg-green-50 px-5 py-4 flex flex-wrap items-center gap-3">
          <Check size={18} className="text-green-600" />
          <div className="flex-1">
            <p className="font-bold text-green-800 text-sm">Comprobante {done.numero_str} generado</p>
            <p className="text-green-700 text-xs">{done.cliente_nombre} · Total {fmt$(done.total)} · {done.estado_pago === 'pendiente' ? 'En cuenta corriente' : 'Pagado'}</p>
          </div>
          <button onClick={() => imprimir(done.id, done.numero_str)}
            className="flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-xl text-white" style={{ background: SAGE }}>
            <Printer size={14} /> Imprimir
          </button>
          <button onClick={() => setDone(null)}
            className="flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-xl border border-green-300 text-green-700">
            <Plus size={14} /> Nuevo
          </button>
        </div>
      )}

      {/* Encabezado */}
      <div className="card p-4 grid md:grid-cols-2 gap-3">
        {/* Artículo */}
        <div className="relative" ref={artBox}>
          <label className="form-label">Artículo</label>
          <div className="relative">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-brand-muted" />
            <input value={artQ} onChange={e => setArtQ(e.target.value)}
              onFocus={() => artRes.length && setArtOpen(true)}
              onKeyDown={e => { if (e.key === 'Enter' && artRes[0]) addArticulo(artRes[0]) }}
              className="input w-full pl-9 text-sm" placeholder="Buscar por código o nombre…" />
          </div>
          {artOpen && artRes.length > 0 && (
            <div className="absolute z-20 left-0 right-0 mt-1 bg-white rounded-xl border border-brand-border shadow-lg max-h-72 overflow-y-auto">
              {artRes.map(a => (
                <button key={a.id} onClick={() => addArticulo(a)}
                  className="w-full text-left px-3 py-2 hover:bg-cream/60 border-b border-brand-border/40 last:border-0 flex items-center gap-2">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-semibold text-brand-body truncate">{a.nombre}</p>
                    <p className="text-[11px] text-brand-muted">
                      {a.codigo && <span className="font-mono mr-2">{a.codigo}</span>}
                      <span className={a.stock <= 0 ? 'text-red-500' : ''}>stock {a.stock}</span>
                    </p>
                  </div>
                  <span className="text-sm font-bold" style={{ color: AMBER }}>{fmt$(a.precio)}</span>
                </button>
              ))}
            </div>
          )}
          <button onClick={addLibre} className="mt-1 text-[11px] font-semibold flex items-center gap-1" style={{ color: SAGE }}>
            <Plus size={12} /> Agregar línea libre
          </button>
        </div>

        {/* Cliente */}
        <div className="relative">
          <label className="form-label">Cliente</label>
          {cliente ? (
            <div className="flex items-center gap-2 input w-full text-sm">
              <User size={14} style={{ color: SAGE }} />
              <span className="flex-1 font-semibold truncate">{cliente.nombre_completo}</span>
              <button onClick={() => { setCliente(null); setCliQ('') }} className="text-brand-muted hover:text-red-500"><X size={14} /></button>
            </div>
          ) : (
            <div className="relative">
              <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-brand-muted" />
              <input value={cliQ} onChange={e => setCliQ(e.target.value)}
                onFocus={() => cliRes.length && setCliOpen(true)}
                className="input w-full pl-9 text-sm" placeholder="Consumidor final — buscar cliente…" />
              {cliOpen && cliRes.length > 0 && (
                <div className="absolute z-20 left-0 right-0 mt-1 bg-white rounded-xl border border-brand-border shadow-lg max-h-72 overflow-y-auto">
                  {cliRes.map(c => (
                    <button key={c.id} onClick={() => { setCliente(c); setCliOpen(false); setCliRes([]) }}
                      className="w-full text-left px-3 py-2 hover:bg-cream/60 border-b border-brand-border/40 last:border-0">
                      <p className="text-sm font-semibold text-brand-body">{c.nombre_completo}</p>
                      <p className="text-[11px] text-brand-muted">{c.documento_numero} · {c.tipo_cliente === 'cliente_mayorista' ? 'Mayorista' : 'Final'}</p>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Vendedor */}
        <div>
          <label className="form-label">Vendedor</label>
          <input value={vendedor} onChange={e => setVendedor(e.target.value)}
            className="input w-full text-sm" placeholder="Sin asignar" />
        </div>

        {/* Condición + método */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="form-label">Condición de pago</label>
            <select value={condicion} onChange={e => setCondicion(e.target.value as any)} className="input w-full text-sm">
              <option value="CONTADO">Contado</option>
              <option value="CUENTA CORRIENTE">Cuenta corriente</option>
            </select>
          </div>
          <div>
            <label className="form-label">Método</label>
            <select value={metodo} onChange={e => setMetodo(e.target.value)} disabled={condicion !== 'CONTADO'}
              className="input w-full text-sm disabled:opacity-50">
              {METODOS.map(m => <option key={m} value={m}>{m}</option>)}
            </select>
          </div>
        </div>
      </div>

      {/* Líneas */}
      <div className="card p-0 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr style={{ background: SAGE }}>
                <th className="px-3 py-2.5 text-left text-[10px] font-bold uppercase tracking-widest text-white/70">Código</th>
                <th className="px-3 py-2.5 text-left text-[10px] font-bold uppercase tracking-widest text-white/70">Descripción</th>
                <th className="px-3 py-2.5 text-right text-[10px] font-bold uppercase tracking-widest text-white/70 w-24">Cantidad</th>
                <th className="px-3 py-2.5 text-right text-[10px] font-bold uppercase tracking-widest text-white/70 w-28">Precio</th>
                <th className="px-3 py-2.5 text-right text-[10px] font-bold uppercase tracking-widest text-white/70 w-20">Desc.%</th>
                <th className="px-3 py-2.5 text-right text-[10px] font-bold uppercase tracking-widest text-white/70 w-28">Subtotal</th>
                <th className="px-2 w-10" />
              </tr>
            </thead>
            <tbody>
              {lineas.length === 0 ? (
                <tr><td colSpan={7} className="py-12 text-center text-brand-muted text-sm">
                  Buscá un artículo arriba para empezar a cargar el comprobante
                </td></tr>
              ) : lineas.map(l => (
                <tr key={l.key} className="border-b border-brand-border/40">
                  <td className="px-3 py-2">
                    <input value={l.codigo} onChange={e => setLinea(l.key, { codigo: e.target.value })}
                      className="w-20 text-xs bg-transparent outline-none border-b border-transparent focus:border-brand-border font-mono" placeholder="—" />
                  </td>
                  <td className="px-3 py-2">
                    <input value={l.descripcion} onChange={e => setLinea(l.key, { descripcion: e.target.value })}
                      className="w-full text-sm bg-transparent outline-none border-b border-transparent focus:border-brand-border" placeholder="Descripción…" />
                  </td>
                  <td className="px-3 py-2">
                    <input type="number" min="0" step="1" value={l.cantidad}
                      onChange={e => setLinea(l.key, { cantidad: parseFloat(e.target.value) || 0 })}
                      className="w-full text-right text-sm bg-transparent outline-none border-b border-transparent focus:border-brand-border" />
                  </td>
                  <td className="px-3 py-2">
                    <input type="number" min="0" step="1" value={l.precio_unit}
                      onChange={e => setLinea(l.key, { precio_unit: parseFloat(e.target.value) || 0 })}
                      className="w-full text-right text-sm bg-transparent outline-none border-b border-transparent focus:border-brand-border" />
                  </td>
                  <td className="px-3 py-2">
                    <input type="number" min="0" max="100" step="1" value={l.descuento_pct}
                      onChange={e => setLinea(l.key, { descuento_pct: parseFloat(e.target.value) || 0 })}
                      className="w-full text-right text-sm bg-transparent outline-none border-b border-transparent focus:border-brand-border" />
                  </td>
                  <td className="px-3 py-2 text-right font-bold text-brand-body">{fmt$(lineSubtotal(l))}</td>
                  <td className="px-2 text-center">
                    <button onClick={() => removeLinea(l.key)} className="text-brand-muted hover:text-red-500"><Trash2 size={14} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="px-3 py-2 border-t border-brand-border/40">
          <button onClick={addLibre} className="text-[11px] font-semibold flex items-center gap-1" style={{ color: SAGE }}>
            <Plus size={12} /> Agregar línea
          </button>
        </div>
      </div>

      {/* Totales + confirmar */}
      <div className="grid md:grid-cols-2 gap-4">
        <div className="card p-4 space-y-2">
          {error && (
            <div className="flex items-center gap-2 bg-red-50 border border-red-200 text-red-600 text-sm rounded-xl px-3 py-2">
              <X size={14} /><span className="flex-1">{error}</span>
            </div>
          )}
          <div className="flex gap-2">
            <button onClick={confirmar} disabled={saving || lineas.length === 0}
              className="flex-1 flex items-center justify-center gap-2 px-4 py-3 rounded-xl text-white font-bold text-sm disabled:opacity-50"
              style={{ background: SAGE }}>
              {saving ? <RefreshCw size={16} className="animate-spin" /> : <FileText size={16} />}
              Generar comprobante
            </button>
            <button onClick={limpiar} className="px-4 py-3 rounded-xl border border-brand-border text-brand-muted font-bold text-sm">
              Limpiar
            </button>
          </div>
          <p className="text-[11px] text-brand-muted text-center">Comprobante interno · descuenta stock del catálogo</p>
        </div>

        <div className="card p-4">
          <div className="flex items-center justify-between py-1.5 text-sm">
            <span className="text-brand-muted">Subtotal</span>
            <span className="font-semibold">{fmt$(subtotal)}</span>
          </div>
          <div className="flex items-center justify-between py-1.5 text-sm">
            <span className="text-brand-muted">Descuento %</span>
            <input value={descG} onChange={e => setDescG(e.target.value)} inputMode="decimal"
              className="w-20 text-right text-sm bg-transparent outline-none border-b border-brand-border/60" />
          </div>
          <div className="flex items-center justify-between py-1.5 text-sm">
            <span className="text-brand-muted">Recargo %</span>
            <input value={recG} onChange={e => setRecG(e.target.value)} inputMode="decimal"
              className="w-20 text-right text-sm bg-transparent outline-none border-b border-brand-border/60" />
          </div>
          <div className="flex items-center justify-between pt-3 mt-2 border-t border-brand-border">
            <span className="font-bold" style={{ color: NAVY }}>TOTAL</span>
            <span className="text-2xl font-bold" style={{ color: AMBER }}>{fmt$(total)}</span>
          </div>
        </div>
      </div>
    </div>
  )
}
