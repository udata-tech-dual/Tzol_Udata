"""
Endpoints de facturación propia del usuario via FacturAPI.
Caso 1: Freelancer emite factura a cliente externo.
Caso 2: Ticket de comercio sin portal → factura con RFC del ticket.
"""
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from db.session import get_db
from api.auth import get_current_user
from services.facturapi import (
    obtener_o_crear_cliente,
    crear_factura,
    descargar_factura_pdf,
    descargar_factura_xml,
    cancelar_factura,
    listar_facturas
)
from fastapi.responses import Response
import logging

logger = logging.getLogger(__name__)
router = APIRouter()


# ─── Schemas ─────────────────────────────────────────────────────────────────

class ConceptoRequest(BaseModel):
    descripcion: str
    cantidad: float = 1.0
    precio_unitario: float
    clave_producto: str = "84111506"  # Servicios profesionales por defecto
    clave_unidad: str = "E48"         # Unidad de servicio
    unidad: str = "Servicio"
    impuesto_incluido: bool = True


class ClienteRequest(BaseModel):
    rfc: str
    razon_social: str
    regimen_fiscal: str = "612"
    codigo_postal: str
    email: Optional[str] = None


class EmitirFacturaRequest(BaseModel):
    cliente: ClienteRequest
    conceptos: List[ConceptoRequest]
    forma_pago: str = "03"       # 03=Transferencia por defecto
    uso_cfdi: str = "G03"        # G03=Gastos en general
    metodo_pago: str = "PUE"     # PUE=Una sola exhibición
    notas: Optional[str] = None


class FacturarTicketRequest(BaseModel):
    ticket_id: str
    forma_pago: str = "01"       # 01=Efectivo (más común en tickets)
    uso_cfdi: str = "G03"


# ─── Endpoints ───────────────────────────────────────────────────────────────

@router.post("/facturas/emitir")
async def emitir_factura(
    body: EmitirFacturaRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """
    Caso 1: El usuario emite una factura a un cliente externo.
    El usuario es el emisor, el cliente es el receptor.
    """
    try:
        # 1. Obtener o crear cliente en FacturAPI
        cliente = await obtener_o_crear_cliente(
            rfc=body.cliente.rfc.upper().strip(),
            razon_social=body.cliente.razon_social.upper().strip(),
            regimen_fiscal=body.cliente.regimen_fiscal,
            codigo_postal=body.cliente.codigo_postal,
            email=body.cliente.email
        )
        cliente_id = cliente["id"]

        # 2. Construir conceptos en formato FacturAPI
        items = []
        for c in body.conceptos:
            items.append({
                "quantity": c.cantidad,
                "product": {
                    "description": c.descripcion,
                    "product_key": c.clave_producto,
                    "price": c.precio_unitario,
                    "tax_included": c.impuesto_incluido,
                    "unit_key": c.clave_unidad,
                    "unit_name": c.unidad,
                    "taxes": [{"type": "IVA", "rate": 0.16}]
                }
            })

        # 3. Emitir factura
        factura = await crear_factura(
            cliente_id=cliente_id,
            conceptos=items,
            forma_pago=body.forma_pago,
            uso_cfdi=body.uso_cfdi,
            metodo_pago=body.metodo_pago,
            notas=body.notas
        )

        return {
            "success": True,
            "factura_id": factura["id"],
            "uuid": factura.get("uuid"),
            "folio": factura.get("folio_number"),
            "total": factura.get("total"),
            "status": factura.get("status"),
            "cliente": {
                "rfc": body.cliente.rfc,
                "razon_social": body.cliente.razon_social,
            },
            "mensaje": "✅ Factura emitida correctamente",
            "livemode": factura.get("livemode", False)
        }

    except Exception as e:
        logger.error(f"Error emitiendo factura: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error al emitir factura: {str(e)}")


@router.post("/facturas/ticket/{ticket_id}")
async def facturar_ticket(
    ticket_id: str,
    body: FacturarTicketRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """
    Caso 2: Factura un ticket de comercio sin portal usando FacturAPI.
    El RFC emisor es el del comercio extraído por Claude Vision del ticket.
    """
    from models.ticket import Ticket
    import uuid as uuid_lib

    # Validar UUID
    try:
        uuid_lib.UUID(ticket_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="ID de ticket inválido")

    # Obtener ticket
    ticket = db.query(Ticket).filter(
        Ticket.id == ticket_id,
        Ticket.user_id == str(current_user.id)
    ).first()

    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")

    if not ticket.rfc_emisor:
        raise HTTPException(
            status_code=400,
            detail="El ticket no tiene RFC del emisor. No se puede facturar automáticamente."
        )

    datos = ticket.datos_extraidos or {}

    try:
        # Crear cliente con RFC del comercio como emisor
        cliente = await obtener_o_crear_cliente(
            rfc=ticket.rfc_emisor,
            razon_social=datos.get("razon_social_emisor", ticket.comercio or "COMERCIO"),
            regimen_fiscal="601",  # General de Ley Personas Morales
            codigo_postal="06600",  # CP genérico — comercios grandes
            email=None
        )

        # Construir concepto basado en productos del ticket
        productos = datos.get("productos", [])
        if productos:
            items = [
                {
                    "quantity": p.get("cantidad", 1),
                    "product": {
                        "description": p.get("descripcion", "Compra en " + (ticket.comercio or "comercio")),
                        "product_key": "01010101",  # No existe en catálogo — uso genérico
                        "price": p.get("precio_unitario", p.get("total", 0)),
                        "tax_included": True,
                        "unit_key": "H87",
                        "unit_name": "Pieza",
                        "taxes": [{"type": "IVA", "rate": 0.16}]
                    }
                }
                for p in productos
            ]
        else:
            items = [{
                "quantity": 1,
                "product": {
                    "description": f"Compra en {ticket.comercio or 'comercio'}",
                    "product_key": "01010101",
                    "price": float(ticket.total or 0),
                    "tax_included": True,
                    "unit_key": "H87",
                    "unit_name": "Pieza",
                    "taxes": [{"type": "IVA", "rate": 0.16}]
                }
            }]

        factura = await crear_factura(
            cliente_id=cliente["id"],
            conceptos=items,
            forma_pago=body.forma_pago,
            uso_cfdi=body.uso_cfdi,
        )

        # Actualizar ticket
        ticket.status = "FACTURADO"
        ticket.cfdi_uuid = factura.get("uuid")
        db.commit()

        return {
            "success": True,
            "factura_id": factura["id"],
            "uuid": factura.get("uuid"),
            "total": factura.get("total"),
            "status": factura.get("status"),
            "comercio": ticket.comercio,
            "mensaje": "✅ Ticket facturado correctamente via FacturAPI",
        }

    except Exception as e:
        logger.error(f"Error facturando ticket: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@router.get("/facturas")
async def listar_mis_facturas(
    page: int = 1,
    limit: int = 20,
    current_user=Depends(get_current_user)
):
    """Lista las facturas emitidas por el usuario."""
    try:
        resultado = await listar_facturas(page=page, limit=limit)
        return {
            "success": True,
            "page": resultado.get("page"),
            "total_pages": resultado.get("total_pages"),
            "total": resultado.get("total_results"),
            "data": resultado.get("data", [])
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/facturas/{factura_id}/pdf")
async def descargar_pdf(
    factura_id: str,
    current_user=Depends(get_current_user)
):
    """Descarga el PDF de una factura."""
    try:
        pdf_bytes = await descargar_factura_pdf(factura_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=factura_{factura_id}.pdf"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/facturas/{factura_id}/xml")
async def descargar_xml(
    factura_id: str,
    current_user=Depends(get_current_user)
):
    """Descarga el XML de una factura."""
    try:
        xml_bytes = await descargar_factura_xml(factura_id)
        return Response(
            content=xml_bytes,
            media_type="application/xml",
            headers={"Content-Disposition": f"attachment; filename=factura_{factura_id}.xml"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/facturas/{factura_id}")
async def cancelar(
    factura_id: str,
    current_user=Depends(get_current_user)
):
    """Cancela una factura emitida."""
    try:
        resultado = await cancelar_factura(factura_id)
        return {"success": True, "resultado": resultado}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))