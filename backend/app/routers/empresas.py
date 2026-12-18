import re
import time
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ValidationInfo, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Cnae, Empresa, EmpresaSocio, NotaFiscal, PlanoContas, ReceitaHistorica, utc
from ..security import usuario_atual
from ..services import cep as servico_cep, opencnpj, planilhas
from ..services.classificacao import aplicar_em_empresa, preencher_empresa, socios_da_receita
from ..services.ibge_cnae import formatar

router = APIRouter(prefix="/api/empresas", tags=["empresas"], dependencies=[Depends(usuario_atual)])

ANEXOS = {"I", "II", "III", "IV", "V"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def cnpj_valido(cnpj: str) -> bool:
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    def dv(base, pesos):
        s = sum(int(a) * b for a, b in zip(base, pesos)) % 11
        return "0" if s < 2 else str(11 - s)
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = dv(cnpj[:12], p1)
    d2 = dv(cnpj[:12] + d1, [6] + p1)
    return cnpj[12:] == d1 + d2


def _cnpj(v: str) -> str:
    v = re.sub(r"\D", "", v or "").zfill(14) if v else ""
    if not cnpj_valido(v):
        raise ValueError("CNPJ inválido")
    return v


def cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(cpf[i]) * (n + 1 - i) for i in range(n)) * 10 % 11
        if str(s % 10) != cpf[n]:
            return False
    return True


def brl(v: Decimal) -> str:
    t = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {t}"


ESTADOS_CIVIS = ["Solteiro(a)", "Casado(a)", "Divorciado(a)", "União Estável"]
RACAS_CORES = ["Indígena", "Parda", "Preta", "Branca", "Amarela", "Não Informada"]
GRAUS_INSTRUCAO = ["Sem escolaridade", "Ensino Fundamental incompleto", "Ensino Fundamental completo",
                   "Ensino Médio incompleto", "Ensino Médio completo", "Ensino Técnico", "Ensino Superior incompleto",
                   "Ensino Superior completo", "Pós-graduação / Especialização", "Mestrado", "Doutorado"]
UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
       "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO", "EX"}
# Obrigatórios no cadastro do sócio (rótulo para a mensagem de erro)
OBRIGATORIOS_SOCIO = {"cep": "CEP", "uf": "UF", "pais": "País", "data_nascimento": "Data de nascimento",
                      "estado_civil": "Estado civil", "raca_cor": "Raça/Cor", "grau_instrucao": "Grau de instrução"}


SEXOS = {"M", "F"}
DEFICIENCIAS = {"fisica", "visual", "auditiva", "mental", "intelectual", "reabilitado"}


class Socio(BaseModel):
    id: int | None = None
    cpf: str | None = None
    nome: str
    qualificacao: str | None = None
    responsavel_legal: bool = False
    valor_cotas: Decimal = Decimal(0)
    cep: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    municipio: str | None = None
    uf: str | None = None
    pais: str | None = None
    data_nascimento: date | None = None
    estado_civil: str | None = None
    raca_cor: str | None = None
    grau_instrucao: str | None = None
    # v0.13.0: pró-labore e e-Social (S-2300)
    tem_pro_labore: bool = False
    valor_pro_labore: Decimal | None = None
    sexo: str | None = None
    nome_social: str | None = None
    pais_nascimento: str | None = None
    pais_nacionalidade: str | None = None
    cod_municipio: str | None = None
    telefone: str | None = None
    email: str | None = None
    deficiencias: str | None = None
    esocial_categoria: str | None = None
    esocial_matricula: str | None = None
    esocial_inicio: date | None = None
    cbo: str | None = None
    cargo: str | None = None
    dependentes_irrf: int = 0

    @field_validator("nome_social", "esocial_matricula", "cargo", mode="before")
    @classmethod
    def _v_texto_es(cls, v):
        return " ".join(str(v or "").split()) or None

    @field_validator("sexo")
    @classmethod
    def _v_sexo(cls, v):
        v = (v or "").strip().upper()
        if v and v not in SEXOS:
            raise ValueError("Sexo deve ser M ou F")
        return v or None

    @field_validator("pais_nascimento", "pais_nacionalidade")
    @classmethod
    def _v_pais(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and len(v) != 3:
            raise ValueError("Código do país (Tabela 06 do e-Social) deve ter 3 dígitos. Brasil = 105")
        return v or None

    @field_validator("cod_municipio")
    @classmethod
    def _v_municipio(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and len(v) != 7:
            raise ValueError("Código IBGE do município deve ter 7 dígitos")
        return v or None

    @field_validator("cbo")
    @classmethod
    def _v_cbo(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and len(v) != 6:
            raise ValueError("CBO deve ter 6 dígitos")
        return v or None

    @field_validator("telefone")
    @classmethod
    def _v_fone(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and not 8 <= len(v) <= 13:
            raise ValueError("Telefone do sócio deve ter de 8 a 13 dígitos")
        return v or None

    @field_validator("email")
    @classmethod
    def _v_email_socio(cls, v):
        v = (v or "").strip().lower()
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("E-mail do sócio inválido")
        return v or None

    @field_validator("deficiencias")
    @classmethod
    def _v_def(cls, v):
        itens = [i.strip() for i in (v or "").split(",") if i.strip()]
        if any(i not in DEFICIENCIAS for i in itens):
            raise ValueError("Deficiência inválida")
        return ",".join(sorted(set(itens))) or None

    @field_validator("esocial_categoria")
    @classmethod
    def _v_categ(cls, v):
        v = (v or "").strip()
        if v and not re.fullmatch(r"\d{3}", v):
            raise ValueError("Categoria do e-Social deve ter 3 dígitos (723 = sócio)")
        return v or None

    @field_validator("logradouro", "numero", "complemento", "bairro", "municipio", "pais", mode="before")
    @classmethod
    def _v_texto(cls, v):
        return " ".join(str(v or "").split()) or None

    @field_validator("cep")
    @classmethod
    def _v_cep(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and len(v) != 8:
            raise ValueError("CEP do sócio deve ter 8 dígitos")
        return v or None

    @field_validator("uf")
    @classmethod
    def _v_uf(cls, v):
        v = (v or "").strip().upper()
        if v and v not in UFS:
            raise ValueError(f"UF do sócio inválida: {v}")
        return v or None

    @field_validator("estado_civil")
    @classmethod
    def _v_estado_civil(cls, v):
        if v and v not in ESTADOS_CIVIS:
            raise ValueError("Estado civil deve ser " + ", ".join(ESTADOS_CIVIS))
        return v or None

    @field_validator("raca_cor")
    @classmethod
    def _v_raca(cls, v):
        if v and v not in RACAS_CORES:
            raise ValueError("Raça/Cor deve ser " + ", ".join(RACAS_CORES))
        return v or None

    @field_validator("grau_instrucao")
    @classmethod
    def _v_grau(cls, v):
        if v and v not in GRAUS_INSTRUCAO:
            raise ValueError("Grau de instrução inválido")
        return v or None

    @field_validator("data_nascimento")
    @classmethod
    def _v_nasc(cls, v):
        if v and (v > date.today() or v.year < 1900):
            raise ValueError("Data de nascimento do sócio inválida")
        return v

    @field_validator("cpf")
    @classmethod
    def _v_cpf(cls, v):
        v = re.sub(r"\D", "", v or "")
        if not v:
            return None
        if not cpf_valido(v):
            raise ValueError(f"CPF do sócio inválido: {v}")
        return v

    @field_validator("nome")
    @classmethod
    def _v_nome(cls, v):
        v = " ".join((v or "").split())
        if not v:
            raise ValueError("Informe o nome de todos os sócios")
        return v


def validar_quadro(socios: list[Socio], capital: Decimal | None) -> None:
    """Regras do Quadro Societário. Levanta HTTPException(400) com a mensagem para o usuário."""
    if not socios:
        return
    if any(s.valor_cotas < 0 for s in socios) or (capital or 0) < 0:
        raise HTTPException(400, "Capital social e valor das cotas não podem ser negativos")
    cpfs = [s.cpf for s in socios if s.cpf]
    if len(cpfs) != len(set(cpfs)):
        raise HTTPException(400, "Há sócios com o mesmo CPF")
    for s in socios:
        faltam = [rot for campo, rot in OBRIGATORIOS_SOCIO.items() if not getattr(s, campo)]
        if faltam:
            raise HTTPException(400, f"Sócio {s.nome}: preencha {', '.join(faltam)}")
    for s in socios:
        if s.tem_pro_labore:
            if not s.cpf:
                raise HTTPException(400, f"Sócio {s.nome}: informe o CPF (obrigatório para quem tem pró-labore)")
            # v0.17.0: o valor e os dados do pró-labore ficam em Trabalhista > Cadastro Pró-labore
            if s.valor_pro_labore is not None and s.valor_pro_labore < 0:
                raise HTTPException(400, f"Sócio {s.nome}: o valor do pró-labore não pode ser negativo")
        if s.dependentes_irrf < 0:
            raise HTTPException(400, f"Sócio {s.nome}: dependentes não pode ser negativo")
    resp = [s for s in socios if s.responsavel_legal]
    if len(resp) > 1:
        raise HTTPException(400, "Só pode haver um responsável legal. Marque apenas um sócio.")
    if not resp:
        raise HTTPException(400, "Marque qual sócio é o responsável legal")
    soma = sum((s.valor_cotas for s in socios), Decimal(0))
    cap = capital or Decimal(0)
    if soma.quantize(Decimal("0.01")) != cap.quantize(Decimal("0.01")):
        raise HTTPException(400, f"A soma das cotas dos sócios ({brl(soma)}) deve ser igual ao capital social total "
                                 f"({brl(cap)}). Diferença: {brl(abs(cap - soma))}.")


class DadosEmpresa(BaseModel):
    codigo: str | None = None
    cnpj: str
    razao_social: str
    nome_fantasia: str | None = None
    municipio: str | None = None
    uf: str | None = None
    data_abertura: date | None = None
    anexo_padrao: str = "III"
    fator_r: bool = False
    anexo_manual: bool = False
    # v0.18.0: "padrao" (anexo padrão automático) ou "servico" (tributar conforme anexo do serviço)
    tributacao_anexo: str = "padrao"
    ativa: bool = True
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cep: str | None = None
    responsavel_legal: str | None = None
    contador_id: int | None = None
    # v0.21.0: plano de contas da empresa (só muda quando vier no pedido)
    plano_contas_id: int | None = None
    telefone: str | None = None
    email: str | None = None
    natureza_juridica: str | None = None
    # Mês/ano ("2024-03"); aceita também uma data completa e guarda o dia 1º
    competencia_inicio: date | None = None
    capital_social: Decimal | None = None
    observacao: str | None = None
    # v0.13.0: e-Social (S-1000 e S-1005)
    esocial_ini_valid: date | None = None
    esocial_class_trib: str | None = None
    esocial_ind_des_folha: int = 0
    esocial_ind_opt_reg_eletron: int = 0
    esocial_ind_porte: bool = True
    esocial_ind_coop: int = 0
    esocial_ind_constr: int = 0
    cnae_preponderante: str | None = None
    aliq_rat: int | None = None
    fap: Decimal | None = None
    # CNAEs vindos da consulta do CNPJ: [{codigo, descricao, principal}]
    cnaes: list[dict] | None = None
    # Quadro societário completo (None = não mexe nos sócios)
    socios: list[Socio] | None = None

    @field_validator("email")
    @classmethod
    def _v_email(cls, v):
        v = (v or "").strip().lower()
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("E-mail inválido")
        return v or None

    @field_validator("cnpj")
    @classmethod
    def _v_cnpj(cls, v):
        return _cnpj(v)

    @field_validator("competencia_inicio", "esocial_ini_valid", mode="before")
    @classmethod
    def _v_comp_inicio(cls, v, info: ValidationInfo):
        rotulo = "Início da validade no e-Social" if info.field_name == "esocial_ini_valid" else "Competência início"
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, date):
            return date(v.year, v.month, 1)
        m = re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})?", str(v).strip()) or re.fullmatch(r"(\d{2})/(\d{4})", str(v).strip())
        if not m:
            raise ValueError(f"{rotulo} inválida: use mês/ano")
        ano, mes = (m.group(1), m.group(2)) if len(m.group(1)) == 4 else (m.group(2), m.group(1))
        if not 1 <= int(mes) <= 12 or int(ano) < 1900:
            raise ValueError(f"{rotulo} inválida: use mês/ano")
        return date(int(ano), int(mes), 1)

    @field_validator("esocial_class_trib")
    @classmethod
    def _v_class_trib(cls, v):
        v = (v or "").strip()
        if v and not re.fullmatch(r"\d{2}", v):
            raise ValueError("Classificação tributária deve ter 2 dígitos (Tabela 08)")
        return v or None

    @field_validator("cnae_preponderante")
    @classmethod
    def _v_cnae_prep(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and len(v) != 7:
            raise ValueError("CNAE preponderante deve ter 7 dígitos")
        return v or None

    @field_validator("aliq_rat")
    @classmethod
    def _v_rat(cls, v):
        if v is not None and v not in (1, 2, 3):
            raise ValueError("Alíquota RAT deve ser 1, 2 ou 3")
        return v

    @field_validator("fap")
    @classmethod
    def _v_fap(cls, v):
        if v is not None and not Decimal("0.5") <= v <= Decimal("2"):
            raise ValueError("FAP deve estar entre 0,5000 e 2,0000")
        return v

    @field_validator("esocial_ind_des_folha")
    @classmethod
    def _v_des(cls, v):
        if v not in (0, 1, 2):
            raise ValueError("Indicativo de desoneração deve ser 0, 1 ou 2")
        return v

    @field_validator("tributacao_anexo")
    @classmethod
    def _trib(cls, v):
        if v not in ("padrao", "servico"):
            raise ValueError("Tributação Simples Nacional: escolha Anexo padrão automático ou Tributar conforme anexo do serviço")
        return v

    @field_validator("anexo_padrao")
    @classmethod
    def _anexo(cls, v):
        if v not in ANEXOS:
            raise ValueError("Anexo deve ser I, II, III, IV ou V")
        return v


def endereco_completo(e) -> str:
    """Logradouro, número - complemento - bairro - município/UF - CEP."""
    cep = re.sub(r"\D", "", e.cep or "")
    partes = [", ".join(x for x in [e.logradouro, e.numero] if x)]
    partes += [e.complemento, e.bairro, "/".join(x for x in [e.municipio, e.uf] if x),
               f"CEP {cep[:5]}-{cep[5:]}" if len(cep) == 8 else None]
    return " - ".join(p for p in partes if p)


def contador_padrao(db: Session):
    """Se só existe um contador cadastrado, ele é o padrão."""
    from ..models import Contador
    lista = list(db.scalars(select(Contador).limit(2)))
    return lista[0] if len(lista) == 1 else None


def plano_padrao(db: Session):
    """Se só existe um plano de contas, ele é o padrão das empresas novas."""
    lista = list(db.scalars(select(PlanoContas).limit(2)))
    return lista[0] if len(lista) == 1 else None


def _classif(db: Session, codigo: str):
    cl = db.get(Cnae, codigo)
    if not cl:
        return {"situacao": None, "anexo": None, "fator_r": False}
    return {"situacao": cl.situacao, "anexo": cl.anexo, "fator_r": cl.fator_r}


def publico(e: Empresa, db: Session | None = None):
    d = {c: getattr(e, c) for c in ("id", "codigo", "cnpj", "razao_social", "nome_fantasia", "municipio", "uf",
                                    "data_abertura", "anexo_padrao", "fator_r", "anexo_manual", "tributacao_anexo", "certificado_id",
                                    "ultimo_nsu", "ativa", "logradouro", "numero", "complemento", "bairro", "cep",
                                    "responsavel_legal", "contador_id", "plano_contas_id", "telefone", "email", "natureza_juridica",
                                    "capital_social", "observacao", "esocial_class_trib", "esocial_ind_des_folha",
                                    "esocial_ind_opt_reg_eletron", "esocial_ind_porte", "esocial_ind_coop",
                                    "esocial_ind_constr", "cnae_preponderante", "aliq_rat", "fap")}
    d["esocial_ini_valid"] = e.esocial_ini_valid.strftime("%Y-%m") if e.esocial_ini_valid else None
    d["competencia_inicio"] = e.competencia_inicio.strftime("%Y-%m") if e.competencia_inicio else None
    d["socios"] = [{"id": s.id, **{c: getattr(s, c) for c in Socio.model_fields}} for s in e.socios]
    d["endereco_completo"] = endereco_completo(e)
    d["contador"] = {"id": e.contador.id, "nome": e.contador.nome, "crc": e.contador.crc} if e.contador else None
    d["plano_contas"] = {"id": e.plano_contas.id, "codigo": e.plano_contas.codigo, "nome": e.plano_contas.nome} if e.plano_contas else None
    d["ultima_importacao"] = utc(e.ultima_importacao)
    d["dados_cnpj_em"] = utc(e.dados_cnpj_em)
    if e.certificado:
        d["certificado"] = {"titular": e.certificado.titular, "validade": utc(e.certificado.validade).isoformat()}
    if db is not None:
        d["total_notas"] = db.scalar(select(func.count(NotaFiscal.id)).where(NotaFiscal.empresa_id == e.id))
        meses = _meses_ate(_mes_passado(), 13)
        d["rbt12_meses"] = db.scalar(select(func.count(ReceitaHistorica.id)).where(
            ReceitaHistorica.empresa_id == e.id, ReceitaHistorica.tem_receita.is_(True),
            ReceitaHistorica.competencia >= meses[-1], ReceitaHistorica.competencia <= meses[0]))
        d["cnaes"] = [{"codigo": c.codigo, "formatado": formatar(c.codigo), "descricao": c.descricao,
                       "principal": c.principal, **_classif(db, c.codigo)} for c in e.cnaes]
    return d


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def _aplicar_dados(db: Session, e: Empresa, dados: DadosEmpresa):
    if dados.socios is not None:
        validar_quadro(dados.socios, dados.capital_social)
    campos = dados.model_dump(exclude={"cnaes", "socios"})
    # Campos do e-Social só mudam quando vierem no pedido (a importação por Excel não os envia)
    for k in [k for k in campos if (k.startswith("esocial_") or k in ("cnae_preponderante", "aliq_rat", "fap"))
              and k not in dados.model_fields_set] + [k for k in ("tributacao_anexo", "plano_contas_id") if k not in dados.model_fields_set]:
        campos.pop(k)
    if campos.get("plano_contas_id") and not db.get(PlanoContas, campos["plano_contas_id"]):
        raise HTTPException(400, "Plano de contas não encontrado")
    for k, v in campos.items():
        setattr(e, k, v)
    if dados.socios is not None:
        # v0.13.0: atualiza os sócios que já existem (pelo id) para manter o histórico de pró-labore
        atuais = {s.id: s for s in e.socios}
        manter = {s.id for s in dados.socios if s.id in atuais}
        for sid, s in atuais.items():
            if sid not in manter:
                e.socios.remove(s)
        db.flush()
        for i, s in enumerate(dados.socios):
            campos_socio = s.model_dump(exclude={"id"})
            if s.id in atuais:
                for k, v in campos_socio.items():
                    setattr(atuais[s.id], k, v)
                atuais[s.id].ordem = i
            else:
                e.socios.append(EmpresaSocio(ordem=i, **campos_socio))
        # O responsável legal (usado na declaração de faturamento) é o sócio marcado
        e.responsavel_legal = next((s.nome for s in dados.socios if s.responsavel_legal), None)
    if dados.cnaes is not None:
        d = opencnpj.DadosCnpj(cnpj=e.cnpj, razao_social=e.razao_social, nome_fantasia=e.nome_fantasia,
                               data_inicio=e.data_abertura, municipio=e.municipio, uf=e.uf,
                               cnaes=[(re.sub(r"\D", "", c["codigo"]), c.get("descricao"), bool(c.get("principal")))
                                      for c in dados.cnaes if len(re.sub(r"\D", "", c.get("codigo", ""))) == 7])
        preencher_empresa(db, e, d)
    else:
        aplicar_em_empresa(db, e)


@router.get("")
def listar(db: Session = Depends(get_db)):
    return [publico(e, db) for e in db.scalars(select(Empresa).order_by(Empresa.razao_social))]


@router.get("/consulta-cnpj/{cnpj}")
def consultar_cnpj(cnpj: str, db: Session = Depends(get_db)):
    """Consulta o CNPJ no OpenCNPJ e devolve os dados para preencher o formulário (não grava)."""
    try:
        d = opencnpj.consultar(_cnpj(cnpj))
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    except opencnpj.ErroConsulta as ex:
        raise HTTPException(502, str(ex))
    return {
        "cnpj": d.cnpj, "razao_social": d.razao_social, "nome_fantasia": d.nome_fantasia,
        "data_abertura": d.data_inicio, "municipio": d.municipio, "uf": d.uf, "situacao": d.situacao,
        "opcao_simples": d.opcao_simples,
        "logradouro": d.logradouro, "numero": d.numero, "complemento": d.complemento, "bairro": d.bairro, "cep": d.cep,
        "responsavel_legal": d.responsavel_legal,
        "telefone": d.telefone, "email": d.email, "natureza_juridica": d.natureza_juridica,
        "capital_social": d.capital_social,
        "socios": [{**s, "cpf_parcial": o.get("cpf_parcial")} for s, o in zip(socios_da_receita(d), d.socios)],
        "cnaes": [{"codigo": c, "formatado": formatar(c), "descricao": desc or (db.get(Cnae, c).descricao if db.get(Cnae, c) else None),
                   "principal": p, **_classif(db, c)} for c, desc, p in d.cnaes],
    }


@router.get("/consulta-cep/{cep}")
def consultar_cep(cep: str):
    """Endereço pelo CEP (ViaCEP, com BrasilAPI de reserva). Não grava."""
    try:
        return servico_cep.consultar(cep)
    except servico_cep.ErroCep as ex:
        raise HTTPException(404 if "não encontrado" in str(ex) else 400 if "dígitos" in str(ex) else 502, str(ex))


@router.post("")
def criar(dados: DadosEmpresa, db: Session = Depends(get_db)):
    if not dados.competencia_inicio:
        raise HTTPException(400, "Informe a Competência início (mês/ano em que a empresa passou a ser cliente)")
    if db.scalar(select(Empresa).where(Empresa.cnpj == dados.cnpj)):
        raise HTTPException(400, "Empresa já cadastrada")
    e = Empresa(cnpj=dados.cnpj, razao_social=dados.razao_social)
    db.add(e)
    _aplicar_dados(db, e, dados)
    if not e.contador_id and (c := contador_padrao(db)):
        e.contador_id = c.id
    if "plano_contas_id" not in dados.model_fields_set and (p := plano_padrao(db)):
        e.plano_contas_id = p.id
    db.commit()
    return publico(e, db)


# ---- Excel ----
@router.get("/excel/modelo")
def baixar_modelo():
    return Response(planilhas.modelo(), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="modelo_importacao_empresas.xlsx"'})


@router.get("/excel/exportar")
def exportar_excel(db: Session = Depends(get_db)):
    empresas = list(db.scalars(select(Empresa).order_by(Empresa.codigo, Empresa.razao_social)))
    cods = {c.codigo for e in empresas for c in e.cnaes}
    cl = {c.codigo: c for c in db.scalars(select(Cnae).where(Cnae.codigo.in_(cods)))} if cods else {}
    return Response(planilhas.exportar(empresas, cl), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="empresas.xlsx"'})


@router.post("/excel/importar")
async def importar_excel(arquivo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Cada linha precisa de Código e CNPJ, e as empresas novas também da Competência início.
    Os demais dados vêm do OpenCNPJ."""
    conteudo = await arquivo.read()
    try:
        linhas = planilhas.ler_importacao(conteudo)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    except Exception:  # noqa: BLE001 - arquivo corrompido ou não é xlsx
        raise HTTPException(400, "Não consegui ler o arquivo. Envie uma planilha .xlsx.")
    if len(linhas) > 2000:
        raise HTTPException(400, "Envie no máximo 2.000 empresas por planilha")
    resultado = []
    with opencnpj.httpx.Client(timeout=20, headers={"Accept": "application/json"}) as http:
        for lin in linhas:
            item = {"linha": lin["linha"], "codigo": lin["codigo"], "cnpj": lin["cnpj"]}
            if not cnpj_valido(lin["cnpj"]):
                resultado.append({**item, "status": "erro", "mensagem": "CNPJ inválido"})
                continue
            comp = lin.get("competencia_inicio")
            if isinstance(comp, str):
                resultado.append({**item, "status": "erro", "mensagem": comp})
                continue
            e = db.scalar(select(Empresa).where(Empresa.cnpj == lin["cnpj"]))
            nova = e is None
            if nova and comp is None:
                resultado.append({**item, "status": "erro",
                                  "mensagem": "Informe a Competência início (mês/ano) para cadastrar a empresa"})
                continue
            try:
                d = opencnpj.consultar(lin["cnpj"], cliente=http)
            except opencnpj.ErroConsulta as ex:
                if nova:
                    e = Empresa(cnpj=lin["cnpj"], razao_social="(dados pendentes de consulta)")
                    db.add(e)
                if lin["codigo"]:
                    e.codigo = lin["codigo"]
                if comp:
                    e.competencia_inicio = comp
                db.commit()
                resultado.append({**item, "status": "pendente", "mensagem": str(ex), "empresa_id": e.id})
                continue
            if nova:
                e = Empresa(cnpj=lin["cnpj"], razao_social=d.razao_social)
                db.add(e)
            if lin["codigo"]:
                e.codigo = lin["codigo"]
            if comp:
                e.competencia_inicio = comp
            if not e.contador_id and (c := contador_padrao(db)):
                e.contador_id = c.id
            if not e.plano_contas_id and (p := plano_padrao(db)):
                e.plano_contas_id = p.id
            preencher_empresa(db, e, d)
            db.commit()
            resultado.append({**item, "status": "criada" if nova else "atualizada", "razao_social": e.razao_social,
                              "empresa_id": e.id})
            time.sleep(0.15)  # gentileza com a API pública
    resumo = {s: sum(1 for r in resultado if r["status"] == s) for s in ("criada", "atualizada", "pendente", "erro")}
    return {"resumo": resumo, "linhas": resultado}


@router.get("/{eid}")
def obter(eid: int, db: Session = Depends(get_db)):
    return publico(_empresa(db, eid), db)


@router.put("/{eid}")
def alterar(eid: int, dados: DadosEmpresa, db: Session = Depends(get_db)):
    e = _empresa(db, eid)
    outra = db.scalar(select(Empresa).where(Empresa.cnpj == dados.cnpj, Empresa.id != eid))
    if outra:
        raise HTTPException(400, "Já existe outra empresa com este CNPJ")
    _aplicar_dados(db, e, dados)
    db.commit()
    return publico(e, db)


@router.post("/{eid}/atualizar-cnpj")
def atualizar_pelo_cnpj(eid: int, db: Session = Depends(get_db)):
    e = _empresa(db, eid)
    try:
        d = opencnpj.consultar(e.cnpj)
    except opencnpj.ErroConsulta as ex:
        raise HTTPException(502, str(ex))
    preencher_empresa(db, e, d)
    db.commit()
    return publico(e, db)


@router.delete("/{eid}")
def remover(eid: int, db: Session = Depends(get_db)):
    db.delete(_empresa(db, eid))
    db.commit()
    return {"ok": True}


# ---- Receitas de meses anteriores (para RBT12) ----
class Receita(BaseModel):
    competencia: str  # AAAA-MM
    receita: Decimal | None = None  # vazio = usa as notas / apuração do sistema
    folha: Decimal | None = None    # vazio = não informada
    # v0.17.4: partes da folha do Fator R. Informadas, a folha passa a ser pró-labore + CPP.
    pro_labore: Decimal | None = None
    cpp: Decimal | None = None


def _meses_ate(fim: date, n: int) -> list[date]:
    """n meses terminando em 'fim' (inclusive), do mais recente ao mais antigo."""
    res, ano, mes = [], fim.year, fim.month
    for _ in range(n):
        res.append(date(ano, mes, 1))
        mes -= 1
        if mes == 0:
            ano, mes = ano - 1, 12
    return res


def _mes_passado() -> date:
    hoje = date.today()
    return date(hoje.year - (hoje.month == 1), (hoje.month - 2) % 12 + 1, 1)


@router.get("/{eid}/receitas-historicas")
def listar_historico(eid: int, db: Session = Depends(get_db)):
    """Últimos 13 meses: o que foi informado (ou veio do SERPRO) e o que o próprio
    sistema tem para o mês (apuração salva ou soma das notas)."""
    from ..models import Apuracao
    _empresa(db, eid)
    hist = {r.competencia: r for r in db.scalars(select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == eid))}
    apur = {a.competencia: a for a in db.scalars(select(Apuracao).where(Apuracao.empresa_id == eid))}
    notas = {}
    for c, v in db.execute(select(NotaFiscal.competencia, NotaFiscal.valor_servico).where(
            NotaFiscal.empresa_id == eid, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False))):
        if c:
            k = date(c.year, c.month, 1)
            notas[k] = notas.get(k, Decimal(0)) + v
    linhas = []
    for m in _meses_ate(_mes_passado(), 13):
        h, a = hist.get(m), apur.get(m)
        if a:
            sistema, fonte = a.receita_mes, ("transmitida" if a.situacao == "transmitida" else "apuração")
        elif m in notas:
            sistema, fonte = notas[m], "notas"
        else:
            sistema, fonte = None, None
        linhas.append({
            "competencia": m.strftime("%Y-%m"),
            "receita": str(h.receita) if h and h.tem_receita else None,
            "folha": str(h.folha) if h and h.tem_folha else None,
            "receita_sistema": str(sistema) if sistema is not None else None,
            "fonte_sistema": fonte,
        })
    return linhas


def gravar_historico(db: Session, eid: int, comp: date, campos: dict, origem_folha: str = "manual"):
    """Grava só os campos informados (receita e/ou folha); None = limpa o campo."""
    r = db.scalar(select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == eid,
                                                 ReceitaHistorica.competencia == comp))
    if r is None:
        r = ReceitaHistorica(empresa_id=eid, competencia=comp, receita=0, folha=0, tem_receita=False, tem_folha=False)
        db.add(r)
    if "receita" in campos:
        r.tem_receita = campos["receita"] is not None
        r.receita = campos["receita"] or Decimal(0)
    if "folha" in campos:
        novo = campos["folha"] or Decimal(0)
        if campos["folha"] is None or not r.tem_folha or r.folha != novo:
            from ..models import utc as _u  # noqa: F401
            from datetime import datetime, timezone
            r.folha_origem = origem_folha if campos["folha"] is not None else None
            r.folha_atualizada_em = datetime.now(timezone.utc)
        r.tem_folha = campos["folha"] is not None
        r.folha = novo
        if "pro_labore" not in campos and "cpp" not in campos:
            r.pro_labore = r.cpp = None  # folha informada só no total (Receitas anteriores, planilha, SERPRO)
    if "pro_labore" in campos or "cpp" in campos:
        # v0.17.4: pró-labore e CPP compõem a folha do Fator R
        if r.pro_labore is None and r.cpp is None and r.tem_folha and "pro_labore" not in campos:
            r.pro_labore = r.folha  # mês antigo, só com a folha total: ela conta como pró-labore
        r.pro_labore = campos.get("pro_labore", r.pro_labore)
        r.cpp = campos.get("cpp", r.cpp)
        if r.pro_labore is None and r.cpp is None:
            novo_folha = None
        else:
            novo_folha = (r.pro_labore or Decimal(0)) + (r.cpp or Decimal(0))
        if novo_folha is None or not r.tem_folha or r.folha != novo_folha:
            from datetime import datetime, timezone
            r.folha_origem = origem_folha if novo_folha is not None else None
            r.folha_atualizada_em = datetime.now(timezone.utc)
        r.tem_folha = novo_folha is not None
        r.folha = novo_folha or Decimal(0)
    if not r.tem_receita and not r.tem_folha:
        db.delete(r) if r.id else db.expunge(r)


@router.put("/{eid}/receitas-historicas")
def salvar_historico(eid: int, itens: list[Receita], db: Session = Depends(get_db)):
    _empresa(db, eid)
    for it in itens:
        comp = date.fromisoformat(it.competencia + "-01")
        gravar_historico(db, eid, comp, {k: getattr(it, k) for k in it.model_fields_set if k in ("receita", "folha", "pro_labore", "cpp")})
    db.commit()
    return listar_historico(eid, db)


@router.post("/{eid}/receitas-historicas/consultar-serpro")
def consultar_historico_serpro(eid: int, db: Session = Depends(get_db)):
    """Busca no Integra Contador (PGDAS-D, serviço CONSULTIMADECREC14) a última
    declaração transmitida e lê dela as receitas brutas anteriores e a folha de
    salários. Não grava nada: a tela mostra os valores para conferir e salvar."""
    import base64
    import json as _json

    from ..services.integra_contador import ErroIntegra
    from ..services.pgdas_pdf import ler_pdf
    from .apuracao import cliente_integra
    e = _empresa(db, eid)
    cli = cliente_integra(db)
    hoje = date.today()
    ano, mes = hoje.year, hoje.month
    erros = []
    for _ in range(3):  # mês passado; se ainda não foi declarado, os dois anteriores
        mes -= 1
        if mes == 0:
            ano, mes = ano - 1, 12
        pa = ano * 100 + mes
        try:
            resp = cli.ultima_declaracao(e.cnpj, pa)
        except ErroIntegra as ex:
            erros.append(f"{mes:02d}/{ano}: {ex}")
            continue
        dados = resp.get("dados")
        if isinstance(dados, str):
            try:
                dados = _json.loads(dados)
            except ValueError:
                dados = None
        if isinstance(dados, list):
            dados = dados[0] if dados else None
        arq = (dados or {}).get("declaracao") or {}
        pdf_b64 = arq.get("pdf") if isinstance(arq, dict) else arq
        if not pdf_b64:
            erros.append(f"{mes:02d}/{ano}: declaração sem PDF")
            continue
        try:
            lido = ler_pdf(base64.b64decode(pdf_b64))
        except Exception as ex:  # noqa: BLE001
            raise HTTPException(502, f"Não consegui ler o PDF da declaração de {mes:02d}/{ano}: {ex}")
        meses = sorted(set(lido["receitas"]) | set(lido["folhas"]))
        if not meses:
            erros.append(f"{mes:02d}/{ano}: não encontrei receitas no PDF")
            continue
        return {
            "periodo_consultado": f"{ano}-{mes:02d}",
            "numero_declaracao": (dados or {}).get("numeroDeclaracao"),
            "meses": [{"competencia": m.strftime("%Y-%m"),
                       "receita": str(lido["receitas"][m]) if m in lido["receitas"] else None,
                       "folha": str(lido["folhas"][m]) if m in lido["folhas"] else None} for m in meses],
        }
    raise HTTPException(502, "Não encontrei declaração do PGDAS-D nos últimos 3 meses. " + " | ".join(erros))
