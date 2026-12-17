"""DEFIS (v0.14.0): Declaração de Informações Socioeconômicas e Fiscais do Simples Nacional.

Transmitida pelo Integra Contador (sistema DEFIS, serviço TRANSDECLARACAO141). Os campos
seguem o objeto "dados" da documentação do SERPRO (Integra-SN > DEFIS > Transmitir
declaração > Entrada), conferida em 17/12/2026:
https://apicenter.estaleiro.serpro.gov.br/documentacao/api-integra-contador/pt/solucoes/integra-sn/defis/servicos/entregar_entrada/

Regras da Receita reproduzidas aqui para avisar antes de transmitir (mensagens DEFIS-MSG_00xx):
- valores com no máximo 2 casas decimais (MSG_0046);
- participação dos sócios + cotas em tesouraria = 100,00% (MSG_0026);
- totalEntradas >= aquisicoesMercadoInterno + importacoes + totalEntradasPorTransferencia
  + totalDevolucoesVendas (MSG_0028);
- inatividade obrigatória só para ano-calendário anterior a 2025 (0/1 = sem receita no PGDAS-D,
  2 = houve receita) (MSG_0025);
- município pelo código TOM da Receita (4 dígitos) e da UF informada (MSG_0032/0033);
- os estabelecimentos devem ser os mesmos das declarações do PGDAS-D (MSG_0023/0024).
Retificar = transmitir de novo o mesmo ano (a última substitui a anterior).
"""
import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Apuracao, Empresa, NotaFiscal, ProLabore, ReceitaHistorica
from . import municipios

UFS = {"AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"}

# Dados de domínio da documentação
TIPOS_EVENTO = {1: "Cisão parcial", 2: "Cisão total", 3: "Extinção", 4: "Fusão", 5: "Incorporação/Incorporada"}
INATIVIDADE = {
    0: "Sem receita no PGDAS-D e NÃO ficou sem atividade (operacional, não operacional, financeira ou patrimonial)",
    1: "Sem receita no PGDAS-D e SIM, ficou o ano todo sem qualquer atividade",
    2: "Houve receita no PGDAS-D (total das atividades maior que zero)",
}
TIPOS_BENEFICIARIO = {1: "Candidato a cargo político eletivo", 2: "Comitê financeiro", 3: "Partido político"}
FORMAS_DOACAO = {1: "Cheque", 2: "Outros títulos de crédito", 3: "Transferência eletrônica", 4: "Depósito em espécie",
                 5: "Dinheiro", 6: "Bens", 7: "Serviços"}
TIPOS_OPERACAO = {1: "Entrada", 2: "Saída"}
ADMINISTRACOES = {1: "Distrital", 2: "Estadual", 3: "Federal", 4: "Municipal"}
TIPOS_DECLARACAO = {"1": "Original", "2": "Retificadora", "3": "Original de situação especial",
                    "4": "Retificadora de situação especial"}

CAMPOS_ESTAB_VALOR = ["estoqueInicial", "estoqueFinal", "saldoCaixaInicial", "saldoCaixaFinal",
                      "aquisicoesMercadoInterno", "importacoes", "totalEntradasPorTransferencia",
                      "totalSaidasPorTransferencia", "totalDevolucoesVendas", "totalEntradas",
                      "totalDevolucoesCompras", "totalDespesas"]
LISTAS_ESTAB_MUNICIPIO = ["issRetidosFonte", "prestacoesServicoComunicacao", "prestacoesServicoTransporte"]
LISTAS_OPCIONAL_MUNICIPIO = ["vendasRevendedorAmbulante", "preparosComercializacaoRefeicoes", "producoesRurais",
                             "aquisicoesProdutoresRurais", "aquisicoesDispensadosInscricao",
                             "rateiosReceitaRegimeEspecial", "rateiosDecisaoJudicial", "rateiosReceitaOutrosRateios"]
EXTRA_RATEIO = {"rateiosReceitaRegimeEspecial": "numeroRegime", "rateiosDecisaoJudicial": "identificacaoDecisao",
                "rateiosReceitaOutrosRateios": "origemExigencia"}
CAMPOS_EMPRESA_VALOR = ["ganhoCapital", "receitaExportacaoDireta", "ganhoRendaVariavel"]


def _dec(v) -> Decimal:
    try:
        return Decimal(str(v if v not in (None, "") else 0)).quantize(Decimal("0.01"))
    except Exception:  # noqa: BLE001
        return Decimal(0)


def _f(v) -> float:
    return float(_dec(v))


def _so_digitos(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def cpf_valido(cpf: str) -> bool:
    c = _so_digitos(cpf)
    if len(c) != 11 or c == c[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(c[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(c[n]):
            return False
    return True


def cnpj_valido(cnpj: str) -> bool:
    c = _so_digitos(cnpj)
    if len(c) != 14 or c == c[0] * 14:
        return False
    for n in (12, 13):
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][13 - n:]
        d = sum(int(c[i]) * pesos[i] for i in range(n)) % 11
        if (0 if d < 2 else 11 - d) != int(c[n]):
            return False
    return True


# ---- sugestão a partir do cadastro ---------------------------------------------
def receita_do_ano(db: Session, e: Empresa, ano: int) -> Decimal:
    """Receita bruta do ano: apurações salvas, senão o histórico informado, senão as notas."""
    ini, fim = date(ano, 1, 1), date(ano, 12, 1)
    total = Decimal(0)
    apur = {a.competencia: a.receita_mes for a in db.scalars(select(Apuracao).where(
        Apuracao.empresa_id == e.id, Apuracao.competencia >= ini, Apuracao.competencia <= fim))}
    hist = {h.competencia: h.receita for h in db.scalars(select(ReceitaHistorica).where(
        ReceitaHistorica.empresa_id == e.id, ReceitaHistorica.competencia >= ini,
        ReceitaHistorica.competencia <= fim, ReceitaHistorica.tem_receita.is_(True)))}
    for m in range(1, 13):
        c = date(ano, m, 1)
        if c in apur:
            total += apur[c] or 0
        elif c in hist:
            total += hist[c] or 0
        else:
            fim_mes = date(ano + (m == 12), m % 12 + 1, 1)
            total += db.scalar(select(func.coalesce(func.sum(NotaFiscal.valor_servico), 0)).where(
                NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False),
                NotaFiscal.competencia >= c, NotaFiscal.competencia < fim_mes)) or 0
    return Decimal(total)


def iss_retido_por_municipio(db: Session, e: Empresa, ano: int) -> list[dict]:
    """ISS retido na fonte no ano, por município de incidência (das NFS-e emitidas)."""
    linhas = db.execute(select(NotaFiscal.municipio_incidencia, func.sum(NotaFiscal.valor_iss)).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False),
        NotaFiscal.iss_retido.is_(True), NotaFiscal.competencia >= date(ano, 1, 1),
        NotaFiscal.competencia < date(ano + 1, 1, 1)).group_by(NotaFiscal.municipio_incidencia)).all()
    saida = []
    for ibge, valor in linhas:
        if not valor or not ibge:
            continue
        saida.append({"uf": municipios.uf_do_codigo(ibge), "codMunicipio": municipios.tom_do_ibge(ibge),
                      "valor": _f(valor), "_municipio": municipios.nome_municipio(ibge)})
    return sorted(saida, key=lambda x: -x["valor"])


def sugestao(db: Session, e: Empresa, ano: int) -> dict:
    """DEFIS pré-preenchida com o que o sistema já tem: sócios e participação (Quadro
    Societário), pró-labore e IRRF do ano (Trabalhista), ISS retido (NFS-e) e inatividade
    (receita do ano). O resto começa zerado para o contador conferir."""
    capital = sum((s.valor_cotas or 0 for s in e.socios), Decimal(0)) or (e.capital_social or Decimal(0))
    pls = db.execute(select(ProLabore.cpf, func.sum(ProLabore.valor), func.sum(ProLabore.irrf)).where(
        ProLabore.empresa_id == e.id, ProLabore.competencia >= date(ano, 1, 1),
        ProLabore.competencia < date(ano + 1, 1, 1)).group_by(ProLabore.cpf)).all()
    pl = {cpf: (v, ir) for cpf, v, ir in pls}
    socios = []
    for s in e.socios:
        v, ir = pl.get(s.cpf or "", (0, 0))
        socios.append({"cpf": s.cpf or "", "_nome": s.nome,
                       "participacaoCapitalSocial": _f(Decimal(s.valor_cotas or 0) / capital * 100) if capital else 0,
                       "rendimentosTributaveis": _f(v), "rendimentosIsentos": 0, "irRetidoFonte": _f(ir)})
    receita = receita_do_ano(db, e, ano)
    estab = {"cnpjCompleto": e.cnpj, **{c: 0 for c in CAMPOS_ESTAB_VALOR},
             "operacoesInterestaduais": [], "issRetidosFonte": iss_retido_por_municipio(db, e, ano),
             "prestacoesServicoComunicacao": [], "mudancaOutroMunicipio": [], "prestacoesServicoTransporte": [],
             "informacaoOpcional": None}
    return {
        "ano": ano,
        "situacaoEspecial": None,
        "inatividade": 2 if receita > 0 else 0,
        "empresa": {
            "ganhoCapital": 0, "qtdEmpregadoInicial": 0, "qtdEmpregadoFinal": 0, "lucroContabil": None,
            "receitaExportacaoDireta": 0, "comerciaisExportadoras": [], "socios": socios,
            "participacaoCotasTesouraria": None, "ganhoRendaVariavel": 0, "doacoesCampanhaEleitoral": [],
            "estabelecimentos": [estab], "naoOptante": None,
        },
        "_receita_ano": _f(receita),
    }


# ---- validação -------------------------------------------------------------------
def _casas(v) -> bool:
    try:
        return Decimal(str(v)).as_tuple().exponent >= -2
    except Exception:  # noqa: BLE001
        return False


def validar(dados: dict, e: Empresa | None = None) -> list[dict]:
    """Pendências antes de transmitir: {"nivel": erro|atencao, "campo", "msg"}.
    Erro impede a transmissão; atenção só avisa."""
    p: list[dict] = []

    def erro(campo, msg):
        p.append({"nivel": "erro", "campo": campo, "msg": msg})

    def atencao(campo, msg):
        p.append({"nivel": "atencao", "campo": campo, "msg": msg})

    def numero(campo, v, obrig=True, minimo=None, inteiro=False):
        if v in (None, ""):
            if obrig:
                erro(campo, "Obrigatório")
            return
        try:
            d = Decimal(str(v))
        except Exception:  # noqa: BLE001
            erro(campo, "Deve ser numérico")
            return
        if inteiro and d != d.to_integral_value():
            erro(campo, "Deve ser número inteiro")
        elif not _casas(v):
            erro(campo, "No máximo 2 casas decimais")
        if minimo is not None and d < minimo:
            erro(campo, f"Não pode ser menor que {minimo}")

    def municipio(campo, uf, cod):
        if (uf or "").upper() not in UFS:
            erro(campo, "UF inválida")
        if not re.fullmatch(r"\d{4}", str(cod or "")):
            erro(campo, "Código do município (TOM da Receita) deve ter 4 dígitos")
        elif uf and not municipios.ibge_do_tom(str(cod), uf):
            atencao(campo, f"Município {cod} não encontrado na UF {uf} pela tabela TOM do sistema; confira o código")

    ano = dados.get("ano")
    hoje = date.today()
    if not isinstance(ano, int) or not 2007 <= ano <= hoje.year:
        erro("ano", f"Ano-calendário inválido (até {hoje.year})")
        ano = hoje.year
    se = dados.get("situacaoEspecial")
    if se:
        if se.get("tipoEvento") not in TIPOS_EVENTO:
            erro("situacaoEspecial.tipoEvento", "Escolha o tipo do evento")
        d = str(se.get("dataEvento") or "")
        try:
            dt = date(int(d[:4]), int(d[4:6]), int(d[6:8]))
            if dt.year != ano:
                erro("situacaoEspecial.dataEvento", f"A data do evento deve ser de {ano}")
            if dt > hoje:
                erro("situacaoEspecial.dataEvento", "A data do evento não pode ser futura")
        except (ValueError, IndexError):
            erro("situacaoEspecial.dataEvento", "Data do evento inválida")
    if ano < 2025:
        if dados.get("inatividade") not in INATIVIDADE:
            erro("inatividade", "Para ano-calendário anterior a 2025, responda a pergunta sobre inatividade")
    emp = dados.get("empresa") or {}
    for c in CAMPOS_EMPRESA_VALOR:
        numero(f"empresa.{c}", emp.get(c))
    for c in ("qtdEmpregadoInicial", "qtdEmpregadoFinal"):
        numero(f"empresa.{c}", emp.get(c), minimo=0, inteiro=True)
    numero("empresa.lucroContabil", emp.get("lucroContabil"), obrig=False)
    numero("empresa.participacaoCotasTesouraria", emp.get("participacaoCotasTesouraria"), obrig=False, minimo=0)
    for i, x in enumerate(emp.get("comerciaisExportadoras") or []):
        if not cnpj_valido(x.get("cnpjCompleto")):
            erro(f"empresa.comerciaisExportadoras[{i}]", "CNPJ da comercial exportadora inválido")
        numero(f"empresa.comerciaisExportadoras[{i}].valor", x.get("valor"))
    socios = emp.get("socios") or []
    if not socios:
        erro("empresa.socios", "Informe os sócios (Quadro Societário)")
    cpfs = set()
    for i, s in enumerate(socios):
        nome = s.get("_nome") or f"Sócio {i + 1}"
        if not cpf_valido(s.get("cpf")):
            erro(f"empresa.socios[{i}].cpf", f"{nome}: CPF inválido")
        elif s["cpf"] in cpfs:
            erro(f"empresa.socios[{i}].cpf", f"{nome}: CPF repetido")
        cpfs.add(s.get("cpf"))
        for c in ("rendimentosIsentos", "rendimentosTributaveis", "participacaoCapitalSocial", "irRetidoFonte"):
            numero(f"empresa.socios[{i}].{c}", s.get(c), minimo=0)
    soma = sum((_dec(s.get("participacaoCapitalSocial")) for s in socios), Decimal(0)) + _dec(emp.get("participacaoCotasTesouraria"))
    if socios and soma != Decimal("100.00"):
        erro("empresa.socios", f"A participação dos sócios mais as cotas em tesouraria soma {soma:.2f}%; deve ser 100,00%")
    for i, d in enumerate(emp.get("doacoesCampanhaEleitoral") or []):
        if not cnpj_valido(d.get("cnpjBeneficiario")):
            erro(f"empresa.doacoesCampanhaEleitoral[{i}]", "CNPJ do beneficiário inválido")
        if d.get("tipoBeneficiario") not in TIPOS_BENEFICIARIO:
            erro(f"empresa.doacoesCampanhaEleitoral[{i}]", "Escolha o tipo de beneficiário")
        if d.get("formaDoacao") not in FORMAS_DOACAO:
            erro(f"empresa.doacoesCampanhaEleitoral[{i}]", "Escolha a forma da doação")
        numero(f"empresa.doacoesCampanhaEleitoral[{i}].valor", d.get("valor"))
    estabs = emp.get("estabelecimentos") or []
    if not estabs:
        erro("empresa.estabelecimentos", "Informe ao menos o estabelecimento matriz")
    if e and estabs and e.cnpj not in {x.get("cnpjCompleto") for x in estabs}:
        erro("empresa.estabelecimentos", "Falta o estabelecimento matriz (CNPJ da empresa)")
    vistos = set()
    for i, x in enumerate(estabs):
        cn = x.get("cnpjCompleto")
        rot = f"Estabelecimento {cn or i + 1}"
        if not cnpj_valido(cn):
            erro(f"empresa.estabelecimentos[{i}].cnpjCompleto", f"{rot}: CNPJ inválido")
        elif cn in vistos:
            erro(f"empresa.estabelecimentos[{i}].cnpjCompleto", f"{rot}: repetido")
        vistos.add(cn)
        for c in CAMPOS_ESTAB_VALOR:
            numero(f"empresa.estabelecimentos[{i}].{c}", x.get(c),
                   minimo=None if c.startswith("saldoCaixa") else 0)
        entradas = sum(_dec(x.get(c)) for c in ("aquisicoesMercadoInterno", "importacoes",
                                                  "totalEntradasPorTransferencia", "totalDevolucoesVendas"))
        if _dec(x.get("totalEntradas")) < entradas:
            erro(f"empresa.estabelecimentos[{i}].totalEntradas",
                 f"{rot}: Total de entradas ({_dec(x.get('totalEntradas')):.2f}) deve ser maior ou igual à soma de "
                 f"aquisições no mercado interno, importações, entradas por transferência e devoluções de vendas ({entradas:.2f})")
        for j, op in enumerate(x.get("operacoesInterestaduais") or []):
            if (op.get("uf") or "").upper() not in UFS:
                erro(f"empresa.estabelecimentos[{i}].operacoesInterestaduais[{j}]", f"{rot}: UF inválida na operação interestadual")
            if op.get("tipoOperacao") not in TIPOS_OPERACAO:
                erro(f"empresa.estabelecimentos[{i}].operacoesInterestaduais[{j}]", f"{rot}: escolha Entrada ou Saída")
            numero(f"empresa.estabelecimentos[{i}].operacoesInterestaduais[{j}].valor", op.get("valor"))
        for lista in LISTAS_ESTAB_MUNICIPIO:
            for j, it in enumerate(x.get(lista) or []):
                municipio(f"empresa.estabelecimentos[{i}].{lista}[{j}]", it.get("uf"), it.get("codMunicipio"))
                numero(f"empresa.estabelecimentos[{i}].{lista}[{j}].valor", it.get("valor"))
        for j, mu in enumerate(x.get("mudancaOutroMunicipio") or []):
            campo = f"empresa.estabelecimentos[{i}].mudancaOutroMunicipio[{j}]"
            municipio(campo + ".origem", mu.get("ufOrigem"), mu.get("codigoMunicipioOrigem"))
            municipio(campo + ".destino", mu.get("ufDestino"), mu.get("codigoMunicipioDestino"))
            d = str(mu.get("dataMudanca") or "")
            if not (len(d) == 8 and d[:4] == str(ano)):
                erro(campo, f"{rot}: data da mudança deve ser de {ano} (AAAAMMDD)")
        op = x.get("informacaoOpcional")
        if op:
            for c in ("saidaTransferenciaMercadoria", "autoInfracaoPago"):
                numero(f"empresa.estabelecimentos[{i}].informacaoOpcional.{c}", op.get(c), obrig=False)
            for lista in LISTAS_OPCIONAL_MUNICIPIO:
                for j, it in enumerate(op.get(lista) or []):
                    municipio(f"empresa.estabelecimentos[{i}].informacaoOpcional.{lista}[{j}]", it.get("uf"), it.get("codMunicipio"))
                    numero(f"empresa.estabelecimentos[{i}].informacaoOpcional.{lista}[{j}].valor", it.get("valor"))
                    extra = EXTRA_RATEIO.get(lista)
                    if extra and not str(it.get(extra) or "").strip():
                        erro(f"empresa.estabelecimentos[{i}].informacaoOpcional.{lista}[{j}]", "Preencha a identificação do rateio")
    no = emp.get("naoOptante")
    if no:
        if no.get("administracaoTributaria") not in ADMINISTRACOES:
            erro("empresa.naoOptante", "Escolha a administração tributária")
        if no.get("administracaoTributaria") == 1 and (no.get("uf") or "").upper() != "DF":
            erro("empresa.naoOptante", "Administração distrital: a UF deve ser DF")
        municipio("empresa.naoOptante", no.get("uf"), no.get("codigoMunicipio"))
        if not str(no.get("numeroProcesso") or "").strip() or len(str(no["numeroProcesso"])) > 20:
            erro("empresa.naoOptante", "Número do processo obrigatório (até 20 caracteres)")
    if ano >= 2025 and dados.get("inatividade") in (0, 1) and dados.get("_receita_ano"):
        atencao("inatividade", "O sistema tem receita neste ano; confira a inatividade")
    return p


# ---- montagem do JSON enviado ------------------------------------------------------
def _limpa(v):
    """Tira campos auxiliares (começam com _), listas vazias e nulos opcionais."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if k.startswith("_"):
                continue
            x = _limpa(x)
            if x is None or x == [] or x == {}:
                continue
            out[k] = x
        return out
    if isinstance(v, list):
        return [_limpa(x) for x in v]
    return v


def montar(dados: dict) -> dict:
    """O objeto "dados" do TRANSDECLARACAO141, a partir do que foi salvo na tela."""
    d = _limpa(dados)
    ano = d.get("ano")
    if isinstance(ano, int) and ano >= 2025:
        d.pop("inatividade", None)  # só existe para ano-calendário anterior a 2025
    emp = d.get("empresa") or {}
    for x in emp.get("estabelecimentos") or []:
        for c in CAMPOS_ESTAB_VALOR:
            x[c] = _f(x.get(c))
    for c in CAMPOS_EMPRESA_VALOR:
        emp[c] = _f(emp.get(c))
    for c in ("qtdEmpregadoInicial", "qtdEmpregadoFinal"):
        emp[c] = int(emp.get(c) or 0)
    return d
