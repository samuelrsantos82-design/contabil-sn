import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import ConfigIntegra, Empresa, NotaFiscal, utc
from ..security import decifra, usuario_atual
from ..services.nfse_adn import ErroADN, baixar_com_certificado, diagnosticar
from ..services.nfse_parser import chave_cancelada, ler_nfse
from ..services import ctribnac as ctrib
from ..services import servicos as svc
from ..services.tomadores import registrar, registrar_da_nota

router = APIRouter(prefix="/api", tags=["notas"], dependencies=[Depends(usuario_atual)])


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def gravar_xml(db: Session, e: Empresa, xml: str, nsu: int | None = None) -> str:
    """Grava uma NFS-e ou aplica um evento de cancelamento. Devolve o que aconteceu."""
    cancel = chave_cancelada(xml)
    if cancel:
        n = db.scalar(select(NotaFiscal).where(NotaFiscal.empresa_id == e.id, NotaFiscal.chave_acesso == cancel))
        if n:
            n.cancelada = True
            return "cancelada"
        return "ignorado"
    try:
        d = ler_nfse(xml)
    except ValueError:
        return "ignorado"
    if d.prestador_doc == e.cnpj:
        tipo = "emitida"
    elif d.tomador_doc == e.cnpj:
        tipo = "recebida"
    else:
        return "ignorado"
    existe = db.scalar(select(NotaFiscal).where(NotaFiscal.empresa_id == e.id,
                                                NotaFiscal.chave_acesso == d.chave_acesso))
    if existe:
        return "repetida"
    n = NotaFiscal(empresa_id=e.id, nsu=nsu, tipo=tipo, xml=xml, **d.__dict__)
    db.add(n)
    registrar_da_nota(db, n)
    svc.registrar_da_nota(db, n)  # v0.18.0: cadastro automático do serviço
    return "nova"


def _certificado_busca(db: Session, e: Empresa):
    """Certificado usado na busca: o da própria empresa, se houver; senão o do
    escritório (que precisa de procuração do cliente)."""
    cert = e.certificado
    if cert is None:
        cfg = db.scalar(select(ConfigIntegra))
        cert = cfg.certificado if cfg else None
    if cert is None:
        raise HTTPException(400, "Cadastre o certificado do escritório em Configurações > Escritório")
    if utc(cert.validade) < datetime.now(timezone.utc):
        raise HTTPException(400, f"O certificado {cert.descricao} está vencido")
    return cert


@router.post("/empresas/{eid}/importar-nfse")
def importar_portal(eid: int, db: Session = Depends(get_db)):
    """Busca no Portal Nacional (ADN) todos os documentos novos desde o último NSU."""
    e = _empresa(db, eid)

    def marca(status: str, erro: str | None = None):
        e.importacao_status, e.importacao_erro = status, erro
        e.importacao_em = datetime.now(timezone.utc)
        db.commit()

    try:
        cert = _certificado_busca(db, e)
    except HTTPException as ex:
        marca("erro", ex.detail)
        raise
    marca("executando")
    try:
        docs, ultimo, _modo = baixar_com_certificado(
            decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode(), e.cnpj, e.ultimo_nsu,
            get_settings().ambiente, cert.documento)
    except ErroADN as ex:
        marca("erro", str(ex))
        raise HTTPException(502, str(ex))
    except Exception as ex:  # noqa: BLE001 - mostramos a mensagem ao usuário
        marca("erro", f"Não foi possível consultar o Portal Nacional: {ex}")
        raise HTTPException(502, f"Não foi possível consultar o Portal Nacional: {ex}")
    e.importacao_status, e.importacao_erro = "ok", None
    resumo = {"nova": 0, "repetida": 0, "cancelada": 0, "ignorado": 0}
    for d in sorted(docs, key=lambda x: x.nsu):
        resumo[gravar_xml(db, e, d.xml, d.nsu)] += 1
    e.ultimo_nsu = ultimo
    e.ultima_importacao = datetime.now(timezone.utc)
    db.commit()
    return {"documentos": len(docs), "ultimo_nsu": ultimo, **resumo}


@router.post("/empresas/{eid}/testar-portal")
def testar_portal(eid: int, db: Session = Depends(get_db)):
    """Testa a conexão com o Portal Nacional para esta empresa, sem gravar nada."""
    e = _empresa(db, eid)
    cert = _certificado_busca(db, e)
    tent = diagnosticar(decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode(), e.cnpj,
                        get_settings().ambiente, cert.documento)
    return {
        "empresa": e.cnpj,
        "certificado": {"descricao": cert.descricao, "titular": cert.titular, "documento": cert.documento},
        "usa_procuracao": bool(cert.documento) and cert.documento[:8] != e.cnpj[:8],
        "ambiente": get_settings().ambiente,
        "tentativas": tent,
    }


@router.post("/empresas/{eid}/importar-xml")
async def importar_arquivos(eid: int, arquivos: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Importa XMLs de NFS-e enviados manualmente (arquivos .xml ou .zip)."""
    e = _empresa(db, eid) if eid else None  # 0 = descobre a empresa pelo CNPJ da nota
    resumo = {"nova": 0, "repetida": 0, "cancelada": 0, "ignorado": 0}

    def grava(xml: str) -> str:
        if e is not None:
            return gravar_xml(db, e, xml)
        res = "ignorado"
        for emp in db.scalars(select(Empresa)):
            r = gravar_xml(db, emp, xml)
            if r != "ignorado":
                res = r
        return res

    for arq in arquivos:
        conteudo = await arq.read()
        if (arq.filename or "").lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
                for nome in z.namelist():
                    if nome.lower().endswith(".xml") and z.getinfo(nome).file_size < 5_000_000:
                        resumo[grava(z.read(nome).decode("utf-8", "ignore"))] += 1
        else:
            resumo[grava(conteudo.decode("utf-8", "ignore"))] += 1
    db.commit()
    return resumo


def _publica(n: NotaFiscal, oficiais: dict[str, str] | None = None):
    """v0.19.1: descricao_servico mostra a descrição oficial da tabela cTribNac pelo código da nota;
    o texto digitado na NFS-e fica em descricao_nf."""
    oficial = (oficiais or {}).get(ctrib.normalizar(n.codigo_servico) or "")
    return {c: getattr(n, c) for c in ("id", "chave_acesso", "tipo", "numero", "data_emissao", "competencia",
                                       "prestador_doc", "prestador_nome", "tomador_doc", "tomador_nome",
                                       "codigo_servico", "descricao_servico", "valor_servico", "valor_iss",
                                       "iss_retido", "valor_liquido", "cancelada", "anexo")} | {
        "manual": n.chave_acesso.startswith(PREFIXO_MANUAL),
        "descricao_nf": n.descricao_servico, "descricao_oficial": bool(oficial)} | (
        {"descricao_servico": oficial} if oficial else {})


class _AnexosTela:
    """v0.18.0: anexo do Simples que cada nota segue pela regra da empresa (só para mostrar;
    o Fator R do mês é decidido na apuração)."""

    def __init__(self, db: Session):
        self.db = db
        self.servicos = svc.mapa(db)
        self.rvs: dict[int, svc.Resolvedor] = {}

    def __call__(self, n: NotaFiscal) -> dict:
        if n.tipo != "emitida":
            return {}
        rv = self.rvs.get(n.empresa_id)
        if rv is None:
            rv = self.rvs[n.empresa_id] = svc.Resolvedor(self.db, n.empresa, servicos=self.servicos)
        a = rv.da_nota(n)
        exibe = "III ou V (Fator R)" if a.fator_r else f"Anexo {a.anexo}"
        return {"anexo_exibe": exibe, "anexo_origem": a.origem,
                "anexo_regra": "servico" if rv.por_servico else "padrao",
                "servico_codigo": a.servico.codigo if a.servico else None}


def _filtradas(db: Session, eid: int, competencia: str | None, tipo: str | None, inicio: str | None, fim: str | None,
               empresas: str | None = None) -> list[NotaFiscal]:
    """Notas da tela. v0.17.6: com data início/fim filtra pela data de emissão (dia no horário de Brasília)
    e ignora a competência; empresas = lista de ids (filtro do menu lateral) quando eid = 0."""
    from datetime import timedelta
    q = select(NotaFiscal)
    if eid:  # 0 = todas as empresas
        q = q.where(NotaFiscal.empresa_id == eid)
    elif empresas:
        ids = [int(x) for x in empresas.split(",") if x.strip().isdigit()]
        q = q.where(NotaFiscal.empresa_id.in_(ids))
    if inicio or fim:
        try:
            ini = date.fromisoformat(inicio) if inicio else None
            fi = date.fromisoformat(fim) if fim else None
        except ValueError:
            raise HTTPException(400, "Datas no formato AAAA-MM-DD")
        if ini and fi and ini > fi:
            raise HTTPException(400, "A data início deve ser antes da data fim")
        # a data de emissão fica gravada com o horário do XML (Brasília), sem fuso
        if ini:
            q = q.where(NotaFiscal.data_emissao >= datetime(ini.year, ini.month, ini.day))
        if fi:
            d = fi + timedelta(days=1)
            q = q.where(NotaFiscal.data_emissao < datetime(d.year, d.month, d.day))
    elif competencia:
        ano, mes = map(int, competencia.split("-"))
        q = q.where(extract("year", NotaFiscal.competencia) == ano, extract("month", NotaFiscal.competencia) == mes)
    if tipo:
        q = q.where(NotaFiscal.tipo == tipo)
    return list(db.scalars(q.order_by(NotaFiscal.data_emissao.desc())))


@router.get("/empresas/{eid}/notas")
def listar(eid: int, competencia: str | None = None, tipo: str | None = None, inicio: str | None = None,
           fim: str | None = None, empresas: str | None = None, db: Session = Depends(get_db)):
    notas = _filtradas(db, eid, competencia, tipo, inicio, fim, empresas)
    validas = [n for n in notas if not n.cancelada]
    anexos = _AnexosTela(db)
    oficiais = ctrib.mapa(db)
    return {
        "notas": [_publica(n, oficiais) | anexos(n) | ({"empresa_id": n.empresa_id, "empresa_nome": n.empresa.razao_social}
                                             if not eid else {}) for n in notas],
        "totais": {
            "quantidade": len(notas),
            "canceladas": len(notas) - len(validas),
            "valor_servico": str(sum((n.valor_servico for n in validas), Decimal(0))),
            "valor_iss": str(sum((n.valor_iss for n in validas), Decimal(0))),
        },
    }


@router.get("/empresas/{eid}/notas/exportar")
def exportar(eid: int, competencia: str | None = None, tipo: str | None = None, inicio: str | None = None,
             fim: str | None = None, empresas: str | None = None, db: Session = Depends(get_db)):
    """v0.17.6: a tabela de notas da tela em Excel."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    notas = _filtradas(db, eid, competencia, tipo, inicio, fim, empresas)
    wb = Workbook()
    ws = wb.active
    ws.title = "Notas"
    recebida = tipo == "recebida"
    cab = ["Empresa", "CNPJ da empresa", "Nº", "Emissão", "Competência", "Prestador" if recebida else "Tomador",
           "CPF/CNPJ", "Código do serviço", "Serviço", "Valor do serviço", "ISS", "ISS retido", "Valor líquido",
           "Anexo", "Situação", "Chave de acesso"]
    ws.append(cab)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="4C1D95")
    anexos = _AnexosTela(db)
    oficiais = ctrib.mapa(db)
    for n in notas:
        emi = n.data_emissao.replace(tzinfo=None) if n.data_emissao else None  # horário do XML (Brasília)
        ws.append([n.empresa.razao_social, n.empresa.cnpj, n.numero, emi, n.competencia.strftime("%m/%Y") if n.competencia else None,
                   n.prestador_nome if recebida else n.tomador_nome, n.prestador_doc if recebida else n.tomador_doc,
                   n.codigo_servico, oficiais.get(ctrib.normalizar(n.codigo_servico) or "") or n.descricao_servico, float(n.valor_servico), float(n.valor_iss), "Sim" if n.iss_retido else "Não",
                   float(n.valor_liquido), anexos(n).get("anexo_exibe", ""), "Cancelada" if n.cancelada else "Normal", n.chave_acesso])
        ws.cell(ws.max_row, 4).number_format = "dd/mm/yyyy hh:mm"
        for col in (10, 11, 13):
            ws.cell(ws.max_row, col).number_format = "#,##0.00"
    for col, larg in zip("ABCDEFGHIJKLMNOP", [36, 18, 10, 17, 12, 36, 18, 12, 50, 15, 12, 10, 15, 9, 11, 52]):
        ws.column_dimensions[col].width = larg
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="notas_fiscais.xlsx"'})


@router.get("/empresas/{eid}/notas/lote-xml")
def lote_xml(eid: int, competencia: str | None = None, tipo: str | None = None, inicio: str | None = None,
             fim: str | None = None, empresas: str | None = None, ids: str | None = None, db: Session = Depends(get_db)):
    """v0.17.6: XML de todas as notas da tela num ZIP (uma pasta por empresa quando há mais de uma)."""
    notas = [n for n in _filtradas(db, eid, competencia, tipo, inicio, fim, empresas)
             if not n.chave_acesso.startswith(PREFIXO_MANUAL)]
    if ids:
        quero = {int(x) for x in ids.split(",") if x.strip().isdigit()}
        notas = [n for n in notas if n.id in quero]
    if not notas:
        raise HTTPException(404, "Nenhuma nota com XML neste filtro")
    varias = len({n.empresa_id for n in notas}) > 1
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in notas:
            pasta = f"{n.empresa.codigo or n.empresa_id} - {n.empresa.razao_social}"[:80].replace("/", "-") + "/" if varias else ""
            z.writestr(f"{pasta}NFSe_{n.numero or n.id}_{n.chave_acesso}.xml", n.xml)
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="notas_xml.zip"'})


@router.get("/empresas/{eid}/competencias")
def competencias(eid: int, db: Session = Depends(get_db)):
    """Meses que têm notas, para preencher os filtros."""
    q = select(NotaFiscal.competencia)
    if eid:  # 0 = todas as empresas
        q = q.where(NotaFiscal.empresa_id == eid)
    linhas = db.execute(q.distinct())
    meses = sorted({c.strftime("%Y-%m") for (c,) in linhas if c}, reverse=True)
    return meses


class AlteraNota(BaseModel):
    anexo: str | None = None


@router.patch("/notas/{nid}")
def alterar_nota(nid: int, dados: AlteraNota, db: Session = Depends(get_db)):
    n = db.get(NotaFiscal, nid)
    if not n:
        raise HTTPException(404, "Nota não encontrada")
    if dados.anexo not in (None, "I", "II", "III", "IV", "V"):
        raise HTTPException(400, "Anexo inválido")
    n.anexo = dados.anexo
    db.commit()
    return _publica(n, ctrib.mapa(db)) | _AnexosTela(db)(n)


@router.get("/notas/{nid}/xml")
def baixar_xml(nid: int, db: Session = Depends(get_db)):
    n = db.get(NotaFiscal, nid)
    if not n:
        raise HTTPException(404, "Nota não encontrada")
    if n.chave_acesso.startswith(PREFIXO_MANUAL):
        raise HTTPException(404, "Nota lançada manualmente: não tem XML")
    return Response(n.xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="NFSe_{n.chave_acesso}.xml"'})


@router.get("/notas/{nid}/pdf")
def baixar_pdf(nid: int, db: Session = Depends(get_db)):
    """v0.17.6: PDF (espelho) da nota, gerado a partir dos dados guardados."""
    from ..services.nfse_pdf import pdf_nfse
    n = db.get(NotaFiscal, nid)
    if not n:
        raise HTTPException(404, "Nota não encontrada")
    return Response(pdf_nfse(n), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="NFSe_{n.numero or n.id}.pdf"'})


# ---- Lançamento manual (colar da planilha) ----
PREFIXO_MANUAL = "MANUAL-"
COLUNAS_MANUAIS = ["Número da NF", "Data de emissão", "CNPJ do tomador", "Serviço", "Valor"]


def _doc_valido(doc: str) -> bool:
    from .contadores import cpf_valido
    from .empresas import cnpj_valido
    return cnpj_valido(doc) if len(doc) == 14 else cpf_valido(doc) if len(doc) == 11 else False


def _data_br(v: str) -> date:
    import re
    v = v.strip()
    if re.fullmatch(r"\d{4,5}(\.0+)?", v):  # data serial do Excel
        from datetime import timedelta
        return date(1899, 12, 30) + timedelta(days=int(float(v)))
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(v.split(" ")[0], fmt).date()
        except ValueError:
            continue
    raise ValueError("data inválida (use dd/mm/aaaa)")


def _valor_br(v: str) -> Decimal:
    import re
    from decimal import InvalidOperation
    t = re.sub(r"[R$\s]", "", v)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    try:
        d = Decimal(t)
    except InvalidOperation:
        raise ValueError("valor inválido")
    if d <= 0:
        raise ValueError("valor deve ser maior que zero")
    return d.quantize(Decimal("0.01"))


def validar_linhas(db: Session, e: Empresa, texto: str) -> list[dict]:
    """Lê o texto colado (colunas separadas por TAB ou ;) e valida cada linha."""
    import re
    existentes = {n for (n,) in db.execute(select(NotaFiscal.numero).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida"))}
    nomes = dict(db.execute(select(NotaFiscal.tomador_doc, NotaFiscal.tomador_nome).where(
        NotaFiscal.tomador_nome.is_not(None))).all())
    from ..models import Tomador
    nomes |= {d: n for d, n in db.execute(select(Tomador.documento, Tomador.nome)).all() if n != d}
    linhas, vistos = [], set()
    for i, bruta in enumerate(texto.replace("\r", "").split("\n"), start=1):
        if not bruta.strip():
            continue
        cols = [c.strip() for c in (bruta.split("\t") if "\t" in bruta else bruta.split(";"))]
        if i == 1 and not re.search(r"\d", cols[0] or "") and len(cols) >= 3:
            continue  # cabeçalho
        erros = []
        cols += [""] * (5 - len(cols))
        numero = re.sub(r"\s", "", cols[0])
        if not numero:
            erros.append("número da nota vazio")
        elif not re.fullmatch(r"\d{1,15}", numero):
            erros.append("número da nota deve ter só dígitos")
        else:
            numero = str(int(numero))
            if numero in existentes:
                erros.append("nota já existe no sistema")
            elif numero in vistos:
                erros.append("número repetido na planilha")
            vistos.add(numero)
        emissao = None
        try:
            emissao = _data_br(cols[1])
            if emissao > date.today():
                erros.append("data de emissão no futuro")
            elif emissao.year < 2000:
                erros.append("data de emissão inválida")
        except ValueError as ex:
            erros.append(str(ex))
        doc = re.sub(r"\D", "", cols[2])
        if doc and len(doc) in (13, 10):  # zero à esquerda perdido no Excel
            doc = doc.zfill(14 if len(doc) == 13 else 11)
        if not doc:
            erros.append("CNPJ do tomador vazio")
        elif not _doc_valido(doc):
            erros.append("CNPJ/CPF do tomador inválido")
        servico = " ".join(cols[3].split())
        if not servico:
            erros.append("descrição do serviço vazia")
        valor = None
        try:
            valor = _valor_br(cols[4])
        except ValueError as ex:
            erros.append(str(ex))
        linhas.append({"linha": i, "numero": numero, "data_emissao": emissao.isoformat() if emissao else cols[1],
                       "tomador_doc": doc or cols[2], "tomador_nome": nomes.get(doc), "servico": servico,
                       "valor": str(valor) if valor is not None else cols[4], "erros": erros, "ok": not erros})
    return linhas


class TextoManual(BaseModel):
    texto: str


@router.post("/empresas/{eid}/notas-manuais/validar")
def validar_manual(eid: int, dados: TextoManual, db: Session = Depends(get_db)):
    e = _empresa(db, eid)
    linhas = validar_linhas(db, e, dados.texto)
    if not linhas:
        raise HTTPException(400, "Nenhuma linha encontrada. Copie as linhas da planilha e cole no campo.")
    ok = [x for x in linhas if x["ok"]]
    return {"linhas": linhas, "validas": len(ok), "com_erro": len(linhas) - len(ok),
            "total": str(sum((Decimal(x["valor"]) for x in ok), Decimal(0)))}


@router.post("/empresas/{eid}/notas-manuais")
def importar_manual(eid: int, dados: TextoManual, db: Session = Depends(get_db)):
    """Valida de novo e grava só se todas as linhas estiverem corretas."""
    e = _empresa(db, eid)
    linhas = validar_linhas(db, e, dados.texto)
    erradas = [x for x in linhas if not x["ok"]]
    if not linhas:
        raise HTTPException(400, "Nenhuma linha para importar")
    if erradas:
        raise HTTPException(400, f"{len(erradas)} linha(s) com erro. Corrija antes de importar.")
    for x in linhas:
        emissao = date.fromisoformat(x["data_emissao"])
        v = Decimal(x["valor"])
        db.add(NotaFiscal(
            empresa_id=e.id, chave_acesso=f"{PREFIXO_MANUAL}{e.cnpj}-{x['numero']}", tipo="emitida",
            numero=x["numero"], data_emissao=datetime(emissao.year, emissao.month, emissao.day, 12, tzinfo=timezone.utc),
            competencia=emissao, prestador_doc=e.cnpj, prestador_nome=e.razao_social,
            tomador_doc=x["tomador_doc"], tomador_nome=x["tomador_nome"], descricao_servico=x["servico"],
            valor_servico=v, valor_iss=Decimal(0), iss_retido=False, valor_liquido=v, xml=""))
        registrar(db, x["tomador_doc"], x["tomador_nome"])
    db.commit()
    return {"importadas": len(linhas), "total": str(sum((Decimal(x["valor"]) for x in linhas), Decimal(0)))}


@router.delete("/notas/{nid}")
def excluir_manual(nid: int, db: Session = Depends(get_db)):
    n = db.get(NotaFiscal, nid)
    if not n:
        raise HTTPException(404, "Nota não encontrada")
    if not n.chave_acesso.startswith(PREFIXO_MANUAL):
        raise HTTPException(400, "Só notas lançadas manualmente podem ser excluídas")
    db.delete(n)
    db.commit()
    return {"ok": True}
