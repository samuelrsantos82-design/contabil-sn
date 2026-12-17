import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowRight, CalendarClock, CheckCircle2, Search, ShieldCheck, Wallet } from "lucide-react";
import { Link } from "react-router-dom";
import { api, brl, compAtual, compararCodigo, fmtComp, ResumoAlertas } from "../api";
import { useApp } from "../contexto";
import { Cartao, Kpi } from "../components/ui";
import { Anel } from "../components/graficos";
import { CATEGORIAS, GRAVIDADE } from "./Alertas";

type LinhaEsteira = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; etapa: string; notas: number;
  receita: string | null; valor_das: string | null; ultima_importacao: string | null; sem_notas?: boolean; alertas: string[];
  status: Record<string, { status: StatusId; detalhe: string }>;
};
type Esteira = { competencia: string; vencimento: string; dias_para_vencer: number; etapas: { id: string; titulo: string }[]; fluxo: { id: string; titulo: string }[]; cartoes: LinhaEsteira[] };
type StatusId = "aguardando" | "execucao" | "erro" | "concluido";

const STATUS: Record<StatusId, { rotulo: string; cor: string }> = {
  aguardando: { rotulo: "Aguardando", cor: "bg-slate-300 ring-slate-400/30" },
  execucao: { rotulo: "Em execução", cor: "bg-amber-400 ring-amber-500/30" },
  erro: { rotulo: "Erro", cor: "bg-red-500 ring-red-600/30" },
  concluido: { rotulo: "Concluído", cor: "bg-blue-500 ring-blue-600/30" },
};

function Bolinha({ status, grande }: { status: StatusId; grande?: boolean }) {
  return <span className={`inline-block rounded-full ring-4 ${grande ? "h-3.5 w-3.5" : "h-2.5 w-2.5"} ${STATUS[status].cor}`} />;
}

const CORES: Record<string, { barra: string; ponto: string }> = {
  aguardando: { barra: "bg-slate-300", ponto: "bg-slate-400" },
  importado: { barra: "bg-sky-400", ponto: "bg-sky-500" },
  apurado: { barra: "bg-amber-400", ponto: "bg-amber-500" },
  transmitido: { barra: "bg-violet-400", ponto: "bg-violet-500" },
  concluido: { barra: "bg-marca-500", ponto: "bg-marca-500" },
};

export default function Painel() {
  const { setEmpresaId, usuario, empresa, todas } = useApp();
  const [filtroStatus, setFiltroStatus] = useState<StatusId | null>(null);
  const navegar = useNavigate();
  const [comp, setComp] = useState(compAtual());
  const [dados, setDados] = useState<Esteira | null>(null);
  const [busca, setBusca] = useState("");

  // Ao entrar no Painel o filtro do topo começa em "Todas as empresas"
  useEffect(() => { setEmpresaId(0); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const [alertas, setAlertas] = useState<ResumoAlertas | null>(null);
  useEffect(() => { if (comp) api.get<Esteira>(`/api/esteira?competencia=${comp}`).then(setDados); }, [comp]);
  useEffect(() => { if (comp) api.get<ResumoAlertas>(`/api/analise/alertas?competencia=${comp}`).then(setAlertas).catch(() => {}); }, [comp]);

  // empresas do filtro do topo (uma empresa ou todas) + busca
  const base = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    const dig = termo.replace(/\D/g, "");
    return (dados?.cartoes ?? [])
      .filter((c) => todas || !empresa || c.empresa_id === empresa.id)
      .filter((c) => !termo || `${c.codigo ?? ""} ${c.razao_social}`.toLowerCase().includes(termo) || (dig.length >= 3 && c.cnpj.includes(dig)))
      .sort(compararCodigo);
  }, [dados, busca, todas, empresa]);
  const filtrados = useMemo(() => base.filter((c) => !filtroStatus || Object.values(c.status).some((s) => s.status === filtroStatus)), [base, filtroStatus]);
  const contagem = useMemo(() => {
    const n: Record<StatusId, number> = { aguardando: 0, execucao: 0, erro: 0, concluido: 0 };
    base.forEach((c) => (Object.keys(n) as StatusId[]).forEach((k) => { if (Object.values(c.status).some((s) => s.status === k)) n[k]++; }));
    return n;
  }, [base]);

  const total = base.length;
  const concluidas = base.filter((c) => c.etapa === "concluido").length;
  const totalDas = base.reduce((s, c) => s + Number(c.valor_das ?? 0), 0);
  const comAlerta = base.filter((c) => c.alertas.length || Object.values(c.status).some((s) => s.status === "erro")).length;
  const pct = total ? Math.round((concluidas / total) * 100) : 0;

  const abrir = (c: LinhaEsteira, parte?: string) => {
    setEmpresaId(c.empresa_id);
    const irNotas = parte ? parte === "notas" : c.etapa === "aguardando";
    navegar(irNotas ? "/notas" : `/apuracao?comp=${comp}`);
  };

  return (
    <>
      {/* destaque da competência */}
      <div className="surgir relative mb-6 overflow-hidden rounded-3xl bg-gradient-to-br from-marca-700 via-marca-800 to-marca-950 p-7 text-white shadow-xl shadow-marca-900/20">
        <div className="pointer-events-none absolute -right-16 -top-20 h-64 w-64 rounded-full bg-orange-500/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 left-1/3 h-56 w-56 rounded-full bg-marca-400/30 blur-3xl" />
        <div className="relative flex flex-wrap items-center gap-6">
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-orange-300">Esteira do Simples Nacional</p>
            <h1 className="mt-1 text-[28px] font-semibold tracking-tight">Olá, {usuario?.nome.split(" ")[0]} 👋</h1>
            <p className="mt-1 text-sm text-marca-200">
              {dados ? <>Competência <b className="text-white">{fmtComp(comp)}</b> · {concluidas} de {total} entregas concluídas · DAS vence em {new Date(dados.vencimento + "T12:00").toLocaleDateString("pt-BR")}</> : "Carregando…"}
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              <div className="relative w-64">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-marca-300" />
                <input className="w-full rounded-xl border border-white/15 bg-white/10 py-2 pl-9 pr-3 text-sm text-white outline-none placeholder:text-marca-300 focus:border-white/40 focus:bg-white/15" placeholder="Buscar empresa ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
              </div>
              <input type="month" className="w-44 rounded-xl border border-white/15 bg-white/10 px-3 py-2 text-sm text-white outline-none [color-scheme:dark] focus:border-white/40" value={comp} onChange={(e) => e.target.value && setComp(e.target.value)} />
            </div>
          </div>
          <Anel pct={pct} tamanho={112} espessura={10} cor="#fb923c">
            <div className="text-center"><p className="text-2xl font-semibold tabular-nums">{pct}%</p><p className="text-[10px] uppercase tracking-wider text-marca-200">concluído</p></div>
          </Anel>
        </div>
      </div>

      {dados && (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi icone={<CheckCircle2 />} tom="marca" rotulo="Entregas concluídas" valor={`${concluidas} de ${total}`}>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-gradient-to-r from-marca-500 to-orange-400 transition-all" style={{ width: `${pct}%` }} /></div>
            </Kpi>
            <Kpi icone={<CalendarClock />} tom="azul" rotulo="Vencimento do DAS" valor={new Date(dados.vencimento + "T12:00").toLocaleDateString("pt-BR")}
              rodape={<span className={dados.dias_para_vencer < 0 ? "text-rose-600" : dados.dias_para_vencer <= 5 ? "font-medium text-amber-600" : ""}>
                {dados.dias_para_vencer < 0 ? `vencido há ${-dados.dias_para_vencer} dia(s)` : dados.dias_para_vencer === 0 ? "vence hoje" : `faltam ${dados.dias_para_vencer} dia(s)`}
              </span>} />
            <Kpi icone={<Wallet />} tom="laranja" rotulo="Total de DAS apurado" valor={brl(totalDas)} rodape={`${base.filter((c) => c.valor_das).length} empresa(s) com apuração`} />
            <Kpi icone={<AlertTriangle />} tom="rosa" rotulo="Empresas com pendência" valor={String(comAlerta)} rodape="erro, certificado ou CNAE pendente" />
          </div>

          <div className="grid items-start gap-6 2xl:grid-cols-[1fr_340px]">
          <Cartao className="overflow-hidden">
            <div className="-m-5">
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-slate-100 px-5 py-3">
                <span className="text-sm font-semibold text-slate-700">Fluxo das atividades</span>
                <span className="text-xs text-slate-400">{filtrados.length} empresa(s)</span>
                <div className="ml-auto flex flex-wrap items-center gap-4">
                  {(Object.keys(STATUS) as StatusId[]).map((k) => (
                    <button key={k} onClick={() => setFiltroStatus(filtroStatus === k ? null : k)}
                      className={`flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs transition ${filtroStatus === k ? "bg-marca-50 text-marca-700 ring-1 ring-marca-200" : "text-slate-600 hover:bg-slate-50"}`}
                      title={`Mostrar só empresas com alguma etapa "${STATUS[k].rotulo}"`}>
                      <Bolinha status={k} />{STATUS[k].rotulo}
                      <span className="text-slate-400">{contagem[k]}</span>
                    </button>
                  ))}
                </div>
              </div>
              <div className="max-h-[calc(100vh-260px)] overflow-auto">
                <table className="w-full border-separate border-spacing-0 text-sm">
                  <thead>
                    <tr>
                      <th className="sticky left-0 top-0 z-20 w-24 border-b border-slate-200 bg-slate-50 px-4 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">Código</th>
                      <th className="sticky left-24 top-0 z-20 min-w-72 border-b border-r border-slate-200 bg-slate-50 px-4 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500">Razão social</th>
                      {dados.fluxo.map((f) => (
                        <th key={f.id} className="sticky top-0 z-10 min-w-32 border-b border-slate-200 bg-slate-50 px-4 py-2.5 text-center text-[11px] font-semibold uppercase tracking-wider text-slate-500">{f.titulo}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {filtrados.map((c) => (
                      <tr key={c.empresa_id} className="group cursor-pointer" onClick={() => abrir(c)}>
                        <td className="sticky left-0 z-10 w-24 border-b border-slate-100 bg-white px-4 py-2.5 font-mono text-xs text-slate-500 group-hover:bg-marca-50">{c.codigo || "—"}</td>
                        <td className="sticky left-24 z-10 border-b border-r border-slate-100 bg-white px-4 py-2.5 group-hover:bg-marca-50">
                          <p className="max-w-96 truncate font-medium text-slate-800" title={c.razao_social}>{c.razao_social}</p>
                        </td>
                        {dados.fluxo.map((f) => {
                          const st = c.status[f.id];
                          return (
                            <td key={f.id} className="border-b border-slate-100 px-4 py-2.5 text-center group-hover:bg-marca-50/60"
                              onClick={(ev) => { ev.stopPropagation(); abrir(c, f.id); }}>
                              <span className="inline-flex" title={`${f.titulo}: ${STATUS[st.status].rotulo}${st.detalhe ? ` — ${st.detalhe}` : ""}`}>
                                <Bolinha status={st.status} grande />
                              </span>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                    {filtrados.length === 0 && (
                      <tr><td colSpan={2 + dados.fluxo.length} className="px-4 py-10 text-center text-sm text-slate-400">Nenhuma empresa neste filtro</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </Cartao>
          <AlertasPrioritarios dados={alertas} comp={comp} />
          </div>
        </>
      )}
    </>
  );
}

function AlertasPrioritarios({ dados, comp }: { dados: ResumoAlertas | null; comp: string }) {
  const { setEmpresaId } = useApp();
  const navegar = useNavigate();
  const top = (dados?.alertas ?? []).slice(0, 6);
  return (
    <Cartao titulo="Alertas prioritários" subtitulo={dados ? `${dados.alertas.length} na competência · ${dados.resumo.alta} crítico(s)` : "Carregando…"} icone={<AlertTriangle />}
      acoes={<Link to="/alertas" className="flex items-center gap-1 text-xs font-medium text-marca-600 hover:text-marca-800">Ver todos <ArrowRight className="h-3.5 w-3.5" /></Link>} semPadding>
      {dados && top.length === 0 && (
        <div className="flex flex-col items-center gap-2 px-5 py-10 text-center text-sm text-slate-500"><ShieldCheck className="h-8 w-8 text-emerald-500" />Nenhum risco encontrado nesta competência.</div>
      )}
      <ul className="divide-y divide-slate-100">
        {top.map((a, i) => {
          const C = CATEGORIAS[a.categoria]?.icone ?? AlertTriangle;
          return (
            <li key={i}>
              <button className="flex w-full items-start gap-3 px-5 py-3 text-left transition hover:bg-slate-50"
                onClick={() => { setEmpresaId(a.empresa_id); navegar(a.destino === "/apuracao" ? `/apuracao?comp=${comp}` : a.destino === "/fator-r" ? `/fator-r?comp=${comp}` : a.destino); }}>
                <span className="relative mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
                  <C className="h-4 w-4" /><span className={`absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full ring-2 ring-white ${GRAVIDADE[a.gravidade].ponto}`} />
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-slate-800">{a.titulo}</span>
                  <span className="block truncate text-xs text-slate-500">{a.codigo ? `${a.codigo} · ` : ""}{a.razao_social}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </Cartao>
  );
}
