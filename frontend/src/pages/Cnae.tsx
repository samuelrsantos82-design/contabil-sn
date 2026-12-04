import { useCallback, useEffect, useRef, useState } from "react";
import { Bot, CloudDownload, Download, Search, Sparkles, Tags } from "lucide-react";
import { api, baixar } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Cnae = {
  codigo: string; formatado: string; descricao: string; secao?: string; situacao: string | null; anexo: string | null;
  fator_r: boolean; observacao?: string | null; origem?: string | null; empresas: number;
};
type Lista = { total: number; itens: Cnae[]; resumo: Record<string, number>; base_total: number };
type Status = { rodando: boolean; total: number; feitos: number; erros: string[]; fim?: string | null };

const FILTROS: [string, string][] = [
  ["minhas", "CNAEs das minhas empresas"], ["todos", "Todos"], ["pendentes", "Não classificados"],
  ["fator_r", "Fator R"], ["vedados", "Vedados e ambíguos"], ["manuais", "Alterados à mão"],
];

export default function CnaePagina() {
  const { usuario, recarregarEmpresas } = useApp();
  const avisar = useAviso();
  const [busca, setBusca] = useState("");
  const [filtro, setFiltro] = useState("minhas");
  const [dados, setDados] = useState<Lista | null>(null);
  const [baixandoIbge, setBaixandoIbge] = useState(false);
  const [analistaAberto, setAnalistaAberto] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const carregar = useCallback(async () => {
    const qs = new URLSearchParams({ busca, filtro, limite: "300" });
    setDados(await api.get<Lista>(`/api/cnaes?${qs}`));
  }, [busca, filtro]);

  useEffect(() => {
    const t = setTimeout(carregar, 250);
    return () => clearTimeout(t);
  }, [carregar]);

  const acompanhar = useCallback(() => {
    clearInterval(timer.current);
    timer.current = window.setInterval(async () => {
      const s = await api.get<Status>("/api/cnaes/analista/status");
      setStatus(s);
      if (!s.rodando) {
        clearInterval(timer.current);
        carregar();
        recarregarEmpresas();
        if (s.erros.length) avisar("erro", `Analista terminou com avisos: ${s.erros[0]}`);
        else avisar("ok", `Analista classificou ${s.feitos} CNAE(s)`);
      }
    }, 1500);
  }, [carregar, recarregarEmpresas, avisar]);

  useEffect(() => {
    api.get<Status>("/api/cnaes/analista/status").then((s) => { setStatus(s); if (s.rodando) acompanhar(); });
    return () => clearInterval(timer.current);
  }, [acompanhar]);

  const atualizarIbge = async () => {
    setBaixandoIbge(true);
    try {
      const r = await api.post<{ total: number; novos: number }>("/api/cnaes/atualizar-ibge");
      avisar("ok", `Base do IBGE atualizada: ${r.total} subclasses (${r.novos} novas)`);
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setBaixandoIbge(false);
    }
  };

  const iniciarAnalista = async (escopo: string, codigos: string[] = []) => {
    try {
      const s = await api.post<Status>("/api/cnaes/analista", { escopo, codigos, refazer_manuais: false });
      setStatus(s);
      setAnalistaAberto(false);
      acompanhar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const salvar = async (c: Cnae, mud: Partial<Cnae>) => {
    const novo = { ...c, ...mud };
    if (mud.fator_r) { novo.anexo = "V"; novo.situacao = novo.situacao ?? "permitido"; }
    if (mud.anexo && !novo.situacao) novo.situacao = "permitido";
    try {
      const r = await api.patch<Cnae>(`/api/cnaes/${c.codigo}`, { situacao: novo.situacao, anexo: novo.anexo, fator_r: novo.fator_r });
      setDados((d) => d && { ...d, itens: d.itens.map((x) => (x.codigo === c.codigo ? { ...x, ...r, empresas: x.empresas } : x)) });
      recarregarEmpresas();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const pct = status && status.total ? Math.round((status.feitos / status.total) * 100) : 0;
  const r = dados?.resumo ?? {};

  return (
    <>
      <Cabecalho titulo="CNAE" subtitulo="Classificação das atividades para o Simples Nacional: anexo, Fator R e vedações" acoes={<>
        {usuario?.admin && <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} carregando={baixandoIbge} onClick={atualizarIbge}>Atualizar base do IBGE</Botao>}
        <Botao variante="secundario" icone={<Download className="h-4 w-4" />} onClick={() => baixar("/api/cnaes/exportar", "cnaes_simples.xlsx")}>Exportar</Botao>
        <Botao icone={<Sparkles className="h-4 w-4" />} onClick={() => setAnalistaAberto(true)} disabled={status?.rodando}>Analista</Botao>
      </>} />

      {status?.rodando && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
          <p className="flex items-center gap-2 text-sm font-medium text-emerald-800"><Bot className="h-4 w-4 animate-pulse" /> O Analista está classificando {status.total} CNAE(s)... {status.feitos} prontos</p>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-emerald-100"><div className="h-full bg-emerald-500 transition-all" style={{ width: `${pct}%` }} /></div>
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        {[["Na base", dados?.base_total ?? 0, "text-slate-800"], ["Permitidos", r.permitido ?? 0, "text-emerald-700"], ["Vedados / ambíguos", (r.vedado ?? 0) + (r.ambiguo ?? 0), "text-rose-700"], ["Não classificados", r.pendente ?? 0, "text-amber-700"]].map(([t, v, c]) => (
          <div key={t as string} className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm"><p className="text-xs text-slate-500">{t}</p><p className={`text-xl font-bold ${c}`}>{v as number}</p></div>
        ))}
      </div>

      <Cartao>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="relative w-80">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Código ou descrição" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          <div className="flex flex-wrap gap-1">
            {FILTROS.map(([v, t]) => (
              <button key={v} onClick={() => setFiltro(v)} className={`rounded-full px-3 py-1 text-xs ${filtro === v ? "bg-emerald-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>{t}</button>
            ))}
          </div>
          {dados && <span className="ml-auto text-xs text-slate-400">{dados.total} resultado(s){dados.total > dados.itens.length ? `, mostrando ${dados.itens.length}` : ""}</span>}
        </div>

        {dados && dados.base_total === 0 ? (
          <Vazio icone={<Tags />} titulo="A base de CNAEs está vazia" texto="Clique em “Atualizar base do IBGE” para baixar a lista oficial. Os CNAEs das empresas importadas também aparecem aqui." />
        ) : (
          <div className="-mx-5 -mb-5 overflow-x-auto">
            <table className="tabela">
              <thead><tr><th>CNAE</th><th>Descrição</th><th>Situação</th><th>Fator R</th><th>Anexo do Simples</th><th>Origem</th><th></th></tr></thead>
              <tbody>
                {dados?.itens.map((c) => (
                  <tr key={c.codigo} className={c.situacao === "vedado" ? "bg-rose-50/40" : ""}>
                    <td className="whitespace-nowrap font-mono text-xs">{c.formatado}{c.empresas > 0 && <p className="font-sans text-[11px] text-emerald-600">{c.empresas} empresa(s)</p>}</td>
                    <td className="max-w-md text-xs">{c.descricao}{c.observacao && <p className="mt-0.5 text-[11px] text-slate-400">{c.observacao}</p>}</td>
                    <td>
                      <select className="rounded border border-slate-200 bg-white px-1.5 py-1 text-xs" value={c.situacao ?? ""} onChange={(e) => salvar(c, { situacao: e.target.value || null })}>
                        <option value="">Não classificado</option>
                        <option value="permitido">Permitido</option>
                        <option value="ambiguo">Ambíguo</option>
                        <option value="vedado">Vedado ao Simples</option>
                      </select>
                    </td>
                    <td>
                      <select className="rounded border border-slate-200 bg-white px-1.5 py-1 text-xs" value={c.fator_r ? "sim" : "nao"} disabled={c.situacao === "vedado"} onChange={(e) => salvar(c, { fator_r: e.target.value === "sim" })}>
                        <option value="nao">Não</option><option value="sim">Sim</option>
                      </select>
                    </td>
                    <td>
                      {c.situacao === "vedado" ? <Selo cor="vermelho">Não pode optar pelo Simples</Selo> : c.fator_r ? <Selo cor="azul">III ou V (Fator R)</Selo> : (
                        <select className="rounded border border-slate-200 bg-white px-1.5 py-1 text-xs" value={c.anexo ?? ""} onChange={(e) => salvar(c, { anexo: e.target.value || null })}>
                          <option value="">—</option>
                          {["I", "II", "III", "IV", "V"].map((a) => <option key={a} value={a}>Anexo {a}</option>)}
                        </select>
                      )}
                    </td>
                    <td>{c.origem === "analista" ? <Selo cor="verde">Analista</Selo> : c.origem === "manual" ? <Selo cor="azul">Manual</Selo> : null}</td>
                    <td><button title="Pedir ao Analista" disabled={status?.rodando} onClick={() => iniciarAnalista("codigos", [c.codigo])} className="text-slate-400 hover:text-emerald-600 disabled:opacity-30"><Sparkles className="h-4 w-4" /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Cartao>

      <Modal aberto={analistaAberto} titulo="Analista (IA)" onFechar={() => setAnalistaAberto(false)}>
        <p className="text-sm text-slate-600">O Analista usa inteligência artificial (Google Gemini, cota gratuita) para sugerir, para cada CNAE, se é permitido no Simples, o anexo e se depende do Fator R, citando o fundamento da LC 123. <b>Confira as sugestões</b>: você pode mudar qualquer uma na tabela.</p>
        <p className="mt-2 text-xs text-slate-400">CNAEs alterados à mão não são reclassificados. Cada lote de 50 CNAEs é uma chamada; para respeitar a cota gratuita, os lotes são enviados com intervalo, então listas grandes levam alguns minutos.</p>
        <div className="mt-5 space-y-2">
          <Botao className="w-full" onClick={() => iniciarAnalista("minhas")}>Classificar os CNAEs das minhas empresas</Botao>
          <Botao variante="secundario" className="w-full" onClick={() => iniciarAnalista("pendentes")}>Classificar todos os não classificados ({r.pendente ?? 0})</Botao>
        </div>
      </Modal>
    </>
  );
}
