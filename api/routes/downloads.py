from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel
from db.session import get_db
from models.sat_request import SATRequest
from api.auth import get_current_user
from datetime import date
import threading
import calendar

router = APIRouter()


class DownloadRequest(BaseModel):
    date_from: str
    date_to: str


def split_in_months(date_from: date, date_to: date) -> list[tuple[date, date]]:
    periods = []
    current = date_from.replace(day=1)
    while current <= date_to:
        last_day = calendar.monthrange(current.year, current.month)[1]
        end = current.replace(day=last_day)
        if end > date_to:
            end = date_to
        start = max(current, date_from)
        periods.append((start, end))
        if current.month == 12:
            current = current.replace(year=current.year + 1, month=1, day=1)
        else:
            current = current.replace(month=current.month + 1, day=1)
    return periods


@router.post("/download")
def request_sat_download(
    body: DownloadRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    try:
        date_from = date.fromisoformat(body.date_from)
        date_to = date.fromisoformat(body.date_to)

        if date_from > date_to:
            raise HTTPException(status_code=400, detail="date_from debe ser menor que date_to")

        periods = split_in_months(date_from, date_to)

        def run_sequential():
            from worker.tasks.request_download import request_download
            import time
            for i, (start, end) in enumerate(periods):
                try:
                    request_download(
                        user_id=str(current_user.id),
                        date_from=start.isoformat(),
                        date_to=end.isoformat()
                    )
                    if i < len(periods) - 1:
                        time.sleep(5)
                except Exception as e:
                    import logging
                    logging.getLogger(__name__).error(f"Error en solicitud {i+1}: {str(e)}")

        thread = threading.Thread(target=run_sequential, daemon=True)
        thread.start()

        return {
            "success": True,
            "total_months": len(periods),
            "periods": [{"from": s.isoformat(), "to": e.isoformat()} for s, e in periods],
            "message": f"Se crearán {len(periods)} solicitud(es) al SAT."
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/requests")
def list_requests(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    requests = db.query(SATRequest).filter_by(
        user_id=str(current_user.id)
    ).order_by(SATRequest.created_at.desc()).limit(50).all()

    return [
        {
            "id": str(r.id),
            "status": r.status,
            "date_from": r.date_from.isoformat(),
            "date_to": r.date_to.isoformat(),
            "total_packages": r.total_packages,
            "error_message": r.error_message,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in requests
    ]


@router.get("/requests/summary")
def get_requests_summary(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    from sqlalchemy import func
    user_id = str(current_user.id)

    total = db.query(func.count(SATRequest.id)).filter_by(user_id=user_id).scalar()
    done = db.query(func.count(SATRequest.id)).filter_by(user_id=user_id, status='DONE').scalar()
    verifying = db.query(func.count(SATRequest.id)).filter_by(user_id=user_id, status='VERIFYING').scalar()
    failed = db.query(func.count(SATRequest.id)).filter_by(user_id=user_id, status='FAILED').scalar()

    return {
        "total": total,
        "done": done,
        "verifying": verifying,
        "failed": failed,
        "progress_pct": round((done / total * 100) if total > 0 else 0, 1)
    }


@router.get("/requests/{request_id}")
def get_request(
    request_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    req = db.query(SATRequest).filter_by(
        id=request_id,
        user_id=str(current_user.id)
    ).first()

    if not req:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")

    return {
        "id": str(req.id),
        "sat_request_id": req.sat_request_id,
        "status": req.status,
        "date_from": req.date_from.isoformat(),
        "date_to": req.date_to.isoformat(),
        "total_packages": req.total_packages,
        "error_message": req.error_message,
        "requested_at": req.requested_at.isoformat() if req.requested_at else None,
        "completed_at": req.completed_at.isoformat() if req.completed_at else None,
    }