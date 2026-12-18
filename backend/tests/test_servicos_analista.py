"""v0.18.2: Analista de IA sugere anexo e Fator R dos serviços."""
from app.services import analista
from tests.test_api import login
from tests.test_servicos import _empresa, _xml


class _Resp:
    def __init__(self, itens):
        self.parsed = analista.RespostaServicos(itens=itens)
        self.text = self.parsed.model_dump_json()


class _GeminiFalso:
    def __init__(self):
        self.models = self
        self.pedidos = []

    def generate_content(self, model, contents, config):
        cods = [l.split(" - ")[0] for l in contents.splitlines()[1:]]
        self.pedidos.append(cods)
        tab = {"010701": ("III", True, "alta"), "070201": ("IV", False, "alta"), "172001": ("IV", True, "baixa")}
        return _Resp([analista.ClassificacaoServico(codigo=c, anexo=tab[c][0], fator_r=tab[c][1], confianca=tab[c][2],
                                                     justificativa=f"LC 123 {c}") for c in cods])


def test_analista_sugere_e_aplica(client, monkeypatch):
    login(client)
    eid = _empresa(client)["id"]
    arq = [("arquivos", (f"{i}.xml", _xml(str(i), cod, "100.00").encode(), "text/xml"))
           for i, cod in enumerate(["010701", "070201", "172001"], start=1)]
    client.post(f"/api/empresas/{eid}/importar-xml", files=arq)
    falso = _GeminiFalso()
    original = analista.classificar_servicos
    monkeypatch.setattr(analista, "classificar_servicos", lambda s, api_key=None, modelo=None: original(s, cliente=falso))

    assert client.post("/api/servicos/analista", json={}).status_code == 400  # sem chave do Gemini
    client.put("/api/sistema/analista", json={"api_key": "AIza-teste"})

    lista = {s["codigo_tributacao"]: s for s in client.get("/api/servicos").json()["servicos"]}
    # um já classificado à mão não entra no "sem anexo"
    s07 = lista["070201"]
    client.put(f"/api/servicos/{s07['id']}", json={"codigo_tributacao": "070201", "descricao": "Obra", "anexo": "IV"})
    r = client.post("/api/servicos/analista", json={"escopo": "sem_anexo"}).json()
    assert r["analisados"] == 2 and sorted(falso.pedidos[0]) == ["010701", "172001"]

    lista = {s["codigo_tributacao"]: s for s in client.get("/api/servicos").json()["servicos"]}
    # Fator R vai como Anexo V; Fator R fora do III/V é descartado
    assert lista["010701"]["ia"]["anexo"] == "V" and lista["010701"]["ia"]["fator_r"] is True
    assert lista["172001"]["ia"]["anexo"] == "IV" and lista["172001"]["ia"]["fator_r"] is False
    assert lista["172001"]["ia"]["confianca"] == "baixa"
    # só sugestão: o anexo ainda não mudou
    assert lista["010701"]["anexo"] is None

    r = client.post("/api/servicos/aplicar-sugestoes", json={"ids": [lista["010701"]["id"]]}).json()
    assert r["aplicados"] == 1
    s = {x["codigo_tributacao"]: x for x in client.get("/api/servicos").json()["servicos"]}["010701"]
    assert s["anexo"] == "V" and s["fator_r"] is True and s["classificado_por"] == "analista" and s["ia"]["igual"]
    assert s["observacao"] == "LC 123 010701"

    # analisar um serviço escolhido (mesmo já classificado) e editar à mão vira "manual"
    client.post("/api/servicos/analista", json={"escopo": "ids", "ids": [s07["id"]]})
    r = client.put(f"/api/servicos/{s07['id']}", json={"codigo_tributacao": "070201", "descricao": "Obra", "anexo": "III"}).json()
    assert r["classificado_por"] == "manual" and r["ia"]["anexo"] == "IV" and not r["ia"]["igual"]
