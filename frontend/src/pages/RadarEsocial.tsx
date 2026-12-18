import { useEffect, useMemo, useRef, useState } from "react";
import { CheckSquare, ChevronDown, Hash, Loader2, Lock, Radar, RefreshCw, Search, Square, X } from "lucide-react";
import { api, compararCodigo, fmtCnpj, fmtComp } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Triangulo } from "../components/Triangulo";
import { Botao, Cabecalho, CabecalhoOrdenavel, Cartao, Modal, Ordem, Paginacao, Selo, useAviso, Vazio } from "../components/ui";
import FolhaEsocial from "../components/FolhaEsocial";
import { SeletorEmpresas } from "../components/FiltroEmpresas";

type Ocorrencia = { codigo: string; descricao: string; tipo: string; localizacao: string };
type Evento = {
  tipo: string; referencia: string; descricao: string; situacao: string; recibo: string | null; erro: string | null;
  cd_resposta?: string | null; ocorrencias: Ocorrencia[]; enviado_em: string | null; pendencias?: string[]; trans_dctfweb?: boolean;
};
type Status = "sem" | "aceito" | "enviado" | "rejeitado" | "nao_enviado" | "aberto" | "atrasado" | "transmitida" | "em_andamento";
type Celula = { status: Status; texto: string; eventos: Evento[]; multa_atraso?: boolean; prazo?: string; transmitida_em?: string };
type Coluna = "S-1200" | "S-1210" | "S-1299" | "DCTFWEB";
type Linha = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; colunas: Record<Coluna, Celula>;
  pode_fechar: boolean; motivo: string | null; dctfweb_obrigatoria: boolean; sem_movimento: boolean;
};
type Resp = { competencia: string; prazo: string; config: { ambiente_nome: string; certificado: string | null }; empresas: Linha[] };
type Resultado = { enviados: number; erros: number; resultados: { empresa_id: number; razao_social: string; ok: boolean; mensagem: string }[] };

const COLUNAS: { id: Coluna; titulo: string; sub: string }[] = [
  { id: "S-1200", titulo: "S-1200", sub: "Remuneração" },
  { id: "S-1210", titulo: "S-1210", sub: "Pagamento" },
  { id: "S-1299", titulo: "S-1299", sub: "Fechamento" },
  { id: "DCTFWEB", titulo: "DCTF-WEB", sub: "Transmissão" },
];
// cor da bolinha de cada situação
const COR: Record<Status, string> = {
  aceito: "bg-emerald-500 ring-2 ring-emerald-100", transmitida: "bg-emerald-500 ring-2 ring-emerald-100",
  enviado: "bg-sky-500 ring-2 ring-sky-100", rejeitado: "bg-rose-500 ring-2 ring-rose-100",
  em_andamento: "bg-amber-400 ring-2 ring-amber-100", atrasado: "bg-amber-400 ring-2 ring-amber-100",
  nao_enviado: "bg-slate-300", aberto: "bg-slate-300", sem: "",
};
const ROTULO: Record<Status, [string, "slate" | "verde" | "amarelo" | "vermelho" | "azul"]> = {
  aceito: ["Aceito", "verde"], transmitida: ["Transmitida", "verde"], enviado: ["Enviado", "azul"], rejeitado: ["Rejeitado", "vermelho"],
  em_andamento: ["Em andamento", "amarelo"], atrasado: ["Prazo vencido", "amarelo"], nao_enviado: ["Não enviado", "slate"],
  aberto: ["Aberto", "slate"], sem: ["Sem evento", "slate"],
};
const fmtDH = (d?: string | null) => (d ? new Date(d.endsWith("Z") || d.includes("+") ? d : d + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");
// o e-Social só aceita transDCTFWeb no S-1299 a partir da competência 10/2021
const aceitaDctfweb = (comp: string) => comp >= "2021-10";
const MSG_SEM_DCTFWEB = "Antes de 10/2021 o e-Social não aceita pedir a transmissão da DCTFWeb no fechamento: o S-1299 vai sem ela.";
const fmtDia = (d: string) => new Date(d + "T12:00:00").toLocaleDateString("pt-BR");

export default function RadarEsocial() {
  const { todasEmpresas } = useApp();
  // filtro de empresas da própria tela (Todas por padrão), vale nas duas abas
  const [filtroEmp, setFiltroEmp] = useState<number[] | null>(null);
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [aba, setAba] = useState<"radar" | "folha">("radar");
  const [dados, setDados] = useState<Resp | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [porPagina, setPorPagina] = useState(25);
  const [pagina, setPagina] = useState(1);
  const [ordem, setOrdem] = useState<Ordem<"codigo" | "razao">>({ campo: "codigo", crescente: true });
  const [fCodigo, setFCodigo] = useState("");
  const [fRazao, setFRazao] = useState("");
  const [fCnpj, setFCnpj] = useState("");
  const [selecionadas, setSelecionadas] = useState<Set<number>>(new Set());
  const [aberta, setAberta] = useState<{ empresa_id: number; coluna: Coluna } | null>(null);
  const [consultando, setConsultando] = useState(false);
  const [resultado, setResultado] = useState<Resultado | null>(null);

  const recarregar = () => {
    setCarregando(true);
    return api.get<Resp>(`/api/trabalhista/radar?competencia=${comp}`)
      .then(setDados).catch((e) => avisar("erro", e.message)).finally(() => setCarregando(false));
  };
  useEffect(() => { if (aba === "radar") { recarregar(); setSelecionadas(new Set()); } }, [comp, aba]); // eslint-disable-line react-hooks/exhaustive-deps

  const filtradas = useMemo(() => {
    const cod = fCodigo.trim().toLowerCase();
    const raz = fRazao.trim().toLowerCase();
    const cnpj = fCnpj.replace(/\D/g, "");
    const lista = (dados?.empresas ?? [])
      .filter((l) => !filtroEmp || filtroEmp.includes(l.empresa_id))
      .filter((l) => !cod || (l.codigo ?? "").toLowerCase().includes(cod))
      .filter((l) => !raz || l.razao_social.toLowerCase().includes(raz))
      .filter((l) => !cnpj || l.cnpj.includes(cnpj));
    lista.sort(ordem.campo === "codigo" ? compararCodigo : (a, b) => a.razao_social.localeCompare(b.razao_social, "pt-BR"));
    if (!ordem.crescente) lista.reverse();
    return lista;
  }, [dados, fCodigo, fRazao, fCnpj, ordem, filtroEmp]);

  const paginas = Math.max(1, Math.ceil(filtradas.length / porPagina));
  useEffect(() => { setPagina(1); }, [fCodigo, fRazao, fCnpj, ordem, porPagina, comp, filtroEmp]);
  useEffect(() => { if (pagina > paginas) setPagina(paginas); }, [pagina, paginas]);
  const visiveis = filtradas.slice((pagina - 1) * porPagina, pagina * porPagina);

  const escolhidas = filtradas.filter((l) => selecionadas.has(l.empresa_id));
  const todasMarcadas = filtradas.length > 0 && escolhidas.length === filtradas.length;
  const alternar = (l: Linha) => setSelecionadas((s) => { const n = new Set(s); if (n.has(l.empresa_id)) n.delete(l.empresa_id); else n.add(l.empresa_id); return n; });
  const alternarTodas = () => setSelecionadas(todasMarcadas ? new Set() : new Set(filtradas.map((l) => l.empresa_id)));

  const consultar = async () => {
    setConsultando(true);
    try {
      const r = await api.post<{ lotes: number; processado: number; aguardando: number; erro: number; mensagens: string[] }>(
        "/api/trabalhista/fases/consultar", { empresas: escolhidas.length ? escolhidas.map((l) => l.empresa_id) : null });
      if (!r.lotes) avisar("ok", "Nenhum lote aguardando retorno do e-Social");
      else if (r.mensagens.length) avisar("erro", r.mensagens.join(" · "));
      else avisar("ok", `${r.processado} lote(s) processado(s)${r.aguardando ? `, ${r.aguardando} ainda em processamento no e-Social` : ""}`);
      await recarregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  const fechar = async (ids: number[], dctfweb: boolean) => {
    const r = await api.post<Resultado>("/api/trabalhista/fechamento", { competencia: comp, empresas: ids, transmitir_dctfweb: dctfweb });
    setResultado(r);
    await recarregar();
    return r;
  };

  const linhaAberta = aberta && dados?.empresas.find((l) => l.empresa_id === aberta.empresa_id);
  const fechaveis = escolhidas.filter((l) => l.pode_fechar);

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Radar e-Social"
        subtitulo={<>Acompanhamento mensal do envio: remuneração, pagamento, fechamento e DCTFWeb de <b className="capitalize">{fmtComp(comp)}</b>{dados && <> · prazo do fechamento <b>{fmtDia(dados.prazo)}</b></>}</>}
        acoes={aba === "radar" && <>
          <Botao variante="secundario" icone={<RefreshCw className="h-4 w-4" />} carregando={consultando} onClick={consultar}
            title={escolhidas.length ? "Consulta o retorno dos lotes enviados das empresas selecionadas" : "Consulta o retorno de todos os lotes aguardando processamento"}>
            Consultar retornos
          </Botao>
          {!escolhidas.length && <span className="self-center text-xs text-slate-400">Marque as empresas para fechar</span>}
          <BotaoFechar escolhidas={escolhidas} fechaveis={fechaveis} comp={comp} aoFechar={fechar} />
        </>} />

      <div className="mb-4 flex gap-1 border-b border-slate-200">
        {([["radar", "Radar do envio"], ["folha", "Folha (Fator R)"]] as const).map(([id, rot]) => (
          <button key={id} onClick={() => setAba(id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${aba === id ? "border-marca-500 text-marca-700" : "border-transparent text-slate-500 hover:text-slate-700"}`}>{rot}</button>
        ))}
      </div>

      {aba === "folha" ? <FolhaEsocial filtro={filtroEmp} seletor={<SeletorEmpresas valor={filtroEmp} onMudar={setFiltroEmp} empresas={todasEmpresas} compacto />} /> : (
        <Cartao semPadding>
          <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
            <SeletorEmpresas valor={filtroEmp} onMudar={setFiltroEmp} empresas={todasEmpresas} compacto />
            <span className="text-sm text-slate-600">Competência <b className="capitalize text-slate-800">{fmtComp(comp)}</b> <span className="text-xs text-slate-400">(troque no alto da tela)</span></span>
            <label className="flex items-center gap-2 text-sm text-slate-600">
              Mostrar
              <select className="input w-20!" value={porPagina} onChange={(e) => setPorPagina(Number(e.target.value))}>
                {[10, 25, 50, 100].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
              registros
            </label>
            {carregando && <Loader2 className="h-4 w-4 animate-spin text-marca-600" />}
            <span className="ml-auto flex flex-wrap items-center gap-4 text-xs text-slate-500">
              <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-emerald-500" />Aceito / transmitida</span>
              <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-sky-500" />Enviado</span>
              <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-rose-500" />Rejeitado</span>
              <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-amber-400" />Em andamento / prazo vencido</span>
              <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-slate-300" />Não enviado</span>
              <span className="flex items-center gap-1.5"><Triangulo cor="vermelho" />DCTFWeb com multa por atraso</span>
              <span className="flex items-center gap-1.5"><span className="text-slate-300">—</span>Sem evento</span>
              <span className="text-sm">
                {escolhidas.length > 0 && <b className="text-marca-700">{escolhidas.length} selecionada(s) · </b>}
                {filtradas.length} empresa(s)
              </span>
            </span>
          </div>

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

          {dados && dados.empresas.length === 0 ? (
            <div className="p-5"><Vazio icone={<Radar />} titulo="Nada para mostrar" texto="Não há empresas ativas que já eram clientes nesta competência." /></div>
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
                    {COLUNAS.map((c) => (
                      <th key={c.id} className="w-28 px-1! text-center!">
                        <span className="block">{c.titulo}</span>
                        <span className="block text-[10px] font-normal normal-case tracking-normal text-slate-400">{c.sub}</span>
                      </th>
                    ))}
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
                        <td className="max-w-72"><p className="truncate font-medium" title={l.razao_social}>{l.razao_social}</p></td>
                        <td className="whitespace-nowrap font-mono text-xs">{fmtCnpj(l.cnpj)}</td>
                        {COLUNAS.map((c) => {
                          const cel = l.colunas[c.id];
                          if (cel.status === "sem" && c.id !== "DCTFWEB")
                            return <td key={c.id} className="px-1! text-center text-slate-300" title={`${c.titulo}: ${cel.texto}`}>—</td>;
                          return (
                            <td key={c.id} className="px-1! text-center">
                              <button onClick={() => setAberta({ empresa_id: l.empresa_id, coluna: c.id })} title={`${c.titulo} ${c.sub}: ${cel.texto}. Clique para o detalhe.`}
                                className="relative inline-flex h-7 w-7 items-center justify-center rounded-full transition hover:bg-slate-100">
                                <span className={`h-3.5 w-3.5 rounded-full ${COR[cel.status] || "bg-slate-200"}`} />
                                {cel.multa_atraso && <span className="absolute -bottom-1.5 left-1/2 -translate-x-1/2"><Triangulo cor="vermelho" titulo="Multa por atraso (MAED)" /></span>}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                  {dados && visiveis.length === 0 && (
                    <tr><td colSpan={8} className="py-10 text-center text-sm text-slate-400">Nenhuma empresa neste filtro</td></tr>
                  )}
                </tbody>
              </table>
              <Paginacao pagina={pagina} total={filtradas.length} porPagina={porPagina} onPagina={setPagina} />
            </div>
          )}
        </Cartao>
      )}

      {aba === "radar" && <p className="mt-3 px-1 text-xs text-slate-400">
        S-1200 e S-1210 são enviados em Eventos e-Social › Acompanhamento do envio (Fase 3). O fechamento (S-1299) só é liberado depois que o e-Social aceitar todos eles;
        sem pró-labore no mês, fecha sem movimento. Marcando "Transmitir a DCTFWeb", o fechamento vai com transDCTFWeb = S e a Receita transmite a DCTFWeb assim que o e-Social aceitar.
      </p>}

      {linhaAberta && aberta && <JanelaCelula linha={linhaAberta} coluna={aberta.coluna} comp={comp} onFechar={() => setAberta(null)} aoFechar={fechar} />}

      <Modal aberto={!!resultado} titulo={`Fechamento: ${resultado?.enviados ?? 0} enviado(s), ${resultado?.erros ?? 0} com erro`} onFechar={() => setResultado(null)} largura="max-w-2xl">
        <ul className="max-h-96 space-y-2 overflow-y-auto text-sm">
          {resultado?.resultados.map((r) => (
            <li key={r.empresa_id} className="flex gap-2">
              <Selo cor={r.ok ? "verde" : "vermelho"}>{r.ok ? "Enviado" : "Não enviado"}</Selo>
              <span><b>{r.razao_social}</b>: {r.mensagem}</span>
            </li>
          ))}
        </ul>
      </Modal>
    </>
  );
}

/** Botão Fechar e-Social: envia o S-1299 das empresas selecionadas, com a opção de já transmitir a DCTFWeb. */
function BotaoFechar({ escolhidas, fechaveis, comp, aoFechar }: { escolhidas: Linha[]; fechaveis: Linha[]; comp: string; aoFechar: (ids: number[], dctf: boolean) => Promise<Resultado> }) {
  const avisar = useAviso();
  const [aberto, setAberto] = useState(false);
  const [dctf, setDctf] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setAberto(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  useEffect(() => { if (!escolhidas.length) setAberto(false); }, [escolhidas.length]);
  const bloqueadas = escolhidas.filter((l) => !l.pode_fechar);
  const mei = fechaveis.filter((l) => l.dctfweb_obrigatoria).length;

  const enviar = async () => {
    setAberto(false);
    setEnviando(true);
    try {
      await aoFechar(fechaveis.map((l) => l.empresa_id), dctf && aceitaDctfweb(comp));
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div ref={ref} className="relative">
      <Botao icone={<Lock className="h-4 w-4" />} disabled={!escolhidas.length} carregando={enviando} onClick={() => setAberto((a) => !a)}
        title={escolhidas.length ? `${escolhidas.length} selecionada(s)` : "Selecione ao menos uma empresa"}>
        Fechar e-Social<ChevronDown className={`h-4 w-4 transition ${aberto ? "rotate-180" : ""}`} />
      </Botao>
      {aberto && (
        <div className="surgir absolute right-0 top-full z-40 mt-2 w-[26rem] overflow-hidden rounded-2xl border border-slate-200 bg-white p-1.5 shadow-2xl shadow-slate-900/10">
          <p className="px-3 pt-2 text-sm font-semibold text-slate-700">Fechamento S-1299 de <span className="capitalize">{fmtComp(comp)}</span></p>
          {!aceitaDctfweb(comp) ? <p className="mx-3 my-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-700">{MSG_SEM_DCTFWEB}</p> : (
          <button onClick={() => setDctf((d) => !d)} className="mt-1 flex w-full items-start gap-3 rounded-xl px-3 py-2 text-left text-sm text-slate-700 hover:bg-slate-50">
            {dctf ? <CheckSquare className="mt-0.5 h-4 w-4 shrink-0 text-marca-600" /> : <Square className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />}
            <span>
              <b>Transmitir a DCTFWeb</b>
              <span className="block text-xs text-slate-500">Vai transDCTFWeb = S no fechamento: a Receita transmite a DCTFWeb assim que o e-Social aceitar. Desmarcado, a DCTFWeb fica em andamento para transmitir depois.</span>
              {mei > 0 && !dctf && <span className="mt-1 block text-xs text-amber-600">{mei} empresa(s) MEI vão com a transmissão mesmo assim (obrigatório no MEI).</span>}
            </span>
          </button>)}
          <div className="mt-1 border-t border-slate-100 p-1.5">
            <p className="mb-2 px-1 text-xs text-slate-500">
              {fechaveis.length} de {escolhidas.length} empresa(s) prontas para fechar.
              {bloqueadas.length > 0 && <> Ficam de fora: {bloqueadas.slice(0, 3).map((l) => `${l.razao_social} (${l.motivo})`).join("; ")}{bloqueadas.length > 3 ? ` e mais ${bloqueadas.length - 3}` : ""}.</>}
            </p>
            <Botao className="w-full" disabled={!fechaveis.length} onClick={enviar} icone={<Lock className="h-4 w-4" />}>
              Fechar {fechaveis.length} empresa(s){dctf && aceitaDctfweb(comp) ? " e transmitir a DCTFWeb" : ""}
            </Botao>
          </div>
        </div>
      )}
    </div>
  );
}

/** Detalhe de uma bolinha: eventos, recibo, erros e (no S-1299/DCTFWeb) o fechamento só desta empresa. */
function JanelaCelula({ linha, coluna, comp, onFechar, aoFechar }: { linha: Linha; coluna: Coluna; comp: string; onFechar: () => void; aoFechar: (ids: number[], dctf: boolean) => Promise<Resultado> }) {
  const avisar = useAviso();
  const [dctf, setDctf] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const cel = linha.colunas[coluna];
  const info = COLUNAS.find((c) => c.id === coluna)!;
  const [rot, cor] = ROTULO[cel.status];

  const fechar = async () => {
    setEnviando(true);
    try {
      const r = await aoFechar([linha.empresa_id], dctf && aceitaDctfweb(comp));
      if (r.resultados[0]?.ok) onFechar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal aberto largura="max-w-2xl" titulo={`${info.titulo} ${info.sub} · ${linha.codigo ? `${linha.codigo} - ` : ""}${linha.razao_social}`} onFechar={onFechar}>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <Selo cor={cor}>{rot}</Selo>
        <span className="text-slate-600">{cel.texto}</span>
      </div>
      {cel.eventos.length > 0 && (
        <ul className="mb-4 space-y-2">
          {cel.eventos.map((x) => (
            <li key={`${x.tipo}-${x.referencia}`} className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <b>{x.descricao}</b>
                <Selo cor={x.situacao === "aceito" ? "verde" : x.situacao === "enviado" ? "azul" : x.situacao === "rejeitado" ? "vermelho" : x.situacao === "pendente" ? "amarelo" : "slate"}>
                  {{ aceito: "Aceito", enviado: "Enviado", rejeitado: "Rejeitado", pendente: "Cadastro incompleto", pronto: "Pronto para enviar" }[x.situacao] ?? x.situacao}
                </Selo>
                {x.trans_dctfweb && <Selo cor="azul">com transDCTFWeb</Selo>}
              </div>
              <p className="mt-1 text-xs text-slate-500">
                {x.recibo && <>Recibo <span className="font-mono">{x.recibo}</span> · </>}
                {x.enviado_em && <>Enviado em {fmtDH(x.enviado_em)}</>}
              </p>
              {x.erro && <p className="mt-1 text-xs text-rose-600">{x.cd_resposta ? `${x.cd_resposta} - ` : ""}{x.erro}</p>}
              {x.ocorrencias.map((o, i) => (
                <p key={i} className="mt-1 text-xs text-rose-600"><b>{o.tipo} {o.codigo}</b>: {o.descricao}{o.localizacao ? <span className="text-slate-400"> ({o.localizacao})</span> : null}</p>
              ))}
              {x.pendencias?.map((p) => <p key={p} className="mt-1 text-xs text-amber-600">{p}</p>)}
            </li>
          ))}
        </ul>
      )}
      {(coluna === "S-1299" || coluna === "DCTFWEB") && (
        <div className="rounded-xl bg-slate-50 p-3 text-sm">
          {linha.pode_fechar
            ? <p className="mb-2 text-slate-600">{linha.sem_movimento ? "Sem remuneração nem pagamento no mês: o fechamento vai sem movimento." : "Remuneração e pagamento aceitos: pode fechar."}</p>
            : <p className="mb-2 text-rose-700"><b>Ainda não dá para fechar:</b> {linha.motivo}</p>}
          {aceitaDctfweb(comp) ? (
            <button disabled={!linha.pode_fechar} onClick={() => setDctf((d) => !d)} className="mb-3 flex items-center gap-2 text-left text-slate-700 disabled:opacity-50">
              {dctf || linha.dctfweb_obrigatoria ? <CheckSquare className="h-4 w-4 text-marca-600" /> : <Square className="h-4 w-4 text-slate-400" />}
              Transmitir a DCTFWeb junto{linha.dctfweb_obrigatoria && <span className="text-xs text-slate-500">(obrigatório no MEI)</span>}
            </button>
          ) : <p className="mb-3 text-xs text-amber-700">{MSG_SEM_DCTFWEB}</p>}
          <Botao icone={<Lock className="h-4 w-4" />} carregando={enviando} disabled={!linha.pode_fechar} onClick={fechar}>Fechar {fmtComp(comp)}</Botao>
        </div>
      )}
    </Modal>
  );
}
