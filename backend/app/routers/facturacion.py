"""
Facturación interna (no fiscal) — comprobantes con múltiples líneas.
Descuenta stock del catálogo y, si es Cuenta Corriente, genera el movimiento.
"""
from datetime import date, datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.productos_jan import ProductoJAN
from app.models.clientes_jan import ClienteJAN
from app.models.cuenta_corriente_jan import CuentaCorrienteJAN
from app.models.comprobantes_jan import ComprobanteJAN, ComprobanteItemJAN

router = APIRouter(prefix="/facturacion", tags=["Facturación"])


# ── Schemas ──────────────────────────────────────────────────────
class ItemIn(BaseModel):
    producto_id:   Optional[int] = None
    codigo:        Optional[str] = None
    descripcion:   str
    cantidad:      float = 1
    precio_unit:   float = 0
    descuento_pct: float = 0


class ComprobanteIn(BaseModel):
    cliente_id:     Optional[int] = None
    cliente_nombre: Optional[str] = None
    vendedor:       Optional[str] = None
    condicion_pago: str = "CONTADO"            # CONTADO | CUENTA CORRIENTE
    metodo_pago:    Optional[str] = None       # Efectivo | Transferencia | Tarjeta | Link de Pago
    punto_venta:    int = 1
    descuento_pct:  float = 0
    recargo_pct:    float = 0
    notas:          Optional[str] = None
    items:          List[ItemIn] = []


# ── Helpers ──────────────────────────────────────────────────────
def _round2(x: float) -> float:
    return round(float(x or 0) + 1e-9, 2)


def _item_subtotal(it) -> float:
    base = float(it.cantidad or 0) * float(it.precio_unit or 0)
    return _round2(base * (1 - float(it.descuento_pct or 0) / 100))


def _serialize_item(it: ComprobanteItemJAN) -> dict:
    return {
        "id":            it.id,
        "producto_id":   it.producto_id,
        "codigo":        it.codigo or "",
        "descripcion":   it.descripcion,
        "cantidad":      float(it.cantidad),
        "precio_unit":   float(it.precio_unit),
        "descuento_pct": float(it.descuento_pct),
        "subtotal":      float(it.subtotal),
    }


def _serialize(c: ComprobanteJAN, items: Optional[list] = None) -> dict:
    d = {
        "id":             c.id,
        "numero_str":     c.numero_str,
        "punto_venta":    c.punto_venta,
        "numero":         c.numero,
        "tipo":           c.tipo,
        "fecha":          c.fecha.isoformat() if c.fecha else None,
        "cliente_id":     c.cliente_id,
        "cliente_nombre": c.cliente_nombre,
        "vendedor":       c.vendedor or "",
        "condicion_pago": c.condicion_pago,
        "metodo_pago":    c.metodo_pago or "",
        "estado_pago":    c.estado_pago,
        "subtotal":       float(c.subtotal),
        "descuento_pct":  float(c.descuento_pct),
        "recargo_pct":    float(c.recargo_pct),
        "total":          float(c.total),
        "notas":          c.notas or "",
        "anulado":        bool(c.anulado),
        "created_at":     c.created_at.isoformat() if c.created_at else None,
    }
    if items is not None:
        d["items"] = [_serialize_item(i) for i in items]
    return d


# ── Búsqueda de artículos ─────────────────────────────────────────
@router.get("/articulos")
def buscar_articulos(q: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(ProductoJAN).filter(ProductoJAN.activo == True)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(
            ProductoJAN.nombre.ilike(like),
            ProductoJAN.codigo.ilike(like),
            ProductoJAN.descripcion.ilike(like),
        ))
    prods = query.order_by(ProductoJAN.nombre).limit(30).all()
    return [{
        "id":          p.id,
        "codigo":      p.codigo or "",
        "nombre":      p.nombre,
        "descripcion": p.descripcion or "",
        "precio":      float(p.precio or 0),
        "stock":       float(p.stock or 0),
        "categoria":   p.categoria,
    } for p in prods]


# ── Listado / detalle ─────────────────────────────────────────────
@router.get("/comprobantes")
def list_comprobantes(
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    cliente_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    query = db.query(ComprobanteJAN)
    if desde:
        query = query.filter(ComprobanteJAN.fecha >= desde)
    if hasta:
        query = query.filter(ComprobanteJAN.fecha <= hasta)
    if cliente_id:
        query = query.filter(ComprobanteJAN.cliente_id == cliente_id)
    comps = query.order_by(ComprobanteJAN.id.desc()).limit(500).all()
    return [_serialize(c) for c in comps]


@router.get("/comprobantes/{comp_id}")
def get_comprobante(comp_id: int, db: Session = Depends(get_db)):
    c = db.query(ComprobanteJAN).filter(ComprobanteJAN.id == comp_id).first()
    if not c:
        raise HTTPException(404, "Comprobante no encontrado")
    items = db.query(ComprobanteItemJAN).filter(ComprobanteItemJAN.comprobante_id == c.id).all()
    return _serialize(c, items)


# ── Crear comprobante ─────────────────────────────────────────────
@router.post("/comprobantes", status_code=201)
def crear_comprobante(body: ComprobanteIn, db: Session = Depends(get_db)):
    if not body.items:
        raise HTTPException(422, "El comprobante no tiene artículos")

    cond = (body.condicion_pago or "CONTADO").upper()
    es_cc = cond == "CUENTA CORRIENTE"
    if es_cc and not body.cliente_id:
        raise HTTPException(422, "Cuenta corriente requiere un cliente registrado")

    # Nombre de cliente
    cliente_nombre = (body.cliente_nombre or "").strip() or "CONSUMIDOR FINAL"
    if body.cliente_id:
        cli = db.query(ClienteJAN).filter(ClienteJAN.id == body.cliente_id).first()
        if not cli:
            raise HTTPException(404, "Cliente no encontrado")
        cliente_nombre = cli.nombre_completo

    # Totales
    subtotal = _round2(sum(_item_subtotal(it) for it in body.items))
    desc = float(body.descuento_pct or 0)
    rec  = float(body.recargo_pct or 0)
    total = _round2(subtotal * (1 - desc / 100) * (1 + rec / 100))

    # Numeración por punto de venta
    pv = int(body.punto_venta or 1)
    ultimo = db.query(func.max(ComprobanteJAN.numero)).filter(ComprobanteJAN.punto_venta == pv).scalar()
    numero = int(ultimo or 0) + 1
    numero_str = f"{pv:04d}-{numero:08d}"

    comp = ComprobanteJAN(
        punto_venta=pv, numero=numero, numero_str=numero_str,
        fecha=date.today(),
        cliente_id=body.cliente_id,
        cliente_nombre=cliente_nombre,
        vendedor=(body.vendedor or "").strip() or None,
        condicion_pago=cond,
        metodo_pago=(body.metodo_pago or "").strip() or None,
        estado_pago="pendiente" if es_cc else "pagado",
        subtotal=subtotal, descuento_pct=desc, recargo_pct=rec, total=total,
        notas=body.notas,
    )
    db.add(comp)
    db.flush()  # id

    for it in body.items:
        sub = _item_subtotal(it)
        db.add(ComprobanteItemJAN(
            comprobante_id=comp.id,
            producto_id=it.producto_id,
            codigo=(it.codigo or "").strip() or None,
            descripcion=it.descripcion.strip(),
            cantidad=float(it.cantidad or 0),
            precio_unit=float(it.precio_unit or 0),
            descuento_pct=float(it.descuento_pct or 0),
            subtotal=sub,
        ))
        # Descontar stock del catálogo
        if it.producto_id:
            prod = db.query(ProductoJAN).filter(ProductoJAN.id == it.producto_id).first()
            if prod is not None:
                prod.stock = _round2(float(prod.stock or 0) - float(it.cantidad or 0))

    # Cuenta corriente
    if es_cc:
        db.add(CuentaCorrienteJAN(
            cliente_id=body.cliente_id,
            venta_id=None,
            comprobante_id=comp.id,
            monto_original=total,
            monto_pendiente=total,
            estado="pendiente",
            fecha_venta=date.today(),
            notas=f"Comprobante {numero_str}",
        ))

    db.commit()
    items = db.query(ComprobanteItemJAN).filter(ComprobanteItemJAN.comprobante_id == comp.id).all()
    return _serialize(comp, items)


# ── Anular ────────────────────────────────────────────────────────
@router.post("/comprobantes/{comp_id}/anular")
def anular_comprobante(comp_id: int, db: Session = Depends(get_db)):
    c = db.query(ComprobanteJAN).filter(ComprobanteJAN.id == comp_id).first()
    if not c:
        raise HTTPException(404, "Comprobante no encontrado")
    if c.anulado:
        raise HTTPException(409, "El comprobante ya está anulado")

    items = db.query(ComprobanteItemJAN).filter(ComprobanteItemJAN.comprobante_id == c.id).all()
    # Reponer stock
    for it in items:
        if it.producto_id:
            prod = db.query(ProductoJAN).filter(ProductoJAN.id == it.producto_id).first()
            if prod is not None:
                prod.stock = _round2(float(prod.stock or 0) + float(it.cantidad or 0))
    # Cancelar CC
    for cc in db.query(CuentaCorrienteJAN).filter(CuentaCorrienteJAN.comprobante_id == c.id).all():
        cc.estado = "cancelado"
        cc.monto_pendiente = 0
        cc.fecha_cancelacion = date.today()

    c.anulado = True
    db.commit()
    return {"ok": True}


# ── PDF ───────────────────────────────────────────────────────────
@router.get("/comprobantes/{comp_id}/pdf")
def comprobante_pdf(comp_id: int, db: Session = Depends(get_db)):
    from app.services.pdf_generator import generate_comprobante_pdf
    c = db.query(ComprobanteJAN).filter(ComprobanteJAN.id == comp_id).first()
    if not c:
        raise HTTPException(404, "Comprobante no encontrado")
    items = db.query(ComprobanteItemJAN).filter(ComprobanteItemJAN.comprobante_id == c.id).all()
    pdf = generate_comprobante_pdf(_serialize(c, items))
    fname = f"comprobante-{c.numero_str}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename={fname}"})
