from sqlalchemy import Column, Integer, String, Numeric, Date, DateTime, Boolean, ForeignKey, Text
from datetime import datetime
from app.database import Base


class ComprobanteJAN(Base):
    """Comprobante de venta interno (no fiscal) con múltiples líneas."""
    __tablename__ = "comprobantes_jan"

    id             = Column(Integer, primary_key=True, index=True)
    punto_venta    = Column(Integer, nullable=False, default=1)
    numero         = Column(Integer, nullable=False)              # secuencia dentro del punto de venta
    numero_str     = Column(String(30), nullable=False, index=True)  # "0001-00000001"
    tipo           = Column(String(30), nullable=False, default="Comprobante")  # interno/no fiscal

    fecha          = Column(Date, nullable=False)
    cliente_id     = Column(Integer, ForeignKey("clientes_jan.id"), nullable=True)
    cliente_nombre = Column(String(200), nullable=False, default="CONSUMIDOR FINAL")
    vendedor       = Column(String(120), nullable=True)
    condicion_pago = Column(String(30), nullable=False, default="CONTADO")   # CONTADO | CUENTA CORRIENTE
    metodo_pago    = Column(String(30), nullable=True)   # Efectivo | Transferencia | Tarjeta | Link de Pago
    estado_pago    = Column(String(15), nullable=False, default="pagado")    # pagado | pendiente

    subtotal       = Column(Numeric(15, 2), nullable=False, default=0)
    descuento_pct  = Column(Numeric(6, 2), nullable=False, default=0)
    recargo_pct    = Column(Numeric(6, 2), nullable=False, default=0)
    total          = Column(Numeric(15, 2), nullable=False, default=0)

    notas          = Column(Text, nullable=True, default="")
    anulado        = Column(Boolean, default=False)
    created_at     = Column(DateTime, default=datetime.utcnow)


class ComprobanteItemJAN(Base):
    """Línea de un comprobante."""
    __tablename__ = "comprobante_items_jan"

    id              = Column(Integer, primary_key=True, index=True)
    comprobante_id  = Column(Integer, ForeignKey("comprobantes_jan.id", ondelete="CASCADE"), nullable=False, index=True)
    producto_id     = Column(Integer, nullable=True)     # ProductoJAN.id si vino del catálogo
    codigo          = Column(String(50), nullable=True)
    descripcion     = Column(String(300), nullable=False)
    cantidad        = Column(Numeric(12, 2), nullable=False, default=1)
    precio_unit     = Column(Numeric(15, 2), nullable=False, default=0)
    descuento_pct   = Column(Numeric(6, 2), nullable=False, default=0)
    subtotal        = Column(Numeric(15, 2), nullable=False, default=0)
