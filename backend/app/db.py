from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

_engine = None
_Session = None


class Base(DeclarativeBase):
    pass


def get_engine():
    global _engine, _Session
    if _engine is None:
        url = get_settings().db_url
        kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
        _engine = create_engine(url, **kw)
        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _fk(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def init_db():
    from . import models  # noqa: F401

    from sqlalchemy import inspect

    engine = get_engine()
    tinha_socios = inspect(engine).has_table("empresa_socios")
    tinha_tomadores = inspect(engine).has_table("tomadores")
    tinha_servicos = inspect(engine).has_table("servicos")
    tinha_agendamentos = inspect(engine).has_table("agendamentos_apuracao")
    tinha_planos = inspect(engine).has_table("planos_contas")
    tinha_comp_inicio = inspect(engine).has_table("empresas") and any(
        c["name"] == "competencia_inicio" for c in inspect(engine).get_columns("empresas"))
    Base.metadata.create_all(engine)
    _adicionar_colunas_novas(engine)
    if not tinha_comp_inicio:
        _migrar_cliente_desde(engine)
    if not tinha_socios:
        _migrar_responsavel_para_socios(engine)
    _preparar_tomadores(engine, importar_notas=not tinha_tomadores)
    _preparar_esocial(engine)
    if not tinha_servicos:
        _preparar_servicos(engine)
    if not tinha_agendamentos:
        _preparar_apuracao_automatica(engine)
    _carregar_ctribnac(engine)
    if not tinha_planos:
        _preparar_plano_contas(engine)


def _preparar_plano_contas(engine):
    """v0.21.0: cria o Plano de Contas Padrão e o deixa como plano das empresas já cadastradas."""
    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from .models import Empresa
    from .services.plano_contas import garantir_padrao, PADRAO_CODIGO
    from .models import PlanoContas

    with Session(engine) as db:
        garantir_padrao(db)
        plano = db.query(PlanoContas).filter_by(codigo=PADRAO_CODIGO).first()
        if plano:
            db.execute(update(Empresa).where(Empresa.plano_contas_id.is_(None)).values(plano_contas_id=plano.id))
        db.commit()


def _carregar_ctribnac(engine):
    """v0.19.1: carrega a tabela cTribNac embutida e põe a descrição oficial nos serviços."""
    from sqlalchemy.orm import Session

    from .services.ctribnac import carregar_embutida
    from .services.servicos import sincronizar_descricoes

    with Session(engine) as db:
        carregar_embutida(db)
        sincronizar_descricoes(db)
        db.commit()


def _preparar_apuracao_automatica(engine):
    """v0.20.0: deixa a Rotina mensal sugerida pronta (pausada, no modo Só conferir) para o usuário revisar e ativar."""
    from sqlalchemy.orm import Session

    from .models import AgendamentoApuracao

    with Session(engine) as db:
        db.add(AgendamentoApuracao(nome="Rotina mensal", ativo=False, modo="conferir", todas_empresas=True,
                                   dia=5, hora="07:00", dia_limite=18, executar_ao_abrir=True, buscar_notas=True))
        db.commit()


def _preparar_servicos(engine):
    """v0.18.0: na primeira vez, cadastra os serviços das notas que já estavam importadas."""
    from sqlalchemy.orm import Session

    from .services.servicos import importar_das_notas

    with Session(engine) as db:
        importar_das_notas(db)
        db.commit()


def _preparar_esocial(engine):
    """v0.13.0: cria as rubricas padrão do pró-labore (S-1010) na primeira vez."""
    from sqlalchemy.orm import Session

    from .services.tabelas_calculo import garantir_padrao as garantir_tabelas
    from .services.trabalhista import garantir_rubricas_padrao

    with Session(engine) as db:
        garantir_rubricas_padrao(db)
        garantir_tabelas(db)  # v0.16.0: tabelas de INSS e IRRF
        db.commit()


def _preparar_tomadores(engine, importar_notas: bool):
    """v0.8.0: garante o Tomador Padrão (código 1) e, na primeira vez, cadastra
    os tomadores das notas que já estavam importadas."""
    from sqlalchemy.orm import Session

    from .services.tomadores import garantir_padrao, importar_das_notas

    with Session(engine) as db:
        garantir_padrao(db)
        if importar_notas:
            importar_das_notas(db)
        db.commit()


def _adicionar_colunas_novas(engine):
    """Migração simples: cria colunas que surgiram em versões novas, sem apagar dados.
    (create_all só cria tabelas que não existem.)"""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for tabela in Base.metadata.sorted_tables:
            if not insp.has_table(tabela.name):
                continue
            existentes = {c["name"] for c in insp.get_columns(tabela.name)}
            for col in tabela.columns:
                if col.name in existentes:
                    continue
                tipo = col.type.compile(dialect=engine.dialect)
                padrao = ""
                if col.default is not None and getattr(col.default, "is_scalar", False):
                    v = col.default.arg
                    padrao = f" DEFAULT {int(v) if isinstance(v, bool) else repr(v)}"
                conn.execute(text(f'ALTER TABLE {tabela.name} ADD COLUMN {col.name} {tipo}{padrao}'))


def _migrar_cliente_desde(engine):
    """v0.12.0: "Cliente desde" (data) vira "Competência início" (mês/ano).
    Roda uma vez, quando a coluna nova é criada, e guarda o dia 1º do mês."""
    from datetime import date

    from sqlalchemy import text

    with engine.begin() as conn:
        linhas = conn.execute(text(
            "SELECT id, cliente_desde FROM empresas WHERE cliente_desde IS NOT NULL")).all()
        for eid, valor in linhas:
            try:
                d = valor if isinstance(valor, date) else date.fromisoformat(str(valor)[:10])
            except ValueError:
                continue
            conn.execute(text("UPDATE empresas SET competencia_inicio = :c WHERE id = :i"),
                         {"c": date(d.year, d.month, 1).isoformat(), "i": eid})


def _migrar_responsavel_para_socios(engine):
    """v0.7.0: o responsável legal passa a ser um sócio do Quadro Societário.
    Roda uma vez (quando a tabela de sócios é criada) e não apaga nada:
    o nome continua também em empresas.responsavel_legal."""
    from sqlalchemy import text

    with engine.begin() as conn:
        linhas = conn.execute(text(
            "SELECT id, responsavel_legal FROM empresas "
            "WHERE responsavel_legal IS NOT NULL AND TRIM(responsavel_legal) <> ''")).all()
        for eid, nome in linhas:
            conn.execute(text(
                "INSERT INTO empresa_socios (empresa_id, ordem, nome, responsavel_legal, valor_cotas) "
                "VALUES (:e, 0, :n, :r, 0)"), {"e": eid, "n": nome.strip()[:200], "r": True})


def get_db():
    get_engine()
    db = _Session()
    try:
        yield db
    finally:
        db.close()


def reset_engine():
    """Usado nos testes."""
    global _engine, _Session
    _engine = None
    _Session = None
