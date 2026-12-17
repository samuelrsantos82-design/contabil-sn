"""Consulta de CNPJ na API pública do OpenCNPJ (dados abertos da Receita Federal).

Site: https://opencnpj.org   Endpoint: GET https://api.opencnpj.org/{cnpj}?datasets=receita
A resposta é lida de forma tolerante, porque os campos podem variar entre versões.
"""
import re
import time
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx

URL = "https://api.opencnpj.org/{cnpj}"


class ErroConsulta(RuntimeError):
    pass


@dataclass
class DadosCnpj:
    cnpj: str
    razao_social: str
    nome_fantasia: str | None = None
    data_inicio: date | None = None
    municipio: str | None = None
    uf: str | None = None
    situacao: str | None = None
    opcao_simples: str | None = None
    # (codigo 7 dígitos, descricao, principal)
    cnaes: list[tuple[str, str | None, bool]] = field(default_factory=list)
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cep: str | None = None
    responsavel_legal: str | None = None
    # [{nome, qualificacao, cpf (só se vier completo), cpf_parcial (mascarado pela Receita), tipo}]
    socios: list[dict] = field(default_factory=list)
    telefone: str | None = None
    email: str | None = None
    natureza_juridica: str | None = None
    capital_social: Decimal | None = None


# Qualificações que representam a empresa, da mais provável para a menos
QUALIFICACOES_REPRESENTANTE = ["administrador", "titular", "presidente", "diretor", "socio-gerente", "sócio-gerente"]


def _representante(socios: list[dict]) -> str | None:
    for chave in QUALIFICACOES_REPRESENTANTE:
        for s in socios:
            if chave in (s.get("qualificacao") or "").lower():
                return s["nome"]
    pf = [s for s in socios if "jurídica" not in (s.get("tipo") or "").lower()]
    return (pf or socios)[0]["nome"] if socios else None


def _logradouro(js: dict) -> str | None:
    tipo, nome = _texto(js.get("tipo_logradouro")), _texto(js.get("logradouro"))
    if not nome:
        return None
    return f"{tipo} {nome}" if tipo and not nome.upper().startswith(tipo.upper()) else nome


def _telefones(js: dict) -> str | None:
    """Telefones da Receita, ex. "(11) 2395-8400". Fax vai por último."""
    itens = js.get("telefones")
    if not isinstance(itens, list):
        itens = [{"ddd": js.get("ddd_telefone_1") or js.get("ddd"), "numero": js.get("telefone") or js.get("telefone_1")}]
    res = []
    for t in sorted((t for t in itens if isinstance(t, dict)), key=lambda t: bool(t.get("is_fax"))):
        ddd, num = so_digitos(t.get("ddd")), so_digitos(t.get("numero"))
        if not num:
            continue
        num = f"{num[:-4]}-{num[-4:]}" if len(num) >= 8 else num
        tel = f"({ddd}) {num}" if ddd else num
        if tel not in res:
            res.append(tel)
    return " / ".join(res) or None


def _valor(v) -> Decimal | None:
    """Aceita "120000000000,00", "1.000,50", 1000.5."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return Decimal(str(v)).quantize(Decimal("0.01"))
    t = str(v).strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return Decimal(t).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def so_digitos(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def _data(v) -> date | None:
    if not v:
        return None
    v = str(v)
    for fmt in (lambda x: date.fromisoformat(x[:10]),
                lambda x: date(int(x[:4]), int(x[4:6]), int(x[6:8])),
                lambda x: date(int(x[6:10]), int(x[3:5]), int(x[:2]))):
        try:
            return fmt(v)
        except (ValueError, IndexError):
            continue
    return None


def _texto(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("descricao") or v.get("nome") or v.get("codigo")
    v = str(v).strip()
    return v or None


def _cnae(item) -> tuple[str, str | None] | None:
    if item is None:
        return None
    if isinstance(item, dict):
        cod = so_digitos(item.get("codigo") or item.get("code") or item.get("id"))
        desc = item.get("descricao") or item.get("text") or item.get("description")
    else:
        cod, desc = so_digitos(item), None
    if len(cod) != 7:
        return None
    return cod, (str(desc).strip() if desc else None)


def interpretar(js: dict, cnpj: str) -> DadosCnpj:
    if isinstance(js.get("receita"), dict):  # alguns formatos agrupam por dataset
        js = {**js, **js["receita"]}
    cnaes: dict[str, tuple[str | None, bool]] = {}
    for item in js.get("cnaes") or []:
        c = _cnae(item)
        if c:
            principal = bool(isinstance(item, dict) and (item.get("is_principal") or item.get("principal")))
            cnaes[c[0]] = (c[1], principal)
    p = _cnae(js.get("cnae_principal") or js.get("cnae_fiscal"))
    if p:
        desc = p[1] or js.get("cnae_principal_descricao") or js.get("cnae_fiscal_descricao") or (cnaes.get(p[0], (None,))[0])
        cnaes[p[0]] = (desc, True)
    for item in js.get("cnaes_secundarios") or []:
        c = _cnae(item)
        if c and c[0] not in cnaes:
            cnaes[c[0]] = (c[1], False)
    socios = []
    for q in js.get("QSA") or js.get("qsa") or js.get("socios") or []:
        if isinstance(q, dict) and _texto(q.get("nome_socio") or q.get("nome")):
            doc = str(q.get("cnpj_cpf_socio") or q.get("cpf") or "").strip()
            socios.append({"nome": _texto(q.get("nome_socio") or q.get("nome")),
                           "qualificacao": _texto(q.get("qualificacao_socio") or q.get("qualificacao")),
                           "tipo": _texto(q.get("identificador_socio")),
                           # A Receita mascara o CPF (***123456**): só aproveitamos se vier completo
                           "cpf": doc if re.fullmatch(r"\d{11}", doc) else None,
                           "cpf_parcial": doc if "*" in doc else None})
    razao = _texto(js.get("razao_social") or js.get("nome"))
    if not razao:
        raise ErroConsulta("Resposta sem razão social")
    return DadosCnpj(
        cnpj=cnpj,
        razao_social=razao,
        nome_fantasia=_texto(js.get("nome_fantasia")),
        data_inicio=_data(js.get("data_inicio_atividade") or js.get("abertura")),
        municipio=_texto(js.get("municipio") or js.get("cidade")),
        uf=_texto(js.get("uf")),
        situacao=_texto(js.get("situacao_cadastral")),
        opcao_simples=_texto(js.get("opcao_simples")),
        cnaes=[(c, d, pr) for c, (d, pr) in cnaes.items()],
        logradouro=_logradouro(js),
        numero=_texto(js.get("numero")),
        complemento=" ".join((_texto(js.get("complemento")) or "").split()) or None,
        bairro=_texto(js.get("bairro")),
        cep=so_digitos(js.get("cep")) or None,
        responsavel_legal=_representante(socios),
        socios=socios,
        telefone=_telefones(js),
        email=(_texto(js.get("email")) or "").lower() or None,
        natureza_juridica=_texto(js.get("natureza_juridica")),
        capital_social=_valor(js.get("capital_social")),
    )


def consultar(cnpj: str, cliente: httpx.Client | None = None, tentativas: int = 3) -> DadosCnpj:
    cnpj = so_digitos(cnpj)
    http = cliente or httpx.Client(timeout=20, headers={"Accept": "application/json"})
    try:
        for i in range(tentativas):
            try:
                r = http.get(URL.format(cnpj=cnpj), params={"datasets": "receita"})
            except httpx.HTTPError as e:
                if i == tentativas - 1:
                    raise ErroConsulta(f"Sem conexão com o OpenCNPJ: {e}")
                time.sleep(1 + i)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(float(r.headers.get("retry-after", 2 + i * 2)))
                continue
            if r.status_code == 404:
                raise ErroConsulta("CNPJ não encontrado na base da Receita")
            if r.status_code >= 400:
                raise ErroConsulta(f"OpenCNPJ respondeu {r.status_code}")
            return interpretar(r.json(), cnpj)
        raise ErroConsulta("OpenCNPJ ocupado (limite de consultas). Tente novamente em instantes.")
    finally:
        if cliente is None:
            http.close()
