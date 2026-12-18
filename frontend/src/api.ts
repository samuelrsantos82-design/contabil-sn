export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "include", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const r = await fetch(url, init);
  const txt = await r.text();
  const js = txt ? JSON.parse(txt) : null;
  if (!r.ok) {
    let msg = js?.detail ?? r.statusText;
    if (Array.isArray(msg)) msg = msg.map((m: { msg: string }) => m.msg.replace("Value error, ", "")).join("; ");
    if (r.status === 401 && !url.includes("/auth/")) window.dispatchEvent(new Event("sessao-expirada"));
    throw new ApiError(msg, r.status);
  }
  return js as T;
}

export const api = {
  get: <T>(u: string) => req<T>("GET", u),
  post: <T>(u: string, b?: unknown) => req<T>("POST", u, b),
  put: <T>(u: string, b?: unknown) => req<T>("PUT", u, b),
  patch: <T>(u: string, b?: unknown) => req<T>("PATCH", u, b),
  del: <T>(u: string) => req<T>("DELETE", u),
};

export type Usuario = { id: number; nome: string; email: string; admin: boolean; ativo: boolean; login?: boolean };
export type Certificado = { id: number; descricao: string; titular: string; documento: string; validade: string };
export type CnaeEmpresa = { codigo: string; formatado: string; descricao?: string | null; principal: boolean; situacao: string | null; anexo: string | null; fator_r: boolean };
export type Empresa = {
  id: number; codigo?: string | null; cnpj: string; anexo_manual: boolean; tributacao_anexo?: "padrao" | "servico"; cnaes?: CnaeEmpresa[]; dados_cnpj_em?: string | null; razao_social: string; nome_fantasia?: string; municipio?: string; uf?: string;
  data_abertura?: string; anexo_padrao: string; fator_r: boolean; certificado_id?: number | null;
  ultimo_nsu: number; ultima_importacao?: string; ativa: boolean; total_notas?: number; rbt12_meses?: number;
  certificado?: { titular: string; validade: string };
  logradouro?: string | null; numero?: string | null; complemento?: string | null; bairro?: string | null; cep?: string | null;
  responsavel_legal?: string | null; contador_id?: number | null; endereco_completo?: string;
  plano_contas_id?: number | null; plano_contas?: { id: number; codigo: string; nome: string } | null;
  contador?: { id: number; nome: string; crc?: string | null } | null;
  telefone?: string | null; email?: string | null; natureza_juridica?: string | null; competencia_inicio?: string | null;
  capital_social?: string | number | null; observacao?: string | null; socios?: Socio[];
  esocial_ini_valid?: string | null; esocial_class_trib?: string | null; esocial_ind_des_folha?: number; esocial_ind_opt_reg_eletron?: number;
  esocial_ind_porte?: boolean; esocial_ind_coop?: number; esocial_ind_constr?: number; cnae_preponderante?: string | null; aliq_rat?: number | null;
  fap?: string | number | null;
};
export type Socio = { id?: number; cpf?: string | null; nome: string; qualificacao?: string | null; responsavel_legal: boolean; valor_cotas: string | number; cpf_parcial?: string | null;
  tem_pro_labore?: boolean; valor_pro_labore?: string | number | null; dependentes_irrf?: number };
export type Contador = { id: number; codigo?: string | null; nome: string; cpf?: string | null; crc?: string | null; empresas: number };
export type PlanoContas = { id: number; codigo: string; nome: string; contas: number; empresas: number; lancamentos: number };
export const fmtCpf = (c?: string | null) => (c && c.length === 11 ? c.replace(/^(\d{3})(\d{3})(\d{3})(\d{2})$/, "$1.$2.$3-$4") : c ?? "");
export type Nota = {
  id: number; chave_acesso: string; tipo: "emitida" | "recebida"; numero?: string; data_emissao?: string;
  competencia?: string; prestador_doc?: string; prestador_nome?: string; tomador_doc?: string; tomador_nome?: string;
  codigo_servico?: string; descricao_servico?: string; descricao_nf?: string | null; descricao_oficial?: boolean; valor_servico: string; valor_iss: string; iss_retido: boolean;
  valor_liquido: string; cancelada: boolean; anexo?: string | null; manual?: boolean;
  // v0.18.0: anexo que a nota segue pela regra da empresa
  anexo_exibe?: string; anexo_origem?: "nota" | "servico" | "servico_sem_anexo" | "servico_sem_cadastro" | "padrao"; anexo_regra?: "padrao" | "servico";
  empresa_id?: number; empresa_nome?: string;
};

export const brl = (v: string | number | undefined | null) =>
  Number(v ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
export const fmtCnpj = (c?: string | null) =>
  !c ? "" : c.length === 14 ? c.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5")
    : c.replace(/^(\d{3})(\d{3})(\d{3})(\d{2})$/, "$1.$2.$3-$4");
export const fmtData = (d?: string | null) => (d ? new Date(d).toLocaleDateString("pt-BR") : "—");
export const fmtComp = (c: string) => {
  const [a, m] = c.split("-");
  const nomes = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  return `${nomes[Number(m) - 1]}/${a}`;
};
export const fmtCompLongo = (c: string) => {
  const [a, m] = c.split("-");
  const nomes = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];
  return `${nomes[Number(m) - 1]}/${a}`;
};
/** Mês anterior (d = -1) ou seguinte (d = 1) de uma competência AAAA-MM. */
export const mesVizinho = (c: string, d: number) => {
  const [a, m] = c.split("-").map(Number);
  const x = new Date(a, m - 1 + d, 1);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`;
};
export const compAtual = () => {
  const d = new Date();
  d.setMonth(d.getMonth() - 1); // normalmente apura-se o mês anterior
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

/** Baixa um arquivo da API (ex.: planilhas) mantendo o login. */
export async function baixar(url: string, nome: string) {
  const r = await fetch(url, { credentials: "include" });
  if (!r.ok) throw new ApiError((await r.json().catch(() => null))?.detail ?? r.statusText, r.status);
  const blob = await r.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nome;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

export const rotuloAnexo = (c: { situacao: string | null; anexo: string | null; fator_r: boolean }) =>
  c.situacao === null ? "Não classificado" : c.situacao === "vedado" ? "Vedado" : c.fator_r ? "III ou V (Fator R)" : c.anexo ? `Anexo ${c.anexo}` : "—";

/** Ordena por código (numérico quando possível), empresas sem código no fim, depois pela razão social. */
export function compararCodigo(a: { codigo?: string | null; razao_social: string }, b: { codigo?: string | null; razao_social: string }) {
  const ca = a.codigo?.trim() || "", cb = b.codigo?.trim() || "";
  if (!ca !== !cb) return ca ? -1 : 1;
  const r = ca.localeCompare(cb, "pt-BR", { numeric: true });
  return r || a.razao_social.localeCompare(b.razao_social, "pt-BR");
}

export type Gravidade = "alta" | "media" | "baixa";
export type Alerta = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; gravidade: Gravidade;
  categoria: string; titulo: string; detalhe: string; destino: string;
};
export type ResumoAlertas = { competencia: string; resumo: Record<Gravidade, number>; empresas: number; alertas: Alerta[] };

/** Formata percentual com vírgula (ex.: 12,34%). */
export const pct = (v: string | number | null | undefined, casas = 2) =>
  v === null || v === undefined ? "—" : `${Number(v).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas })}%`;
