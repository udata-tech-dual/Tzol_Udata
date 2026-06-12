from satcfdi.pacs.sat import SAT, EstadoComprobante
from satcfdi.models.signer import Signer
import base64
import zipfile
import io
import os
import time

CER_PATH = r"C:\Users\Edi\Desktop\CONTADOR\gasu981021rl5.cer"
KEY_PATH = r"C:\Users\Edi\Desktop\CONTADOR\Claveprivada_FIEL_GASU981021RL5_20220824_112747.key"
PASSWORD = "Gasu981021capi"
RFC = "GASU981021RL5"

def solicitar_y_descargar():
    with open(CER_PATH, "rb") as f:
        cer_bytes = f.read()
    with open(KEY_PATH, "rb") as f:
        key_bytes = f.read()

    signer = Signer.load(
        certificate=cer_bytes,
        key=key_bytes,
        password=PASSWORD
    )

    sat_client = SAT(signer=signer)

    # Paso 1: Nueva solicitud
    from datetime import date
    print("--- Creando nueva solicitud ---")
    resultado = sat_client.recover_comprobante_received_request(
        fecha_inicial=date(2024, 1, 1),
        fecha_final=date(2024, 1, 31),
        rfc_receptor=RFC,
        estado_comprobante=EstadoComprobante.VIGENTE,
    )
    print("Resultado:", resultado)

    if resultado.get("CodEstatus") != "5000":
        print("ERROR:", resultado.get("Mensaje"))
        return

    id_solicitud = resultado.get("IdSolicitud")
    print(f"IdSolicitud: {id_solicitud}")

    # Paso 2: Esperar que el SAT procese
    print("\n--- Esperando que el SAT procese ---")
    while True:
        time.sleep(60)
        verificacion = sat_client.recover_comprobante_status(
            id_solicitud=id_solicitud
        )
        estado = int(verificacion.get("EstadoSolicitud", 0))
        print(f"Estado: {estado} | CFDIs: {verificacion.get('NumeroCFDIs', 0)}")

        if estado == 3:
            paquetes = verificacion.get("IdsPaquetes", [])
            print(f"✓ Listo. {len(paquetes)} paquetes disponibles")
            break
        elif estado in [1, 2]:
            print("Procesando, esperando 60 segundos más...")
        else:
            print("Estado inesperado:", verificacion)
            return

    # Paso 3: Descargar XMLs
    os.makedirs("xmls_descargados", exist_ok=True)
    total_xmls = 0

    for i, pkg_id in enumerate(paquetes):
        print(f"\nDescargando paquete {i+1}/{len(paquetes)}: {pkg_id}")
        resultado = sat_client.recover_comprobante_download(id_paquete=pkg_id)

        status = resultado[0]
        zip_b64 = resultado[1]

        if status.get("CodEstatus") != "5000":
            print(f"Error: {status}")
            continue

        zip_bytes = base64.b64decode(zip_b64)

        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            archivos = z.namelist()
            print(f"XMLs en paquete: {len(archivos)}")

            for nombre in archivos:
                if nombre.endswith(".xml"):
                    xml_bytes = z.read(nombre)
                    ruta = os.path.join("xmls_descargados", nombre)
                    with open(ruta, "wb") as f:
                        f.write(xml_bytes)
                    print(f"  ✓ {nombre}")
                    total_xmls += 1

    print(f"\n¡Listo! {total_xmls} XMLs en carpeta 'xmls_descargados'")

if __name__ == "__main__":
    solicitar_y_descargar()