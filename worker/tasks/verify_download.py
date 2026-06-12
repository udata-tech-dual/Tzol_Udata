import logging
from db.session import SessionLocal
from models.sat_request import SATRequest
from sat.client import SATError
from datetime import datetime

logger = logging.getLogger(__name__)


def poll_pending_requests():
    db = SessionLocal()
    try:
        pendientes = db.query(SATRequest).filter(
            SATRequest.status.in_(['VERIFYING', 'REQUESTED'])
        ).all()

        logger.info(f"Revisando {len(pendientes)} solicitudes pendientes")

        for req in pendientes:
            try:
                check_request_status(str(req.id))
            except Exception as e:
                logger.error(f"Error verificando {req.id}: {str(e)}")
    finally:
        db.close()


def check_request_status(request_id: str):
    from worker.tasks.fetch_packages import fetch_package
    from worker.tasks.request_download import get_sat_client

    db = SessionLocal()
    try:
        req = db.query(SATRequest).filter_by(id=request_id).first()
        if not req or req.status not in ['VERIFYING', 'REQUESTED']:
            return

        client = get_sat_client(str(req.user_id))
        result = client.verifica_descarga(req.sat_request_id)

        logger.info(
            f"Solicitud {req.sat_request_id} — "
            f"Estado: {result['estado']} "
            f"Paquetes: {result['total_paquetes']}"
        )

        if result['estado'] == '3' and result['paquetes']:
            req.status = 'DOWNLOADING'
            req.total_packages = result['total_paquetes']
            db.commit()
            for pkg_id in result['paquetes']:
                fetch_package(str(req.id), pkg_id)

        elif result['estado'] in ['1', '2']:
            req.status = 'VERIFYING'
            db.commit()

        else:
            req.status = 'FAILED'
            req.error_message = f"Estado: {result['estado']} Código: {result['codigo']}"
            db.commit()

    except SATError as e:
        logger.error(f"Error SAT verificando {request_id}: {str(e)}")
    finally:
        db.close()