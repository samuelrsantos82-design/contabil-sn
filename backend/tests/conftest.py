import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(request, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTABIL_DATA_DIR", str(tmp_path))
    # Os testes cobrem o sistema com login; o modo sem login tem teste próprio
    monkeypatch.setenv("CONTABIL_LOGIN", getattr(request, "param", "true"))
    # O agendador da Apuração automática não roda nos testes (eles chamam o robô direto)
    monkeypatch.setenv("CONTABIL_AGENDADOR", "false")
    from app import db
    from app.config import get_settings
    get_settings.cache_clear()
    db.reset_engine()
    from app.main import app
    with TestClient(app) as c:
        yield c
    db.reset_engine()
    get_settings.cache_clear()


NFSE_XML = """<?xml version="1.0" encoding="utf-8"?>
<NFSe versao="1.00" xmlns="http://www.sped.fazenda.gov.br/nfse">
 <infNFSe Id="NFS35503082211222333000181000000000000125010000000000000001">
  <xLocEmi>São Paulo</xLocEmi><nNFSe>{numero}</nNFSe><cLocIncid>3550308</cLocIncid>
  <dhProc>{comp}-10T10:00:00-03:00</dhProc>
  <emit><CNPJ>{prest}</CNPJ><xNome>PRESTADORA LTDA</xNome></emit>
  <valores><vBC>{valor}</vBC><vISSQN>{iss}</vISSQN><vLiq>{valor}</vLiq></valores>
  <DPS versao="1.00"><infDPS Id="DPS1">
   <dhEmi>{comp}-10T09:00:00-03:00</dhEmi><dCompet>{comp}-10</dCompet>
   <prest><CNPJ>{prest}</CNPJ></prest>
   <toma><CNPJ>{toma}</CNPJ><xNome>CLIENTE SA</xNome></toma>
   <serv><cServ><cTribNac>010101</cTribNac><xDescServ>Consultoria</xDescServ></cServ></serv>
   <valores><vServPrest><vServ>{valor}</vServ></vServPrest>
    <trib><tribMun><tribISSQN>1</tribISSQN><tpRetISSQN>{ret}</tpRetISSQN></tribMun></trib></valores>
  </infDPS></DPS>
 </infNFSe>
</NFSe>"""


def nfse(chave="1", numero="1", comp="2026-10", prest="11222333000181", toma="45997418000153",
         valor="1000.00", iss="20.00", ret="1"):
    return NFSE_XML.format(numero=numero, comp=comp, prest=prest, toma=toma, valor=valor, iss=iss,
                           ret=ret).replace("0000000000000001\"", chave.zfill(16) + "\"")
