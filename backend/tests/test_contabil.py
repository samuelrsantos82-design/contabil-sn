"""v0.22.0: Configuração Contábil, Contabilizar competência, Pagamentos e-CAC, Lançamento Despesa e Balancete.

O mês de exemplo é o da página de desenho (novembro de 2026): débitos = créditos = 63.966,22
(com o saldo anterior lançado em outubro) e resultado do mês de 6.823,80.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from tests.test_api import login

D = Decimal


def _db():
    from app.db import _Session, get_engine
    get_engine()
    return _Session()


def _empresa(anexo="III"):
    from app.models import Empresa, PlanoContas
    with _db() as db:
        plano = db.query(PlanoContas).filter_by(codigo="1").one()
        e = Empresa(cnpj="11222333000181", razao_social="EMPRESA EXEMPLO LTDA", codigo="10",
                    plano_contas_id=plano.id, anexo_padrao=anexo)
        db.add(e)
        db.commit()
        return e.id, plano.id


def _conta(cod):
    from app.models import ContaContabil
    with _db() as db:
        return db.query(ContaContabil).filter_by(codigo=cod).one().id


class FakeIntegra:
    def __init__(self, docs):
        self.docs, self.chamadas = docs, []

    def chamar(self, cnpj, sistema, servico, dados, versao="1.0"):
        self.chamadas.append((sistema, servico, dados))
        if servico == "COMPARRECADACAO72":
            import base64
            return {"dados": {"comprovante": base64.b64encode(b"%PDF-1.4 teste").decode()}}
        return {"status": 200, "dados": self.docs}


DOCS = [
    {"numeroDocumento": "07202629412345678", "tipo": {"codigo": "2", "descricao": "Documento de Arrecadação do Simples Nacional",
                                                       "descricaoAbreviada": "DAS"},
     "periodoApuracao": "2026-10-01T00:00:00-03:00", "dataArrecadacao": "2026-11-20T00:00:00-03:00",
     "dataVencimento": "2026-11-20T00:00:00-03:00", "receitaPrincipal": {"codigo": "3333", "descricao": "SIMPLES NACIONAL"},
     "valorTotal": 1150.00, "valorPrincipal": 1150.00, "valorMulta": 0, "valorJuros": 0, "desmembramentos": []},
    {"numeroDocumento": "07182630098765432", "tipo": {"codigo": "1", "descricao": "DARF", "descricaoAbreviada": "DARF"},
     "periodoApuracao": "2026-10-01T00:00:00-03:00", "dataArrecadacao": "2026-11-25T00:00:00-03:00",
     "dataVencimento": "2026-11-20T00:00:00-03:00", "receitaPrincipal": {"codigo": "1099", "descricao": "CP CONTRIB IND"},
     "valorTotal": 1071.22, "valorPrincipal": 1040.02, "valorMulta": 20.80, "valorJuros": 10.40,
     "desmembramentos": [
         {"sequencial": "1", "receitaPrincipal": {"codigo": "1099"}, "periodoApuracao": "2026-10-01T00:00:00-03:00",
          "valorTotal": 679.80, "valorPrincipal": 660.00, "valorMulta": 13.20, "valorJuros": 6.60},
         {"sequencial": "2", "receitaPrincipal": {"codigo": "0561"}, "periodoApuracao": "2026-10-01T00:00:00-03:00",
          "valorTotal": 391.42, "valorPrincipal": 380.02, "valorMulta": 7.60, "valorJuros": 3.80}]},
]


def _mes_exemplo(eid):
    """Notas, apuração transmitida, pró-labore e saldo de outubro (lançamentos manuais)."""
    from app.models import Apuracao, LancamentoContabil, NotaFiscal, ProLabore
    out = date(2026, 10, 31)
    with _db() as db:
        # saldo de outubro: banco 50.000 = capital 10.000 + lucros 37.809,98 + DAS 1.150 + INSS 660 + IRRF 380,02
        for d, c, v in ((2, 32, "10000"), (2, 35, "37809.98"), (2, 26, "1150"), (2, 22, "660"), (2, 51, "380.02")):
            db.add(LancamentoContabil(empresa_id=eid, data=out, conta_debito_id=_conta(d), conta_credito_id=_conta(c),
                                      valor=D(v), historico="saldo de outubro", origem="manual"))
        for i, v in enumerate(["10000", "6000", "4000"], 1):
            db.add(NotaFiscal(empresa_id=eid, chave_acesso=f"E{i}", tipo="emitida", numero=str(i), competencia=date(2026, 11, 10),
                              data_emissao=datetime(2026, 11, 10, 12, tzinfo=timezone.utc), tomador_nome="CLIENTE SA",
                              valor_servico=D(v), valor_iss=D(v) * D("0.02"), iss_retido=True, xml=""))
        db.add(NotaFiscal(empresa_id=eid, chave_acesso="C1", tipo="emitida", numero="4", competencia=date(2026, 11, 12),
                          valor_servico=D("999"), cancelada=True, xml=""))
        db.add(NotaFiscal(empresa_id=eid, chave_acesso="T1", tipo="recebida", numero="77", competencia=date(2026, 11, 5),
                          prestador_doc="99888777000166", prestador_nome="SOFTWARE LTDA", codigo_servico="010701",
                          valor_servico=D("1200"), xml=""))
        db.add(NotaFiscal(empresa_id=eid, chave_acesso="T2", tipo="recebida", numero="78", competencia=date(2026, 11, 6),
                          prestador_doc="55444333000122", prestador_nome="CONSULTORIA LTDA", valor_servico=D("1800"), xml=""))
        db.add(Apuracao(empresa_id=eid, competencia=date(2026, 11, 1), receita_mes=D("20000"), rbt12=D("240000"),
                        valor_das=D("1200"), detalhes_json="{}", situacao="transmitida"))
        db.add(ProLabore(empresa_id=eid, cpf="12345678909", nome="SOCIO UM", competencia=date(2026, 11, 1), valor=D("6000"),
                         inss=D("660"), irrf=D("380.02"), liquido=D("4959.98"), data_pagamento=date(2026, 11, 30)))
        db.commit()


def test_config_cria_contas_novas_e_regras(client):
    login(client)
    _, pid = _empresa()
    cfg = client.get(f"/api/contabil/config/{pid}").json()
    assert sorted(cfg["contas_criadas"]) == ["50 Pró-labore a Pagar", "51 IRRF a Recolher", "52 ISS Retido a Recolher",
                                             "53 Multas e Juros sobre Tributos"]
    ev = {e["evento"]: e for e in cfg["eventos"]}
    assert ev["nota_emitida"]["debito"]["codigo"] == 4 and ev["nota_emitida"]["credito"]["codigo"] == 37
    assert ev["das"]["debito"]["codigo"] == 39 and ev["das"]["credito"]["codigo"] == 26
    assert ev["irrf_socio"]["credito"]["codigo"] == 51
    assert ev["pagamento_darf"]["debito_fixo"] is True
    assert {r["codigo"] for r in cfg["receitas"]} == {"1082", "1099", "1138", "0561", "0588"}
    assert cfg["baixa_automatica"] is True
    # segunda vez não duplica
    assert client.get(f"/api/contabil/config/{pid}").json()["contas_criadas"] == []
    assert len(client.get(f"/api/planos-contas/{pid}/contas").json()["contas"]) == 86
    # conta sintética não pode ser regra
    sint = next(c for c in client.get(f"/api/planos-contas/{pid}/contas").json()["contas"] if c["classificacao"] == "1.1.1")
    r = client.put(f"/api/contabil/config/{pid}/regras", json=[{"evento": "das", "conta_debito_id": sint["id"], "conta_credito_id": _conta(26)}])
    assert r.status_code == 400 and "analítica" in r.json()["detail"]


def test_mes_completo_fecha_o_balancete(client, monkeypatch):
    login(client)
    eid, pid = _empresa()
    client.get(f"/api/contabil/config/{pid}")
    # despesa do fornecedor de software vai para Despesas Administrativas (44)
    r = client.post(f"/api/contabil/config/{pid}/despesas", json={"documento": "99.888.777/0001-66", "conta_id": _conta(44)})
    assert r.status_code == 200, r.text
    _mes_exemplo(eid)

    from app.routers import apuracao as rota
    fake = FakeIntegra(DOCS)
    monkeypatch.setattr(rota, "cliente_integra", lambda db: fake)
    r = client.post("/api/pagamentos-ecac/consultar", json={"empresa_ids": [eid], "inicio": "2026-11-01", "fim": "2026-11-30"})
    assert r.json()["resultados"][0] == {"empresa_id": eid, "razao_social": "EMPRESA EXEMPLO LTDA", "ok": True, "novos": 2, "atualizados": 0}
    assert fake.chamadas[0][:2] == ("PAGTOWEB", "PAGAMENTOS71")
    assert fake.chamadas[0][2]["intervaloDataArrecadacao"] == {"dataInicial": "2026-11-01", "dataFinal": "2026-11-30"}

    # despesas manuais: aluguel pago e tarifa
    for hist, conta, valor, dia in (("Aluguel sala comercial", 44, "2500", "2026-11-05"), ("Tarifa de manutenção", 48, "45,00", "2026-11-30")):
        r = client.post("/api/contabil/despesas", data={"empresa_id": eid, "data": dia, "historico": hist, "conta_id": _conta(conta),
                                                         "valor": valor, "data_pagamento": dia, "recorrente": "true"})
        assert r.status_code == 200, r.text
        assert r.json()["situacao"] == "paga"

    r = client.post("/api/contabil/contabilizar", json={"empresa_ids": [eid], "competencia": "2026-11"}).json()["resultados"][0]
    assert r["ok"], r
    assert r["pendencias"] == []
    # recontabilizar não duplica
    r2 = client.post("/api/contabil/contabilizar", json={"empresa_ids": [eid], "competencia": "2026-11"}).json()["resultados"][0]
    assert r2["lancamentos"] == r["lancamentos"]

    pgs = client.get(f"/api/pagamentos-ecac?inicio=2026-11-01&fim=2026-11-30&empresa_ids={eid}").json()
    assert [p["contabilizado"] for p in pgs] == [True, True]
    darf = pgs[1]
    assert darf["atrasado"] is True and len(darf["partes"]) == 2 and darf["valor_juros"] == "10.40"

    b = client.get(f"/api/contabil/balancete?empresa_id={eid}&inicio=2026-11-01&fim=2026-11-30").json()
    assert D(b["totais"]["debito"]) == D(b["totais"]["credito"])
    assert D(b["resultado"]) == D("6823.80")
    por = {l["codigo"]: l for l in b["linhas"] if l["tipo"] == "A"}
    assert D(por[2]["saldo_atual"]) == D("56873.80")
    assert D(por[4]["saldo_atual"]) == 0 and D(por[24]["saldo_atual"]) == 0 and D(por[50]["saldo_atual"]) == 0
    assert D(por[26]["saldo_atual"]) == D("-1200")  # credor
    assert D(por[22]["saldo_atual"]) == D("-660") and D(por[51]["saldo_atual"]) == D("-380.02")
    assert D(por[39]["debito"]) == D("1600") and D(por[53]["saldo_atual"]) == D("31.20")
    assert D(por[44]["saldo_atual"]) == D("3700") and D(por[47]["saldo_atual"]) == D("1800")
    assert b["alertas"] == []
    # sintética soma as filhas
    sint = next(l for l in b["linhas"] if l["classificacao"] == "3.2.2")
    assert D(sint["saldo_atual"]) == D("11500")

    # razão da conta Bancos com a origem de cada lançamento
    rz = client.get(f"/api/contabil/razao?empresa_id={eid}&conta_id={_conta(2)}&inicio=2026-11-01&fim=2026-11-30").json()
    assert D(rz["saldo_anterior"]) == D("50000") and D(rz["saldo_final"]) == D("56873.80")
    assert {l["origem_rotulo"] for l in rz["linhas"]} >= {"Nota emitida", "Pagamentos e-CAC", "Lançamento Despesa", "Cálculo Folha"}

    xl = client.get(f"/api/contabil/balancete/excel?empresa_id={eid}&inicio=2026-11-01&fim=2026-11-30")
    assert xl.status_code == 200 and xl.content[:2] == b"PK"

    # comprovante: emitido uma vez e guardado
    assert client.get(f"/api/pagamentos-ecac/{darf['id']}/comprovante").content.startswith(b"%PDF")
    client.get(f"/api/pagamentos-ecac/{darf['id']}/comprovante")
    assert [c[1] for c in fake.chamadas].count("COMPARRECADACAO72") == 1

    # fechar trava contabilizar e despesas
    assert client.post("/api/contabil/fechamento", json={"empresa_id": eid, "competencia": "2026-11"}).status_code == 200
    r = client.post("/api/contabil/contabilizar", json={"empresa_ids": [eid], "competencia": "2026-11"}).json()["resultados"][0]
    assert not r["ok"] and "fechada" in r["erro"]
    desp = client.get(f"/api/contabil/despesas?competencia=2026-11&empresa_ids={eid}").json()
    assert client.delete(f"/api/contabil/despesas/{desp[0]['id']}").status_code == 400
    client.post("/api/contabil/fechamento", json={"empresa_id": eid, "competencia": "2026-11", "fechar": False})

    # despesas recorrentes repetem em dezembro
    r = client.post("/api/contabil/despesas/repetir", json={"competencia": "2026-12", "empresa_ids": [eid]}).json()
    assert r == {"criadas": 2, "erros": []}
    assert client.post("/api/contabil/despesas/repetir", json={"competencia": "2026-12", "empresa_ids": [eid]}).json()["criadas"] == 0


def test_pendencias_e_despesa_a_pagar(client):
    login(client)
    eid, pid = _empresa(anexo="IV")
    from app.models import Apuracao, NotaFiscal, PagamentoEcac, ProLabore
    with _db() as db:
        db.add(NotaFiscal(empresa_id=eid, chave_acesso="E1", tipo="emitida", numero="1", competencia=date(2026, 11, 3),
                          valor_servico=D("1000"), xml=""))
        db.add(Apuracao(empresa_id=eid, competencia=date(2026, 11, 1), receita_mes=D("1000"), rbt12=D("1000"),
                        valor_das=D("45"), detalhes_json="{}", situacao="rascunho"))
        db.add(ProLabore(empresa_id=eid, cpf="1", nome="SOCIO", competencia=date(2026, 11, 1), valor=D("2000"),
                         inss=D("220"), irrf=D("0"), liquido=D("1780")))
        db.add(PagamentoEcac(empresa_id=eid, numero_documento="X1", tipo="DARF", data_arrecadacao=date(2026, 11, 20),
                             codigo_receita="9999", valor_total=D("10"), valor_principal=D("10")))
        db.commit()
    r = client.post("/api/contabil/contabilizar", json={"empresa_ids": [eid], "competencia": "2026-11"}).json()["resultados"][0]
    assert r["ok"]
    assert any("não transmitida" in p for p in r["pendencias"])
    assert any("9999" in p for p in r["pendencias"])
    b = client.get(f"/api/contabil/balancete?empresa_id={eid}&inicio=2026-11-01&fim=2026-11-30").json()
    por = {l["codigo"]: l for l in b["linhas"] if l["tipo"] == "A"}
    assert D(por[43]["saldo_atual"]) == D("2400")  # pró-labore + CPP 20% do Anexo IV
    assert D(por[22]["saldo_atual"]) == D("-620")

    # despesa a pagar e baixa depois
    r = client.post("/api/contabil/despesas", data={"empresa_id": eid, "data": "2026-11-10", "historico": "Energia",
                                                     "conta_id": _conta(44), "valor": "150"})
    assert r.json()["situacao"] == "a_pagar"
    did = r.json()["id"]
    assert client.post(f"/api/contabil/despesas/{did}/baixar", json={"data_pagamento": "2026-12-05"}).status_code == 200
    b = client.get(f"/api/contabil/balancete?empresa_id={eid}&inicio=2026-11-01&fim=2026-12-31").json()
    por = {l["codigo"]: l for l in b["linhas"] if l["tipo"] == "A"}
    assert D(por[25]["saldo_atual"]) == 0 and D(por[25]["credito"]) == D("150")
    # lançamento livre
    r = client.post("/api/contabil/despesas", data={"empresa_id": eid, "tipo": "livre", "data": "2026-11-15", "historico": "Aporte",
                                                     "conta_id": _conta(2), "conta_credito_id": _conta(32), "valor": "5000"})
    assert r.status_code == 200 and r.json()["situacao"] == "livre"
    r = client.post("/api/contabil/despesas", data={"empresa_id": eid, "tipo": "livre", "data": "2026-11-15", "historico": "X",
                                                     "conta_id": _conta(2), "valor": "1"})
    assert r.status_code == 400
