import base64
import zipfile
import io
from datetime import date
from satcfdi.pacs.sat import SAT, EstadoComprobante
from satcfdi.models.signer import Signer

class SATError(Exception):
    pass

class SATClient:
    def __init__(self, cert_pem: bytes, key_der: bytes, password: str):
        try:
            self.signer = Signer.load(
                certificate=cert_pem,
                key=key_der,
                password=password
            )
            self.rfc = self.signer.rfc
            self.sat = SAT(signer=self.signer)
        except Exception as e:
            raise SATError(f"Error cargando credenciales: {str(e)}")

    def solicita_descarga(self, date_from: str, date_to: str, rfc_receptor: str = None) -> str:
        try:
            fecha_inicial = date.fromisoformat(date_from.split("T")[0])
            fecha_final = date.fromisoformat(date_to.split("T")[0])

            resultado = self.sat.recover_comprobante_received_request(
                fecha_inicial=fecha_inicial,
                fecha_final=fecha_final,
                rfc_receptor=rfc_receptor or self.rfc,
                estado_comprobante=EstadoComprobante.VIGENTE,
            )

            if resultado.get("CodEstatus") != "5000":
                raise SATError(
                    f"SAT rechazó solicitud. "
                    f"Código: {resultado.get('CodEstatus')} "
                    f"Mensaje: {resultado.get('Mensaje')}"
                )

            return resultado.get("IdSolicitud")

        except SATError:
            raise
        except Exception as e:
            raise SATError(f"Error al solicitar descarga: {str(e)}")

    def verifica_descarga(self, id_solicitud: str) -> dict:
        try:
            resultado = self.sat.recover_comprobante_status(
                id_solicitud=id_solicitud
            )

            paquetes = resultado.get("IdsPaquetes", [])
            return {
                "codigo": str(resultado.get("CodEstatus", "")),
                "estado": str(resultado.get("EstadoSolicitud", "")),
                "mensaje": str(resultado.get("Mensaje", "")),
                "total_paquetes": int(resultado.get("NumeroCFDIs", 0)),
                "paquetes": paquetes if paquetes else [],
            }

        except SATError:
            raise
        except Exception as e:
            raise SATError(f"Error al verificar descarga: {str(e)}")

    def descarga_paquete(self, id_paquete: str) -> list[bytes]:
        try:
            resultado = self.sat.recover_comprobante_download(
                id_paquete=id_paquete
            )

            status = resultado[0]
            zip_b64 = resultado[1]

            if status.get("CodEstatus") != "5000":
                raise SATError(
                    f"Error descargando paquete. "
                    f"Código: {status.get('CodEstatus')} "
                    f"Mensaje: {status.get('Mensaje')}"
                )

            zip_bytes = base64.b64decode(zip_b64)
            xmls = []

            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
                for nombre in z.namelist():
                    if nombre.endswith(".xml"):
                        xmls.append(z.read(nombre))

            return xmls

        except SATError:
            raise
        except Exception as e:
            raise SATError(f"Error al descargar paquete: {str(e)}")