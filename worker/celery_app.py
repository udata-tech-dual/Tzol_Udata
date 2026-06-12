import threading
import time
import logging

logger = logging.getLogger(__name__)
_worker_started = False

def run_worker():
    """Worker que corre en background verificando solicitudes cada 2 minutos."""
    from worker.tasks.verify_download import poll_pending_requests

    logger.info("🔄 Worker SAT iniciado — verificando cada 2 minutos")

    while True:
        try:
            logger.info("Worker: revisando solicitudes pendientes...")
            poll_pending_requests()
        except Exception as e:
            logger.error(f"Worker error: {str(e)}")

        time.sleep(120)  # 2 minutos

def start_worker():
    """Inicia el worker en un thread daemon."""
    global _worker_started
    if _worker_started:
        return
    _worker_started = True
    thread = threading.Thread(target=run_worker, daemon=True, name="SAT-Worker")
    thread.start()
    logger.info("✓ Worker SAT arrancado en background")