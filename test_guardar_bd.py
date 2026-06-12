import os
import sys
from datetime import datetime
from sqlalchemy.dialects.postgresql import insert
from db.session import SessionLocal
from models.cfdi import CFDIDocument
from sat.parser import parse_cfdi
from services.storage import store_xml

CARPETA = "xmls_descargados"
USER_ID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"  # el usuario de prueba que creamos

def guardar_xmls_en_bd():
    db = SessionLocal()
    archivos = [f for f in os.listdir(CARPETA) if f.endswith(".xml")]
    print(f"XMLs a procesar: {len(archivos)}\n")

    guardados = 0
    duplicados = 0
    errores = 0

    for nombre in archivos:
        ruta = os.path.join(CARPETA, nombre)
        with open(ruta, "rb") as f:
            xml_bytes = f.read()

        data = parse_cfdi(xml_bytes)
        if not data:
            print(f"✗ {nombre} — no se pudo parsear")
            errores += 1
            continue

        uuid = data["uuid"]

        # Verificar duplicado
        existing = db.query(CFDIDocument).filter_by(
            user_id=USER_ID, uuid=uuid
        ).first()

        if existing:
            print(f"⚠ {uuid} — ya existe en BD")
            duplicados += 1
            continue

        # Guardar XML en disco
        storage_path, xml_hash = store_xml(xml_bytes, USER_ID, uuid)

        # Guardar en BD
        stmt = insert(CFDIDocument).values(
            user_id=USER_ID,
            uuid=uuid,
            rfc_emisor=data["rfc_emisor"],
            nombre_emisor=data["nombre_emisor"],
            rfc_receptor=data["rfc_receptor"],
            nombre_receptor=data["nombre_receptor"],
            fecha_emision=datetime.fromisoformat(data["fecha_emision"]),
            fecha_timbrado=datetime.fromisoformat(data["fecha_timbrado"]) if data["fecha_timbrado"] else None,
            subtotal=data["subtotal"],
            descuento=data["descuento"],
            total=data["total"],
            moneda=data["moneda"],
            tipo_cambio=data["tipo_cambio"],
            tipo_comprobante=data["tipo_comprobante"],
            uso_cfdi=data["uso_cfdi"],
            metodo_pago=data["metodo_pago"],
            forma_pago=data["forma_pago"],
            xml_storage_path=storage_path,
            xml_hash=xml_hash,
            matching_status="UNMATCHED"
        ).on_conflict_do_nothing(
            index_elements=["user_id", "uuid"]
        )

        db.execute(stmt)
        db.commit()

        print(f"✓ {uuid}")
        print(f"  {data['nombre_emisor']} | ${data['total']:,.2f} {data['moneda']}")
        guardados += 1

    db.close()
    print(f"\nResumen:")
    print(f"  Guardados:   {guardados}")
    print(f"  Duplicados:  {duplicados}")
    print(f"  Errores:     {errores}")

if __name__ == "__main__":
    guardar_xmls_en_bd()