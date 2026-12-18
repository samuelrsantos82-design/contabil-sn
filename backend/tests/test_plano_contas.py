"""v0.21.0: Contábil > Plano de Contas."""
import io
from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook

from tests.test_api import login

PLANILHA_SAMUEL = Path(__file__).parent / "plano_contas_samuel.xlsx"


def _padrao(client):
    planos = client.get("/api/planos-contas").json()
    assert len(planos) == 1
    return planos[0]


def _lancar(client, conta_id, contrapartida_id):
    from app.db import _Session, get_engine
    from app.models import Empresa, LancamentoContabil
    get_engine()
    with _Session() as db:
        e = Empresa(cnpj="11222333000181", razao_social="X")
        db.add(e)
        db.flush()
        db.add(LancamentoContabil(empresa_id=e.id, data=date(2026, 1, 5), conta_debito_id=conta_id,
                                  conta_credito_id=contrapartida_id, valor=Decimal("10")))
        db.commit()


def test_plano_padrao_com_as_contas_do_samuel(client):
    login(client)
    p = _padrao(client)
    assert p["codigo"] == "1" and p["contas"] == 82
    contas = client.get(f"/api/planos-contas/{p['id']}/contas").json()["contas"]
    por = {c["classificacao"]: c for c in contas}
    assert por["1.1"]["nome"] == "ATIVO CIRCULANTE" and por["1.1"]["tipo"] == "S" and por["1.1"]["codigo"] is None
    assert por["1.1.1.01"]["codigo"] == 1 and por["1.1.1.01"]["tipo"] == "A"
    assert por["3.2.4.01"]["codigo"] == 49
    assert por["2.3.1.02"]["natureza"] == "D"
    assert [c["classificacao"] for c in contas][:4] == ["1", "1.1", "1.1.1", "1.1.1.01"]


def test_criar_alterar_excluir_conta(client):
    login(client)
    pid = _padrao(client)["id"]
    r = client.post(f"/api/planos-contas/{pid}/contas", json={"classificacao": "1.1.1.04", "nome": "Caixa Filial", "tipo": "A", "natureza": "D"})
    assert r.status_code == 200, r.text
    nova = r.json()
    assert nova["codigo"] == 50  # próximo código reduzido
    # conta superior precisa existir e ser sintética
    assert client.post(f"/api/planos-contas/{pid}/contas", json={"classificacao": "9.1", "nome": "X"}).status_code == 400
    assert client.post(f"/api/planos-contas/{pid}/contas", json={"classificacao": "1.1.1.01.1", "nome": "X"}).status_code == 400
    # código reduzido repetido
    assert client.post(f"/api/planos-contas/{pid}/contas", json={"classificacao": "1.1.1.05", "nome": "X", "codigo": 1}).status_code == 400
    r = client.put(f"/api/planos-contas/{pid}/contas/{nova['id']}", json={"classificacao": "1.1.1.04", "nome": "Caixa da Filial", "codigo": 77, "tipo": "A", "natureza": "D"})
    assert r.status_code == 200 and r.json()["codigo"] == 77
    # sintética com subcontas não sai
    contas = client.get(f"/api/planos-contas/{pid}/contas").json()["contas"]
    sint = next(c for c in contas if c["classificacao"] == "1.1.1")
    assert sint["subcontas"] == 4
    assert client.delete(f"/api/planos-contas/{pid}/contas/{sint['id']}").status_code == 400
    assert client.delete(f"/api/planos-contas/{pid}/contas/{nova['id']}").status_code == 200


def test_nao_exclui_conta_com_lancamento(client):
    login(client)
    pid = _padrao(client)["id"]
    contas = client.get(f"/api/planos-contas/{pid}/contas").json()["contas"]
    caixa = next(c for c in contas if c["classificacao"] == "1.1.1.01")
    bancos = next(c for c in contas if c["classificacao"] == "1.1.1.02")
    capital = next(c for c in contas if c["classificacao"] == "2.3.1.01")
    _lancar(client, caixa["id"], capital["id"])
    r = client.delete(f"/api/planos-contas/{pid}/contas/{caixa['id']}")
    assert r.status_code == 400 and "lançamentos" in r.json()["detail"]
    assert client.delete(f"/api/planos-contas/{pid}/contas/{bancos['id']}").status_code == 200
    contas = client.get(f"/api/planos-contas/{pid}/contas").json()["contas"]
    assert next(c for c in contas if c["classificacao"] == "1.1.1.01")["lancamentos"] == 1
    # nem o plano inteiro
    assert client.delete(f"/api/planos-contas/{pid}").status_code == 400


def test_planos_codigo_nome_copiar_e_excluir(client):
    login(client)
    pid = _padrao(client)["id"]
    r = client.post("/api/planos-contas", json={"codigo": "2", "nome": "Plano Comércio", "copiar_de": pid})
    assert r.status_code == 200 and r.json()["contas"] == 82
    novo = r.json()["id"]
    assert client.post("/api/planos-contas", json={"codigo": "2", "nome": "Outro"}).status_code == 400
    r = client.put(f"/api/planos-contas/{novo}", json={"codigo": "COM", "nome": "Plano Comércio e Serviços"})
    assert r.status_code == 200 and r.json()["codigo"] == "COM"
    assert client.delete(f"/api/planos-contas/{novo}").status_code == 200
    assert len(client.get("/api/planos-contas").json()) == 1


def test_empresa_usa_plano_de_contas(client):
    login(client)
    pid = _padrao(client)["id"]
    r = client.post("/api/empresas", json={"competencia_inicio": "2025-01", "cnpj": "11.222.333/0001-81", "razao_social": "Empresa"})
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["plano_contas_id"] == pid and e["plano_contas"]["codigo"] == "1"  # único plano vem por padrão
    outro = client.post("/api/planos-contas", json={"codigo": "2", "nome": "Outro"}).json()["id"]
    r = client.put(f"/api/empresas/{e['id']}", json={"cnpj": e["cnpj"], "razao_social": "Empresa", "plano_contas_id": outro})
    assert r.json()["plano_contas_id"] == outro
    # sem o campo no pedido, não muda
    r = client.put(f"/api/empresas/{e['id']}", json={"cnpj": e["cnpj"], "razao_social": "Empresa"})
    assert r.json()["plano_contas_id"] == outro
    # plano em uso não sai
    assert client.delete(f"/api/planos-contas/{outro}").status_code == 400
    assert client.put(f"/api/empresas/{e['id']}", json={"cnpj": e["cnpj"], "razao_social": "Empresa", "plano_contas_id": 999}).status_code == 400


def test_exportar_e_importar_excel(client):
    login(client)
    pid = _padrao(client)["id"]
    r = client.get(f"/api/planos-contas/{pid}/excel")
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [c.value for c in ws[2]] == ["Classificação", "Código reduzido", "Descrição", "Tipo", "Natureza"]
    assert ws["A3"].value == "1" and ws["A6"].value == "1.1.1.01" and ws["B6"].value == 1
    # reimporta o próprio arquivo: nada muda
    arq = {"arquivo": ("plano.xlsx", r.content, "application/octet-stream")}
    r2 = client.post(f"/api/planos-contas/{pid}/importar", files=arq)
    assert r2.status_code == 200, r2.text
    assert r2.json() == {"lidas": 82, "novas": 0, "alteradas": 0}
    # planilha com conta nova e uma alterada
    wb = Workbook()
    s = wb.active
    s.append(["Classificação", "Código Reduzido", "Descrição da Conta", "Tipo", "Natureza"])
    s.append(["1.1.1.01", 1, "Caixa Geral", "Analítica", "Devedora"])
    s.append(["1.1.1.09", None, "Caixa Pequeno", "Analítica", None])
    buf = io.BytesIO()
    wb.save(buf)
    r3 = client.post(f"/api/planos-contas/{pid}/importar", files={"arquivo": ("p.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r3.json() == {"lidas": 2, "novas": 1, "alteradas": 1}
    contas = {c["classificacao"]: c for c in client.get(f"/api/planos-contas/{pid}/contas").json()["contas"]}
    assert contas["1.1.1.09"]["codigo"] == 50 and contas["1.1.1.09"]["natureza"] == "D"


def test_importar_planilha_com_classificacao_virada_data(client):
    """A planilha do Samuel tem 1.1 e 1.1.1 que o Excel transformou em datas."""
    login(client)
    arq = {"arquivo": ("plano.xlsx", PLANILHA_SAMUEL.read_bytes(), "application/octet-stream")}
    r = client.post("/api/planos-contas/importar-novo", data={"codigo": "S1", "nome": "Plano Samuel"}, files=arq)
    assert r.status_code == 200, r.text
    assert r.json()["novas"] == 82
    pid = r.json()["plano"]["id"]
    contas = {c["classificacao"]: c for c in client.get(f"/api/planos-contas/{pid}/contas").json()["contas"]}
    assert contas["1.1"]["nome"] == "ATIVO CIRCULANTE"
    assert contas["2.1.5"]["nome"] == "Obrigações com Sócios"
    assert contas["3.2.4.01"]["codigo"] == 49


def test_importar_rejeita_sem_conta_superior(client):
    login(client)
    pid = _padrao(client)["id"]
    wb = Workbook()
    s = wb.active
    s.append(["Classificação", "Descrição"])
    s.append(["7.1.01", "Órfã"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post(f"/api/planos-contas/{pid}/importar", files={"arquivo": ("p.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 400 and "7.1" in r.json()["detail"]
