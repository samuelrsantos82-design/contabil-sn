from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def agora():
    return datetime.now(timezone.utc)


def utc(dt: datetime | None) -> datetime | None:
    """O SQLite devolve datas sem fuso; tratamos todas como UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class Usuario(Base):
    __tablename__ = "usuarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    senha_hash: Mapped[str] = mapped_column(String(100))
    admin: Mapped[bool] = mapped_column(Boolean, default=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Certificado(Base):
    """Certificado digital A1 (.pfx). O arquivo e a senha ficam criptografados."""
    __tablename__ = "certificados"
    id: Mapped[int] = mapped_column(primary_key=True)
    descricao: Mapped[str] = mapped_column(String(160))
    titular: Mapped[str] = mapped_column(String(200))
    documento: Mapped[str] = mapped_column(String(14), index=True)  # CNPJ/CPF do titular
    validade: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    pfx_cripto: Mapped[bytes] = mapped_column(LargeBinary)
    senha_cripto: Mapped[bytes] = mapped_column(LargeBinary)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Contador(Base):
    """Contador responsável (assina declarações)."""
    __tablename__ = "contadores"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str | None] = mapped_column(String(20))
    nome: Mapped[str] = mapped_column(String(160))
    cpf: Mapped[str | None] = mapped_column(String(11))
    crc: Mapped[str | None] = mapped_column(String(30))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Empresa(Base):
    __tablename__ = "empresas"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str | None] = mapped_column(String(20), index=True)
    cnpj: Mapped[str] = mapped_column(String(14), unique=True, index=True)
    razao_social: Mapped[str] = mapped_column(String(200))
    nome_fantasia: Mapped[str | None] = mapped_column(String(200))
    municipio: Mapped[str | None] = mapped_column(String(120))
    uf: Mapped[str | None] = mapped_column(String(2))
    # Endereço completo (vem da consulta do CNPJ e pode ser editado)
    logradouro: Mapped[str | None] = mapped_column(String(200))
    numero: Mapped[str | None] = mapped_column(String(20))
    complemento: Mapped[str | None] = mapped_column(String(200))
    bairro: Mapped[str | None] = mapped_column(String(120))
    cep: Mapped[str | None] = mapped_column(String(8))
    # Nome do responsável legal (espelha o sócio marcado como responsável no Quadro Societário)
    responsavel_legal: Mapped[str | None] = mapped_column(String(160))
    telefone: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(160))
    natureza_juridica: Mapped[str | None] = mapped_column(String(160))
    # Desde a v0.12.0 o cadastro usa competencia_inicio; a coluna antiga fica só para não perder dados.
    cliente_desde: Mapped[date | None] = mapped_column(Date)
    # Competência início (mês/ano, gravada no dia 1º): a empresa só aparece nas telas
    # com competência a partir deste mês. Vazia = aparece em todas as competências.
    competencia_inicio: Mapped[date | None] = mapped_column(Date)
    capital_social: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    observacao: Mapped[str | None] = mapped_column(Text)
    contador_id: Mapped[int | None] = mapped_column(ForeignKey("contadores.id", ondelete="SET NULL"))
    data_abertura: Mapped[date | None] = mapped_column(Date)
    # Anexo padrão para as receitas de serviço (I a V)
    anexo_padrao: Mapped[str] = mapped_column(String(3), default="III")
    # Sujeita ao Fator R (atividades do Anexo V que podem ir ao III)
    fator_r: Mapped[bool] = mapped_column(Boolean, default=False)
    # True quando o usuário escolheu o anexo à mão; senão segue a classificação do CNAE principal
    anexo_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    dados_cnpj_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    certificado_id: Mapped[int | None] = mapped_column(ForeignKey("certificados.id", ondelete="SET NULL"))
    ultimo_nsu: Mapped[int] = mapped_column(Integer, default=0)
    ultima_importacao: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Última tentativa de busca no Portal Nacional: executando | ok | erro
    importacao_status: Mapped[str | None] = mapped_column(String(12))
    importacao_erro: Mapped[str | None] = mapped_column(Text)
    importacao_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    certificado: Mapped[Certificado | None] = relationship()
    contador: Mapped[Contador | None] = relationship()
    cnaes: Mapped[list["EmpresaCnae"]] = relationship(
        cascade="all, delete-orphan", order_by="(EmpresaCnae.principal.desc(), EmpresaCnae.codigo)")
    socios: Mapped[list["EmpresaSocio"]] = relationship(
        cascade="all, delete-orphan", order_by="EmpresaSocio.ordem")


class Cnae(Base):
    """Subclasse CNAE 2.3 (IBGE) com a classificação para o Simples Nacional."""
    __tablename__ = "cnaes"
    codigo: Mapped[str] = mapped_column(String(7), primary_key=True)  # 7 dígitos, ex. 6201501
    descricao: Mapped[str] = mapped_column(String(400))
    secao: Mapped[str | None] = mapped_column(String(200))
    # permitido | vedado | ambiguo (abrange atividade permitida e vedada) | None = não classificado
    situacao: Mapped[str | None] = mapped_column(String(10))
    anexo: Mapped[str | None] = mapped_column(String(3))
    fator_r: Mapped[bool] = mapped_column(Boolean, default=False)
    observacao: Mapped[str | None] = mapped_column(Text)
    origem: Mapped[str | None] = mapped_column(String(10))  # analista | manual
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmpresaCnae(Base):
    __tablename__ = "empresa_cnaes"
    __table_args__ = (UniqueConstraint("empresa_id", "codigo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    codigo: Mapped[str] = mapped_column(String(7))
    descricao: Mapped[str | None] = mapped_column(String(400))
    principal: Mapped[bool] = mapped_column(Boolean, default=False)


class EmpresaSocio(Base):
    """Quadro societário: sócios, valor das cotas e quem é o responsável legal."""
    __tablename__ = "empresa_socios"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    ordem: Mapped[int] = mapped_column(Integer, default=0)
    cpf: Mapped[str | None] = mapped_column(String(11))
    nome: Mapped[str] = mapped_column(String(200))
    qualificacao: Mapped[str | None] = mapped_column(String(120))
    responsavel_legal: Mapped[bool] = mapped_column(Boolean, default=False)
    valor_cotas: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    # Endereço e dados pessoais do sócio
    cep: Mapped[str | None] = mapped_column(String(8))
    logradouro: Mapped[str | None] = mapped_column(String(200))
    numero: Mapped[str | None] = mapped_column(String(20))
    complemento: Mapped[str | None] = mapped_column(String(200))
    bairro: Mapped[str | None] = mapped_column(String(120))
    municipio: Mapped[str | None] = mapped_column(String(120))
    uf: Mapped[str | None] = mapped_column(String(2))
    pais: Mapped[str | None] = mapped_column(String(60))
    data_nascimento: Mapped[date | None] = mapped_column(Date)
    estado_civil: Mapped[str | None] = mapped_column(String(20))
    raca_cor: Mapped[str | None] = mapped_column(String(20))
    grau_instrucao: Mapped[str | None] = mapped_column(String(60))


class Configuracao(Base):
    """Configurações gerais (chave/valor). Valores sensíveis ficam criptografados."""
    __tablename__ = "configuracoes"
    chave: Mapped[str] = mapped_column(String(60), primary_key=True)
    valor: Mapped[bytes] = mapped_column(LargeBinary)


class NotaFiscal(Base):
    __tablename__ = "notas_fiscais"
    __table_args__ = (UniqueConstraint("empresa_id", "chave_acesso"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    chave_acesso: Mapped[str] = mapped_column(String(60))
    nsu: Mapped[int | None] = mapped_column(Integer)
    # "emitida" (empresa é prestadora) ou "recebida" (empresa é tomadora)
    tipo: Mapped[str] = mapped_column(String(10), index=True)
    numero: Mapped[str | None] = mapped_column(String(20))
    data_emissao: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    competencia: Mapped[date | None] = mapped_column(Date, index=True)
    prestador_doc: Mapped[str | None] = mapped_column(String(14))
    prestador_nome: Mapped[str | None] = mapped_column(String(200))
    tomador_doc: Mapped[str | None] = mapped_column(String(14))
    tomador_nome: Mapped[str | None] = mapped_column(String(200))
    municipio_incidencia: Mapped[str | None] = mapped_column(String(7))
    codigo_servico: Mapped[str | None] = mapped_column(String(10))
    descricao_servico: Mapped[str | None] = mapped_column(Text)
    valor_servico: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_iss: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    iss_retido: Mapped[bool] = mapped_column(Boolean, default=False)
    valor_liquido: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    cancelada: Mapped[bool] = mapped_column(Boolean, default=False)
    anexo: Mapped[str | None] = mapped_column(String(3))  # sobrescreve o anexo padrão
    xml: Mapped[str] = mapped_column(Text)
    importado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    empresa: Mapped["Empresa"] = relationship()


class Tomador(Base):
    """Tomador de serviços (cliente das empresas). Chave: CNPJ/CPF, sem duplicar.
    Cadastrado à mão ou automaticamente ao importar as notas."""
    __tablename__ = "tomadores"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[int] = mapped_column(Integer, unique=True, index=True)  # automático e sequencial
    documento: Mapped[str] = mapped_column(String(14), unique=True, index=True)  # CNPJ (14) ou CPF (11)
    nome: Mapped[str] = mapped_column(String(200))
    cep: Mapped[str | None] = mapped_column(String(8))
    logradouro: Mapped[str | None] = mapped_column(String(200))
    cod_municipio: Mapped[str | None] = mapped_column(String(7))  # código IBGE
    municipio: Mapped[str | None] = mapped_column(String(120))
    uf: Mapped[str | None] = mapped_column(String(2))
    pais: Mapped[str | None] = mapped_column(String(60))
    origem: Mapped[str | None] = mapped_column(String(10))  # manual | nota | padrao
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ReceitaHistorica(Base):
    """Receita bruta de meses anteriores ao uso do sistema (para o RBT12)."""
    __tablename__ = "receitas_historicas"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)  # sempre dia 1
    receita: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    folha: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    # False = campo não informado (receita: usa as notas; folha: falta informar)
    tem_receita: Mapped[bool] = mapped_column(Boolean, default=True)
    tem_folha: Mapped[bool] = mapped_column(Boolean, default=True)
    folha_origem: Mapped[str | None] = mapped_column(String(20))  # manual | esocial | planilha | serpro
    folha_atualizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Apuracao(Base):
    __tablename__ = "apuracoes"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)
    receita_mes: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    rbt12: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    valor_das: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    detalhes_json: Mapped[str] = mapped_column(Text)
    # rascunho | calculada_serpro | transmitida
    situacao: Mapped[str] = mapped_column(String(20), default="rascunho")
    resposta_serpro: Mapped[str | None] = mapped_column(Text)
    numero_declaracao: Mapped[str | None] = mapped_column(String(40))
    das_gerado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Último erro do SERPRO nesta competência: etapa (serpro | transmitir | das) e mensagem
    erro_etapa: Mapped[str | None] = mapped_column(String(12))
    erro_msg: Mapped[str | None] = mapped_column(Text)
    # Fechada: valores e notas congelados (não recalcula até reabrir)
    fechada: Mapped[bool] = mapped_column(Boolean, default=False)
    fechada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # O usuário deu ciência da quebra de sequência de notas desta competência
    ciencia_quebra: Mapped[bool] = mapped_column(Boolean, default=False)
    # v0.9.0: o PGDAS-D recusou a declaração original (já existe uma): só vale retificadora
    exige_retificadora: Mapped[bool] = mapped_column(Boolean, default=False)
    # v0.9.0: valor total do DAS segundo o PGDAS-D (Receita Federal), para a auditoria PGDAS x Sistema
    pgdas_valor: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    pgdas_origem: Mapped[str | None] = mapped_column(String(12))  # calculo | transmissao | consulta
    pgdas_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # v0.10.0: quando a declaração foi transmitida pelo sistema (Log do Radar PGDAS)
    transmitida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class RadarPgdas(Base):
    """v0.10.0: situação do PGDAS-D de uma empresa numa competência, segundo a Receita
    (CONSDECLARACAO13) ou a transmissão feita pelo sistema."""
    __tablename__ = "radar_pgdas"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)  # sempre dia 1
    numero_declaracao: Mapped[str | None] = mapped_column(String(40))
    transmitida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    numero_das: Mapped[str | None] = mapped_column(String(40))
    das_pago: Mapped[bool | None] = mapped_column(Boolean)
    consultado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentoPgdas(Base):
    """v0.10.0: PDFs do PGDAS-D guardados (recibo, declaração, extrato e DAS), para não
    consultar o SERPRO de novo a cada download."""
    __tablename__ = "documentos_pgdas"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia", "tipo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)
    tipo: Mapped[str] = mapped_column(String(12))  # recibo | declaracao | extrato | das
    nome_arquivo: Mapped[str | None] = mapped_column(String(200))
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)
    obtido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ConfigIntegra(Base):
    """Credenciais do Integra Contador (uma linha). Segredos criptografados."""
    __tablename__ = "config_integra"
    id: Mapped[int] = mapped_column(primary_key=True)
    cnpj_contratante: Mapped[str] = mapped_column(String(14))
    consumer_key_cripto: Mapped[bytes] = mapped_column(LargeBinary)
    consumer_secret_cripto: Mapped[bytes] = mapped_column(LargeBinary)
    certificado_id: Mapped[int | None] = mapped_column(ForeignKey("certificados.id", ondelete="SET NULL"))
    modo_teste: Mapped[bool] = mapped_column(Boolean, default=True)

    certificado: Mapped[Certificado | None] = relationship()


class ConsumoApi(Base):
    """v0.11.0: cada chamada feita ao Integra Contador (SERPRO), para acompanhar o
    consumo e estimar o valor da fatura (o SERPRO cobra por requisição)."""
    __tablename__ = "consumo_api"
    id: Mapped[int] = mapped_column(primary_key=True)
    data_hora: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id", ondelete="SET NULL"), index=True)
    cnpj_contribuinte: Mapped[str] = mapped_column(String(14))
    sistema: Mapped[str] = mapped_column(String(20))  # PGDASD
    servico: Mapped[str] = mapped_column(String(40))  # TRANSDECLARACAO11, GERARDAS12...
    categoria: Mapped[str] = mapped_column(String(12))  # consulta | emissao | declaracao
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    status_http: Mapped[int | None] = mapped_column(Integer)
    mensagem: Mapped[str | None] = mapped_column(String(300))
    demonstracao: Mapped[bool] = mapped_column(Boolean, default=False)


def na_competencia(comp: date):
    """Filtro das empresas que já eram clientes na competência (Competência início <= comp).
    Empresas sem Competência início aparecem em todas as competências."""
    from sqlalchemy import or_
    ini = date(comp.year, comp.month, 1)
    return or_(Empresa.competencia_inicio.is_(None), Empresa.competencia_inicio <= ini)


def cliente_na_competencia(e: "Empresa", comp: date) -> bool:
    """Mesma regra de na_competencia, para uma empresa já carregada."""
    return e.competencia_inicio is None or e.competencia_inicio <= date(comp.year, comp.month, 1)
