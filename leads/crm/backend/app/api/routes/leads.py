import csv
import tempfile
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import select

from app import contas, creditos, planos
from app.api.deps import CurrentUser, SessionDep, e_admin_weap, get_current_weap_admin
from app.leads import evolution, repo, texto
from app.models import CONTA_WEAP, Conta, User

router = APIRouter(prefix="/leads", tags=["leads"])


class Socio(BaseModel):
    nome: str
    pessoa_fisica: bool
    qualificacao: str
    desde: str | None
    administra: bool


class Lead(BaseModel):
    cnpj: str
    nome: str
    razao_social: str
    atividade: str
    cnae: str | None
    porte: str
    simples: bool
    capital_social: float
    anos: int | None
    bairro: str
    cidade: str
    uf: str | None
    endereco: str
    telefone1: str
    telefone2: str
    whatsapp: str
    email: str
    # telefone e e-mail de mentira, para a tela borrar (conta de cliente, antes de gastar crédito)
    oculto: bool = False
    decisor: str
    n_socios: int
    nota: int
    motivos: list[str]
    no_disparo: bool


class LeadFicha(Lead):
    socios: list[Socio]


class LeadsPagina(BaseModel):
    data: list[Lead]
    count: int
    pagina: int
    por_pagina: int


class Opcao(BaseModel):
    id: str
    nome: str


class Cidade(Opcao):
    uf: str | None = None
    empresas: int


class Perfil(Opcao):
    clientes: int


class Opcoes(BaseModel):
    nichos: list[Opcao]
    cnaes: list[Opcao]
    ufs: list[Opcao]
    cidades: list[Cidade]
    portes: list[Opcao]
    ofertas: list[Perfil]
    pesos: dict[str, int]
    motivos: dict[str, str]


class Cliente(BaseModel):
    nome: str
    ofertas: list[str]
    ativo: bool
    valor: float
    cnpj: str | None
    atividade: str
    porte: str
    anos: int | None
    cidade: str
    socios: int
    achou: bool


class PlanilhaPedido(BaseModel):
    filtros: dict[str, Any] = {}
    cnpjs: list[str] = []
    pular_disparo: bool = True
    # só no "Mandar para o disparo": números que vão disparar esta lista (vazio = por estado)
    instancias: list[str] = []
    # só no "Mandar para o disparo": campanha dos leads (os números passam a ser os dela)
    campanha_id: int | None = None


class Numero(BaseModel):
    instancia: str
    numero: str
    responsavel: str
    aviso: str = ""
    cidade: str = ""
    ativo: bool
    ufs: list[str]
    conta: str = ""
    # travas do disparo (só números de clientes)
    enviados_hoje: int | None = None
    limite_hoje: int | None = None
    pausado: str = ""


class Conexoes(BaseModel):
    configurado: bool
    estados: dict[str, str]
    falhas: list[str]


class Nicho(BaseModel):
    id: str
    nome: str
    cnaes: list[Opcao]


class NichoDados(BaseModel):
    nome: str
    cnaes: list[str]


class NumeroDados(BaseModel):
    """Cadastro de um número pela tela do Admin."""

    instancia: str
    numero: str = ""
    responsavel: str
    aviso: str
    cidade: str = ""
    ativo: bool = True
    ufs: list[str] = []


def _fone(v: str, campo: str) -> str:
    d = "".join(ch for ch in v if ch.isdigit())
    if not d:
        return ""
    if len(d) in (10, 11):
        d = "55" + d
    if not (d.startswith("55") and len(d) in (12, 13)):
        raise HTTPException(
            status_code=422, detail=f"{campo}: use DDD + número, ex.: 41 99134-8881"
        )
    return d


def _limpa_numero(n: NumeroDados) -> dict[str, Any]:
    ufs = list(dict.fromkeys(u.strip().upper() for u in n.ufs if u.strip()))
    if bad := [u for u in ufs if u not in texto.UFS]:
        raise HTTPException(
            status_code=422, detail=f"Estado inválido: {', '.join(bad)}"
        )
    instancia = n.instancia.strip()
    if not instancia:
        raise HTTPException(status_code=422, detail="Informe o nome da instância")
    aviso = _fone(n.aviso, "Celular de aviso")
    if not aviso:
        raise HTTPException(status_code=422, detail="Informe o celular de aviso")
    if not n.responsavel.strip():
        raise HTTPException(status_code=422, detail="Informe o responsável")
    return {
        "instancia": instancia,
        "numero": _fone(n.numero, "Número"),
        "responsavel": n.responsavel.strip(),
        "aviso": aviso,
        "cidade": n.cidade.strip(),
        "ativo": n.ativo,
        "ufs": ufs,
    }


def _salva(dados: dict[str, Any], novo: bool) -> None:
    try:
        ok = repo.salvar_numero(dados, novo)
    except repo.SemBancoDoAgente:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )
    except repo.SemPermissaoNosNumeros:
        raise HTTPException(
            status_code=409,
            detail="O banco do disparo ainda não deixa o CRM mudar os números (falta o SQL da tela de números).",
        )
    except repo.NumeroJaExiste:
        raise HTTPException(
            status_code=409, detail="Já existe um número com essa instância."
        )
    if not ok:
        raise HTTPException(status_code=404, detail="Número não encontrado")


class FilaResumo(BaseModel):
    aguardando: int
    enviando: int
    enviados_hoje: int
    enviados: int
    pulados: int


class FilaResultado(BaseModel):
    adicionados: int
    ja_no_disparo: int
    sem_whatsapp: int


def _filtros_do_pedido(
    session: SessionDep, u: CurrentUser, pedido: PlanilhaPedido
) -> repo.Filtros:
    q = {k: v for k, v in pedido.filtros.items() if v not in (None, "")}
    if "porte" in q and isinstance(q["porte"], str):
        q["porte"] = [q["porte"]]
    q.pop("pagina", None)
    try:
        return replace(_filtros(**q), disparo_de=contas.fila(session, u.conta_id))
    except TypeError:
        raise HTTPException(status_code=422, detail="Filtro inválido")


def _exige_marcados(u: CurrentUser, pedido: PlanilhaPedido) -> None:
    """Conta de cliente só tira da base os leads que marcou (não gasta crédito sem querer)."""
    if u.conta_id != CONTA_WEAP and not pedido.cnpjs:
        raise HTTPException(status_code=422, detail="Marque os leads que quer usar.")


def _linhas_do_pedido(
    session: SessionDep, u: CurrentUser, pedido: PlanilhaPedido
) -> list[dict[str, Any]]:
    return repo.para_planilha(
        session, _filtros_do_pedido(session, u, pedido), pedido.cnpjs or None
    )


def _registro(pedido: PlanilhaPedido) -> dict[str, Any]:
    """O que fica guardado no consumo de créditos: os filtros e quantos marcados."""
    return {
        "filtros": {k: v for k, v in pedido.filtros.items() if v not in (None, "")},
        "marcados": len(pedido.cnpjs),
    }


def _filtros(
    oferta: str = "geral",
    nicho: str = "",
    secundario: bool = False,
    cidade: str = "",
    bairro: str = "",
    nome: str = "",
    porte: list[str] | None = None,
    capital_min: float | None = None,
    capital_max: float | None = None,
    anos_min: int | None = None,
    anos_max: int | None = None,
    celular: bool = True,
    email: bool = False,
    socio: bool = False,
    nota_min: int | None = None,
    esconder_disparo: bool = False,
    uf: str = "",
    cnpj: str = "",
    cnae: list[str] | None = None,
    cnae_em: str = "principal",
) -> repo.Filtros:
    return repo.Filtros(
        oferta=oferta,
        nicho=nicho.strip(),
        secundario=secundario,
        cidade=cidade.strip(),
        bairro=bairro.strip(),
        nome=nome.strip(),
        porte=porte or [],
        capital_min=capital_min,
        capital_max=capital_max,
        anos_min=anos_min,
        anos_max=anos_max,
        celular=celular,
        email=email,
        socio=socio,
        nota_min=nota_min,
        esconder_disparo=esconder_disparo,
        uf=uf.strip().upper(),
        cnpj=repo.so_digitos(cnpj),
        cnae=[c for c in (cnae or []) if c.strip()],
        cnae_em=cnae_em,
    )


@router.get("/opcoes", response_model=Opcoes)
def opcoes(session: SessionDep, _u: CurrentUser) -> Any:
    """Listas para os filtros da busca."""
    return Opcoes(
        nichos=[Opcao(**n) for n in repo.nichos(session)],
        cnaes=[Opcao(**c) for c in repo.cnaes(session)],
        ufs=[Opcao(**u) for u in repo.ufs(session)],
        cidades=[Cidade(**c) for c in repo.cidades(session)],
        portes=[Opcao(id=k, nome=v) for k, v in texto.FAIXAS.items()],
        ofertas=[Perfil(**p) for p in repo.perfis(session)],
        pesos=repo.PESOS,
        motivos=repo.MOTIVOS,
    )


@router.get("/", response_model=LeadsPagina)
def buscar(
    session: SessionDep,
    u: CurrentUser,
    oferta: str = "geral",
    nicho: str = "",
    secundario: bool = False,
    cidade: str = "",
    bairro: str = "",
    nome: str = "",
    porte: Annotated[list[str] | None, Query()] = None,
    capital_min: float | None = None,
    capital_max: float | None = None,
    anos_min: int | None = None,
    anos_max: int | None = None,
    celular: bool = True,
    email: bool = False,
    socio: bool = False,
    nota_min: int | None = None,
    esconder_disparo: bool = False,
    uf: str = "",
    cnpj: str = "",
    cnae: Annotated[list[str] | None, Query()] = None,
    cnae_em: str = "principal",
    pagina: int = 1,
) -> Any:
    """Busca na base da Receita, da nota mais alta para a mais baixa."""
    f = _filtros(
        oferta,
        nicho,
        secundario,
        cidade,
        bairro,
        nome,
        porte,
        capital_min,
        capital_max,
        anos_min,
        anos_max,
        celular,
        email,
        socio,
        nota_min,
        esconder_disparo,
        uf=uf,
        cnpj=cnpj,
        cnae=cnae,
        cnae_em=cnae_em,
    )
    f = replace(f, disparo_de=contas.fila(session, u.conta_id))
    linhas, total = repo.buscar(session, f, pagina)
    pagos = creditos.liberados(session, u.conta_id, [r["cnpj"] for r in linhas])
    return LeadsPagina(
        data=[
            Lead(**creditos.esconde_contatos(u.conta_id, r, r["cnpj"] in pagos))
            for r in linhas
        ],
        count=total,
        pagina=pagina,
        por_pagina=repo.POR_PAGINA,
    )


@router.get("/clientes", response_model=list[Cliente])
def clientes(session: SessionDep, u: CurrentUser) -> Any:
    """Clientes atuais da Weap e o perfil deles na Receita (base da nota). Só a conta da WEAP,
    e só o administrador (gestor e vendedor não veem)."""
    if u.conta_id != CONTA_WEAP:
        return []
    if not (u.is_superuser or u.perfil == "admin"):
        raise HTTPException(
            status_code=403, detail="Só o administrador vê os clientes atuais."
        )
    return [Cliente(**c) for c in repo.clientes(session)]


@router.get("/fila", response_model=FilaResumo | None)
def fila(session: SessionDep, u: CurrentUser) -> Any:
    """Situação da fila do disparo da conta no banco do agente (vazio se não estiver ligado)."""
    r = repo.resumo_fila(*contas.fila(session, u.conta_id))
    return FilaResumo(**r) if r else None


@router.get("/numeros", response_model=list[Numero] | None)
def numeros(session: SessionDep, u: CurrentUser, todas: bool = False) -> Any:
    """Números de WhatsApp do disparo da conta, com os estados de cada um
    (vazio se o banco do agente não estiver ligado). Com todas=true, o administrador da WEAP
    recebe os números de todas as contas (tela Admin → Números), com o nome da conta.
    Gestor com números e vendedor recebem só os números atribuídos a eles."""
    r = repo.numeros()
    if r is None:
        return None
    m = contas.mapa(session)
    if todas and e_admin_weap(u):
        nomes = {c.id: c.nome for c in session.exec(select(Conta)).all()}
        travas = repo.disparo_dos_clientes()

        def trava(i: str) -> dict[str, Any]:
            t = travas.get(i)
            if not t:
                return {}
            return {k: t[k] for k in ("enviados_hoje", "limite_hoje", "pausado")}

        return [
            Numero(
                **n,
                conta=nomes.get(contas.do_numero(m, n["instancia"]), ""),
                **trava(n["instancia"]),
            )
            for n in r
        ]
    p = contas.permitidos(u)
    return [
        Numero(**n)
        for n in r
        if contas.do_numero(m, n["instancia"]) == u.conta_id
        and (p is None or n["instancia"] in p)
    ]


@router.get(
    "/numeros/conexao",
    response_model=Conexoes,
    dependencies=[Depends(get_current_weap_admin)],
)
def conexao_dos_numeros() -> Any:
    """Se cada número está conectado na Evolution (só administrador)."""
    return Conexoes(**evolution.conexoes())


@router.post(
    "/numeros",
    status_code=201,
    dependencies=[Depends(get_current_weap_admin)],
)
def criar_numero(dados: NumeroDados) -> None:
    """Cadastra um número de WhatsApp do disparo (só administrador)."""
    _salva(_limpa_numero(dados), novo=True)


@router.put(
    "/numeros/{instancia}",
    dependencies=[Depends(get_current_weap_admin)],
)
def alterar_numero(instancia: str, dados: NumeroDados) -> None:
    """Muda estados, responsável, celular de aviso e ligado/desligado de um número (só administrador)."""
    d = _limpa_numero(dados.model_copy(update={"instancia": instancia}))
    _salva(d, novo=False)


@router.post(
    "/numeros/{instancia}/retomar",
    status_code=204,
    dependencies=[Depends(get_current_weap_admin)],
)
def retomar_disparo(instancia: str) -> None:
    """Tira a pausa automática do disparo de um número de cliente (só administrador da WEAP)."""
    try:
        if not repo.retomar_disparo(instancia):
            raise HTTPException(status_code=422, detail="Esse número não está pausado.")
    except repo.SemBancoDoAgente:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )


@router.get(
    "/nichos",
    response_model=list[Nicho],
    dependencies=[Depends(get_current_weap_admin)],
)
def nichos(session: SessionDep) -> Any:
    """Nichos da busca e as atividades (CNAE) de cada um (só administrador)."""
    return [Nicho(**n) for n in repo.nichos_com_cnaes(session)]


def _salva_nicho(session: SessionDep, dados: NichoDados, antigo: str | None) -> str:
    try:
        return repo.salvar_nicho(session, dados.nome, dados.cnaes, antigo)
    except repo.NichoInvalido as e:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(e))


@router.post(
    "/nichos",
    status_code=201,
    dependencies=[Depends(get_current_weap_admin)],
)
def criar_nicho(session: SessionDep, dados: NichoDados) -> str:
    """Cria um nicho para a busca (só administrador). Devolve o id do nicho."""
    return _salva_nicho(session, dados, None)


@router.put(
    "/nichos/{nicho}",
    dependencies=[Depends(get_current_weap_admin)],
)
def alterar_nicho(session: SessionDep, nicho: str, dados: NichoDados) -> str:
    """Muda o nome e as atividades de um nicho (só administrador)."""
    return _salva_nicho(session, dados, nicho)


@router.delete(
    "/nichos/{nicho}",
    status_code=204,
    dependencies=[Depends(get_current_weap_admin)],
)
def apagar_nicho(session: SessionDep, nicho: str) -> None:
    """Tira um nicho da lista da busca (só administrador)."""
    if not repo.apagar_nicho(session, nicho):
        raise HTTPException(status_code=404, detail="Nicho não encontrado")


class Descadastrado(BaseModel):
    chave: str
    telefone: str
    motivo: str
    origem: str
    criado_por: str
    criado_em: datetime


class NovoDescadastro(BaseModel):
    telefone: str
    motivo: str = ""


def _sem_descadastro() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail="O banco do disparo ainda não tem a lista de descadastro (falta o SQL do descadastro).",
    )


@router.get(
    "/descadastro",
    response_model=list[Descadastrado],
    dependencies=[Depends(get_current_weap_admin)],
)
def lista_de_descadastro(busca: str = "") -> Any:
    """Telefones que pediram para não receber mensagem (só administrador da WEAP)."""
    try:
        return [Descadastrado(**r) for r in repo.descadastrados(busca)]
    except repo.SemBancoDoAgente:
        return []
    except repo.SemDescadastro:
        raise _sem_descadastro()


@router.post(
    "/descadastro",
    status_code=201,
    dependencies=[Depends(get_current_weap_admin)],
)
def descadastrar(u: CurrentUser, dados: NovoDescadastro) -> None:
    """Põe um telefone na lista (pedido por e-mail, telefone etc.)."""
    fone = _fone(dados.telefone, "Telefone")
    if not fone:
        raise HTTPException(status_code=422, detail="Informe o telefone.")
    try:
        if not repo.descadastrar(fone, dados.motivo.strip()[:200], u.email):
            raise HTTPException(
                status_code=409, detail="Esse telefone já está na lista."
            )
    except repo.SemBancoDoAgente:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )
    except repo.SemDescadastro:
        raise _sem_descadastro()


@router.delete(
    "/descadastro/{chave}",
    status_code=204,
    dependencies=[Depends(get_current_weap_admin)],
)
def tirar_do_descadastro(chave: str) -> None:
    """Tira da lista um telefone incluído por engano (quem pediu na conversa não sai)."""
    try:
        if not repo.tirar_do_descadastro(chave):
            raise HTTPException(
                status_code=422,
                detail="Só dá para tirar da lista um telefone incluído à mão.",
            )
    except repo.SemDescadastro:
        raise _sem_descadastro()


@router.get("/{cnpj}", response_model=LeadFicha)
def ficha(session: SessionDep, u: CurrentUser, cnpj: str, oferta: str = "geral") -> Any:
    """Ficha da empresa com sócios e decisor."""
    r = repo.ficha(
        session,
        "".join(ch for ch in cnpj if ch.isalnum()),
        oferta,
        contas.fila(session, u.conta_id),
    )
    if not r:
        raise HTTPException(status_code=404, detail="Empresa não encontrada")
    pago = bool(creditos.liberados(session, u.conta_id, [r["cnpj"]]))
    return LeadFicha(**creditos.esconde_contatos(u.conta_id, r, pago))


def _instancias_da_conta(
    session: SessionDep, u: User, escolhidas: list[str]
) -> list[str]:
    """Números que vão disparar: só da conta e, para gestor com números e vendedor, só os dele.
    Sem escolha: a WEAP manda no automático (por estado); quem tem números atribuídos manda pelos
    dele; o cliente, por todos os números ligados da conta."""
    conta_id = u.conta_id
    m = contas.mapa(session)
    if fora := [i for i in escolhidas if i and contas.do_numero(m, i) != conta_id]:
        raise HTTPException(
            status_code=422, detail=f"Número de outra conta: {', '.join(fora)}"
        )
    p = contas.permitidos(u)
    if p is not None:
        if alheios := [i for i in escolhidas if i and i not in p]:
            raise HTTPException(
                status_code=403,
                detail=f"Número não atribuído a você: {', '.join(alheios)}",
            )
        if not escolhidas:
            escolhidas = contas.filtra(m, p, conta_id)
            if not escolhidas:
                raise HTTPException(
                    status_code=409,
                    detail="Você ainda não tem número de WhatsApp atribuído para o disparo.",
                )
    if conta_id == CONTA_WEAP or escolhidas:
        return escolhidas
    ligados = {n["instancia"] for n in (repo.numeros() or []) if n["ativo"]}
    da_conta = [i for i in contas.numeros(session, conta_id) if i in ligados]
    if not da_conta:
        raise HTTPException(
            status_code=409,
            detail="Esta conta ainda não tem número de WhatsApp ligado para o disparo.",
        )
    return da_conta


@router.post("/disparo", response_model=FilaResultado)
def mandar_para_disparo(
    session: SessionDep, u: CurrentUser, pedido: PlanilhaPedido
) -> Any:
    """Coloca os leads (marcados ou do filtro, até 3.000) na fila do disparo do n8n.
    Só com números da conta; o cliente sem escolha manda para todos os números ligados dele."""
    _exige_marcados(u, pedido)
    if pedido.campanha_id is not None:
        from app.api.routes import campanhas as rotas_campanhas

        c = rotas_campanhas._da_conta(u, pedido.campanha_id)
        linhas = _linhas_do_pedido(session, u, pedido)
        return FilaResultado(
            **rotas_campanhas.por_na_fila(session, u, c, linhas, _registro(pedido))
        )
    planos.exige(session.get(Conta, u.conta_id), planos.DISPARO)
    instancias = _instancias_da_conta(session, u, pedido.instancias)
    linhas = _linhas_do_pedido(session, u, pedido)
    candidatos = [r["cnpj"] for r in linhas if r["whatsapp"] and not r["no_disparo"]]
    creditos.confere(
        session, u.conta_id, len(creditos.a_pagar(session, u.conta_id, candidatos))
    )
    try:
        res = repo.mandar_para_fila(linhas, u.email, instancias)
        cnpjs = res.pop("cnpjs")
        creditos.cobra(session, u, "disparo", cnpjs, _registro(pedido))
        return FilaResultado(**res)
    except repo.SemBancoDoAgente:
        raise HTTPException(
            status_code=503, detail="O CRM ainda não está ligado ao banco do disparo."
        )
    except repo.SemEscolhaDeNumeros:
        raise HTTPException(
            status_code=409,
            detail="O banco do disparo ainda não aceita escolher os números. Mande no automático.",
        )
    except repo.NumeroDesconhecido as e:
        raise HTTPException(status_code=422, detail=f"Número desconhecido: {e}")


COLUNAS_PLANILHA = [
    "nome_empresa",
    "telefone",
    "endereco",
    "website",
    "rating",
    "reviews",
    "especialidades",
    "mensagem",
    "disparo",
    "decisor",
    "email",
    "cnpj",
    "nota",
]


# a planilha completa leva também quem não tem celular: estas colunas vão no fim,
# para não mexer na ordem das colunas que o disparo lê
COLUNAS_COMPLETA = ["telefone1", "telefone2", "razao_social", "cidade", "uf", "porte"]


def _linha_planilha(r: dict[str, Any], completa: bool = False) -> list[Any]:
    linha = [
        r["nome"],
        f"55{r['whatsapp']}@s.whatsapp.net" if r["whatsapp"] else "",
        r["endereco"],
        "",
        "",
        "",
        r["atividade"],
        "",
        "",
        r["decisor"],
        r["email"],
        r["cnpj"],
        r["nota"],
    ]
    if completa:
        linha += [r[c] for c in COLUNAS_COMPLETA]
    return linha


def _ler_arquivo(arq: Any) -> Iterator[str]:
    try:
        arq.seek(0)
        while bloco := arq.read(1024 * 1024):
            yield bloco
    finally:
        arq.close()


@router.post("/planilha")
def planilha(
    session: SessionDep, u: CurrentUser, pedido: PlanilhaPedido
) -> StreamingResponse:
    """CSV no mesmo formato da planilha do disparo. Cada lead da planilha gasta 1
    crédito da conta. Normal: até 3.000, só quem tem celular. Usuário com exporta_tudo
    (liberado pelo administrador da WEAP): a busca inteira, sem limite, e também quem
    não tem celular (a não ser que a busca peça "Tem celular"), com colunas a mais.
    O CSV vai sendo escrito num arquivo temporário (a memória não cresce com a busca);
    os créditos só são conferidos e gastos depois de saber quantos leads saíram."""
    _exige_marcados(u, pedido)
    f = _filtros_do_pedido(session, u, pedido)
    completa = u.exporta_tudo
    pular = pedido.pular_disparo or u.conta_id != CONTA_WEAP
    # arquivo de verdade em modo texto: o SpooledTemporaryFile do Python 3.10
    # (o da imagem) não aceita ser embrulhado num TextIOWrapper
    arq = tempfile.TemporaryFile(mode="w+", encoding="utf-8", newline="")
    try:
        arq.write("\ufeff")  # acentos certos no Excel e no Google Planilhas
        w = csv.writer(arq)
        w.writerow(COLUNAS_PLANILHA + (COLUNAS_COMPLETA if completa else []))
        cnpjs: list[str] = []
        lotes = repo.planilha_em_lotes(
            session,
            f,
            pedido.cnpjs or None,
            limite=None if completa else repo.LIMITE_PLANILHA,
            so_celular=not completa,
        )
        for lote in lotes:
            for r in lote:
                # cliente nunca leva quem já está no disparo ou pediu para não receber mensagem
                if (not completa and not r["whatsapp"]) or (pular and r["no_disparo"]):
                    continue
                w.writerow(_linha_planilha(r, completa))
                cnpjs.append(r["cnpj"])
        arq.flush()
        creditos.cobra(session, u, "planilha", cnpjs, _registro(pedido))
    except BaseException:
        arq.close()
        raise

    nome = f"leads-{pedido.filtros.get('nicho') or 'busca'}-{datetime.now():%Y-%m-%d-%H%M}.csv"
    return StreamingResponse(
        _ler_arquivo(arq),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )
