import os
from sat.parser import parse_cfdi

CARPETA = "xmls_descargados"

def test_parsear_xmls():
    archivos = [f for f in os.listdir(CARPETA) if f.endswith(".xml")]
    print(f"XMLs encontrados: {len(archivos)}\n")

    for nombre in archivos:
        ruta = os.path.join(CARPETA, nombre)
        with open(ruta, "rb") as f:
            xml_bytes = f.read()

        data = parse_cfdi(xml_bytes)

        if data:
            print(f"✓ {nombre}")
            print(f"  UUID:          {data['uuid']}")
            print(f"  Emisor:        {data['nombre_emisor']} ({data['rfc_emisor']})")
            print(f"  Receptor:      {data['nombre_receptor']} ({data['rfc_receptor']})")
            print(f"  Fecha:         {data['fecha_emision']}")
            print(f"  Total:         ${data['total']:,.2f} {data['moneda']}")
            print(f"  Tipo:          {data['tipo_comprobante']}")
            print(f"  Conceptos:     {len(data['conceptos'])}")
            print()
        else:
            print(f"✗ {nombre} — no se pudo parsear\n")

if __name__ == "__main__":
    test_parsear_xmls()