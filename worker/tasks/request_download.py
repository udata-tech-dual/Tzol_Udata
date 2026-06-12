import logging
from db.session import SessionLocal
from models.sat_request import SATRequest
from models.credentials import UserCredential
from services.encryption import decrypt_credential
from sat.client import SATClient, SATError
from datetime import datetime, date

logger = logging.getLogger(__name__)


def get_sat_client(user_id: str) -> SATClient:
    db = SessionLocal()
    try:
        cred = db.query(UserCredential).filter_by(
            user_id=user_id,
            is_active=True
        ).first()

        if not cred:
            raise ValueError(f"No hay credenciales activas para usuario {user_id}")

        from services.encryption import decrypt_credential, decrypt_key_der
        cert_der = decrypt_credential(cred.cert_pem_encrypted.decode())
        key_der, password = decrypt_key_der(cred.key_pem_encrypted.decode())

        return SATClient(cert_der, key_der, password)
    finally:
        db.close()

def request_download(user_id: str, date_from: str, date_to: str) -> str:
    db = SessionLocal()
    sat_request = None

    try:
        sat_request = SATRequest(
            user_id=user_id,
            date_from=date.fromisoformat(date_from),
            date_to=date.fromisoformat(date_to),
            status='PENDING'
        )
        db.add(sat_request)
        db.commit()
        db.refresh(sat_request)

        logger.info(f"Solicitando descarga para usuario {user_id}")

        client = get_sat_client(user_id)
        sat_request.status = 'REQUESTED'
        sat_request.requested_at = datetime.utcnow()
        db.commit()

        id_solicitud = client.solicita_descarga(
            date_from=date_from,
            date_to=date_to
        )

        sat_request.sat_request_id = id_solicitud
        sat_request.status = 'VERIFYING'
        db.commit()

        logger.info(f"Solicitud creada. IdSolicitud: {id_solicitud}")
        return str(sat_request.id)

    except SATError as e:
        logger.error(f"Error SAT: {str(e)}")
        if sat_request:
            sat_request.status = 'FAILED'
            sat_request.error_message = str(e)
            db.commit()
        raise
    except Exception as e:
        logger.error(f"Error inesperado: {str(e)}")
        if sat_request:
            sat_request.status = 'FAILED'
            sat_request.error_message = str(e)
            db.commit()
        raise
    finally:
        db.close()


def trigger_scheduled_downloads():
    from datetime import timedelta
    db = SessionLocal()
    try:
        usuarios = db.query(UserCredential).filter_by(is_active=True).all()
        today = date.today()
        first_day = today.replace(day=1)
        last_month_end = first_day - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)

        for cred in usuarios:
            request_download(
                user_id=str(cred.user_id),
                date_from=last_month_start.isoformat(),
                date_to=last_month_end.isoformat()
            )
    finally:
        db.close()