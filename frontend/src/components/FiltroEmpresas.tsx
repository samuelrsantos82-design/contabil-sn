import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Building2, Check, ChevronRight, Search, X } from "lucide-react";
import { compararCodigo, fmtCnpj } from "../api";
import { useApp } from "../contexto";

/**
 * Filtro de empresas do menu lateral (acima da competência): todas ou algumas.
 * Fica salvo e vale para todas as telas com filtro de competência e empresa.
 */
export function FiltroEmpresasMenu({ recolhido, onExpandir }: { recolhido: boolean; onExpandir: () => void }) {
  const { todasEmpresas, filtroEmpresas, setFiltroEmpresas } = useApp();
  const [aberto, setAberto] = useState(false);
  const [termo, setTermo] = useState("");
  const botao = useRef<HTMLButtonElement>(null);
  const painel = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ top: 0, left: 0 });

  const ativas = useMemo(() => [...todasEmpresas].filter((e) => e.ativa).sort(compararCodigo), [todasEmpresas]);
  const sel = useMemo(() => new Set(filtroEmpresas ?? []), [filtroEmpresas]);
  const lista = useMemo(() => {
    const t = termo.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return ativas.filter((e) => !t || `${e.codigo ?? ""} ${e.razao_social} ${e.nome_fantasia ?? ""}`.toLowerCase().includes(t) || (dig.length >= 3 && e.cnpj.includes(dig)));
  }, [ativas, termo]);
  const escolhidas = ativas.filter((e) => sel.has(e.id));

  useLayoutEffect(() => {
    if (!aberto || !botao.current) return;
    const r = botao.current.getBoundingClientRect();
    setPos({ top: Math.max(8, Math.min(r.top, window.innerHeight - 520)), left: r.right + 10 });
  }, [aberto, recolhido]);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => {
      if (!painel.current?.contains(e.target as Node) && !botao.current?.contains(e.target as Node)) setAberto(false);
    };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setAberto(false); };
    document.addEventListener("mousedown", fora);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", fora); document.removeEventListener("keydown", esc); };
  }, [aberto]);

  const alternar = (id: number) => {
    const n = new Set(sel);
    if (n.has(id)) n.delete(id); else n.add(id);
    setFiltroEmpresas(n.size === 0 || n.size === ativas.length ? null : [...n]);
  };
  const marcarLista = () => setFiltroEmpresas([...new Set([...sel, ...lista.map((e) => e.id)])]);
  const titulo = !filtroEmpresas ? "Todas as empresas" : escolhidas.length === 1
    ? `${escolhidas[0].codigo ? escolhidas[0].codigo + " · " : ""}${escolhidas[0].razao_social}` : `${escolhidas.length} empresas`;
  const sub = !filtroEmpresas ? `${ativas.length} ativa(s)` : escolhidas.length === 1 ? fmtCnpj(escolhidas[0].cnpj) : `de ${ativas.length} ativas`;

  return (
    <>
      {recolhido ? (
        <button ref={botao} onClick={() => { onExpandir(); }} title={`Empresas: ${titulo} (clique para trocar)`}
          className="relative mx-2 mb-2 flex flex-col items-center rounded-xl bg-white/[0.08] py-1.5 text-marca-100 ring-1 ring-white/15 hover:bg-white/15">
          <Building2 className="h-4 w-4 text-marca-200" />
          <span className="mt-0.5 text-[10px] font-semibold leading-tight">{filtroEmpresas ? filtroEmpresas.length : "Todas"}</span>
        </button>
      ) : (
        <div className="relative mx-4 mb-2 rounded-xl bg-white/[0.06] p-2.5 ring-1 ring-white/15">
          <p className="flex items-center gap-1.5 px-0.5 text-[11px] font-bold uppercase tracking-[0.08em] text-marca-200">
            <Building2 className="h-3.5 w-3.5" /> Empresas
            {filtroEmpresas && (
              <button onClick={() => setFiltroEmpresas(null)} title="Voltar para todas as empresas"
                className="ml-auto rounded-md px-1.5 py-0.5 text-[10px] font-semibold normal-case tracking-normal text-marca-200 hover:bg-white/10 hover:text-white">Todas</button>
            )}
          </p>
          <button ref={botao} onClick={() => setAberto((a) => !a)} title="Escolher as empresas"
            className="mt-1.5 flex w-full items-center gap-2 rounded-lg bg-white/10 px-2.5 py-1.5 text-left ring-1 ring-white/10 hover:bg-white/15">
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-semibold text-white">{titulo}</span>
              <span className="block truncate text-[11px] text-marca-300">{sub}</span>
            </span>
            <ChevronRight className={`h-4 w-4 shrink-0 text-marca-200 transition ${aberto ? "rotate-180" : ""}`} />
          </button>
        </div>
      )}

      {aberto && !recolhido && (
        <div ref={painel} style={{ top: pos.top, left: pos.left }}
          className="surgir fixed z-50 flex max-h-[500px] w-[400px] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-800 shadow-2xl shadow-slate-900/20">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <div>
              <p className="text-sm font-semibold">Filtro de empresas</p>
              <p className="text-xs text-slate-500">Vale para todas as telas com competência e empresa</p>
            </div>
            <button onClick={() => setAberto(false)} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"><X className="h-4 w-4" /></button>
          </div>
          <div className="flex items-center gap-2 border-b border-slate-100 px-3">
            <Search className="h-4 w-4 text-slate-400" />
            <input autoFocus className="w-full py-2.5 text-sm outline-none placeholder:text-slate-400" placeholder="Código, razão social ou CNPJ"
              value={termo} onChange={(e) => setTermo(e.target.value)} />
          </div>
          <div className="flex items-center gap-2 border-b border-slate-100 px-3 py-2 text-xs">
            <button onClick={() => setFiltroEmpresas(null)}
              className={`rounded-lg px-2.5 py-1 font-medium ring-1 ${!filtroEmpresas ? "bg-marca-600 text-white ring-marca-600" : "text-slate-600 ring-slate-200 hover:bg-slate-50"}`}>
              Todas ({ativas.length})
            </button>
            {termo && lista.length > 0 && <button onClick={marcarLista} className="rounded-lg px-2.5 py-1 font-medium text-marca-700 ring-1 ring-marca-200 hover:bg-marca-50">Marcar as {lista.length} da busca</button>}
            {filtroEmpresas && <span className="ml-auto text-slate-500">{escolhidas.length} selecionada(s)</span>}
          </div>
          <div className="flex-1 overflow-y-auto p-1.5">
            {lista.map((e) => {
              const marcada = sel.has(e.id);
              return (
                <button key={e.id} onClick={() => alternar(e.id)}
                  className={`flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm transition ${marcada ? "bg-marca-50" : "hover:bg-slate-50"}`}>
                  <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md ring-1 ${marcada ? "bg-marca-600 text-white ring-marca-600" : "bg-white ring-slate-300"}`}>
                    {marcada && <Check className="h-3.5 w-3.5" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</span>
                    <span className="block text-xs text-slate-400">{fmtCnpj(e.cnpj)}</span>
                  </span>
                </button>
              );
            })}
            {lista.length === 0 && <p className="px-3 py-6 text-center text-sm text-slate-400">Nenhuma empresa encontrada</p>}
          </div>
          <div className="flex justify-end border-t border-slate-100 px-3 py-2">
            <button onClick={() => setAberto(false)} className="rounded-lg bg-marca-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-marca-700">Pronto</button>
          </div>
        </div>
      )}
    </>
  );
}
