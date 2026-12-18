import { ReactNode, useEffect, useMemo, useState } from "react";
import { AlertTriangle, BadgeCheck, Briefcase, HandCoins, Building2, CheckCircle2, ChevronDown, IdCard, Landmark, Mail, MapPin, NotebookPen, Phone, Plus, Search, Trash2, UserRound, Users, X } from "lucide-react";
import { api, brl, CnaeEmpresa, Contador, Empresa, fmtCnpj, PlanoContas, Socio } from "../api";
import { Botao, Campo, Selo, useAviso } from "./ui";
import { SeloCnae } from "../pages/Empresas";

type DadosPessoais = { cep: string; logradouro: string; numero: string; complemento: string; bairro: string; municipio: string; uf: string; pais: string;
  data_nascimento: string; estado_civil: string; raca_cor: string; grau_instrucao: string;
  // v0.13.0: e-Social (S-2300)
  sexo: string; nome_social: string; pais_nascimento: string; pais_nacionalidade: string; cod_municipio: string; telefone: string; email: string;
  deficiencias: string; esocial_categoria: string; esocial_matricula: string; esocial_inicio: string; cbo: string; cargo: string };
type SocioForm = DadosPessoais & { id?: number; chave: string; cpf: string; nome: string; qualificacao: string; responsavel_legal: boolean; cotas: number; cpf_parcial?: string | null;
  tem_pro_labore: boolean; valor_pro_labore: number; dependentes_irrf: number };
const CAMPOS_PESSOAIS: (keyof DadosPessoais)[] = ["cep", "logradouro", "numero", "complemento", "bairro", "municipio", "uf", "pais", "data_nascimento", "estado_civil", "raca_cor", "grau_instrucao",
  "sexo", "nome_social", "pais_nascimento", "pais_nacionalidade", "cod_municipio", "telefone", "email", "deficiencias", "esocial_categoria", "esocial_matricula", "esocial_inicio", "cbo", "cargo"];
// Para gerar o S-2300 (e-Social) do sócio com pró-labore
const OBRIGATORIOS_ESOCIAL: [keyof DadosPessoais, string][] = [["sexo", "Sexo"], ["logradouro", "Logradouro"]];
const DEFICIENCIAS: [string, string][] = [["fisica", "Física"], ["visual", "Visual"], ["auditiva", "Auditiva"], ["mental", "Mental"], ["intelectual", "Intelectual"], ["reabilitado", "Reabilitado/readaptado"]];
export const CLASS_TRIB: [string, string][] = [["01", "01 - Simples Nacional com tributação previdenciária substituída"], ["02", "02 - Simples Nacional com tributação previdenciária não substituída"],
  ["03", "03 - Simples Nacional com tributação previdenciária substituída e não substituída"], ["04", "04 - MEI"], ["99", "99 - Pessoas jurídicas em geral"]];
const OBRIGATORIOS: [keyof DadosPessoais, string][] = [["cep", "CEP"], ["uf", "UF"], ["pais", "País"], ["data_nascimento", "Data de nascimento"],
  ["estado_civil", "Estado civil"], ["raca_cor", "Raça/Cor"], ["grau_instrucao", "Grau de instrução"]];
const ESTADOS_CIVIS = ["Solteiro(a)", "Casado(a)", "Divorciado(a)", "União Estável"];
const RACAS_CORES = ["Indígena", "Parda", "Preta", "Branca", "Amarela", "Não Informada"];
const GRAUS_INSTRUCAO = ["Sem escolaridade", "Ensino Fundamental incompleto", "Ensino Fundamental completo", "Ensino Médio incompleto", "Ensino Médio completo",
  "Ensino Técnico", "Ensino Superior incompleto", "Ensino Superior completo", "Pós-graduação / Especialização", "Mestrado", "Doutorado"];
const UFS = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO", "EX"];
const novaChave = () => Math.random().toString(36).slice(2);
const pendentes = (s: SocioForm) => OBRIGATORIOS.filter(([c]) => !s[c].trim()).map(([, r]) => r);
/** O que falta para o e-Social (só para sócio com pró-labore): avisa, mas não impede salvar. */
const pendentesEsocial = (s: SocioForm) => (s.tem_pro_labore ? OBRIGATORIOS_ESOCIAL.filter(([c]) => !s[c].trim()).map(([, r]) => r) : []);
type Form = {
  codigo: string; cnpj: string; razao_social: string; nome_fantasia: string; municipio: string; uf: string;
  data_abertura: string; anexo_padrao: string; fator_r: boolean; anexo_manual: boolean; tributacao_anexo: "padrao" | "servico"; ativa: boolean;
  cnaes: CnaeEmpresa[] | null;
  logradouro: string; numero: string; complemento: string; bairro: string; cep: string; contador_id: number | null; plano_contas_id: number | null;
  telefone: string; email: string; natureza_juridica: string; competencia_inicio: string;
  capital: number; socios: SocioForm[]; observacao: string;
  esocial_ini_valid: string; esocial_class_trib: string; esocial_ind_des_folha: number; esocial_ind_opt_reg_eletron: number; esocial_ind_porte: boolean;
  esocial_ind_coop: number; esocial_ind_constr: number; cnae_preponderante: string; aliq_rat: string; fap: string;
};
type Aba = "empresa" | "atividades" | "quadro" | "esocial" | "observacao";

const fmtCep = (c: string) => { const d = c.replace(/\D/g, ""); return d.length === 8 ? `${d.slice(0, 5)}-${d.slice(5)}` : c; };
const mascaraCpf = (v: string) => {
  const d = v.replace(/\D/g, "").slice(0, 11);
  return d.replace(/^(\d{3})(\d)/, "$1.$2").replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d{1,2})$/, ".$1-$2");
};
export function cpfValido(v: string) {
  const c = v.replace(/\D/g, "");
  if (c.length !== 11 || /^(\d)\1+$/.test(c)) return false;
  for (const n of [9, 10]) {
    let s = 0;
    for (let i = 0; i < n; i++) s += Number(c[i]) * (n + 1 - i);
    if (((s * 10) % 11) % 10 !== Number(c[n])) return false;
  }
  return true;
}
const centavos = (v: number) => Math.round(v * 100);
const pct = (v: number) => v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "%";
const CORES = ["bg-marca-500", "bg-orange-400", "bg-sky-500", "bg-emerald-500", "bg-rose-400", "bg-amber-400", "bg-violet-300", "bg-teal-400"];

/** Campo de valor em reais: digita só números e a máscara monta "1.234,56". */
function InputMoeda({ valor, onValor, className = "", ...p }: { valor: number; onValor: (v: number) => void; className?: string; placeholder?: string; title?: string }) {
  return (
    <div className={`relative ${className}`}>
      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-xs font-medium text-slate-400">R$</span>
      <input {...p} className="input text-right tabular-nums" style={{ paddingLeft: "2.25rem" }} inputMode="numeric"
        value={valor ? valor.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : ""}
        onChange={(e) => onValor(Number(e.target.value.replace(/\D/g, "") || 0) / 100)} />
    </div>
  );
}

function socioDe(s: Socio): SocioForm {
  const p = Object.fromEntries(CAMPOS_PESSOAIS.map((c) => [c, String((s as any)[c] ?? "")])) as DadosPessoais;
  return { ...p, cep: fmtCep(p.cep), id: s.id, chave: novaChave(), cpf: s.cpf ? mascaraCpf(s.cpf) : "", nome: s.nome, qualificacao: s.qualificacao ?? "", responsavel_legal: s.responsavel_legal,
    cotas: Number(s.valor_cotas || 0), cpf_parcial: s.cpf_parcial, tem_pro_labore: !!s.tem_pro_labore, valor_pro_labore: Number(s.valor_pro_labore || 0),
    dependentes_irrf: Number(s.dependentes_irrf || 0) };
}

function formDe(e?: Empresa): Form {
  return {
    codigo: e?.codigo ?? "", cnpj: e ? fmtCnpj(e.cnpj) : "", razao_social: e?.razao_social ?? "", nome_fantasia: e?.nome_fantasia ?? "",
    municipio: e?.municipio ?? "", uf: e?.uf ?? "", data_abertura: e?.data_abertura ?? "", anexo_padrao: e?.anexo_padrao ?? "III",
    fator_r: e?.fator_r ?? false, anexo_manual: e?.anexo_manual ?? false, tributacao_anexo: e?.tributacao_anexo === "servico" ? "servico" : "padrao", ativa: e?.ativa ?? true, cnaes: null,
    logradouro: e?.logradouro ?? "", numero: e?.numero ?? "", complemento: e?.complemento ?? "", bairro: e?.bairro ?? "",
    cep: fmtCep(e?.cep ?? ""), contador_id: e?.contador_id ?? null, plano_contas_id: e?.plano_contas_id ?? null,
    telefone: e?.telefone ?? "", email: e?.email ?? "", natureza_juridica: e?.natureza_juridica ?? "", competencia_inicio: e?.competencia_inicio ?? "",
    capital: Number(e?.capital_social || 0), socios: (e?.socios ?? []).map(socioDe), observacao: e?.observacao ?? "",
    esocial_ini_valid: e?.esocial_ini_valid ?? "", esocial_class_trib: e?.esocial_class_trib ?? "", esocial_ind_des_folha: e?.esocial_ind_des_folha ?? 0,
    esocial_ind_opt_reg_eletron: e?.esocial_ind_opt_reg_eletron ?? 0, esocial_ind_porte: e?.esocial_ind_porte ?? true, esocial_ind_coop: e?.esocial_ind_coop ?? 0,
    esocial_ind_constr: e?.esocial_ind_constr ?? 0, cnae_preponderante: e?.cnae_preponderante ?? "", aliq_rat: e?.aliq_rat ? String(e.aliq_rat) : "",
    fap: e?.fap ? Number(e.fap).toFixed(4).replace(".", ",") : "",
  };
}

/** Problemas do Quadro Societário (as mesmas regras do servidor). */
function errosQuadro(f: Form) {
  const erros: string[] = [];
  if (!f.socios.length) return erros;
  if (f.socios.some((s) => !s.nome.trim())) erros.push("Informe o nome de todos os sócios.");
  const invalidos = f.socios.filter((s) => s.cpf && !cpfValido(s.cpf));
  if (invalidos.length) erros.push(`CPF inválido: ${invalidos.map((s) => s.cpf).join(", ")}.`);
  const cpfs = f.socios.map((s) => s.cpf.replace(/\D/g, "")).filter(Boolean);
  if (new Set(cpfs).size !== cpfs.length) erros.push("Há sócios com o mesmo CPF.");
  for (const s of f.socios) {
    const faltam = pendentes(s);
    if (faltam.length) erros.push(`Sócio ${s.nome.trim() || "sem nome"}: preencha ${faltam.join(", ")}.`);
  }
  for (const s of f.socios.filter((x) => x.tem_pro_labore)) {
    if (!s.cpf.trim()) erros.push(`Sócio ${s.nome.trim() || "sem nome"}: informe o CPF (obrigatório para quem tem pró-labore).`);
  }
  const resp = f.socios.filter((s) => s.responsavel_legal).length;
  if (resp > 1) erros.push("Só pode haver um responsável legal. Marque apenas um sócio como \"Sim\".");
  if (resp === 0) erros.push("Marque qual sócio é o responsável legal.");
  const soma = f.socios.reduce((t, s) => t + centavos(s.cotas), 0);
  if (soma !== centavos(f.capital))
    erros.push(`A soma das cotas dos sócios (${brl(soma / 100)}) deve ser igual ao capital social total (${brl(f.capital)}). Diferença: ${brl(Math.abs(centavos(f.capital) - soma) / 100)}.`);
  return erros;
}

export function CadastroEmpresa({ empresa, onFechar, onSalvo }: { empresa?: Empresa; onFechar: () => void; onSalvo: (e: Empresa) => void }) {
  const avisar = useAviso();
  const [form, setForm] = useState<Form>(() => formDe(empresa));
  const [aba, setAba] = useState<Aba>("empresa");
  const [salvando, setSalvando] = useState(false);
  const [consultando, setConsultando] = useState(false);
  const [tentouSalvar, setTentouSalvar] = useState(false);
  const [contadores, setContadores] = useState<Contador[]>([]);
  useEffect(() => { api.get<Contador[]>("/api/contadores").then(setContadores).catch(() => {}); }, []);
  const [planos, setPlanos] = useState<PlanoContas[]>([]);
  useEffect(() => { api.get<PlanoContas[]>("/api/planos-contas").then(setPlanos).catch(() => {}); }, []);
  const set = (p: Partial<Form>) => setForm((f) => ({ ...f, ...p }));
  const setSocio = (i: number, p: Partial<SocioForm>) => setForm((f) => ({ ...f, socios: f.socios.map((s, j) => (j === i ? { ...s, ...p } : s)) }));

  const cnaes = form.cnaes ?? empresa?.cnaes ?? [];
  const erros = useMemo(() => errosQuadro(form), [form]);
  // Competência início é obrigatória ao cadastrar empresa nova
  const faltaCompInicio = !empresa && !/^\d{4}-\d{2}$/.test(form.competencia_inicio);
  const erroEmpresa = !form.razao_social.trim() || !form.cnpj.trim() || (!!form.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email)) || faltaCompInicio;

  const consultar = async () => {
    setConsultando(true);
    try {
      const d = await api.get<any>(`/api/empresas/consulta-cnpj/${form.cnpj.replace(/\D/g, "")}`);
      setForm((f) => {
        const daReceita: SocioForm[] = (d.socios ?? []).map(socioDe);
        const nomes = new Set(f.socios.map((s) => s.nome.trim().toUpperCase()));
        // Mantém o que já foi digitado e só acrescenta sócios novos
        const socios = f.socios.length ? [...f.socios, ...daReceita.filter((s) => !nomes.has(s.nome.toUpperCase())).map((s) => ({ ...s, responsavel_legal: false, cotas: 0 }))] : daReceita;
        return { ...f, razao_social: d.razao_social, nome_fantasia: d.nome_fantasia ?? "", municipio: d.municipio ?? "", uf: d.uf ?? "",
          data_abertura: d.data_abertura ?? "", cnaes: d.cnaes, logradouro: d.logradouro ?? "", numero: d.numero ?? "",
          complemento: d.complemento ?? "", bairro: d.bairro ?? "", cep: fmtCep(d.cep ?? ""),
          telefone: d.telefone ?? f.telefone, email: d.email ?? f.email, natureza_juridica: d.natureza_juridica ?? f.natureza_juridica,
          capital: f.capital || Number(d.capital_social || 0), socios };
      });
      avisar("ok", `Dados de ${d.razao_social} preenchidos pela Receita${d.socios?.length ? ` (${d.socios.length} sócio(s))` : ""}`);
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  const salvar = async () => {
    setTentouSalvar(true);
    if (erroEmpresa) { setAba("empresa"); avisar("erro", faltaCompInicio ? "Informe a Competência início (mês/ano) na aba Empresa" : "Confira CNPJ, razão social e e-mail na aba Empresa"); return; }
    if (erros.length) { setAba("quadro"); avisar("erro", erros[0]); return; }
    setSalvando(true);
    const nulo = (v: string) => v.trim() || null;
    try {
      const corpo = {
        codigo: nulo(form.codigo), cnpj: form.cnpj, razao_social: form.razao_social, nome_fantasia: nulo(form.nome_fantasia),
        municipio: nulo(form.municipio), uf: nulo(form.uf), data_abertura: form.data_abertura || null,
        anexo_padrao: form.anexo_padrao, fator_r: form.fator_r, anexo_manual: form.anexo_manual, tributacao_anexo: form.tributacao_anexo, ativa: form.ativa,
        cnaes: form.cnaes ?? undefined, cep: form.cep.replace(/\D/g, "") || null, logradouro: nulo(form.logradouro),
        numero: nulo(form.numero), complemento: nulo(form.complemento), bairro: nulo(form.bairro), contador_id: form.contador_id,
        plano_contas_id: form.plano_contas_id ?? (!empresa && planos.length === 1 ? planos[0].id : null),
        telefone: nulo(form.telefone), email: nulo(form.email), natureza_juridica: nulo(form.natureza_juridica),
        competencia_inicio: form.competencia_inicio || null, capital_social: form.capital ? form.capital.toFixed(2) : null,
        observacao: nulo(form.observacao),
        esocial_ini_valid: form.esocial_ini_valid || null, esocial_class_trib: form.esocial_class_trib || null, esocial_ind_des_folha: form.esocial_ind_des_folha,
        esocial_ind_opt_reg_eletron: form.esocial_ind_opt_reg_eletron, esocial_ind_porte: form.esocial_ind_porte, esocial_ind_coop: form.esocial_ind_coop,
        esocial_ind_constr: form.esocial_ind_constr, cnae_preponderante: form.cnae_preponderante.replace(/\D/g, "") || null,
        aliq_rat: form.aliq_rat ? Number(form.aliq_rat) : null, fap: form.fap ? form.fap.replace(",", ".") : null,
        socios: form.socios.map((s) => ({ id: s.id, cpf: s.cpf.replace(/\D/g, "") || null, nome: s.nome, qualificacao: nulo(s.qualificacao),
          responsavel_legal: s.responsavel_legal, valor_cotas: s.cotas.toFixed(2), tem_pro_labore: s.tem_pro_labore,
          valor_pro_labore: s.tem_pro_labore ? s.valor_pro_labore.toFixed(2) : null, dependentes_irrf: s.dependentes_irrf,
          ...Object.fromEntries(CAMPOS_PESSOAIS.map((c) => [c, c === "cep" ? s.cep.replace(/\D/g, "") || null : s[c].trim() || null])) })),
      };
      const r = empresa ? await api.put<Empresa>(`/api/empresas/${empresa.id}`, corpo) : await api.post<Empresa>("/api/empresas", corpo);
      avisar("ok", "Empresa salva");
      onSalvo(r);
    } catch (e) {
      const msg = (e as Error).message;
      if (/sócio|cota|capital|CPF|responsável|pró-labore/i.test(msg)) setAba("quadro");
      else if (/RAT|FAP|CNAE preponderante|Classificação tributária|Início da validade/i.test(msg)) setAba("esocial");
      avisar("erro", msg);
    } finally {
      setSalvando(false);
    }
  };

  const abas: { id: Aba; rotulo: string; icone: ReactNode; contador?: number; erro?: boolean }[] = [
    { id: "empresa", rotulo: "Empresa", icone: <Building2 />, erro: tentouSalvar && erroEmpresa },
    { id: "atividades", rotulo: "Atividades", icone: <Briefcase />, contador: cnaes.length },
    { id: "quadro", rotulo: "Quadro Societário", icone: <Users />, contador: form.socios.length, erro: erros.length > 0 },
    { id: "esocial", rotulo: "e-Social", icone: <BadgeCheck />, erro: false },
    { id: "observacao", rotulo: "Observação", icone: <NotebookPen />, erro: false },
  ];
  const iniciais = (form.nome_fantasia || form.razao_social || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase();

  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-10 backdrop-blur-sm" onMouseDown={onFechar}>
      <div className="surgir w-full max-w-4xl overflow-hidden rounded-3xl bg-white shadow-2xl shadow-marca-950/20" onMouseDown={(e) => e.stopPropagation()}>
        {/* Cabeçalho com a identidade da empresa */}
        <div className="relative overflow-hidden bg-gradient-to-br from-marca-700 via-marca-800 to-marca-950 px-6 pb-14 pt-5 text-white">
          <div className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-orange-400/25 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 left-10 h-48 w-48 rounded-full bg-marca-400/30 blur-3xl" />
          <div className="relative flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-white/15 text-lg font-semibold ring-1 ring-white/25 backdrop-blur">{iniciais}</div>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-medium uppercase tracking-[0.14em] text-marca-200">{empresa ? "Editar empresa" : "Nova empresa"}</p>
              <h3 className="truncate text-xl font-semibold">{form.razao_social || "Cadastro de empresa"}</h3>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-marca-100">
                {form.cnpj && <span className="font-mono">{form.cnpj}</span>}
                {form.natureza_juridica && <span>· {form.natureza_juridica}</span>}
                <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-medium ring-1 ${form.ativa ? "bg-emerald-400/15 text-emerald-100 ring-emerald-300/30" : "bg-white/10 text-slate-200 ring-white/20"}`}>
                  <span className={`h-1.5 w-1.5 rounded-full ${form.ativa ? "bg-emerald-300" : "bg-slate-300"}`} />{form.ativa ? "Ativo" : "Inativo"}
                </span>
              </div>
            </div>
            <button onClick={onFechar} className="rounded-lg p-1.5 text-marca-100 transition hover:bg-white/10 hover:text-white"><X className="h-5 w-5" /></button>
          </div>
        </div>

        {/* Abas */}
        <div className="relative -mt-9 px-6">
          <div role="tablist" className="flex gap-1 rounded-2xl border border-slate-200/80 bg-white/95 p-1.5 shadow-lg shadow-marca-900/10 backdrop-blur">
            {abas.map((a) => {
              const ativa = aba === a.id;
              return (
                <button key={a.id} role="tab" aria-selected={ativa} type="button" onClick={() => setAba(a.id)}
                  className={`relative flex flex-1 items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium transition [&>svg]:h-4 [&>svg]:w-4 ${ativa
                    ? "bg-gradient-to-b from-marca-500 to-marca-700 text-white shadow-md shadow-marca-700/30"
                    : "text-slate-500 hover:bg-marca-50 hover:text-marca-700"}`}>
                  {a.icone}<span className="whitespace-nowrap">{a.rotulo}</span>
                  {!!a.contador && <span className={`rounded-full px-1.5 text-[11px] font-semibold tabular-nums ${ativa ? "bg-white/20" : "bg-slate-100 text-slate-500"}`}>{a.contador}</span>}
                  {a.erro && <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-rose-500 ring-2 ring-white" title="Há pendências nesta aba" />}
                </button>
              );
            })}
          </div>
        </div>

        <div key={aba} className="surgir min-h-[26rem] px-6 pb-2 pt-6">
          {aba === "empresa" && <AbaEmpresa form={form} set={set} consultar={consultar} consultando={consultando} contadores={contadores} planos={planos} novo={!empresa} tentou={tentouSalvar} />}
          {aba === "atividades" && <AbaAtividades form={form} set={set} cnaes={cnaes} />}
          {aba === "quadro" && <AbaQuadro form={form} set={set} setSocio={setSocio} erros={erros} />}
          {aba === "esocial" && <AbaEsocial form={form} set={set} cnaes={cnaes} />}
          {aba === "observacao" && (
            <div>
              <Secao titulo="Observação" dica="Anotações internas do escritório sobre este cliente." />
              <textarea className="input min-h-72 resize-y leading-relaxed" value={form.observacao} placeholder="Escreva aqui o que for útil lembrar sobre esta empresa…"
                onChange={(e) => set({ observacao: e.target.value })} />
              <p className="mt-1 text-right text-xs text-slate-400">{form.observacao.length.toLocaleString("pt-BR")} caractere(s)</p>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/60 px-6 py-4">
          <p className="text-xs text-slate-400">
            {erros.length > 0 ? <span className="inline-flex items-center gap-1 text-rose-600"><AlertTriangle className="h-3.5 w-3.5" />Quadro Societário com pendências</span>
              : "Os dados da Receita são preenchidos pelo botão Buscar, na aba Empresa."}
          </p>
          <div className="flex gap-2">
            <Botao type="button" variante="secundario" onClick={onFechar}>Cancelar</Botao>
            <Botao type="button" carregando={salvando} onClick={salvar}>Salvar</Botao>
          </div>
        </div>
      </div>
    </div>
  );
}

function Secao({ titulo, dica, acao }: { titulo: string; dica?: string; acao?: ReactNode }) {
  return (
    <div className="mb-3 flex items-end justify-between gap-3">
      <div>
        <h4 className="flex items-center gap-2 text-sm font-semibold text-slate-800"><span className="h-4 w-1 rounded-full bg-gradient-to-b from-marca-500 to-orange-400" />{titulo}</h4>
        {dica && <p className="mt-0.5 pl-3 text-xs text-slate-400">{dica}</p>}
      </div>
      {acao}
    </div>
  );
}

type PropsAba = { form: Form; set: (p: Partial<Form>) => void };

function AbaEmpresa({ form, set, consultar, consultando, contadores, planos, novo, tentou }: PropsAba & { consultar: () => void; consultando: boolean; contadores: Contador[]; planos: PlanoContas[]; novo: boolean; tentou: boolean }) {
  const invalido = (cond: boolean) => (tentou && cond ? " border-rose-300! ring-4 ring-rose-50" : "");
  return (
    <div className="space-y-6">
      <div>
        <Secao titulo="Identificação" />
        <div className="grid grid-cols-6 gap-4">
          <div className="col-span-1"><Campo rotulo="Código"><input className="input" value={form.codigo} onChange={(e) => set({ codigo: e.target.value })} /></Campo></div>
          <div className="col-span-3"><Campo rotulo="CNPJ">
            <div className="flex gap-2">
              <input className={"input font-mono" + invalido(!form.cnpj.trim())} value={form.cnpj} onChange={(e) => set({ cnpj: e.target.value })} placeholder="00.000.000/0000-00" />
              <Botao type="button" variante="secundario" carregando={consultando} onClick={consultar} icone={<Search className="h-4 w-4" />} title="Preenche os dados pela Receita (OpenCNPJ)">Buscar</Botao>
            </div>
          </Campo></div>
          <div className="col-span-2"><Campo rotulo="Início das atividades"><input type="date" className="input" value={form.data_abertura} onChange={(e) => set({ data_abertura: e.target.value })} /></Campo></div>
          <div className="col-span-6"><Campo rotulo="Razão social"><input className={"input" + invalido(!form.razao_social.trim())} value={form.razao_social} onChange={(e) => set({ razao_social: e.target.value })} /></Campo></div>
          <div className="col-span-3"><Campo rotulo="Nome fantasia"><input className="input" value={form.nome_fantasia} onChange={(e) => set({ nome_fantasia: e.target.value })} /></Campo></div>
          <div className="col-span-3"><Campo rotulo="Natureza jurídica"><input className="input" value={form.natureza_juridica} onChange={(e) => set({ natureza_juridica: e.target.value })} placeholder="Ex.: Sociedade Empresária Limitada" /></Campo></div>
        </div>
      </div>

      <div>
        <Secao titulo="Endereço" />
        <div className="grid grid-cols-6 gap-4">
          <div className="col-span-4"><Campo rotulo="Município"><input className="input" value={form.municipio} onChange={(e) => set({ municipio: e.target.value })} /></Campo></div>
          <div className="col-span-1"><Campo rotulo="UF"><input className="input" maxLength={2} value={form.uf} onChange={(e) => set({ uf: e.target.value.toUpperCase() })} /></Campo></div>
          <div className="col-span-1"><Campo rotulo="CEP"><input className="input" value={form.cep} onChange={(e) => set({ cep: fmtCep(e.target.value) })} placeholder="00000-000" /></Campo></div>
          <div className="col-span-5"><Campo rotulo="Logradouro"><input className="input" value={form.logradouro} onChange={(e) => set({ logradouro: e.target.value })} placeholder="Rua, avenida…" /></Campo></div>
          <div className="col-span-1"><Campo rotulo="Número"><input className="input" value={form.numero} onChange={(e) => set({ numero: e.target.value })} /></Campo></div>
          <div className="col-span-3"><Campo rotulo="Complemento"><input className="input" value={form.complemento} onChange={(e) => set({ complemento: e.target.value })} placeholder="Sala, andar, bloco…" /></Campo></div>
          <div className="col-span-3"><Campo rotulo="Bairro"><input className="input" value={form.bairro} onChange={(e) => set({ bairro: e.target.value })} /></Campo></div>
        </div>
      </div>

      <div>
        <Secao titulo="Contato e relacionamento" />
        <div className="grid grid-cols-6 gap-4">
          <div className="col-span-3"><Campo rotulo="Telefone">
            <div className="relative"><Phone className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input className="input" style={{ paddingLeft: "2.25rem" }} value={form.telefone} onChange={(e) => set({ telefone: e.target.value })} placeholder="(00) 0000-0000" /></div>
          </Campo></div>
          <div className="col-span-3"><Campo rotulo="E-mail">
            <div className="relative"><Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input className={"input" + invalido(!!form.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email))} style={{ paddingLeft: "2.25rem" }} type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} placeholder="contato@empresa.com.br" /></div>
          </Campo></div>
          <div className="col-span-3"><Campo rotulo="Contador responsável" dica={contadores.length ? undefined : "Cadastre em Cadastros › Contadores"}>
            <select className="input" value={form.contador_id ?? (contadores.length === 1 && novo ? contadores[0].id : "")}
              onChange={(e) => set({ contador_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">— nenhum —</option>
              {contadores.map((c) => <option key={c.id} value={c.id}>{c.codigo ? `${c.codigo} · ` : ""}{c.nome}{c.crc ? ` (CRC ${c.crc})` : ""}</option>)}
            </select>
          </Campo></div>
          <div className="col-span-2"><Campo rotulo={novo ? "Competência início *" : "Competência início"}
            dica={form.competencia_inicio ? "A empresa só aparece nas telas a partir deste mês" : novo ? "Obrigatório: mês/ano em que passou a ser cliente" : "Vazio: aparece em todas as competências"}>
            <input type="month" className={"input" + invalido(novo && !/^\d{4}-\d{2}$/.test(form.competencia_inicio))} value={form.competencia_inicio}
              onChange={(e) => set({ competencia_inicio: e.target.value })} title="Mês/ano em que a empresa passou a ser cliente" /></Campo></div>
          <div className="col-span-1"><Campo rotulo="Situação">
            <select className="input" value={form.ativa ? "1" : "0"} onChange={(e) => set({ ativa: e.target.value === "1" })}>
              <option value="1">Ativo</option><option value="0">Inativo</option>
            </select>
          </Campo></div>
          <div className="col-span-3"><Campo rotulo="Plano de Contas" dica={planos.length ? "Plano usado pela empresa (Contábil › Plano de Contas)" : "Cadastre em Contábil › Plano de Contas"}>
            <select className="input" value={form.plano_contas_id ?? (planos.length === 1 && novo ? planos[0].id : "")}
              onChange={(e) => set({ plano_contas_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">— nenhum —</option>
              {planos.map((p) => <option key={p.id} value={p.id}>{p.codigo} · {p.nome}</option>)}
            </select>
          </Campo></div>
        </div>
      </div>
    </div>
  );
}

function AbaAtividades({ form, set, cnaes }: PropsAba & { cnaes: CnaeEmpresa[] }) {
  return (
    <div className="space-y-5">
      <Secao titulo="Atividades (CNAE)" dica={form.cnaes ? "Vindos da consulta da Receita, ainda não salvos." : "Fator R e Anexo vêm do menu CNAE. Para mudar, classifique o CNAE lá."} />
      {cnaes.length === 0 ? (
        <div className="flex flex-col items-center rounded-2xl border border-dashed border-slate-200 py-12 text-center">
          <Briefcase className="mb-2 h-8 w-8 text-marca-300" />
          <p className="text-sm font-medium text-slate-600">Nenhum CNAE ainda</p>
          <p className="text-xs text-slate-400">Use o botão Buscar na aba Empresa para trazer as atividades da Receita.</p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200">
          <div className="max-h-80 overflow-y-auto">
            <table className="tabela">
              <thead><tr><th>CNAE</th><th>Descrição</th><th>Fator R</th><th>Anexo</th></tr></thead>
              <tbody>
                {cnaes.map((c) => (
                  <tr key={c.codigo} className={c.principal ? "bg-marca-50/40" : ""}>
                    <td className="whitespace-nowrap font-mono text-xs">{c.formatado}{c.principal && <div className="mt-1 font-sans"><Selo cor="verde">principal</Selo></div>}</td>
                    <td className="text-xs">{c.descricao}</td>
                    <td className="text-xs">{c.situacao === null ? "—" : c.fator_r ? <Selo cor="azul">Sim</Selo> : "Não"}</td>
                    <td><SeloCnae c={c} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* v0.18.0: Tributação Simples Nacional: uma opção ou a outra (botões de seleção) */}
      <Secao titulo="Tributação Simples Nacional" dica="Escolha uma opção. Ela define o anexo de cada nota na apuração e na tela de Notas Fiscais." />
      <div role="radiogroup" aria-label="Tributação Simples Nacional" className="space-y-3">
        <div className={`rounded-2xl border p-4 transition ${form.tributacao_anexo === "padrao" ? "border-marca-300 bg-marca-50/50 ring-2 ring-marca-100" : "border-slate-200 bg-white"}`}>
          <label className="flex cursor-pointer items-center gap-3 text-sm">
            <input type="radio" name="tributacao_anexo" className="h-4 w-4 accent-marca-600" checked={form.tributacao_anexo === "padrao"} onChange={() => set({ tributacao_anexo: "padrao" })} />
            <span><b className="font-medium text-slate-800">Anexo padrão automático</b><span className="block text-xs text-slate-500">Segue a classificação do CNAE principal</span></span>
            <span className="ml-auto"><Selo cor={form.tributacao_anexo === "padrao" ? "azul" : "slate"}>{form.fator_r ? "III ou V (Fator R)" : `Anexo ${form.anexo_padrao}`}</Selo></span>
          </label>
          <div className="mt-3 border-t border-slate-200/70 pl-7 pt-3">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
              <input type="checkbox" checked={form.anexo_manual} onChange={(e) => set({ anexo_manual: e.target.checked })} />
              Escolher o anexo padrão à mão (em vez do CNAE principal)
              {form.tributacao_anexo === "servico" && <span className="text-slate-400">· usado nas notas de serviço sem anexo</span>}
            </label>
            {form.anexo_manual && (
              <div className="mt-3 grid grid-cols-2 gap-4">
                <Campo rotulo="Anexo padrão">
                  <select className="input" value={form.anexo_padrao} onChange={(e) => set({ anexo_padrao: e.target.value })}>
                    {["I", "II", "III", "IV", "V"].map((a) => <option key={a} value={a}>Anexo {a}</option>)}
                  </select>
                </Campo>
                <label className="mt-6 flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={form.fator_r} onChange={(e) => set({ fator_r: e.target.checked })} /> Sujeita ao Fator R
                </label>
              </div>
            )}
          </div>
        </div>
        <label className={`flex cursor-pointer items-center gap-3 rounded-2xl border p-4 text-sm transition ${form.tributacao_anexo === "servico" ? "border-marca-300 bg-marca-50/50 ring-2 ring-marca-100" : "border-slate-200 bg-white"}`}>
          <input type="radio" name="tributacao_anexo" className="h-4 w-4 accent-marca-600" checked={form.tributacao_anexo === "servico"} onChange={() => set({ tributacao_anexo: "servico" })} />
          <span>
            <b className="font-medium text-slate-800">Tributar conforme anexo do serviço</b>
            <span className="block text-xs text-slate-500">Cada nota segue o anexo do serviço dela (Tributário › Serviço). Serviço com Fator R vai ao III ou V pelo Fator R do mês; serviço sem anexo usa o anexo padrão.</span>
          </span>
        </label>
      </div>
    </div>
  );
}

function AbaQuadro({ form, set, setSocio, erros }: PropsAba & { setSocio: (i: number, p: Partial<SocioForm>) => void; erros: string[] }) {
  const soma = form.socios.reduce((t, s) => t + s.cotas, 0);
  const participacao = (v: number) => (form.capital > 0 ? (v / form.capital) * 100 : 0);
  const resp = form.socios.filter((s) => s.responsavel_legal).length;
  const fecha = form.socios.length > 0 && centavos(soma) === centavos(form.capital);
  const incluir = () => set({ socios: [...form.socios, { ...(Object.fromEntries(CAMPOS_PESSOAIS.map((c) => [c, ""])) as DadosPessoais), pais: "Brasil",
    chave: novaChave(), cpf: "", nome: "", qualificacao: "", responsavel_legal: form.socios.length === 0, cotas: form.socios.length === 0 ? form.capital : 0,
    tem_pro_labore: false, valor_pro_labore: 0, dependentes_irrf: 0 }] });

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-3 gap-4">
        <div className="col-span-1 rounded-2xl border border-marca-100 bg-gradient-to-br from-marca-50 to-white p-4">
          <span className="mb-1 flex items-center gap-1.5 text-xs font-medium text-marca-700"><Landmark className="h-3.5 w-3.5" />Capital Social Total</span>
          <InputMoeda valor={form.capital} onValor={(v) => set({ capital: v })} placeholder="0,00" />
        </div>
        <div className="col-span-2 rounded-2xl border border-slate-200 p-4">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-medium text-slate-600">Distribuição do capital</span>
            <span className={`inline-flex items-center gap-1 font-medium ${fecha ? "text-emerald-600" : "text-slate-500"}`}>
              {fecha && <CheckCircle2 className="h-3.5 w-3.5" />}{brl(soma)} de {brl(form.capital)}
            </span>
          </div>
          <div className="flex h-3 overflow-hidden rounded-full bg-slate-100">
            {form.socios.map((s, i) => {
              const w = form.capital > 0 ? Math.min(100, participacao(s.cotas)) : 0;
              return w > 0 ? <div key={i} className={`${CORES[i % CORES.length]} transition-all`} style={{ width: `${w}%` }} title={`${s.nome || "Sócio"}: ${pct(participacao(s.cotas))}`} /> : null;
            })}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
            {form.socios.map((s, i) => (
              <span key={i} className="inline-flex items-center gap-1.5 text-[11px] text-slate-500">
                <span className={`h-2 w-2 rounded-full ${CORES[i % CORES.length]}`} />{(s.nome || "Sócio").split(" ")[0]} {pct(participacao(s.cotas))}
              </span>
            ))}
            {!form.socios.length && <span className="text-[11px] text-slate-400">Inclua os sócios para ver a participação de cada um.</span>}
          </div>
        </div>
      </div>

      <Secao titulo="Sócios" dica="Participação % = valor das cotas ÷ capital social total."
        acao={<Botao type="button" icone={<Plus className="h-4 w-4" />} onClick={incluir}>Incluir Sócio</Botao>} />

      {erros.length > 0 && (
        <div className="flex gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <ul className="space-y-0.5">{erros.map((e) => <li key={e}>{e}</li>)}</ul>
        </div>
      )}

      {form.socios.length === 0 ? (
        <div className="flex flex-col items-center rounded-2xl border border-dashed border-slate-200 py-10 text-center">
          <UserRound className="mb-2 h-8 w-8 text-marca-300" />
          <p className="text-sm font-medium text-slate-600">Nenhum sócio cadastrado</p>
          <p className="text-xs text-slate-400">Clique em Incluir Sócio, ou use Buscar na aba Empresa para trazer os sócios da Receita.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {form.socios.map((s, i) => (
            <CartaoSocio key={s.chave} s={s} i={i} participacao={participacao(s.cotas)} respDuplicado={s.responsavel_legal && resp > 1}
              onMudar={(p) => setSocio(i, p)} onRemover={() => set({ socios: form.socios.filter((_, j) => j !== i) })} />
          ))}
          <div className={`flex items-center justify-end gap-6 rounded-2xl px-4 py-3 text-sm font-semibold ${fecha ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-600"}`}>
            <span className="text-xs uppercase tracking-wider opacity-70">Total</span>
            <span className="tabular-nums">{brl(soma)}</span>
            <span className="w-20 text-right tabular-nums">{pct(participacao(soma))}</span>
          </div>
        </div>
      )}
    </div>
  );
}

function CartaoSocio({ s, i, participacao, respDuplicado, onMudar, onRemover }: {
  s: SocioForm; i: number; participacao: number; respDuplicado: boolean; onMudar: (p: Partial<SocioForm>) => void; onRemover: () => void;
}) {
  const avisar = useAviso();
  const faltam = pendentes(s);
  const faltamEsocial = pendentesEsocial(s);
  const [aberto, setAberto] = useState(faltam.length > 0);
  const [buscando, setBuscando] = useState(false);
  const cpfRuim = !!s.cpf && !cpfValido(s.cpf);
  const req = (v: string) => (!v.trim() ? " border-amber-300! bg-amber-50/40" : "");

  const buscarCep = async (cep = s.cep) => {
    const d = cep.replace(/\D/g, "");
    if (d.length !== 8) { avisar("erro", "Informe o CEP com 8 dígitos"); return; }
    setBuscando(true);
    try {
      const r = await api.get<any>(`/api/empresas/consulta-cep/${d}`);
      onMudar({ cep: fmtCep(d), logradouro: r.logradouro ?? s.logradouro, complemento: s.complemento || (r.complemento ?? ""), bairro: r.bairro ?? s.bairro,
        municipio: r.municipio ?? s.municipio, uf: r.uf ?? s.uf, pais: r.pais ?? s.pais });
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setBuscando(false);
    }
  };

  return (
    <div className={`overflow-hidden rounded-2xl border bg-white transition ${faltam.length ? "border-amber-200" : "border-slate-200"} ${aberto ? "shadow-md shadow-marca-900/5" : ""}`}>
      <div className="flex items-center gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-2">
        <span className={`h-2.5 w-2.5 rounded-full ${CORES[i % CORES.length]}`} />
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Sócio {i + 1}</span>
        {s.qualificacao && <span className="text-xs text-slate-400">· {s.qualificacao}</span>}
        {s.responsavel_legal && !respDuplicado && <Selo cor="azul">responsável legal</Selo>}
        {s.tem_pro_labore && <Selo cor="verde">pró-labore {s.valor_pro_labore ? brl(s.valor_pro_labore) : ""}</Selo>}
        <span className="ml-auto" />
        {faltamEsocial.length > 0 && <span title={`Para o e-Social falta: ${faltamEsocial.join(", ")}`}><Selo cor="amarelo">e-Social: {faltamEsocial.length} pendência(s)</Selo></span>}
        {faltam.length > 0 ? <Selo cor="amarelo">{faltam.length} campo(s) obrigatório(s)</Selo> : <Selo cor="verde">completo</Selo>}
        <button type="button" onClick={() => setAberto((a) => !a)} title={aberto ? "Recolher" : "Ver dados pessoais e endereço"}
          className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white hover:text-marca-700"><ChevronDown className={`h-4 w-4 transition ${aberto ? "rotate-180" : ""}`} /></button>
        <button type="button" title="Remover sócio" onClick={onRemover} className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600"><Trash2 className="h-4 w-4" /></button>
      </div>

      <div className="grid grid-cols-12 items-end gap-3 px-4 pt-3 pb-4">
        <div className="col-span-3"><Campo rotulo="Nome *">
          <input className={`input ${!s.nome.trim() ? "border-rose-300!" : ""}`} value={s.nome} placeholder="Nome do sócio" onChange={(e) => onMudar({ nome: e.target.value })} />
        </Campo></div>
        <div className="col-span-2"><Campo rotulo={s.tem_pro_labore ? "CPF *" : "CPF"}>
          <input className={`input font-mono text-[11px] tracking-tight ${cpfRuim ? "border-rose-300! ring-4 ring-rose-50" : ""}`} style={{ paddingLeft: "0.5rem", paddingRight: "0.5rem" }} value={s.cpf}
            placeholder={s.cpf_parcial ? s.cpf_parcial.replace(/(.{3})(.{3})(.{3})(.{2})/, "$1.$2.$3-$4") : "000.000.000-00"}
            title={s.cpf_parcial ? "A Receita divulga o CPF só parcialmente. Complete com o CPF do sócio." : undefined}
            onChange={(e) => onMudar({ cpf: mascaraCpf(e.target.value) })} />
        </Campo></div>
        <div className="col-span-2">
          <span className="label">Responsável legal</span>
          <SimNao valor={s.responsavel_legal} onValor={(v) => onMudar({ responsavel_legal: v })} erro={respDuplicado} />
        </div>
        <div className="col-span-2">
          <span className="label">Tem pró-labore?</span>
          <SimNao valor={s.tem_pro_labore} onValor={(v) => { onMudar({ tem_pro_labore: v, esocial_categoria: v && !s.esocial_categoria ? "723" : s.esocial_categoria }); }} />
        </div>
        <div className="col-span-2"><span className="label">Valor cotas</span><InputMoeda valor={s.cotas} onValor={(v) => onMudar({ cotas: v })} placeholder="0,00" /></div>
        <div className="col-span-1 text-right">
          <span className="label">Partic.</span>
          <p className="py-2 text-sm font-semibold tabular-nums text-slate-700">{pct(participacao)}</p>
        </div>
      </div>

      {s.tem_pro_labore && (
        <p className="flex items-center gap-1.5 border-t border-emerald-100 bg-emerald-50/40 px-4 py-2 text-xs text-emerald-700">
          <HandCoins className="h-3.5 w-3.5" />Valor, início, categoria e demais dados do pró-labore ficam no menu <b>Trabalhista › Cadastro Pró-labore</b>.
        </p>
      )}

      {aberto && (
        <div className="surgir border-t border-dashed border-slate-200 bg-gradient-to-b from-slate-50/60 to-white px-4 pt-3 pb-4">
          <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-marca-700"><MapPin className="h-3.5 w-3.5" />Endereço</p>
          <div className="grid grid-cols-12 gap-3">
            <div className="col-span-3"><Campo rotulo="CEP *">
              <div className="flex gap-1.5">
                <input className={"input" + req(s.cep)} value={s.cep} placeholder="00000-000"
                  onChange={(e) => { const v = fmtCep(e.target.value); onMudar({ cep: v }); if (v.replace(/\D/g, "").length === 8 && v !== s.cep) buscarCep(v); }} />
                <Botao type="button" variante="secundario" className="px-2.5!" carregando={buscando} onClick={() => buscarCep()} title="Buscar endereço pelo CEP" icone={!buscando && <Search className="h-4 w-4" />} />
              </div>
            </Campo></div>
            <div className="col-span-7"><Campo rotulo="Logradouro"><input className="input" value={s.logradouro} onChange={(e) => onMudar({ logradouro: e.target.value })} placeholder="Rua, avenida…" /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Número"><input className="input" value={s.numero} onChange={(e) => onMudar({ numero: e.target.value })} /></Campo></div>
            <div className="col-span-4"><Campo rotulo="Complemento"><input className="input" value={s.complemento} onChange={(e) => onMudar({ complemento: e.target.value })} placeholder="Apto, bloco…" /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Bairro"><input className="input" value={s.bairro} onChange={(e) => onMudar({ bairro: e.target.value })} /></Campo></div>
            <div className="col-span-5"><Campo rotulo="Município"><input className="input" value={s.municipio} onChange={(e) => onMudar({ municipio: e.target.value })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="UF *">
              <select className={"input" + req(s.uf)} value={s.uf} onChange={(e) => onMudar({ uf: e.target.value })}>
                <option value="">—</option>{UFS.map((u) => <option key={u} value={u}>{u}</option>)}
              </select>
            </Campo></div>
            <div className="col-span-3"><Campo rotulo="País *"><input className={"input" + req(s.pais)} value={s.pais} onChange={(e) => onMudar({ pais: e.target.value })} /></Campo></div>
          </div>
          <p className="mt-4 mb-2 flex items-center gap-1.5 text-xs font-semibold text-marca-700"><IdCard className="h-3.5 w-3.5" />Dados pessoais</p>
          <div className="grid grid-cols-12 gap-3">
            <div className="col-span-3"><Campo rotulo="Data de nascimento *"><input type="date" className={"input" + req(s.data_nascimento)} value={s.data_nascimento} onChange={(e) => onMudar({ data_nascimento: e.target.value })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Estado civil *">
              <select className={"input" + req(s.estado_civil)} value={s.estado_civil} onChange={(e) => onMudar({ estado_civil: e.target.value })}>
                <option value="">Selecione…</option>{ESTADOS_CIVIS.map((o) => <option key={o}>{o}</option>)}
              </select>
            </Campo></div>
            <div className="col-span-2"><Campo rotulo="Raça/Cor *">
              <select className={"input" + req(s.raca_cor)} value={s.raca_cor} onChange={(e) => onMudar({ raca_cor: e.target.value })}>
                <option value="">Selecione…</option>{RACAS_CORES.map((o) => <option key={o}>{o}</option>)}
              </select>
            </Campo></div>
            <div className="col-span-4"><Campo rotulo="Grau de instrução *">
              <select className={"input" + req(s.grau_instrucao)} value={s.grau_instrucao} onChange={(e) => onMudar({ grau_instrucao: e.target.value })}>
                <option value="">Selecione…</option>{GRAUS_INSTRUCAO.map((o) => <option key={o}>{o}</option>)}
              </select>
            </Campo></div>
          </div>
          <p className="mt-4 mb-2 flex items-center gap-1.5 text-xs font-semibold text-marca-700"><BadgeCheck className="h-3.5 w-3.5" />e-Social
            <span className="font-normal text-slate-400">{s.tem_pro_labore ? "(usados no S-2300)" : "(preencha se o sócio tiver pró-labore)"}</span></p>
          <div className="grid grid-cols-12 gap-3">
            <div className="col-span-2"><Campo rotulo={s.tem_pro_labore ? "Sexo *" : "Sexo"}>
              <select className={"input" + (s.tem_pro_labore ? req(s.sexo) : "")} value={s.sexo} onChange={(e) => onMudar({ sexo: e.target.value })}>
                <option value="">—</option><option value="M">Masculino</option><option value="F">Feminino</option>
              </select></Campo></div>
            <div className="col-span-4"><Campo rotulo="Nome social" dica="Opcional"><input className="input" maxLength={70} value={s.nome_social} onChange={(e) => onMudar({ nome_social: e.target.value })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="País de nascimento" dica="Tabela 06 · Brasil = 105"><input className="input" inputMode="numeric" maxLength={3} placeholder="105" value={s.pais_nascimento}
              onChange={(e) => onMudar({ pais_nascimento: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Nacionalidade" dica="Tabela 06 · Brasil = 105"><input className="input" inputMode="numeric" maxLength={3} placeholder="105" value={s.pais_nacionalidade}
              onChange={(e) => onMudar({ pais_nacionalidade: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Município (IBGE)" dica="Vazio: pelo nome e UF"><input className="input" inputMode="numeric" maxLength={7} value={s.cod_municipio}
              onChange={(e) => onMudar({ cod_municipio: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Telefone"><input className="input" value={s.telefone} placeholder="11999998888" onChange={(e) => onMudar({ telefone: e.target.value.replace(/\D/g, "").slice(0, 13) })} /></Campo></div>
            <div className="col-span-6"><Campo rotulo="E-mail"><input className="input" type="email" maxLength={60} value={s.email} onChange={(e) => onMudar({ email: e.target.value })} /></Campo></div>
            <div className="col-span-12">
              <span className="label">Pessoa com deficiência</span>
              <div className="flex flex-wrap gap-2">
                {DEFICIENCIAS.map(([v, r]) => {
                  const lista = s.deficiencias.split(",").filter(Boolean);
                  const marcado = lista.includes(v);
                  return (
                    <button key={v} type="button" onClick={() => onMudar({ deficiencias: (marcado ? lista.filter((x) => x !== v) : [...lista, v]).join(",") })}
                      className={`rounded-full px-3 py-1 text-xs font-medium ring-1 transition ${marcado ? "bg-marca-600 text-white ring-marca-600" : "bg-white text-slate-500 ring-slate-200 hover:text-marca-700"}`}>{r}</button>
                  );
                })}
                {!s.deficiencias && <span className="self-center text-xs text-slate-400">Nenhuma</span>}
              </div>
            </div>
          </div>
          <p className="mt-2 text-[11px] text-slate-400">* obrigatório</p>
        </div>
      )}
    </div>
  );
}

/** Botão de seleção Sim / Não. */
function SimNao({ valor, onValor, erro }: { valor: boolean; onValor: (v: boolean) => void; erro?: boolean }) {
  return (
    <div className={`flex rounded-lg p-0.5 ring-1 ${erro ? "bg-rose-50 ring-rose-200" : "bg-slate-100 ring-slate-200"}`}>
      {[true, false].map((v) => (
        <button key={String(v)} type="button" onClick={() => onValor(v)}
          className={`flex-1 rounded-md py-1.5 text-xs font-medium transition ${valor === v
            ? v ? (erro ? "bg-rose-500 text-white shadow-sm" : "bg-marca-600 text-white shadow-sm") : "bg-white text-slate-700 shadow-sm"
            : "text-slate-500 hover:text-slate-700"}`}>{v ? "Sim" : "Não"}</button>
      ))}
    </div>
  );
}

/** v0.13.0: dados do empregador para o e-Social (S-1000 e S-1005). */
function AbaEsocial({ form, set, cnaes }: PropsAba & { cnaes: CnaeEmpresa[] }) {
  const principal = cnaes.find((c) => c.principal);
  const comPro = form.socios.filter((s) => s.tem_pro_labore).length;
  return (
    <div className="space-y-6">
      <div className="flex gap-2.5 rounded-xl border border-marca-100 bg-marca-50/60 px-4 py-3 text-xs text-marca-800">
        <BadgeCheck className="mt-0.5 h-4 w-4 shrink-0" />
        <p>Estes dados vão nos eventos <b>S-1000</b> (informações do empregador) e <b>S-1005</b> (estabelecimento). Os sócios com pró-labore
          ({comPro}) vão no <b>S-2300</b>; rubricas, lotações e a geração dos XML ficam no menu <b>Trabalhista</b>.</p>
      </div>
      <div>
        <Secao titulo="Empregador (S-1000)" />
        <div className="grid grid-cols-6 gap-4">
          <div className="col-span-2"><Campo rotulo="Início da validade" dica="Mês/ano em que a empresa entrou no e-Social">
            <input type="month" className="input" value={form.esocial_ini_valid} onChange={(e) => set({ esocial_ini_valid: e.target.value })} /></Campo></div>
          <div className="col-span-4"><Campo rotulo="Classificação tributária" dica="Tabela 08 do e-Social">
            <select className="input" value={form.esocial_class_trib} onChange={(e) => set({ esocial_class_trib: e.target.value })}>
              <option value="">Selecione…</option>{CLASS_TRIB.map(([v, r]) => <option key={v} value={v}>{r}</option>)}
            </select></Campo></div>
          <div className="col-span-2"><Campo rotulo="Desoneração da folha">
            <select className="input" value={form.esocial_ind_des_folha} onChange={(e) => set({ esocial_ind_des_folha: Number(e.target.value) })}>
              <option value={0}>0 - Não aplicável</option><option value={1}>1 - Empresa enquadrada (Lei 12.546)</option><option value={2}>2 - Município enquadrado</option>
            </select></Campo></div>
          <div className="col-span-2"><Campo rotulo="Registro eletrônico de empregados">
            <select className="input" value={form.esocial_ind_opt_reg_eletron} onChange={(e) => set({ esocial_ind_opt_reg_eletron: Number(e.target.value) })}>
              <option value={0}>0 - Não optou</option><option value={1}>1 - Optou</option>
            </select></Campo></div>
          <div className="col-span-2"><Campo rotulo="Microempresa ou EPP">
            <SimNao valor={form.esocial_ind_porte} onValor={(v) => set({ esocial_ind_porte: v })} /></Campo></div>
          <div className="col-span-2"><Campo rotulo="Cooperativa">
            <select className="input" value={form.esocial_ind_coop} onChange={(e) => set({ esocial_ind_coop: Number(e.target.value) })}>
              <option value={0}>0 - Não é cooperativa</option><option value={1}>1 - De trabalho</option><option value={2}>2 - De produção</option><option value={3}>3 - Outras</option>
            </select></Campo></div>
          <div className="col-span-2"><Campo rotulo="Construtora">
            <select className="input" value={form.esocial_ind_constr} onChange={(e) => set({ esocial_ind_constr: Number(e.target.value) })}>
              <option value={0}>0 - Não é construtora</option><option value={1}>1 - Construtora</option>
            </select></Campo></div>
        </div>
      </div>
      <div>
        <Secao titulo="Estabelecimento (S-1005)" dica="CNPJ da empresa como estabelecimento único." />
        <div className="grid grid-cols-6 gap-4">
          <div className="col-span-2"><Campo rotulo="CNAE preponderante" dica={principal ? `Vazio: usa o principal (${principal.formatado})` : "Vazio: usa o CNAE principal"}>
            <input className="input font-mono" inputMode="numeric" maxLength={7} value={form.cnae_preponderante} placeholder={principal?.codigo}
              onChange={(e) => set({ cnae_preponderante: e.target.value.replace(/\D/g, "") })} /></Campo></div>
          <div className="col-span-2"><Campo rotulo="Alíquota RAT" dica="Só consulta: não vai no S-1005 (o e-Social usa a da legislação para o CNAE; diferente, só com processo)">
            <select className="input" value={form.aliq_rat} onChange={(e) => set({ aliq_rat: e.target.value })}>
              <option value="">—</option><option value="1">1%</option><option value="2">2%</option><option value="3">3%</option>
            </select></Campo></div>
          <div className="col-span-2"><Campo rotulo="FAP" dica="Só consulta: o e-Social usa o FAP oficial"><input className="input" value={form.fap} placeholder="1,0000"
            onChange={(e) => set({ fap: e.target.value.replace(/[^\d,]/g, "") })} /></Campo></div>
        </div>
      </div>
    </div>
  );
}
