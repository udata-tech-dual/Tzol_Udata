"""
Cliente de FacturAPI para Tzol.
Maneja emisión de facturas propias del usuario y facturación de tickets.
"""
import httpx
import logging
from config import settings

logger = logging.getLogger(__name__)

FACTURAPI_BASE = "https://www.facturapi.io/v2"


def _get_api_key() -> str:
    """Retorna la key según el modo configurado."""
    if settings.FACTURAPI_MODE == "live":
        return settings.FACTURAPI_LIVE_KEY
    return settings.FACTURAPI_TEST_KEY


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {_get_api_key()}",
        "Content-Type": "application/json"
    }


# ─── CLIENTES ────────────────────────────────────────────────────────────────

async def crear_cliente(
    rfc: str,
    razon_social: str,
    regimen_fiscal: str,
    codigo_postal: str,
    email: str = None
) -> dict:
    payload = {
        "legal_name": razon_social,
        "tax_id": rfc,
        "tax_system": regimen_fiscal,
        "address": {"zip": codigo_postal},
    }
    if email:
        payload["email"] = email

    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.post(
            f"{FACTURAPI_BASE}/customers",
            json=payload,
            headers=_headers()
        )
        if not res.is_success:
            error_detail = res.json()
            raise Exception(f"FacturAPI crear_cliente error {res.status_code}: {error_detail}")
        return res.json()

async def buscar_cliente(rfc: str) -> dict | None:
    """Busca un cliente por RFC en FacturAPI."""
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.get(
            f"{FACTURAPI_BASE}/customers",
            params={"q": rfc},
            headers=_headers()
        )
        res.raise_for_status()
        data = res.json()
        if data.get("total_results", 0) > 0:
            return data["data"][0]
    return None


async def obtener_o_crear_cliente(
    rfc: str,
    razon_social: str,
    regimen_fiscal: str,
    codigo_postal: str,
    email: str = None
) -> dict:
    """Obtiene cliente existente o lo crea si no existe."""
    cliente = await buscar_cliente(rfc)
    if cliente:
        return cliente
    return await crear_cliente(rfc, razon_social, regimen_fiscal, codigo_postal, email)


# ─── FACTURAS ────────────────────────────────────────────────────────────────

async def crear_factura(
    cliente_id: str,
    conceptos: list,
    forma_pago: str = "03",
    uso_cfdi: str = "G03",
    metodo_pago: str = "PUE",
    notas: str = None
) -> dict:
    payload = {
        "customer": cliente_id,
        "items": conceptos,
        "payment_form": forma_pago,
        "use": uso_cfdi,
        "payment_method": metodo_pago,
    }
    if notas:
        payload["pdf_custom_section"] = f"<p>{notas}</p>"

    async with httpx.AsyncClient(timeout=60) as client:
        res = await client.post(
            f"{FACTURAPI_BASE}/invoices",
            json=payload,
            headers=_headers()
        )
        if not res.is_success:
            error_detail = res.json()
            raise Exception(f"FacturAPI error {res.status_code}: {error_detail}")
        return res.json()

async def descargar_factura_pdf(invoice_id: str) -> bytes:
    """Descarga el PDF de una factura."""
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.get(
            f"{FACTURAPI_BASE}/invoices/{invoice_id}/pdf",
            headers=_headers()
        )
        res.raise_for_status()
        return res.content


async def descargar_factura_xml(invoice_id: str) -> bytes:
    """Descarga el XML de una factura."""
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.get(
            f"{FACTURAPI_BASE}/invoices/{invoice_id}/xml",
            headers=_headers()
        )
        res.raise_for_status()
        return res.content


async def cancelar_factura(invoice_id: str, motivo: str = "02") -> dict:
    """
    Cancela una factura.
    Motivos: 01=Comprobante emitido con errores con relación,
             02=Comprobante emitido con errores sin relación,
             03=No se llevó a cabo la operación,
             04=Operación nominativa relacionada en la factura global
    """
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.delete(
            f"{FACTURAPI_BASE}/invoices/{invoice_id}",
            json={"motive": motivo},
            headers=_headers()
        )
        res.raise_for_status()
        return res.json()


async def listar_facturas(page: int = 1, limit: int = 20) -> dict:
    """Lista facturas emitidas."""
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.get(
            f"{FACTURAPI_BASE}/invoices",
            params={"page": page, "limit": limit},
            headers=_headers()
        )
        res.raise_for_status()
        return res.json()