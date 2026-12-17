"""Busca de endereço pelo CEP: ViaCEP (https://viacep.com.br) e, se falhar, BrasilAPI.

ViaCEP:    GET https://viacep.com.br/ws/{cep}/json/      ({"erro": true} quando não existe)
BrasilAPI: GET https://brasilapi.com.br/api/cep/v1/{cep} (404 quando não existe)
"""
import re

import httpx

VIACEP = "https://viacep.com.br/ws/{cep}/json/"
BRASILAPI = "https://brasilapi.com.br/api/cep/v1/{cep}"


class ErroCep(RuntimeError):
    pass


def _t(v) -> str | None:
    v = " ".join(str(v or "").split())
    return v or None


def _viacep(http: httpx.Client, cep: str) -> dict | None:
    r = http.get(VIACEP.format(cep=cep))
    if r.status_code == 400:
        raise ErroCep("CEP inválido")
    r.raise_for_status()
    js = r.json()
    if js.get("erro") in (True, "true"):
        return None
    return {"logradouro": _t(js.get("logradouro")), "complemento": _t(js.get("complemento")),
            "bairro": _t(js.get("bairro")), "municipio": _t(js.get("localidade")), "uf": _t(js.get("uf"))}


def _brasilapi(http: httpx.Client, cep: str) -> dict | None:
    r = http.get(BRASILAPI.format(cep=cep))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    js = r.json()
    return {"logradouro": _t(js.get("street")), "complemento": None, "bairro": _t(js.get("neighborhood")),
            "municipio": _t(js.get("city")), "uf": _t(js.get("state"))}


def consultar(cep: str, cliente: httpx.Client | None = None) -> dict:
    cep = re.sub(r"\D", "", cep or "")
    if len(cep) != 8:
        raise ErroCep("CEP deve ter 8 dígitos")
    http = cliente or httpx.Client(timeout=10, headers={"Accept": "application/json"})
    falhas = 0
    try:
        for busca in (_viacep, _brasilapi):
            try:
                d = busca(http, cep)
            except (httpx.HTTPError, ValueError):
                falhas += 1
                continue
            if d and (d["municipio"] or d["logradouro"]):
                return {"cep": cep, **d, "pais": "Brasil"}
        if falhas == 2:
            raise ErroCep("Sem conexão com o serviço de CEP. Tente novamente ou preencha à mão.")
        raise ErroCep("CEP não encontrado")
    finally:
        if cliente is None:
            http.close()
