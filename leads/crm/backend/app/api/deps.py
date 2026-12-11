from collections.abc import Generator
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pydantic import ValidationError
from sqlmodel import Session

from app import planos
from app.core import security
from app.core.config import settings
from app.core.db import engine
from app.models import CONTA_WEAP, Conta, TokenPayload, User

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/login/access-token"
)


def get_db() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_db)]
TokenDep = Annotated[str, Depends(reusable_oauth2)]


# conta com fatura em aberto, suspensa, cancelada ou teste encerrado só usa isto
LIVRE_SEM_ASSINATURA = (
    "/assinatura",
    "/contas/minha",
    "/contas/termos",
    "/users/me",
    "/login",
)


def get_current_user(request: Request, session: SessionDep, token: TokenDep) -> User:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
    except (InvalidTokenError, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )
    user = session.get(User, token_data.sub)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    if user.conta_id != CONTA_WEAP:
        conta = session.get(Conta, user.conta_id)
        if not conta or not conta.ativo:
            raise HTTPException(status_code=403, detail="Conta desativada.")
        if conta.situacao in planos.SO_ASSINATURA:
            caminho = request.url.path.removeprefix(settings.API_V1_STR)
            if not caminho.startswith(LIVRE_SEM_ASSINATURA):
                raise HTTPException(
                    status_code=402,
                    detail="Assinatura pendente. Abra a aba Assinatura para continuar.",
                )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_active_superuser(current_user: CurrentUser) -> User:
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=403, detail="The user doesn't have enough privileges"
        )
    return current_user


def get_current_weap_admin(current_user: CurrentUser) -> User:
    """Administrador da WEAP: mexe no que é de todas as contas (números, nichos, contas)."""
    if not current_user.is_superuser or current_user.conta_id != CONTA_WEAP:
        raise HTTPException(
            status_code=403, detail="Só o administrador da WEAP pode fazer isso."
        )
    return current_user


def e_admin_weap(u: User) -> bool:
    return u.is_superuser and u.conta_id == CONTA_WEAP


def requer(recurso: str):  # type: ignore[no-untyped-def]
    """Dependência: o plano da conta precisa incluir o recurso (funil, campanhas, disparo...)."""

    def _confere(session: SessionDep, u: CurrentUser) -> None:
        planos.exige(session.get(Conta, u.conta_id), recurso)

    return Depends(_confere)
