from lxml import etree
from datetime import datetime
from typing import Optional

NAMESPACES = {
    'cfdi': 'http://www.sat.gob.mx/cfd/4',
    'cfdi3': 'http://www.sat.gob.mx/cfd/3',
    'tfd': 'http://www.sat.gob.mx/TimbreFiscalDigital',
}

def _get_root(xml_bytes: bytes) -> etree._Element:
    return etree.fromstring(xml_bytes)

def _ns(root: etree._Element) -> str:
    """Detecta si el CFDI es versión 3.3 o 4.0"""
    if 'cfd/4' in root.nsmap.get('cfdi', ''):
        return 'cfdi'
    return 'cfdi3'

def parse_cfdi(xml_bytes: bytes) -> Optional[dict]:
    """
    Parsea un XML CFDI y retorna dict con todos los campos importantes.
    Retorna None si el XML no es un CFDI válido.
    """
    try:
        root = _get_root(xml_bytes)
        ns = _ns(root)

        # Nodo Emisor
        emisor = root.find(f'{ns}:Emisor', NAMESPACES)
        if emisor is None:
            return None

        # Nodo Receptor
        receptor = root.find(f'{ns}:Receptor', NAMESPACES)
        if receptor is None:
            return None

        # Timbre Fiscal Digital (UUID)
        complemento = root.find(f'{ns}:Complemento', NAMESPACES)
        tfd = None
        if complemento is not None:
            tfd = complemento.find('tfd:TimbreFiscalDigital', NAMESPACES)

        if tfd is None:
            return None  # Sin timbre no es un CFDI timbrado válido

        uuid = tfd.get('UUID')
        if not uuid:
            return None

        # Conceptos
        conceptos = []
        nodo_conceptos = root.find(f'{ns}:Conceptos', NAMESPACES)
        if nodo_conceptos is not None:
            for concepto in nodo_conceptos.findall(f'{ns}:Concepto', NAMESPACES):
                conceptos.append({
                    'descripcion': concepto.get('Descripcion', ''),
                    'cantidad': float(concepto.get('Cantidad', 0)),
                    'valor_unitario': float(concepto.get('ValorUnitario', 0)),
                    'importe': float(concepto.get('Importe', 0)),
                    'clave_prod_serv': concepto.get('ClaveProdServ', ''),
                    'clave_unidad': concepto.get('ClaveUnidad', ''),
                    'unidad': concepto.get('Unidad', ''),
                })

        # Impuestos totales
        impuestos = root.find(f'{ns}:Impuestos', NAMESPACES)
        total_iva = 0.0
        total_isr = 0.0
        if impuestos is not None:
            traslados = impuestos.find(f'{ns}:Traslados', NAMESPACES)
            if traslados is not None:
                for t in traslados.findall(f'{ns}:Traslado', NAMESPACES):
                    impuesto = t.get('Impuesto', '')
                    importe = float(t.get('Importe', 0))
                    if impuesto == '002':  # IVA
                        total_iva += importe
                    elif impuesto == '001':  # ISR
                        total_isr += importe

        return {
            # Identificación
            'uuid': uuid.upper(),
            'version': root.get('Version', '4.0'),

            # Emisor
            'rfc_emisor': emisor.get('Rfc', ''),
            'nombre_emisor': emisor.get('Nombre', ''),
            'regimen_fiscal': emisor.get('RegimenFiscal', ''),

            # Receptor
            'rfc_receptor': receptor.get('Rfc', ''),
            'nombre_receptor': receptor.get('Nombre', ''),
            'uso_cfdi': receptor.get('UsoCFDI', ''),

            # Fechas
            'fecha_emision': root.get('Fecha'),
            'fecha_timbrado': tfd.get('FechaTimbrado'),

            # Montos
            'subtotal': float(root.get('SubTotal', 0)),
            'descuento': float(root.get('Descuento', 0)),
            'total': float(root.get('Total', 0)),
            'total_iva': total_iva,
            'total_isr': total_isr,

            # Moneda
            'moneda': root.get('Moneda', 'MXN'),
            'tipo_cambio': float(root.get('TipoCambio', 1)),

            # Tipo
            'tipo_comprobante': root.get('TipoDeComprobante', ''),
            'metodo_pago': root.get('MetodoPago', ''),
            'forma_pago': root.get('FormaPago', ''),
            'condiciones_pago': root.get('CondicionesDePago', ''),
            'lugar_expedicion': root.get('LugarExpedicion', ''),

            # Timbre
            'no_certificado_sat': tfd.get('NoCertificadoSAT', ''),
            'no_certificado_cfdi': root.get('NoCertificado', ''),

            # Conceptos e impuestos
            'conceptos': conceptos,
        }

    except Exception as e:
        print(f"Error parseando CFDI: {str(e)}")
        return None


def extract_uuid(xml_bytes: bytes) -> Optional[str]:
    """Extrae solo el UUID de un XML, más rápido que parsear todo."""
    try:
        root = _get_root(xml_bytes)
        complemento = root.find('cfdi:Complemento', NAMESPACES) or \
                      root.find('cfdi3:Complemento', NAMESPACES)
        if complemento is None:
            return None
        tfd = complemento.find('tfd:TimbreFiscalDigital', NAMESPACES)
        if tfd is None:
            return None
        return tfd.get('UUID', '').upper() or None
    except Exception:
        return None