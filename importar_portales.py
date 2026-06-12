"""
Importa el directorio de comercios desde CSV a la BD.
"""
import csv
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.session import SessionLocal
from models.ticket import PortalFacturacion

# Mapeo de comercios a grupos y conectores
GRUPOS = {
    # Walmart
    "Walmart México": ("walmart", "walmart"),
    "Walmart Express": ("walmart", "walmart"),
    "Bodega Aurrera": ("walmart", "walmart"),
    "Sam's Club": ("walmart", "walmart"),
    "Walmart.com.mx": ("walmart", "walmart"),

    # Alsea
    "Starbucks México": ("alsea", "alsea"),
    "Vips": ("alsea", "alsea"),
    "Toks": ("alsea", "alsea"),
    "El Portón": ("alsea", "alsea"),
    "Italianni's": ("alsea", "alsea"),
    "Chili's México": ("alsea", "alsea"),
    "P.F. Chang's": ("alsea", "alsea"),
    "Domino's Pizza": ("alsea", "alsea"),
    "Burger King México": ("alsea", "alsea"),
    "Foster's Hollywood": ("alsea", "alsea"),
    "The Cheesecake Factory": ("alsea", "alsea"),
    "Krispy Kreme": ("alsea", "alsea"),
    "Wings": ("alsea", "alsea"),

    # Inditex
    "Zara México": ("inditex", "inditex"),
    "Pull&Bear": ("inditex", "inditex"),
    "Bershka": ("inditex", "inditex"),
    "Massimo Dutti": ("inditex", "inditex"),
    "Stradivarius": ("inditex", "inditex"),

    # Liverpool
    "Liverpool": ("liverpool", "liverpool"),
    "Suburbia": ("liverpool", "liverpool"),
    "Liverpool Hogar": ("liverpool", "liverpool"),
    "Liverpool.com.mx": ("liverpool", "liverpool"),

    # La Comer
    "City Market": ("lacomer", "lacomer"),
    "Fresko": ("lacomer", "lacomer"),
    "La Comer": ("lacomer", "lacomer"),
    "Sumesa": ("lacomer", "lacomer"),

    # MasFacturaWeb
    "Chedraui": ("masfacturaweb", "masfacturaweb"),
    "Súper Chedraui": ("masfacturaweb", "masfacturaweb"),
    "Farmacias del Ahorro": ("masfacturaweb", "masfacturaweb"),
    "El Globo": ("masfacturaweb", "masfacturaweb"),

    # Grupo Axo
    "Old Navy México": ("grupoaxo", "grupoaxo"),
    "Gap México": ("grupoaxo", "grupoaxo"),
    "Nike México": ("grupoaxo", "grupoaxo"),

    # Xcaret
    "Xcaret": ("xcaret", "xcaret"),
    "Xel-Há": ("xcaret", "xcaret"),

    # Soriana
    "Soriana": ("soriana", "soriana"),
    "Soriana Hiper": ("soriana", "soriana"),

    # Círculo K
    "Círculo K": ("circulok", "circulok"),
    "Tiendas Extra": ("circulok", "circulok"),

    # OXXO
    "OXXO": ("oxxo", "oxxo"),
    "Oxxo Gas": ("oxxo", "oxxo"),

    # Edicom
    "Cinemex": ("edicom", "edicom"),
    "Six Flags México": ("edicom", "edicom"),
}

# Comercios sin portal conocido
SIN_PORTAL = [
    "California (Café)", "Famsa", "Best Buy México",
    "Licio México", "The Home Store", "Lowe's México",
    "Airbnb", "Booking.com", "AliExpress", "Temu",
    "Little Caesars", "Papa John's", "Dunkin' Donuts México",
    "NH Hoteles", "Krystal", "Best Western México",
    "Hampton Inn", "Boletia", "Superboletos", "Tecnolite",
    "Genoma Lab", "Pacific (PacSun)", "Gold's Gym"
]


def importar_portales(csv_path: str):
    db = SessionLocal()
    try:
        # Limpiar tabla primero
        db.query(PortalFacturacion).delete()
        db.commit()
        print("Tabla limpiada")

        importados = 0
        sin_portal = 0
        errores = 0

        with open(csv_path, encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader)  # saltar header 1
            next(reader)  # saltar header 2

            for row in reader:
                if len(row) < 4:
                    continue

                _, comercio, sitio_web, portal_url = row[0], row[1], row[2], row[3]
                comercio = comercio.strip()
                portal_url = portal_url.strip() if portal_url else ""  # ← agregar esto

                if not comercio:
                    continue

                # Detectar si tiene portal válido
                portal_valido = (
                    portal_url and
                    portal_url.startswith("http") and
                    portal_url not in ["no emite facturas validas", "no emite facturas"] and
                    "Depende" not in portal_url and
                    "varia" not in portal_url.lower() and
                    "correo" not in portal_url.lower() and
                    "whatsapp" not in portal_url.lower()
                )

                # Obtener grupo y conector
                grupo_info = GRUPOS.get(comercio, (None, "manual"))
                grupo = grupo_info[0]
                conector = grupo_info[1] if portal_valido else "manual"

                # Status del portal
                activo = bool(comercio not in SIN_PORTAL and portal_valido)  # ← cambiar a bool()
                status = "ACTIVO" if activo else "SIN_PORTAL"

                try:
                    portal = PortalFacturacion(
                        comercio=comercio,
                        grupo=grupo,
                        portal_url=portal_url if portal_valido else None,
                        conector=conector,
                        activo=activo,
                        status_portal=status
                    )
                    db.add(portal)
                    importados += 1

                    estado = "✅" if activo else "❌"
                    conector_txt = f"[{conector}]" if conector != "manual" else "[manual]"
                    print(f"  {estado} {comercio:<40} {conector_txt}")

                except Exception as e:
                    errores += 1
                    print(f"  ⚠ Error en {comercio}: {e}")

        db.commit()

        print(f"\n{'='*50}")
        print(f"IMPORTACIÓN COMPLETADA")
        print(f"  Total importados: {importados}")
        print(f"  Con conector automático: {len([g for g in GRUPOS.values() if g[1] != 'manual'])}")
        print(f"  Manual/sin portal: {importados - len(GRUPOS)}")
        print(f"  Errores: {errores}")

    finally:
        db.close()


if __name__ == "__main__":
    csv_path = "Directorio.csv"
    print(f"Importando desde: {csv_path}")
    importar_portales(csv_path)