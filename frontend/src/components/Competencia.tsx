import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { useRef } from "react";
import { fmtCompLongo, mesVizinho } from "../api";
import { useApp } from "../contexto";

/** Telas cuja competência fica no alto, ao lado do filtro de empresas. */
export const TELAS_COMPETENCIA_TOPO = ["/alertas", "/notas", "/apuracao", "/esocial", "/trabalhista/calculo-folha", "/trabalhista/eventos", "/trabalhista/tabelas-calculo", "/contabil/balancete", "/contabil/lancamento-despesa", "/pagamentos-ecac"];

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
 * v0.17.7: a competência fica só no alto da tela, em destaque. Trocar aqui vale para todas as telas
 * e fica salvo até escolher outra.
 */
export function CompetenciaTopo() {
  const { competencia: comp, setCompetencia: setComp } = useApp();
  const campo = useRef<HTMLInputElement>(null);
  return (
    <div className="flex items-center rounded-xl bg-gradient-to-r from-orange-50 to-rose-50 p-0.5 shadow-sm ring-2 ring-orange-400">
      <button onClick={() => setComp(mesVizinho(comp, -1))} title="Mês anterior" className="rounded-lg p-1.5 text-orange-700 hover:bg-white/80"><ChevronLeft className="h-4 w-4" /></button>
      <button onClick={() => abrirSeletor(campo.current)} title="Escolher mês/ano (vale para todas as telas)" className="relative flex items-center gap-2 rounded-lg px-2 py-1 text-left hover:bg-white/60">
        <CalendarDays className="h-[18px] w-[18px] text-orange-600" />
        <span>
          <span className="block text-[10px] font-bold uppercase leading-tight tracking-[0.08em] text-orange-600">Competência</span>
          <span className="block text-[15px] font-bold leading-tight text-slate-900">{fmtCompLongo(comp)}</span>
        </span>
        <input ref={campo} type="month" value={comp} tabIndex={-1} aria-label="Competência"
          onChange={(e) => e.target.value && setComp(e.target.value)}
          className="pointer-events-none absolute inset-0 h-full w-full opacity-0" />
      </button>
      <button onClick={() => setComp(mesVizinho(comp, 1))} title="Próximo mês" className="rounded-lg p-1.5 text-orange-700 hover:bg-white/80"><ChevronRight className="h-4 w-4" /></button>
    </div>
  );
}
