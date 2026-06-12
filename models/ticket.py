from sqlalchemy import Column, String, Numeric, DateTime, Text, Integer, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
import uuid
from db.session import Base
from sqlalchemy import Boolean


class Ticket(Base):
    __tablename__ = "tickets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    imagen_path = Column(Text, nullable=True)
    status = Column(String(20), default='PENDIENTE')
    comercio = Column(String(100), nullable=True)
    rfc_emisor = Column(String(13), nullable=True)
    total = Column(Numeric(18, 6), nullable=True)
    fecha = Column(DateTime(timezone=True), nullable=True)
    folio = Column(Text, nullable=True)
    datos_extraidos = Column(JSONB, nullable=True)
    cfdi_uuid = Column(String(36), nullable=True)
    cfdi_id = Column(UUID(as_uuid=True), ForeignKey("cfdi_documents.id"), nullable=True)
    portal_url = Column(Text, nullable=True)
    conector = Column(String(50), nullable=True)
    intentos = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TicketColaHumana(Base):
    __tablename__ = "tickets_cola_humana"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_id = Column(UUID(as_uuid=True), ForeignKey("tickets.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    motivo = Column(String(50), default='NO_SOPORTADO')
    prioridad = Column(Integer, default=1)
    status = Column(String(20), default='PENDIENTE')
    notas = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resuelto_at = Column(DateTime(timezone=True), nullable=True)


class PortalFacturacion(Base):
    __tablename__ = "portales_facturacion"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    comercio = Column(String(100), nullable=False)
    grupo = Column(String(50), nullable=True)
    portal_url = Column(Text, nullable=True)
    conector = Column(String(50), default='manual')
    activo = Column(Boolean, default=True)
    status_portal = Column(String(20), default='ACTIVO')
    created_at = Column(DateTime(timezone=True), server_default=func.now())