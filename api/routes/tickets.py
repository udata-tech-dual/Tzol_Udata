from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from sqlalchemy.orm import Session
from db.session import get_db
from api.auth import get_current_user
from models.ticket import Ticket, TicketColaHumana, PortalFacturacion
from models.cfdi import CFDIDocument
import uuid
import os
import base64
import anthropic
import json
from datetime import datetime
from pathlib import Path

router = APIRouter()

from config import settings
ANTHROPIC_API_KEY = settings.ANTHROPIC_API_KEY
TICKETS_STORAGE = Path("storage/tickets")


def _save_ticket_image(file_bytes: bytes, user_id: str, ext: str) -> str:
    now = datetime.utcnow()
    folder = TICKETS_STORAGE / user_id / str(now.year) / f"{now.month:02d}"
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4()}{ext}"
    path = folder / filename
    with open(path, "wb") as f:
        f.write(file_bytes)
    return str(path.relative_to(TICKETS_STORAGE))


def _leer_ticket_con_vision(image_bytes: bytes, media_type: str) -> dict:
    from config import settings
    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

    if media_type == "application/pdf":
        media_type = "image/jpeg"

    img_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    try:
        mensaje = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=1024,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": img_b64,
                            },
                        },
                        {
                            "type": "text",
                            "text": """Analiza este ticket de compra mexicano y extrae los datos en formato JSON.
Si no encuentras algún dato usa null.

{
  "comercio": "nombre del comercio",
  "rfc_emisor": "RFC del comercio emisor",
  "razon_social_emisor": "razón social completa",
  "fecha": "YYYY-MM-DD",
  "hora": "HH:MM",
  "folio": "número de folio o ticket",
  "numero_tienda": "número de tienda",
  "codigo_transaccion_tc": "TC# completo",
  "numero_transaccion_tr": "TR# completo",
  "subtotal": 0.00,
  "total": 0.00,
  "iva": 0.00,
  "forma_pago": "efectivo/tarjeta/etc",
  "productos": [
    {"descripcion": "", "cantidad": 1, "precio_unitario": 0.00, "total": 0.00}
  ],
  "portal_facturacion": "URL del portal si aparece en el ticket o null",
  "confianza": "alta/media/baja"
}

Responde ÚNICAMENTE con el JSON."""
                        }
                    ],
                }
            ],
        )

        texto = mensaje.content[0].text.strip()
        if texto.startswith("```"):
            texto = texto.split("```")[1]
            if texto.startswith("json"):
                texto = texto[4:]
        return json.loads(texto.strip())

    except Exception as e:
        raise Exception(f"Error en Claude Vision: {str(e)}")


def _buscar_cfdi_en_sat(user_id: str, rfc_emisor: str, total: float,
                         fecha: str, db: Session) -> CFDIDocument | None:
    from datetime import timedelta
    from sqlalchemy import and_

    if not rfc_emisor or not total:
        return None

    try:
        fecha_dt = datetime.fromisoformat(fecha) if fecha else None
    except:
        return None

    if not fecha_dt:
        return None

    fecha_min = fecha_dt - timedelta(days=3)
    fecha_max = fecha_dt + timedelta(days=3)
    total_min = float(total) * 0.99
    total_max = float(total) * 1.01

    return db.query(CFDIDocument).filter(
        and_(
            CFDIDocument.user_id == user_id,
            CFDIDocument.rfc_emisor == rfc_emisor,
            CFDIDocument.total.between(total_min, total_max),
            CFDIDocument.fecha_emision.between(fecha_min, fecha_max),
        )
    ).first()


def _buscar_portal(comercio: str, db: Session) -> PortalFacturacion | None:
    if not comercio:
        return None

    comercio_limpio = comercio.strip()
    for prefijo in ["Mi ", "Super ", "Súper ", "Nueva ", "Gran "]:
        if comercio_limpio.startswith(prefijo):
            comercio_limpio = comercio_limpio[len(prefijo):]

    portal = db.query(PortalFacturacion).filter(
        PortalFacturacion.comercio.ilike(f"%{comercio_limpio}%"),
        PortalFacturacion.activo == True
    ).first()

    if portal:
        return portal

    palabras = [p for p in comercio_limpio.split() if len(p) > 3]
    for palabra in palabras:
        portal = db.query(PortalFacturacion).filter(
            PortalFacturacion.comercio.ilike(f"%{palabra}%"),
            PortalFacturacion.activo == True
        ).first()
        if portal:
            return portal

    return None


def _mandar_a_cola_humana(ticket_id: str, user_id: str, motivo: str, db: Session):
    cola = TicketColaHumana(
        ticket_id=uuid.UUID(ticket_id),
        user_id=uuid.UUID(user_id),
        motivo=motivo,
        prioridad=1
    )
    db.add(cola)
    db.commit()


# ── POST /tickets/upload ─────────────────────────────────────────────────────
@router.post("/tickets/upload")
async def upload_ticket(
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    ext_map = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/pdf": ".pdf"
    }

    content_type = archivo.content_type
    if content_type not in ext_map:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Sube JPG, PNG, WEBP o PDF"
        )

    ext = ext_map[content_type]
    file_bytes = await archivo.read()

    imagen_path = _save_ticket_image(file_bytes, str(current_user.id), ext)

    ticket = Ticket(
        user_id=current_user.id,
        imagen_path=imagen_path,
        status="PROCESANDO"
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)

    try:
        datos = _leer_ticket_con_vision(file_bytes, content_type)

        ticket.datos_extraidos = datos
        ticket.comercio = datos.get("comercio")
        ticket.rfc_emisor = datos.get("rfc_emisor")
        ticket.folio = datos.get("folio") or datos.get("codigo_transaccion_tc")
        ticket.portal_url = datos.get("portal_facturacion")

        if datos.get("total"):
            ticket.total = float(datos["total"])
        if datos.get("fecha"):
            try:
                ticket.fecha = datetime.fromisoformat(datos["fecha"])
            except:
                pass

        db.commit()

        cfdi = _buscar_cfdi_en_sat(
            user_id=str(current_user.id),
            rfc_emisor=datos.get("rfc_emisor"),
            total=datos.get("total"),
            fecha=datos.get("fecha"),
            db=db
        )

        if cfdi:
            ticket.cfdi_id = cfdi.id
            ticket.cfdi_uuid = cfdi.uuid
            ticket.status = "CFDI_ENCONTRADO"
            db.commit()
            return {
                "success": True,
                "ticket_id": str(ticket.id),
                "status": "CFDI_ENCONTRADO",
                "comercio": ticket.comercio,
                "total": float(ticket.total or 0),
                "cfdi_uuid": cfdi.uuid,
                "mensaje": f"✅ CFDI encontrado en el SAT — {cfdi.nombre_emisor}",
                "datos_extraidos": datos
            }

        portal = _buscar_portal(datos.get("comercio"), db)

        if portal and portal.conector != "manual":
            ticket.status = "EN_COLA_AUTO"
            ticket.conector = portal.conector
            ticket.portal_url = portal.portal_url
            db.commit()
            return {
                "success": True,
                "ticket_id": str(ticket.id),
                "status": "EN_COLA_AUTO",
                "comercio": ticket.comercio,
                "total": float(ticket.total or 0),
                "conector": portal.conector,
                "mensaje": f"⚡ Facturación automática en proceso — {portal.comercio}",
                "datos_extraidos": datos
            }

        ticket.status = "EN_COLA_HUMANA"
        db.commit()
        _mandar_a_cola_humana(
            ticket_id=str(ticket.id),
            user_id=str(current_user.id),
            motivo="NO_SOPORTADO",
            db=db
        )
        return {
            "success": True,
            "ticket_id": str(ticket.id),
            "status": "EN_COLA_HUMANA",
            "comercio": ticket.comercio,
            "total": float(ticket.total or 0),
            "mensaje": "📋 Ticket en cola — un operador lo procesará pronto",
            "datos_extraidos": datos
        }

    except Exception as e:
        ticket.status = "ERROR"
        ticket.error_message = str(e)
        db.commit()
        raise HTTPException(status_code=500, detail=f"Error procesando ticket: {str(e)}")


# ── GET /tickets ─────────────────────────────────────────────────────────────
@router.get("/tickets")
def list_tickets(
    status: str = None,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    query = db.query(Ticket).filter(
        Ticket.user_id == str(current_user.id)
    )
    if status:
        query = query.filter(Ticket.status == status)

    tickets = query.order_by(Ticket.created_at.desc()).limit(50).all()

    return [
        {
            "id": str(t.id),
            "status": t.status,
            "comercio": t.comercio,
            "total": float(t.total or 0),
            "fecha": t.fecha.isoformat() if t.fecha else None,
            "cfdi_uuid": t.cfdi_uuid,
            "conector": t.conector,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in tickets
    ]


# ── GET /tickets/{ticket_id} — SIEMPRE AL FINAL ──────────────────────────────
@router.get("/tickets/{ticket_id}")
def get_ticket(
    ticket_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    # Validar que sea un UUID válido
    try:
        uuid.UUID(ticket_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="ID de ticket inválido")

    ticket = db.query(Ticket).filter(
        Ticket.id == ticket_id,
        Ticket.user_id == str(current_user.id)
    ).first()

    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")

    return {
        "id": str(ticket.id),
        "status": ticket.status,
        "comercio": ticket.comercio,
        "rfc_emisor": ticket.rfc_emisor,
        "total": float(ticket.total or 0),
        "fecha": ticket.fecha.isoformat() if ticket.fecha else None,
        "folio": ticket.folio,
        "cfdi_uuid": ticket.cfdi_uuid,
        "portal_url": ticket.portal_url,
        "conector": ticket.conector,
        "error_message": ticket.error_message,
        "datos_extraidos": ticket.datos_extraidos,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
    }