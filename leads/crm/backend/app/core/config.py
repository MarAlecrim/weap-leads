import secrets
import warnings
from typing import Annotated, Any, Literal

from pydantic import (
    AnyUrl,
    BeforeValidator,
    EmailStr,
    HttpUrl,
    computed_field,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL
from typing_extensions import Self


def parse_cors(v: Any) -> list[str] | str:
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",") if i.strip()]
    elif isinstance(v, list | str):
        return v
    raise ValueError(v)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Use top level .env file (one level above ./backend/)
        env_file=(".env", "../.env"),
        env_ignore_empty=True,
        extra="ignore",
    )
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = secrets.token_urlsafe(32)
    # 60 minutes * 24 hours * 8 days = 8 days
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    FRONTEND_HOST: str = "http://localhost:5173"
    # endereço do CRM para as contas de clientes (link nos lembretes de follow-up)
    CLIENTTO_HOST: str = "https://app.clientto.com.br"
    # lembretes de follow-up no WhatsApp (verificador a cada 5 min dentro da api)
    LEMBRETES_LIGADOS: bool = True
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    BACKEND_CORS_ORIGINS: Annotated[
        list[AnyUrl] | str, BeforeValidator(parse_cors)
    ] = []

    @computed_field  # type: ignore[prop-decorator]
    @property
    def all_cors_origins(self) -> list[str]:
        return [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS] + [
            self.FRONTEND_HOST
        ]

    PROJECT_NAME: str = "Weap Leads"
    # Região onde a Weap atende além das cidades dos clientes (conta na nota).
    CIDADES_ATENDIDAS: str = "LONDRINA,CAMBE,IBIPORA,ARAPONGAS,ROLANDIA,APUCARANA"
    # Banco do agente (weap_sdr), só leitura: marca quem já está no disparo. Vazio = desligado.
    AGENTE_DB_URL: str | None = None
    # Evolution API: "url|chave;url2|chave2" (só no .env do servidor). Vazio = não mostra a conexão.
    EVOLUTION_APIS: str = ""
    # Para onde a Evolution manda as mensagens dos números conectados pela tela (agente 03 no n8n).
    EVOLUTION_WEBHOOK: str = "https://webhooks7.mercadonet.com.br/webhook/weap-agente"
    # Asaas (cobrança do Clientto). Chave e token só no .env do servidor, nunca no código.
    # Sandbox: https://api-sandbox.asaas.com/v3 ; produção: https://api.asaas.com/v3
    ASAAS_URL: str = "https://api-sandbox.asaas.com/v3"
    ASAAS_API_KEY: str = ""
    # o mesmo token configurado no webhook do painel do Asaas (cabeçalho asaas-access-token)
    ASAAS_WEBHOOK_TOKEN: str = ""
    # nota fiscal de serviço automática (vazio = não emite): código do serviço da prefeitura,
    # descrição e alíquota de ISS que o contador definir
    ASAAS_NFSE_SERVICO: str = ""
    ASAAS_NFSE_DESCRICAO: str = "Licença de uso do sistema Clientto"
    ASAAS_NFSE_ISS: float = 0.0
    # cadastro aberto com teste grátis em app.clientto.com.br/cadastro
    TESTE_ABERTO: bool = True
    # Cloudflare Turnstile no cadastro (vazio = sem captcha)
    TURNSTILE_SECRET: str = ""
    # CRM interno: ninguém se cadastra sozinho; o admin cria os usuários.
    ALLOW_SIGNUP: bool = False
    SENTRY_DSN: HttpUrl | None = None
    POSTGRES_SERVER: str
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str = ""
    POSTGRES_DB: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        # URL.create escapa a senha (a do servidor tem + / =, vindos do openssl base64)
        return URL.create(
            "postgresql+psycopg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_SERVER,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        ).render_as_string(hide_password=False)

    SMTP_TLS: bool = True
    SMTP_SSL: bool = False
    SMTP_PORT: int = 587
    SMTP_HOST: str | None = None
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    EMAILS_FROM_EMAIL: EmailStr | None = None
    EMAILS_FROM_NAME: str | None = None

    @model_validator(mode="after")
    def _set_default_emails_from(self) -> Self:
        if not self.EMAILS_FROM_NAME:
            self.EMAILS_FROM_NAME = self.PROJECT_NAME
        return self

    EMAIL_RESET_TOKEN_EXPIRE_HOURS: int = 48

    @computed_field  # type: ignore[prop-decorator]
    @property
    def emails_enabled(self) -> bool:
        return bool(self.SMTP_HOST and self.EMAILS_FROM_EMAIL)

    EMAIL_TEST_USER: EmailStr = "test@example.com"
    FIRST_SUPERUSER: EmailStr
    FIRST_SUPERUSER_PASSWORD: str

    def _check_default_secret(self, var_name: str, value: str | None) -> None:
        if value == "changethis":
            message = (
                f'The value of {var_name} is "changethis", '
                "for security, please change it, at least for deployments."
            )
            if self.ENVIRONMENT == "local":
                warnings.warn(message, stacklevel=1)
            else:
                raise ValueError(message)

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        self._check_default_secret("SECRET_KEY", self.SECRET_KEY)
        self._check_default_secret("POSTGRES_PASSWORD", self.POSTGRES_PASSWORD)
        self._check_default_secret(
            "FIRST_SUPERUSER_PASSWORD", self.FIRST_SUPERUSER_PASSWORD
        )

        return self


settings = Settings()  # type: ignore
