import { CalendarDays, ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";
import { useRef } from "react";
import { fmtComp, fmtCompLongo, mesVizinho } from "../api";
import { useApp, useCompetencia } from "../contexto";

/** Telas cuja competência fica no alto, ao lado do filtro de empresas. */
export const TELAS_COMPETENCIA_TOPO = ["/alertas", "/notas", "/apuracao", "/esocial", "/trabalhista/calculo-folha", "/trabalhista/eventos", "/trabalhista/tabelas-calculo", "/contabil/balancete"];

/**
 * Telas que trabalham com competência: nelas só aparecem as empresas que já eram
 * clientes na competência da tela (Competência início igual ou anterior).
 */
const TELAS_COM_COMPETENCIA = [...TELAS_COMPETENCIA_TOPO, "/radar-pgdas", "/fator-r", "/relatorio"];
export const telaComCompetencia = (caminho: string) =>
  caminho === "/" || TELAS_COM_COMPETENCIA.some((t) => caminho.startsWith(t));

/** Abre o seletor de mês nativo do navegador. */
function abrirSeletor(input: HTMLInputElement | null) {
  if (!input) return;
  try { input.showPicker(); } catch { input.focus(); }
}

/**
 * Competência principal, no menu lateral (abaixo do Buscar). Fica salva até o
 * usuário escolher outra, e todas as telas com competência seguem ela.
 */
export function CompetenciaMenu({ recolhido, onExpandir }: { recolhido: boolean; onExpandir: () => void }) {
  const { competencia, setCompetencia } = useApp();
  const campo = useRef<HTMLInputElement>(null);
  if (recolhido)
    return (
      <button onClick={onExpandir} title={`Competência: ${fmtCompLongo(competencia)} (clique para trocar)`}
        className="relative mx-2 mb-3 flex flex-col items-center rounded-xl bg-gradient-to-b from-orange-500/25 to-orange-500/10 py-1.5 text-orange-100 ring-1 ring-orange-400/40 hover:from-orange-500/35">
        <CalendarDays className="h-4 w-4 text-orange-300" />
        <span className="mt-0.5 text-[10px] font-semibold capitalize leading-tight">{fmtComp(competencia).replace("/20", "/")}</span>
      </button>
    );
  return (
    <div className="relative mx-4 mb-3 rounded-xl bg-gradient-to-br from-orange-500/25 via-orange-500/10 to-transparent p-2.5 ring-1 ring-orange-400/40">
      <label htmlFor="competencia-principal" className="flex items-center gap-1.5 px-0.5 text-[11px] font-bold uppercase tracking-[0.08em] text-orange-300">
        <CalendarDays className="h-3.5 w-3.5" /> Competência
      </label>
      <div className="mt-1.5 flex items-center gap-1">
        <button onClick={() => setCompetencia(mesVizinho(competencia, -1))} title="Mês anterior"
          className="rounded-lg p-1.5 text-marca-200 hover:bg-white/10 hover:text-white"><ChevronLeft className="h-4 w-4" /></button>
        <button onClick={() => abrirSeletor(campo.current)} title="Escolher mês/ano"
          className="relative min-w-0 flex-1 rounded-lg bg-white/10 py-1.5 text-center text-[15px] font-semibold text-white ring-1 ring-white/10 hover:bg-white/15">
          {fmtCompLongo(competencia)}
          <input ref={campo} id="competencia-principal" type="month" value={competencia} tabIndex={-1} aria-label="Competência principal"
            onChange={(e) => e.target.value && setCompetencia(e.target.value)}
            className="pointer-events-none absolute inset-0 h-full w-full opacity-0 [color-scheme:dark]" />
        </button>
        <button onClick={() => setCompetencia(mesVizinho(competencia, 1))} title="Próximo mês"
          className="rounded-lg p-1.5 text-marca-200 hover:bg-white/10 hover:text-white"><ChevronRight className="h-4 w-4" /></button>
      </div>
    </div>
  );
}

/**
 * Competência no alto da tela (Alertas, Notas, Apuração, Trabalhista e Balancete),
 * em destaque. Trocar aqui vale só para a tela: a principal continua a mesma.
 */
export function CompetenciaTopo() {
  const { competencia } = useApp();
  const [comp, setComp, diferente, voltar] = useCompetencia();
  const campo = useRef<HTMLInputElement>(null);
  return (
    <div className="flex items-center gap-2">
      {diferente && (
        <button onClick={voltar} title={`Voltar para a competência principal (${fmtCompLongo(competencia)})`}
          className="flex items-center gap-1 rounded-lg bg-amber-50 px-2 py-1 text-[11px] font-medium leading-tight text-amber-800 ring-1 ring-amber-200 hover:bg-amber-100">
          <RotateCcw className="h-3 w-3" />
          <span className="text-left">Só nesta tela<br /><span className="font-normal">principal: {fmtComp(competencia)}</span></span>
        </button>
      )}
      <div className={`flex items-center rounded-xl p-0.5 shadow-sm ring-2 ${diferente ? "bg-amber-50 ring-amber-400" : "bg-gradient-to-r from-orange-50 to-rose-50 ring-orange-400"}`}>
        <button onClick={() => setComp(mesVizinho(comp, -1))} title="Mês anterior" className="rounded-lg p-1.5 text-orange-700 hover:bg-white/80"><ChevronLeft className="h-4 w-4" /></button>
        <button onClick={() => abrirSeletor(campo.current)} title="Escolher mês/ano (só nesta tela)" className="relative flex items-center gap-2 rounded-lg px-2 py-1 text-left hover:bg-white/60">
          <CalendarDays className="h-[18px] w-[18px] text-orange-600" />
          <span>
            <span className="block text-[10px] font-bold uppercase leading-tight tracking-[0.08em] text-orange-600">Competência</span>
            <span className="block text-[15px] font-bold leading-tight text-slate-900">{fmtCompLongo(comp)}</span>
          </span>
          <input ref={campo} type="month" value={comp} tabIndex={-1} aria-label="Competência desta tela"
            onChange={(e) => e.target.value && setComp(e.target.value)}
            className="pointer-events-none absolute inset-0 h-full w-full opacity-0" />
        </button>
        <button onClick={() => setComp(mesVizinho(comp, 1))} title="Próximo mês" className="rounded-lg p-1.5 text-orange-700 hover:bg-white/80"><ChevronRight className="h-4 w-4" /></button>
      </div>
    </div>
  );
}
