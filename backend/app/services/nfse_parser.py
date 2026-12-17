"""Leitura do XML da NFS-e no leiaute nacional (namespace http://www.sped.fazenda.gov.br/nfse)."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element

from defusedxml.ElementTree import fromstring

# Eventos que cancelam a nota: cancelamento e cancelamento por substituição
EVENTOS_CANCELAMENTO = ("e101101", "e105102")


def _t(el: Element | None, caminho: str) -> str | None:
    if el is None:
        return None
    partes = "/".join(f"{{*}}{p}" for p in caminho.split("/"))
    achado = el.find(f".//{partes}")
    if achado is None or achado.text is None:
        return None
    return achado.text.strip()


def _dec(v: str | None) -> Decimal:
    try:
        return Decimal(v) if v else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


def _data(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def _datahora(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _doc(el: Element | None) -> str | None:
    return _t(el, "CNPJ") or _t(el, "CPF") or _t(el, "NIF")


@dataclass
class DadosNFSe:
    chave_acesso: str
    numero: str | None
    data_emissao: datetime | None
    competencia: date | None
    prestador_doc: str | None
    prestador_nome: str | None
    tomador_doc: str | None
    tomador_nome: str | None
    municipio_incidencia: str | None
    codigo_servico: str | None
    descricao_servico: str | None
    valor_servico: Decimal
    valor_iss: Decimal
    iss_retido: bool
    valor_liquido: Decimal


def ler_nfse(xml: str) -> DadosNFSe:
    raiz = fromstring(xml.encode("utf-8"))
    inf = raiz.find(".//{*}infNFSe")
    if inf is None:
        raise ValueError("XML não é uma NFS-e do padrão nacional")
    chave = (inf.get("Id") or "").removeprefix("NFS")
    dps = inf.find(".//{*}infDPS")
    emit = inf.find("{*}emit")
    prest = dps.find("{*}prest") if dps is not None else None
    toma = dps.find("{*}toma") if dps is not None else None
    ret = _t(dps, "valores/trib/tribMun/tpRetISSQN")
    valor_serv = _dec(_t(dps, "valores/vServPrest/vServ"))
    return DadosNFSe(
        chave_acesso=chave,
        numero=_t(inf, "nNFSe"),
        data_emissao=_datahora(_t(dps, "dhEmi")) or _datahora(_t(inf, "dhProc")),
        competencia=_data(_t(dps, "dCompet")),
        prestador_doc=_doc(emit) or _doc(prest),
        prestador_nome=_t(emit, "xNome") or _t(prest, "xNome"),
        tomador_doc=_doc(toma),
        tomador_nome=_t(toma, "xNome"),
        municipio_incidencia=_t(inf, "cLocIncid"),
        codigo_servico=_t(dps, "serv/cServ/cTribNac"),
        descricao_servico=_t(dps, "serv/cServ/xDescServ"),
        valor_servico=valor_serv,
        valor_iss=_dec(_t(inf, "valores/vISSQN")),
        iss_retido=ret in ("2", "3"),
        valor_liquido=_dec(_t(inf, "valores/vLiq")) or valor_serv,
    )


def endereco_tomador(xml: str) -> dict:
    """Endereço do tomador informado na DPS (grupo toma/end). Campos ausentes ficam None."""
    from .municipios import nome_municipio, uf_do_codigo
    try:
        raiz = fromstring(xml.encode("utf-8"))
    except Exception:  # noqa: BLE001 - XML ilegível: sem endereço
        return {}
    toma = raiz.find(".//{*}infDPS/{*}toma")
    end = toma.find("{*}end") if toma is not None else None
    if end is None:
        return {}
    lgr = _t(end, "xLgr")
    if lgr:
        lgr += f", {_t(end, 'nro')}" if _t(end, "nro") else ""
        lgr += f" - {_t(end, 'xBairro')}" if _t(end, "xBairro") else ""
        lgr = lgr[:200]
    nac = end.find("{*}endNac")
    if nac is not None:
        cmun = _t(nac, "cMun")
        cep = "".join(c for c in (_t(nac, "CEP") or "") if c.isdigit())
        return {"cep": cep if len(cep) == 8 else None, "logradouro": lgr,
                "cod_municipio": cmun, "municipio": nome_municipio(cmun), "uf": uf_do_codigo(cmun), "pais": "Brasil"}
    ext = end.find("{*}endExt")
    return {"cep": None, "logradouro": lgr, "cod_municipio": None,
            "municipio": _t(ext, "xCidade"), "uf": None, "pais": _t(ext, "cPais")}


def chave_cancelada(xml: str) -> str | None:
    """Se o XML for um evento de cancelamento, devolve a chave da NFS-e cancelada."""
    raiz = fromstring(xml.encode("utf-8"))
    if not any(raiz.find(f".//{{*}}{ev}") is not None for ev in EVENTOS_CANCELAMENTO):
        return None
    return _t(raiz, "chNFSe")


PAISES_BRASIL = {"", "BR", "BRA", "1058", "BRASIL", "BRAZIL"}


def tomador_exterior(xml: str) -> str | None:
    """Se o tomador da NFS-e é do exterior, devolve o país (código cPais da DPS, ou "" se
    não informado). Sinais no leiaute nacional: NIF / cNaoNIF no lugar de CNPJ/CPF, ou
    endereço no grupo endExt. Devolve None para tomador do Brasil."""
    try:
        raiz = fromstring(xml.encode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    toma = raiz.find(".//{*}infDPS/{*}toma")
    if toma is None:
        return None
    ext = toma.find("{*}end/{*}endExt")
    if ext is not None:
        return (_t(ext, "cPais") or "").upper()
    if toma.find("{*}NIF") is not None or toma.find("{*}cNaoNIF") is not None:
        return ""
    return None
