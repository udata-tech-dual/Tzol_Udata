from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from db.session import get_db
from models.cfdi import CFDIDocument
from services.storage import retrieve_xml
from api.auth import get_current_user
from fastapi.responses import Response
from sqlalchemy import text

router = APIRouter()


@router.get("/cfdi")
def list_cfdi(
    page: int = 1,
    limit: int = 50,
    rfc_emisor: str = None,
    tipo_comprobante: str = None,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    query = db.query(CFDIDocument).filter_by(user_id=str(current_user.id))

    if rfc_emisor:
        query = query.filter(CFDIDocument.rfc_emisor == rfc_emisor)
    if tipo_comprobante:
        query = query.filter(CFDIDocument.tipo_comprobante == tipo_comprobante)

    total = query.count()
    cfdi_list = query.order_by(
        CFDIDocument.fecha_emision.desc()
    ).offset((page - 1) * limit).limit(limit).all()

    return {
        "total": total,
        "page": page,
        "limit": limit,
        "data": [
            {
                "id": str(c.id),
                "uuid": c.uuid,
                "rfc_emisor": c.rfc_emisor,
                "nombre_emisor": c.nombre_emisor,
                "rfc_receptor": c.rfc_receptor,
                "total": float(c.total),
                "moneda": c.moneda,
                "tipo_comprobante": c.tipo_comprobante,
                "fecha_emision": c.fecha_emision.isoformat(),
                "matching_status": c.matching_status,
            }
            for c in cfdi_list
        ]
    }


@router.get("/cfdi/stats")
def get_cfdi_stats(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    from sqlalchemy import func
    user_id = str(current_user.id)

    total = db.query(func.count(CFDIDocument.id)).filter_by(user_id=user_id).scalar()
    total_monto = db.query(func.sum(CFDIDocument.total)).filter_by(
        user_id=user_id, tipo_comprobante='I'
    ).scalar()
    matched = db.query(func.count(CFDIDocument.id)).filter(
        CFDIDocument.user_id == user_id,
        CFDIDocument.matching_status.in_(['MATCHED', 'MATCHED_MANUAL'])
    ).scalar()

    return {
        "total_cfdi": total or 0,
        "total_monto_ingresos": float(total_monto or 0),
        "cfdi_vinculados": matched or 0,
        "cfdi_sin_vincular": (total or 0) - (matched or 0),
    }


@router.get("/cfdi/unmatched")
def list_unmatched(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    cfdis = db.query(CFDIDocument).filter_by(
        user_id=str(current_user.id),
        matching_status='UNMATCHED'
    ).order_by(CFDIDocument.fecha_emision.desc()).all()

    return {
        "total": len(cfdis),
        "data": [
            {
                "uuid": c.uuid,
                "rfc_emisor": c.rfc_emisor,
                "nombre_emisor": c.nombre_emisor,
                "total": float(c.total),
                "fecha_emision": c.fecha_emision.isoformat(),
                "tipo_comprobante": c.tipo_comprobante,
            }
            for c in cfdis
        ]
    }


@router.post("/cfdi/match")
def run_matching(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    from services.matching import run_matching_for_user
    result = run_matching_for_user(str(current_user.id))
    return {
        "success": True,
        "total_unmatched": result["total"],
        "matched": result["matched"],
        "still_unmatched": result["total"] - result["matched"]
    }


@router.get("/cfdi/dashboard")
def get_dashboard(
    year: int = None,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    from datetime import datetime, timezone
    user_id = str(current_user.id)

    if not year:
        year = datetime.now().year

    por_mes = db.execute(text(f"""
        SELECT
            EXTRACT(MONTH FROM fecha_emision) as mes,
            tipo_comprobante,
            COUNT(*) as total_cfdi,
            SUM(total) as monto_total
        FROM cfdi_documents
        WHERE user_id = '{user_id}'
        AND EXTRACT(YEAR FROM fecha_emision) = {year}
        GROUP BY mes, tipo_comprobante
        ORDER BY mes
    """)).fetchall()

    meses = {}
    for row in por_mes:
        mes = int(row[0])
        tipo = row[1]
        if mes not in meses:
            meses[mes] = {"mes": mes, "ingresos": 0.0, "egresos": 0.0, "nomina": 0.0, "total_cfdi": 0}
        meses[mes]["total_cfdi"] += int(row[2])
        monto = float(row[3] or 0)
        if tipo == 'I':
            meses[mes]["ingresos"] += monto
        elif tipo == 'E':
            meses[mes]["egresos"] += monto
        elif tipo == 'N':
            meses[mes]["nomina"] += monto

    top_emisores = db.execute(text(f"""
        SELECT rfc_emisor, nombre_emisor, COUNT(*) as total_cfdi, SUM(total) as monto_total
        FROM cfdi_documents
        WHERE user_id = '{user_id}'
        AND EXTRACT(YEAR FROM fecha_emision) = {year}
        AND tipo_comprobante = 'I'
        GROUP BY rfc_emisor, nombre_emisor
        ORDER BY monto_total DESC
        LIMIT 10
    """)).fetchall()

    totales = db.execute(text(f"""
        SELECT
            COUNT(*) as total_cfdi,
            SUM(CASE WHEN tipo_comprobante = 'I' THEN total ELSE 0 END) as total_ingresos,
            SUM(CASE WHEN tipo_comprobante = 'E' THEN total ELSE 0 END) as total_egresos,
            SUM(CASE WHEN tipo_comprobante = 'N' THEN total ELSE 0 END) as total_nomina,
            COUNT(CASE WHEN matching_status IN ('MATCHED','MATCHED_MANUAL') THEN 1 END) as cfdi_vinculados,
            COUNT(CASE WHEN matching_status = 'UNMATCHED' THEN 1 END) as cfdi_sin_vincular
        FROM cfdi_documents
        WHERE user_id = '{user_id}'
        AND EXTRACT(YEAR FROM fecha_emision) = {year}
    """)).fetchone()

    meses_sin_descargar = [m for m in range(1, 13) if m not in set(meses.keys())]
    alertas = []

    from models.credentials import UserCredential
    cred = db.query(UserCredential).filter_by(user_id=user_id, is_active=True).first()
    if cred:
        days_left = (cred.cert_valid_until - datetime.now(timezone.utc)).days
        if days_left <= 30:
            alertas.append({
                "tipo": "EFIRMA_VENCE",
                "mensaje": f"Tu e.firma vence en {days_left} días",
                "urgencia": "ALTA" if days_left <= 10 else "MEDIA"
            })

    if meses_sin_descargar:
        nombres_meses = {
            1:"Enero", 2:"Febrero", 3:"Marzo", 4:"Abril",
            5:"Mayo", 6:"Junio", 7:"Julio", 8:"Agosto",
            9:"Septiembre", 10:"Octubre", 11:"Noviembre", 12:"Diciembre"
        }
        alertas.append({
            "tipo": "MESES_SIN_DATOS",
            "mensaje": f"Sin CFDI en: {', '.join([nombres_meses[m] for m in meses_sin_descargar[:3]])}",
            "urgencia": "BAJA"
        })

    total_cfdi = int(totales[0] or 0)
    vinculados = int(totales[4] or 0)

    return {
        "year": year,
        "resumen_anual": {
            "total_cfdi": total_cfdi,
            "total_ingresos": float(totales[1] or 0),
            "total_egresos": float(totales[2] or 0),
            "total_nomina": float(totales[3] or 0),
            "cfdi_vinculados": vinculados,
            "cfdi_sin_vincular": int(totales[5] or 0),
            "pct_vinculados": round((vinculados / total_cfdi * 100) if total_cfdi > 0 else 0, 1)
        },
        "por_mes": list(meses.values()),
        "top_emisores": [
            {"rfc": row[0], "nombre": row[1], "total_cfdi": int(row[2]), "monto_total": float(row[3] or 0)}
            for row in top_emisores
        ],
        "alertas": alertas,
    }


@router.get("/cfdi/{uuid}")
def get_cfdi(
    uuid: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    cfdi = db.query(CFDIDocument).filter_by(
        uuid=uuid.upper(),
        user_id=str(current_user.id)
    ).first()

    if not cfdi:
        raise HTTPException(status_code=404, detail="CFDI no encontrado")

    return {
        "id": str(cfdi.id),
        "uuid": cfdi.uuid,
        "rfc_emisor": cfdi.rfc_emisor,
        "nombre_emisor": cfdi.nombre_emisor,
        "rfc_receptor": cfdi.rfc_receptor,
        "nombre_receptor": cfdi.nombre_receptor,
        "fecha_emision": cfdi.fecha_emision.isoformat(),
        "fecha_timbrado": cfdi.fecha_timbrado.isoformat() if cfdi.fecha_timbrado else None,
        "subtotal": float(cfdi.subtotal or 0),
        "descuento": float(cfdi.descuento or 0),
        "total": float(cfdi.total),
        "moneda": cfdi.moneda,
        "tipo_cambio": float(cfdi.tipo_cambio or 1),
        "tipo_comprobante": cfdi.tipo_comprobante,
        "metodo_pago": cfdi.metodo_pago,
        "forma_pago": cfdi.forma_pago,
        "matching_status": cfdi.matching_status,
        "matching_confidence": float(cfdi.matching_confidence or 0),
        "ticket_id": str(cfdi.ticket_id) if cfdi.ticket_id else None,
    }


@router.get("/cfdi/{uuid}/xml")
def download_xml(
    uuid: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    cfdi = db.query(CFDIDocument).filter_by(
        uuid=uuid.upper(),
        user_id=str(current_user.id)
    ).first()

    if not cfdi:
        raise HTTPException(status_code=404, detail="CFDI no encontrado")

    try:
        xml_bytes = retrieve_xml(cfdi.xml_storage_path)
        return Response(
            content=xml_bytes,
            media_type="application/xml",
            headers={"Content-Disposition": f"attachment; filename={uuid}.xml"}
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="XML no encontrado en disco")


@router.put("/cfdi/{uuid}/match")
def manual_match(
    uuid: str,
    ticket_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    cfdi = db.query(CFDIDocument).filter_by(
        uuid=uuid.upper(),
        user_id=str(current_user.id)
    ).first()

    if not cfdi:
        raise HTTPException(status_code=404, detail="CFDI no encontrado")

    try:
        cfdi.ticket_id = ticket_id
        cfdi.matching_status = 'MATCHED_MANUAL'
        cfdi.matching_confidence = 1.0
        db.execute(text(f"""
            UPDATE tickets SET cfdi_id = '{cfdi.id}', cfdi_uuid = '{cfdi.uuid}'
            WHERE id = '{ticket_id}' AND user_id = '{current_user.id}'
        """))
        db.commit()
        return {"success": True, "message": f"CFDI {uuid} vinculado manualmente"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))