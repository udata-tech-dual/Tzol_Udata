from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from sqlalchemy.orm import Session
from db.session import get_db
from models.credentials import UserCredential
from services.encryption import encrypt_credential, encrypt_key_der
from sat.auth import get_rfc_from_cert
from services.encryption import cer_to_pem
from api.auth import get_current_user
from datetime import datetime, timezone
import uuid

router = APIRouter()


@router.post("/credentials")
async def upload_credentials(
    password: str = Form(...),
    cer_file: UploadFile = File(...),
    key_file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)  # ← usuario del token
):
    try:
        cer_bytes = await cer_file.read()
        key_bytes = await key_file.read()

        cert_pem = cer_to_pem(cer_bytes)
        rfc = get_rfc_from_cert(cert_pem)

        from cryptography.x509 import load_pem_x509_certificate
        from cryptography.hazmat.backends import default_backend
        cert_obj = load_pem_x509_certificate(cert_pem, default_backend())
        now = datetime.now(timezone.utc)

        if cert_obj.not_valid_after_utc <= now:
            raise HTTPException(status_code=400, detail="El certificado e.firma está vencido")

        try:
            from satcfdi.models.signer import Signer
            Signer.load(certificate=cer_bytes, key=key_bytes, password=password)
        except Exception:
            raise HTTPException(status_code=400, detail="Contraseña incorrecta o archivo .key inválido")

        cert_encrypted = encrypt_credential(cer_bytes)
        key_encrypted = encrypt_key_der(key_bytes, password)

        db.query(UserCredential).filter_by(
            user_id=str(current_user.id),
            is_active=True
        ).update({'is_active': False})

        cred = UserCredential(
            user_id=current_user.id,
            rfc=rfc,
            cert_pem_encrypted=cert_encrypted.encode(),
            key_pem_encrypted=key_encrypted.encode(),
            encryption_key_id='local',
            cert_valid_until=cert_obj.not_valid_after_utc,
            is_active=True
        )
        db.add(cred)
        db.commit()

        days_left = (cert_obj.not_valid_after_utc - now).days

        return {
            "success": True,
            "rfc": rfc,
            "valid_until": cert_obj.not_valid_after_utc.isoformat(),
            "days_left": days_left,
            "message": "e.firma guardada correctamente"
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error interno: {str(e)}")


@router.get("/credentials/status")
def get_credential_status(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    cred = db.query(UserCredential).filter_by(
        user_id=str(current_user.id),
        is_active=True
    ).first()

    if not cred:
        return {"has_credentials": False}

    now = datetime.now(timezone.utc)
    days_left = (cred.cert_valid_until - now).days

    return {
        "has_credentials": True,
        "rfc": cred.rfc,
        "valid_until": cred.cert_valid_until.isoformat(),
        "days_left": days_left,
        "expired": days_left <= 0
    }


@router.delete("/credentials")
def delete_credentials(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    db.query(UserCredential).filter_by(
        user_id=str(current_user.id),
        is_active=True
    ).update({'is_active': False})
    db.commit()
    return {"success": True, "message": "e.firma revocada"}