import os
import gzip
import hashlib
from pathlib import Path
from datetime import datetime
from config import settings

# Para desarrollo guardamos en disco local
# En producción cambias STORAGE_BACKEND=s3 en el .env
STORAGE_BASE = Path("storage/xmls")


def _ensure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)


def store_xml(xml_bytes: bytes, user_id: str, uuid: str) -> tuple[str, str]:
    """
    Guarda un XML CFDI comprimido en disco.
    Retorna (storage_path, xml_hash)
    """
    # Hash del XML original para verificar integridad
    xml_hash = hashlib.sha256(xml_bytes).hexdigest()

    # Comprimir con gzip (~80% menos espacio)
    compressed = gzip.compress(xml_bytes)

    # Ruta organizada por usuario/año/mes
    now = datetime.utcnow()
    relative_path = f"{user_id}/{now.year}/{now.month:02d}/{uuid}.xml.gz"
    full_path = STORAGE_BASE / relative_path

    _ensure_dir(full_path.parent)

    with open(full_path, 'wb') as f:
        f.write(compressed)

    return str(relative_path), xml_hash


def retrieve_xml(storage_path: str) -> bytes:
    """
    Recupera y descomprime un XML desde disco.
    Retorna los bytes del XML original.
    """
    full_path = STORAGE_BASE / storage_path

    if not full_path.exists():
        raise FileNotFoundError(f"XML no encontrado: {storage_path}")

    with open(full_path, 'rb') as f:
        compressed = f.read()

    return gzip.decompress(compressed)


def store_zip(zip_bytes: bytes, user_id: str, package_id: str) -> str:
    """
    Guarda el ZIP original del SAT por si se necesita reprocesar.
    Retorna storage_path
    """
    now = datetime.utcnow()
    relative_path = f"{user_id}/zips/{now.year}/{now.month:02d}/{package_id}.zip"
    full_path = STORAGE_BASE / relative_path

    _ensure_dir(full_path.parent)

    with open(full_path, 'wb') as f:
        f.write(zip_bytes)

    return str(relative_path)


def get_storage_stats(user_id: str) -> dict:
    """
    Retorna estadísticas de almacenamiento de un usuario.
    """
    user_path = STORAGE_BASE / user_id

    if not user_path.exists():
        return {'total_files': 0, 'total_size_mb': 0}

    total_files = 0
    total_size = 0

    for file in user_path.rglob('*.xml.gz'):
        total_files += 1
        total_size += file.stat().st_size

    return {
        'total_files': total_files,
        'total_size_mb': round(total_size / (1024 * 1024), 2)
    }