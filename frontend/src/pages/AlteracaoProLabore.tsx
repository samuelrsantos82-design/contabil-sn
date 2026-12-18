import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, FilePen, History, Loader2, Pencil, Search, Send, Trash2 } from "lucide-react";
import { api, brl, compararCodigo, fmtCnpj, fmtCpf } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { SeloEsocial, STATUS_ESOCIAL, Situacao, StatusEvento } from "../components/StatusEsocial";

type Alteracao = { id: number; data: string; valor_anterior: string; valor_novo: string; criado_em: string | null; status: StatusEvento & { xml_id?: number | null } };
type Linha = {
  empresa_id: number; codigo: string | null; razao_social: string; cnpj: string; socio_id: number; socio: string; cpf: string | null;
  valor: string | null; inicio: string | null; s2300: Situacao; alteracoes: Alteracao[];
};
type ResultadoEnvio = { enviados: number; erros: number; resultados: { empresa_id: number; razao_social: string; ok: boolean; mensagem: string }[] };
type Criacao = { criadas: { id: number; socio: string; empresa_id: number }[]; erros: string[] };

const fmtDia = (d?: string | null) => (d ? new Date(d + "T12:00:00").toLocaleDateString("pt-BR") : "—");
const paraNumero = (v: string) => (v.trim() === "" ? null : Number(v.replace(/\./g, "").replace(",", ".")));
const PENDENTE = (a: Alteracao) => a.status.situacao === "pronto" || a.status.situacao === "rejeitado";

/** Trabalhista › Alteração Pró-labore: novo valor a partir de uma data (S-2306), um sócio ou vários de uma vez. */
export default function AlteracaoProLabore() {
  const { empresa, todas, naSelecao } = useApp();
  const avisar = useAviso();
  const [linhas, setLinhas] = useState<Linha[] | null>(null);
  const [busca, setBusca] = useState("");
  const [minimo, setMinimo] = useState("");
  const [maximo, setMaximo] = useState("");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [alterar, setAlterar] = useState<Linha[] | null>(null);
  const [historico, setHistorico] = useState<Linha | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [consultando, setConsultando] = useState(false);
  const [resultado, setResultado] = useState<ResultadoEnvio | null>(null);
  const [criacao, setCriacao] = useState<Criacao | null>(null);

  const carregar = useCallback(async () => {
    const r = await api.get<{ linhas: Linha[] }>("/api/trabalhista/pro-labore/alteracoes");
    setLinhas(r.linhas);
    setHistorico((h) => (h ? r.linhas.find((l) => l.socio_id === h.socio_id) ?? null : null));
  }, []);
  useEffect(() => { carregar().catch((e) => avisar("erro", (e as Error).message)); }, [carregar, avisar]);

  const vMin = paraNumero(minimo);
  const vMax = paraNumero(maximo);
  const visiveis = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (linhas ?? [])
      .filter((l) => naSelecao(l.empresa_id))
      .filter((l) => !t || `${l.codigo ?? ""} ${l.razao_social} ${l.socio}`.toLowerCase().includes(t) || (dig.length >= 3 && (l.cnpj.includes(dig) || (l.cpf ?? "").includes(dig))))
      .filter((l) => {
        if (vMin === null && vMax === null) return true;
        const v = Number(l.valor ?? 0);
        return (vMin === null || isNaN(vMin) || v >= vMin) && (vMax === null || isNaN(vMax) || v <= vMax);
      })
      .sort(compararCodigo);
  }, [linhas, busca, vMin, vMax, todas, empresa, naSelecao]);

  const alternar = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const todosMarcados = visiveis.length > 0 && visiveis.every((l) => sel.has(l.socio_id));
  const marcarTodos = () => setSel((s) => {
    const n = new Set(s);
    if (todosMarcados) visiveis.forEach((l) => n.delete(l.socio_id)); else visiveis.forEach((l) => n.add(l.socio_id));
    return n;
  });
  const escolhidas = visiveis.filter((l) => sel.has(l.socio_id));
  const aEnviar = escolhidas.flatMap((l) => l.alteracoes.filter(PENDENTE).map((a) => a.id));
  const empresasEscolhidas = [...new Set(escolhidas.map((l) => l.empresa_id))];

  const enviar = async (ids: number[]) => {
    setEnviando(true);
    try {
      setResultado(await api.post<ResultadoEnvio>("/api/trabalhista/pro-labore/alteracoes/enviar", { ids }));
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  const consultar = async () => {
    setConsultando(true);
    try {
      const r = await api.post<{ lotes: number; processado: number; aguardando: number; mensagens: string[] }>(
        "/api/trabalhista/fases/consultar", { empresas: empresasEscolhidas.length ? empresasEscolhidas : null });
      if (!r.lotes) avisar("ok", "Nenhum lote aguardando retorno do e-Social");
      else if (r.mensagens.length) avisar("erro", r.mensagens.join(" · "));
      else avisar("ok", `${r.processado} lote(s) processado(s)${r.aguardando ? `, ${r.aguardando} ainda em processamento` : ""}`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  const excluir = async (a: Alteracao) => {
    try {
      await api.del(`/api/trabalhista/pro-labore/alteracoes/${a.id}`);
      avisar("ok", "Alteração excluída; o valor anterior voltou ao cadastro");
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const contagem = useMemo(() => {
    const c: Partial<Record<Situacao, number>> = {};
    for (const l of visiveis) if (l.alteracoes[0]) c[l.alteracoes[0].status.situacao] = (c[l.alteracoes[0].status.situacao] ?? 0) + 1;
    return c;
  }, [visiveis]);

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Alteração Pró-labore"
        subtitulo="Altere o valor do pró-labore a partir de uma data e envie a alteração ao e-Social (S-2306). Marque vários sócios, de várias empresas, para alterar em lote."
        acoes={<>
          <Botao variante="secundario" carregando={consultando} onClick={consultar} title="Consulta o retorno dos S-2306 enviados">Consultar retornos</Botao>
          <Botao variante="secundario" icone={<Send className="h-4 w-4" />} carregando={enviando} disabled={!aEnviar.length} onClick={() => enviar(aEnviar)}
            title={aEnviar.length ? "Envia ao e-Social as alterações ainda não enviadas dos sócios marcados" : "Marque sócios com alteração não enviada"}>
            {aEnviar.length ? `Enviar ao e-Social (${aEnviar.length})` : "Enviar ao e-Social"}
          </Botao>
          <Botao icone={<FilePen className="h-4 w-4" />} disabled={!escolhidas.length} onClick={() => setAlterar(escolhidas)}
            title={escolhidas.length ? "Novo valor para todos os sócios marcados" : "Marque os sócios para alterar em lote"}>
            {escolhidas.length ? `Alterar em lote (${escolhidas.length})` : "Alterar em lote"}
          </Botao>
        </>} />

      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <Search className="h-4 w-4 text-slate-400" />
          <input className="min-w-56 flex-1 bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" placeholder="Buscar código, empresa, sócio, CNPJ ou CPF"
            value={busca} onChange={(e) => setBusca(e.target.value)} />
          <div className="flex items-center gap-2 whitespace-nowrap text-sm text-slate-500">
            <span>Pró-labore de</span>
            <div className="w-28"><input className="input py-1 text-right" inputMode="decimal" placeholder="mínimo" value={minimo} onChange={(e) => setMinimo(e.target.value)} /></div>
            <span>até</span>
            <div className="w-28"><input className="input py-1 text-right" inputMode="decimal" placeholder="máximo" value={maximo} onChange={(e) => setMaximo(e.target.value)} /></div>
            {(minimo || maximo) && <button className="text-xs text-marca-600 hover:underline" onClick={() => { setMinimo(""); setMaximo(""); }}>limpar</button>}
          </div>
          {(Object.keys(STATUS_ESOCIAL) as Situacao[]).filter((k) => contagem[k]).map((k) => (
            <Selo key={k} cor={STATUS_ESOCIAL[k][1]}>{STATUS_ESOCIAL[k][0]}: {contagem[k]}</Selo>
          ))}
        </div>
        {linhas === null ? <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
          : visiveis.length === 0 ? <Vazio icone={<FilePen className="h-6 w-6" />} titulo="Nenhum sócio" texto="Só aparecem os sócios com pró-labore (Cadastro Pró-labore) das empresas do filtro e na faixa de valor escolhida." />
          : (
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr>
                  <th className="w-10"><input type="checkbox" checked={todosMarcados} onChange={marcarTodos} title="Marcar todos os sócios da lista" /></th>
                  <th>Empresa</th><th>Sócio</th><th className="text-right">Pró-labore atual</th><th>Última alteração</th><th>Status S-2306</th><th className="w-24" />
                </tr></thead>
                <tbody>
                  {visiveis.map((l) => {
                    const ult = l.alteracoes[0];
                    return (
                      <tr key={l.socio_id} className={sel.has(l.socio_id) ? "bg-marca-50/40" : ""}>
                        <td><input type="checkbox" checked={sel.has(l.socio_id)} onChange={() => alternar(l.socio_id)} /></td>
                        <td className="min-w-48"><div className="font-medium"><span className="mr-1 font-mono text-xs text-slate-400">{l.codigo}</span>{l.razao_social}</div>
                          <div className="text-xs tabular-nums text-slate-400">{fmtCnpj(l.cnpj)}</div></td>
                        <td><div className="font-medium">{l.socio}</div><div className="text-xs tabular-nums text-slate-400">{fmtCpf(l.cpf)}</div></td>
                        <td className="text-right font-medium tabular-nums">{l.valor ? brl(l.valor) : "—"}</td>
                        <td className="whitespace-nowrap text-sm">{ult ? <>
                          <div>a partir de <b>{fmtDia(ult.data)}</b></div>
                          <div className="text-xs tabular-nums text-slate-500">{brl(ult.valor_anterior)} → {brl(ult.valor_novo)}</div>
                        </> : <span className="text-slate-400">Nenhuma</span>}</td>
                        <td>{ult ? <SeloEsocial st={ult.status} />
                          : <span className="text-xs text-slate-400">{l.s2300 === "aceito" ? "Sem alteração" : "S-2300 não aceito"}</span>}</td>
                        <td className="whitespace-nowrap pr-4 text-right">
                          <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600" title="Alterar pró-labore" onClick={() => setAlterar([l])}><Pencil className="h-4 w-4" /></button>
                          <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600 disabled:opacity-30" title="Histórico e envio" disabled={!l.alteracoes.length}
                            onClick={() => setHistorico(l)}><History className="h-4 w-4" /></button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
      </Cartao>
      <p className="mt-3 text-xs text-slate-400">O S-2306 só pode ser enviado depois que o S-2300 do sócio foi aceito. Os meses antes da data da alteração continuam calculados com o valor anterior no Cálculo Folha.</p>

      {alterar && <FormAlterar socios={alterar} onFechar={() => setAlterar(null)}
        onFeito={async (r) => { setAlterar(null); setCriacao(r); await carregar(); }} />}

      <Modal aberto={!!criacao} titulo="Alteração do pró-labore" onFechar={() => setCriacao(null)} largura="max-w-2xl">
        {criacao && (
          <div className="space-y-2 text-sm">
            {criacao.criadas.length > 0 && (
              <div className="flex gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-800">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <div><b>{criacao.criadas.length} sócio(s) alterado(s)</b>: {criacao.criadas.map((c) => c.socio).join(", ")}.</div>
              </div>
            )}
            {criacao.erros.map((e) => (
              <div key={e} className="flex gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-rose-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{e}</div>
            ))}
            <div className="flex justify-end gap-2 pt-1">
              <Botao variante="secundario" onClick={() => setCriacao(null)}>Fechar</Botao>
              {criacao.criadas.length > 0 && (
                <Botao icone={<Send className="h-4 w-4" />} carregando={enviando}
                  onClick={async () => { const ids = criacao.criadas.map((c) => c.id); setCriacao(null); await enviar(ids); }}>Enviar ao e-Social agora</Botao>
              )}
            </div>
          </div>
        )}
      </Modal>

      <Modal aberto={!!historico} titulo={`Alterações de ${historico?.socio ?? ""}`} onFechar={() => setHistorico(null)} largura="max-w-3xl">
        {historico && (
          <>
            <p className="mb-3 text-sm text-slate-500">{historico.codigo} · {historico.razao_social}</p>
            <table className="tabela">
              <thead><tr><th>A partir de</th><th className="text-right">Anterior</th><th className="text-right">Novo</th><th>Status S-2306</th><th>Recibo</th><th className="w-24" /></tr></thead>
              <tbody>
                {historico.alteracoes.map((a, i) => (
                  <tr key={a.id}>
                    <td className="tabular-nums">{fmtDia(a.data)}</td>
                    <td className="text-right tabular-nums">{brl(a.valor_anterior)}</td>
                    <td className="text-right font-medium tabular-nums">{brl(a.valor_novo)}</td>
                    <td><SeloEsocial st={a.status} /></td>
                    <td className="font-mono text-[11px] text-slate-500">{a.status.recibo ?? "—"}</td>
                    <td className="whitespace-nowrap text-right">
                      {PENDENTE(a) && <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600" title={a.status.situacao === "rejeitado" ? "Enviar novamente" : "Enviar ao e-Social"}
                        onClick={() => enviar([a.id])}><Send className="h-4 w-4" /></button>}
                      {PENDENTE(a) && i === 0 && <button className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600" title="Excluir alteração (volta o valor anterior)"
                        onClick={() => excluir(a)}><Trash2 className="h-4 w-4" /></button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-5 flex justify-end"><Botao variante="secundario" onClick={() => setHistorico(null)}>Fechar</Botao></div>
          </>
        )}
      </Modal>

      <Modal aberto={!!resultado} titulo="Envio do S-2306" onFechar={() => setResultado(null)} largura="max-w-2xl">
        {resultado && (
          <div className="space-y-2">
            {resultado.resultados.map((r) => (
              <div key={r.empresa_id} className={`flex gap-2 rounded-xl border px-3 py-2 text-sm ${r.ok ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-rose-200 bg-rose-50 text-rose-700"}`}>
                {r.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />}
                <div><b>{r.razao_social}</b><div>{r.mensagem}</div></div>
              </div>
            ))}
            <div className="flex justify-end pt-1"><Botao onClick={() => setResultado(null)}>Fechar</Botao></div>
          </div>
        )}
      </Modal>
    </>
  );
}

function FormAlterar({ socios, onFechar, onFeito }: { socios: Linha[]; onFechar: () => void; onFeito: (r: Criacao) => void }) {
  const hoje = new Date();
  const prox = new Date(hoje.getFullYear(), hoje.getMonth() + 1, 1);
  const [valor, setValor] = useState("");
  const [data, setData] = useState(`${prox.getFullYear()}-${String(prox.getMonth() + 1).padStart(2, "0")}-01`);
  const [erro, setErro] = useState("");
  const [salvando, setSalvando] = useState(false);
  const um = socios.length === 1 ? socios[0] : null;

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    const v = paraNumero(valor);
    if (v === null || isNaN(v) || v <= 0) { setErro("Informe o novo valor do pró-labore"); return; }
    setSalvando(true);
    setErro("");
    try {
      onFeito(await api.post<Criacao>("/api/trabalhista/pro-labore/alteracoes", { socio_ids: socios.map((s) => s.socio_id), valor: v.toFixed(2), data }));
    } catch (ex) {
      setErro((ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  return (
    <Modal aberto titulo={um ? `Alterar pró-labore de ${um.socio}` : `Alterar pró-labore de ${socios.length} sócios`} onFechar={onFechar} largura="max-w-xl">
      <form onSubmit={salvar} className="space-y-4">
        {um ? (
          <p className="text-sm text-slate-600">{um.codigo} · {um.razao_social}. Valor atual: <b>{um.valor ? brl(um.valor) : "—"}</b>.</p>
        ) : (
          <div className="max-h-40 overflow-y-auto rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            {socios.map((s) => <div key={s.socio_id} className="flex justify-between gap-3"><span>{s.codigo} · {s.socio}</span><span className="tabular-nums">{s.valor ? brl(s.valor) : "—"}</span></div>)}
          </div>
        )}
        <div className="grid grid-cols-2 gap-4">
          <Campo rotulo="Novo valor do pró-labore"><input className="input text-right" inputMode="decimal" autoFocus placeholder="0,00" value={valor} onChange={(e) => setValor(e.target.value)} /></Campo>
          <Campo rotulo="A partir de" dica="dtAlteracao do S-2306"><input type="date" className="input" required value={data} onChange={(e) => setData(e.target.value)} /></Campo>
        </div>
        {erro && <p className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">{erro}</p>}
        <div className="flex justify-end gap-2">
          <Botao type="button" variante="secundario" onClick={onFechar}>Cancelar</Botao>
          <Botao type="submit" carregando={salvando}>Salvar alteração</Botao>
        </div>
      </form>
    </Modal>
  );
}
