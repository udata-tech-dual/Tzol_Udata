from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel
from db.session import get_db
from api.auth import get_current_user
from services.cora import query_cora
from models.cora_message import CoraMessage
import uuid
import logging

logger = logging.getLogger(__name__)
router = APIRouter()


class CoraRequest(BaseModel):
    question: str
    regime: str = None
    activity: str = None


@router.post("/cora/query")
async def ask_cora(
    body: CoraRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    if not body.question or len(body.question.strip()) < 3:
        raise HTTPException(status_code=400, detail="La pregunta es muy corta")

    try:
        # Guardar mensaje del usuario
        user_msg = CoraMessage(
            user_id=current_user.id,
            role='user',
            content=body.question
        )
        db.add(user_msg)
        db.commit()

        # Llamar al RAG
        response = await query_cora(
            user_id=str(current_user.id),
            question=body.question,
            regime=body.regime,
            activity=body.activity
        )

        # Guardar respuesta de Cora
        bot_msg = CoraMessage(
            user_id=current_user.id,
            role='bot',
            content=response.get("answer", "")
        )
        db.add(bot_msg)
        db.commit()

        return {
            "success": True,
            "question": body.question,
            "answer": response.get("answer", ""),
            "response_time_ms": response.get("response_time_ms", 0),
            "fragments_used": len(response.get("fragments_used", [])),
        }

    except Exception as e:
        logger.error(f"Error en Cora: {str(e)}")
        raise HTTPException(status_code=503, detail=str(e))


@router.get("/cora/history")
def get_history(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Retorna el historial de conversación del usuario con Cora."""
    messages = db.query(CoraMessage).filter_by(
        user_id=str(current_user.id)
    ).order_by(CoraMessage.created_at.asc()).limit(limit).all()

    return [
        {
            "id": str(m.id),
            "role": m.role,
            "content": m.content,
            "created_at": m.created_at.isoformat()
        }
        for m in messages
    ]


@router.delete("/cora/history")
def clear_history(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Borra el historial de conversación del usuario."""
    db.query(CoraMessage).filter_by(
        user_id=str(current_user.id)
    ).delete()
    db.commit()
    return {"success": True, "message": "Historial borrado"}


@router.get("/cora/health")
async def cora_health():
    import httpx
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            res = await client.get("http://192.168.1.58:8001/health")
            if res.status_code == 200:
                return {
                    "status": "ok",
                    "rag_service": "conectado",
                    "rag_host": "192.168.1.58:8001"
                }
    except Exception:
        pass
    return {"status": "error", "rag_service": "desconectado"}