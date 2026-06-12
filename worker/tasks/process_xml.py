import logging
from db.session import SessionLocal
from models.cfdi import CFDIDocument
from models.sat_package import SATPackage
from sat.parser import parse_cfdi
from services.storage import store_xml
from sqlalchemy.dialects.postgresql import insert
from datetime import datetime

logger = logging.getLogger(__name__)


def process_xml(xml_bytes: bytes, user_id: str, package_id: str):
    db = SessionLocal()
    try:
        data = parse_cfdi(xml_bytes)
        if not data:
            logger.warning("XML inválido, se omite")
            return

        uuid = data['uuid']

        existing = db.query(CFDIDocument).filter_by(
            user_id=user_id, uuid=uuid
        ).first()

        if existing:
            logger.info(f"CFDI {uuid} ya existe, omitiendo")
            return

        storage_path, xml_hash = store_xml(xml_bytes, user_id, uuid)

        stmt = insert(CFDIDocument).values(
            user_id=user_id,
            uuid=uuid,
            rfc_emisor=data['rfc_emisor'],
            nombre_emisor=data['nombre_emisor'],
            rfc_receptor=data['rfc_receptor'],
            nombre_receptor=data['nombre_receptor'],
            fecha_emision=datetime.fromisoformat(data['fecha_emision']),
            fecha_timbrado=datetime.fromisoformat(data['fecha_timbrado']) if data['fecha_timbrado'] else None,
            subtotal=data['subtotal'],
            descuento=data['descuento'],
            total=data['total'],
            moneda=data['moneda'],
            tipo_cambio=data['tipo_cambio'],
            tipo_comprobante=data['tipo_comprobante'],
            uso_cfdi=data['uso_cfdi'],
            metodo_pago=data['metodo_pago'],
            forma_pago=data['forma_pago'],
            xml_storage_path=storage_path,
            xml_hash=xml_hash,
            package_id=package_id,
            matching_status='UNMATCHED'
        ).on_conflict_do_nothing(
            index_elements=['user_id', 'uuid']
        )

        db.execute(stmt)
        db.commit()
        logger.info(f"CFDI {uuid} guardado")

        try:
            from services.matching import match_cfdi_to_ticket
            cfdi = db.query(CFDIDocument).filter_by(
                user_id=user_id, uuid=uuid
            ).first()
            if cfdi:
                match_cfdi_to_ticket(db, cfdi)
        except Exception as e:
            logger.warning(f"Error en matching: {str(e)}")

    except Exception as e:
        logger.error(f"Error procesando XML: {str(e)}")
    finally:
        db.close()