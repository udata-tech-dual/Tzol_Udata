from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from sqlalchemy.orm import Session
from pydantic import BaseModel
from db.session import get_db
from api.auth import get_current_user
from models.ticket import Ticket, TicketColaHumana
from models.cfdi import CFDIDocument
from services.storage import store_xml
from sat.parser import parse_cfdi
from sqlalchemy.dialects.postgresql import insert
from datetime import datetime
import uuid
import gzip
import os

router = APIRouter()


class ResolverTicketRequest(BaseModel):
    notas: str = None


@router.get("/operador/cola")
def get_cola(
    status: str = "PENDIENTE",
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Lista la cola de tickets pendientes para el operador."""
    cola = db.query(TicketColaHumana).filter_by(
        status=status
    ).order_by(
        TicketColaHumana.prioridad.desc(),
        TicketColaHumana.created_at.asc()
    ).limit(limit).all()

    resultado = []
    for item in cola:
        ticket = db.query(Ticket).filter_by(id=item.ticket_id).first()
        if not ticket:
            continue

        resultado.append({
            "cola_id": str(item.id),
            "ticket_id": str(item.ticket_id),
            "motivo": item.motivo,
            "prioridad": item.prioridad,
            "status": item.status,
            "created_at": item.created_at.isoformat(),
            "ticket": {
                "comercio": ticket.comercio,
                "rfc_emisor": ticket.rfc_emisor,
                "total": float(ticket.total or 0),
                "fecha": ticket.fecha.isoformat() if ticket.fecha else None,
                "folio": ticket.folio,
                "portal_url": ticket.portal_url,
                "datos_extraidos": ticket.datos_extraidos,
                "imagen_path": ticket.imagen_path,
            }
        })

    return {
        "total": len(resultado),
        "status": status,
        "data": resultado
    }


@router.get("/operador/cola/{cola_id}")
def get_cola_item(
    cola_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Detalle completo de un item de la cola para el operador."""
    item = db.query(TicketColaHumana).filter_by(id=cola_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")

    ticket = db.query(Ticket).filter_by(id=item.ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")

    datos = ticket.datos_extraidos or {}

    return {
        "cola_id": str(item.id),
        "ticket_id": str(item.ticket_id),
        "motivo": item.motivo,
        "status": item.status,
        "created_at": item.created_at.isoformat(),
        "ticket": {
            "comercio": ticket.comercio,
            "rfc_emisor": ticket.rfc_emisor,
            "total": float(ticket.total or 0),
            "fecha": ticket.fecha.isoformat() if ticket.fecha else None,
            "folio": ticket.folio,
            "portal_url": ticket.portal_url,
            "imagen_path": ticket.imagen_path,
            "datos_extraidos": datos,
        },
        # Datos pre-llenados para que el operador los copie fácilmente
        "datos_facturacion": {
            "comercio": ticket.comercio,
            "rfc_emisor": datos.get("rfc_emisor"),
            "razon_social_emisor": datos.get("razon_social_emisor"),
            "folio": datos.get("folio"),
            "tc": datos.get("codigo_transaccion_tc"),
            "tr": datos.get("numero_transaccion_tr"),
            "numero_tienda": datos.get("numero_tienda"),
            "total": datos.get("total"),
            "fecha": datos.get("fecha"),
            "portal_url": ticket.portal_url,
        }
    }


@router.post("/operador/cola/{cola_id}/subir-xml")
async def subir_xml_manual(
    cola_id: str,
    xml_file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """
    Operador sube el XML del CFDI obtenido manualmente.
    El sistema parsea, guarda y vincula al ticket automáticamente.
    """
    item = db.query(TicketColaHumana).filter_by(id=cola_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")

    ticket = db.query(Ticket).filter_by(id=item.ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")

    # Leer XML
    xml_bytes = await xml_file.read()

    # Parsear XML
    datos_cfdi = parse_cfdi(xml_bytes)
    if not datos_cfdi:
        raise HTTPException(status_code=400, detail="XML inválido o sin timbre fiscal")

    uuid_cfdi = datos_cfdi["uuid"]

    # Verificar duplicado
    existing = db.query(CFDIDocument).filter_by(
        user_id=str(ticket.user_id),
        uuid=uuid_cfdi
    ).first()

    if not existing:
        # Guardar XML en disco
        storage_path, xml_hash = store_xml(
            xml_bytes,
            str(ticket.user_id),
            uuid_cfdi
        )

        # Guardar CFDI en BD
        stmt = insert(CFDIDocument).values(
            user_id=ticket.user_id,
            uuid=uuid_cfdi,
            rfc_emisor=datos_cfdi["rfc_emisor"],
            nombre_emisor=datos_cfdi["nombre_emisor"],
            rfc_receptor=datos_cfdi["rfc_receptor"],
            nombre_receptor=datos_cfdi["nombre_receptor"],
            fecha_emision=datetime.fromisoformat(datos_cfdi["fecha_emision"]),
            fecha_timbrado=datetime.fromisoformat(datos_cfdi["fecha_timbrado"]) if datos_cfdi.get("fecha_timbrado") else None,
            subtotal=datos_cfdi["subtotal"],
            descuento=datos_cfdi["descuento"],
            total=datos_cfdi["total"],
            moneda=datos_cfdi["moneda"],
            tipo_cambio=datos_cfdi["tipo_cambio"],
            tipo_comprobante=datos_cfdi["tipo_comprobante"],
            uso_cfdi=datos_cfdi["uso_cfdi"],
            metodo_pago=datos_cfdi["metodo_pago"],
            forma_pago=datos_cfdi["forma_pago"],
            xml_storage_path=storage_path,
            xml_hash=xml_hash,
            ticket_id=ticket.id,
            matching_status="MATCHED"
        ).on_conflict_do_nothing(
            index_elements=["user_id", "uuid"]
        )
        db.execute(stmt)
        cfdi = db.query(CFDIDocument).filter_by(
            user_id=str(ticket.user_id),
            uuid=uuid_cfdi
        ).first()
    else:
        cfdi = existing

    # Vincular CFDI al ticket
    ticket.cfdi_id = cfdi.id if cfdi else None
    ticket.cfdi_uuid = uuid_cfdi
    ticket.status = "FACTURADO"
    db.commit()

    # Resolver item de cola
    item.status = "RESUELTO"
    item.resuelto_at = datetime.utcnow()
    db.commit()

    return {
        "success": True,
        "mensaje": "✅ XML procesado y vinculado al ticket",
        "ticket_id": str(ticket.id),
        "cfdi_uuid": uuid_cfdi,
        "emisor": datos_cfdi["nombre_emisor"],
        "total": float(datos_cfdi["total"]),
    }


@router.post("/operador/cola/{cola_id}/marcar-error")
def marcar_error(
    cola_id: str,
    body: ResolverTicketRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Marca un ticket como error o no soportado."""
    item = db.query(TicketColaHumana).filter_by(id=cola_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")

    ticket = db.query(Ticket).filter_by(id=item.ticket_id).first()
    if ticket:
        ticket.status = "NO_SOPORTADO"
        ticket.error_message = body.notas

    item.status = "CERRADO"
    item.notas = body.notas
    item.resuelto_at = datetime.utcnow()
    db.commit()

    return {"success": True, "mensaje": "Ticket marcado como no soportado"}


@router.get("/operador/stats")
def get_stats(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Estadísticas del panel de operador."""
    from sqlalchemy import func

    total_tickets = db.query(func.count(Ticket.id)).scalar()
    pendientes = db.query(func.count(TicketColaHumana.id)).filter_by(
        status="PENDIENTE"
    ).scalar()
    resueltos = db.query(func.count(TicketColaHumana.id)).filter_by(
        status="RESUELTO"
    ).scalar()
    facturados = db.query(func.count(Ticket.id)).filter_by(
        status="FACTURADO"
    ).scalar()
    en_cola_auto = db.query(func.count(Ticket.id)).filter_by(
        status="EN_COLA_AUTO"
    ).scalar()

    return {
        "total_tickets": total_tickets or 0,
        "cola_pendiente": pendientes or 0,
        "resueltos": resueltos or 0,
        "facturados": facturados or 0,
        "en_cola_auto": en_cola_auto or 0,
    }