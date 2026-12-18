import { useEffect, useMemo, useRef, useState } from "react";
import { CheckSquare, ChevronDown, CloudDownload, Download, FileCheck2, FileText, Hash, Loader2, Radar, Receipt, ScrollText, Search, Square, X } from "lucide-react";
import { ApiError, api, compararCodigo, fmtCnpj } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, CabecalhoOrdenavel, Cartao, Modal, Ordem, Paginacao, Selo, useAviso, Vazio } from "../components/ui";
import { Triangulo } from "../components/Triangulo";
import { SeletorEmpresas } from "../components/FiltroEmpresas";

type TipoDoc = "recibo" | "declaracao" | "extrato" | "das";
type Mes = {
  transmitida: boolean; transmitida_em: string | null; transmitida_sistema: boolean; numero_declaracao: string | null;
  numero_das: string | null; das_pago: boolean | null; das_pendente_em: string | null; consultado_em: string | null;
  documentos: Record<TipoDoc, string | null>;
  // v0.17.5: multa por atraso (MAED) e malha
  prazo: string; multa_atraso: boolean; entregue_em: string | null; malha: string | null; em_malha: boolean;
};
const fmtDia = (d: string) => d.split("-").reverse().join("/");
const textoMulta = (c: Mes) => `Multa por atraso (MAED): entregue em ${c.entregue_em ? fmtDia(c.entregue_em) : "—"}, prazo ${fmtDia(c.prazo)}`;
const textoMalha = (c: Mes) => `Declaração em malha: ${c.malha}`;
// null = ainda não era cliente (Competência início); {futuro: true} = mês que ainda não chegou
type Celula = Mes | { futuro: true } | null;
type LinhaEmpresa = { empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; meses: Record<string, Celula> };

const MESES = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"];
const NUM = MESES.map((_, i) => String(i + 1).padStart(2, "0"));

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
const fmtDataHora = (d: string) => new Date(d).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
const ehMes = (c: Celula): c is Mes => !!c && !("futuro" in c);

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
  const { todasEmpresas } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  // filtro de empresas da própria tela (Todas por padrão)
  const [filtroEmp, setFiltroEmp] = useState<number[] | null>(null);
  const [ano, setAno] = useState(Number(comp.slice(0, 4)));
  const [linhas, setLinhas] = useState<LinhaEmpresa[] | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [porPagina, setPorPagina] = useState(25);
  const [pagina, setPagina] = useState(1);
  const [ordem, setOrdem] = useState<Ordem<"codigo" | "razao">>({ campo: "codigo", crescente: true });
  const [fCodigo, setFCodigo] = useState("");
  const [fRazao, setFRazao] = useState("");
  const [fCnpj, setFCnpj] = useState("");
  const [selecionadas, setSelecionadas] = useState<Set<number>>(new Set());
  const [aberta, setAberta] = useState<{ linha: LinhaEmpresa; mes: string } | null>(null);
  const [consultando, setConsultando] = useState(false);

  const recarregar = () => {
    setCarregando(true);
    return api.get<{ empresas: LinhaEmpresa[] }>(`/api/radar-pgdas/grade?ano=${ano}`)
      .then((r) => {
        setLinhas(r.empresas);
        // a janela do mês aberta acompanha os dados novos
        setAberta((a) => a && { linha: r.empresas.find((l) => l.empresa_id === a.linha.empresa_id) ?? a.linha, mes: a.mes });
      })
      .catch((e) => avisar("erro", e.message)).finally(() => setCarregando(false));
  };
  useEffect(() => { recarregar(); setSelecionadas(new Set()); }, [ano]); // eslint-disable-line react-hooks/exhaustive-deps

  const filtradas = useMemo(() => {
    const cod = fCodigo.trim().toLowerCase();
    const raz = fRazao.trim().toLowerCase();
    const cnpj = fCnpj.replace(/\D/g, "");
    const lista = (linhas ?? [])
      .filter((l) => !filtroEmp || filtroEmp.includes(l.empresa_id))
      .filter((l) => !cod || (l.codigo ?? "").toLowerCase().includes(cod))
      .filter((l) => !raz || l.razao_social.toLowerCase().includes(raz))
      .filter((l) => !cnpj || l.cnpj.includes(cnpj));
    lista.sort(ordem.campo === "codigo" ? compararCodigo : (a, b) => a.razao_social.localeCompare(b.razao_social, "pt-BR"));
    if (!ordem.crescente) lista.reverse();
    return lista;
  }, [linhas, fCodigo, fRazao, fCnpj, ordem, filtroEmp]);

  const paginas = Math.max(1, Math.ceil(filtradas.length / porPagina));
  useEffect(() => { setPagina(1); }, [fCodigo, fRazao, fCnpj, ordem, porPagina, ano, filtroEmp]);
  useEffect(() => { if (pagina > paginas) setPagina(paginas); }, [pagina, paginas]);
  const visiveis = filtradas.slice((pagina - 1) * porPagina, pagina * porPagina);

  // seleção (vale para a lista filtrada inteira, não só a página)
  const escolhidas = filtradas.filter((l) => selecionadas.has(l.empresa_id));
  const todasMarcadas = filtradas.length > 0 && escolhidas.length === filtradas.length;
  const alternar = (l: LinhaEmpresa) => setSelecionadas((s) => { const n = new Set(s); if (n.has(l.empresa_id)) n.delete(l.empresa_id); else n.add(l.empresa_id); return n; });
  const alternarTodas = () => setSelecionadas(todasMarcadas ? new Set() : new Set(filtradas.map((l) => l.empresa_id)));

  const consultarReceita = async () => {
    setConsultando(true);
    try {
      const r = await api.post<{ consultadas: number; erros: { razao_social: string; erro: string }[] }>("/api/radar-pgdas/consultar",
        { empresas: escolhidas.map((l) => l.empresa_id), ano });
      await recarregar();
      if (r.erros.length) avisar("erro", `${r.erros.length} empresa(s) com erro. ${r.erros[0].razao_social}: ${r.erros[0].erro}`);
      else avisar("ok", `Log atualizado pela Receita: ${r.consultadas} consulta(s)`);
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  const totalVerdes = (l: LinhaEmpresa) => NUM.filter((m) => ehMes(l.meses[m]) && (l.meses[m] as Mes).transmitida).length;

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="Radar PGDAS"
        subtitulo="Uma empresa por linha com o ano todo: bolinha verde = declaração transmitida, cinza = sem documentos"
        acoes={<>
          <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} disabled={!escolhidas.length} carregando={consultando}
            onClick={consultarReceita} title={`Busca na Receita as declarações de ${ano} das empresas selecionadas (uma consulta por empresa)`}>
            Consultar na Receita
          </Botao>
          <BotaoBaixar escolhidas={escolhidas} ano={ano} aoTerminar={recarregar} />
        </>} />

      <Cartao semPadding>
        {/* filtros: ano e "Mostrar" */}
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <SeletorEmpresas valor={filtroEmp} onMudar={setFiltroEmp} empresas={todasEmpresas} compacto />
          <label className="flex items-center gap-2 text-sm text-slate-600">
            Ano
            <select className="input w-28!" value={ano} onChange={(e) => setAno(Number(e.target.value))}>
              {Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - i).map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            Mostrar
            <select className="input w-20!" value={porPagina} onChange={(e) => setPorPagina(Number(e.target.value))}>
              {[10, 25, 50, 100].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
            registros
          </label>
          {carregando && <Loader2 className="h-4 w-4 animate-spin text-marca-600" />}
          <span className="ml-auto flex items-center gap-4 text-xs text-slate-500">
            <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-emerald-500" />Transmitida</span>
            <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-slate-300" />Sem documentos</span>
            <span className="flex items-center gap-1.5"><Triangulo cor="vermelho" />Multa por atraso</span>
            <span className="flex items-center gap-1.5"><Triangulo cor="amarelo" />Declaração em malha</span>
            <span className="flex items-center gap-1.5"><span className="text-slate-300">—</span>Antes da Competência início</span>
            <span className="text-sm">
              {escolhidas.length > 0 && <b className="text-marca-700">{escolhidas.length} selecionada(s) · </b>}
              {filtradas.length} empresa(s)
            </span>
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
          <div className="p-5"><Vazio icone={<Radar />} titulo="Nada para mostrar" texto="Não há empresas ativas que já eram clientes neste ano." /></div>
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
                  {MESES.map((m) => <th key={m} className="w-12 px-1! text-center!">{m}</th>)}
                </tr>
              </thead>
              <tbody>
                {visiveis.map((l) => {
                  const marcada = selecionadas.has(l.empresa_id);
                  return (
                    <tr key={l.empresa_id} className={marcada ? "bg-marca-50/60" : ""}>
                      <td>
                        <button onClick={() => alternar(l)} className="text-slate-400 hover:text-marca-700" title={marcada ? "Desmarcar" : "Selecionar"}>
                          {marcada ? <CheckSquare className="h-4 w-4 text-marca-600" /> : <Square className="h-4 w-4" />}
                        </button>
                      </td>
                      <td className="font-mono text-xs text-slate-500">{l.codigo || "—"}</td>
                      <td className="max-w-72"><p className="truncate font-medium" title={`${l.razao_social} · ${totalVerdes(l)} mês(es) transmitido(s)`}>{l.razao_social}</p></td>
                      <td className="whitespace-nowrap font-mono text-xs">{fmtCnpj(l.cnpj)}</td>
                      {NUM.map((n, i) => {
                        const c = l.meses[n];
                        if (c === null || c === undefined) return <td key={n} className="px-1! text-center text-slate-300" title="Ainda não era cliente (Competência início)">—</td>;
                        if (!ehMes(c)) return <td key={n} className="px-1!" />;
                        const dica = c.transmitida
                          ? `${MESES[i]}/${ano}: transmitida${c.transmitida_em ? ` em ${fmtDataHora(c.transmitida_em)}` : ""}${c.das_pago ? " · DAS pago" : ""}. Clique para os documentos.`
                          : `${MESES[i]}/${ano}: sem documentos. Clique para buscar no PGDAS-D.`;
                        const alertas = [c.multa_atraso && textoMulta(c), c.em_malha && textoMalha(c)].filter(Boolean).join(" · ");
                        return (
                          <td key={n} className="px-1! text-center">
                            <button onClick={() => setAberta({ linha: l, mes: n })} title={alertas ? `${dica} ${alertas}.` : dica}
                              className="relative inline-flex h-7 w-7 items-center justify-center rounded-full transition hover:bg-slate-100">
                              <span className={`h-3.5 w-3.5 rounded-full ${c.transmitida ? "bg-emerald-500 ring-2 ring-emerald-100" : "bg-slate-300"} ${c.das_pendente_em ? "outline-2 outline-offset-2 outline-amber-400" : ""}`} />
                              {(c.multa_atraso || c.em_malha) && (
                                <span className="absolute -bottom-1.5 left-1/2 flex -translate-x-1/2 gap-0.5">
                                  {c.multa_atraso && <Triangulo cor="vermelho" />}
                                  {c.em_malha && <Triangulo cor="amarelo" />}
                                </span>
                              )}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
                {linhas && visiveis.length === 0 && (
                  <tr><td colSpan={16} className="py-10 text-center text-sm text-slate-400">Nenhuma empresa neste filtro</td></tr>
                )}
              </tbody>
            </table>
            <Paginacao pagina={pagina} total={filtradas.length} porPagina={porPagina} onPagina={setPagina} />
          </div>
        )}
      </Cartao>

      {aberta && <JanelaMes linha={aberta.linha} mes={aberta.mes} ano={ano} onFechar={() => setAberta(null)} aoMudar={recarregar} />}
    </>
  );
}

/** Documentos e Log de um mês (clique na bolinha). */
function JanelaMes({ linha, mes, ano, onFechar, aoMudar }: { linha: LinhaEmpresa; mes: string; ano: number; onFechar: () => void; aoMudar: () => void }) {
  const avisar = useAviso();
  const [abrindo, setAbrindo] = useState<TipoDoc | null>(null);
  const c = linha.meses[mes];
  if (!ehMes(c)) return null;
  const competencia = `${ano}-${mes}`;

  const abrirDoc = async (tipo: TipoDoc) => {
    if (abrindo) return; // um pedido por vez (o DAS nunca é pedido duas vezes)
    // a janela abre já no clique (senão o navegador bloqueia o pop-up)
    const janela = window.open("", "_blank");
    janela?.document.write("<p style='font-family:sans-serif;color:#555'>Buscando o documento no PGDAS-D…</p>");
    setAbrindo(tipo);
    try {
      const r = await fetch(`/api/radar-pgdas/${linha.empresa_id}/${competencia}/${tipo}`, { credentials: "include" });
      if (!r.ok) throw await erroDe(r);
      const url = URL.createObjectURL(await r.blob());
      if (janela) janela.location.href = url; else window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      if (!c.documentos[tipo]) aoMudar();
    } catch (e) {
      janela?.close();
      avisar("erro", (e as Error).message);
      aoMudar();
    } finally {
      setAbrindo(null);
    }
  };

  return (
    <Modal aberto titulo={`${MESES[Number(mes) - 1]}/${ano} · ${linha.codigo ? `${linha.codigo} - ` : ""}${linha.razao_social}`} onFechar={onFechar}>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        {c.transmitida ? <Selo cor="verde">Transmitida</Selo> : <Selo>Sem documentos</Selo>}
        {c.das_pago && <Selo cor="verde">DAS pago</Selo>}
        {c.das_pendente_em && <Selo cor="amarelo">DAS sem resposta da Receita em {fmtDataHora(c.das_pendente_em)}</Selo>}
      </div>
      {c.multa_atraso && <p className="mb-2 flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700"><Triangulo cor="vermelho" tamanho={12} />{textoMulta(c)}.</p>}
      {c.malha && <p className={`mb-2 flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${c.em_malha ? "bg-amber-50 text-amber-800" : "bg-slate-50 text-slate-600"}`}>
        {c.em_malha && <Triangulo cor="amarelo" tamanho={12} />}Malha: {c.malha}</p>}
      <dl className="mb-5 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        <dt className="text-slate-500">Transmissão</dt>
        <dd>{c.transmitida_em ? fmtDataHora(c.transmitida_em) : c.transmitida_sistema ? "Transmitida pelo sistema (sem data: use Consultar na Receita)" : "—"}</dd>
        <dt className="text-slate-500">Nº declaração</dt><dd className="font-mono text-xs">{c.numero_declaracao ?? "—"}</dd>
        <dt className="text-slate-500">Nº DAS</dt><dd className="font-mono text-xs">{c.numero_das ?? "—"}</dd>
        {c.consultado_em && <><dt className="text-slate-500">Consultado</dt><dd>{fmtDataHora(c.consultado_em)}</dd></>}
      </dl>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {DOCS.map((d) => {
          const guardado = c.documentos[d.tipo];
          const I = d.icone;
          return (
            <button key={d.tipo} onClick={() => abrirDoc(d.tipo)} disabled={!!abrindo}
              title={guardado ? `Abrir o PDF (obtido em ${fmtDataHora(guardado)})` : d.tipo === "das" ? "Gera o DAS no PGDAS-D (uma vez; depois fica guardado)" : "Buscar o PDF no PGDAS-D"}
              className={`flex flex-col items-center gap-1.5 rounded-xl border px-2 py-3 text-xs font-medium transition disabled:opacity-60 ${guardado ? "border-marca-100 bg-marca-50 text-marca-700 hover:bg-marca-100" : "border-slate-200 text-slate-500 hover:bg-slate-50"}`}>
              {abrindo === d.tipo ? <Loader2 className="h-5 w-5 animate-spin" /> : <I className="h-5 w-5" />}
              {d.titulo}
              <span className="text-[10px] font-normal text-slate-400">{guardado ? "guardado" : "buscar"}</span>
            </button>
          );
        })}
      </div>
    </Modal>
  );
}

/** Botão Baixar: escolhe DAS, Recibo, Extrato (e Declaração) e os meses. Inativo sem seleção. */
function BotaoBaixar({ escolhidas, ano, aoTerminar }: { escolhidas: LinhaEmpresa[]; ano: number; aoTerminar: () => void }) {
  const avisar = useAviso();
  const [aberto, setAberto] = useState(false);
  const [tipos, setTipos] = useState<Set<TipoDoc>>(new Set(["das", "recibo", "extrato"]));
  // "todos" = todos os meses com bolinha verde; ou um mês ("01".."12")
  const [mes, setMes] = useState<string>("todos");
  const [baixando, setBaixando] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setAberto(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  useEffect(() => { if (!escolhidas.length) setAberto(false); }, [escolhidas.length]);

  const itens = escolhidas.flatMap((l) => NUM.filter((n) => mes === "todos" ? ehMes(l.meses[n]) && (l.meses[n] as Mes).transmitida : n === mes && ehMes(l.meses[n]))
    .map((n) => ({ empresa_id: l.empresa_id, competencia: `${ano}-${n}` })));
  const todos = tipos.size === OPCOES_BAIXAR.length;
  const alternar = (t: TipoDoc) => setTipos((s) => { const n = new Set(s); if (n.has(t)) n.delete(t); else n.add(t); return n; });

  const baixar = async () => {
    setAberto(false);
    setBaixando(true);
    try {
      const r = await fetch("/api/radar-pgdas/baixar", {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ itens, tipos: [...tipos] }),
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
        <div className="surgir absolute right-0 top-full z-40 mt-2 w-96 overflow-hidden rounded-2xl border border-slate-200 bg-white p-1.5 shadow-2xl shadow-slate-900/10">
          <label className="flex items-center justify-between gap-2 px-3 py-2 text-sm text-slate-700">
            <span className="font-semibold">Competência</span>
            <select className="input w-60!" value={mes} onChange={(e) => setMes(e.target.value)}>
              <option value="todos">Todos os meses transmitidos</option>
              {NUM.map((n, i) => <option key={n} value={n}>{MESES[i]}/{ano}</option>)}
            </select>
          </label>
          <div className="my-1 border-t border-slate-100" />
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
              {escolhidas.length} empresa(s), {itens.length} competência(s). {itens.length > 1 || tipos.size > 1 ? "Os arquivos vêm juntos numa pasta (ZIP)." : "Vem o PDF."}
              {tipos.has("das") && " O DAS que não estiver guardado é gerado na Receita (DAS já pago é pulado)."}
            </p>
            <Botao className="w-full" disabled={!tipos.size || !itens.length} onClick={baixar} icone={<Download className="h-4 w-4" />}>Baixar</Botao>
          </div>
        </div>
      )}
    </div>
  );
}
