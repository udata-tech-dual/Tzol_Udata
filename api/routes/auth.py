from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel, EmailStr
from db.session import get_db
from models.user import User
from api.auth import hash_password, verify_password, create_access_token
import uuid

router = APIRouter()

from typing import Optional

class RegisterRequest(BaseModel):
    email: str
    password: str
    nombre: Optional[str] = None
    rfc: Optional[str] = None

class LoginRequest(BaseModel):
    email: str
    password: str

from typing import Optional

class RegisterRequest(BaseModel):
    email: str
    password: str
    nombre: Optional[str] = None
    rfc: Optional[str] = None
    
@router.post("/register")
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    """Registro de nuevo usuario."""
    # Verificar si ya existe
    existing = db.query(User).filter_by(email=body.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="El email ya está registrado")

    # Crear usuario
    user = User(
        id=uuid.uuid4(),
        email=body.email,
        nombre=body.nombre,
        rfc=body.rfc,
        password_hash=hash_password(body.password)
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Generar token
    token = create_access_token(str(user.id), user.email)

    return {
        "success": True,
        "user_id": str(user.id),
        "email": user.email,
        "nombre": user.nombre,
        "token": token,
        "message": "Usuario registrado exitosamente"
    }


@router.post("/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    """Login de usuario existente."""
    user = db.query(User).filter_by(email=body.email).first()

    if not user or not user.password_hash:
        raise HTTPException(status_code=401, detail="Email o contraseña incorrectos")

    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email o contraseña incorrectos")

    token = create_access_token(str(user.id), user.email)

    return {
        "success": True,
        "user_id": str(user.id),
        "email": user.email,
        "nombre": user.nombre,
        "rfc": user.rfc,
        "token": token,
    }


@router.get("/me")
def get_me(db: Session = Depends(get_db), current_user=Depends(None)):
    """Retorna el usuario autenticado."""
    from api.auth import get_current_user
    return {
        "user_id": str(current_user.id),
        "email": current_user.email,
        "nombre": current_user.nombre,
        "rfc": current_user.rfc,
    }