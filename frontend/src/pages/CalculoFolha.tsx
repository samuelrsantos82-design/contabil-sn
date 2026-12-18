import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Calculator, CheckCircle2, ChevronDown, Clock, Download, FileText, Info, Loader2, Receipt, RefreshCw, Search, Send, Wallet } from "lucide-react";
import { api, ApiError, brl, compararCodigo, fmtCnpj, fmtComp, fmtCpf } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Estado = { situacao: "aceito" | "enviado" | "rejeitado" | "pendente" | "pronto"; recibo: string | null; erro: string | null; pendencias: string[] } | null;
type Status = "sem" | "aceito" | "enviado" | "rejeitado" | "nao_enviado" | "aberto" | "atrasado" | "transmitida" | "em_andamento";
type Celula = { status: Status; texto: string };
type Linha = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; socio_id: number; socio: string; cpf: string | null; dependentes: number;
  calculado: boolean; valor: string | null; inss: string | null; irrf: string | null; liquido: string | null; data_pagamento: string | null; avisos: string[];
  s1200: Estado; s1210: Estado; s1299: Celula; dctfweb: Celula; pode_fechar: boolean; motivo: string | null; dctfweb_obrigatoria: boolean;
  docs: { holerite: boolean; recibo: string | null; darf: string | null };
};
type Resp = { competencia: string; prazo: string; linhas: Linha[]; sem_inicio: string[]; inicio_depois: number; parametros: { salario_minimo: string; teto_inss: string } };
type ResultadoCalculo = { gerados: { id: number; socio: string; liquido: string }[]; erros: string[] };
type Etapa = { etapa: string; ok: boolean; mensagem: string };
type ResultadoEnvio = { resultados: { empresa_id: number; razao_social: string; codigo?: string | null; ok: boolean; etapas: Etapa[] }[]; ok: number; erros: number };
type TipoDoc = "holerite" | "recibo" | "darf";
type Cor = "slate" | "verde" | "amarelo" | "vermelho" | "azul";

const EVT: Record<NonNullable<Estado>["situacao"] | "nao", [string, Cor]> = {
  aceito: ["Aceito", "verde"], enviado: ["Enviado", "azul"], rejeitado: ["Rejeitado", "vermelho"], pendente: ["Pendente", "amarelo"],
  pronto: ["Não enviado", "slate"], nao: ["Não gerado", "slate"],
};
const CEL: Record<Status, [string, Cor]> = {
  aceito: ["Fechado", "verde"], transmitida: ["Transmitida", "verde"], enviado: ["Enviado", "azul"], rejeitado: ["Rejeitado", "vermelho"],
  em_andamento: ["Em andamento", "amarelo"], atrasado: ["Prazo vencido", "amarelo"], nao_enviado: ["Não enviado", "slate"], aberto: ["Aberto", "slate"], sem: ["—", "slate"],
};
const DOCS: { tipo: TipoDoc; rotulo: string; icone: typeof FileText }[] = [
  { tipo: "holerite", rotulo: "Holerite", icone: FileText },
  { tipo: "recibo", rotulo: "Recibo DCTFWeb", icone: Receipt },
  { tipo: "darf", rotulo: "DARF DCTFWeb", icone: Wallet },
];
// o e-Social só aceita transDCTFWeb no S-1299 a partir da competência 10/2021
const aceitaDctfweb = (comp: string) => comp >= "2021-10";
const fmtDia = (d: string) => new Date(d + "T12:00:00").toLocaleDateString("pt-BR");
const fmtDH = (d: string) => new Date(d.endsWith("Z") || d.includes("+") ? d : d + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

function nomeDoArquivo(r: Response, padrao: string) {
  const cd = r.headers.get("Content-Disposition") ?? "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) ?? cd.match(/filename="?([^";]+)"?/i);
  return m ? decodeURIComponent(m[1]) : padrao;
}
async function erroDe(r: Response) {
  const js = await r.json().catch(() => null);
  return new ApiError(js?.detail ?? r.statusText, r.status);
}

/** Trabalhista › Cálculo Folha: cálculo mensal do pró-labore, envio dos eventos periódicos e documentos do mês. */
export default function CalculoFolha() {
  const { empresa, todas, naSelecao } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [dados, setDados] = useState<Resp | null>(null);
  const [busca, setBusca] = useState("");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [pagamento, setPagamento] = useState("");
  const [calculando, setCalculando] = useState(false);
  const [consultando, setConsultando] = useState(false);
  const [resCalculo, setResCalculo] = useState<ResultadoCalculo | null>(null);
  const [resEnvio, setResEnvio] = useState<ResultadoEnvio | null>(null);
  const [abrindo, setAbrindo] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setDados(await api.get<Resp>(`/api/trabalhista/folha?competencia=${comp}`));
  }, [comp]);
  useEffect(() => { setDados(null); setSel(new Set()); carregar().catch((e) => avisar("erro", (e as Error).message)); }, [carregar, avisar]);

  const linhas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (dados?.linhas ?? [])
      .filter((l) => naSelecao(l.empresa_id))
      .filter((l) => !t || `${l.codigo ?? ""} ${l.razao_social} ${l.socio}`.toLowerCase().includes(t) || (dig.length >= 3 && (l.cnpj.includes(dig) || (l.cpf ?? "").includes(dig))))
      .sort(compararCodigo);
  }, [dados, busca, todas, empresa, naSelecao]);

  const alternar = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const todosMarcados = linhas.length > 0 && linhas.every((l) => sel.has(l.socio_id));
  const escolhidas = linhas.filter((l) => sel.has(l.socio_id));
  const empresasEscolhidas = [...new Set(escolhidas.map((l) => l.empresa_id))];
  const totais = linhas.reduce((t, l) => ({ valor: t.valor + Number(l.valor ?? 0), inss: t.inss + Number(l.inss ?? 0), irrf: t.irrf + Number(l.irrf ?? 0), liquido: t.liquido + Number(l.liquido ?? 0) }),
    { valor: 0, inss: 0, irrf: 0, liquido: 0 });

  const calcular = async () => {
    const ids = escolhidas.map((l) => l.socio_id);
    if (!ids.length) return;
    setCalculando(true);
    try {
      setResCalculo(await api.post<ResultadoCalculo>("/api/trabalhista/folha/calcular", { competencia: comp, socio_ids: ids, data_pagamento: pagamento || null }));
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setCalculando(false);
    }
  };

  const consultar = async () => {
    setConsultando(true);
    try {
      const r = await api.post<{ lotes: number; processado: number; aguardando: number; mensagens: string[]; fechamentos: string[] }>(
        "/api/trabalhista/fases/consultar", { empresas: empresasEscolhidas.length ? empresasEscolhidas : null });
      const extras = r.fechamentos ?? [];
      if (r.mensagens.length) avisar("erro", r.mensagens.join(" · "));
      else if (!r.lotes && !extras.length) avisar("ok", "Nenhum lote aguardando retorno do e-Social");
      else avisar("ok", [r.lotes ? `${r.processado} lote(s) processado(s)${r.aguardando ? `, ${r.aguardando} ainda em processamento` : ""}` : "", ...extras].filter(Boolean).join(" · "));
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  const enviar = async (o: { remuneracao: boolean; fechamento: boolean; dctfweb: boolean }) => {
    const r = await api.post<ResultadoEnvio>("/api/trabalhista/folha/enviar", { competencia: comp, empresas: empresasEscolhidas, ...o });
    setResEnvio(r);
    await carregar();
  };

  const abrir = async (l: Linha, tipo: TipoDoc) => {
    const chave = `${l.socio_id}-${tipo}`;
    if (abrindo) return;
    const janela = window.open("", "_blank"); // abre no clique, senão o navegador bloqueia
    janela?.document.write(`<p style='font-family:sans-serif;color:#555'>${tipo === "holerite" ? "Gerando o holerite…" : "Buscando o documento na DCTFWeb…"}</p>`);
    setAbrindo(chave);
    try {
      const q = tipo === "holerite" ? `?socio_id=${l.socio_id}` : "";
      const r = await fetch(`/api/trabalhista/folha/${l.empresa_id}/${comp}/${tipo}${q}`, { credentials: "include" });
      if (!r.ok) throw await erroDe(r);
      const url = URL.createObjectURL(await r.blob());
      if (janela) janela.location.href = url; else window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      if (tipo !== "holerite" && !l.docs[tipo]) carregar();
    } catch (e) {
      janela?.close();
      avisar("erro", (e as Error).message);
    } finally {
      setAbrindo(null);
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Cálculo Folha"
        subtitulo={<>Folha de pró-labore de <b className="capitalize">{fmtComp(comp)}</b>: cálculo, envio ao e-Social, holerite e DCTFWeb{dados && <> · prazo do fechamento <b>{fmtDia(dados.prazo)}</b></>}</>}
        acoes={<>
          <Botao variante="secundario" icone={<RefreshCw className="h-4 w-4" />} carregando={consultando} onClick={consultar}
            title="Consulta o retorno dos lotes enviados e envia os fechamentos agendados">Consultar retornos</Botao>
          <BotaoEnviar comp={comp} escolhidas={escolhidas} empresas={empresasEscolhidas.length} aoEnviar={enviar} avisar={avisar} />
          <BotaoBaixar comp={comp} empresas={empresasEscolhidas} avisar={avisar} aoTerminar={carregar} />
        </>} />

      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <Search className="h-4 w-4 text-slate-400" />
          <input className="min-w-56 flex-1 bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" placeholder="Buscar código, empresa, sócio, CNPJ ou CPF"
            value={busca} onChange={(e) => setBusca(e.target.value)} />
          <label className="flex items-center gap-2 text-xs text-slate-500" title="Data do pagamento (S-1210). Vazio: a regra do Cadastro Pró-labore de cada sócio (último dia da competência ou 5º dia útil do mês seguinte)">
            Pagamento
            <input type="date" className="input w-40" value={pagamento} onChange={(e) => setPagamento(e.target.value)} />
            {!pagamento && <span className="text-[11px] text-slate-400">vazio = data do cadastro</span>}
          </label>
          <Botao icone={<Calculator className="h-4 w-4" />} carregando={calculando} onClick={calcular} disabled={!escolhidas.length}
            title={escolhidas.length ? "Calcula e grava o pró-labore do mês dos sócios marcados" : "Marque os sócios para calcular"}>
            {escolhidas.length ? `Calcular folha (${escolhidas.length})` : "Calcular folha"}
          </Botao>
        </div>
        {dados === null ? (
          <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
        ) : linhas.length === 0 ? (
          <Vazio icone={<Calculator className="h-6 w-6" />} titulo={`Nenhum sócio com pró-labore em ${fmtComp(comp)}`}
            texto="Só aparecem os sócios cuja competência é igual ou posterior ao Início do pró-labore, informado em Trabalhista › Cadastro Pró-labore." />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr>
                <th className="w-8"><input type="checkbox" checked={todosMarcados} onChange={() => setSel(todosMarcados ? new Set() : new Set(linhas.map((l) => l.socio_id)))} /></th>
                <th>Código</th><th>Empresa / Sócio</th>
                <th className="text-right">Pró-labore</th><th className="text-right">INSS<div className="text-[10px] font-normal normal-case text-slate-400">IRRF</div></th><th className="text-right">Líquido</th>
                <th>S-1200<div className="text-[10px] font-normal normal-case text-slate-400">Remuneração</div></th>
                <th>S-1210<div className="text-[10px] font-normal normal-case text-slate-400">Pagamento</div></th>
                <th>S-1299<div className="text-[10px] font-normal normal-case text-slate-400">Fechamento</div></th>
                <th>DCTF-WEB</th>
                <th className="text-center">PDFs<div className="text-[10px] font-normal normal-case text-slate-400">Holerite · Recibo · DARF</div></th>
              </tr></thead>
              <tbody>
                {linhas.map((l) => (
                  <tr key={l.socio_id} className={sel.has(l.socio_id) ? "bg-marca-50/40" : ""}>
                    <td><input type="checkbox" checked={sel.has(l.socio_id)} onChange={() => alternar(l.socio_id)} /></td>
                    <td className="font-mono text-xs text-slate-500">{l.codigo || "—"}</td>
                    <td className="min-w-52" title={`CNPJ ${fmtCnpj(l.cnpj)}`}>
                      <div className="font-medium">{l.razao_social}</div>
                      <div className="text-xs text-slate-500">{l.socio}</div>
                      <div className="whitespace-nowrap text-[11px] tabular-nums text-slate-400">CPF {fmtCpf(l.cpf)}</div>
                    </td>
                    <td className="whitespace-nowrap text-right tabular-nums" title={l.data_pagamento ? `Pagamento em ${fmtDia(l.data_pagamento)}` : undefined}>
                      {l.valor ? brl(l.valor) : "—"}
                      <div className="text-[10px]">{l.calculado ? <span className="text-emerald-600">calculado</span> : <span className="text-amber-600" title={l.avisos.join("\n")}>prévia</span>}
                        {l.data_pagamento && <span className="text-slate-400"> · pag. {fmtDia(l.data_pagamento).slice(0, 5)}</span>}</div>
                    </td>
                    <td className="whitespace-nowrap text-right tabular-nums">{l.inss ? brl(l.inss) : "—"}<div className="text-xs text-slate-500">{l.irrf ? brl(l.irrf) : "—"}</div></td>
                    <td className="whitespace-nowrap text-right font-semibold tabular-nums">{l.liquido ? brl(l.liquido) : "—"}</td>
                    <td><SeloEvento e={l.s1200} /></td>
                    <td><SeloEvento e={l.s1210} /></td>
                    <td><span title={l.s1299.texto + (l.motivo && !l.pode_fechar ? `\n${l.motivo}` : "")}><Selo cor={CEL[l.s1299.status][1]}>{CEL[l.s1299.status][0]}</Selo></span></td>
                    <td><span title={l.dctfweb.texto}><Selo cor={CEL[l.dctfweb.status][1]}>{CEL[l.dctfweb.status][0]}</Selo></span></td>
                    <td className="whitespace-nowrap text-center">
                    {DOCS.map((d) => {
                      const feito = d.tipo === "holerite" ? l.docs.holerite : !!l.docs[d.tipo];
                      const desab = d.tipo === "holerite" && !l.calculado;
                      const I = d.icone;
                      const quando = d.tipo !== "holerite" ? l.docs[d.tipo] : null;
                      return (
                        <span key={d.tipo}>
                          <button disabled={desab || !!abrindo} onClick={() => abrir(l, d.tipo)}
                            title={desab ? "Calcule a folha para gerar o holerite" : quando ? `${d.rotulo} salvo em ${fmtDH(quando)}. Clique para abrir` : `Abrir ${d.rotulo}`}
                            className={`inline-flex rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30 ${feito ? "text-emerald-600 hover:bg-emerald-50" : "text-slate-400 hover:bg-marca-50 hover:text-marca-700"}`}>
                            {abrindo === `${l.socio_id}-${d.tipo}` ? <Loader2 className="h-4 w-4 animate-spin" /> : <I className="h-4 w-4" />}
                          </button>
                        </span>
                      );
                    })}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr className="bg-slate-50 font-semibold">
                <td colSpan={3} className="text-right text-xs uppercase text-slate-500">Total ({linhas.length} sócio{linhas.length > 1 ? "s" : ""})</td>
                <td className="text-right tabular-nums">{brl(totais.valor)}</td><td className="whitespace-nowrap text-right tabular-nums">{brl(totais.inss)}<div className="text-xs text-slate-500">{brl(totais.irrf)}</div></td><td className="text-right tabular-nums">{brl(totais.liquido)}</td><td colSpan={5} />
              </tr></tfoot>
            </table>
          </div>
        )}
      </Cartao>

      {dados && (dados.sem_inicio.length > 0 || dados.inicio_depois > 0) && (
        <div className="mt-3 flex gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            {dados.inicio_depois > 0 && <p>{dados.inicio_depois} sócio(s) com pró-labore começam depois de {fmtComp(comp)} e não aparecem nesta competência.</p>}
            {dados.sem_inicio.length > 0 && <p>Sem Início do pró-labore no Cadastro Pró-labore: {dados.sem_inicio.join("; ")}.</p>}
          </div>
        </div>
      )}
      <p className="mt-3 text-xs text-slate-400">"Prévia" é o cálculo pela tabela vigente ainda não gravado: use Calcular folha antes de enviar.
        INSS e IRRF pelas Tabelas de Cálculo{dados && <> (salário mínimo {brl(dados.parametros.salario_minimo)}, teto INSS {brl(dados.parametros.teto_inss)})</>}.
        O recibo e o DARF vêm da DCTFWeb pelo Integra Contador depois do fechamento com a DCTFWeb transmitida.</p>

      <Modal aberto={!!resCalculo} titulo="Cálculo da folha" onFechar={() => setResCalculo(null)} largura="max-w-2xl">
        {resCalculo && (
          <div className="space-y-2 text-sm">
            {resCalculo.gerados.length > 0 && <div className="flex gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-800">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />{resCalculo.gerados.length} pró-labore(s) calculado(s) em {fmtComp(comp)}.</div>}
            {resCalculo.erros.map((e) => <div key={e} className="flex gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-rose-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{e}</div>)}
            <div className="flex justify-end pt-1"><Botao onClick={() => setResCalculo(null)}>Fechar</Botao></div>
          </div>
        )}
      </Modal>

      <Modal aberto={!!resEnvio} titulo="Resultado do envio" onFechar={() => setResEnvio(null)} largura="max-w-2xl">
        {resEnvio && (
          <div className="space-y-2 text-sm">
            {resEnvio.resultados.map((r) => (
              <div key={r.empresa_id} className="rounded-xl border border-slate-200 px-3 py-2">
                <p className="font-semibold">{r.codigo ? `${r.codigo} · ` : ""}{r.razao_social}</p>
                {r.etapas.map((et) => (
                  <div key={et.etapa} className={`mt-1 flex gap-2 ${et.ok ? (et.mensagem.startsWith("Agendado") ? "text-sky-700" : "text-emerald-700") : "text-rose-700"}`}>
                    {et.ok ? (et.mensagem.startsWith("Agendado") ? <Clock className="mt-0.5 h-4 w-4 shrink-0" /> : <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />) : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />}
                    <span><b>{et.etapa}:</b> {et.mensagem}</span>
                  </div>
                ))}
              </div>
            ))}
            <div className="flex justify-end pt-1"><Botao onClick={() => setResEnvio(null)}>Fechar</Botao></div>
          </div>
        )}
      </Modal>
    </>
  );
}

function SeloEvento({ e }: { e: Estado }) {
  const [r, cor] = EVT[e?.situacao ?? "nao"];
  const dica = e ? [e.recibo && `Recibo ${e.recibo}`, e.erro, ...e.pendencias].filter(Boolean).join("\n") : "Calcule a folha para gerar o evento";
  return <span title={dica || undefined}><Selo cor={cor}>{r}</Selo></span>;
}

function useFora(aberto: boolean, fechar: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const f = (ev: MouseEvent) => { if (ref.current && !ref.current.contains(ev.target as Node)) fechar(); };
    document.addEventListener("mousedown", f);
    return () => document.removeEventListener("mousedown", f);
  }, [aberto, fechar]);
  return ref;
}

function BotaoEnviar({ comp, escolhidas, empresas, aoEnviar, avisar }: {
  comp: string; escolhidas: Linha[]; empresas: number; avisar: ReturnType<typeof useAviso>;
  aoEnviar: (o: { remuneracao: boolean; fechamento: boolean; dctfweb: boolean }) => Promise<void>;
}) {
  const [aberto, setAberto] = useState(false);
  const [remun, setRemun] = useState(true);
  const [fech, setFech] = useState(true);
  const [dctf, setDctf] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const fechar = useCallback(() => setAberto(false), []);
  const ref = useFora(aberto, fechar);
  const podeDctf = aceitaDctfweb(comp);
  const naoCalculados = escolhidas.filter((l) => !l.calculado).length;
  const obrig = escolhidas.some((l) => l.dctfweb_obrigatoria);

  const ir = async () => {
    setAberto(false);
    setEnviando(true);
    try {
      await aoEnviar({ remuneracao: remun, fechamento: fech, dctfweb: fech && podeDctf && dctf });
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div ref={ref} className="relative">
      <Botao icone={<Send className="h-4 w-4" />} disabled={!empresas} carregando={enviando} onClick={() => setAberto((a) => !a)}
        title={empresas ? `${empresas} empresa(s) selecionada(s)` : "Marque os sócios para enviar"}>
        {enviando ? "Enviando…" : "Enviar eventos"}<ChevronDown className={`h-4 w-4 transition ${aberto ? "rotate-180" : ""}`} />
      </Botao>
      {aberto && (
        <div className="surgir absolute right-0 z-30 mt-2 w-96 rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-xl">
          <p className="mb-3 font-semibold text-slate-800">Eventos periódicos de {fmtComp(comp)} · {empresas} empresa(s)</p>
          <label className="flex cursor-pointer gap-2 py-1.5">
            <input type="checkbox" className="mt-0.5" checked={remun} onChange={(e) => setRemun(e.target.checked)} />
            <span><b>Remuneração e pagamento</b><span className="block text-xs text-slate-500">S-1200 e S-1210 de todos os sócios calculados da empresa</span></span>
          </label>
          <label className="flex cursor-pointer gap-2 py-1.5">
            <input type="checkbox" className="mt-0.5" checked={fech} onChange={(e) => setFech(e.target.checked)} />
            <span><b>Fechar o e-Social (S-1299)</b><span className="block text-xs text-slate-500">Se a remuneração ainda estiver em processamento, o fechamento fica agendado e sai sozinho em Consultar retornos</span></span>
          </label>
          {podeDctf ? (
            <label className={`ml-6 flex cursor-pointer gap-2 py-1.5 ${fech ? "" : "opacity-40"}`}>
              <input type="checkbox" className="mt-0.5" disabled={!fech} checked={dctf} onChange={(e) => setDctf(e.target.checked)} />
              <span><b>Transmitir a DCTFWeb</b><span className="block text-xs text-slate-500">Pede ao e-Social a transmissão da DCTFWeb junto com o fechamento{obrig ? ". No MEI ela vai sempre" : ""}</span></span>
            </label>
          ) : (
            <p className="ml-6 py-1.5 text-xs text-slate-500">Antes de 10/2021 o e-Social não aceita pedir a transmissão da DCTFWeb no fechamento.</p>
          )}
          {naoCalculados > 0 && remun && (
            <p className="mt-2 flex gap-1.5 rounded-lg bg-amber-50 px-2 py-1.5 text-xs text-amber-800"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {naoCalculados} sócio(s) marcado(s) sem folha calculada: calcule antes, ou eles ficam de fora.</p>
          )}
          <div className="mt-3 flex justify-end gap-2">
            <Botao variante="secundario" onClick={() => setAberto(false)}>Cancelar</Botao>
            <Botao icone={<Send className="h-4 w-4" />} disabled={!remun && !fech} onClick={ir}>Enviar</Botao>
          </div>
        </div>
      )}
    </div>
  );
}

function BotaoBaixar({ comp, empresas, avisar, aoTerminar }: { comp: string; empresas: number[]; avisar: ReturnType<typeof useAviso>; aoTerminar: () => void }) {
  const [aberto, setAberto] = useState(false);
  const [tipos, setTipos] = useState<Set<TipoDoc>>(new Set(["holerite", "recibo", "darf"]));
  const [baixando, setBaixando] = useState(false);
  const fechar = useCallback(() => setAberto(false), []);
  const ref = useFora(aberto, fechar);
  const alternar = (t: TipoDoc) => setTipos((s) => { const n = new Set(s); if (n.has(t)) n.delete(t); else n.add(t); return n; });

  const baixar = async () => {
    setAberto(false);
    setBaixando(true);
    try {
      const r = await fetch("/api/trabalhista/folha/baixar", {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ itens: empresas.map((id) => ({ empresa_id: id, competencia: comp })), tipos: [...tipos] }),
      });
      if (!r.ok) throw await erroDe(r);
      const nome = nomeDoArquivo(r, `Folha pró-labore ${comp}.zip`);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await r.blob());
      a.download = nome;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
      const erros = Number(r.headers.get("X-Folha-Erros") ?? 0);
      if (erros) avisar("erro", `${erros} documento(s) não foram gerados. Veja o arquivo ERROS.txt dentro da pasta.`);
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
      <Botao variante="secundario" icone={<Download className="h-4 w-4" />} disabled={!empresas.length} carregando={baixando} onClick={() => setAberto((a) => !a)}
        title={empresas.length ? `${empresas.length} empresa(s) selecionada(s)` : "Marque os sócios para baixar"}>
        {baixando ? "Baixando…" : "Baixar PDFs"}<ChevronDown className={`h-4 w-4 transition ${aberto ? "rotate-180" : ""}`} />
      </Botao>
      {aberto && (
        <div className="surgir absolute right-0 z-30 mt-2 w-72 rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-xl">
          <p className="mb-2 font-semibold text-slate-800">Baixar em lote · {empresas.length} empresa(s)</p>
          {DOCS.map((d) => (
            <label key={d.tipo} className="flex cursor-pointer items-center gap-2 py-1.5">
              <input type="checkbox" checked={tipos.has(d.tipo)} onChange={() => alternar(d.tipo)} />{d.rotulo}
            </label>
          ))}
          <p className="mt-1 text-xs text-slate-500">{empresas.length > 1 ? "Os arquivos de todas as empresas vêm numa mesma pasta (ZIP)." : "Mais de um arquivo vem numa pasta (ZIP)."}</p>
          <div className="mt-3 flex justify-end"><Botao icone={<Download className="h-4 w-4" />} disabled={!tipos.size} onClick={baixar}>Baixar</Botao></div>
        </div>
      )}
    </div>
  );
}
