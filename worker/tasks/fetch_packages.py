import logging
from db.session import SessionLocal
from models.sat_request import SATRequest
from models.sat_package import SATPackage
from sat.client import SATError
from services.storage import store_zip
from datetime import datetime

logger = logging.getLogger(__name__)


def fetch_package(request_id: str, sat_package_id: str):
    from worker.tasks.request_download import get_sat_client
    from worker.tasks.process_xml import process_xml

    db = SessionLocal()
    package = None

    try:
        req = db.query(SATRequest).filter_by(id=request_id).first()
        if not req:
            return

        package = SATPackage(
            request_id=request_id,
            sat_package_id=sat_package_id,
            status='DOWNLOADING'
        )
        db.add(package)
        db.commit()
        db.refresh(package)

        client = get_sat_client(str(req.user_id))
        xmls = client.descarga_paquete(sat_package_id)

        package.cfdi_count = len(xmls)
        package.status = 'PROCESSING'
        db.commit()

        logger.info(f"Paquete {sat_package_id}: {len(xmls)} XMLs")

        for xml_bytes in xmls:
            process_xml(xml_bytes, str(req.user_id), str(package.id))

        package.status = 'DONE'
        package.processed_at = datetime.utcnow()
        db.commit()

    except SATError as e:
        logger.error(f"Error SAT en paquete {sat_package_id}: {str(e)}")
        if package:
            package.status = 'FAILED'
            db.commit()
    except Exception as e:
        logger.error(f"Error inesperado: {str(e)}")
        if package:
            package.status = 'FAILED'
            db.commit()
    finally:
        db.close()