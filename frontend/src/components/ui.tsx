import { X, Loader2, CheckCircle2, AlertCircle, ChevronLeft, ChevronRight, ChevronDown, ArrowUp, ArrowDown, ArrowUpDown } from "lucide-react";
import { createContext, ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variante?: "primario" | "secundario" | "perigo" | "fantasma";
  carregando?: boolean;
  icone?: ReactNode;
};

export function Botao({ variante = "primario", carregando, icone, children, className = "", ...p }: BtnProps) {
  const estilos = {
    primario: "bg-gradient-to-b from-marca-500 to-marca-700 text-white hover:from-marca-600 hover:to-marca-800 shadow-sm shadow-marca-900/20 ring-1 ring-inset ring-white/10",
    secundario: "bg-white text-slate-700 border border-slate-200 hover:border-slate-300 hover:bg-slate-50 shadow-xs",
    perigo: "bg-rose-600 text-white hover:bg-rose-700 shadow-sm",
    fantasma: "text-slate-600 hover:bg-slate-100",
  }[variante];
  return (
    <button
      {...p}
      disabled={p.disabled || carregando}
      className={`inline-flex items-center justify-center gap-2 rounded-xl px-3.5 py-2 text-sm font-medium transition active:scale-[.98] disabled:cursor-not-allowed disabled:opacity-50 ${estilos} ${className}`}
    >
      {carregando ? <Loader2 className="h-4 w-4 animate-spin" /> : icone}
      {children}
    </button>
  );
}

export function Cartao({ titulo, subtitulo, icone, acoes, children, className = "", semPadding }: { titulo?: ReactNode; subtitulo?: ReactNode; icone?: ReactNode; acoes?: ReactNode; children: ReactNode; className?: string; semPadding?: boolean }) {
  return (
    <section className={`surgir rounded-2xl border border-slate-200/70 bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04),0_4px_16px_-6px_rgba(76,29,149,0.08)] ${className}`}>
      {(titulo || acoes) && (
        <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            {icone && <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-marca-50 text-marca-600 [&>svg]:h-4 [&>svg]:w-4">{icone}</span>}
            <div className="min-w-0">
              <h2 className="truncate font-semibold text-slate-800">{titulo}</h2>
              {subtitulo && <p className="truncate text-xs text-slate-500">{subtitulo}</p>}
            </div>
          </div>
          <div className="flex shrink-0 gap-2">{acoes}</div>
        </header>
      )}
      <div className={semPadding ? "" : "p-5"}>{children}</div>
    </section>
  );
}

type Tom = "marca" | "laranja" | "azul" | "verde" | "ambar" | "rosa";
const TONS: Record<Tom, string> = {
  marca: "bg-marca-50 text-marca-600 ring-marca-100",
  laranja: "bg-orange-50 text-orange-600 ring-orange-100",
  azul: "bg-sky-50 text-sky-600 ring-sky-100",
  verde: "bg-emerald-50 text-emerald-600 ring-emerald-100",
  ambar: "bg-amber-50 text-amber-600 ring-amber-100",
  rosa: "bg-rose-50 text-rose-600 ring-rose-100",
};

/** Indicador (número de destaque) com ícone e, opcionalmente, variação. */
export function Kpi({ icone, rotulo, valor, tom = "marca", variacao, rodape, children, destaque }: {
  icone?: ReactNode; rotulo: string; valor: ReactNode; tom?: Tom; variacao?: { valor: number; bomQuandoSobe?: boolean; texto?: string } | null;
  rodape?: ReactNode; children?: ReactNode; destaque?: boolean;
}) {
  const sobe = variacao && variacao.valor > 0;
  const bom = variacao && (variacao.bomQuandoSobe ?? true) === !!sobe;
  return (
    <div className={`surgir group relative overflow-hidden rounded-2xl border p-5 transition hover:-translate-y-0.5 hover:shadow-md ${destaque
      ? "border-transparent bg-gradient-to-br from-marca-600 via-marca-700 to-marca-900 text-white shadow-lg shadow-marca-900/20"
      : "border-slate-200/70 bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)]"}`}>
      {destaque && <div className="pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full bg-orange-400/30 blur-2xl" />}
      <div className="relative flex items-start justify-between gap-3">
        <span className={`text-sm ${destaque ? "text-marca-100" : "text-slate-500"}`}>{rotulo}</span>
        {icone && <span className={`flex h-9 w-9 items-center justify-center rounded-xl ring-1 [&>svg]:h-[18px] [&>svg]:w-[18px] ${destaque ? "bg-white/15 text-white ring-white/20" : TONS[tom]}`}>{icone}</span>}
      </div>
      <p className="relative mt-1 text-[26px] font-semibold leading-tight tracking-tight tabular-nums">{valor}</p>
      {variacao && variacao.valor !== 0 && Number.isFinite(variacao.valor) && (
        <span className={`relative mt-1.5 inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-xs font-medium ${destaque ? "bg-white/15 text-white" : bom ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
          {sobe ? "▲" : "▼"} {Math.abs(variacao.valor).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%
          {variacao.texto && <span className={destaque ? "text-marca-100" : "font-normal text-slate-500"}>{variacao.texto}</span>}
        </span>
      )}
      {rodape && <p className={`relative mt-1.5 text-xs ${destaque ? "text-marca-100" : "text-slate-400"}`}>{rodape}</p>}
      {children}
    </div>
  );
}

export function Modal({ aberto, titulo, onFechar, children, largura = "max-w-lg" }: { aberto: boolean; titulo: string; onFechar: () => void; children: ReactNode; largura?: string }) {
  if (!aberto) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-16 backdrop-blur-sm" onMouseDown={onFechar}>
      <div className={`w-full ${largura} rounded-2xl bg-white shadow-xl`} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <h3 className="text-lg font-semibold">{titulo}</h3>
          <button onClick={onFechar} className="rounded-md p-1 text-slate-400 hover:bg-slate-100"><X className="h-5 w-5" /></button>
        </div>
        <div className="p-6">{children}</div>
      </div>
    </div>
  );
}

export function Campo({ rotulo, children, dica }: { rotulo: string; children: ReactNode; dica?: string }) {
  return (
    <label className="block">
      <span className="label">{rotulo}</span>
      {children}
      {dica && <span className="mt-1 block text-xs text-slate-400">{dica}</span>}
    </label>
  );
}

export function Selo({ cor = "slate", children }: { cor?: "slate" | "verde" | "amarelo" | "vermelho" | "azul"; children: ReactNode }) {
  const c = {
    slate: "bg-slate-100 text-slate-600",
    verde: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
    amarelo: "bg-amber-50 text-amber-700 ring-amber-600/20",
    vermelho: "bg-rose-50 text-rose-700 ring-rose-600/20",
    azul: "bg-sky-50 text-sky-700 ring-sky-600/20",
  }[cor];
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ring-transparent ${c}`}>{children}</span>;
}

export function Vazio({ icone, titulo, texto, acao }: { icone: ReactNode; titulo: string; texto?: string; acao?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center py-14 text-center">
      <div className="mb-4 rounded-2xl bg-gradient-to-br from-marca-50 to-orange-50 p-4 text-marca-600 ring-1 ring-marca-100">{icone}</div>
      <p className="font-medium text-slate-700">{titulo}</p>
      {texto && <p className="mt-1 max-w-sm text-sm text-slate-500">{texto}</p>}
      {acao && <div className="mt-4">{acao}</div>}
    </div>
  );
}

// ---- Avisos (toasts) ----
type Aviso = { id: number; tipo: "ok" | "erro"; texto: string };
const AvisoCtx = createContext<(tipo: "ok" | "erro", texto: string) => void>(() => {});
export const useAviso = () => useContext(AvisoCtx);

export function ProvedorAvisos({ children }: { children: ReactNode }) {
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const avisar = useCallback((tipo: "ok" | "erro", texto: string) => {
    const id = Date.now() + Math.random();
    setAvisos((a) => [...a, { id, tipo, texto }]);
    setTimeout(() => setAvisos((a) => a.filter((x) => x.id !== id)), tipo === "erro" ? 8000 : 4000);
  }, []);
  return (
    <AvisoCtx.Provider value={avisar}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex w-96 flex-col gap-2">
        {avisos.map((a) => (
          <div key={a.id} className={`flex items-start gap-2 rounded-xl px-4 py-3 text-sm shadow-lg ring-1 ${a.tipo === "ok" ? "bg-white text-slate-700 ring-emerald-200" : "bg-white text-rose-700 ring-rose-200"}`}>
            {a.tipo === "ok" ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />}
            <span>{a.texto}</span>
          </div>
        ))}
      </div>
    </AvisoCtx.Provider>
  );
}

export function Cabecalho({ titulo, subtitulo, acoes, sobretitulo }: { titulo: ReactNode; subtitulo?: ReactNode; acoes?: ReactNode; sobretitulo?: string }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {sobretitulo && <p className="mb-1 text-xs font-semibold uppercase tracking-[0.14em] text-marca-600">{sobretitulo}</p>}
        <h1 className="text-[28px] font-semibold leading-tight tracking-tight text-slate-900">{titulo}</h1>
        {subtitulo && <p className="mt-1 text-sm text-slate-500">{subtitulo}</p>}
      </div>
      <div className="nao-imprimir flex flex-wrap items-center gap-2">{acoes}</div>
    </div>
  );
}

// ---- Paginação e ordenação de tabelas ----
export function Paginacao({ pagina, total, porPagina, onPagina }: { pagina: number; total: number; porPagina: number; onPagina: (p: number) => void }) {
  const paginas = Math.max(1, Math.ceil(total / porPagina));
  if (total <= porPagina) return null;
  const ini = (pagina - 1) * porPagina + 1;
  const fim = Math.min(total, pagina * porPagina);
  // janela de até 5 números em volta da página atual
  const de = Math.max(1, Math.min(pagina - 2, paginas - 4));
  const nums = Array.from({ length: Math.min(5, paginas) }, (_, i) => de + i);
  const btn = "flex h-8 min-w-8 items-center justify-center rounded-lg px-2 text-sm transition disabled:opacity-40";
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-5 py-3 text-sm text-slate-500">
      <span>{ini}–{fim} de {total}</span>
      <div className="flex items-center gap-1">
        <button className={`${btn} hover:bg-slate-100`} disabled={pagina === 1} onClick={() => onPagina(pagina - 1)} title="Anterior"><ChevronLeft className="h-4 w-4" /></button>
        {nums.map((n) => (
          <button key={n} onClick={() => onPagina(n)} className={`${btn} ${n === pagina ? "bg-marca-600 font-semibold text-white shadow-sm" : "hover:bg-slate-100"}`}>{n}</button>
        ))}
        <button className={`${btn} hover:bg-slate-100`} disabled={pagina === paginas} onClick={() => onPagina(pagina + 1)} title="Próxima"><ChevronRight className="h-4 w-4" /></button>
      </div>
    </div>
  );
}

export type Ordem<C extends string> = { campo: C; crescente: boolean };

export function CabecalhoOrdenavel<C extends string>({ campo, ordem, onOrdem, children }: { campo: C; ordem: Ordem<C>; onOrdem: (o: Ordem<C>) => void; children: ReactNode }) {
  const ativo = ordem.campo === campo;
  const I = !ativo ? ArrowUpDown : ordem.crescente ? ArrowUp : ArrowDown;
  return (
    <th>
      <button type="button" onClick={() => onOrdem({ campo, crescente: ativo ? !ordem.crescente : true })}
        className={`inline-flex items-center gap-1 uppercase tracking-wider hover:text-marca-700 ${ativo ? "text-marca-700" : ""}`}
        title={ativo ? (ordem.crescente ? "Crescente (clique para decrescente)" : "Decrescente (clique para crescente)") : "Ordenar"}>
        {children}<I className="h-3.5 w-3.5" />
      </button>
    </th>
  );
}

// ---- Menu suspenso de ações ----
export type ItemMenu = { rotulo: string; icone?: ReactNode; onClick: () => void; desativado?: boolean; dica?: string; perigo?: boolean; separador?: boolean };

export function MenuAcoes({ rotulo, icone, itens, variante = "secundario", carregando }: { rotulo: string; icone?: ReactNode; itens: ItemMenu[]; variante?: "primario" | "secundario"; carregando?: boolean }) {
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setAberto(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  return (
    <div ref={ref} className="relative">
      <Botao variante={variante} icone={icone} carregando={carregando} onClick={() => setAberto((a) => !a)}>
        {rotulo}<ChevronDown className={`h-4 w-4 transition ${aberto ? "rotate-180" : ""}`} />
      </Botao>
      {aberto && (
        <div className="surgir absolute right-0 top-full z-40 mt-2 w-72 overflow-hidden rounded-2xl border border-slate-200 bg-white p-1.5 shadow-2xl shadow-slate-900/10">
          {itens.map((it, i) => (
            <div key={i}>
              {it.separador && <div className="my-1 border-t border-slate-100" />}
              <button disabled={it.desativado} onClick={() => { setAberto(false); it.onClick(); }}
                className={`flex w-full items-start gap-3 rounded-xl px-3 py-2 text-left text-sm transition disabled:cursor-not-allowed disabled:opacity-40 ${it.perigo ? "text-rose-700 hover:bg-rose-50" : "text-slate-700 hover:bg-slate-50"}`}>
                <span className={`mt-0.5 [&>svg]:h-4 [&>svg]:w-4 ${it.perigo ? "text-rose-500" : "text-slate-400"}`}>{it.icone}</span>
                <span className="min-w-0">
                  <span className="block font-medium">{it.rotulo}</span>
                  {it.dica && <span className="block text-xs text-slate-400">{it.dica}</span>}
                </span>
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
