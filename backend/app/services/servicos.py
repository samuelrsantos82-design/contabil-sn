"""v0.18.0: cadastro de serviços (Tributário > Serviço) e a regra do anexo do Simples de cada nota.

Regra (Empresas > Atividades > Tributação Simples Nacional):
- "padrao": anexo padrão automático, como sempre foi (CNAE principal; Fator R da empresa decide III ou V);
- "servico": cada nota segue o anexo do serviço dela (código de tributação nacional, cTribNac).
  Serviço sujeito ao Fator R vai ao III ou ao V pelo Fator R do mês. Nota com serviço sem cadastro
  ou sem anexo usa o anexo padrão da empresa e gera um aviso.
Em qualquer regra, o anexo escolhido à mão numa nota (versões anteriores) continua valendo.
"""
import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Empresa, NotaFiscal, Servico
from . import ctribnac, simples

ANEXOS = ("I", "II", "III", "IV", "V")


def normalizar_codigo(codigo: str | None) -> str | None:
    c = re.sub(r"\D", "", codigo or "")
    return c or None


def formatar_codigo(codigo: str | None) -> str:
    """cTribNac 010701 -> 01.07.01 (item, subitem e desdobro da LC 116)."""
    c = normalizar_codigo(codigo) or ""
    return f"{c[:2]}.{c[2:4]}.{c[4:6]}" if len(c) == 6 else c


def proximo_codigo(db: Session) -> int:
    return (db.scalar(select(func.max(Servico.codigo))) or 0) + 1


def registrar(db: Session, codigo_tributacao: str | None, descricao: str | None) -> Servico | None:
    """Cadastra o serviço se o código ainda não existe. Não mexe no que já está cadastrado."""
    cod = normalizar_codigo(codigo_tributacao)
    if not cod:
        return None
    s = db.scalar(select(Servico).where(Servico.codigo_tributacao == cod))
    if s is None:
        # v0.19.1: a descrição vem da tabela cTribNac oficial; o texto da nota só se o código não estiver nela
        desc = (ctribnac.descricao(db, cod) or " ".join((descricao or "").split()) or f"Serviço {formatar_codigo(cod)}")[:400]
        s = Servico(codigo=proximo_codigo(db), codigo_tributacao=cod, descricao=desc, origem="nota")
        db.add(s)
        db.flush()
    return s


def registrar_da_nota(db: Session, n: NotaFiscal) -> Servico | None:
    """Só notas emitidas: são os serviços que as empresas prestam."""
    if n.tipo != "emitida" or not n.codigo_servico:
        return None
    return registrar(db, n.codigo_servico, n.descricao_servico)


def importar_das_notas(db: Session) -> int:
    """Cadastra os serviços de todas as notas emitidas já importadas. Devolve quantos foram criados."""
    antes = db.scalar(select(func.count(Servico.id))) or 0
    vistos: set[str] = set()
    for cod, desc in db.execute(select(NotaFiscal.codigo_servico, NotaFiscal.descricao_servico)
                                .where(NotaFiscal.tipo == "emitida", NotaFiscal.codigo_servico.is_not(None))
                                .order_by(NotaFiscal.data_emissao.desc())):
        c = normalizar_codigo(cod)
        if c and c not in vistos:
            vistos.add(c)
            registrar(db, c, desc)
    db.flush()
    return (db.scalar(select(func.count(Servico.id))) or 0) - antes


def sincronizar_descricoes(db: Session) -> int:
    """v0.19.1: troca a descrição dos serviços pela descrição oficial da tabela cTribNac."""
    oficiais = ctribnac.mapa(db)
    n = 0
    for s in db.scalars(select(Servico)):
        d = (oficiais.get(s.codigo_tributacao) or "")[:400]
        if d and s.descricao != d:
            s.descricao = d
            n += 1
    db.flush()
    return n


def mapa(db: Session) -> dict[str, Servico]:
    return {s.codigo_tributacao: s for s in db.scalars(select(Servico))}


@dataclass
class AnexoNota:
    anexo: str
    origem: str  # nota | servico | servico_sem_anexo | servico_sem_cadastro | padrao
    fator_r: bool  # o anexo saiu do Fator R
    servico: Servico | None = None


class Resolvedor:
    """Decide o anexo de cada nota pela regra da empresa. folha12/rbt12 só importam quando há Fator R."""

    def __init__(self, db: Session, e: Empresa, folha12: Decimal | None = None, rbt12: Decimal | None = None,
                 servicos: dict[str, Servico] | None = None):
        self.e = e
        self.por_servico = (e.tributacao_anexo or "padrao") == "servico"
        self.folha12, self.rbt12 = folha12, rbt12
        self.servicos = servicos if servicos is not None else (mapa(db) if self.por_servico else {})
        self.anexo_fator_r = (simples.anexo_por_fator_r(folha12, rbt12)
                              if folha12 is not None and rbt12 is not None else None)

    @property
    def anexo_base(self) -> str:
        if self.e.fator_r and self.anexo_fator_r:
            return self.anexo_fator_r
        return self.e.anexo_padrao

    def da_nota(self, n: NotaFiscal) -> AnexoNota:
        if n.anexo:
            return AnexoNota(n.anexo, "nota", False)
        base = AnexoNota(self.anexo_base, "padrao", bool(self.e.fator_r))
        if not self.por_servico:
            return base
        s = self.servicos.get(normalizar_codigo(n.codigo_servico) or "")
        if s is None:
            return AnexoNota(base.anexo, "servico_sem_cadastro", base.fator_r)
        if not s.anexo:
            return AnexoNota(base.anexo, "servico_sem_anexo", base.fator_r, s)
        if s.fator_r:
            return AnexoNota(self.anexo_fator_r or "III ou V", "servico", True, s)
        return AnexoNota(s.anexo, "servico", False, s)
