"""
Test del flujo completo:
1. Cargar e.firma y guardar en BD
2. Solicitar descarga al SAT
3. Verificar y descargar XMLs
4. Guardar en BD
"""

import os
import sys
import time
from datetime import date, datetime
from db.session import SessionLocal
from models.credentials import UserCredential
from models.sat_request import SATRequest
from models.cfdi import CFDIDocument
from services.encryption import cer_to_pem, key_to_pem, encrypt_credential
from services.storage import store_xml
from sat.client import SATClient, SATError
from sat.auth import get_rfc_from_cert
from sqlalchemy.dialects.postgresql import insert
import uuid

CER_PATH = r"C:\Users\Edi\Desktop\CONTADOR\gasu981021rl5.cer"
KEY_PATH = r"C:\Users\Edi\Desktop\CONTADOR\Claveprivada_FIEL_GASU981021RL5_20220824_112747.key"
PASSWORD = "Gasu981021capi"
USER_ID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"

def paso1_guardar_credenciales():
    print("=" * 50)
    print("PASO 1: Guardando credenciales en BD")
    print("=" * 50)

    with open(CER_PATH, "rb") as f:
        cer_bytes = f.read()
    with open(KEY_PATH, "rb") as f:
        key_bytes = f.read()

    # Obtener RFC del .cer DER
    rfc = get_rfc_from_cert(cer_to_pem(cer_bytes))
    print(f"RFC detectado: {rfc}")

    # Cifrar .cer DER original y .key DER + password
    from services.encryption import encrypt_key_der
    cert_encrypted = encrypt_credential(cer_bytes)      # DER original
    key_encrypted = encrypt_key_der(key_bytes, PASSWORD) # DER + password

    db = SessionLocal()
    try:
        db.query(UserCredential).filter_by(
            user_id=USER_ID, is_active=True
        ).update({'is_active': False})

        from cryptography.x509 import load_pem_x509_certificate
        from cryptography.hazmat.backends import default_backend
        cert_pem = cer_to_pem(cer_bytes)
        cert_obj = load_pem_x509_certificate(cert_pem, default_backend())

        cred = UserCredential(
            user_id=uuid.UUID(USER_ID),
            rfc=rfc,
            cert_pem_encrypted=cert_encrypted.encode(),
            key_pem_encrypted=key_encrypted.encode(),
            encryption_key_id='local',
            cert_valid_until=cert_obj.not_valid_after_utc,
            is_active=True
        )
        db.add(cred)
        db.commit()
        print(f"✓ Credenciales guardadas para RFC: {rfc}")
        return True
    except Exception as e:
        print(f"✗ Error: {str(e)}")
        db.rollback()
        return False
    finally:
        db.close()
        
def paso2_solicitar_descarga():
    print("\n" + "=" * 50)
    print("PASO 2: Solicitando descarga al SAT")
    print("=" * 50)

    from worker.tasks.request_download import get_sat_client, request_download

    try:
        request_id = request_download(
            user_id=USER_ID,
            date_from="2024-02-01",
            date_to="2024-02-29"
        )
        print(f"✓ Solicitud creada. Request ID en BD: {request_id}")
        return request_id
    except Exception as e:
        print(f"✗ Error: {str(e)}")
        return None


def paso3_verificar_y_descargar(request_id: str):
    print("\n" + "=" * 50)
    print("PASO 3: Verificando y descargando")
    print("=" * 50)

    from worker.tasks.verify_download import check_request_status

    db = SessionLocal()
    try:
        req = db.query(SATRequest).filter_by(id=request_id).first()
        if not req:
            print("✗ Solicitud no encontrada en BD")
            return

        print(f"IdSolicitud SAT: {req.sat_request_id}")
        print("Verificando cada 60 segundos...")

        for intento in range(10):
            time.sleep(60)
            check_request_status(request_id)
            db.expire_all()
            req = db.query(SATRequest).filter_by(id=request_id).first()
            print(f"[{intento+1}] Estado: {req.status}")

            if req.status == 'DONE':
                print("✓ Descarga completada")
                break
            elif req.status == 'FAILED':
                print(f"✗ Error: {req.error_message}")
                break
            elif req.status in ['DOWNLOADING', 'PROCESSING']:
                print("Procesando paquetes...")

    finally:
        db.close()


def paso4_verificar_bd():
    print("\n" + "=" * 50)
    print("PASO 4: Verificando CFDIs en BD")
    print("=" * 50)

    db = SessionLocal()
    try:
        cfdis = db.query(CFDIDocument).filter_by(user_id=USER_ID).all()
        print(f"Total CFDIs en BD: {len(cfdis)}")
        for c in cfdis:
            print(f"  ✓ {c.uuid} | {c.nombre_emisor[:30]} | ${c.total}")
    finally:
        db.close()


if __name__ == "__main__":
    # Paso 1: Credenciales
    ok = paso1_guardar_credenciales()
    if not ok:
        sys.exit(1)

    # Paso 2: Solicitar descarga
    request_id = paso2_solicitar_descarga()
    if not request_id:
        sys.exit(1)

    # Paso 3: Verificar y descargar
    paso3_verificar_y_descargar(request_id)

    # Paso 4: Ver BD
    paso4_verificar_bd()