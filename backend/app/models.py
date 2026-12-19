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


class PlanoContas(Base):
    """v0.21.0: plano de contas (Contábil > Plano de Contas), com código e nome; cada empresa usa um."""
    __tablename__ = "planos_contas"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(20), unique=True)
    nome: Mapped[str] = mapped_column(String(160))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    contas: Mapped[list["ContaContabil"]] = relationship(
        cascade="all, delete-orphan", back_populates="plano", order_by="ContaContabil.classificacao")


class ContaContabil(Base):
    """v0.21.0: conta do plano. A classificação (1.1.01.001) define a hierarquia;
    sintética agrupa contas, analítica recebe lançamentos."""
    __tablename__ = "contas_contabeis"
    __table_args__ = (UniqueConstraint("plano_id", "classificacao"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plano_id: Mapped[int] = mapped_column(ForeignKey("planos_contas.id", ondelete="CASCADE"), index=True)
    classificacao: Mapped[str] = mapped_column(String(40))
    codigo: Mapped[int | None] = mapped_column(Integer)  # código reduzido (só analíticas)
    nome: Mapped[str] = mapped_column(String(200))
    tipo: Mapped[str] = mapped_column(String(1), default="A")  # S sintética | A analítica
    natureza: Mapped[str] = mapped_column(String(1), default="D")  # D devedora | C credora
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)

    plano: Mapped[PlanoContas] = relationship(back_populates="contas")


class LancamentoContabil(Base):
    """v0.21.0: lançamento contábil (partida dobrada). Por enquanto só garante que
    uma conta com lançamento não seja excluída; a tela de lançamentos vem depois."""
    __tablename__ = "lancamentos_contabeis"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    data: Mapped[date] = mapped_column(Date)
    conta_debito_id: Mapped[int] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="RESTRICT"), index=True)
    conta_credito_id: Mapped[int] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="RESTRICT"), index=True)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    historico: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # v0.22.0: de onde veio o lançamento. Os automáticos (Contabilizar competência) são
    # apagados e refeitos; os de Lançamento Despesa (origem despesa) só mudam pela tela.
    competencia: Mapped[date | None] = mapped_column(Date, index=True)  # dia 1
    origem: Mapped[str | None] = mapped_column(String(20))
    origem_id: Mapped[int | None] = mapped_column(Integer)
    automatico: Mapped[bool] = mapped_column(Boolean, default=False)


class RegraContabil(Base):
    """v0.22.0: Configuração Contábil: contas de débito e crédito de um evento num plano de contas.
    empresa_id vazio = regra do plano; preenchido = exceção daquela empresa."""
    __tablename__ = "regras_contabeis"
    __table_args__ = (UniqueConstraint("plano_id", "empresa_id", "evento"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plano_id: Mapped[int] = mapped_column(ForeignKey("planos_contas.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    evento: Mapped[str] = mapped_column(String(30))
    conta_debito_id: Mapped[int | None] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="SET NULL"))
    conta_credito_id: Mapped[int | None] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="SET NULL"))
    historico: Mapped[str | None] = mapped_column(String(200))


class RegraDespesa(Base):
    """v0.22.0: conta de despesa da nota tomada por fornecedor (CNPJ/CPF) ou por código de serviço."""
    __tablename__ = "regras_despesa"
    id: Mapped[int] = mapped_column(primary_key=True)
    plano_id: Mapped[int] = mapped_column(ForeignKey("planos_contas.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    documento: Mapped[str | None] = mapped_column(String(14))  # CNPJ/CPF do prestador
    codigo_servico: Mapped[str | None] = mapped_column(String(10))  # cTribNac
    conta_id: Mapped[int] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="CASCADE"))


class RegraReceitaFederal(Base):
    """v0.22.0: código de receita de um DARF (desmembramento) e a conta de passivo que o pagamento baixa."""
    __tablename__ = "regras_receita_federal"
    __table_args__ = (UniqueConstraint("plano_id", "codigo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plano_id: Mapped[int] = mapped_column(ForeignKey("planos_contas.id", ondelete="CASCADE"), index=True)
    codigo: Mapped[str] = mapped_column(String(4))
    descricao: Mapped[str | None] = mapped_column(String(160))
    conta_id: Mapped[int] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="CASCADE"))


class FechamentoContabil(Base):
    """v0.22.0: competência contábil fechada: lançamentos travados."""
    __tablename__ = "fechamentos_contabeis"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)
    fechado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    fechado_por: Mapped[str | None] = mapped_column(String(160))


class Despesa(Base):
    """v0.22.0: Contábil > Lançamento Despesa. tipo despesa: debita conta_id e credita o banco (paga)
    ou Contas a Pagar (a pagar, baixada depois). tipo livre: débito e crédito escolhidos."""
    __tablename__ = "despesas"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(10), default="despesa")  # despesa | livre
    data: Mapped[date] = mapped_column(Date, index=True)
    modelo: Mapped[str | None] = mapped_column(String(60))
    historico: Mapped[str] = mapped_column(String(300))
    conta_id: Mapped[int] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="RESTRICT"))
    conta_credito_id: Mapped[int | None] = mapped_column(ForeignKey("contas_contabeis.id", ondelete="RESTRICT"))
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    data_pagamento: Mapped[date | None] = mapped_column(Date)
    recorrente: Mapped[bool] = mapped_column(Boolean, default=False)
    anexo_nome: Mapped[str | None] = mapped_column(String(200))
    anexo: Mapped[bytes | None] = mapped_column(LargeBinary)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class PagamentoEcac(Base):
    """v0.22.0: Pagamentos e-CAC: documento de arrecadação pago (DAS, DARF), pelo Integra Contador
    (PAGTOWEB / PAGAMENTOS71)."""
    __tablename__ = "pagamentos_ecac"
    __table_args__ = (UniqueConstraint("empresa_id", "numero_documento"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    numero_documento: Mapped[str] = mapped_column(String(20))
    tipo: Mapped[str | None] = mapped_column(String(20))  # DAS, DARF...
    tipo_descricao: Mapped[str | None] = mapped_column(String(120))
    periodo_apuracao: Mapped[date | None] = mapped_column(Date)
    data_arrecadacao: Mapped[date | None] = mapped_column(Date, index=True)
    data_vencimento: Mapped[date | None] = mapped_column(Date)
    codigo_receita: Mapped[str | None] = mapped_column(String(10))
    descricao_receita: Mapped[str | None] = mapped_column(String(200))
    referencia: Mapped[str | None] = mapped_column(String(40))
    valor_total: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_principal: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_multa: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_juros: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_saldo: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    resposta_json: Mapped[str | None] = mapped_column(Text)
    comprovante: Mapped[bytes | None] = mapped_column(LargeBinary)
    consultado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    partes: Mapped[list["PagamentoEcacParte"]] = relationship(
        cascade="all, delete-orphan", order_by="PagamentoEcacParte.sequencial")


class PagamentoEcacParte(Base):
    """v0.22.0: desmembramento de um pagamento (um código de receita)."""
    __tablename__ = "pagamentos_ecac_partes"
    id: Mapped[int] = mapped_column(primary_key=True)
    pagamento_id: Mapped[int] = mapped_column(ForeignKey("pagamentos_ecac.id", ondelete="CASCADE"), index=True)
    sequencial: Mapped[int] = mapped_column(Integer, default=0)
    codigo_receita: Mapped[str | None] = mapped_column(String(10))
    descricao_receita: Mapped[str | None] = mapped_column(String(200))
    periodo_apuracao: Mapped[date | None] = mapped_column(Date)
    valor_total: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_principal: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_multa: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    valor_juros: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)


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
    # v0.21.0: plano de contas usado pela empresa (Contábil > Plano de Contas)
    plano_contas_id: Mapped[int | None] = mapped_column(ForeignKey("planos_contas.id", ondelete="SET NULL"))
    data_abertura: Mapped[date | None] = mapped_column(Date)
    # v0.13.0: dados do empregador no e-Social (S-1000 e S-1005)
    esocial_ini_valid: Mapped[date | None] = mapped_column(Date)  # início da validade (mês/ano)
    esocial_class_trib: Mapped[str | None] = mapped_column(String(2))  # Tabela 08
    esocial_ind_des_folha: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 0 não aplicável, 1 desoneração, 2 CPRB
    esocial_ind_opt_reg_eletron: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # registro eletrônico de empregados
    esocial_ind_porte: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")  # ME ou EPP
    esocial_ind_coop: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    esocial_ind_constr: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cnae_preponderante: Mapped[str | None] = mapped_column(String(7))
    aliq_rat: Mapped[int | None] = mapped_column(Integer)  # 1, 2 ou 3 (%)
    fap: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    # Anexo padrão para as receitas de serviço (I a V)
    anexo_padrao: Mapped[str] = mapped_column(String(3), default="III")
    # Sujeita ao Fator R (atividades do Anexo V que podem ir ao III)
    fator_r: Mapped[bool] = mapped_column(Boolean, default=False)
    # True quando o usuário escolheu o anexo à mão; senão segue a classificação do CNAE principal
    anexo_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    # v0.18.0: "padrao" = anexo padrão automático (CNAE principal / Fator R da empresa);
    # "servico" = cada nota segue o anexo do serviço (Tributário > Serviço)
    tributacao_anexo: Mapped[str] = mapped_column(String(10), default="padrao", server_default="padrao")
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
    plano_contas: Mapped["PlanoContas | None"] = relationship()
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
    # v0.13.0: pró-labore e dados do e-Social (S-2300 - TSVE início)
    tem_pro_labore: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    valor_pro_labore: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    sexo: Mapped[str | None] = mapped_column(String(1))  # M | F
    nome_social: Mapped[str | None] = mapped_column(String(70))
    pais_nascimento: Mapped[str | None] = mapped_column(String(3))  # código Tabela 06 (105 = Brasil)
    pais_nacionalidade: Mapped[str | None] = mapped_column(String(3))
    cod_municipio: Mapped[str | None] = mapped_column(String(7))  # IBGE
    telefone: Mapped[str | None] = mapped_column(String(13))
    email: Mapped[str | None] = mapped_column(String(60))
    deficiencias: Mapped[str | None] = mapped_column(String(80))  # fisica,visual,auditiva,mental,intelectual,reabilitado
    esocial_categoria: Mapped[str | None] = mapped_column(String(3))  # Tabela 01 (723 = sócio)
    esocial_matricula: Mapped[str | None] = mapped_column(String(30))
    esocial_inicio: Mapped[date | None] = mapped_column(Date)  # dtInicio do TSVE (início do pró-labore)
    cbo: Mapped[str | None] = mapped_column(String(6))
    cargo: Mapped[str | None] = mapped_column(String(100))
    dependentes_irrf: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # v0.17.2: regra da data de pagamento (services.datas_pagamento): ultimo_dia | quinto_dia_util
    pagamento_pro_labore: Mapped[str | None] = mapped_column(String(20), default="ultimo_dia")
    pagamento_lucros: Mapped[str | None] = mapped_column(String(20), default="ultimo_dia")


class EsocialRubrica(Base):
    """v0.13.0: Tabela de Rubricas (S-1010) do escritório, enviada a cada empresa."""
    __tablename__ = "esocial_rubricas"
    __table_args__ = (UniqueConstraint("tabela", "codigo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30))  # codRubr
    tabela: Mapped[str] = mapped_column(String(8), default="CONTSN")  # ideTabRubr
    descricao: Mapped[str] = mapped_column(String(100))
    natureza: Mapped[str] = mapped_column(String(4))  # natRubr (Tabela 03)
    tipo: Mapped[int] = mapped_column(Integer, default=1)  # 1 provento, 2 desconto, 3 informativa, 4 informativa dedutora
    inc_cp: Mapped[str] = mapped_column(String(2), default="00")
    inc_irrf: Mapped[str] = mapped_column(String(4), default="9")
    inc_fgts: Mapped[str] = mapped_column(String(2), default="00")
    # Papel no cálculo do pró-labore: pro_labore | inss | irrf | None (outras)
    papel: Mapped[str | None] = mapped_column(String(12))
    inicio_validade: Mapped[date] = mapped_column(Date)
    observacao: Mapped[str | None] = mapped_column(String(255))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class EsocialLotacao(Base):
    """v0.13.0: Lotação tributária (S-1020) de cada empresa: FPAS e terceiros."""
    __tablename__ = "esocial_lotacoes"
    __table_args__ = (UniqueConstraint("empresa_id", "codigo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    codigo: Mapped[str] = mapped_column(String(30))  # codLotacao
    descricao: Mapped[str | None] = mapped_column(String(100))
    tipo: Mapped[str] = mapped_column(String(2), default="01")  # tpLotacao (Tabela 10)
    fpas: Mapped[str] = mapped_column(String(3), default="515")
    cod_terceiros: Mapped[str] = mapped_column(String(4), default="0115")
    inicio_validade: Mapped[date] = mapped_column(Date)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    empresa: Mapped["Empresa"] = relationship()


class ProLabore(Base):
    """v0.13.0: pró-labore gerado de um sócio numa competência (base do S-1200/S-1210)."""
    __tablename__ = "pro_labores"
    __table_args__ = (UniqueConstraint("empresa_id", "cpf", "competencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    socio_id: Mapped[int | None] = mapped_column(ForeignKey("empresa_socios.id", ondelete="SET NULL"), index=True)
    cpf: Mapped[str] = mapped_column(String(11))
    nome: Mapped[str] = mapped_column(String(200))
    competencia: Mapped[date] = mapped_column(Date, index=True)  # dia 1
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    inss: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    irrf: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    liquido: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    data_pagamento: Mapped[date | None] = mapped_column(Date)
    gerado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AlteracaoProLabore(Base):
    """v0.17.3: alteração do valor do pró-labore de um sócio a partir de uma data (S-2306 no e-Social)."""
    __tablename__ = "alteracoes_pro_labore"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    socio_id: Mapped[int] = mapped_column(ForeignKey("empresa_socios.id", ondelete="CASCADE"), index=True)
    data: Mapped[date] = mapped_column(Date)  # dtAlteracao
    valor_anterior: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    valor_novo: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class EsocialEvento(Base):
    """v0.13.0: XML de evento do e-Social gerado pelo sistema (ou importado do e-Social)."""
    __tablename__ = "esocial_eventos"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(6))  # S-1000, S-1005...
    referencia: Mapped[str] = mapped_column(String(60))  # chave do cadastro (código, CPF, competência...)
    descricao: Mapped[str | None] = mapped_column(String(200))
    competencia: Mapped[date | None] = mapped_column(Date)
    id_evento: Mapped[str] = mapped_column(String(36))
    xml: Mapped[str] = mapped_column(Text)
    assinado: Mapped[bool] = mapped_column(Boolean, default=False)
    # gerado | importado (veio do e-Social) | enviado | aceito | rejeitado
    situacao: Mapped[str] = mapped_column(String(12), default="gerado")
    recibo: Mapped[str | None] = mapped_column(String(40))
    gerado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    # v0.15.0: envio pelo webservice (lote, retorno do processamento e ocorrências em JSON)
    lote_id: Mapped[int | None] = mapped_column(ForeignKey("esocial_lotes.id", ondelete="SET NULL"), index=True)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cd_resposta: Mapped[str | None] = mapped_column(String(6))
    desc_resposta: Mapped[str | None] = mapped_column(Text)
    ocorrencias: Mapped[str | None] = mapped_column(Text)
    # v0.16.0: S-1299 enviado com transDCTFWeb = S (pede a transmissão imediata da DCTFWeb)
    trans_dctfweb: Mapped[bool | None] = mapped_column(Boolean)


class EsocialLote(Base):
    """v0.15.0: lote de eventos enviado ao e-Social pelo webservice (EnviarLoteEventos).
    fase: 1 (S-1000 e tabelas), 2 (S-2300) ou 3 (periódicos); grupo do lote: 1 tabelas,
    2 não periódicos, 3 periódicos. situacao: enviado (aguardando processamento) | processado | erro."""
    __tablename__ = "esocial_lotes"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    fase: Mapped[int] = mapped_column(Integer)
    grupo: Mapped[int] = mapped_column(Integer)
    competencia: Mapped[date | None] = mapped_column(Date)
    ambiente: Mapped[int] = mapped_column(Integer, default=1)
    protocolo: Mapped[str | None] = mapped_column(String(40))
    situacao: Mapped[str] = mapped_column(String(12), default="enviado")
    cd_resposta: Mapped[str | None] = mapped_column(String(6))
    desc_resposta: Mapped[str | None] = mapped_column(Text)
    ocorrencias: Mapped[str | None] = mapped_column(Text)
    eventos: Mapped[int] = mapped_column(Integer, default=0)
    enviado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    consultado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # v0.15.1: a última consulta do retorno falhou (o lote continua aguardando)
    erro_consulta: Mapped[str | None] = mapped_column(Text)


class DocumentoDctfweb(Base):
    """v0.17.0: PDFs da DCTFWeb guardados (recibo da transmissão e DARF), pelo Integra Contador."""
    __tablename__ = "documentos_dctfweb"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia", "tipo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)
    tipo: Mapped[str] = mapped_column(String(10))  # recibo | darf
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)
    obtido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class TabelaInss(Base):
    """v0.16.0: Tabelas de Cálculo > INSS, por vigência (mês/ano de início).
    faixas_json: [{"ate": "1621.00", "aliquota": "7.5"}, ...] (empregado, progressiva por faixa).
    O pró-labore usa a alíquota do contribuinte individual (11%) até o teto."""
    __tablename__ = "tabelas_inss"
    id: Mapped[int] = mapped_column(primary_key=True)
    vigencia: Mapped[date] = mapped_column(Date, unique=True)  # dia 1
    salario_minimo: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    teto: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    aliquota_ci: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal("11"))  # % contribuinte individual
    faixas_json: Mapped[str] = mapped_column(Text)
    observacao: Mapped[str | None] = mapped_column(String(255))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class TabelaIrrf(Base):
    """v0.16.0: Tabelas de Cálculo > Imposto de Renda Pessoa Física (tabela progressiva mensal).
    faixas_json: [{"ate": "2428.80" | null, "aliquota": "0", "deduzir": "0"}, ...]; a última sem limite.
    Redução mensal (Lei 15.270/2025): rendimento até isencao_ate zera o imposto; até reducao_ate,
    reduz reducao_a - reducao_b x rendimento."""
    __tablename__ = "tabelas_irrf"
    id: Mapped[int] = mapped_column(primary_key=True)
    vigencia: Mapped[date] = mapped_column(Date, unique=True)
    faixas_json: Mapped[str] = mapped_column(Text)
    deducao_dependente: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    desconto_simplificado: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    isencao_ate: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    reducao_ate: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    reducao_a: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    reducao_b: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    observacao: Mapped[str | None] = mapped_column(String(255))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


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


class Servico(Base):
    """v0.18.0: serviço prestado (código de tributação nacional da NFS-e, cTribNac), com o anexo do
    Simples e se é sujeito ao Fator R. Cadastrado à mão ou automaticamente ao importar as notas."""
    __tablename__ = "servicos"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[int] = mapped_column(Integer, unique=True, index=True)  # automático e sequencial
    codigo_tributacao: Mapped[str] = mapped_column(String(10), unique=True, index=True)  # cTribNac, 6 dígitos
    descricao: Mapped[str] = mapped_column(String(400))
    anexo: Mapped[str | None] = mapped_column(String(3))  # I a V; None = ainda não classificado
    fator_r: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    observacao: Mapped[str | None] = mapped_column(String(400))
    origem: Mapped[str | None] = mapped_column(String(10))  # manual | nota
    # v0.18.2: quem definiu o anexo (manual | analista) e a última sugestão do Analista de IA
    classificado_por: Mapped[str | None] = mapped_column(String(10))
    ia_anexo: Mapped[str | None] = mapped_column(String(3))
    ia_fator_r: Mapped[bool | None] = mapped_column(Boolean)
    ia_justificativa: Mapped[str | None] = mapped_column(String(600))
    ia_confianca: Mapped[str | None] = mapped_column(String(5))
    ia_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class CTribNac(Base):
    """v0.19.1: tabela oficial de códigos de tributação nacional da NFS-e (Anexo B do Sistema Nacional NFS-e).
    Vem embutida no sistema e pode ser atualizada importando a planilha oficial."""
    __tablename__ = "ctribnac"
    codigo: Mapped[str] = mapped_column(String(6), primary_key=True)  # 6 dígitos, ex.: 010701
    item_lc116: Mapped[str | None] = mapped_column(String(10))  # ex.: 01.07
    descricao: Mapped[str] = mapped_column(String(1000))
    incidencia: Mapped[str | None] = mapped_column(String(5))  # regra de incidência do ISSQN (EP, LP, ET...)
    origem: Mapped[str] = mapped_column(String(10), default="embutida")  # embutida | importada
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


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
    # v0.17.4: a folha do Fator R é o pró-labore + a CPP paga no DAS do mês. None = parte não informada
    # (meses antigos só têm a folha total).
    pro_labore: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    cpp: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))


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
    # Último erro nas Etapas da competência: etapa (apurar | fechar | serpro | transmitir | das),
    # mensagem e quando aconteceu (v0.15.0). Fica registrado até a etapa (ou uma seguinte) dar certo.
    erro_etapa: Mapped[str | None] = mapped_column(String(12))
    erro_msg: Mapped[str | None] = mapped_column(Text)
    erro_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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
    # v0.14.0: a última tentativa de gerar o DAS ficou sem resposta (504/timeout). O DAS pode
    # ter sido emitido na Receita; um novo pedido só com confirmação, para não duplicar.
    das_pendente_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # v0.17.5: data da declaração original (MAED) e situação da malha da última declaração
    # (Retida em Malha, Liberada, Intimada, Rejeitada; vazio = fora da malha)
    original_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    malha: Mapped[str | None] = mapped_column(String(30))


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


class Defis(Base):
    """v0.14.0: DEFIS de uma empresa num ano-calendário (rascunho e o que foi transmitido)."""
    __tablename__ = "defis"
    __table_args__ = (UniqueConstraint("empresa_id", "ano"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    ano: Mapped[int] = mapped_column(Integer)
    dados_json: Mapped[str] = mapped_column(Text)  # o objeto "dados" do TRANSDECLARACAO141, como na tela
    situacao: Mapped[str] = mapped_column(String(12), default="rascunho")  # rascunho | transmitida
    id_defis: Mapped[str | None] = mapped_column(String(20))
    tipo: Mapped[str | None] = mapped_column(String(2))  # 1 original, 2 retificadora, 3/4 situação especial
    transmitida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recibo: Mapped[bytes | None] = mapped_column(LargeBinary)
    declaracao: Mapped[bytes | None] = mapped_column(LargeBinary)
    erro_msg: Mapped[str | None] = mapped_column(Text)
    # a última transmissão ficou sem resposta (504): pode ter sido entregue, conferir antes de repetir
    pendente_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consultado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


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


class AgendamentoApuracao(Base):
    """v0.20.0: rotina agendada que apura o Simples sozinha (Tributário > Apuração automática).
    Segue a esteira da Apuração e para a empresa quando o Painel de auditoria não passa."""
    __tablename__ = "agendamentos_apuracao"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    ativo: Mapped[bool] = mapped_column(Boolean, default=False)
    # conferir = vai até Conferir PGDAS (não transmite) | aprovar = transmite depois da aprovação
    # do usuário | automatico = transmite e gera o DAS sozinha
    modo: Mapped[str] = mapped_column(String(12), default="conferir", server_default="conferir")
    # Empresas: todas as ativas na competência ou só as escolhidas (lista de ids em JSON)
    todas_empresas: Mapped[bool] = mapped_column(Boolean, default=True)
    empresas_json: Mapped[str | None] = mapped_column(Text)
    # Competência: None = mês anterior à data da execução
    competencia_fixa: Mapped[date | None] = mapped_column(Date)
    dia: Mapped[int] = mapped_column(Integer, default=5)
    hora: Mapped[str] = mapped_column(String(5), default="07:00")
    # Último dia do mês em que a rotina ainda roda (perdeu o horário, repescagem e novas tentativas)
    dia_limite: Mapped[int] = mapped_column(Integer, default=18)
    executar_ao_abrir: Mapped[bool] = mapped_column(Boolean, default=True)
    buscar_notas: Mapped[bool] = mapped_column(Boolean, default=True)
    # Itens amarelos do Painel de auditoria: {"aliquota": "parar" | "seguir", ...}
    regras_json: Mapped[str | None] = mapped_column(Text)
    # v0.20.2: data (dia agendado do mês) da última execução principal feita pelo agendador.
    # "Executar agora" não conta: o horário agendado roda mesmo que o usuário já tenha executado à mão.
    agendada_em: Mapped[date | None] = mapped_column(Date)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ExecucaoApuracao(Base):
    """v0.20.0: uma execução da rotina numa competência (a repescagem continua a mesma execução)."""
    __tablename__ = "execucoes_apuracao"
    __table_args__ = (UniqueConstraint("agendamento_id", "competencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    agendamento_id: Mapped[int] = mapped_column(ForeignKey("agendamentos_apuracao.id", ondelete="CASCADE"), index=True)
    competencia: Mapped[date] = mapped_column(Date)
    # executando | concluida
    situacao: Mapped[str] = mapped_column(String(12), default="executando")
    iniciada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    terminada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Última vez que a rotina passou pelas empresas (a repescagem roda uma vez por dia)
    rodada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    agendamento: Mapped[AgendamentoApuracao] = relationship()
    empresas: Mapped[list["ExecucaoEmpresa"]] = relationship(cascade="all, delete-orphan", back_populates="execucao")


class ExecucaoEmpresa(Base):
    """v0.20.0: onde cada empresa está na execução e por que parou."""
    __tablename__ = "execucoes_apuracao_empresas"
    __table_args__ = (UniqueConstraint("execucao_id", "empresa_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    execucao_id: Mapped[int] = mapped_column(ForeignKey("execucoes_apuracao.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    # Última etapa alcançada: notas | calcular | auditoria1 | fechar | conferir | auditoria2 | transmitir | das
    etapa: Mapped[str | None] = mapped_column(String(12))
    # pendente | executando | pronta (modo conferir) | aguardando_aprovacao | concluida | sem_das |
    # parada (auditoria/regra: espera o usuário) | erro_tecnico (tenta de novo) | manual (tirada da rotina)
    situacao: Mapped[str] = mapped_column(String(22), default="pendente")
    motivo: Mapped[str | None] = mapped_column(Text)
    # Itens do Painel de auditoria que pararam a empresa (ids), para o usuário liberar
    itens_parada_json: Mapped[str | None] = mapped_column(Text)
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    proxima_tentativa: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Transmissão aprovada pelo usuário (modo aprovar)
    aprovada_por: Mapped[str | None] = mapped_column(String(160))
    aprovada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Itens da auditoria liberados pelo usuário nesta competência: [{"item", "por", "em"}]
    liberados_json: Mapped[str | None] = mapped_column(Text)
    # Registro do robô: [{"em", "etapa", "status", "texto"}]
    log_json: Mapped[str | None] = mapped_column(Text)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)

    execucao: Mapped[ExecucaoApuracao] = relationship(back_populates="empresas")
    empresa: Mapped[Empresa] = relationship()
