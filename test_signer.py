from satcfdi.models.signer import Signer
from services.encryption import encrypt_key_der, decrypt_key_der, encrypt_credential, decrypt_credential

CER_PATH = r"C:\Users\Edi\Desktop\CONTADOR\gasu981021rl5.cer"
KEY_PATH = r"C:\Users\Edi\Desktop\CONTADOR\Claveprivada_FIEL_GASU981021RL5_20220824_112747.key"
PASSWORD = "Gasu981021capi"

with open(CER_PATH, "rb") as f:
    cer_bytes = f.read()
with open(KEY_PATH, "rb") as f:
    key_bytes = f.read()

# Cifrar el .cer DER original (sin convertir a PEM)
print("--- Prueba: cifrar .cer DER original ---")
cert_enc = encrypt_credential(cer_bytes)
cert_dec = decrypt_credential(cert_enc)
print("cer igual:", cer_bytes == cert_dec)

# Cifrar .key DER original con password
key_enc = encrypt_key_der(key_bytes, PASSWORD)
key_dec, pwd_dec = decrypt_key_der(key_enc)

# Signer con DER originales descifrados
signer = Signer.load(certificate=cert_dec, key=key_dec, password=pwd_dec)
print("✓ RFC:", signer.rfc)