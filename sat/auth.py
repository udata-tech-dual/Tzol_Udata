from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend
from datetime import datetime, timezone, timedelta
from lxml import etree
import base64
import uuid


def load_certificate(cert_pem: bytes) -> x509.Certificate:
    return x509.load_pem_x509_certificate(cert_pem, default_backend())


def load_private_key(key_pem: bytes):
    return serialization.load_pem_private_key(
        key_pem,
        password=None,
        backend=default_backend()
    )


def get_rfc_from_cert(cert_pem: bytes) -> str:
    cert = load_certificate(cert_pem)
    for attr in cert.subject:
        if attr.oid.dotted_string == "2.5.4.45":
            value = attr.value
            return value.split(" / ")[0].strip() if " / " in value else value.strip()
    # Intentar por OID alternativo
    for attr in cert.subject:
        if "RFC" in str(attr.value).upper():
            return attr.value.strip()
    raise ValueError("No se encontró el RFC en el certificado")


def build_soap_token(cert_pem: bytes, key_pem: bytes) -> str:
    """
    Construye el token WSS que el SAT requiere para autenticación.
    Usa firma XML canónica C14N con SHA1 + RSA.
    """
    private_key = load_private_key(key_pem)
    cert = load_certificate(cert_pem)

    # Timestamps — ventana de 5 minutos
    now = datetime.now(timezone.utc)
    created = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    expires = (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # IDs únicos
    token_id = f"uuid-{uuid.uuid4()}-1"
    timestamp_id = "_0"

    # Certificado en base64 DER
    cert_der = cert.public_bytes(serialization.Encoding.DER)
    cert_b64 = base64.b64encode(cert_der).decode()

    # Número de serie del certificado (formato SAT)
    serial_hex = format(cert.serial_number, 'x').upper()

    # El texto a firmar es el Timestamp canonicalizado
    # El SAT firma el nodo Timestamp con C14N exclusiva
    timestamp_xml = (
        f'<u:Timestamp xmlns:u="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd" '
        f'u:Id="{timestamp_id}">'
        f'<u:Created>{created}</u:Created>'
        f'<u:Expires>{expires}</u:Expires>'
        f'</u:Timestamp>'
    )

    # Canonicalizar el Timestamp
    ts_element = etree.fromstring(timestamp_xml)
    ts_c14n = etree.tostring(ts_element, method="c14n", exclusive=True)

    # DigestValue del Timestamp (SHA1)
    import hashlib
    digest = hashlib.sha1(ts_c14n).digest()
    digest_b64 = base64.b64encode(digest).decode()

    # SignedInfo — lo que se firma
    signed_info_xml = (
        '<SignedInfo xmlns="http://www.w3.org/2000/09/xmldsig#">'
        '<CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>'
        '<SignatureMethod Algorithm="http://www.w3.org/2000/09/xmldsig#rsa-sha1"/>'
        f'<Reference URI="#{timestamp_id}">'
        '<Transforms>'
        '<Transform Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>'
        '</Transforms>'
        '<DigestMethod Algorithm="http://www.w3.org/2000/09/xmldsig#sha1"/>'
        f'<DigestValue>{digest_b64}</DigestValue>'
        '</Reference>'
        '</SignedInfo>'
    )

    # Canonicalizar SignedInfo
    si_element = etree.fromstring(signed_info_xml)
    si_c14n = etree.tostring(si_element, method="c14n", exclusive=True)

    # Firmar SignedInfo con SHA1+RSA
    signature_bytes = private_key.sign(
        si_c14n,
        padding.PKCS1v15(),
        hashes.SHA1()  # noqa: S303 - requerido por SAT
    )
    signature_b64 = base64.b64encode(signature_bytes).decode()

    # Número de serie para KeyInfo
    issuer_name = cert.issuer.rfc4514_string()

    token = f"""<o:Security s:mustUnderstand="1"
    xmlns:o="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
    xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"
    xmlns:u="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">
  <u:Timestamp u:Id="{timestamp_id}">
    <u:Created>{created}</u:Created>
    <u:Expires>{expires}</u:Expires>
  </u:Timestamp>
  <o:BinarySecurityToken
      u:Id="{token_id}"
      ValueType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-x509-token-profile-1.0#X509v3"
      EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">
    {cert_b64}
  </o:BinarySecurityToken>
  <Signature xmlns="http://www.w3.org/2000/09/xmldsig#">
    <SignedInfo>
      <CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>
      <SignatureMethod Algorithm="http://www.w3.org/2000/09/xmldsig#rsa-sha1"/>
      <Reference URI="#{timestamp_id}">
        <Transforms>
          <Transform Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>
        </Transforms>
        <DigestMethod Algorithm="http://www.w3.org/2000/09/xmldsig#sha1"/>
        <DigestValue>{digest_b64}</DigestValue>
      </Reference>
    </SignedInfo>
    <SignatureValue>{signature_b64}</SignatureValue>
    <KeyInfo>
      <o:SecurityTokenReference>
        <o:Reference URI="#{token_id}"
            ValueType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-x509-token-profile-1.0#X509v3"/>
      </o:SecurityTokenReference>
    </KeyInfo>
  </Signature>
</o:Security>"""

    return token