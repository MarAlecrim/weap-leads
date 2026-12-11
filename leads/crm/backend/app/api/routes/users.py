import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, func, select

from app import assinatura, contas, crud, planos
from app.api.deps import (
    CurrentUser,
    SessionDep,
    e_admin_weap,
    get_current_active_superuser,
)
from app.core.config import settings
from app.core.security import get_password_hash, verify_password
from app.funil import sincronia
from app.models import (
    Conta,
    Message,
    UpdatePassword,
    User,
    UserCreate,
    UserPublic,
    UserRegister,
    UsersPublic,
    UserUpdate,
    UserUpdateMe,
)
from app.utils import generate_new_account_email, send_email

router = APIRouter(prefix="/users", tags=["users"])


def _da_conta(session: SessionDep, u: User, user_id: uuid.UUID) -> User | None:
    """O usuário, se quem pede pode mexer nele (o administrador da WEAP vê todas as contas)."""
    alvo = session.get(User, user_id)
    if alvo and not e_admin_weap(u) and alvo.conta_id != u.conta_id:
        return None
    return alvo


def _checa_conta(session: SessionDep, dados: Any, conta_id: int) -> None:
    """A conta existe e os números do usuário são dela (número de outra conta é ignorado)."""
    if not session.get(Conta, conta_id):
        raise HTTPException(status_code=422, detail="Conta não encontrada.")
    if dados.numeros:
        dados.numeros = contas.filtra(contas.mapa(session), dados.numeros, conta_id)
    if getattr(dados, "gestor_id", None):
        g = session.get(User, dados.gestor_id)
        if not g or g.conta_id != conta_id or g.perfil != "gestor":
            raise HTTPException(status_code=422, detail="Gestor não encontrado.")


def _checa_limite(session: SessionDep, conta_id: int) -> None:
    """O plano da conta tem um máximo de usuários ativos."""
    lim = planos.max_usuarios(session.get(Conta, conta_id))
    if lim is not None and assinatura.usuarios_ativos(session, conta_id) >= lim:
        raise HTTPException(
            status_code=402,
            detail=f"Seu plano permite {lim} usuário(s) ativo(s). "
            "Desative alguém ou suba de plano em Assinatura.",
        )


@router.get(
    "/",
    response_model=UsersPublic,
)
def read_users(
    session: SessionDep,
    current_user: Annotated[User, Depends(get_current_active_superuser)],
    skip: int = 0,
    limit: int = 100,
) -> Any:
    """
    Retrieve users (da conta de quem pede; o administrador da WEAP vê todas).
    """

    count_statement = select(func.count()).select_from(User)
    statement = (
        select(User).order_by(col(User.created_at).desc()).offset(skip).limit(limit)
    )
    if not e_admin_weap(current_user):
        count_statement = count_statement.where(User.conta_id == current_user.conta_id)
        statement = statement.where(User.conta_id == current_user.conta_id)
    count = session.exec(count_statement).one()

    users = session.exec(statement).all()

    users_public = [UserPublic.model_validate(user) for user in users]
    return UsersPublic(data=users_public, count=count)


@router.post("/", response_model=UserPublic)
def create_user(
    *,
    session: SessionDep,
    current_user: Annotated[User, Depends(get_current_active_superuser)],
    user_in: UserCreate,
) -> Any:
    """
    Create new user (na conta de quem cria; o administrador da WEAP escolhe a conta).
    """
    if not e_admin_weap(current_user):
        user_in.exporta_tudo = False  # só o administrador da WEAP libera
    if not e_admin_weap(current_user) or not user_in.conta_id:
        user_in.conta_id = current_user.conta_id
    _checa_conta(session, user_in, user_in.conta_id)
    if user_in.is_active:
        _checa_limite(session, user_in.conta_id)
    user = crud.get_user_by_email(session=session, email=user_in.email)
    if user:
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system.",
        )

    user = crud.create_user(session=session, user_create=user_in)
    sincronia.reatribuir(session, list(user.numeros or []))
    if settings.emails_enabled and user_in.email:
        email_data = generate_new_account_email(
            email_to=user_in.email, username=user_in.email, password=user_in.password
        )
        send_email(
            email_to=user_in.email,
            subject=email_data.subject,
            html_content=email_data.html_content,
        )
    return user


@router.patch("/me", response_model=UserPublic)
def update_user_me(
    *, session: SessionDep, user_in: UserUpdateMe, current_user: CurrentUser
) -> Any:
    """
    Update own user.
    """

    if user_in.email:
        existing_user = crud.get_user_by_email(session=session, email=user_in.email)
        if existing_user and existing_user.id != current_user.id:
            raise HTTPException(
                status_code=409, detail="User with this email already exists"
            )
    user_data = user_in.model_dump(exclude_unset=True)
    current_user.sqlmodel_update(user_data)
    session.add(current_user)
    session.commit()
    session.refresh(current_user)
    return current_user


@router.patch("/me/password", response_model=Message)
def update_password_me(
    *, session: SessionDep, body: UpdatePassword, current_user: CurrentUser
) -> Any:
    """
    Update own password.
    """
    verified, _ = verify_password(body.current_password, current_user.hashed_password)
    if not verified:
        raise HTTPException(status_code=400, detail="Incorrect password")
    if body.current_password == body.new_password:
        raise HTTPException(
            status_code=400, detail="New password cannot be the same as the current one"
        )
    hashed_password = get_password_hash(body.new_password)
    current_user.hashed_password = hashed_password
    session.add(current_user)
    session.commit()
    return Message(message="Password updated successfully")


@router.get("/me", response_model=UserPublic)
def read_user_me(current_user: CurrentUser) -> Any:
    """
    Get current user.
    """
    return current_user


@router.delete("/me", response_model=Message)
def delete_user_me(session: SessionDep, current_user: CurrentUser) -> Any:
    """
    Delete own user.
    """
    if current_user.is_superuser:
        raise HTTPException(
            status_code=403, detail="Super users are not allowed to delete themselves"
        )
    session.delete(current_user)
    session.commit()
    return Message(message="User deleted successfully")


@router.post("/signup", response_model=UserPublic)
def register_user(session: SessionDep, user_in: UserRegister) -> Any:
    """
    Create new user without the need to be logged in (desligado no CRM: ALLOW_SIGNUP).
    """
    if not settings.ALLOW_SIGNUP:
        raise HTTPException(
            status_code=403, detail="Cadastro fechado. Peça acesso ao administrador."
        )
    user = crud.get_user_by_email(session=session, email=user_in.email)
    if user:
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system",
        )
    user_create = UserCreate.model_validate(user_in)
    user = crud.create_user(session=session, user_create=user_create)
    return user


@router.get("/{user_id}", response_model=UserPublic)
def read_user_by_id(
    user_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> Any:
    """
    Get a specific user by id.
    """
    user = _da_conta(session, current_user, user_id)
    if user == current_user:
        return user
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=403,
            detail="The user doesn't have enough privileges",
        )
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.patch(
    "/{user_id}",
    response_model=UserPublic,
)
def update_user(
    *,
    session: SessionDep,
    current_user: Annotated[User, Depends(get_current_active_superuser)],
    user_id: uuid.UUID,
    user_in: UserUpdate,
) -> Any:
    """
    Update a user.
    """

    db_user = _da_conta(session, current_user, user_id)
    if db_user:
        if not e_admin_weap(current_user):
            user_in.conta_id = None
            user_in.exporta_tudo = None  # só o administrador da WEAP libera
        _checa_conta(session, user_in, user_in.conta_id or db_user.conta_id)
        if user_in.is_active and not db_user.is_active:  # reativar conta no limite
            _checa_limite(session, user_in.conta_id or db_user.conta_id)
    if not db_user:
        raise HTTPException(
            status_code=404,
            detail="The user with this id does not exist in the system",
        )
    if user_in.email:
        existing_user = crud.get_user_by_email(session=session, email=user_in.email)
        if existing_user and existing_user.id != user_id:
            raise HTTPException(
                status_code=409, detail="User with this email already exists"
            )

    antes = list(db_user.numeros or [])
    db_user = crud.update_user(session=session, db_user=db_user, user_in=user_in)
    # cards dos números que mudaram de dono vão para o dono novo (ex.: número passado do
    # Fabiano para o Cesar: os cards antigos deixam de mostrar o Fabiano)
    sincronia.reatribuir(session, antes + list(db_user.numeros or []))
    session.refresh(db_user)
    return db_user


@router.delete("/{user_id}")
def delete_user(
    session: SessionDep,
    current_user: Annotated[User, Depends(get_current_active_superuser)],
    user_id: uuid.UUID,
) -> Message:
    """
    Delete a user.
    """
    user = _da_conta(session, current_user, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user == current_user:
        raise HTTPException(
            status_code=403, detail="Super users are not allowed to delete themselves"
        )
    numeros = list(user.numeros or [])
    session.delete(user)
    session.commit()
    sincronia.reatribuir(session, numeros)
    return Message(message="User deleted successfully")
