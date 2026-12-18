import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, CircleX, Clock, Loader2, Lock, MinusCircle, RefreshCw, Send } from "lucide-react";
import { api, fmtCnpj } from "../api";
import { Botao, Cartao, Modal, Selo, useAviso } from "./ui";

type Ocorrencia = { codigo: string; descricao: string; tipo: string; localizacao: string };
type EventoFase = {
  tipo: string; referencia: string; descricao: string; pendencias: string[]; situacao: "aceito" | "enviado" | "rejeitado" | "pendente" | "pronto";
  recibo: string | null; erro: string | null; cd_resposta?: string | null; ocorrencias: Ocorrencia[]; enviado_em: string | null; importado?: boolean;
};
type Lote = { id: number; protocolo: string | null; situacao: string; cd_resposta: string | null; desc_resposta: string | null; ocorrencias: Ocorrencia[]; eventos: number; enviado_em: string; consultado_em: string | null; erro_consulta: string | null };
type StatusFase = "concluido" | "processando" | "pronto" | "erro" | "pendente" | "bloqueado" | "aguardando" | "sem_eventos";
type Fase = { status: StatusFase; pode_enviar: boolean; texto: string; contagem: Record<string, number>; eventos: EventoFase[]; lote: Lote | null };
type LinhaEmpresa = { empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; certificado: string | null; certificado_ok: boolean; fases: Record<string, Fase> };
type Resp = {
  competencia: string; config: { ambiente: number; ambiente_nome: string; certificado: string | null; transmissor: string | null };
  fases: { fase: number; titulo: string; subtitulo: string; eventos: string[] }[]; empresas: LinhaEmpresa[];
};
type ResultadoEnvio = { enviados: number; erros: number; resultados: { empresa_id: number; razao_social: string; ok: boolean; mensagem: string }[] };

const STATUS: Record<StatusFase, [string, "slate" | "verde" | "amarelo" | "vermelho" | "azul"]> = {
  concluido: ["Concluído", "verde"],
  processando: ["Processando", "azul"],
  pronto: ["Pronto para enviar", "azul"],
  erro: ["Erro", "vermelho"],
  pendente: ["Cadastro incompleto", "amarelo"],
  bloqueado: ["Aguardando fase anterior", "slate"],
  aguardando: ["Aguardando retorno", "slate"],
  sem_eventos: ["Sem eventos", "slate"],
};
const SITUACAO_EVT: Record<EventoFase["situacao"], [string, "slate" | "verde" | "amarelo" | "vermelho" | "azul"]> = {
  aceito: ["Aceito", "verde"], enviado: ["Enviado", "azul"], rejeitado: ["Rejeitado", "vermelho"], pendente: ["Pendente", "amarelo"], pronto: ["Pronto", "slate"],
};
const fmtDH = (d?: string | null) => (d ? new Date(d.endsWith("Z") || d.includes("+") ? d : d + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");

/** Trabalhista › Eventos e-Social: os 3 quadros de acompanhamento do envio ao e-Social (v0.15.0). */
export default function QuadrosEsocial({ comp, empresaId, aoMudar }: { comp: string; empresaId: number | null; aoMudar?: () => void }) {
  const avisar = useAviso();
  const [dados, setDados] = useState<Resp | null>(null);
  const [ocupado, setOcupado] = useState("");
  const [abertos, setAbertos] = useState<Set<string>>(new Set());
  const [marcadas, setMarcadas] = useState<Record<number, Set<number>>>({});
  const [resultado, setResultado] = useState<ResultadoEnvio | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const carregar = useCallback(async () => {
    const q = new URLSearchParams({ competencia: comp });
    if (empresaId) q.set("empresa_id", String(empresaId));
    try {
      setDados(await api.get<Resp>(`/api/trabalhista/fases?${q}`));
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  }, [comp, empresaId, avisar]);
  useEffect(() => { setDados(null); setMarcadas({}); carregar(); }, [carregar]);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const consultar = useCallback(async (silencioso = false) => {
    setOcupado("consultar");
    try {
      const ids = dados?.empresas.map((e) => e.empresa_id);
      const r = await api.post<{ lotes: number; processado: number; aguardando: number; erro: number; mensagens: string[] }>("/api/trabalhista/fases/consultar", { empresas: empresaId ? ids : null });
      if (!silencioso || r.processado || r.erro) {
        if (!r.lotes) avisar("ok", "Nenhum lote aguardando retorno do e-Social");
        else if (r.mensagens.length) avisar("erro", r.mensagens.join(" · "));
        else avisar("ok", `${r.processado} lote(s) processado(s)${r.aguardando ? `, ${r.aguardando} ainda em processamento no e-Social` : ""}`);
      }
      await carregar();
      aoMudar?.();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  }, [dados, empresaId, avisar, carregar, aoMudar]);

  const enviar = async (fase: number, empresas: number[]) => {
    if (!empresas.length) return;
    setOcupado(`enviar-${fase}-${empresas.length === 1 ? empresas[0] : "lote"}`);
    try {
      const r = await api.post<ResultadoEnvio>(`/api/trabalhista/fases/${fase}/enviar`, { competencia: comp, empresas });
      if (r.erros || r.resultados.length > 1) setResultado(r);
      else avisar("ok", r.resultados[0]?.mensagem ?? "Enviado");
      setMarcadas((m) => ({ ...m, [fase]: new Set() }));
      await carregar();
      aoMudar?.();
      // O e-Social processa o lote em alguns segundos: consulta o retorno sozinho
      if (r.enviados) {
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => consultar(true), 10000);
      }
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };

  const alternar = (chave: string) => setAbertos((s) => { const n = new Set(s); if (n.has(chave)) n.delete(chave); else n.add(chave); return n; });
  const marcar = (fase: number, id: number) => setMarcadas((m) => { const n = new Set(m[fase] ?? []); if (n.has(id)) n.delete(id); else n.add(id); return { ...m, [fase]: n }; });
  const processando = useMemo(() => dados?.empresas.some((e) => Object.values(e.fases).some((f) => f.status === "processando")) ?? false, [dados]);

  if (!dados) return <div className="flex justify-center py-10"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
        <span><span className="text-slate-500">Ambiente:</span> {dados.config.ambiente === 1 ? <Selo cor="verde">Produção</Selo> : <Selo cor="amarelo">Produção restrita (testes)</Selo>}</span>
        <span><span className="text-slate-500">Transmissor:</span> {dados.config.transmissor ? <b>{fmtCnpj(dados.config.transmissor)}</b> : <span className="text-rose-600">configure o certificado em Configurações › e-Social</span>}</span>
        <span className="ml-auto"><Botao variante="secundario" icone={<RefreshCw className="h-4 w-4" />} carregando={ocupado === "consultar"} onClick={() => consultar()}
          title="Busca no e-Social o retorno dos lotes enviados">{processando ? "Consultar retorno (há lotes processando)" : "Consultar retorno"}</Botao></span>
      </div>

      {dados.fases.map(({ fase, titulo, subtitulo, eventos }) => {
        const linhas = dados.empresas;
        const cont = linhas.reduce((acc, e) => { const st = e.fases[fase].status; acc[st] = (acc[st] ?? 0) + 1; return acc; }, {} as Record<string, number>);
        const sel = marcadas[fase] ?? new Set<number>();
        const enviaveis = linhas.filter((e) => e.fases[fase].pode_enviar).map((e) => e.empresa_id);
        return (
          <Cartao key={fase} semPadding titulo={titulo} subtitulo={`${subtitulo} · ${eventos.join(", ")}`}
            acoes={<div className="flex flex-wrap items-center gap-1.5">
              {(["concluido", "processando", "pronto", "erro", "pendente"] as StatusFase[]).filter((s) => cont[s]).map((s) => <Selo key={s} cor={STATUS[s][1]}>{cont[s]} {STATUS[s][0].toLowerCase()}</Selo>)}
              {linhas.length > 1 && <Botao className="ml-1 px-2.5! py-1! text-xs" icone={<Send className="h-3.5 w-3.5" />} disabled={!sel.size}
                carregando={ocupado === `enviar-${fase}-lote`} onClick={() => enviar(fase, [...sel])}>Enviar selecionadas ({sel.size})</Botao>}
            </div>}>
            {linhas.length === 0 ? <p className="px-5 py-4 text-sm text-slate-400">Nenhuma empresa nesta competência.</p> : (
              <table className="tabela">
                <thead><tr>
                  {linhas.length > 1 && <th className="w-8"><input type="checkbox" checked={!!enviaveis.length && enviaveis.every((id) => sel.has(id))}
                    onChange={(ev) => setMarcadas((m) => ({ ...m, [fase]: ev.target.checked ? new Set(enviaveis) : new Set() }))} /></th>}
                  <th className="w-16">Código</th><th className="w-[28%]">Empresa</th><th className="w-44">Status</th><th>Detalhe</th><th className="w-28" />
                </tr></thead>
                <tbody>
                  {linhas.map((e) => {
                    const f = e.fases[fase];
                    const chave = `${fase}-${e.empresa_id}`;
                    const aberto = abertos.has(chave) || f.status === "erro";
                    const [rot, cor] = STATUS[f.status];
                    const erros = f.eventos.filter((x) => x.situacao === "rejeitado");
                    return (
                      <Fragment key={chave}>
                        <tr className={f.status === "erro" ? "bg-rose-50/40" : ""}>
                          {linhas.length > 1 && <td><input type="checkbox" disabled={!enviaveis.includes(e.empresa_id)} checked={sel.has(e.empresa_id)} onChange={() => marcar(fase, e.empresa_id)} /></td>}
                          <td className="text-slate-500">{e.codigo || "—"}</td>
                          <td><button className="flex items-start gap-1 text-left" onClick={() => alternar(chave)}>
                            {aberto ? <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" /> : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />}
                            <span><span className="font-medium text-slate-800">{e.razao_social}</span><span className="block text-xs text-slate-400">{fmtCnpj(e.cnpj)}</span></span>
                          </button></td>
                          <td><span className="inline-flex items-center gap-1.5"><IconeStatus st={f.status} /><Selo cor={cor}>{rot}</Selo></span></td>
                          <td className="text-xs text-slate-600">
                            <p className={f.status === "erro" ? "font-medium text-rose-700" : ""}>{f.texto}</p>
                            {f.lote?.protocolo && <p className="text-slate-400">Protocolo {f.lote.protocolo} · enviado {fmtDH(f.lote.enviado_em)}{f.lote.consultado_em ? ` · consultado ${fmtDH(f.lote.consultado_em)}` : ""}</p>}
                            {!e.certificado_ok && ["pronto", "erro", "pendente"].includes(f.status) && <p className="text-rose-600">Sem certificado válido para transmitir</p>}
                          </td>
                          <td className="text-right">
                            {f.pode_enviar && (
                              <Botao variante={f.status === "pronto" ? "primario" : "secundario"} className="px-2.5! py-1! text-xs" icone={<Send className="h-3.5 w-3.5" />}
                                carregando={ocupado === `enviar-${fase}-${e.empresa_id}`} onClick={() => enviar(fase, [e.empresa_id])}>{f.status === "erro" ? "Reenviar" : "Enviar"}</Botao>
                            )}
                          </td>
                        </tr>
                        {aberto && (
                          <tr><td colSpan={linhas.length > 1 ? 6 : 5} className="bg-slate-50/70 px-5 py-3">
                            {f.lote && f.lote.situacao === "erro" && erros.length === 0 && (
                              <CaixaErro titulo={`Lote recusado${f.lote.cd_resposta ? ` (${f.lote.cd_resposta})` : ""}`} texto={f.lote.desc_resposta} ocorrencias={f.lote.ocorrencias} />
                            )}
                            {f.lote?.erro_consulta && f.lote.situacao === "enviado" && (
                              <CaixaErro titulo={`Falha ao consultar o retorno do lote ${f.lote.protocolo ?? ""}`} texto={`${f.lote.erro_consulta} Os eventos foram recebidos pelo e-Social; use "Consultar retorno" de novo.`} ocorrencias={[]} />
                            )}
                            {f.eventos.length === 0 ? <p className="text-xs text-slate-400">{f.texto}</p> : (
                              <ul className="space-y-2">
                                {f.eventos.map((x) => (
                                  <li key={`${x.tipo}|${x.referencia}`} className="text-xs">
                                    <div className="flex flex-wrap items-center gap-2">
                                      <Selo cor="azul">{x.tipo}</Selo>
                                      <span className="text-slate-700">{x.descricao}</span>
                                      <Selo cor={SITUACAO_EVT[x.situacao][1]}>{x.importado ? "Já no e-Social" : SITUACAO_EVT[x.situacao][0]}</Selo>
                                      {x.recibo && <span className="text-slate-400">Recibo {x.recibo}</span>}
                                    </div>
                                    {x.situacao === "rejeitado" && <CaixaErro titulo={`Erro no e-Social${x.cd_resposta ? ` (${x.cd_resposta})` : ""}`} texto={x.erro} ocorrencias={x.ocorrencias} />}
                                    {x.pendencias.length > 0 && (
                                      <div className="mt-1 flex gap-1.5 text-amber-700"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /><ul>{x.pendencias.map((p) => <li key={p}>{p}</li>)}</ul></div>
                                    )}
                                  </li>
                                ))}
                              </ul>
                            )}
                          </td></tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Cartao>
        );
      })}

      <Modal aberto={!!resultado} titulo={resultado ? `Envio ao e-Social: ${resultado.enviados} empresa(s) enviada(s), ${resultado.erros} com erro` : ""} onFechar={() => setResultado(null)} largura="max-w-2xl">
        <ul className="max-h-96 space-y-2 overflow-y-auto text-sm">
          {resultado?.resultados.map((r) => (
            <li key={r.empresa_id} className={`rounded-lg border px-3 py-2 ${r.ok ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-rose-200 bg-rose-50 text-rose-800"}`}>
              <b>{r.razao_social}</b>: {r.mensagem}
            </li>
          ))}
        </ul>
        <div className="mt-6 flex justify-end"><Botao onClick={() => setResultado(null)}>Fechar</Botao></div>
      </Modal>
    </div>
  );
}

function IconeStatus({ st }: { st: StatusFase }) {
  if (st === "concluido") return <CheckCircle2 className="h-4 w-4 text-emerald-500" />;
  if (st === "erro") return <CircleX className="h-4 w-4 text-rose-500" />;
  if (st === "processando" || st === "aguardando") return <Clock className="h-4 w-4 text-marca-500" />;
  if (st === "pendente") return <AlertTriangle className="h-4 w-4 text-amber-500" />;
  if (st === "bloqueado") return <Lock className="h-4 w-4 text-slate-400" />;
  if (st === "sem_eventos") return <MinusCircle className="h-4 w-4 text-slate-300" />;
  return <Send className="h-4 w-4 text-marca-500" />;
}

function CaixaErro({ titulo, texto, ocorrencias }: { titulo: string; texto: string | null; ocorrencias: Ocorrencia[] }) {
  return (
    <div className="mt-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-rose-800">
      <p className="flex items-center gap-1.5 font-semibold"><CircleX className="h-3.5 w-3.5" />{titulo}</p>
      {texto && <p className="mt-0.5">{texto}</p>}
      {ocorrencias.length > 0 && (
        <ul className="mt-1 space-y-1">
          {ocorrencias.map((o, i) => (
            <li key={i}><b>{o.tipo}{o.codigo ? ` ${o.codigo}` : ""}:</b> {o.descricao}{o.localizacao && <span className="block font-mono text-[11px] text-rose-600/80">{o.localizacao}</span>}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
