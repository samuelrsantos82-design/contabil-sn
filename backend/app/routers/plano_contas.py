"""v0.21.0: Contábil > Plano de Contas."""
import re
import unicodedata

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ContaContabil, Empresa, PlanoContas
from ..security import usuario_atual
from ..services import plano_contas as svc

router = APIRouter(prefix="/api/planos-contas", tags=["plano de contas"], dependencies=[Depends(usuario_atual)])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class DadosPlano(BaseModel):
    codigo: str
    nome: str
    # Ao criar: copia as contas de outro plano (opcional)
    copiar_de: int | None = None

    @field_validator("codigo")
    @classmethod
    def _cod(cls, v):
        v = " ".join(v.split()).upper()
        if not v:
            raise ValueError("Informe o código do plano de contas")
        if len(v) > 20:
            raise ValueError("Código do plano: até 20 caracteres")
        return v

    @field_validator("nome")
    @classmethod
    def _nome(cls, v):
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Informe o nome do plano de contas")
        return v[:160]


class DadosConta(BaseModel):
    classificacao: str
    codigo: int | None = None
    nome: str
    tipo: str = "A"
    natureza: str = "D"

    @field_validator("classificacao")
    @classmethod
    def _cl(cls, v):
        return svc.normalizar_classificacao(v)

    @field_validator("nome")
    @classmethod
    def _nome(cls, v):
        v = " ".join(v.split())
        if not v:
            raise ValueError("Informe a descrição da conta")
        return v[:200]

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        if v not in ("S", "A"):
            raise ValueError("Tipo deve ser S (sintética) ou A (analítica)")
        return v

    @field_validator("natureza")
    @classmethod
    def _nat(cls, v):
        if v not in ("D", "C"):
            raise ValueError("Natureza deve ser D (devedora) ou C (credora)")
        return v

    @field_validator("codigo")
    @classmethod
    def _codigo(cls, v):
        if v is not None and v <= 0:
            raise ValueError("Código reduzido deve ser maior que zero")
        return v


def _plano(db: Session, pid: int) -> PlanoContas:
    p = db.get(PlanoContas, pid)
    if not p:
        raise HTTPException(404, "Plano de contas não encontrado")
    return p


def _publico_plano(db: Session, p: PlanoContas) -> dict:
    contas = db.scalar(select(func.count(ContaContabil.id)).where(ContaContabil.plano_id == p.id)) or 0
    empresas = db.scalar(select(func.count(Empresa.id)).where(Empresa.plano_contas_id == p.id)) or 0
    lanc = sum(svc.lancamentos_por_conta(db, p.id).values())
    return {"id": p.id, "codigo": p.codigo, "nome": p.nome, "contas": contas, "empresas": empresas, "lancamentos": lanc}


def _publico_conta(c: ContaContabil, lanc: int = 0, filhos: int = 0) -> dict:
    return {"id": c.id, "classificacao": c.classificacao, "codigo": c.codigo, "nome": c.nome, "tipo": c.tipo,
            "natureza": c.natureza, "nivel": svc.nivel(c.classificacao), "lancamentos": lanc, "subcontas": filhos}


@router.get("")
def listar(db: Session = Depends(get_db)):
    return [_publico_plano(db, p) for p in db.scalars(select(PlanoContas).order_by(PlanoContas.codigo))]


@router.post("")
def criar(dados: DadosPlano, db: Session = Depends(get_db)):
    if db.scalar(select(PlanoContas).where(PlanoContas.codigo == dados.codigo)):
        raise HTTPException(400, f"Já existe um plano de contas com o código {dados.codigo}")
    p = PlanoContas(codigo=dados.codigo, nome=dados.nome)
    db.add(p)
    db.flush()
    if dados.copiar_de:
        origem = _plano(db, dados.copiar_de)
        for c in origem.contas:
            db.add(ContaContabil(plano_id=p.id, classificacao=c.classificacao, codigo=c.codigo, nome=c.nome,
                                 tipo=c.tipo, natureza=c.natureza))
    db.commit()
    return _publico_plano(db, p)


@router.put("/{pid}")
def alterar(pid: int, dados: DadosPlano, db: Session = Depends(get_db)):
    p = _plano(db, pid)
    if db.scalar(select(PlanoContas).where(PlanoContas.codigo == dados.codigo, PlanoContas.id != pid)):
        raise HTTPException(400, f"Já existe um plano de contas com o código {dados.codigo}")
    p.codigo, p.nome = dados.codigo, dados.nome
    db.commit()
    return _publico_plano(db, p)


@router.delete("/{pid}")
def remover(pid: int, db: Session = Depends(get_db)):
    p = _plano(db, pid)
    if sum(svc.lancamentos_por_conta(db, pid).values()):
        raise HTTPException(400, "Este plano tem contas com lançamentos e não pode ser excluído")
    n = db.scalar(select(func.count(Empresa.id)).where(Empresa.plano_contas_id == pid)) or 0
    if n:
        raise HTTPException(400, f"Este plano é usado por {n} empresa(s). Troque o plano no cadastro delas antes de excluir.")
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.get("/{pid}/contas")
def contas(pid: int, db: Session = Depends(get_db)):
    p = _plano(db, pid)
    lanc = svc.lancamentos_por_conta(db, pid)
    filhos: dict[str, int] = {}
    for c in p.contas:
        if (pai := svc.pai_de(c.classificacao)):
            filhos[pai] = filhos.get(pai, 0) + 1
    ordem = sorted(p.contas, key=lambda c: [int(x) for x in c.classificacao.split(".")])
    return {"plano": _publico_plano(db, p), "proximo_codigo": svc.proximo_codigo(db, pid),
            "contas": [_publico_conta(c, lanc.get(c.id, 0), filhos.get(c.classificacao, 0)) for c in ordem]}


def _validar_conta(db: Session, pid: int, d: DadosConta, cid: int | None = None):
    outra = db.scalar(select(ContaContabil).where(ContaContabil.plano_id == pid, ContaContabil.classificacao == d.classificacao,
                                                 ContaContabil.id != (cid or 0)))
    if outra:
        raise HTTPException(400, f"Já existe a conta {d.classificacao} ({outra.nome}) neste plano")
    if d.codigo is not None:
        outra = db.scalar(select(ContaContabil).where(ContaContabil.plano_id == pid, ContaContabil.codigo == d.codigo,
                                                     ContaContabil.id != (cid or 0)))
        if outra:
            raise HTTPException(400, f"O código reduzido {d.codigo} já é da conta {outra.classificacao} ({outra.nome})")
    if (pai := svc.pai_de(d.classificacao)):
        conta_pai = db.scalar(select(ContaContabil).where(ContaContabil.plano_id == pid, ContaContabil.classificacao == pai))
        if not conta_pai:
            raise HTTPException(400, f"A conta superior {pai} não existe. Cadastre-a antes.")
        if conta_pai.tipo != "S":
            raise HTTPException(400, f"A conta superior {pai} ({conta_pai.nome}) é analítica. Mude-a para sintética antes.")


def _tem_subcontas(db: Session, pid: int, classificacao: str) -> bool:
    return bool(db.scalar(select(ContaContabil.id).where(ContaContabil.plano_id == pid,
                                                        ContaContabil.classificacao.startswith(classificacao + ".")).limit(1)))


@router.post("/{pid}/contas")
def criar_conta(pid: int, d: DadosConta, db: Session = Depends(get_db)):
    _plano(db, pid)
    _validar_conta(db, pid, d)
    cod = d.codigo
    if d.tipo == "A" and cod is None:
        cod = svc.proximo_codigo(db, pid)
    c = ContaContabil(plano_id=pid, classificacao=d.classificacao, codigo=cod, nome=d.nome, tipo=d.tipo, natureza=d.natureza)
    db.add(c)
    db.commit()
    return _publico_conta(c)


@router.put("/{pid}/contas/{cid}")
def alterar_conta(pid: int, cid: int, d: DadosConta, db: Session = Depends(get_db)):
    c = db.get(ContaContabil, cid)
    if not c or c.plano_id != pid:
        raise HTTPException(404, "Conta não encontrada")
    _validar_conta(db, pid, d, cid)
    tem_lanc = bool(svc.contas_com_lancamento(db, [cid]))
    if d.classificacao != c.classificacao and _tem_subcontas(db, pid, c.classificacao):
        raise HTTPException(400, "Esta conta tem subcontas: não dá para mudar a classificação")
    if d.tipo == "A" and c.tipo == "S" and _tem_subcontas(db, pid, c.classificacao):
        raise HTTPException(400, "Esta conta tem subcontas e precisa continuar sintética")
    if d.tipo == "S" and c.tipo == "A" and tem_lanc:
        raise HTTPException(400, "Esta conta tem lançamentos e precisa continuar analítica")
    cod = d.codigo
    if d.tipo == "A" and cod is None:
        cod = c.codigo or svc.proximo_codigo(db, pid)
    c.classificacao, c.codigo, c.nome, c.tipo, c.natureza = d.classificacao, cod, d.nome, d.tipo, d.natureza
    db.commit()
    return _publico_conta(c)


@router.delete("/{pid}/contas/{cid}")
def remover_conta(pid: int, cid: int, db: Session = Depends(get_db)):
    c = db.get(ContaContabil, cid)
    if not c or c.plano_id != pid:
        raise HTTPException(404, "Conta não encontrada")
    if svc.contas_com_lancamento(db, [cid]):
        raise HTTPException(400, "Esta conta tem lançamentos e não pode ser excluída")
    if _tem_subcontas(db, pid, c.classificacao):
        raise HTTPException(400, "Esta conta tem subcontas. Exclua as subcontas antes.")
    db.delete(c)
    db.commit()
    return {"ok": True}


def _nome_arquivo(p: PlanoContas) -> str:
    base = unicodedata.normalize("NFKD", f"plano_de_contas_{p.codigo}_{p.nome}").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_-]+", "_", base).strip("_")[:80] + ".xlsx"


@router.get("/{pid}/excel")
def exportar(pid: int, db: Session = Depends(get_db)):
    p = _plano(db, pid)
    return Response(svc.exportar(p), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{_nome_arquivo(p)}"'})


async def _ler(arquivo: UploadFile) -> list[dict]:
    conteudo = await arquivo.read()
    if len(conteudo) > 10_000_000:
        raise HTTPException(400, "Arquivo muito grande")
    try:
        return svc.ler_planilha(conteudo)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, "Não consegui ler o arquivo. Envie uma planilha .xlsx.") from e


@router.post("/{pid}/importar")
async def importar(pid: int, arquivo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Importa a planilha no plano: inclui contas novas e atualiza as existentes (pela classificação)."""
    p = _plano(db, pid)
    itens = await _ler(arquivo)
    try:
        r = svc.importar(db, p, itens)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    db.commit()
    return r


@router.post("/importar-novo")
async def importar_novo(codigo: str = Form(...), nome: str = Form(...), arquivo: UploadFile = File(...),
                        db: Session = Depends(get_db)):
    """Cria um plano novo (código e nome) com as contas da planilha."""
    dados = DadosPlano(codigo=codigo, nome=nome)
    if db.scalar(select(PlanoContas).where(PlanoContas.codigo == dados.codigo)):
        raise HTTPException(400, f"Já existe um plano de contas com o código {dados.codigo}")
    itens = await _ler(arquivo)
    p = PlanoContas(codigo=dados.codigo, nome=dados.nome)
    db.add(p)
    db.flush()
    try:
        r = svc.importar(db, p, itens)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    db.commit()
    return r | {"plano": _publico_plano(db, p)}
