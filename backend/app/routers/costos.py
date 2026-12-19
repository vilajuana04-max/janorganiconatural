import json
from io import BytesIO
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.costos import InsumoJAN, RecetaJAN, InsumoPrecioHist

router = APIRouter(prefix="/costos", tags=["costos"])

# ── Parámetros de control (estimación interna) ─────────────────────
MARGEN_MIN_PCT   = 45.0          # debajo de esto, el margen público se marca bajo
MULT_MAYOR_MIN   = 1.2           # multiplicador mayorista razonable
MULT_MAYOR_MAX   = 6.0
MULT_PUB_MIN     = 1.5           # multiplicador público razonable
MULT_PUB_MAX     = 10.0
COSTO_VIEJO_DIAS = 60            # un insumo sin actualizar hace más de esto = costo viejo

CAT_COLORS = {
    'Velas': '#f59e0b', 'Home': '#22c55e', 'Jabones': '#8b5cf6',
    'Shampoos': '#06b6d4', 'Cosméticos': '#ec4899', 'Otros': '#6b7280',
}


# ── Schemas ──────────────────────────────────────────────────────
class InsumoUpdate(BaseModel):
    precio: float

class InsumoCreate(BaseModel):
    nombre: str
    unidad: str   # 'kg' | 'litro' | 'unidad'
    precio: float = 0

class IngredienteIn(BaseModel):
    insumo_id: int
    nombre:    str
    cantidad:  float

class RecetaUpsert(BaseModel):
    nombre:          str
    categoria:       str
    ingredientes:    List[IngredienteIn] = []
    packaging_costo: float = 0
    mult_mayor:      float = 1.80
    mult_publico:    float = 2.50
    notas:           str   = ''


# ── Helpers ───────────────────────────────────────────────────────
def _g(n: float) -> str:
    """Formato argentino sin decimales: 126880 -> 126.880"""
    return f"{int(round(n)):,}".replace(",", ".")


def _calcular_receta(receta: RecetaJAN, precios: dict, actualizados: Optional[dict] = None) -> dict:
    """Devuelve la receta con costos, márgenes y alertas usando precios actuales."""
    actualizados = actualizados or {}
    ingredientes_raw = json.loads(receta.ingredientes_json or '[]')
    ingredientes_calc = []
    costo_ingredientes = 0.0
    viejos = []
    now = datetime.now(timezone.utc)

    for ing in ingredientes_raw:
        iid         = ing.get('insumo_id')
        precio_unit = float(precios.get(iid, 0))
        cantidad    = float(ing.get('cantidad', 0))
        subtotal    = round(precio_unit * cantidad, 2)
        costo_ingredientes += subtotal
        ingredientes_calc.append({
            'insumo_id':   iid,
            'nombre':      ing.get('nombre', ''),
            'cantidad':    cantidad,
            'precio_unit': precio_unit,
            'subtotal':    subtotal,
        })
        # costo desactualizado (solo si hay fecha y es vieja; sin fecha = sin dato)
        fecha_upd = actualizados.get(iid)
        if fecha_upd is not None:
            if fecha_upd.tzinfo is None:
                fecha_upd = fecha_upd.replace(tzinfo=timezone.utc)
            if (now - fecha_upd) > timedelta(days=COSTO_VIEJO_DIAS):
                viejos.append(ing.get('nombre', ''))

    packaging      = float(receta.packaging_costo or 0)
    costo_total    = round(costo_ingredientes + packaging, 2)
    mult_mayor     = float(receta.mult_mayor)
    mult_publico   = float(receta.mult_publico)
    precio_mayor   = round(costo_total * mult_mayor, 0)
    precio_publico = round(costo_total * mult_publico, 0)

    ganancia_mayor     = round(precio_mayor - costo_total, 0)
    ganancia_publico   = round(precio_publico - costo_total, 0)
    margen_mayor_pct   = round(ganancia_mayor / precio_mayor * 100, 1) if precio_mayor else 0
    margen_publico_pct = round(ganancia_publico / precio_publico * 100, 1) if precio_publico else 0

    # ── Alertas ────────────────────────────────────────────────────
    alertas = []
    if costo_total <= 0:
        alertas.append({'nivel': 'info', 'msg': 'Sin costo cargado (agregá ingredientes)'})
    if not (MULT_MAYOR_MIN <= mult_mayor <= MULT_MAYOR_MAX):
        alertas.append({'nivel': 'warn', 'msg': f'Multiplicador mayorista inusual ({mult_mayor:g}×)'})
    if not (MULT_PUB_MIN <= mult_publico <= MULT_PUB_MAX):
        alertas.append({'nivel': 'warn', 'msg': f'Multiplicador público inusual ({mult_publico:g}×)'})
    if mult_publico < mult_mayor:
        alertas.append({'nivel': 'warn', 'msg': 'El precio público es menor que el mayorista'})
    if costo_total > 0 and margen_publico_pct < MARGEN_MIN_PCT:
        alertas.append({'nivel': 'danger', 'msg': f'Margen público bajo ({margen_publico_pct:g}%)'})
    if viejos:
        nombres = ', '.join(viejos[:3]) + ('…' if len(viejos) > 3 else '')
        alertas.append({'nivel': 'info', 'msg': f'Costo desactualizado: {nombres}'})

    return {
        'id':                 receta.id,
        'nombre':             receta.nombre,
        'categoria':          receta.categoria,
        'ingredientes':       ingredientes_calc,
        'packaging_costo':    packaging,
        'costo_total':        costo_total,
        'mult_mayor':         mult_mayor,
        'mult_publico':       mult_publico,
        'precio_mayor':       precio_mayor,
        'precio_publico':     precio_publico,
        'ganancia_mayor':     ganancia_mayor,
        'ganancia_publico':   ganancia_publico,
        'margen_mayor_pct':   margen_mayor_pct,
        'margen_publico_pct': margen_publico_pct,
        'margen_pct':         margen_publico_pct,   # compatibilidad
        'alertas':            alertas,
        'notas':              receta.notas or '',
        'activo':             receta.activo,
    }


def _precios_y_fechas(db: Session):
    insumos = db.query(InsumoJAN).all()
    precios      = {i.id: float(i.precio) for i in insumos}
    actualizados = {i.id: i.precio_actualizado for i in insumos}
    return precios, actualizados


# ── Insumos ───────────────────────────────────────────────────────
@router.get("/insumos")
def get_insumos(db: Session = Depends(get_db)):
    insumos = db.query(InsumoJAN).filter(InsumoJAN.activo == True).order_by(InsumoJAN.nombre).all()
    return [{
        'id':     i.id,
        'nombre': i.nombre,
        'unidad': i.unidad,
        'precio': float(i.precio),
        'precio_actualizado': i.precio_actualizado.isoformat() if i.precio_actualizado else None,
    } for i in insumos]


@router.post("/insumos", status_code=201)
def create_insumo(body: InsumoCreate, db: Session = Depends(get_db)):
    insumo = InsumoJAN(
        nombre=body.nombre.strip(), unidad=body.unidad, precio=body.precio,
        precio_actualizado=datetime.now(timezone.utc),
    )
    db.add(insumo)
    db.commit()
    db.refresh(insumo)
    return {
        'id': insumo.id, 'nombre': insumo.nombre, 'unidad': insumo.unidad,
        'precio': float(insumo.precio),
        'precio_actualizado': insumo.precio_actualizado.isoformat() if insumo.precio_actualizado else None,
    }


@router.put("/insumos/{insumo_id}")
def update_insumo(insumo_id: int, body: InsumoUpdate, db: Session = Depends(get_db)):
    insumo = db.query(InsumoJAN).filter(InsumoJAN.id == insumo_id).first()
    if not insumo:
        raise HTTPException(404, "Insumo no encontrado")
    anterior = float(insumo.precio or 0)
    nuevo    = float(body.precio)
    if nuevo != anterior:
        db.add(InsumoPrecioHist(
            insumo_id=insumo.id, nombre=insumo.nombre,
            precio_anterior=anterior, precio_nuevo=nuevo,
        ))
    insumo.precio = nuevo
    insumo.precio_actualizado = datetime.now(timezone.utc)
    db.commit()
    return {'ok': True, 'precio': float(insumo.precio),
            'precio_actualizado': insumo.precio_actualizado.isoformat()}


@router.delete("/insumos/{insumo_id}")
def delete_insumo(insumo_id: int, db: Session = Depends(get_db)):
    insumo = db.query(InsumoJAN).filter(InsumoJAN.id == insumo_id).first()
    if not insumo:
        raise HTTPException(404, "Insumo no encontrado")
    insumo.activo = False
    db.commit()
    return {'ok': True}


@router.get("/insumos/{insumo_id}/historial")
def insumo_historial(insumo_id: int, db: Session = Depends(get_db)):
    rows = (db.query(InsumoPrecioHist)
              .filter(InsumoPrecioHist.insumo_id == insumo_id)
              .order_by(InsumoPrecioHist.fecha.desc()).limit(100).all())
    return [{
        'id': r.id,
        'precio_anterior': float(r.precio_anterior or 0),
        'precio_nuevo':    float(r.precio_nuevo or 0),
        'fecha':           r.fecha.isoformat() if r.fecha else None,
    } for r in rows]


@router.get("/historial-precios")
def historial_precios(db: Session = Depends(get_db)):
    rows = (db.query(InsumoPrecioHist)
              .order_by(InsumoPrecioHist.fecha.desc()).limit(200).all())
    return [{
        'id': r.id, 'insumo_id': r.insumo_id, 'nombre': r.nombre,
        'precio_anterior': float(r.precio_anterior or 0),
        'precio_nuevo':    float(r.precio_nuevo or 0),
        'fecha':           r.fecha.isoformat() if r.fecha else None,
    } for r in rows]


# ── Recetas ───────────────────────────────────────────────────────
@router.get("/recetas")
def get_recetas(db: Session = Depends(get_db)):
    recetas = db.query(RecetaJAN).filter(RecetaJAN.activo == True).order_by(RecetaJAN.categoria, RecetaJAN.nombre).all()
    precios, actualizados = _precios_y_fechas(db)
    return [_calcular_receta(r, precios, actualizados) for r in recetas]


@router.post("/recetas", status_code=201)
def create_receta(body: RecetaUpsert, db: Session = Depends(get_db)):
    receta = RecetaJAN(
        nombre            = body.nombre,
        categoria         = body.categoria,
        ingredientes_json = json.dumps([i.model_dump() for i in body.ingredientes]),
        packaging_costo   = body.packaging_costo,
        mult_mayor        = body.mult_mayor,
        mult_publico      = body.mult_publico,
        notas             = body.notas,
    )
    db.add(receta)
    db.commit()
    db.refresh(receta)
    precios, actualizados = _precios_y_fechas(db)
    return _calcular_receta(receta, precios, actualizados)


@router.put("/recetas/{receta_id}")
def update_receta(receta_id: int, body: RecetaUpsert, db: Session = Depends(get_db)):
    receta = db.query(RecetaJAN).filter(RecetaJAN.id == receta_id).first()
    if not receta:
        raise HTTPException(404, "Receta no encontrada")
    receta.nombre            = body.nombre
    receta.categoria         = body.categoria
    receta.ingredientes_json = json.dumps([i.model_dump() for i in body.ingredientes])
    receta.packaging_costo   = body.packaging_costo
    receta.mult_mayor        = body.mult_mayor
    receta.mult_publico      = body.mult_publico
    receta.notas             = body.notas
    db.commit()
    db.refresh(receta)
    precios, actualizados = _precios_y_fechas(db)
    return _calcular_receta(receta, precios, actualizados)


@router.delete("/recetas/{receta_id}")
def delete_receta(receta_id: int, db: Session = Depends(get_db)):
    receta = db.query(RecetaJAN).filter(RecetaJAN.id == receta_id).first()
    if not receta:
        raise HTTPException(404, "Receta no encontrada")
    receta.activo = False
    db.commit()
    return {'ok': True}


# ── Exportación de lista de precios ───────────────────────────────
_CAT_ORDER = ['Velas', 'Home', 'Jabones', 'Shampoos', 'Cosméticos', 'Otros']


def _lista_agrupada(db: Session):
    recetas = db.query(RecetaJAN).filter(RecetaJAN.activo == True).all()
    precios, actualizados = _precios_y_fechas(db)
    calc = [_calcular_receta(r, precios, actualizados) for r in recetas]
    cats = _CAT_ORDER + sorted({c['categoria'] for c in calc} - set(_CAT_ORDER))
    grupos = []
    for cat in cats:
        items = [c for c in calc if c['categoria'] == cat]
        if items:
            items.sort(key=lambda x: x['nombre'])
            grupos.append({'cat': cat, 'items': items})
    return grupos, len(calc)


@router.get("/lista-precios/pdf")
def lista_precios_pdf(db: Session = Depends(get_db)):
    from app.services.pdf_generator import generate_lista_precios_pdf
    grupos, count = _lista_agrupada(db)
    data = []
    for g in grupos:
        items = []
        for it in g['items']:
            mp = it['margen_publico_pct']
            mg_class = 'ok' if mp >= 50 else 'mid' if mp >= 30 else 'low'
            items.append({
                'nombre': it['nombre'], 'costo': _g(it['costo_total']),
                'mayor': _g(it['precio_mayor']), 'publico': _g(it['precio_publico']),
                'margen': f"{mp:g}", 'mg_class': mg_class,
            })
        data.append({'cat': g['cat'], 'items': items})
    pdf = generate_lista_precios_pdf(data, count)
    fname = f"lista-precios-JAN-{datetime.now().strftime('%Y%m%d')}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename={fname}"})


@router.get("/lista-precios/xlsx")
def lista_precios_xlsx(db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment

    grupos, count = _lista_agrupada(db)
    wb = Workbook()
    ws = wb.active
    ws.title = "Lista de Precios"

    dark = "FF1E2B1A"
    head_font = Font(bold=True, color="FFFFFFFF")
    head_fill = PatternFill("solid", fgColor=dark)
    cat_fill  = PatternFill("solid", fgColor="FFEDE6DA")
    cat_font  = Font(bold=True, color=dark)
    right     = Alignment(horizontal="right")

    headers = ["Producto", "Costo", "Mayorista", "Público", "Margen público %"]
    ws.append(headers)
    for col, _ in enumerate(headers, 1):
        c = ws.cell(row=1, column=col)
        c.font = head_font; c.fill = head_fill
        if col > 1: c.alignment = right

    for g in grupos:
        ws.append([g['cat'], "", "", "", ""])
        r = ws.max_row
        for col in range(1, 6):
            cell = ws.cell(row=r, column=col)
            cell.fill = cat_fill; cell.font = cat_font
        for it in g['items']:
            ws.append([
                it['nombre'],
                float(it['costo_total']),
                float(it['precio_mayor']),
                float(it['precio_publico']),
                float(it['margen_publico_pct']),
            ])
            rr = ws.max_row
            for col in (2, 3, 4):
                ws.cell(row=rr, column=col).number_format = '#,##0'
            ws.cell(row=rr, column=5).number_format = '0.0"%"'

    widths = [34, 14, 14, 14, 16]
    for col, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = w
    ws.freeze_panes = "A2"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"lista-precios-JAN-{datetime.now().strftime('%Y%m%d')}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
