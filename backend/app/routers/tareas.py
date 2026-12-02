"""La tarea periódica llamada desde afuera.

En vez de pagar un cron job de Render, un servicio de cron gratuito (cron-job.org) hace
`POST /tareas/tick` cada minuto con la clave en el header `X-Tareas-Clave`. Responde al
instante y corre `app.jobs.tick` después, así el aviso nunca espera. Si la anterior todavía
no terminó, no arranca otra. Sin `TAREAS_CLAVE` configurada, la ruta no existe (404).
"""

import hmac
import logging
import threading
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, status

from app.config import get_settings
from app.jobs import tick

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tareas", tags=["tareas"])

_corriendo = threading.Lock()


def _correr() -> None:
    try:
        tick.main()
    except Exception:
        logger.exception("tick: falló")
    finally:
        _corriendo.release()


@router.post("/tick", status_code=status.HTTP_202_ACCEPTED)
def correr_tick(
    tareas: BackgroundTasks,
    clave: Annotated[str | None, Header(alias="X-Tareas-Clave")] = None,
) -> dict[str, str]:
    esperada = get_settings().tareas_clave
    if not esperada:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if not clave or not hmac.compare_digest(clave.encode(), esperada.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clave incorrecta")
    if not _corriendo.acquire(blocking=False):
        return {"estado": "ya estaba corriendo"}
    tareas.add_task(_correr)
    return {"estado": "en marcha"}
