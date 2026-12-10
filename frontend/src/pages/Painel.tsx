import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, CalendarClock, CheckCircle2, Clock, FileText, FileX, Search, Wallet } from "lucide-react";
import { api, brl, compAtual, compararCodigo, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Cabecalho, Cartao } from "../components/ui";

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

  useEffect(() => { if (comp) api.get<Esteira>(`/api/esteira?competencia=${comp}`).then(setDados); }, [comp]);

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
      <Cabecalho
        titulo={`Olá, ${usuario?.nome.split(" ")[0]} 👋`}
        subtitulo="Esteira de entregas do Simples Nacional"
        acoes={<>
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Buscar empresa ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          <div className="w-48"><input type="month" className="input" value={comp} onChange={(e) => setComp(e.target.value)} /></div>
        </>}
      />

      {dados && (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Indicador icone={<CheckCircle2 className="h-5 w-5 text-marca-600" />} rotulo="Entregas concluídas" valor={`${concluidas} de ${total}`}>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-marca-500 transition-all" style={{ width: `${pct}%` }} /></div>
              <p className="mt-1 text-xs text-slate-400">{pct}% da competência {fmtComp(comp)}</p>
            </Indicador>
            <Indicador icone={<CalendarClock className="h-5 w-5 text-sky-600" />} rotulo="Vencimento do DAS" valor={new Date(dados.vencimento + "T12:00").toLocaleDateString("pt-BR")}>
              <p className={`mt-1 text-xs ${dados.dias_para_vencer < 0 ? "text-rose-600" : dados.dias_para_vencer <= 5 ? "text-amber-600" : "text-slate-400"}`}>
                {dados.dias_para_vencer < 0 ? `vencido há ${-dados.dias_para_vencer} dia(s)` : dados.dias_para_vencer === 0 ? "vence hoje" : `faltam ${dados.dias_para_vencer} dia(s)`}
              </p>
            </Indicador>
            <Indicador icone={<Wallet className="h-5 w-5 text-violet-600" />} rotulo="Total de DAS apurado" valor={brl(totalDas)} />
            <Indicador icone={<AlertTriangle className="h-5 w-5 text-amber-500" />} rotulo="Empresas com pendência" valor={String(comAlerta)}>
              <p className="mt-1 text-xs text-slate-400">erro, certificado ou CNAE pendente</p>
            </Indicador>
          </div>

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
              <div className="max-h-[calc(100vh-330px)] overflow-auto">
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
        </>
      )}
    </>
  );
}

function Indicador({ icone, rotulo, valor, children }: { icone: React.ReactNode; rotulo: string; valor: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between"><span className="text-sm text-slate-500">{rotulo}</span>{icone}</div>
      <p className="mt-2 text-2xl font-bold tabular-nums">{valor}</p>
      {children}
    </div>
  );
}

function fmtDataHora(iso: string) {
  // O banco guarda em UTC; sem fuso na string, tratamos como UTC
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z");
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
