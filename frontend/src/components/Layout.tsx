import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, Bell, Wallet, FileCode, FilePen, HandCoins, Layers, Receipt, Building2, Calculator, Check, ChevronDown, ChevronRight, Contact, Download, FileText, Gauge, KeyRound,
  FileSpreadsheet, LayoutDashboard, ListTree, LogOut, Radar, PanelLeftClose, PanelLeftOpen, PieChart, Scale, Search, Settings, SlidersHorizontal, Table2, Tags, TriangleAlert, UserRoundCheck, Users,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, compararCodigo, Empresa, fmtCnpj, fmtComp, ResumoAlertas } from "../api";
import { FiltroEmpresasMenu } from "./FiltroEmpresas";
import { CompetenciaMenu, CompetenciaTopo, TELAS_COMPETENCIA_TOPO, telaComCompetencia } from "./Competencia";
import { useApp, useCompetencia } from "../contexto";

type Atualizacao = { disponivel: boolean; versao_nova?: string; download?: string };
type Item = { para: string; rotulo: string; icone: typeof Bell; grupo: string; descricao: string; selo?: number };

const iniciais = (nome?: string) => (nome ?? "").replace(/\b(LTDA|ME|EPP|S\/?A|S\/S|EIRELI)\b/gi, "").trim().split(/\s+/).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";

export default function Layout() {
  const { usuario, setUsuario, empresas, empresasSel, filtroEmpresas, empresa, todas, setEmpresaId, competencia, setCompTela, setCompFiltro, empresaForaDaComp, todasEmpresas } = useApp();
  const [versao, setVersao] = useState("");
  const [atualizacao, setAtualizacao] = useState<Atualizacao | null>(null);
  const [alertas, setAlertas] = useState<ResumoAlertas | null>(null);
  const [paleta, setPaleta] = useState(false);
  const [recolhido, setRecolhido] = useState(() => localStorage.getItem("menuRecolhido") === "1");
  const alternarMenu = () => setRecolhido((r) => { localStorage.setItem("menuRecolhido", r ? "0" : "1"); return !r; });
  const local = useLocation();

  useEffect(() => {
    api.get<{ versao: string }>("/api/sistema/versao").then((v) => setVersao(v.versao));
    api.get<Atualizacao>("/api/sistema/atualizacao").then(setAtualizacao).catch(() => {});
  }, []);
  // contador de alertas da competência principal (atualiza ao trocar de tela)
  useEffect(() => {
    api.get<ResumoAlertas>(`/api/analise/alertas?competencia=${competencia}`).then(setAlertas).catch(() => {});
  }, [local.pathname, empresas.length, competencia]);
  // A competência trocada numa tela vale só enquanto o usuário está nela
  useEffect(() => {
    setCompTela((t) => (t && t.tela === local.pathname ? t : null));
  }, [local.pathname, setCompTela]);
  const competenciaNoTopo = TELAS_COMPETENCIA_TOPO.some((t) => local.pathname.startsWith(t));
  // Nas telas com competência só aparecem as empresas que já eram clientes nela (Competência início)
  const [compDaTela] = useCompetencia();
  const comCompetencia = telaComCompetencia(local.pathname);
  useEffect(() => { setCompFiltro(comCompetencia ? compDaTela : null); }, [comCompetencia, compDaTela, setCompFiltro]);

  // Ctrl+K / Cmd+K abre a busca rápida
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPaleta((p) => !p); }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, []);

  const altas = alertas?.resumo.alta ?? 0;
  const totalAlertas = alertas?.alertas.length ?? 0;
  const itens: Item[] = [
    { para: "/", rotulo: "Painel", icone: LayoutDashboard, grupo: "Painel/Alerta", descricao: "Esteira de entregas da competência" },
    { para: "/alertas", rotulo: "Alerta", icone: TriangleAlert, grupo: "Painel/Alerta", descricao: "Riscos e pendências antes do fechamento", selo: totalAlertas },
    { para: "/radar-pgdas", rotulo: "Radar PGDAS", icone: Radar, grupo: "Tributário", descricao: "Ano todo por empresa: recibo, declaração, extrato e DAS" },
    { para: "/notas", rotulo: "Notas Fiscais", icone: FileText, grupo: "Tributário", descricao: "Importar e conferir NFS-e" },
    { para: "/apuracao", rotulo: "Apuração Simples", icone: Calculator, grupo: "Tributário", descricao: "PGDAS-D e geração do DAS" },
    { para: "/defis", rotulo: "Defis", icone: FileSpreadsheet, grupo: "Tributário", descricao: "Declaração anual do Simples (DEFIS) pelo Integra Contador" },
    { para: "/tomadores", rotulo: "Tomador", icone: Contact, grupo: "Tributário", descricao: "Cadastro de tomadores de serviços" },
    { para: "/esocial", rotulo: "Radar e-Social", icone: Radar, grupo: "Trabalhista", descricao: "Acompanhamento mensal: S-1200, S-1210, S-1299 (fechamento) e DCTFWeb" },
    { para: "/trabalhista/pro-labore", rotulo: "Cadastro Pró-labore", icone: HandCoins, grupo: "Trabalhista", descricao: "Dados do pró-labore dos sócios e envio do S-2300" },
    { para: "/trabalhista/calculo-folha", rotulo: "Cálculo Folha", icone: Wallet, grupo: "Trabalhista", descricao: "Folha mensal do pró-labore: cálculo, eventos, holerite e DCTFWeb" },
    { para: "/trabalhista/alteracao-pro-labore", rotulo: "Alteração Pró-labore", icone: FilePen, grupo: "Trabalhista", descricao: "Novo valor do pró-labore e envio do S-2306" },
    { para: "/trabalhista/eventos", rotulo: "Eventos e-Social", icone: FileCode, grupo: "Trabalhista", descricao: "XML dos eventos e importação do e-Social" },
    { para: "/trabalhista/rubricas", rotulo: "Rubricas", icone: Receipt, grupo: "Trabalhista", descricao: "Tabela de rubricas (S-1010)" },
    { para: "/trabalhista/lotacoes", rotulo: "Lotação Tributária", icone: Layers, grupo: "Trabalhista", descricao: "FPAS e terceiros (S-1020)" },
    { para: "/trabalhista/tabelas-calculo", rotulo: "Tabelas de Cálculo", icone: Table2, grupo: "Trabalhista", descricao: "INSS e Imposto de Renda do pró-labore" },
    { para: "/contabil/plano-de-contas", rotulo: "Plano de Contas", icone: ListTree, grupo: "Contábil", descricao: "Em breve" },
    { para: "/contabil/configuracao", rotulo: "Configuração Contábil", icone: SlidersHorizontal, grupo: "Contábil", descricao: "Em breve" },
    { para: "/contabil/balancete", rotulo: "Balancete", icone: Scale, grupo: "Contábil", descricao: "Em breve" },
    { para: "/relatorio", rotulo: "Relatório Analítico", icone: PieChart, grupo: "Análises", descricao: "Evolução de receita, tributos e clientes" },
    { para: "/fator-r", rotulo: "Simulador Fator R", icone: Gauge, grupo: "Análises", descricao: "Anexo III x V e projeção da folha" },
    { para: "/empresas", rotulo: "Empresas", icone: Building2, grupo: "Cadastros", descricao: "Clientes do escritório" },
    { para: "/contadores", rotulo: "Contadores", icone: UserRoundCheck, grupo: "Cadastros", descricao: "Contador responsável e CRC" },
    { para: "/cnae", rotulo: "CNAE", icone: Tags, grupo: "Cadastros", descricao: "Classificação para o Simples" },
    { para: "/certificados", rotulo: "Certificados", icone: KeyRound, grupo: "Cadastros", descricao: "Certificados A1" },
    ...(usuario?.admin ? [{ para: "/usuarios", rotulo: "Usuários", icone: Users, grupo: "Sistemas", descricao: "Acesso da equipe" }] : []),
    { para: "/configuracoes", rotulo: "Configurações", icone: Settings, grupo: "Sistemas", descricao: "Integrações e preferências" },
    { para: "/consumo-api", rotulo: "Consumo API", icone: Activity, grupo: "Sistemas", descricao: "Chamadas ao Integra Contador e valor estimado" },
  ];
  const grupos = [...new Set(itens.map((i) => i.grupo))];
  const atual = itens.find((i) => (i.para === "/" ? local.pathname === "/" : local.pathname.startsWith(i.para)));
  // Grupos do menu começam recolhidos; o usuário abre o que quiser
  const [abertos, setAbertos] = useState<Set<string>>(() => new Set());
  const alternarGrupo = (g: string) => setAbertos((a) => { const n = new Set(a); if (n.has(g)) n.delete(g); else n.add(g); return n; });

  const sair = async () => {
    await api.post("/api/auth/logout");
    setUsuario(null);
  };

  const largura = recolhido ? "w-[76px]" : "w-[260px]";
  const margem = recolhido ? "ml-[76px]" : "ml-[260px]";

  return (
    <div className="flex min-h-screen">
      <aside className={`nao-imprimir fixed inset-y-0 left-0 z-40 flex ${largura} flex-col overflow-hidden bg-marca-950 text-marca-100 transition-[width] duration-200`}>
        {/* brilhos de fundo */}
        <div className="pointer-events-none absolute -left-24 -top-24 h-72 w-72 rounded-full bg-marca-600/40 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -right-28 h-72 w-72 rounded-full bg-orange-500/20 blur-3xl" />

        <div className={`relative flex items-center gap-3 py-5 ${recolhido ? "justify-center px-2" : "px-5"}`}>
          <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-orange-400 via-orange-500 to-rose-500 text-sm font-extrabold tracking-tight text-white shadow-lg shadow-orange-900/40 ring-1 ring-white/20">SN</div>
          {!recolhido && (
            <div className="min-w-0">
              <p className="truncate text-[15px] font-semibold tracking-tight text-white">Contábil SN</p>
              <p className="truncate text-xs text-marca-300">Simples Nacional</p>
            </div>
          )}
        </div>

        {!recolhido && (
          <button onClick={() => setPaleta(true)} className="relative mx-4 mb-3 flex items-center gap-2 rounded-xl bg-white/[0.06] px-3 py-2 text-left text-sm text-marca-200 ring-1 ring-white/10 transition hover:bg-white/10">
            <Search className="h-4 w-4" /> Buscar…
            <kbd className="ml-auto rounded-md bg-white/10 px-1.5 py-0.5 font-sans text-[10px] text-marca-200">Ctrl K</kbd>
          </button>
        )}
        <FiltroEmpresasMenu recolhido={recolhido} onExpandir={alternarMenu} />
        <CompetenciaMenu recolhido={recolhido} onExpandir={alternarMenu} />

        <nav className={`relative flex-1 overflow-y-auto pb-4 ${recolhido ? "px-2" : "px-3"}`}>
          {grupos.map((g) => {
            const doGrupo = itens.filter((i) => i.grupo === g);
            const aberto = recolhido || abertos.has(g);
            const ativo = atual?.grupo === g;
            const seloGrupo = doGrupo.reduce((t, i) => t + (i.selo ?? 0), 0);
            return (
              <div key={g} className="mt-1.5 first:mt-1">
                {!recolhido ? (
                  <button onClick={() => alternarGrupo(g)} aria-expanded={aberto}
                    className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[12.5px] font-bold uppercase tracking-[0.08em] text-orange-400 transition hover:bg-white/[0.06] hover:text-orange-300 ${ativo ? "bg-white/[0.04]" : ""}`}>
                    <span className="truncate">{g}</span>
                    {ativo && !aberto && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-orange-300" />}
                    {!aberto && !!seloGrupo && <span className={`rounded-full px-1.5 py-px text-[10px] font-semibold normal-case tracking-normal tabular-nums ${altas ? "bg-orange-500 text-white" : "bg-white/15 text-marca-100"}`}>{seloGrupo}</span>}
                    <ChevronDown className={`ml-auto h-4 w-4 shrink-0 transition-transform ${aberto ? "" : "-rotate-90"}`} />
                  </button>
                ) : <div className="mx-3 mb-2 mt-3 border-t border-white/10" />}
                {aberto && (
                <div className={`space-y-0.5 ${recolhido ? "" : "mb-1 mt-0.5 pl-2"}`}>
                  {doGrupo.map(({ para, rotulo, icone: I, selo }) => (
                    <NavLink key={para} to={para} end={para === "/"} title={recolhido ? rotulo : undefined}
                      className={({ isActive }) => `group relative flex items-center gap-3 rounded-xl py-2 text-sm font-medium transition ${recolhido ? "justify-center px-0" : "px-3"} ${isActive ? "bg-gradient-to-r from-white/[0.14] to-white/[0.04] text-white shadow-inner ring-1 ring-white/10" : "text-marca-200/90 hover:bg-white/[0.06] hover:text-white"}`}>
                      {({ isActive }) => (<>
                        {isActive && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-gradient-to-b from-orange-300 to-orange-500" />}
                        <I className={`h-[18px] w-[18px] shrink-0 ${isActive ? "text-orange-300" : "text-marca-300 group-hover:text-white"}`} />
                        {!recolhido && <span className="truncate">{rotulo}</span>}
                        {!!selo && (recolhido
                          ? <span className="absolute right-2 top-1.5 h-2 w-2 rounded-full bg-orange-400 ring-2 ring-marca-950" />
                          : <span className={`ml-auto rounded-full px-1.5 py-px text-[10px] font-semibold tabular-nums ${altas ? "bg-orange-500 text-white" : "bg-white/15 text-marca-100"}`}>{selo}</span>)}
                      </>)}
                    </NavLink>
                  ))}
                </div>
                )}
              </div>
            );
          })}
        </nav>

        {atualizacao?.disponivel && (
          <a href={atualizacao.download} target="_blank" title={`Atualizar para ${atualizacao.versao_nova}`}
            className={`relative mx-3 mb-3 flex items-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-rose-500 px-3 py-2 text-sm font-medium text-white shadow-lg shadow-orange-900/30 hover:brightness-110 ${recolhido ? "justify-center px-0" : ""}`}>
            <Download className="h-4 w-4" />{!recolhido && <>Atualizar para {atualizacao.versao_nova}</>}
          </a>
        )}
        <div className={`relative border-t border-white/10 py-3 ${recolhido ? "px-2" : "px-4"}`}>
          <div className={`flex items-center gap-3 ${recolhido ? "justify-center" : ""}`}>
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-marca-400 to-marca-600 text-xs font-semibold text-white ring-2 ring-white/10">{iniciais(usuario?.nome)}</div>
            {!recolhido && (
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-white">{usuario?.nome}</p>
                <p className="truncate text-[11px] text-marca-300">v{versao} · {usuario?.email}</p>
              </div>
            )}
            {!recolhido && usuario?.login !== false && <button onClick={sair} title="Sair" className="rounded-lg p-1.5 text-marca-300 hover:bg-white/10 hover:text-white"><LogOut className="h-4 w-4" /></button>}
          </div>
          <button onClick={alternarMenu} title={recolhido ? "Expandir menu" : "Recolher menu"}
            className={`mt-2 flex w-full items-center gap-2 rounded-lg py-1.5 text-xs text-marca-300 hover:bg-white/5 hover:text-white ${recolhido ? "justify-center" : "px-2"}`}>
            {recolhido ? <PanelLeftOpen className="h-4 w-4" /> : <><PanelLeftClose className="h-4 w-4" /> Recolher menu</>}
          </button>
        </div>
      </aside>

      <div className={`${margem} min-w-0 flex-1 transition-[margin] duration-200 print:ml-0`}>
        <header className="nao-imprimir sticky top-0 z-30 flex items-center gap-3 border-b border-slate-200/60 bg-white/70 px-8 py-2.5 backdrop-blur-xl">
          <div className="flex min-w-0 items-center gap-1.5 text-sm">
            <span className="text-slate-400">{atual?.grupo ?? "Contábil SN"}</span>
            {atual && <><ChevronRight className="h-3.5 w-3.5 text-slate-300" /><span className="truncate font-medium text-slate-700">{atual.rotulo}</span></>}
          </div>
          <div className="ml-auto flex items-center gap-2">
            {recolhido && (
              <button onClick={() => setPaleta(true)} className="flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100" title="Buscar (Ctrl K)"><Search className="h-[18px] w-[18px]" /></button>
            )}
            <NavLink to="/alertas" title={`${totalAlertas} alerta(s) na competência`} className="relative flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-700">
              <Bell className="h-[18px] w-[18px]" />
              {totalAlertas > 0 && <span className={`absolute -right-0.5 -top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1 text-[10px] font-semibold text-white ring-2 ring-white ${altas ? "bg-rose-500" : "bg-amber-500"}`}>{totalAlertas > 99 ? "99+" : totalAlertas}</span>}
            </NavLink>
            {competenciaNoTopo && <CompetenciaTopo />}
            <SeletorEmpresa empresas={empresas} empresa={empresa} todas={todas} algumas={filtroEmpresas && filtroEmpresas.length > 1 ? empresasSel.length : 0} onEscolher={setEmpresaId} nenhumaCadastrada={todasEmpresas.length === 0} />
          </div>
        </header>
        <main className="mx-auto max-w-[1400px] px-8 py-8 print:max-w-none print:p-0">
          {comCompetencia && (empresaForaDaComp || (todasEmpresas.length > 0 && empresas.length === 0)) && (
            <div className="nao-imprimir mb-5 flex flex-wrap items-center gap-3 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-amber-200">
              <span className="flex-1">
                {empresaForaDaComp
                  ? <><b>{empresaForaDaComp.razao_social}</b> tem Competência início em {fmtComp(empresaForaDaComp.competencia_inicio!)} e não aparece em {fmtComp(compDaTela)}.</>
                  : <>Nenhuma empresa era cliente em {fmtComp(compDaTela)} (Competência início posterior).</>}
              </span>
              {empresaForaDaComp && empresas.length > 0 && (
                <button onClick={() => setEmpresaId(0)} className="rounded-lg bg-white px-3 py-1.5 text-xs font-medium text-amber-900 ring-1 ring-amber-300 hover:bg-amber-100">Ver todas as empresas</button>
              )}
            </div>
          )}
          <Outlet />
        </main>
      </div>

      {paleta && <BuscaRapida itens={itens} empresas={empresas} onFechar={() => setPaleta(false)} onEmpresa={setEmpresaId} />}
    </div>
  );
}

/** Seletor de empresa com busca por código, nome ou CNPJ. */
function SeletorEmpresa({ empresas, empresa, todas, algumas, onEscolher, nenhumaCadastrada }: { empresas: Empresa[]; empresa?: Empresa; todas: boolean; algumas: number; onEscolher: (id: number) => void; nenhumaCadastrada: boolean }) {
  const [aberto, setAberto] = useState(false);
  const [termo, setTermo] = useState("");
  const caixa = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!caixa.current?.contains(e.target as Node)) setAberto(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  const lista = useMemo(() => filtrarEmpresas(empresas, termo), [empresas, termo]);
  const escolher = (id: number) => { onEscolher(id); setAberto(false); setTermo(""); };

  return (
    <div ref={caixa} className="relative">
      <button onClick={() => setAberto((a) => !a)}
        className="flex max-w-md items-center gap-2.5 rounded-xl border border-slate-200 bg-white py-1.5 pl-1.5 pr-3 text-left text-sm shadow-xs transition hover:border-marca-300">
        <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[11px] font-semibold ${todas ? "bg-slate-800 text-white" : "bg-gradient-to-br from-marca-500 to-marca-700 text-white"}`}>
          {todas ? <Building2 className="h-3.5 w-3.5" /> : iniciais(empresa?.razao_social)}
        </span>
        <span className="min-w-0">
          <span className="block max-w-72 truncate font-medium leading-tight text-slate-800">
            {algumas ? `${algumas} empresas selecionadas` : todas ? `Todas as empresas` : empresa ? `${empresa.codigo ? empresa.codigo + " · " : ""}${empresa.razao_social}` : nenhumaCadastrada ? "Nenhuma empresa cadastrada" : empresas.length ? "Escolha uma empresa" : "Nenhuma empresa nesta competência"}
          </span>
          <span className="block text-[11px] leading-tight text-slate-400">{algumas ? "filtro do menu lateral" : todas ? `${empresas.length} empresa(s) ativas` : fmtCnpj(empresa?.cnpj)}</span>
        </span>
        <ChevronDown className="ml-1 h-4 w-4 shrink-0 text-slate-400" />
      </button>
      {aberto && (
        <div className="surgir absolute right-0 top-full z-50 mt-2 w-[420px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl shadow-slate-900/10">
          <div className="flex items-center gap-2 border-b border-slate-100 px-3">
            <Search className="h-4 w-4 text-slate-400" />
            <input autoFocus className="w-full py-3 text-sm outline-none placeholder:text-slate-400" placeholder="Código, razão social ou CNPJ"
              value={termo} onChange={(e) => setTermo(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && lista[0]) escolher(lista[0].id); if (e.key === "Escape") setAberto(false); }} />
          </div>
          <div className="max-h-80 overflow-y-auto p-1.5">
            {!termo && empresas.length > 0 && (
              <OpcaoEmpresa ativa={todas && !algumas} onClick={() => escolher(0)} sigla={<Building2 className="h-3.5 w-3.5" />} titulo="Todas as empresas" sub={`${empresas.length} empresa(s)`} />
            )}
            {lista.map((e) => (
              <OpcaoEmpresa key={e.id} ativa={!todas && empresa?.id === e.id} onClick={() => escolher(e.id)} sigla={iniciais(e.razao_social)}
                titulo={`${e.codigo ? e.codigo + " · " : ""}${e.razao_social}`} sub={fmtCnpj(e.cnpj)} />
            ))}
            {lista.length === 0 && <p className="px-3 py-6 text-center text-sm text-slate-400">Nenhuma empresa encontrada</p>}
          </div>
        </div>
      )}
    </div>
  );
}

function OpcaoEmpresa({ ativa, onClick, sigla, titulo, sub }: { ativa: boolean; onClick: () => void; sigla: React.ReactNode; titulo: string; sub: string }) {
  return (
    <button onClick={onClick} className={`flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm transition ${ativa ? "bg-marca-50" : "hover:bg-slate-50"}`}>
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-[11px] font-semibold text-slate-600">{sigla}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium text-slate-800">{titulo}</span>
        <span className="block text-xs text-slate-400">{sub}</span>
      </span>
      {ativa && <Check className="h-4 w-4 text-marca-600" />}
    </button>
  );
}

function filtrarEmpresas(empresas: Empresa[], termo: string) {
  const t = termo.trim().toLowerCase();
  const dig = t.replace(/\D/g, "");
  return [...empresas].sort(compararCodigo)
    .filter((e) => !t || `${e.codigo ?? ""} ${e.razao_social} ${e.nome_fantasia ?? ""}`.toLowerCase().includes(t) || (dig.length >= 3 && e.cnpj.includes(dig)));
}

/** Busca rápida (Ctrl+K): telas e empresas. */
function BuscaRapida({ itens, empresas, onFechar, onEmpresa }: { itens: Item[]; empresas: Empresa[]; onFechar: () => void; onEmpresa: (id: number) => void }) {
  const [termo, setTermo] = useState("");
  const [sel, setSel] = useState(0);
  const navegar = useNavigate();
  const t = termo.trim().toLowerCase();
  const telas = itens.filter((i) => !t || `${i.rotulo} ${i.descricao}`.toLowerCase().includes(t));
  const emps = t ? filtrarEmpresas(empresas, termo).slice(0, 6) : [];
  const opcoes = [
    ...telas.map((i) => ({ chave: i.para, acao: () => navegar(i.para), icone: <i.icone className="h-4 w-4" />, titulo: i.rotulo, sub: i.descricao, tipo: "Tela" })),
    ...emps.map((e) => ({ chave: `e${e.id}`, acao: () => onEmpresa(e.id), icone: <span className="text-[10px] font-semibold">{iniciais(e.razao_social)}</span>, titulo: `${e.codigo ? e.codigo + " · " : ""}${e.razao_social}`, sub: fmtCnpj(e.cnpj), tipo: "Empresa" })),
  ];
  const executar = useCallback((i: number) => { opcoes[i]?.acao(); onFechar(); }, [opcoes, onFechar]);
  useEffect(() => setSel(0), [termo]);

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-900/40 p-4 pt-[12vh] backdrop-blur-sm" onMouseDown={onFechar}>
      <div className="surgir w-full max-w-xl overflow-hidden rounded-2xl bg-white shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-slate-100 px-4">
          <Search className="h-5 w-5 text-marca-500" />
          <input autoFocus className="w-full py-4 text-[15px] outline-none placeholder:text-slate-400" placeholder="Ir para uma tela ou empresa…"
            value={termo} onChange={(e) => setTermo(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(opcoes.length - 1, s + 1)); }
              if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
              if (e.key === "Enter") executar(sel);
              if (e.key === "Escape") onFechar();
            }} />
          <kbd className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">Esc</kbd>
        </div>
        <div className="max-h-[50vh] overflow-y-auto p-2">
          {opcoes.map((o, i) => (
            <button key={o.chave} onMouseEnter={() => setSel(i)} onClick={() => executar(i)}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left ${sel === i ? "bg-marca-50" : ""}`}>
              <span className={`flex h-8 w-8 items-center justify-center rounded-lg ${sel === i ? "bg-marca-600 text-white" : "bg-slate-100 text-slate-500"}`}>{o.icone}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-slate-800">{o.titulo}</span>
                <span className="block truncate text-xs text-slate-400">{o.sub}</span>
              </span>
              <span className="text-[10px] uppercase tracking-wider text-slate-400">{o.tipo}</span>
            </button>
          ))}
          {opcoes.length === 0 && <p className="px-3 py-8 text-center text-sm text-slate-400">Nada encontrado para “{termo}”</p>}
        </div>
      </div>
    </div>
  );
}
