import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft, Building2, CircleAlert, CircleCheck, CircleX, CloudDownload, FileCheck2, FileSpreadsheet, Hash, Loader2, Plus,
  RefreshCw, Save, ScrollText, Search, Send, Trash2, Users, X,
} from "lucide-react";
import { ApiError, api, compararCodigo, fmtCnpj } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Resumo = {
  situacao: "rascunho" | "transmitida" | null; id_defis: string | null; tipo: string | null; tipo_nome?: string | null;
  transmitida_em: string | null; recibo: boolean; declaracao: boolean; erro_msg: string | null; pendente_em: string | null;
};
type Linha = Resumo & { empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string };
type Pendencia = { nivel: "erro" | "atencao"; campo: string; msg: string };
type Aberta = Resumo & { empresa: { id: number; codigo?: string | null; razao_social: string; cnpj: string }; dados: any; salvo: boolean; pendencias: Pendencia[] };
type Dominio = { codigo: number; descricao: string };
type Dominios = Record<"tipos_evento" | "inatividade" | "tipos_beneficiario" | "formas_doacao" | "tipos_operacao" | "administracoes", Dominio[]> & { ufs: string[] };
type DeclReceita = { ano: number; id_defis: string; tipo: string; tipo_nome: string | null; transmitida_em: string | null };

const fmtDataHora = (d: string) => new Date(d).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
const ANOS = Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - i);
const anoPadrao = new Date().getFullYear() - 1; // a DEFIS entregue neste ano é do ano-calendário anterior

async function abrirPdf(url: string) {
  const janela = window.open("", "_blank");
  janela?.document.write("<p style='font-family:sans-serif;color:#555'>Buscando o documento na Receita…</p>");
  try {
    const r = await fetch(url, { credentials: "include" });
    if (!r.ok) {
      const js = await r.json().catch(() => null);
      throw new ApiError(js?.detail ?? r.statusText, r.status);
    }
    const u = URL.createObjectURL(await r.blob());
    if (janela) janela.location.href = u; else window.open(u, "_blank");
    setTimeout(() => URL.revokeObjectURL(u), 60_000);
  } catch (e) {
    janela?.close();
    throw e;
  }
}

function SeloSituacao({ r }: { r: Resumo }) {
  if (r.pendente_em) return <Selo cor="amarelo">Sem resposta: conferir</Selo>;
  if (r.situacao === "transmitida") return <Selo cor="verde">{r.tipo_nome ?? "Transmitida"}</Selo>;
  if (r.situacao === "rascunho") return <Selo cor="azul">Rascunho</Selo>;
  return <Selo>Não iniciada</Selo>;
}

export default function Defis() {
  const { empresa, todas, naSelecao } = useApp();
  const avisar = useAviso();
  const [ano, setAno] = useState(anoPadrao);
  const [linhas, setLinhas] = useState<Linha[] | null>(null);
  const [editando, setEditando] = useState<number | null>(null);
  const [fCodigo, setFCodigo] = useState("");
  const [fRazao, setFRazao] = useState("");
  const [fCnpj, setFCnpj] = useState("");

  // v0.17.8: situação dos últimos 6 anos, para pintar os botões (verde = entregue)
  const [porAno, setPorAno] = useState<Record<number, Linha[]>>({});
  const carregarAnos = () => Promise.all(ANOS.map((a) => api.get<{ linhas: Linha[] }>(`/api/defis?ano=${a}`).then((r) => [a, r.linhas] as const).catch(() => [a, null] as const)))
    .then((rs) => setPorAno(Object.fromEntries(rs.filter(([, l]) => l).map(([a, l]) => [a, l!]))));
  const carregar = () => api.get<{ linhas: Linha[] }>(`/api/defis?ano=${ano}`).then((r) => {
    setLinhas(r.linhas);
    setPorAno((p) => ({ ...p, [ano]: r.linhas }));
  }).catch((e) => avisar("erro", e.message));
  useEffect(() => { setLinhas(null); carregar(); }, [ano]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { carregarAnos(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const filtradas = useMemo(() => {
    const cod = fCodigo.trim().toLowerCase(), raz = fRazao.trim().toLowerCase(), cnpj = fCnpj.replace(/\D/g, "");
    return (linhas ?? [])
      .filter((l) => naSelecao(l.empresa_id))
      .filter((l) => !cod || (l.codigo ?? "").toLowerCase().includes(cod))
      .filter((l) => !raz || l.razao_social.toLowerCase().includes(raz))
      .filter((l) => !cnpj || l.cnpj.includes(cnpj))
      .sort(compararCodigo);
  }, [linhas, fCodigo, fRazao, fCnpj, todas, empresa, naSelecao]);

  if (editando) return <Editor eid={editando} ano={ano} onVoltar={() => { setEditando(null); carregar(); carregarAnos(); }} />;

  const n = { transmitida: 0, rascunho: 0, nao: 0 };
  filtradas.forEach((l) => { if (l.situacao === "transmitida") n.transmitida++; else if (l.situacao === "rascunho") n.rascunho++; else n.nao++; });

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="DEFIS"
        subtitulo="Declaração de Informações Socioeconômicas e Fiscais do Simples Nacional, transmitida pelo Integra Contador" />
      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <span className="text-sm text-slate-600">Ano-calendário</span>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Ano-calendário">
            {ANOS.map((a) => {
              const doAno = (porAno[a] ?? []).filter((l) => naSelecao(l.empresa_id));
              const entregues = doAno.filter((l) => l.situacao === "transmitida").length;
              const entregue = doAno.length > 0 && entregues === doAno.length;
              const sel = a === ano;
              const cor = entregue
                ? (sel ? "border-emerald-600 bg-emerald-600 text-white" : "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100")
                : (sel ? "border-slate-600 bg-slate-600 text-white" : "border-slate-200 bg-slate-100 text-slate-600 hover:bg-slate-200");
              return (
                <button key={a} role="radio" aria-checked={sel} onClick={() => setAno(a)}
                  title={porAno[a] ? (doAno.length ? `${entregues} de ${doAno.length} empresa(s) com a DEFIS entregue` : "Nenhuma empresa neste ano") : "Carregando"}
                  className={`flex min-w-[4.5rem] flex-col items-center rounded-xl border px-3 py-1 leading-tight transition ${cor} ${sel ? "shadow-md ring-2 ring-offset-1 " + (entregue ? "ring-emerald-300" : "ring-slate-300") : ""}`}>
                  <span className="text-sm font-semibold">{a}</span>
                  <span className={`text-[10px] ${sel ? "text-white/85" : "opacity-70"}`}>{porAno[a] ? (doAno.length ? `${entregues}/${doAno.length}` : "—") : "…"}</span>
                </button>
              );
            })}
          </div>
          <span className="text-xs text-slate-400">A DEFIS {ano + 1} declara o ano de {ano} (prazo: 31 de março de {ano + 1}).</span>
          <span className="ml-auto flex gap-2 text-sm">
            <Selo cor="verde">{n.transmitida} transmitida(s)</Selo><Selo cor="azul">{n.rascunho} rascunho(s)</Selo><Selo>{n.nao} não iniciada(s)</Selo>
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
        {!linhas ? <div className="p-8 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin text-marca-600" /></div>
          : linhas.length === 0 ? <div className="p-5"><Vazio icone={<FileSpreadsheet />} titulo="Nada para mostrar" texto="Não há empresas ativas que já eram clientes neste ano (Competência início)." /></div>
          : (
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr><th>Código</th><th>Razão social</th><th>CNPJ</th><th>Situação</th><th>Transmitida em</th><th>Nº DEFIS</th><th className="text-center!">Recibo</th><th className="text-center!">Declaração</th><th /></tr></thead>
                <tbody>
                  {filtradas.map((l) => (
                    <tr key={l.empresa_id}>
                      <td className="font-mono text-xs text-slate-500">{l.codigo || "—"}</td>
                      <td className="max-w-80"><p className="truncate font-medium" title={l.razao_social}>{l.razao_social}</p></td>
                      <td className="whitespace-nowrap font-mono text-xs">{fmtCnpj(l.cnpj)}</td>
                      <td><SeloSituacao r={l} /></td>
                      <td className="whitespace-nowrap text-xs">{l.transmitida_em ? fmtDataHora(l.transmitida_em) : "—"}</td>
                      <td className="font-mono text-xs">{l.id_defis || "—"}</td>
                      {(["recibo", "declaracao"] as const).map((t) => (
                        <td key={t} className="text-center">
                          <button disabled={l.situacao !== "transmitida"} onClick={() => abrirPdf(`/api/defis/${l.empresa_id}/${ano}/${t}`).catch((e) => avisar("erro", e.message))}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-marca-600 hover:bg-marca-50 disabled:text-slate-200 disabled:hover:bg-transparent"
                            title={l.situacao === "transmitida" ? `Abrir ${t === "recibo" ? "o recibo" : "a declaração"}` : "Ainda não transmitida"}>
                            {t === "recibo" ? <FileCheck2 className="h-4 w-4" /> : <ScrollText className="h-4 w-4" />}
                          </button>
                        </td>
                      ))}
                      <td className="text-right"><Botao variante="secundario" className="!px-2.5 !py-1 text-xs" onClick={() => setEditando(l.empresa_id)}>{l.situacao ? "Abrir" : "Preencher"}</Botao></td>
                    </tr>
                  ))}
                  {filtradas.length === 0 && <tr><td colSpan={9} className="py-10 text-center text-sm text-slate-400">Nenhuma empresa neste filtro</td></tr>}
                </tbody>
              </table>
            </div>
          )}
      </Cartao>
    </>
  );
}

// ---- editor ------------------------------------------------------------------------
type Caminho = (string | number)[];
function definir(obj: any, caminho: Caminho, valor: any): any {
  const novo = structuredClone(obj);
  let o = novo;
  caminho.slice(0, -1).forEach((k, i) => {
    if (o[k] === null || o[k] === undefined) o[k] = typeof caminho[i + 1] === "number" ? [] : {};
    o = o[k];
  });
  o[caminho[caminho.length - 1]] = valor;
  return novo;
}

function Num({ valor, onChange, inteiro, opcional, placeholder }: { valor: any; onChange: (v: number | null) => void; inteiro?: boolean; opcional?: boolean; placeholder?: string }) {
  return (
    <input type="number" className="input text-right tabular-nums" step={inteiro ? 1 : 0.01} value={valor ?? ""} placeholder={placeholder ?? (opcional ? "—" : "0,00")}
      onChange={(e) => onChange(e.target.value === "" ? (opcional ? null : 0) : Number(e.target.value))} />
  );
}

function Rotulo({ texto, dica, children }: { texto: string; dica?: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="label" title={dica}>{texto}</span>
      {children}
      {dica && <span className="mt-1 block text-[11px] leading-snug text-slate-400">{dica}</span>}
    </label>
  );
}

const ABAS = [
  { id: "geral", rotulo: "Geral", icone: FileSpreadsheet },
  { id: "empresa", rotulo: "Empresa", icone: Building2 },
  { id: "socios", rotulo: "Sócios", icone: Users },
  { id: "estab", rotulo: "Estabelecimentos", icone: Building2 },
  { id: "naoopt", rotulo: "Não optante", icone: CircleAlert },
] as const;
type Aba = (typeof ABAS)[number]["id"];
const abaDoCampo = (c: string): Aba => c.startsWith("empresa.socios") ? "socios" : c.startsWith("empresa.estabelecimentos") ? "estab"
  : c.startsWith("empresa.naoOptante") ? "naoopt" : c.startsWith("empresa") ? "empresa" : "geral";

function Editor({ eid, ano, onVoltar }: { eid: number; ano: number; onVoltar: () => void }) {
  const avisar = useAviso();
  const [d, setD] = useState<Aberta | null>(null);
  const [dados, setDados] = useState<any>(null);
  const [dom, setDom] = useState<Dominios | null>(null);
  const [aba, setAba] = useState<Aba>("geral");
  const [ocupado, setOcupado] = useState("");
  const [alterado, setAlterado] = useState(false);
  const [confirmar, setConfirmar] = useState<"" | "transmitir" | "pendente">("");
  const [pendenteMsg, setPendenteMsg] = useState("");
  const [receita, setReceita] = useState<DeclReceita[] | null>(null);

  const abrir = (sugestao = false) => api.get<Aberta>(`/api/defis/${eid}/${ano}${sugestao ? "?sugestao=true" : ""}`)
    .then((r) => { setD(r); setDados(r.dados); setAlterado(sugestao); }).catch((e) => avisar("erro", e.message));
  useEffect(() => { abrir(); api.get<Dominios>("/api/defis/dominios").then(setDom); }, [eid, ano]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!d || !dados || !dom) return <div className="p-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin text-marca-600" /></div>;
  const set = (c: Caminho, v: any) => { setDados((x: any) => definir(x, c, v)); setAlterado(true); };
  const emp = dados.empresa ?? {};
  const erros = d.pendencias.filter((p) => p.nivel === "erro");

  const salvar = async () => {
    setOcupado("salvar");
    try {
      const r = await api.put<Aberta>(`/api/defis/${eid}/${ano}`, { dados });
      setD({ ...d, ...r }); setDados(r.dados); setAlterado(false);
      const e = r.pendencias.filter((p) => p.nivel === "erro").length;
      avisar(e ? "erro" : "ok", e ? `DEFIS salva com ${e} pendência(s) para corrigir antes de transmitir` : "DEFIS salva");
      return r;
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };
  const transmitir = async (confirmarPendente = false) => {
    setConfirmar("");
    if (alterado && !(await salvar())) return;
    setOcupado("transmitir");
    try {
      const r = await api.post<Aberta>(`/api/defis/${eid}/${ano}/transmitir`, { confirmo: true, confirmar_pendente: confirmarPendente });
      setD({ ...d, ...r });
      avisar("ok", `DEFIS ${ano} transmitida${r.id_defis ? ` (nº ${r.id_defis})` : ""}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { setPendenteMsg(e.message); setConfirmar("pendente"); }
      else avisar("erro", (e as Error).message);
      abrir();
    } finally {
      setOcupado("");
    }
  };
  const consultar = async () => {
    setOcupado("consultar");
    try {
      const r = await api.post<{ declaracoes: DeclReceita[] }>(`/api/defis/${eid}/consultar`);
      setReceita(r.declaracoes);
      if (!alterado) abrir();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };
  const pdf = (tipo: "recibo" | "declaracao", id?: string, a = ano) =>
    abrirPdf(`/api/defis/${eid}/${a}/${tipo}${id ? `?id_defis=${id}` : ""}`).catch((e) => avisar("erro", e.message));

  const marcador = (a: Aba) => d.pendencias.some((p) => p.nivel === "erro" && abaDoCampo(p.campo) === a);
  const uf = ({ valor, onChange }: { valor: any; onChange: (v: string) => void }) => (
    <select className="input" value={valor ?? ""} onChange={(e) => onChange(e.target.value)}>
      <option value="">UF</option>{dom.ufs.map((u) => <option key={u}>{u}</option>)}
    </select>
  );
  const sel = ({ valor, opcoes, onChange, vazio = "Escolha" }: { valor: any; opcoes: Dominio[]; onChange: (v: number | null) => void; vazio?: string }) => (
    <select className="input" value={valor ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}>
      <option value="">{vazio}</option>{opcoes.map((o) => <option key={o.codigo} value={o.codigo}>{o.codigo} - {o.descricao}</option>)}
    </select>
  );

  /** Lista de UF + município (código TOM) + valor, com campo extra opcional. */
  const listaMunicipios = ({ caminho, titulo, dica, extra }: { caminho: Caminho; titulo: string; dica?: string; extra?: [string, string] }) => {
    let lista: any[] = dados;
    for (const k of caminho) lista = lista?.[k as any];
    lista = lista ?? [];
    return (
      <div className="rounded-xl border border-slate-200 p-3">
        <div className="mb-2 flex items-center justify-between gap-2">
          <div><p className="text-sm font-semibold text-slate-700">{titulo}</p>{dica && <p className="text-[11px] text-slate-400">{dica}</p>}</div>
          <button className="flex items-center gap-1 text-xs font-medium text-marca-700" onClick={() => set(caminho, [...lista, { uf: "", codMunicipio: "", valor: 0, ...(extra ? { [extra[0]]: "" } : {}) }])}>
            <Plus className="h-3.5 w-3.5" />Adicionar
          </button>
        </div>
        {lista.length === 0 ? <p className="text-xs text-slate-400">Nenhum.</p> : lista.map((it: any, i: number) => (
          <div key={i} className="mb-2 grid grid-cols-[80px_110px_1fr_auto] items-center gap-2" style={extra ? { gridTemplateColumns: "80px 110px 1fr 1fr auto" } : undefined}>
            {uf({valor: it.uf, onChange: (v) => set([...caminho, i, "uf"], v)})}
            <input className="input font-mono" maxLength={4} placeholder="TOM" title={it._municipio ? `${it._municipio} (código TOM da Receita)` : "Código do município na tabela TOM da Receita (4 dígitos)"}
              value={it.codMunicipio ?? ""} onChange={(e) => set([...caminho, i, "codMunicipio"], e.target.value.replace(/\D/g, ""))} />
            <Num valor={it.valor} onChange={(v) => set([...caminho, i, "valor"], v)} />
            {extra && <input className="input" placeholder={extra[1]} value={it[extra[0]] ?? ""} onChange={(e) => set([...caminho, i, extra[0]], e.target.value)} />}
            <button className="text-slate-400 hover:text-rose-600" title="Remover" onClick={() => set(caminho, lista.filter((_: any, j: number) => j !== i))}><Trash2 className="h-4 w-4" /></button>
            {it._municipio && <span className="col-span-full -mt-1 text-[11px] text-slate-400">{it._municipio}</span>}
          </div>
        ))}
      </div>
    );
  };

  return (
    <>
      <Cabecalho sobretitulo={`Tributário · DEFIS ${ano + 1} (ano-calendário ${ano})`} titulo={d.empresa.razao_social}
        subtitulo={<>{d.empresa.codigo ? `${d.empresa.codigo} · ` : ""}{fmtCnpj(d.empresa.cnpj)} · <SeloSituacao r={d} />{d.id_defis && <span className="ml-2 font-mono text-xs">nº {d.id_defis}</span>}</>}
        acoes={<>
          <Botao variante="fantasma" icone={<ArrowLeft className="h-4 w-4" />} onClick={() => { if (!alterado || confirm("Sair sem salvar as alterações?")) onVoltar(); }}>Voltar</Botao>
          <Botao variante="secundario" icone={<RefreshCw className="h-4 w-4" />} onClick={() => { if (confirm("Recarregar a sugestão do cadastro (sócios, pró-labore, ISS retido)? O que foi digitado e não salvo se perde.")) abrir(true); }}>Recarregar do cadastro</Botao>
          <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} carregando={ocupado === "consultar"} onClick={consultar}>Consultar na Receita</Botao>
          <Botao variante="secundario" icone={<Save className="h-4 w-4" />} carregando={ocupado === "salvar"} onClick={salvar}>Salvar</Botao>
          <Botao icone={<Send className="h-4 w-4" />} carregando={ocupado === "transmitir"} disabled={!!erros.length && !alterado} onClick={() => setConfirmar("transmitir")}
            title={erros.length ? "Corrija as pendências antes" : "Transmite pelo Integra Contador"}>{d.situacao === "transmitida" ? "Retransmitir (retificar)" : "Transmitir"}</Botao>
        </>} />

      {d.erro_msg && <div className="mb-4 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">Última tentativa: {d.erro_msg}</div>}

      <div className="grid gap-6 xl:grid-cols-[1fr_320px]">
        <Cartao semPadding>
          <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-100 px-3 pt-3">
            {ABAS.map((a) => {
              const I = a.icone;
              return (
                <button key={a.id} role="tab" onClick={() => setAba(a.id)}
                  className={`relative flex items-center gap-2 rounded-t-xl px-3.5 py-2 text-sm font-medium ${aba === a.id ? "bg-marca-50 text-marca-700" : "text-slate-500 hover:text-slate-700"}`}>
                  <I className="h-4 w-4" />{a.rotulo}
                  {marcador(a.id) && <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-rose-500" />}
                </button>
              );
            })}
          </div>
          <div className="space-y-5 p-5">
            {aba === "geral" && (<>
              <div className="grid gap-4 sm:grid-cols-2">
                <Rotulo texto="Ano-calendário"><input className="input" value={ano} disabled /></Rotulo>
                <Rotulo texto="Receita do ano no sistema" dica="Apurações, receita informada ou notas"><input className="input text-right" disabled value={Number(dados._receita_ano ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })} /></Rotulo>
              </div>
              <Rotulo texto="Inatividade" dica={ano >= 2025 ? "A partir do ano-calendário 2025 a pergunta não é enviada (a Receita usa o PGDAS-D)." : "Obrigatória para ano-calendário anterior a 2025: tem de bater com o PGDAS-D."}>
                {sel({valor: dados.inatividade, opcoes: dom.inatividade, onChange: (v) => set(["inatividade"], v), vazio: "Não informada"})}
              </Rotulo>
              <div className="rounded-xl border border-slate-200 p-3">
                <label className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                  <input type="checkbox" checked={!!dados.situacaoEspecial} onChange={(e) => set(["situacaoEspecial"], e.target.checked ? { tipoEvento: null, dataEvento: null } : null)} />
                  Situação especial (cisão, extinção, fusão, incorporação)
                </label>
                {dados.situacaoEspecial && (
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <Rotulo texto="Tipo do evento">{sel({valor: dados.situacaoEspecial.tipoEvento, opcoes: dom.tipos_evento, onChange: (v) => set(["situacaoEspecial", "tipoEvento"], v)})}</Rotulo>
                    <Rotulo texto="Data do evento">
                      <input type="date" className="input" min={`${ano}-01-01`} max={`${ano}-12-31`}
                        value={dados.situacaoEspecial.dataEvento ? String(dados.situacaoEspecial.dataEvento).replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3") : ""}
                        onChange={(e) => set(["situacaoEspecial", "dataEvento"], e.target.value ? Number(e.target.value.replace(/-/g, "")) : null)} />
                    </Rotulo>
                  </div>
                )}
              </div>
            </>)}

            {aba === "empresa" && (<>
              <div className="grid gap-4 sm:grid-cols-3">
                <Rotulo texto="Empregados no início do ano"><Num inteiro valor={emp.qtdEmpregadoInicial} onChange={(v) => set(["empresa", "qtdEmpregadoInicial"], v)} placeholder="0" /></Rotulo>
                <Rotulo texto="Empregados no fim do ano"><Num inteiro valor={emp.qtdEmpregadoFinal} onChange={(v) => set(["empresa", "qtdEmpregadoFinal"], v)} placeholder="0" /></Rotulo>
                <Rotulo texto="Ganhos de capital"><Num valor={emp.ganhoCapital} onChange={(v) => set(["empresa", "ganhoCapital"], v)} /></Rotulo>
                <Rotulo texto="Ganhos em renda variável" dica="Ganhos líquidos em operações de renda variável"><Num valor={emp.ganhoRendaVariavel} onChange={(v) => set(["empresa", "ganhoRendaVariavel"], v)} /></Rotulo>
                <Rotulo texto="Receita de exportação direta"><Num valor={emp.receitaExportacaoDireta} onChange={(v) => set(["empresa", "receitaExportacaoDireta"], v)} /></Rotulo>
                <Rotulo texto="Lucro contábil (opcional)" dica="Só se mantém escrituração contábil e o lucro passou do limite de isenção"><Num opcional valor={emp.lucroContabil} onChange={(v) => set(["empresa", "lucroContabil"], v)} /></Rotulo>
              </div>
              <div className="rounded-xl border border-slate-200 p-3">
                <div className="mb-2 flex items-center justify-between"><p className="text-sm font-semibold text-slate-700">Exportação por comercial exportadora</p>
                  <button className="flex items-center gap-1 text-xs font-medium text-marca-700" onClick={() => set(["empresa", "comerciaisExportadoras"], [...(emp.comerciaisExportadoras ?? []), { cnpjCompleto: "", valor: 0 }])}><Plus className="h-3.5 w-3.5" />Adicionar</button></div>
                {(emp.comerciaisExportadoras ?? []).length === 0 ? <p className="text-xs text-slate-400">Nenhuma.</p> : emp.comerciaisExportadoras.map((x: any, i: number) => (
                  <div key={i} className="mb-2 grid grid-cols-[1fr_1fr_auto] gap-2">
                    <input className="input font-mono" placeholder="CNPJ" value={x.cnpjCompleto} onChange={(e) => set(["empresa", "comerciaisExportadoras", i, "cnpjCompleto"], e.target.value.replace(/\D/g, ""))} />
                    <Num valor={x.valor} onChange={(v) => set(["empresa", "comerciaisExportadoras", i, "valor"], v)} />
                    <button className="text-slate-400 hover:text-rose-600" onClick={() => set(["empresa", "comerciaisExportadoras"], emp.comerciaisExportadoras.filter((_: any, j: number) => j !== i))}><Trash2 className="h-4 w-4" /></button>
                  </div>
                ))}
              </div>
              <div className="rounded-xl border border-slate-200 p-3">
                <div className="mb-2 flex items-center justify-between"><p className="text-sm font-semibold text-slate-700">Doações a campanha eleitoral</p>
                  <button className="flex items-center gap-1 text-xs font-medium text-marca-700" onClick={() => set(["empresa", "doacoesCampanhaEleitoral"], [...(emp.doacoesCampanhaEleitoral ?? []), { cnpjBeneficiario: "", tipoBeneficiario: null, formaDoacao: null, valor: 0 }])}><Plus className="h-3.5 w-3.5" />Adicionar</button></div>
                {(emp.doacoesCampanhaEleitoral ?? []).length === 0 ? <p className="text-xs text-slate-400">Nenhuma.</p> : emp.doacoesCampanhaEleitoral.map((x: any, i: number) => (
                  <div key={i} className="mb-2 grid grid-cols-[1fr_1fr_1fr_120px_auto] gap-2">
                    <input className="input font-mono" placeholder="CNPJ do beneficiário" value={x.cnpjBeneficiario} onChange={(e) => set(["empresa", "doacoesCampanhaEleitoral", i, "cnpjBeneficiario"], e.target.value.replace(/\D/g, ""))} />
                    {sel({valor: x.tipoBeneficiario, opcoes: dom.tipos_beneficiario, onChange: (v) => set(["empresa", "doacoesCampanhaEleitoral", i, "tipoBeneficiario"], v), vazio: "Beneficiário"})}
                    {sel({valor: x.formaDoacao, opcoes: dom.formas_doacao, onChange: (v) => set(["empresa", "doacoesCampanhaEleitoral", i, "formaDoacao"], v), vazio: "Forma"})}
                    <Num valor={x.valor} onChange={(v) => set(["empresa", "doacoesCampanhaEleitoral", i, "valor"], v)} />
                    <button className="text-slate-400 hover:text-rose-600" onClick={() => set(["empresa", "doacoesCampanhaEleitoral"], emp.doacoesCampanhaEleitoral.filter((_: any, j: number) => j !== i))}><Trash2 className="h-4 w-4" /></button>
                  </div>
                ))}
              </div>
            </>)}

            {aba === "socios" && (<>
              <p className="text-xs text-slate-500">Vem do Quadro Societário (participação pelas cotas) e do Cadastro Pró-labore (rendimentos tributáveis e IRRF do ano). Lucros distribuídos entram em rendimentos isentos.</p>
              <div className="overflow-x-auto">
                <table className="tabela">
                  <thead><tr><th>Sócio / CPF</th><th className="text-right">Participação %</th><th className="text-right">Rend. tributáveis</th><th className="text-right">Rend. isentos</th><th className="text-right">IR retido</th><th /></tr></thead>
                  <tbody>
                    {(emp.socios ?? []).map((s: any, i: number) => (
                      <tr key={i}>
                        <td className="min-w-48">{s._nome && <p className="text-sm font-medium">{s._nome}</p>}
                          <input className="input mt-1 font-mono" placeholder="CPF" value={s.cpf ?? ""} onChange={(e) => set(["empresa", "socios", i, "cpf"], e.target.value.replace(/\D/g, ""))} /></td>
                        {(["participacaoCapitalSocial", "rendimentosTributaveis", "rendimentosIsentos", "irRetidoFonte"] as const).map((c) => (
                          <td key={c} className="min-w-32"><Num valor={s[c]} onChange={(v) => set(["empresa", "socios", i, c], v)} /></td>
                        ))}
                        <td><button className="text-slate-400 hover:text-rose-600" onClick={() => set(["empresa", "socios"], emp.socios.filter((_: any, j: number) => j !== i))}><Trash2 className="h-4 w-4" /></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-end justify-between gap-3">
                <button className="flex items-center gap-1 text-xs font-medium text-marca-700" onClick={() => set(["empresa", "socios"], [...(emp.socios ?? []), { cpf: "", participacaoCapitalSocial: 0, rendimentosTributaveis: 0, rendimentosIsentos: 0, irRetidoFonte: 0 }])}><Plus className="h-3.5 w-3.5" />Adicionar sócio</button>
                <div className="w-56"><Rotulo texto="Cotas em tesouraria % (opcional)"><Num opcional valor={emp.participacaoCotasTesouraria} onChange={(v) => set(["empresa", "participacaoCotasTesouraria"], v)} /></Rotulo></div>
                <p className="text-sm text-slate-600">Soma: <b>{((emp.socios ?? []).reduce((t: number, s: any) => t + Number(s.participacaoCapitalSocial || 0), 0) + Number(emp.participacaoCotasTesouraria || 0)).toFixed(2)}%</b> (deve ser 100,00%)</p>
              </div>
            </>)}

            {aba === "estab" && (<>
              {(emp.estabelecimentos ?? []).map((x: any, i: number) => {
                const base: Caminho = ["empresa", "estabelecimentos", i];
                const campos: [string, string, string?][] = [
                  ["estoqueInicial", "Estoque inicial", "Só contribuintes do ICMS; os demais informam 0"], ["estoqueFinal", "Estoque final", "Só contribuintes do ICMS"],
                  ["saldoCaixaInicial", "Saldo caixa/banco inicial", "Pode ser negativo"], ["saldoCaixaFinal", "Saldo caixa/banco final", "Pode ser negativo"],
                  ["aquisicoesMercadoInterno", "Aquisições no mercado interno"], ["importacoes", "Importações"],
                  ["totalEntradasPorTransferencia", "Entradas por transferência"], ["totalSaidasPorTransferencia", "Saídas por transferência"],
                  ["totalDevolucoesVendas", "Devoluções de vendas"], ["totalEntradas", "Total de entradas", "≥ aquisições + importações + entradas por transf. + devoluções de vendas"],
                  ["totalDevolucoesCompras", "Devoluções de compras"], ["totalDespesas", "Total de despesas"],
                ];
                return (
                  <div key={i} className="space-y-4 rounded-2xl border border-slate-200 p-4">
                    <div className="flex items-center gap-3">
                      <Rotulo texto={i === 0 ? "CNPJ (matriz)" : "CNPJ do estabelecimento"}>
                        <input className="input w-56 font-mono" value={x.cnpjCompleto ?? ""} onChange={(e) => set([...base, "cnpjCompleto"], e.target.value.replace(/\D/g, ""))} />
                      </Rotulo>
                      {i > 0 && <button className="ml-auto flex items-center gap-1 text-xs text-rose-600" onClick={() => set(["empresa", "estabelecimentos"], emp.estabelecimentos.filter((_: any, j: number) => j !== i))}><Trash2 className="h-3.5 w-3.5" />Remover filial</button>}
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                      {campos.map(([c, r, dica]) => <Rotulo key={c} texto={r} dica={dica}><Num valor={x[c]} onChange={(v) => set([...base, c], v)} /></Rotulo>)}
                    </div>
                    <div className="rounded-xl border border-slate-200 p-3">
                      <div className="mb-2 flex items-center justify-between"><p className="text-sm font-semibold text-slate-700">Operações interestaduais</p>
                        <button className="flex items-center gap-1 text-xs font-medium text-marca-700" onClick={() => set([...base, "operacoesInterestaduais"], [...(x.operacoesInterestaduais ?? []), { uf: "", valor: 0, tipoOperacao: null }])}><Plus className="h-3.5 w-3.5" />Adicionar</button></div>
                      {(x.operacoesInterestaduais ?? []).length === 0 ? <p className="text-xs text-slate-400">Nenhuma.</p> : x.operacoesInterestaduais.map((op: any, j: number) => (
                        <div key={j} className="mb-2 grid grid-cols-[80px_1fr_1fr_auto] gap-2">
                          {uf({valor: op.uf, onChange: (v) => set([...base, "operacoesInterestaduais", j, "uf"], v)})}
                          {sel({valor: op.tipoOperacao, opcoes: dom.tipos_operacao, onChange: (v) => set([...base, "operacoesInterestaduais", j, "tipoOperacao"], v), vazio: "Entrada/Saída"})}
                          <Num valor={op.valor} onChange={(v) => set([...base, "operacoesInterestaduais", j, "valor"], v)} />
                          <button className="text-slate-400 hover:text-rose-600" onClick={() => set([...base, "operacoesInterestaduais"], x.operacoesInterestaduais.filter((_: any, k: number) => k !== j))}><Trash2 className="h-4 w-4" /></button>
                        </div>
                      ))}
                    </div>
                    {listaMunicipios({caminho: [...base, "issRetidosFonte"], titulo: "ISS retido na fonte por município", dica: "Sugerido pelas NFS-e com ISS retido; município pelo código TOM da Receita"})}
                    {listaMunicipios({caminho: [...base, "prestacoesServicoComunicacao"], titulo: "Prestação de serviços de comunicação"})}
                    {listaMunicipios({caminho: [...base, "prestacoesServicoTransporte"], titulo: "Serviços de transporte intermunicipal/interestadual"})}
                    <div className="rounded-xl border border-slate-200 p-3">
                      <div className="mb-2 flex items-center justify-between"><p className="text-sm font-semibold text-slate-700">Mudança de endereço para outro município</p>
                        <button className="flex items-center gap-1 text-xs font-medium text-marca-700" onClick={() => set([...base, "mudancaOutroMunicipio"], [...(x.mudancaOutroMunicipio ?? []), { ufOrigem: "", codigoMunicipioOrigem: "", ufDestino: "", codigoMunicipioDestino: "", dataMudanca: null }])}><Plus className="h-3.5 w-3.5" />Adicionar</button></div>
                      {(x.mudancaOutroMunicipio ?? []).length === 0 ? <p className="text-xs text-slate-400">Nenhuma.</p> : x.mudancaOutroMunicipio.map((m: any, j: number) => (
                        <div key={j} className="mb-2 grid grid-cols-[70px_90px_70px_90px_1fr_auto] gap-2">
                          {uf({valor: m.ufOrigem, onChange: (v) => set([...base, "mudancaOutroMunicipio", j, "ufOrigem"], v)})}
                          <input className="input font-mono" maxLength={4} placeholder="TOM origem" value={m.codigoMunicipioOrigem ?? ""} onChange={(e) => set([...base, "mudancaOutroMunicipio", j, "codigoMunicipioOrigem"], e.target.value.replace(/\D/g, ""))} />
                          {uf({valor: m.ufDestino, onChange: (v) => set([...base, "mudancaOutroMunicipio", j, "ufDestino"], v)})}
                          <input className="input font-mono" maxLength={4} placeholder="TOM destino" value={m.codigoMunicipioDestino ?? ""} onChange={(e) => set([...base, "mudancaOutroMunicipio", j, "codigoMunicipioDestino"], e.target.value.replace(/\D/g, ""))} />
                          <input type="date" className="input" min={`${ano}-01-01`} max={`${ano}-12-31`} value={m.dataMudanca ? String(m.dataMudanca).replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3") : ""}
                            onChange={(e) => set([...base, "mudancaOutroMunicipio", j, "dataMudanca"], e.target.value ? Number(e.target.value.replace(/-/g, "")) : null)} />
                          <button className="text-slate-400 hover:text-rose-600" onClick={() => set([...base, "mudancaOutroMunicipio"], x.mudancaOutroMunicipio.filter((_: any, k: number) => k !== j))}><Trash2 className="h-4 w-4" /></button>
                        </div>
                      ))}
                    </div>
                    <div className="rounded-xl border border-slate-200 p-3">
                      <label className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                        <input type="checkbox" checked={!!x.informacaoOpcional} onChange={(e) => set([...base, "informacaoOpcional"], e.target.checked ? {} : null)} />
                        Informações opcionais (ICMS: transferências, ambulantes, refeições, produção rural, rateios...)
                      </label>
                      <p className="mt-1 text-[11px] text-slate-400">Marque se o estabelecimento teve alguma dessas hipóteses no ano.</p>
                      {x.informacaoOpcional && (
                        <div className="mt-3 space-y-3">
                          <div className="grid gap-3 sm:grid-cols-2">
                            <Rotulo texto="Saídas por transferência entre estabelecimentos do mesmo dono"><Num opcional valor={x.informacaoOpcional.saidaTransferenciaMercadoria} onChange={(v) => set([...base, "informacaoOpcional", "saidaTransferenciaMercadoria"], v)} /></Rotulo>
                            <Rotulo texto="Autos de infração pagos (valor da operação)"><Num opcional valor={x.informacaoOpcional.autoInfracaoPago} onChange={(v) => set([...base, "informacaoOpcional", "autoInfracaoPago"], v)} /></Rotulo>
                          </div>
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "vendasRevendedorAmbulante"], titulo: "Vendas por revendedores ambulantes em outros municípios"})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "preparosComercializacaoRefeicoes"], titulo: "Refeições preparadas em outros municípios"})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "producoesRurais"], titulo: "Produção rural em mais de um município"})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "aquisicoesProdutoresRurais"], titulo: "Aquisições de produtores rurais"})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "aquisicoesDispensadosInscricao"], titulo: "Aquisições de contribuintes dispensados de inscrição"})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "rateiosReceitaRegimeEspecial"], titulo: "Rateio por regime especial (SEFAZ)", extra: ["numeroRegime", "Nº do regime"]})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "rateiosDecisaoJudicial"], titulo: "Rateio por decisão judicial", extra: ["identificacaoDecisao", "Identificação da decisão"]})}
                          {listaMunicipios({caminho: [...base, "informacaoOpcional", "rateiosReceitaOutrosRateios"], titulo: "Outros rateios determinados pela SEFAZ", extra: ["origemExigencia", "Origem da exigência"]})}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
              <button className="flex items-center gap-1 text-sm font-medium text-marca-700" onClick={() => set(["empresa", "estabelecimentos"], [...(emp.estabelecimentos ?? []), {
                cnpjCompleto: "", estoqueInicial: 0, estoqueFinal: 0, saldoCaixaInicial: 0, saldoCaixaFinal: 0, aquisicoesMercadoInterno: 0, importacoes: 0,
                totalEntradasPorTransferencia: 0, totalSaidasPorTransferencia: 0, totalDevolucoesVendas: 0, totalEntradas: 0, totalDevolucoesCompras: 0, totalDespesas: 0,
              }])}><Plus className="h-4 w-4" />Adicionar filial</button>
              <p className="text-xs text-slate-400">Os estabelecimentos têm de ser os mesmos das declarações do PGDAS-D do ano.</p>
            </>)}

            {aba === "naoopt" && (
              <div className="rounded-xl border border-slate-200 p-3">
                <label className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                  <input type="checkbox" checked={!!emp.naoOptante} onChange={(e) => set(["empresa", "naoOptante"], e.target.checked ? { administracaoTributaria: null, uf: "", codigoMunicipio: "", numeroProcesso: "" } : null)} />
                  Empresa não optante (com processo que garante a entrega)
                </label>
                <p className="mt-1 text-[11px] text-slate-400">Só para contribuinte NÃO optante. Se a empresa é optante, deixe desmarcado (a Receita recusa o bloco).</p>
                {emp.naoOptante && (
                  <div className="mt-3 grid gap-3 sm:grid-cols-4">
                    <Rotulo texto="Administração tributária">{sel({valor: emp.naoOptante.administracaoTributaria, opcoes: dom.administracoes, onChange: (v) => set(["empresa", "naoOptante", "administracaoTributaria"], v)})}</Rotulo>
                    <Rotulo texto="UF">{uf({valor: emp.naoOptante.uf, onChange: (v) => set(["empresa", "naoOptante", "uf"], v)})}</Rotulo>
                    <Rotulo texto="Município (TOM)"><input className="input font-mono" maxLength={4} value={emp.naoOptante.codigoMunicipio ?? ""} onChange={(e) => set(["empresa", "naoOptante", "codigoMunicipio"], e.target.value.replace(/\D/g, ""))} /></Rotulo>
                    <Rotulo texto="Nº do processo"><input className="input" maxLength={20} value={emp.naoOptante.numeroProcesso ?? ""} onChange={(e) => set(["empresa", "naoOptante", "numeroProcesso"], e.target.value)} /></Rotulo>
                  </div>
                )}
              </div>
            )}
          </div>
        </Cartao>

        <div className="space-y-4">
          <Cartao titulo="Pendências" subtitulo={alterado ? "Salve para revalidar" : erros.length ? `${erros.length} para corrigir antes de transmitir` : "Pronta para transmitir"} icone={erros.length ? <CircleX /> : <CircleCheck />}>
            {d.pendencias.length === 0 ? <p className="text-sm text-emerald-700">Nenhuma pendência.</p> : (
              <ul className="space-y-2 text-sm">
                {d.pendencias.map((p, i) => (
                  <li key={i}><button className="flex gap-2 text-left hover:underline" onClick={() => setAba(abaDoCampo(p.campo))}>
                    {p.nivel === "erro" ? <CircleX className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" /> : <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />}{p.msg}
                  </button></li>
                ))}
              </ul>
            )}
          </Cartao>
          <Cartao titulo="Documentos" icone={<FileCheck2 />}>
            <div className="grid grid-cols-2 gap-2">
              <Botao variante="secundario" disabled={d.situacao !== "transmitida"} icone={<FileCheck2 className="h-4 w-4" />} onClick={() => pdf("recibo")}>Recibo</Botao>
              <Botao variante="secundario" disabled={d.situacao !== "transmitida"} icone={<ScrollText className="h-4 w-4" />} onClick={() => pdf("declaracao")}>Declaração</Botao>
            </div>
            {d.transmitida_em && <p className="mt-2 text-xs text-slate-500">Transmitida em {fmtDataHora(d.transmitida_em)}</p>}
          </Cartao>
          {receita && (
            <Cartao titulo="Entregues na Receita" subtitulo="Todas as DEFIS da empresa (período não decadente)" icone={<CloudDownload />}>
              {receita.length === 0 ? <p className="text-sm text-slate-500">Nenhuma DEFIS transmitida.</p> : (
                <ul className="space-y-2 text-sm">
                  {receita.map((r) => (
                    <li key={r.id_defis} className="flex items-center gap-2">
                      <span className="w-12 font-semibold">{r.ano}</span>
                      <span className="min-w-0 flex-1"><span className="block truncate">{r.tipo_nome ?? `Tipo ${r.tipo}`}</span>
                        <span className="block font-mono text-[11px] text-slate-400">{r.id_defis}{r.transmitida_em ? ` · ${fmtDataHora(r.transmitida_em)}` : ""}</span></span>
                      <button title="Recibo" className="text-marca-600" onClick={() => pdf("recibo", r.id_defis, r.ano)}><FileCheck2 className="h-4 w-4" /></button>
                      <button title="Declaração" className="text-marca-600" onClick={() => pdf("declaracao", r.id_defis, r.ano)}><ScrollText className="h-4 w-4" /></button>
                    </li>
                  ))}
                </ul>
              )}
            </Cartao>
          )}
        </div>
      </div>

      <Modal aberto={confirmar === "transmitir"} titulo={`Transmitir a DEFIS ${ano + 1}?`} onFechar={() => setConfirmar("")}>
        <p className="text-sm text-slate-600">
          Você vai transmitir a DEFIS do ano-calendário <b>{ano}</b> de <b>{d.empresa.razao_social}</b> pelo Integra Contador.
          {d.situacao === "transmitida" ? " Ela substitui a declaração já entregue (retificadora)." : ""} A transmissão é oficial e tem custo no Integra Contador.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setConfirmar("")}>Cancelar</Botao>
          <Botao icone={<Send className="h-4 w-4" />} onClick={() => transmitir()}>Sim, transmitir</Botao>
        </div>
      </Modal>
      <Modal aberto={confirmar === "pendente"} titulo="Transmitir de novo?" onFechar={() => setConfirmar("")}>
        <p className="text-sm text-slate-600">{pendenteMsg}</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} onClick={() => { setConfirmar(""); consultar(); }}>Consultar na Receita</Botao>
          <Botao icone={<Send className="h-4 w-4" />} onClick={() => transmitir(true)}>Conferi, transmitir</Botao>
        </div>
      </Modal>
    </>
  );
}
