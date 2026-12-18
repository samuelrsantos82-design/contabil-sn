import { useEffect, useMemo, useRef, useState } from "react";
import { Building2, Check, ChevronDown, Search, X } from "lucide-react";
import { compararCodigo, Empresa, fmtCnpj } from "../api";
import { useApp } from "../contexto";

const iniciais = (nome?: string) => (nome ?? "").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";

/**
 * v0.17.7: seletor de empresas "Todas ou algumas". valor null = todas.
 * Usado no alto da tela (filtro global, salvo para todas as telas) e dentro dos radares (filtro só da tela).
 */
export function SeletorEmpresas({ valor, onMudar, empresas, subtitulo, compacto = false, direita = false }: {
  valor: number[] | null; onMudar: (ids: number[] | null) => void; empresas: Empresa[]; subtitulo?: string; compacto?: boolean; direita?: boolean;
}) {
  const [aberto, setAberto] = useState(false);
  const [termo, setTermo] = useState("");
  const caixa = useRef<HTMLDivElement>(null);
  const ativas = useMemo(() => [...empresas].filter((e) => e.ativa).sort(compararCodigo), [empresas]);
  const sel = useMemo(() => new Set(valor ?? []), [valor]);
  const lista = useMemo(() => {
    const t = termo.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return ativas.filter((e) => !t || `${e.codigo ?? ""} ${e.razao_social} ${e.nome_fantasia ?? ""}`.toLowerCase().includes(t) || (dig.length >= 3 && e.cnpj.includes(dig)));
  }, [ativas, termo]);
  const escolhidas = ativas.filter((e) => sel.has(e.id));

  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!caixa.current?.contains(e.target as Node)) setAberto(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setAberto(false); };
    document.addEventListener("mousedown", fora);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", fora); document.removeEventListener("keydown", esc); };
  }, [aberto]);

  const alternar = (id: number) => {
    const n = new Set(sel);
    if (n.has(id)) n.delete(id); else n.add(id);
    onMudar(n.size === 0 || n.size === ativas.length ? null : [...n]);
  };
  const so = (id: number) => { onMudar([id]); setAberto(false); setTermo(""); };
  const marcarLista = () => onMudar([...new Set([...sel, ...lista.map((e) => e.id)])]);
  const todas = !valor;
  const uma = escolhidas.length === 1 ? escolhidas[0] : undefined;
  const titulo = todas ? "Todas as empresas" : uma ? `${uma.codigo ? uma.codigo + " · " : ""}${uma.razao_social}` : `${escolhidas.length} empresas selecionadas`;
  const sub = todas ? `${ativas.length} empresa(s) ativas` : uma ? fmtCnpj(uma.cnpj) : `de ${ativas.length} ativas`;

  return (
    <div ref={caixa} className="relative">
      <button onClick={() => setAberto((a) => !a)} title="Escolher as empresas: todas ou algumas"
        className={`flex max-w-md items-center gap-2.5 rounded-xl border border-slate-200 bg-white text-left text-sm shadow-xs transition hover:border-marca-300 ${compacto ? "py-1 pl-1 pr-2.5" : "py-1.5 pl-1.5 pr-3"}`}>
        <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[11px] font-semibold text-white ${todas ? "bg-slate-800" : "bg-gradient-to-br from-marca-500 to-marca-700"}`}>
          {todas ? <Building2 className="h-3.5 w-3.5" /> : uma ? iniciais(uma.razao_social) : escolhidas.length}
        </span>
        <span className="min-w-0">
          <span className="block max-w-72 truncate font-medium leading-tight text-slate-800">{ativas.length ? titulo : "Nenhuma empresa cadastrada"}</span>
          <span className="block text-[11px] leading-tight text-slate-400">{subtitulo ?? sub}</span>
        </span>
        <ChevronDown className={`ml-1 h-4 w-4 shrink-0 text-slate-400 transition ${aberto ? "rotate-180" : ""}`} />
      </button>

      {aberto && (
        <div className={`surgir absolute top-full z-50 mt-2 flex max-h-[480px] w-[420px] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-800 shadow-2xl shadow-slate-900/15 ${direita ? "right-0" : "left-0"}`}>
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <div>
              <p className="text-sm font-semibold">Empresas</p>
              <p className="text-xs text-slate-500">Marque uma ou várias; "Todas" volta para todas</p>
            </div>
            <button onClick={() => setAberto(false)} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"><X className="h-4 w-4" /></button>
          </div>
          <div className="flex items-center gap-2 border-b border-slate-100 px-3">
            <Search className="h-4 w-4 text-slate-400" />
            <input autoFocus className="w-full py-2.5 text-sm outline-none placeholder:text-slate-400" placeholder="Código, razão social ou CNPJ"
              value={termo} onChange={(e) => setTermo(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && lista.length === 1) so(lista[0].id); }} />
          </div>
          <div className="flex items-center gap-2 border-b border-slate-100 px-3 py-2 text-xs">
            <button onClick={() => onMudar(null)}
              className={`rounded-lg px-2.5 py-1 font-medium ring-1 ${todas ? "bg-marca-600 text-white ring-marca-600" : "text-slate-600 ring-slate-200 hover:bg-slate-50"}`}>
              Todas ({ativas.length})
            </button>
            {termo && lista.length > 0 && <button onClick={marcarLista} className="rounded-lg px-2.5 py-1 font-medium text-marca-700 ring-1 ring-marca-200 hover:bg-marca-50">Marcar as {lista.length} da busca</button>}
            {!todas && <span className="ml-auto text-slate-500">{escolhidas.length} selecionada(s)</span>}
          </div>
          <div className="flex-1 overflow-y-auto p-1.5">
            {lista.map((e) => {
              const marcada = sel.has(e.id);
              return (
                <div key={e.id} className={`group flex items-center gap-1 rounded-xl pr-1.5 transition ${marcada ? "bg-marca-50" : "hover:bg-slate-50"}`}>
                  <button onClick={() => alternar(e.id)} className="flex min-w-0 flex-1 items-center gap-3 px-2.5 py-2 text-left text-sm">
                    <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md ring-1 ${marcada ? "bg-marca-600 text-white ring-marca-600" : "bg-white ring-slate-300"}`}>
                      {marcada && <Check className="h-3.5 w-3.5" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</span>
                      <span className="block text-xs text-slate-400">{fmtCnpj(e.cnpj)}</span>
                    </span>
                  </button>
                  <button onClick={() => so(e.id)} title="Ver só esta empresa"
                    className="rounded-lg px-2 py-1 text-[11px] font-medium text-marca-700 opacity-0 ring-1 ring-marca-200 hover:bg-white group-hover:opacity-100">só esta</button>
                </div>
              );
            })}
            {lista.length === 0 && <p className="px-3 py-6 text-center text-sm text-slate-400">Nenhuma empresa encontrada</p>}
          </div>
          <div className="flex justify-end border-t border-slate-100 px-3 py-2">
            <button onClick={() => setAberto(false)} className="rounded-lg bg-marca-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-marca-700">Pronto</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Filtro global de empresas, no alto da tela: salvo e aplicado em todas as telas até mudar. */
export function FiltroEmpresasTopo() {
  const { todasEmpresas, filtroEmpresas, setFiltroEmpresas } = useApp();
  return <SeletorEmpresas valor={filtroEmpresas} onMudar={setFiltroEmpresas} empresas={todasEmpresas} direita />;
}
