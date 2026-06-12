import os
import base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend
from cryptography.x509 import load_pem_x509_certificate
from config import settings


def _get_master_key() -> bytes:
    """
    Obtiene la master key desde config.
    En producción esto vendría de AWS KMS / GCP KMS / Vault.
    """
    key = settings.ENCRYPTION_KEY.encode()
    # Asegura exactamente 32 bytes para AES-256
    return key[:32].ljust(32, b'0')


def encrypt_data(plaintext: bytes) -> str:
    """
    Cifra datos con AES-256-GCM.
    Retorna string base64 con formato: nonce(12bytes) + ciphertext
    """
    key = _get_master_key()
    nonce = os.urandom(12)
    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, plaintext, None)
    # Guardamos nonce + ciphertext juntos en base64
    combined = nonce + ciphertext
    return base64.b64encode(combined).decode('utf-8')


def decrypt_data(encrypted_b64: str) -> bytes:
    """
    Descifra datos cifrados con encrypt_data.
    """
    key = _get_master_key()
    combined = base64.b64decode(encrypted_b64.encode('utf-8'))
    nonce = combined[:12]
    ciphertext = combined[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ciphertext, None)


def cer_to_pem(cer_bytes: bytes) -> bytes:
    """
    Convierte archivo .cer (DER) a formato PEM.
    El SAT entrega los .cer en formato DER binario.
    """
    try:
        # Intentar cargar como DER primero
        cert = load_pem_x509_certificate(
            b"-----BEGIN CERTIFICATE-----\n" +
            base64.b64encode(cer_bytes) +
            b"\n-----END CERTIFICATE-----\n",
            default_backend()
        )
        return cert.public_bytes(serialization.Encoding.PEM)
    except Exception:
        # Si ya viene en PEM, regresarlo tal cual
        if cer_bytes.startswith(b'-----BEGIN'):
            return cer_bytes
        raise ValueError("Formato de certificado no reconocido")


def key_to_pem(key_bytes: bytes, password: str) -> bytes:
    """
    Convierte archivo .key del SAT a formato PEM sin contraseña.
    El .key del SAT es PKCS#8 cifrado con la contraseña del usuario.
    """
    try:
        private_key = serialization.load_der_private_key(
            key_bytes,
            password=password.encode('utf-8'),
            backend=default_backend()
        )
        # Guardar sin contraseña (ya estará cifrado con nuestra AES-256-GCM)
        return private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()
        )
    except ValueError as e:
        raise ValueError(f"Contraseña incorrecta o archivo .key inválido: {str(e)}")


def encrypt_credential(data: bytes) -> str:
    """Cifra un .cer o .key ya en PEM para guardar en BD."""
    return encrypt_data(data)


def decrypt_credential(encrypted: str) -> bytes:
    """Descifra un .cer o .key desde BD."""
    return decrypt_data(encrypted)


def validate_certificate(cert_pem: bytes) -> dict:
    """
    Valida el certificado y retorna info básica.
    """
    from datetime import timezone
    cert = load_pem_x509_certificate(cert_pem, default_backend())
    now = __import__('datetime').datetime.now(timezone.utc)

    return {
        'valid': cert.not_valid_after_utc > now,
        'valid_from': cert.not_valid_before_utc,
        'valid_until': cert.not_valid_after_utc,
        'serial': format(cert.serial_number, 'x').upper(),
        'expired': cert.not_valid_after_utc <= now,
    }

def encrypt_key_der(key_der_bytes: bytes, password: str) -> str:
    """
    Cifra el archivo .key original (DER) junto con su contraseña.
    Guarda: password_len(4 bytes) + password + key_der
    """
    password_bytes = password.encode('utf-8')
    password_len = len(password_bytes).to_bytes(4, 'big')
    combined = password_len + password_bytes + key_der_bytes
    return encrypt_data(combined)

def decrypt_key_der(encrypted: str) -> tuple[bytes, str]:
    """
    Descifra y retorna (key_der_bytes, password).
    """
    combined = decrypt_data(encrypted)
    password_len = int.from_bytes(combined[:4], 'big')
    password = combined[4:4+password_len].decode('utf-8')
    key_der = combined[4+password_len:]
    return key_der, password