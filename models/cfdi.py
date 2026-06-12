from sqlalchemy import Column, String, Numeric, DateTime, Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
from db.session import Base

class CFDIDocument(Base):
    __tablename__ = "cfdi_documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    uuid = Column(String(36), nullable=False)
    rfc_emisor = Column(String(13), nullable=False)
    nombre_emisor = Column(Text)
    rfc_receptor = Column(String(13), nullable=False)
    nombre_receptor = Column(Text)
    fecha_emision = Column(DateTime(timezone=True), nullable=False)
    fecha_timbrado = Column(DateTime(timezone=True))
    subtotal = Column(Numeric(18, 6))
    descuento = Column(Numeric(18, 6), default=0)
    total = Column(Numeric(18, 6), nullable=False)
    tipo_cambio = Column(Numeric(18, 6), default=1)
    moneda = Column(String(3), default='MXN')
    tipo_comprobante = Column(String(1))
    uso_cfdi = Column(String(10))
    metodo_pago = Column(String(3))
    forma_pago = Column(String(2))
    xml_storage_path = Column(Text, nullable=False)
    xml_hash = Column(String(64))
    package_id = Column(UUID(as_uuid=True), ForeignKey("sat_packages.id"))
    ticket_id = Column(UUID(as_uuid=True), ForeignKey("tickets.id"), nullable=True)
    matching_status = Column(String(20), default='UNMATCHED')
    matching_confidence = Column(Numeric(4, 2))
    created_at = Column(DateTime(timezone=True), server_default=func.now())