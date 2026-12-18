"""Cadastros do Trabalhista (rubricas e lotações) e importação de eventos do e-Social."""
import io
import zipfile
from datetime import date
from decimal import Decimal

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Empresa, EsocialEvento, EsocialLotacao, EsocialRubrica
from . import configuracoes

INICIO_PADRAO = date(2021, 5, 1)  # início do e-Social simplificado (S-1.0)

RUBRICAS_PADRAO = [
    # codigo, descrição, natRubr, tpRubr, codIncCP, codIncIRRF, codIncFGTS, papel
    ("100", "Pró-labore", "3508", 1, "11", "11", "00", "pro_labore"),
    ("900", "INSS sobre pró-labore", "9201", 2, "31", "41", "00", "inss"),
    ("901", "IRRF sobre pró-labore", "9203", 2, "00", "31", "00", "irrf"),
]
PAPEIS = {"pro_labore": "Pró-labore", "inss": "INSS do pró-labore", "irrf": "IRRF"}


def garantir_rubricas_padrao(db: Session):
    """Cria as rubricas do pró-labore uma única vez (se o usuário apagar, não voltam)."""
    if configuracoes.ler(db, "esocial_rubricas_padrao") == "1":
        return
    if not db.scalar(select(EsocialRubrica.id).limit(1)):
        for cod, desc, nat, tp, cp, ir, fg, papel in RUBRICAS_PADRAO:
            db.add(EsocialRubrica(codigo=cod, tabela="CONTSN", descricao=desc, natureza=nat, tipo=tp, inc_cp=cp,
                                  inc_irrf=ir, inc_fgts=fg, papel=papel, inicio_validade=INICIO_PADRAO))
    configuracoes.gravar(db, "esocial_rubricas_padrao", "1")


# ---------- importação de eventos (XML/ZIP) ----------
EVENTOS_IMPORTAVEIS = {"evtInfoEmpregador": "S-1000", "evtTabEstab": "S-1005", "evtTabRubrica": "S-1010",
                       "evtTabLotacao": "S-1020", "evtTSVInicio": "S-2300", "evtTSVAltContr": "S-2306"}


def _t(el, caminho: str) -> str | None:
    """Texto do primeiro elemento do caminho (nomes locais separados por /)."""
    atual = [el]
    for parte in caminho.split("/"):
        atual = [f for a in atual for f in a if isinstance(f.tag, str) and etree.QName(f).localname == parte]
        if not atual:
            return None
    return (atual[0].text or "").strip() or None


def _filho(el, nome):
    return next((f for f in el.iter() if isinstance(f.tag, str) and etree.QName(f).localname == nome), None)


def _mes(v: str | None) -> date | None:
    try:
        return date(int(v[:4]), int(v[5:7]), 1) if v else None
    except (ValueError, TypeError):
        return None


def arquivos_xml(nome: str, conteudo: bytes) -> list[tuple[str, bytes]]:
    """Aceita um .xml ou um .zip com vários XML (ex.: download de eventos do portal)."""
    if conteudo[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            return [(n, z.read(n)) for n in z.namelist() if n.lower().endswith(".xml")]
    return [(nome, conteudo)]


def eventos_do_xml(conteudo: bytes) -> list:
    """Elementos de evento (evtTabRubrica etc.) presentes no arquivo, em qualquer profundidade."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    raiz = etree.fromstring(conteudo, parser)
    return [el for el in raiz.iter() if isinstance(el.tag, str) and etree.QName(el).localname in EVENTOS_IMPORTAVEIS]


def importar_eventos(db: Session, arquivos: list[tuple[str, bytes]], empresa_id: int | None = None) -> dict:
    """Lê eventos do e-Social e copia os cadastros para o sistema. Devolve o resumo."""
    msgs: list[str] = []
    cont = {"S-1000": 0, "S-1005": 0, "S-1010": 0, "S-1020": 0, "S-2300": 0}
    empresas = list(db.scalars(select(Empresa)))
    for nome, conteudo in arquivos:
        try:
            evts = eventos_do_xml(conteudo)
        except etree.XMLSyntaxError:
            msgs.append(f"{nome}: não é um XML válido")
            continue
        if not evts:
            msgs.append(f"{nome}: nenhum evento S-1000, S-1005, S-1010, S-1020 ou S-2300")
        for evt in evts:
            tipo = EVENTOS_IMPORTAVEIS[etree.QName(evt).localname]
            nr = (_t(evt, "ideEmpregador/nrInsc") or "")[:8]
            alvo = [e for e in empresas if e.cnpj[:8] == nr and (empresa_id is None or e.id == empresa_id)]
            if not alvo:
                msgs.append(f"{tipo}: empregador {nr} não está cadastrado em Empresas")
                continue
            e = min(alvo, key=lambda x: (x.cnpj[8:12] != "0001", x.cnpj))  # a matriz primeiro
            ok = _aplicar(db, e, tipo, evt, msgs)
            if ok:
                cont[tipo] += 1
                db.add(EsocialEvento(empresa_id=e.id, tipo=tipo, referencia=ok[:60], descricao="Importado do e-Social",
                                     id_evento=(evt.get("Id") or "")[:36], situacao="importado",
                                     xml=etree.tostring(evt, encoding="unicode")))
    db.flush()
    return {"importados": cont, "mensagens": msgs}


def _aplicar(db: Session, e: Empresa, tipo: str, evt, msgs: list[str]) -> str | None:
    if tipo == "S-1000":
        cad = _filho(evt, "infoCadastro")
        if cad is None:
            return None
        e.esocial_ini_valid = _mes(_t(evt, "infoEmpregador/inclusao/idePeriodo/iniValid")
                                   or _t(evt, "infoEmpregador/alteracao/idePeriodo/iniValid")) or e.esocial_ini_valid
        e.esocial_class_trib = _t(cad, "classTrib") or e.esocial_class_trib
        e.esocial_ind_des_folha = int(_t(cad, "indDesFolha") or 0)
        e.esocial_ind_opt_reg_eletron = int(_t(cad, "indOptRegEletron") or 0)
        e.esocial_ind_porte = _t(cad, "indPorte") == "S"
        e.esocial_ind_coop = int(_t(cad, "indCoop") or 0)
        e.esocial_ind_constr = int(_t(cad, "indConstr") or 0)
        msgs.append(f"{e.razao_social}: dados do empregador (S-1000) copiados")
        return e.cnpj
    if tipo == "S-1005":
        est = _filho(evt, "ideEstab")
        if est is None or _t(est, "nrInsc") != e.cnpj:
            alvo = db.scalar(select(Empresa).where(Empresa.cnpj == (_t(est, "nrInsc") if est is not None else "")))
            if alvo is None:
                msgs.append(f"S-1005: estabelecimento {_t(est, 'nrInsc') if est is not None else '?'} não está cadastrado")
                return None
            e = alvo
        dados = _filho(evt, "dadosEstab")
        e.cnae_preponderante = _t(dados, "cnaePrep") or e.cnae_preponderante
        rat, fap = _t(dados, "aliqGilrat/aliqRat"), _t(dados, "aliqGilrat/fap")
        e.aliq_rat = int(rat) if rat else e.aliq_rat
        e.fap = Decimal(fap) if fap else e.fap
        e.esocial_ini_valid = e.esocial_ini_valid or _mes(_t(est, "iniValid"))
        msgs.append(f"{e.razao_social}: estabelecimento (S-1005) copiado")
        return e.cnpj
    if tipo == "S-1010":
        ide, dados = _filho(evt, "ideRubrica"), _filho(evt, "dadosRubrica")
        if ide is None or dados is None:
            return None
        cod, tab = _t(ide, "codRubr"), _t(ide, "ideTabRubr")
        r = db.scalar(select(EsocialRubrica).where(EsocialRubrica.codigo == cod, EsocialRubrica.tabela == tab))
        if r is None:
            r = EsocialRubrica(codigo=cod, tabela=tab, ativa=True)
            db.add(r)
        r.descricao = (_t(dados, "dscRubr") or cod)[:100]
        r.natureza = _t(dados, "natRubr") or "1000"
        r.tipo = int(_t(dados, "tpRubr") or 1)
        r.inc_cp, r.inc_irrf, r.inc_fgts = _t(dados, "codIncCP") or "00", _t(dados, "codIncIRRF") or "9", _t(dados, "codIncFGTS") or "00"
        r.observacao = _t(dados, "observacao")
        r.inicio_validade = _mes(_t(ide, "iniValid")) or INICIO_PADRAO
        if r.papel is None:
            papel = {"3508": "pro_labore", "9201": "inss", "9203": "irrf"}.get(r.natureza)
            db.flush()
            if papel and not db.scalar(select(EsocialRubrica.id).where(EsocialRubrica.papel == papel, EsocialRubrica.id != r.id)):
                r.papel = papel
        db.flush()
        return f"{tab}/{cod}"
    if tipo == "S-1020":
        ide, dados = _filho(evt, "ideLotacao"), _filho(evt, "dadosLotacao")
        if ide is None or dados is None:
            return None
        cod = _t(ide, "codLotacao")
        lot = db.scalar(select(EsocialLotacao).where(EsocialLotacao.empresa_id == e.id, EsocialLotacao.codigo == cod))
        if lot is None:
            lot = EsocialLotacao(empresa_id=e.id, codigo=cod, ativa=True)
            db.add(lot)
        lot.tipo = _t(dados, "tpLotacao") or "01"
        lot.fpas = _t(dados, "fpasLotacao/fpas") or "515"
        lot.cod_terceiros = _t(dados, "fpasLotacao/codTercs") or "0115"
        lot.inicio_validade = _mes(_t(ide, "iniValid")) or INICIO_PADRAO
        db.flush()
        msgs.append(f"{e.razao_social}: lotação {cod} (S-1020) copiada")
        return cod
    if tipo == "S-2300":
        return _aplicar_tsve(e, evt, msgs)
    return None


_RACA = {"1": "Branca", "2": "Preta", "3": "Parda", "4": "Amarela", "5": "Indígena", "6": "Não Informada"}
_EST_CIVIL = {"1": "Solteiro(a)", "2": "Casado(a)", "3": "Divorciado(a)"}
_GRAU = {"01": "Sem escolaridade", "02": "Ensino Fundamental incompleto", "03": "Ensino Fundamental incompleto",
         "04": "Ensino Fundamental incompleto", "05": "Ensino Fundamental completo", "06": "Ensino Médio incompleto",
         "07": "Ensino Médio completo", "08": "Ensino Superior incompleto", "09": "Ensino Superior completo",
         "10": "Pós-graduação / Especialização", "11": "Mestrado", "12": "Doutorado"}


def _aplicar_tsve(e: Empresa, evt, msgs: list[str]) -> str | None:
    from datetime import date as _d

    trab = _filho(evt, "trabalhador")
    info = _filho(evt, "infoTSVInicio")
    if trab is None or info is None:
        return None
    cpf = _t(trab, "cpfTrab")
    s = next((s for s in e.socios if s.cpf == cpf), None)
    if s is None:
        msgs.append(f"S-2300: CPF {cpf} ({_t(trab, 'nmTrab')}) não é sócio de {e.razao_social} no Quadro Societário. "
                    "Inclua o sócio e importe de novo.")
        return None
    s.sexo = _t(trab, "sexo") or s.sexo
    s.raca_cor = _RACA.get(_t(trab, "racaCor") or "", s.raca_cor)
    s.estado_civil = _EST_CIVIL.get(_t(trab, "estCiv") or "", s.estado_civil)
    s.grau_instrucao = _GRAU.get(_t(trab, "grauInstr") or "", s.grau_instrucao)
    s.nome_social = _t(trab, "nmSoc") or s.nome_social
    nasc = _t(trab, "nascimento/dtNascto")
    if nasc:
        s.data_nascimento = _d.fromisoformat(nasc)
    s.pais_nascimento = _t(trab, "nascimento/paisNascto") or s.pais_nascimento
    s.pais_nacionalidade = _t(trab, "nascimento/paisNac") or s.pais_nacionalidade
    br = _filho(trab, "brasil")
    if br is not None and not s.logradouro:
        s.logradouro, s.numero = _t(br, "dscLograd"), _t(br, "nrLograd")
        s.complemento, s.bairro = _t(br, "complemento"), _t(br, "bairro")
        s.cep, s.uf, s.cod_municipio = _t(br, "cep"), _t(br, "uf"), _t(br, "codMunic")
        from .municipios import nome_municipio
        s.municipio = nome_municipio(s.cod_municipio) or s.municipio
        s.pais = s.pais or "Brasil"
    elif br is not None:
        s.cod_municipio = s.cod_municipio or _t(br, "codMunic")
    s.telefone = _t(trab, "contato/fonePrinc") or s.telefone
    s.email = _t(trab, "contato/emailPrinc") or s.email
    s.esocial_categoria = _t(info, "codCateg") or s.esocial_categoria
    s.esocial_matricula = _t(info, "matricula") or s.esocial_matricula
    ini = _t(info, "dtInicio")
    if ini:
        s.esocial_inicio = _d.fromisoformat(ini)
    s.cargo = _t(info, "infoComplementares/cargoFuncao/nmCargo") or s.cargo
    s.cbo = _t(info, "infoComplementares/cargoFuncao/CBOCargo") or s.cbo
    s.tem_pro_labore = True
    msgs.append(f"{e.razao_social}: sócio {s.nome} (S-2300) copiado")
    return cpf
