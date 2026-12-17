import { useEffect, useMemo, useRef, useState } from "react";
import { CheckSquare, ChevronDown, CloudDownload, Download, FileCheck2, FileText, Hash, Loader2, Radar, Receipt, ScrollText, Search, Square, X } from "lucide-react";
import { api, ApiError, compAtual, compararCodigo, fmtCnpj, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, CabecalhoOrdenavel, Cartao, Ordem, Paginacao, Selo, useAviso, Vazio } from "../components/ui";

type TipoDoc = "recibo" | "declaracao" | "extrato" | "das";
type Linha = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; competencia: string;
  transmitida_em: string | null; transmitida_sistema: boolean; numero_declaracao: string | null;
  numero_das: string | null; das_pago: boolean | null; consultado_em: string | null;
  documentos: Record<TipoDoc, string | null>;
};

const DOCS: { tipo: TipoDoc; titulo: string; icone: typeof FileText }[] = [
  { tipo: "recibo", titulo: "Recibo", icone: FileCheck2 },
  { tipo: "declaracao", titulo: "Declaração", icone: ScrollText },
  { tipo: "extrato", titulo: "Extrato", icone: FileText },
  { tipo: "das", titulo: "DAS", icone: Receipt },
];
// opções do botão Baixar
const OPCOES_BAIXAR: { tipo: TipoDoc; rotulo: string }[] = [
  { tipo: "das", rotulo: "Baixar DAS" },
  { tipo: "recibo", rotulo: "Baixar Recibo" },
  { tipo: "extrato", rotulo: "Baixar Extrato" },
  { tipo: "declaracao", rotulo: "Baixar Declaração" },
];
const chave = (l: { empresa_id: number; competencia: string }) => `${l.empresa_id}|${l.competencia}`;
const fmtDataHora = (d: string) => new Date(d).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

/** Nome do arquivo no Content-Disposition (filename*=UTF-8''...). */
function nomeDoArquivo(r: Response, padrao: string) {
  const cd = r.headers.get("Content-Disposition") ?? "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) ?? cd.match(/filename="?([^";]+)"?/i);
  return m ? decodeURIComponent(m[1]) : padrao;
}

async function erroDe(r: Response) {
  const js = await r.json().catch(() => null);
  return new ApiError(js?.detail ?? r.statusText, r.status);
}

export default function RadarPgdas() {
  const { empresa, todas, setEmpresaId } = useApp();
  // como no Painel, o Radar começa com "Todas as empresas" no filtro do topo
  useEffect(() => { setEmpresaId(0); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const avisar = useAviso();
  const [periodo, setPeriodo] = useState<"mensal" | "anual">("mensal");
  const [comp, setComp] = useState(compAtual());
  const [ano, setAno] = useState(Number(compAtual().slice(0, 4)));
  const [linhas, setLinhas] = useState<Linha[] | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [porPagina, setPorPagina] = useState(25);
  const [pagina, setPagina] = useState(1);
  const [ordem, setOrdem] = useState<Ordem<"codigo" | "razao">>({ campo: "codigo", crescente: true });
  const [fCodigo, setFCodigo] = useState("");
  const [fRazao, setFRazao] = useState("");
  const [fCnpj, setFCnpj] = useState("");
  const [selecionadas, setSelecionadas] = useState<Set<string>>(new Set());
  const [abrindo, setAbrindo] = useState<string | null>(null);
  const [consultando, setConsultando] = useState(false);

  const consulta = periodo === "mensal" ? `ano=${comp.slice(0, 4)}&mes=${Number(comp.slice(5, 7))}` : `ano=${ano}`;
  const recarregar = () => {
    setCarregando(true);
    return api.get<{ linhas: Linha[] }>(`/api/radar-pgdas?${consulta}`).then((r) => setLinhas(r.linhas))
      .catch((e) => avisar("erro", e.message)).finally(() => setCarregando(false));
  };
  useEffect(() => { recarregar(); setSelecionadas(new Set()); }, [consulta]); // eslint-disable-line react-hooks/exhaustive-deps

  const filtradas = useMemo(() => {
    const cod = fCodigo.trim().toLowerCase();
    const raz = fRazao.trim().toLowerCase();
    const cnpj = fCnpj.replace(/\D/g, "");
    const lista = (linhas ?? [])
      .filter((l) => todas || !empresa || l.empresa_id === empresa.id)
      .filter((l) => !cod || (l.codigo ?? "").toLowerCase().includes(cod))
      .filter((l) => !raz || l.razao_social.toLowerCase().includes(raz))
      .filter((l) => !cnpj || l.cnpj.includes(cnpj));
    const porCodigo = (a: Linha, b: Linha) => compararCodigo(a, b) || b.competencia.localeCompare(a.competencia);
    const porRazao = (a: Linha, b: Linha) => a.razao_social.localeCompare(b.razao_social, "pt-BR") || b.competencia.localeCompare(a.competencia);
    lista.sort(ordem.campo === "codigo" ? porCodigo : porRazao);
    if (!ordem.crescente) lista.reverse();
    return lista;
  }, [linhas, fCodigo, fRazao, fCnpj, ordem, todas, empresa]);

  const paginas = Math.max(1, Math.ceil(filtradas.length / porPagina));
  useEffect(() => { setPagina(1); }, [fCodigo, fRazao, fCnpj, ordem, porPagina, consulta]);
  useEffect(() => { if (pagina > paginas) setPagina(paginas); }, [pagina, paginas]);
  const visiveis = filtradas.slice((pagina - 1) * porPagina, pagina * porPagina);

  // seleção (vale para a lista filtrada inteira, não só a página)
  const escolhidas = filtradas.filter((l) => selecionadas.has(chave(l)));
  const todasMarcadas = filtradas.length > 0 && escolhidas.length === filtradas.length;
  const alternar = (l: Linha) => setSelecionadas((s) => { const n = new Set(s); if (n.has(chave(l))) n.delete(chave(l)); else n.add(chave(l)); return n; });
  const alternarTodas = () => setSelecionadas(todasMarcadas ? new Set() : new Set(filtradas.map(chave)));

  const abrirDoc = async (l: Linha, tipo: TipoDoc) => {
    const id = `${chave(l)}|${tipo}`;
    // a janela abre já no clique (senão o navegador bloqueia o pop-up)
    const janela = window.open("", "_blank");
    janela?.document.write("<p style='font-family:sans-serif;color:#555'>Buscando o documento no PGDAS-D…</p>");
    setAbrindo(id);
    try {
      const r = await fetch(`/api/radar-pgdas/${l.empresa_id}/${l.competencia}/${tipo}`, { credentials: "include" });
      if (!r.ok) throw await erroDe(r);
      const url = URL.createObjectURL(await r.blob());
      if (janela) janela.location.href = url; else window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      if (!l.documentos[tipo]) recarregar();
    } catch (e) {
      janela?.close();
      avisar("erro", (e as Error).message);
    } finally {
      setAbrindo(null);
    }
  };

  const consultarReceita = async () => {
    const ids = [...new Set(escolhidas.map((l) => l.empresa_id))];
    const anos = [...new Set(escolhidas.map((l) => Number(l.competencia.slice(0, 4))))];
    setConsultando(true);
    try {
      let ok = 0; const erros: string[] = [];
      for (const a of anos) {
        const r = await api.post<{ consultadas: number; erros: { razao_social: string; erro: string }[] }>("/api/radar-pgdas/consultar", { empresas: ids, ano: a });
        ok += r.consultadas;
        erros.push(...r.erros.map((x) => `${x.razao_social}: ${x.erro}`));
      }
      await recarregar();
      if (erros.length) avisar("erro", `${erros.length} empresa(s) com erro. ${erros[0]}`);
      else avisar("ok", `Log atualizado pela Receita: ${ok} consulta(s)`);
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="Radar PGDAS"
        subtitulo="Recibo, declaração, extrato e DAS do PGDAS-D de cada empresa, com a data da transmissão"
        acoes={<>
          <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} disabled={!escolhidas.length} carregando={consultando}
            onClick={consultarReceita} title="Busca na Receita a data da transmissão e o número do DAS das empresas selecionadas (uma consulta por empresa)">
            Consultar na Receita
          </Botao>
          <BotaoBaixar escolhidas={escolhidas} aoTerminar={recarregar} />
        </>} />

      <Cartao semPadding>
        {/* filtros: período e "Mostrar" */}
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <div className="inline-flex rounded-xl bg-slate-100 p-1 text-sm">
            {(["mensal", "anual"] as const).map((p) => (
              <button key={p} onClick={() => setPeriodo(p)}
                className={`rounded-lg px-3 py-1.5 font-medium transition ${periodo === p ? "bg-white text-marca-700 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>
                {p === "mensal" ? "Mensal" : "Anual"}
              </button>
            ))}
          </div>
          {periodo === "mensal" ? (
            <div className="w-44"><input type="month" className="input" value={comp} onChange={(e) => e.target.value && setComp(e.target.value)} /></div>
          ) : (
            <div className="w-28"><select className="input" value={ano} onChange={(e) => setAno(Number(e.target.value))}>
              {Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - i).map((a) => <option key={a} value={a}>{a}</option>)}
            </select></div>
          )}
          <label className="flex items-center gap-2 text-sm text-slate-600">
            Mostrar
            <select className="input w-20!" value={porPagina} onChange={(e) => setPorPagina(Number(e.target.value))}>
              {[10, 25, 50, 100].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
            registros
          </label>
          {carregando && <Loader2 className="h-4 w-4 animate-spin text-marca-600" />}
          <span className="ml-auto text-sm text-slate-500">
            {escolhidas.length > 0 && <b className="text-marca-700">{escolhidas.length} selecionada(s) · </b>}
            {filtradas.length} {periodo === "anual" ? "linha(s)" : "empresa(s)"}
          </span>
        </div>

        {/* consulta por código, razão social e CNPJ (início da tabela) */}
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 bg-slate-50/50 px-5 py-3">
          <span className="text-sm font-semibold text-slate-700">Consultar</span>
          <div className="relative w-36">
            <Hash className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Código" value={fCodigo} onChange={(e) => setFCodigo(e.target.value)} />
          </div>
          <div className="relative w-72">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Razão social" value={fRazao} onChange={(e) => setFRazao(e.target.value)} />
          </div>
          <div className="w-52"><input className="input" placeholder="CNPJ" value={fCnpj} onChange={(e) => setFCnpj(e.target.value)} /></div>
          {(fCodigo || fRazao || fCnpj) && (
            <button className="flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-marca-700" onClick={() => { setFCodigo(""); setFRazao(""); setFCnpj(""); }}>
              <X className="h-3.5 w-3.5" />Limpar
            </button>
          )}
        </div>

        {linhas && linhas.length === 0 ? (
          <div className="p-5"><Vazio icone={<Radar />} titulo="Nada para mostrar" texto="Não há empresas ativas, ou o ano escolhido ainda não começou." /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead>
                <tr>
                  <th className="w-10">
                    <button onClick={alternarTodas} title={todasMarcadas ? "Desmarcar todas" : "Selecionar todas as empresas do filtro"} className="text-slate-500 hover:text-marca-700">
                      {todasMarcadas ? <CheckSquare className="h-4 w-4 text-marca-600" /> : <Square className="h-4 w-4" />}
                    </button>
                  </th>
                  <CabecalhoOrdenavel campo="codigo" ordem={ordem} onOrdem={setOrdem}>Código</CabecalhoOrdenavel>
                  <CabecalhoOrdenavel campo="razao" ordem={ordem} onOrdem={setOrdem}>Razão social</CabecalhoOrdenavel>
                  <th>CNPJ</th>
                  {periodo === "anual" && <th>Competência</th>}
                  {DOCS.map((d) => <th key={d.tipo} className="text-center!">{d.titulo}</th>)}
                  <th>Log</th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((l) => {
                  const marcada = selecionadas.has(chave(l));
                  return (
                    <tr key={chave(l)} className={marcada ? "bg-marca-50/60" : ""}>
                      <td>
                        <button onClick={() => alternar(l)} className="text-slate-400 hover:text-marca-700" title={marcada ? "Desmarcar" : "Selecionar"}>
                          {marcada ? <CheckSquare className="h-4 w-4 text-marca-600" /> : <Square className="h-4 w-4" />}
                        </button>
                      </td>
                      <td className="font-mono text-xs text-slate-500">{l.codigo || "—"}</td>
                      <td className="max-w-80"><p className="truncate font-medium" title={l.razao_social}>{l.razao_social}</p></td>
                      <td className="whitespace-nowrap font-mono text-xs">{fmtCnpj(l.cnpj)}</td>
                      {periodo === "anual" && <td className="whitespace-nowrap">{fmtComp(l.competencia)}</td>}
                      {DOCS.map((d) => {
                        const guardado = l.documentos[d.tipo];
                        const id = `${chave(l)}|${d.tipo}`;
                        const I = d.icone;
                        return (
                          <td key={d.tipo} className="text-center">
                            <button onClick={() => abrirDoc(l, d.tipo)} disabled={abrindo === id}
                              title={guardado ? `Abrir o PDF (obtido em ${fmtDataHora(guardado)})` : "Buscar o PDF no PGDAS-D"}
                              className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition ${guardado ? "bg-marca-50 text-marca-600 ring-1 ring-marca-100 hover:bg-marca-100" : "text-slate-300 hover:bg-slate-100 hover:text-slate-500"}`}>
                              {abrindo === id ? <Loader2 className="h-4 w-4 animate-spin" /> : <I className="h-4 w-4" />}
                            </button>
                          </td>
                        );
                      })}
                      <td className="whitespace-nowrap text-xs">
                        {l.transmitida_em ? <span className="text-slate-700" title={l.numero_declaracao ? `Declaração ${l.numero_declaracao}` : undefined}>{fmtDataHora(l.transmitida_em)}</span>
                          : l.transmitida_sistema ? <span className="text-slate-500" title="Transmitida pelo sistema antes da v0.10.0. Use Consultar na Receita para trazer a data.">Transmitida</span>
                          : <span className="text-slate-300" title={l.consultado_em ? `Consultado em ${fmtDataHora(l.consultado_em)}: sem declaração` : "Use Consultar na Receita para trazer a data"}>—</span>}
                        {l.das_pago && <> <Selo cor="verde">DAS pago</Selo></>}
                      </td>
                    </tr>
                  );
                })}
                {linhas && visiveis.length === 0 && (
                  <tr><td colSpan={9 + (periodo === "anual" ? 1 : 0)} className="py-10 text-center text-sm text-slate-400">Nenhuma empresa neste filtro</td></tr>
                )}
              </tbody>
            </table>
            <Paginacao pagina={pagina} total={filtradas.length} porPagina={porPagina} onPagina={setPagina} />
          </div>
        )}
      </Cartao>
    </>
  );
}

/** Botão Baixar: escolhe DAS, Recibo, Extrato (e Declaração), um ou todos. Inativo sem seleção. */
function BotaoBaixar({ escolhidas, aoTerminar }: { escolhidas: Linha[]; aoTerminar: () => void }) {
  const avisar = useAviso();
  const [aberto, setAberto] = useState(false);
  const [tipos, setTipos] = useState<Set<TipoDoc>>(new Set(["das", "recibo", "extrato"]));
  const [baixando, setBaixando] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setAberto(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  useEffect(() => { if (!escolhidas.length) setAberto(false); }, [escolhidas.length]);

  const todos = tipos.size === OPCOES_BAIXAR.length;
  const alternar = (t: TipoDoc) => setTipos((s) => { const n = new Set(s); if (n.has(t)) n.delete(t); else n.add(t); return n; });

  const baixar = async () => {
    setAberto(false);
    setBaixando(true);
    try {
      const r = await fetch("/api/radar-pgdas/baixar", {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ itens: escolhidas.map((l) => ({ empresa_id: l.empresa_id, competencia: l.competencia })), tipos: [...tipos] }),
      });
      if (!r.ok) throw await erroDe(r);
      const nome = nomeDoArquivo(r, "Radar PGDAS.zip");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await r.blob());
      a.download = nome;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
      const erros = Number(r.headers.get("X-Radar-Erros") ?? 0);
      if (erros) avisar("erro", `${erros} documento(s) não vieram do PGDAS-D. Veja o arquivo ERROS.txt dentro da pasta.`);
      else avisar("ok", nome.endsWith(".zip") ? `Documentos baixados na pasta ${nome.replace(/\.zip$/, "")}` : "Documento baixado");
      aoTerminar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setBaixando(false);
    }
  };

  return (
    <div ref={ref} className="relative">
      <Botao icone={<Download className="h-4 w-4" />} disabled={!escolhidas.length} carregando={baixando} onClick={() => setAberto((a) => !a)}
        title={escolhidas.length ? `${escolhidas.length} selecionada(s)` : "Selecione ao menos uma empresa"}>
        {baixando ? "Baixando…" : "Baixar"}<ChevronDown className={`h-4 w-4 transition ${aberto ? "rotate-180" : ""}`} />
      </Botao>
      {aberto && (
        <div className="surgir absolute right-0 top-full z-40 mt-2 w-72 overflow-hidden rounded-2xl border border-slate-200 bg-white p-1.5 shadow-2xl shadow-slate-900/10">
          <button onClick={() => setTipos(todos ? new Set() : new Set(OPCOES_BAIXAR.map((o) => o.tipo)))}
            className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm font-semibold text-slate-700 hover:bg-slate-50">
            {todos ? <CheckSquare className="h-4 w-4 text-marca-600" /> : <Square className="h-4 w-4 text-slate-400" />}Todos
          </button>
          <div className="my-1 border-t border-slate-100" />
          {OPCOES_BAIXAR.map((o) => (
            <button key={o.tipo} onClick={() => alternar(o.tipo)}
              className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm text-slate-700 hover:bg-slate-50">
              {tipos.has(o.tipo) ? <CheckSquare className="h-4 w-4 text-marca-600" /> : <Square className="h-4 w-4 text-slate-400" />}{o.rotulo}
            </button>
          ))}
          <div className="mt-1 border-t border-slate-100 p-1.5">
            <p className="mb-2 px-1 text-xs text-slate-500">
              {escolhidas.length} selecionada(s). {escolhidas.length > 1 || tipos.size > 1 ? "Os arquivos vêm juntos numa pasta (ZIP)." : "Vem o PDF."}
            </p>
            <Botao className="w-full" disabled={!tipos.size} onClick={baixar} icone={<Download className="h-4 w-4" />}>Baixar</Botao>
          </div>
        </div>
      )}
    </div>
  );
}
