"""
Cliente del RAG de Tzol — conecta el módulo SAT con Cora en Ubuntu.
"""

import httpx
import logging
from db.session import SessionLocal
from models.credentials import UserCredential
from sqlalchemy import text

logger = logging.getLogger(__name__)

RAG_URL = "http://192.168.1.58:8001"
RAG_INTERNAL_KEY = "tzol-rag-internal-key-2026"


def _headers():
    return {
        "Content-Type": "application/json",
        "x-internal-key": RAG_INTERNAL_KEY
    }


def build_user_context(user_id: str) -> str:
    """
    Construye el contexto fiscal del usuario con sus CFDIs descargados.
    Este contexto se envía al RAG para personalizar la respuesta de Cora.
    """
    db = SessionLocal()
    try:
        cred = db.query(UserCredential).filter_by(
            user_id=user_id, is_active=True
        ).first()
        rfc = cred.rfc if cred else "No registrado"

        totales = db.execute(text(f"""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN tipo_comprobante = 'I' THEN total ELSE 0 END) as ingresos,
                SUM(CASE WHEN tipo_comprobante = 'E' THEN total ELSE 0 END) as egresos,
                SUM(CASE WHEN tipo_comprobante = 'N' THEN total ELSE 0 END) as nomina,
                MIN(fecha_emision) as primera_fecha,
                MAX(fecha_emision) as ultima_fecha
            FROM cfdi_documents
            WHERE user_id = '{user_id}'
        """)).fetchone()

        top_emisores = db.execute(text(f"""
            SELECT nombre_emisor, rfc_emisor, SUM(total) as monto_total
            FROM cfdi_documents
            WHERE user_id = '{user_id}' AND tipo_comprobante = 'I'
            GROUP BY nombre_emisor, rfc_emisor
            ORDER BY monto_total DESC
            LIMIT 5
        """)).fetchall()

        ultimos = db.execute(text(f"""
            SELECT nombre_emisor, total, tipo_comprobante, fecha_emision
            FROM cfdi_documents
            WHERE user_id = '{user_id}'
            ORDER BY fecha_emision DESC
            LIMIT 5
        """)).fetchall()

        context = f"""
DATOS FISCALES DEL USUARIO:
RFC: {rfc}
Total de CFDI descargados del SAT: {int(totales[0] or 0)}
Total ingresos: ${float(totales[1] or 0):,.2f} MXN
Total egresos: ${float(totales[2] or 0):,.2f} MXN
Total nómina: ${float(totales[3] or 0):,.2f} MXN
Período: {totales[4]} a {totales[5]}

PRINCIPALES PROVEEDORES/EMISORES:
{chr(10).join([f"- {r[0]} (RFC: {r[1]}): ${float(r[2]):,.2f}" for r in top_emisores]) or "Sin datos"}

ÚLTIMOS CFDI RECIBIDOS:
{chr(10).join([f"- {r[0]}: ${float(r[1]):,.2f} ({r[2]}) — {r[3]}" for r in ultimos]) or "Sin datos"}
"""
        return context.strip()

    except Exception as e:
        logger.error(f"Error construyendo contexto: {str(e)}")
        return "Sin contexto fiscal disponible"
    finally:
        db.close()


async def query_cora(
    user_id: str,
    question: str,
    regime: str = None,
    activity: str = None
) -> dict:
    """
    Envía una pregunta a Cora en Ubuntu con el contexto fiscal del usuario.
    """
    try:
        user_context = build_user_context(user_id)

        payload = {
            "user_id": user_id,
            "question": question,
            "regime": regime,
            "activity": activity,
            "user_context": user_context
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{RAG_URL}/cora/query/user",
                json=payload,
                headers=_headers()
            )
            response.raise_for_status()
            return response.json()

    except httpx.ConnectError:
        logger.error("No se puede conectar al RAG en Ubuntu")
        raise Exception("El servicio de Cora no está disponible en este momento")
    except httpx.TimeoutException:
        logger.error("Timeout conectando al RAG")
        raise Exception("Cora tardó demasiado en responder, intenta de nuevo")
    except Exception as e:
        logger.error(f"Error en query_cora: {str(e)}")
        raise