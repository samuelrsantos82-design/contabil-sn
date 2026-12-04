import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, CalendarClock, CheckCircle2, Clock, FileText, FileX, Search, Wallet } from "lucide-react";
import { api, brl, compAtual, fmtCnpj, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Cabecalho } from "../components/ui";

type Cartao = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; etapa: string; notas: number;
  receita: string | null; valor_das: string | null; ultima_importacao: string | null; sem_notas?: boolean; alertas: string[];
};
type Esteira = { competencia: string; vencimento: string; dias_para_vencer: number; etapas: { id: string; titulo: string }[]; cartoes: Cartao[] };

const CORES: Record<string, { barra: string; ponto: string }> = {
  aguardando: { barra: "bg-slate-300", ponto: "bg-slate-400" },
  importado: { barra: "bg-sky-400", ponto: "bg-sky-500" },
  apurado: { barra: "bg-amber-400", ponto: "bg-amber-500" },
  transmitido: { barra: "bg-violet-400", ponto: "bg-violet-500" },
  concluido: { barra: "bg-emerald-500", ponto: "bg-emerald-500" },
};

export default function Painel() {
  const { setEmpresaId, usuario } = useApp();
  const navegar = useNavigate();
  const [comp, setComp] = useState(compAtual());
  const [dados, setDados] = useState<Esteira | null>(null);
  const [busca, setBusca] = useState("");

  useEffect(() => { if (comp) api.get<Esteira>(`/api/esteira?competencia=${comp}`).then(setDados); }, [comp]);

  const filtrados = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    const dig = termo.replace(/\D/g, "");
    return (dados?.cartoes ?? []).filter((c) => !termo || `${c.codigo ?? ""} ${c.razao_social}`.toLowerCase().includes(termo) || (dig.length >= 3 && c.cnpj.includes(dig)));
  }, [dados, busca]);

  const total = dados?.cartoes.length ?? 0;
  const concluidas = dados?.cartoes.filter((c) => c.etapa === "concluido").length ?? 0;
  const totalDas = (dados?.cartoes ?? []).reduce((s, c) => s + Number(c.valor_das ?? 0), 0);
  const comAlerta = (dados?.cartoes ?? []).filter((c) => c.alertas.length).length;
  const pct = total ? Math.round((concluidas / total) * 100) : 0;

  const abrir = (c: Cartao) => {
    setEmpresaId(c.empresa_id);
    navegar(c.etapa === "aguardando" ? "/notas" : `/apuracao?comp=${comp}`);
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
            <Indicador icone={<CheckCircle2 className="h-5 w-5 text-emerald-600" />} rotulo="Entregas concluídas" valor={`${concluidas} de ${total}`}>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-emerald-500 transition-all" style={{ width: `${pct}%` }} /></div>
              <p className="mt-1 text-xs text-slate-400">{pct}% da competência {fmtComp(comp)}</p>
            </Indicador>
            <Indicador icone={<CalendarClock className="h-5 w-5 text-sky-600" />} rotulo="Vencimento do DAS" valor={new Date(dados.vencimento + "T12:00").toLocaleDateString("pt-BR")}>
              <p className={`mt-1 text-xs ${dados.dias_para_vencer < 0 ? "text-rose-600" : dados.dias_para_vencer <= 5 ? "text-amber-600" : "text-slate-400"}`}>
                {dados.dias_para_vencer < 0 ? `vencido há ${-dados.dias_para_vencer} dia(s)` : dados.dias_para_vencer === 0 ? "vence hoje" : `faltam ${dados.dias_para_vencer} dia(s)`}
              </p>
            </Indicador>
            <Indicador icone={<Wallet className="h-5 w-5 text-violet-600" />} rotulo="Total de DAS apurado" valor={brl(totalDas)} />
            <Indicador icone={<AlertTriangle className="h-5 w-5 text-amber-500" />} rotulo="Empresas com pendência" valor={String(comAlerta)}>
              <p className="mt-1 text-xs text-slate-400">certificado ou CNAE pendente</p>
            </Indicador>
          </div>

          {/* barra empilhada com a distribuição por etapa */}
          <div className="mb-6 flex h-2.5 overflow-hidden rounded-full bg-slate-100">
            {dados.etapas.map((et) => {
              const n = dados.cartoes.filter((c) => c.etapa === et.id).length;
              return n ? <div key={et.id} title={`${et.titulo}: ${n}`} className={CORES[et.id].barra} style={{ width: `${(n / total) * 100}%` }} /> : null;
            })}
          </div>

          <div className="grid gap-4 overflow-x-auto pb-4 lg:grid-cols-5">
            {dados.etapas.map((et) => {
              const itens = filtrados.filter((c) => c.etapa === et.id);
              return (
                <div key={et.id} className="flex min-w-56 flex-col rounded-xl bg-slate-100/70 p-3">
                  <div className="mb-3 flex items-center gap-2 px-1">
                    <span className={`h-2.5 w-2.5 rounded-full ${CORES[et.id].ponto}`} />
                    <span className="text-sm font-semibold text-slate-700">{et.titulo}</span>
                    <span className="ml-auto rounded-full bg-white px-2 text-xs font-medium text-slate-500">{itens.length}</span>
                  </div>
                  <div className="space-y-2">
                    {itens.map((c) => (
                      <button key={c.empresa_id} onClick={() => abrir(c)} className="w-full rounded-lg border border-slate-200 bg-white p-3 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-emerald-300 hover:shadow">
                        <p className="truncate text-sm font-medium text-slate-800" title={c.razao_social}>{c.razao_social}</p>
                        <p className="font-mono text-[11px] text-slate-400">{c.codigo ? `${c.codigo} · ` : ""}{fmtCnpj(c.cnpj)}</p>
                        <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
                          {c.sem_notas
                            ? <span className="flex items-center gap-1 font-medium text-slate-600"><FileX className="h-3.5 w-3.5" />Sem NF no período</span>
                            : <span className="flex items-center gap-1"><FileText className="h-3.5 w-3.5" />{c.notas} nota(s)</span>}
                          {c.valor_das && <span className="font-semibold text-slate-700">{brl(c.valor_das)}</span>}
                        </div>
                        {c.ultima_importacao && (c.sem_notas || c.etapa === "importado" || c.etapa === "aguardando") && (
                          <p className="mt-1.5 flex items-center gap-1 text-[11px] text-slate-400" title="Última busca no Portal Nacional">
                            <Clock className="h-3 w-3" />Consultado em {fmtDataHora(c.ultima_importacao)}
                          </p>
                        )}
                        {c.alertas.map((a) => <p key={a} className="mt-2 rounded bg-amber-50 px-2 py-0.5 text-[11px] text-amber-700">{a}</p>)}
                      </button>
                    ))}
                    {itens.length === 0 && <p className="px-1 py-6 text-center text-xs text-slate-400">Nenhuma empresa</p>}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}

function Indicador({ icone, rotulo, valor, children }: { icone: React.ReactNode; rotulo: string; valor: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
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
