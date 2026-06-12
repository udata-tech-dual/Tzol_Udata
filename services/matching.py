from db.session import SessionLocal
from models.cfdi import CFDIDocument
from datetime import timedelta
import logging

logger = logging.getLogger(__name__)


def match_cfdi_to_ticket(db, cfdi: CFDIDocument):
    """
    Intenta relacionar un CFDI con un ticket existente.
    Estrategia en cascada — para en el primer match encontrado.
    """
    try:
        # 1. Match exacto por UUID
        ticket, confidence = _match_by_uuid(db, cfdi)
        if ticket:
            _apply_match(db, cfdi, ticket, confidence)
            return

        # 2. Match por RFC + monto + fecha cercana
        ticket, confidence = _match_by_rfc_amount_date(db, cfdi)
        if ticket:
            _apply_match(db, cfdi, ticket, confidence)
            return

        # 3. Match solo por monto + fecha (sin RFC)
        ticket, confidence = _match_by_amount_date(db, cfdi)
        if ticket:
            _apply_match(db, cfdi, ticket, confidence)
            return

        logger.info(f"Sin match para CFDI {cfdi.uuid}")

    except Exception as e:
        logger.error(f"Error en matching CFDI {cfdi.uuid}: {str(e)}")


def _match_by_uuid(db, cfdi: CFDIDocument):
    """Match exacto por UUID — confianza 100%."""
    try:
        from models.sat_request import SATRequest
        # Importar modelo Ticket dinámicamente
        ticket = db.execute(
            f"""
            SELECT id FROM tickets
            WHERE user_id = '{cfdi.user_id}'
            AND cfdi_uuid = '{cfdi.uuid}'
            AND cfdi_id IS NULL
            LIMIT 1
            """
        ).fetchone()

        if ticket:
            logger.info(f"✓ Match UUID exacto: {cfdi.uuid}")
            return ticket, 1.0

        return None, 0.0
    except Exception:
        return None, 0.0


def _match_by_rfc_amount_date(db, cfdi: CFDIDocument):
    """
    Match por RFC emisor + monto total + fecha cercana (±3 días).
    Confianza 92% si hay un único candidato.
    """
    try:
        if not cfdi.rfc_emisor or not cfdi.total:
            return None, 0.0

        total = float(cfdi.total)
        fecha = cfdi.fecha_emision
        fecha_min = fecha - timedelta(days=3)
        fecha_max = fecha + timedelta(days=3)
        total_min = total * 0.99
        total_max = total * 1.01

        candidates = db.execute(
            f"""
            SELECT id FROM tickets
            WHERE user_id = '{cfdi.user_id}'
            AND rfc_emisor = '{cfdi.rfc_emisor}'
            AND total BETWEEN {total_min} AND {total_max}
            AND fecha BETWEEN '{fecha_min}' AND '{fecha_max}'
            AND cfdi_id IS NULL
            """
        ).fetchall()

        if len(candidates) == 1:
            logger.info(f"✓ Match RFC+monto+fecha: {cfdi.uuid}")
            return candidates[0], 0.92

        return None, 0.0
    except Exception:
        return None, 0.0


def _match_by_amount_date(db, cfdi: CFDIDocument):
    """
    Match solo por monto + fecha cercana (±1 día).
    Solo aplica si el monto es mayor a $100 para evitar falsos positivos.
    Confianza 75%.
    """
    try:
        if not cfdi.total or float(cfdi.total) < 100:
            return None, 0.0

        total = float(cfdi.total)
        fecha = cfdi.fecha_emision
        fecha_min = fecha - timedelta(days=1)
        fecha_max = fecha + timedelta(days=1)
        total_min = total * 0.99
        total_max = total * 1.01

        candidates = db.execute(
            f"""
            SELECT id FROM tickets
            WHERE user_id = '{cfdi.user_id}'
            AND total BETWEEN {total_min} AND {total_max}
            AND fecha BETWEEN '{fecha_min}' AND '{fecha_max}'
            AND cfdi_id IS NULL
            """
        ).fetchall()

        if len(candidates) == 1:
            logger.info(f"✓ Match monto+fecha: {cfdi.uuid} (confianza 75%)")
            return candidates[0], 0.75

        return None, 0.0
    except Exception:
        return None, 0.0


def _apply_match(db, cfdi: CFDIDocument, ticket_row, confidence: float):
    """Aplica el match entre CFDI y ticket."""
    try:
        ticket_id = str(ticket_row[0])

        # Actualizar CFDI
        cfdi.ticket_id = ticket_id
        cfdi.matching_status = 'MATCHED'
        cfdi.matching_confidence = confidence

        # Actualizar ticket
        db.execute(
            f"""
            UPDATE tickets
            SET cfdi_id = '{cfdi.id}',
                cfdi_uuid = '{cfdi.uuid}'
            WHERE id = '{ticket_id}'
            """
        )
        db.commit()

        logger.info(
            f"✓ CFDI {cfdi.uuid} vinculado a ticket {ticket_id} "
            f"confianza: {confidence*100:.0f}%"
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Error aplicando match: {str(e)}")


def run_matching_for_user(user_id: str):
    """
    Corre el matching para todos los CFDI sin vincular de un usuario.
    Útil para correr manualmente o después de subir tickets nuevos.
    """
    db = SessionLocal()
    try:
        cfdis = db.query(CFDIDocument).filter_by(
            user_id=user_id,
            matching_status='UNMATCHED'
        ).all()

        logger.info(f"Corriendo matching para {len(cfdis)} CFDIs sin vincular")

        matched = 0
        for cfdi in cfdis:
            before = cfdi.matching_status
            match_cfdi_to_ticket(db, cfdi)
            if cfdi.matching_status == 'MATCHED':
                matched += 1

        logger.info(f"Matching completado: {matched}/{len(cfdis)} vinculados")
        return {"total": len(cfdis), "matched": matched}

    finally:
        db.close()