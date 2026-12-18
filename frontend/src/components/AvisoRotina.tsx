import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bot } from "lucide-react";
import { api } from "../api";
import { useAviso } from "./ui";
import { AcoesLinha, LinhaExecucao, OpcoesRotina, situacaoRotina } from "../pages/ApuracaoAutomatica";

type Info = LinhaExecucao & { execucao_id: number; agendamento: string; modo: string };

const CORES: Record<string, string> = {
  vermelho: "border-rose-200 bg-rose-50 text-rose-900", amarelo: "border-amber-200 bg-amber-50 text-amber-900",
  verde: "border-emerald-200 bg-emerald-50 text-emerald-900", azul: "border-sky-200 bg-sky-50 text-sky-900",
  slate: "border-slate-200 bg-slate-50 text-slate-700",
};

/** v0.20.0: aviso na Apuração quando a rotina automática passou pela empresa nesta competência. */
export function AvisoRotina({ empresaId, comp, versao, aoMudar }: { empresaId: number; comp: string; versao: string; aoMudar: () => void }) {
  const avisar = useAviso();
  const [info, setInfo] = useState<Info | null>(null);
  const [opcoes, setOpcoes] = useState<OpcoesRotina | null>(null);
  const [ocupado, setOcupado] = useState("");
  const carregar = useCallback(() => api.get<Info | null>(`/api/apuracao-automatica/empresa/${empresaId}/${comp}`)
    .then(setInfo).catch(() => setInfo(null)), [empresaId, comp]);
  useEffect(() => { carregar(); }, [carregar, versao]);
  useEffect(() => { api.get<OpcoesRotina>("/api/apuracao-automatica/opcoes").then(setOpcoes).catch(() => {}); }, []);
  if (!info || info.situacao === "manual") return null;
  const [rotulo, cor] = situacaoRotina(info.situacao);
  const acao = async (nome: string, fn: () => Promise<unknown>, ok: string) => {
    setOcupado(nome);
    try {
      await fn();
      avisar("ok", ok);
      await carregar();
      aoMudar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };
  return (
    <div className={`surgir mb-4 flex flex-wrap items-center gap-3 rounded-2xl border px-4 py-3 text-sm ${CORES[cor]}`}>
      <Bot className="h-5 w-5 shrink-0" />
      <div className="min-w-0 flex-1">
        <p><b>{info.agendamento}</b>: {rotulo.toLowerCase()}{info.situacao === "parada" ? ". A rotina não avança nenhuma etapa desta empresa até você resolver." : "."}</p>
        {info.motivo && <p className="mt-0.5 text-xs opacity-90">{info.motivo}</p>}
      </div>
      <AcoesLinha linha={info} base={`/api/apuracao-automatica/execucoes/${info.execucao_id}`} opcoes={opcoes} ocupado={ocupado} acao={acao} />
      <Link to={`/rotinas-apuracao?execucao=${info.execucao_id}`} className="text-xs font-semibold underline">Ver execução</Link>
    </div>
  );
}
