"""
Gestión de usuarios — solo administradores.
Crear, cambiar rol, activar/desactivar y resetear contraseña.
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.users import User
from app.auth import hash_password, require_admin

router = APIRouter(prefix="/users", tags=["users"])

ROLES = {"admin", "caja", "caja_diaria"}


# ── Schemas ──────────────────────────────────────────────────────
class UserCreate(BaseModel):
    username: str
    password: str
    role:     str = "caja"

class UserUpdate(BaseModel):
    role:   Optional[str]  = None
    active: Optional[bool] = None

class PasswordReset(BaseModel):
    password: str


def _out(u: User) -> dict:
    return {
        "id":         u.id,
        "username":   u.username,
        "role":       u.role,
        "active":     bool(u.active),
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


def _active_admins(db: Session) -> int:
    return db.query(User).filter(User.role == "admin", User.active == True).count()


# ── GET /users ───────────────────────────────────────────────────
@router.get("")
def list_users(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    users = db.query(User).order_by(User.active.desc(), User.username).all()
    return [_out(u) for u in users]


# ── POST /users ──────────────────────────────────────────────────
@router.post("", status_code=201)
def create_user(body: UserCreate, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    username = body.username.strip()
    if not username:
        raise HTTPException(400, "El nombre de usuario es obligatorio")
    if len(body.password or "") < 4:
        raise HTTPException(400, "La contraseña debe tener al menos 4 caracteres")
    if body.role not in ROLES:
        raise HTTPException(400, f"Rol inválido. Opciones: {', '.join(sorted(ROLES))}")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(409, "Ya existe un usuario con ese nombre")

    user = User(username=username, password_hash=hash_password(body.password), role=body.role, active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return _out(user)


# ── PUT /users/{id} ──────────────────────────────────────────────
@router.put("/{user_id}")
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Usuario no encontrado")

    # Cambio de rol
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(400, f"Rol inválido. Opciones: {', '.join(sorted(ROLES))}")
        # No dejar el sistema sin ningún admin activo
        if user.role == "admin" and body.role != "admin" and user.active and _active_admins(db) <= 1:
            raise HTTPException(409, "No se puede quitar el último administrador activo")
        if user.id == admin.id and body.role != "admin":
            raise HTTPException(409, "No podés quitarte a vos mismo el rol de administrador")
        user.role = body.role

    # Activar / desactivar
    if body.active is not None:
        if not body.active:
            if user.id == admin.id:
                raise HTTPException(409, "No podés desactivar tu propio usuario")
            if user.role == "admin" and user.active and _active_admins(db) <= 1:
                raise HTTPException(409, "No se puede desactivar el último administrador activo")
        user.active = body.active

    db.commit()
    db.refresh(user)
    return _out(user)


# ── POST /users/{id}/reset-password ──────────────────────────────
@router.post("/{user_id}/reset-password")
def reset_password(
    user_id: int,
    body: PasswordReset,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Usuario no encontrado")
    if len(body.password or "") < 4:
        raise HTTPException(400, "La contraseña debe tener al menos 4 caracteres")
    user.password_hash = hash_password(body.password)
    db.commit()
    return {"ok": True}
