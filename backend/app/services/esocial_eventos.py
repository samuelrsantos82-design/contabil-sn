"""Geração dos XML dos eventos do e-Social (leiaute S-1.3) para as empresas do Simples
com sócios que recebem pró-labore.

Eventos:
- S-1000 Informações do empregador          (cadastro da empresa, aba e-Social)
- S-1005 Estabelecimentos                    (cadastro da empresa, aba e-Social)
- S-1010 Tabela de rubricas                  (Trabalhista > Rubricas)
- S-1020 Lotações tributárias                (Trabalhista > Lotação Tributária)
- S-2300 TSVE - início (sócio com pró-labore) (Trabalhista > Cadastro Pró-labore)
- S-1200 Remuneração (pró-labore do mês)     (Trabalhista > Cálculo Folha)
- S-1210 Pagamentos                          (Trabalhista > Cálculo Folha)
- S-1299 Fechamento dos eventos periódicos

Cada função devolve o XML sem assinatura, ou levanta Pendencias com o que falta
preencher. A assinatura (XMLDSig) usa services.esocial.assinar.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from lxml import etree

from .. import __version__
from ..models import Empresa, EmpresaSocio, EsocialLotacao, EsocialRubrica, ProLabore
from .municipios import codigo_por_nome

VERSAO = "v_S_01_03_00"
NS = "http://www.esocial.gov.br/schema/evt/{evt}/" + VERSAO

# Códigos das tabelas do e-Social usados nas telas
CLASS_TRIB = {
    "01": "Simples Nacional com tributação previdenciária substituída",
    "02": "Simples Nacional com tributação previdenciária não substituída",
    "03": "Simples Nacional com tributação previdenciária substituída e não substituída",
    "04": "MEI - Micro Empreendedor Individual",
    "99": "Pessoas jurídicas em geral",
}
CATEGORIAS = {
    "721": "Diretor não empregado, com FGTS",
    "722": "Diretor não empregado, sem FGTS",
    "723": "Empresário, sócio e membro de conselho de administração ou fiscal",
}
RACA_COR = {"Branca": "1", "Preta": "2", "Parda": "3", "Amarela": "4", "Indígena": "5", "Não Informada": "6"}
ESTADO_CIVIL = {"Solteiro(a)": "1", "Casado(a)": "2", "Divorciado(a)": "3"}  # União estável: não informado
GRAU_INSTRUCAO = {
    "Sem escolaridade": "01", "Ensino Fundamental incompleto": "04", "Ensino Fundamental completo": "05",
    "Ensino Médio incompleto": "06", "Ensino Médio completo": "07", "Ensino Técnico": "07",
    "Ensino Superior incompleto": "08", "Ensino Superior completo": "09",
    "Pós-graduação / Especialização": "10", "Mestrado": "11", "Doutorado": "12",
}
DEFICIENCIAS = {"fisica": "defFisica", "visual": "defVisual", "auditiva": "defAuditiva",
                "mental": "defMental", "intelectual": "defIntelectual", "reabilitado": "reabReadap"}
PAIS_BRASIL = "105"


class Pendencias(Exception):
    def __init__(self, itens: list[str]):
        super().__init__("; ".join(itens))
        self.itens = itens


@dataclass
class Evento:
    tipo: str
    referencia: str
    descricao: str
    competencia: date | None
    id_evento: str
    xml: bytes


# ---------- auxiliares ----------
def raiz(cnpj: str) -> str:
    return cnpj[:8]


def gerar_id(cnpj: str, seq: int = 1, quando: datetime | None = None) -> str:
    """ID + tpInsc + nrInsc (14 posições: raiz do CNPJ e zeros) + AAAAMMDDHHMMSS + sequencial (5)."""
    quando = quando or datetime.now()
    return f"ID1{raiz(cnpj)}000000{quando:%Y%m%d%H%M%S}{seq % 100000:05d}"


def _mes(d: date) -> str:
    return f"{d:%Y-%m}"


def _v(x: Decimal) -> str:
    return f"{Decimal(x):.2f}"


class _X:
    """Montador de XML que pula os campos vazios (opcionais)."""

    def __init__(self, evt: str, id_evento: str):
        self.ns = NS.format(evt=evt)
        self.raiz = etree.Element(f"{{{self.ns}}}eSocial", nsmap={None: self.ns})
        self.evt = self.sub(self.raiz, evt)
        self.evt.set("Id", id_evento)

    def sub(self, pai, nome, texto=None, opcional=False):
        if opcional and (texto is None or str(texto).strip() == ""):
            return None
        el = etree.SubElement(pai, f"{{{self.ns}}}{nome}")
        if texto is not None:
            el.text = str(texto)
        return el

    def campos(self, pai, *pares, opcional=True):
        for nome, valor in pares:
            self.sub(pai, nome, valor, opcional=opcional)

    def bytes(self) -> bytes:
        return etree.tostring(self.raiz, encoding="UTF-8", xml_declaration=False)


def _ide_evento(x: _X, amb: int, *, retif=False, folha: str | None = None, ind_apuracao=True):
    ide = x.sub(x.evt, "ideEvento")
    if retif:
        x.sub(ide, "indRetif", 1)
    if folha:
        if ind_apuracao:
            x.sub(ide, "indApuracao", 1)
        x.sub(ide, "perApur", folha)
    x.sub(ide, "tpAmb", amb)
    x.sub(ide, "procEmi", 1)
    x.sub(ide, "verProc", f"ContabilSN {__version__}"[:20])


def _ide_empregador(x: _X, e: Empresa):
    ide = x.sub(x.evt, "ideEmpregador")
    x.sub(ide, "tpInsc", 1)
    x.sub(ide, "nrInsc", raiz(e.cnpj))


def _ini_valid(e: Empresa, pend: list[str]) -> str:
    if not e.esocial_ini_valid:
        pend.append("Empresa: informe o Início da validade no e-Social (aba e-Social)")
        return ""
    return _mes(e.esocial_ini_valid)


def cnae_preponderante(e: Empresa) -> str | None:
    if e.cnae_preponderante:
        return e.cnae_preponderante
    principal = next((c for c in e.cnaes if c.principal), None)
    return principal.codigo if principal else None


# ---------- S-1000 ----------
def s1000(e: Empresa, amb: int, seq: int = 1) -> Evento:
    pend: list[str] = []
    ini = _ini_valid(e, pend)
    if not e.esocial_class_trib:
        pend.append("Empresa: informe a Classificação tributária (aba e-Social)")
    if pend:
        raise Pendencias(pend)
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtInfoEmpregador", ide)
    _ide_evento(x, amb)
    _ide_empregador(x, e)
    inc = x.sub(x.sub(x.evt, "infoEmpregador"), "inclusao")
    x.sub(x.sub(inc, "idePeriodo"), "iniValid", ini)
    cad = x.sub(inc, "infoCadastro")
    x.sub(cad, "classTrib", e.esocial_class_trib)
    # v0.15.2: indCoop e indConstr são "exclusivo e obrigatório para PJ" (leiaute S-1.3); vão sempre,
    # com 0 (não é cooperativa / não é construtora) quando não marcados. O e-Social rejeitava sem eles.
    x.sub(cad, "indCoop", e.esocial_ind_coop or 0)
    x.sub(cad, "indConstr", e.esocial_ind_constr or 0)
    x.sub(cad, "indDesFolha", e.esocial_ind_des_folha or 0)
    if e.esocial_ind_porte:
        x.sub(cad, "indPorte", "S")
    x.sub(cad, "indOptRegEletron", e.esocial_ind_opt_reg_eletron or 0)
    return Evento("S-1000", e.cnpj, "Informações do empregador", None, ide, x.bytes())


# ---------- S-1005 ----------
def s1005(e: Empresa, amb: int, seq: int = 1) -> Evento:
    pend: list[str] = []
    ini = _ini_valid(e, pend)
    cnae = cnae_preponderante(e)
    if not cnae:
        pend.append("Empresa: informe o CNAE preponderante (aba e-Social) ou o CNAE principal (aba Atividades)")
    if pend:
        raise Pendencias(pend)
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtTabEstab", ide)
    _ide_evento(x, amb)
    _ide_empregador(x, e)
    inc = x.sub(x.sub(x.evt, "infoEstab"), "inclusao")
    est = x.sub(inc, "ideEstab")
    x.campos(est, ("tpInsc", 1), ("nrInsc", e.cnpj), ("iniValid", ini))
    dados = x.sub(inc, "dadosEstab")
    x.sub(dados, "cnaePrep", cnae)
    # v0.15.3: o grupo aliqGilrat não vai. aliqRat só pode ser informada quando for DIFERENTE da
    # alíquota da legislação para o CNAE preponderante, com o processo em procAdmJudRat (erro 1504);
    # o FAP só quando diferente do fator oficial. Sem processo, o e-Social usa a alíquota da
    # legislação e o FAP oficial. (Os campos RAT e FAP do cadastro ficam só para consulta.)
    return Evento("S-1005", e.cnpj, f"Estabelecimento {e.cnpj}", None, ide, x.bytes())


# ---------- S-1010 ----------
def s1010(e: Empresa, r: EsocialRubrica, amb: int, seq: int = 1) -> Evento:
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtTabRubrica", ide)
    _ide_evento(x, amb)
    _ide_empregador(x, e)
    inc = x.sub(x.sub(x.evt, "infoRubrica"), "inclusao")
    x.campos(x.sub(inc, "ideRubrica"), ("codRubr", r.codigo), ("ideTabRubr", r.tabela),
             ("iniValid", _mes(r.inicio_validade)), opcional=False)
    d = x.sub(inc, "dadosRubrica")
    x.campos(d, ("dscRubr", r.descricao), ("natRubr", r.natureza), ("tpRubr", r.tipo), ("codIncCP", r.inc_cp),
             ("codIncIRRF", r.inc_irrf), ("codIncFGTS", r.inc_fgts), opcional=False)
    x.sub(d, "observacao", r.observacao, opcional=True)
    return Evento("S-1010", f"{r.tabela}/{r.codigo}", f"Rubrica {r.codigo} - {r.descricao}", None, ide, x.bytes())


# ---------- S-1020 ----------
SIMPLES_SUBSTITUIDA = ("01", "02", "03", "04")


def cod_terceiros(e: Empresa, lot: EsocialLotacao) -> str:
    """v0.15.3: para classificação tributária 01 a 04 (Simples Nacional e MEI) o e-Social exige
    codTercs 0000 (erro 247); nos demais casos, o código da lotação (Tabela 4, FPAS/Terceiros)."""
    if e.esocial_class_trib in SIMPLES_SUBSTITUIDA:
        return "0000"
    return lot.cod_terceiros


def s1020(e: Empresa, lot: EsocialLotacao, amb: int, seq: int = 1) -> Evento:
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtTabLotacao", ide)
    _ide_evento(x, amb)
    _ide_empregador(x, e)
    inc = x.sub(x.sub(x.evt, "infoLotacao"), "inclusao")
    x.campos(x.sub(inc, "ideLotacao"), ("codLotacao", lot.codigo), ("iniValid", _mes(lot.inicio_validade)), opcional=False)
    d = x.sub(inc, "dadosLotacao")
    x.sub(d, "tpLotacao", lot.tipo)
    fp = x.sub(d, "fpasLotacao")
    x.campos(fp, ("fpas", lot.fpas), ("codTercs", cod_terceiros(e, lot)), opcional=False)
    return Evento("S-1020", lot.codigo, f"Lotação {lot.codigo}{' - ' + lot.descricao if lot.descricao else ''}",
                  None, ide, x.bytes())


# ---------- S-2300 ----------
def pendencias_socio(e: Empresa, s: EmpresaSocio) -> list[str]:
    nome = s.nome or "sem nome"
    p = []
    req = [("cpf", "CPF"), ("data_nascimento", "data de nascimento"), ("sexo", "sexo"), ("raca_cor", "raça/cor"),
           ("grau_instrucao", "grau de instrução"), ("cep", "CEP"), ("logradouro", "logradouro"), ("uf", "UF"),
           ("esocial_inicio", "data de início do pró-labore (e-Social)")]
    faltam = [rot for campo, rot in req if not getattr(s, campo)]
    if not (s.cod_municipio or codigo_por_nome(s.municipio, s.uf)):
        faltam.append("município (código IBGE)")
    if s.uf == "EX":
        faltam.append("endereço no Brasil (endereço no exterior ainda não é gerado)")
    if faltam:
        p.append(f"Sócio {nome}: preencha {', '.join(faltam)}")
    return p


def s2300(e: Empresa, s: EmpresaSocio, amb: int, seq: int = 1) -> Evento:
    pend = pendencias_socio(e, s)
    if pend:
        raise Pendencias(pend)
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtTSVInicio", ide)
    _ide_evento(x, amb, retif=True)
    _ide_empregador(x, e)
    t = x.sub(x.evt, "trabalhador")
    x.campos(t, ("cpfTrab", s.cpf), ("nmTrab", s.nome[:70]), ("sexo", s.sexo), ("racaCor", RACA_COR.get(s.raca_cor, "6")),
             opcional=False)
    x.sub(t, "estCiv", ESTADO_CIVIL.get(s.estado_civil or ""), opcional=True)
    x.sub(t, "grauInstr", GRAU_INSTRUCAO.get(s.grau_instrucao, "01"))
    x.sub(t, "nmSoc", s.nome_social, opcional=True)
    nasc = x.sub(t, "nascimento")
    x.campos(nasc, ("dtNascto", s.data_nascimento.isoformat()), ("paisNascto", s.pais_nascimento or PAIS_BRASIL),
             ("paisNac", s.pais_nacionalidade or PAIS_BRASIL), opcional=False)
    br = x.sub(x.sub(t, "endereco"), "brasil")
    x.campos(br, ("dscLograd", s.logradouro[:100]), ("nrLograd", (s.numero or "S/N")[:10]), opcional=False)
    x.campos(br, ("complemento", (s.complemento or "")[:30]), ("bairro", (s.bairro or "")[:90]))
    x.campos(br, ("cep", s.cep), ("codMunic", s.cod_municipio or codigo_por_nome(s.municipio, s.uf)), ("uf", s.uf),
             opcional=False)
    defs = set(filter(None, (s.deficiencias or "").split(",")))
    if defs:
        d = x.sub(t, "infoDeficiencia")
        for chave, tag in DEFICIENCIAS.items():
            x.sub(d, tag, "S" if chave in defs else "N")
    if s.telefone or s.email:
        c = x.sub(t, "contato")
        x.campos(c, ("fonePrinc", s.telefone), ("emailPrinc", s.email))
    info = x.sub(x.evt, "infoTSVInicio")
    cad_ini = "S" if e.esocial_ini_valid and s.esocial_inicio < e.esocial_ini_valid else "N"
    x.sub(info, "cadIni", cad_ini)
    x.sub(info, "matricula", s.esocial_matricula, opcional=True)
    x.campos(info, ("codCateg", s.esocial_categoria or "723"), ("dtInicio", s.esocial_inicio.isoformat()), opcional=False)
    # cargoFuncao é obrigatório para 721/722/723 (nmCargo); localTrabGeral (estabelecimento onde o sócio exerce as
    # atividades) é obrigatório para essas categorias com início a partir de 22/01/2024 (S-1.3) e facultativo antes
    _info_complementares_tsve(x, info, e, s)
    return Evento("S-2300", s.cpf, f"Início TSVE - {s.nome}", None, ide, x.bytes())


def _info_complementares_tsve(x: "_X", pai, e: Empresa, s: EmpresaSocio, valor: Decimal | None = None):
    cat = s.esocial_categoria or "723"
    comp = x.sub(pai, "infoComplementares")
    cf = x.sub(comp, "cargoFuncao")
    x.campos(cf, ("nmCargo", ((s.cargo or "").strip() or ("Sócio administrador" if cat == "723" else "Diretor"))[:100]),
             ("CBOCargo", s.cbo))
    if valor is not None:
        rem = x.sub(comp, "remuneracao")
        x.campos(rem, ("vrSalFx", _v(valor)), ("undSalFixo", 5), opcional=False)  # 5 = por mês
    local = x.sub(comp, "localTrabGeral")
    x.campos(local, ("tpInsc", "1"), ("nrInsc", re.sub(r"\D", "", e.cnpj)), opcional=False)


# ---------- S-2306 ----------
def s2306(e: Empresa, s: EmpresaSocio, data: date, valor: Decimal, amb: int, seq: int = 1) -> Evento:
    """v0.17.3: TSVE - alteração contratual (novo valor do pró-labore a partir de dtAlteracao)."""
    pend = []
    if not s.cpf:
        pend.append(f"Sócio {s.nome}: informe o CPF")
    if pend:
        raise Pendencias(pend)
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtTSVAltContr", ide)
    _ide_evento(x, amb, retif=True)
    _ide_empregador(x, e)
    t = x.sub(x.evt, "ideTrabSemVinculo")
    x.sub(t, "cpfTrab", s.cpf)
    if s.esocial_matricula:
        x.sub(t, "matricula", s.esocial_matricula)
    else:
        x.sub(t, "codCateg", s.esocial_categoria or "723")
    info = x.sub(x.evt, "infoTSVAlteracao")
    x.sub(info, "dtAlteracao", data.isoformat())
    _info_complementares_tsve(x, info, e, s, valor)
    return Evento("S-2306", s.cpf, f"Alteração TSVE - {s.nome}", None, ide, x.bytes())


# ---------- S-1200 ----------
def rubricas_por_papel(rubricas: list[EsocialRubrica]) -> dict[str, EsocialRubrica]:
    return {r.papel: r for r in rubricas if r.papel and r.ativa}


def lotacao_padrao(lotacoes: list[EsocialLotacao]) -> EsocialLotacao | None:
    ativas = sorted((l for l in lotacoes if l.ativa), key=lambda l: l.codigo)
    return ativas[0] if ativas else None


def ide_dm_dev(p: ProLabore) -> str:
    return f"PL{p.competencia:%Y%m}"


def s1200(e: Empresa, p: ProLabore, s: EmpresaSocio | None, rubricas: list[EsocialRubrica],
          lotacoes: list[EsocialLotacao], amb: int, seq: int = 1) -> Evento:
    pend = []
    rub = rubricas_por_papel(rubricas)
    for papel, rot in (("pro_labore", "Pró-labore"), ("inss", "INSS do pró-labore"), ("irrf", "IRRF")):
        if papel not in rub:
            pend.append(f"Rubricas: falta uma rubrica ativa com a função \"{rot}\"")
    lot = lotacao_padrao(lotacoes)
    if not lot:
        pend.append("Lotação tributária: cadastre ao menos uma lotação ativa para a empresa")
    if pend:
        raise Pendencias(pend)
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtRemun", ide)
    _ide_evento(x, amb, retif=True, folha=_mes(p.competencia))
    _ide_empregador(x, e)
    x.sub(x.sub(x.evt, "ideTrabalhador"), "cpfTrab", p.cpf)
    dm = x.sub(x.evt, "dmDev")
    x.campos(dm, ("ideDmDev", ide_dm_dev(p)), ("codCateg", (s.esocial_categoria if s else None) or "723"), opcional=False)
    est = x.sub(x.sub(dm, "infoPerApur"), "ideEstabLot")
    x.campos(est, ("tpInsc", 1), ("nrInsc", e.cnpj), ("codLotacao", lot.codigo), opcional=False)
    rem = x.sub(est, "remunPerApur")
    if s and s.esocial_matricula:
        x.sub(rem, "matricula", s.esocial_matricula)
    if e.esocial_class_trib == "03":
        x.sub(rem, "indSimples", 2 if e.anexo_padrao == "IV" else 1)
    for papel, valor in (("pro_labore", p.valor), ("inss", p.inss), ("irrf", p.irrf)):
        if valor or papel == "pro_labore":
            it = x.sub(rem, "itensRemun")
            r = rub[papel]
            x.campos(it, ("codRubr", r.codigo), ("ideTabRubr", r.tabela), ("vrRubr", _v(valor)), opcional=False)
    return Evento("S-1200", f"{p.cpf}/{_mes(p.competencia)}", f"Remuneração {p.competencia:%m/%Y} - {p.nome}",
                  p.competencia, ide, x.bytes())


# ---------- S-1210 ----------
def s1210(e: Empresa, p: ProLabore, amb: int, seq: int = 1) -> Evento:
    pagto = p.data_pagamento or p.competencia
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtPgtos", ide)
    _ide_evento(x, amb, retif=True, folha=_mes(pagto), ind_apuracao=False)
    _ide_empregador(x, e)
    ben = x.sub(x.evt, "ideBenef")
    x.sub(ben, "cpfBenef", p.cpf)
    pg = x.sub(ben, "infoPgto")
    x.campos(pg, ("dtPgto", pagto.isoformat()), ("tpPgto", 1), ("perRef", _mes(p.competencia)),
             ("ideDmDev", ide_dm_dev(p)), ("vrLiq", _v(p.liquido)), opcional=False)
    return Evento("S-1210", f"{p.cpf}/{_mes(pagto)}", f"Pagamento {pagto:%d/%m/%Y} - {p.nome}",
                  date(pagto.year, pagto.month, 1), ide, x.bytes())


# ---------- S-1299 ----------
INICIO_TRANS_DCTFWEB = date(2021, 10, 1)


def trans_dctfweb_obrigatorio(e: Empresa, comp: date) -> bool:
    """transDCTFWeb é obrigatório a partir de 10/2021 para o MEI (classTrib 04 no S-1000)."""
    return e.esocial_class_trib == "04" and comp >= INICIO_TRANS_DCTFWEB


def s1299(e: Empresa, comp: date, tem_remun: bool, tem_pgtos: bool, amb: int, seq: int = 1,
          trans_dctfweb: bool = False) -> Evento:
    """Fechamento dos eventos periódicos. trans_dctfweb = S pede à Receita a transmissão imediata da
    DCTFWeb assim que o e-Social aceitar o fechamento (sem ele, a DCTFWeb fica "em andamento" e é
    transmitida no sistema DCTFWeb). Não pode ir antes de 10/2021; no MEI vai sempre."""
    ide = gerar_id(e.cnpj, seq)
    x = _X("evtFechaEvPer", ide)
    _ide_evento(x, amb, folha=_mes(comp))
    _ide_empregador(x, e)
    f = x.sub(x.evt, "infoFech")
    x.campos(f, ("evtRemun", "S" if tem_remun else "N"), ("evtPgtos", "S" if tem_pgtos else "N"),
             ("evtComProd", "N"), ("evtContratAvNP", "N"), ("evtInfoComplPer", "N"), opcional=False)
    if comp >= INICIO_TRANS_DCTFWEB and (trans_dctfweb or trans_dctfweb_obrigatorio(e, comp)):
        x.sub(f, "transDCTFWeb", "S")
    return Evento("S-1299", _mes(comp), f"Fechamento {comp:%m/%Y}", comp, ide, x.bytes())
