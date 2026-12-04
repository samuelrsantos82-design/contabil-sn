import { X, Loader2, CheckCircle2, AlertCircle } from "lucide-react";
import { createContext, ReactNode, useCallback, useContext, useState } from "react";

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variante?: "primario" | "secundario" | "perigo" | "fantasma";
  carregando?: boolean;
  icone?: ReactNode;
};

export function Botao({ variante = "primario", carregando, icone, children, className = "", ...p }: BtnProps) {
  const estilos = {
    primario: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm",
    secundario: "bg-white text-slate-700 border border-slate-300 hover:bg-slate-50 shadow-sm",
    perigo: "bg-rose-600 text-white hover:bg-rose-700 shadow-sm",
    fantasma: "text-slate-600 hover:bg-slate-100",
  }[variante];
  return (
    <button
      {...p}
      disabled={p.disabled || carregando}
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${estilos} ${className}`}
    >
      {carregando ? <Loader2 className="h-4 w-4 animate-spin" /> : icone}
      {children}
    </button>
  );
}

export function Cartao({ titulo, acoes, children, className = "" }: { titulo?: ReactNode; acoes?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}>
      {(titulo || acoes) && (
        <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
          <h2 className="font-semibold text-slate-800">{titulo}</h2>
          <div className="flex gap-2">{acoes}</div>
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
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
      <div className="mb-3 rounded-full bg-emerald-50 p-3 text-emerald-600">{icone}</div>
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

export function Cabecalho({ titulo, subtitulo, acoes }: { titulo: string; subtitulo?: string; acoes?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">{titulo}</h1>
        {subtitulo && <p className="mt-1 text-sm text-slate-500">{subtitulo}</p>}
      </div>
      <div className="flex flex-wrap gap-2">{acoes}</div>
    </div>
  );
}
