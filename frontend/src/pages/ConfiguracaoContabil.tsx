import { FormEvent, useEffect, useMemo, useState } from "react";
import { Plus, Save, SlidersHorizontal, Trash2, Undo2 } from "lucide-react";
import { api, fmtCnpj, PlanoContas } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Selo, useAviso, Vazio } from "../components/ui";
import { ContaRef, limparCacheContas, rotuloConta, SeletorConta, useContas } from "../components/Contas";

/** v0.22.0: Contábil > Configuração Contábil. Uma regra (débito, crédito e histórico) por evento. */
type Evento = {
  evento: string; rotulo: string; grupo: string; nota: string; debito_fixo: boolean; excecao: boolean;
  debito: ContaRef | null; credito: ContaRef | null; historico: string;
};
type RegraDespesa = { id: number; empresa_id: number | null; documento: string | null; codigo_servico: string | null; conta: ContaRef | null };
type Receita = { id: number; codigo: string; descricao: string | null; conta: ContaRef | null };
type Config = {
  plano: { id: number; codigo: string; nome: string; empresas: number }; eventos: Evento[]; despesas: RegraDespesa[]; receitas: Receita[];
  contas_criadas: string[]; baixa_automatica: boolean; empresas_com_excecao: { id: number; codigo?: string | null; razao_social: string }[];
};
type Edicao = Record<string, { d: number | null; c: number | null; h: string }>;
type Aba = "regras" | "despesas" | "receitas" | "opcoes";

const ABAS: [Aba, string][] = [["regras", "Regras por evento"], ["despesas", "Despesas por fornecedor"], ["receitas", "Códigos de receita"], ["opcoes", "Opções"]];
const SEL = "config-contabil-plano";

export default function ConfiguracaoContabil() {
  const avisar = useAviso();
  const { todasEmpresas } = useApp();
  const [planos, setPlanos] = useState<PlanoContas[]>([]);
  const [pid, setPid] = useState<number | null>(() => Number(localStorage.getItem(SEL)) || null);
  const [empresaId, setEmpresaId] = useState<number | null>(null);
  const [cfg, setCfg] = useState<Config | null>(null);
  const [aba, setAba] = useState<Aba>("regras");
  const [ed, setEd] = useState<Edicao>({});
  const [salvando, setSalvando] = useState(false);
  const [novaDesp, setNovaDesp] = useState({ documento: "", codigo_servico: "", conta_id: null as number | null });
  const [novaRec, setNovaRec] = useState({ codigo: "", descricao: "", conta_id: null as number | null });
  const contas = useContas(pid);

  useEffect(() => {
    api.get<PlanoContas[]>("/api/planos-contas").then((l) => {
      setPlanos(l);
      setPid((p) => (p && l.some((x) => x.id === p) ? p : l[0]?.id ?? null));
    }).catch((e) => avisar("erro", e.message));
  }, [avisar]);

  const carregar = async () => {
    if (!pid) return;
    const c = await api.get<Config>(`/api/contabil/config/${pid}${empresaId ? `?empresa_id=${empresaId}` : ""}`);
    if (c.contas_criadas.length) { limparCacheContas(); avisar("ok", `Contas criadas no plano: ${c.contas_criadas.join(", ")}`); }
    setCfg(c);
    setEd(Object.fromEntries(c.eventos.map((e) => [e.evento, { d: e.debito?.id ?? null, c: e.credito?.id ?? null, h: e.historico }])));
  };
  useEffect(() => {
    if (pid) localStorage.setItem(SEL, String(pid));
    setCfg(null);
    carregar().catch((e) => avisar("erro", e.message));
  }, [pid, empresaId]); // eslint-disable-line react-hooks/exhaustive-deps

  const empresasDoPlano = useMemo(() => todasEmpresas.filter((e) => e.plano_contas_id === pid), [todasEmpresas, pid]);
  const grupos = useMemo(() => [...new Set((cfg?.eventos ?? []).map((e) => e.grupo))], [cfg]);
  const mudou = (e: Evento) => { const x = ed[e.evento]; return x && (x.d !== (e.debito?.id ?? null) || x.c !== (e.credito?.id ?? null) || x.h !== e.historico); };
  const alterados = (cfg?.eventos ?? []).filter(mudou);

  const salvarRegras = async () => {
    if (!pid || !cfg) return;
    setSalvando(true);
    try {
      await api.put(`/api/contabil/config/${pid}/regras`, alterados.map((e) => ({
        evento: e.evento, conta_debito_id: ed[e.evento].d, conta_credito_id: ed[e.evento].c, historico: ed[e.evento].h, empresa_id: empresaId,
      })));
      avisar("ok", empresaId ? "Exceções da empresa salvas" : "Regras do plano salvas");
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); } finally { setSalvando(false); }
  };

  const voltarAoPlano = async (ev: string) => {
    if (!pid || !empresaId) return;
    await api.del(`/api/contabil/config/${pid}/regras/${ev}/empresa/${empresaId}`).catch((e) => avisar("erro", e.message));
    await carregar();
  };

  const addDespesa = async (e: FormEvent) => {
    e.preventDefault();
    if (!pid) return;
    try {
      await api.post(`/api/contabil/config/${pid}/despesas`, { documento: novaDesp.documento || null, codigo_servico: novaDesp.codigo_servico || null, conta_id: novaDesp.conta_id, empresa_id: empresaId });
      setNovaDesp({ documento: "", codigo_servico: "", conta_id: null });
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); }
  };
  const addReceita = async (e: FormEvent) => {
    e.preventDefault();
    if (!pid) return;
    try {
      await api.post(`/api/contabil/config/${pid}/receitas`, novaRec);
      setNovaRec({ codigo: "", descricao: "", conta_id: null });
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); }
  };
  const remover = async (url: string) => { await api.del(url).catch((e) => avisar("erro", e.message)); await carregar(); };

  const nomeEmpresa = (id: number | null) => { const e = todasEmpresas.find((x) => x.id === id); return e ? `${e.codigo ? e.codigo + " · " : ""}${e.razao_social}` : "Todas do plano"; };

  return (
    <div>
      <Cabecalho sobretitulo="Contábil" titulo="Configuração Contábil"
        subtitulo="Conta de débito e de crédito de cada movimento. O Contabilizar competência do Balancete usa estas regras."
        acoes={aba === "regras" && <Botao icone={<Save className="h-4 w-4" />} carregando={salvando} disabled={!alterados.length} onClick={salvarRegras}>
          Salvar{alterados.length ? ` (${alterados.length})` : ""}</Botao>} />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Campo rotulo="Plano de contas">
          <select className="input" value={pid ?? ""} onChange={(e) => { setPid(Number(e.target.value)); setEmpresaId(null); }}>
            {planos.map((p) => <option key={p.id} value={p.id}>{p.codigo} · {p.nome} ({p.empresas} empresas)</option>)}
          </select>
        </Campo>
        <Campo rotulo="Aplicar a" dica={empresaId ? "Exceção: vale só para esta empresa; os eventos sem exceção seguem o plano." : "Regra do plano: vale para todas as empresas que usam este plano."}>
          <select className="input" value={empresaId ?? ""} onChange={(e) => setEmpresaId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Todas do plano</option>
            {empresasDoPlano.map((e) => <option key={e.id} value={e.id}>{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</option>)}
          </select>
        </Campo>
        {!!cfg?.empresas_com_excecao.length && (
          <div className="text-sm text-slate-500 lg:pt-6">Empresas com exceção: {cfg.empresas_com_excecao.map((e) => e.razao_social).join(", ")}</div>
        )}
      </div>

      <div className="mb-4 flex flex-wrap gap-1 border-b border-slate-200">
        {ABAS.map(([k, r]) => (
          <button key={k} onClick={() => setAba(k)}
            className={`-mb-px border-b-2 px-4 py-2.5 text-sm font-medium ${aba === k ? "border-marca-600 text-marca-700" : "border-transparent text-slate-500 hover:text-slate-700"}`}>{r}</button>
        ))}
      </div>

      {!cfg ? <Cartao><p className="text-sm text-slate-500">Carregando…</p></Cartao> : aba === "regras" ? (
        <div className="space-y-4">
          {grupos.map((g) => (
            <Cartao key={g} titulo={g} semPadding>
              <div className="overflow-x-auto">
                <table className="tabela">
                  <thead><tr><th className="w-[22%]">Evento</th><th className="w-[26%]">Débito</th><th className="w-[26%]">Crédito</th><th>Histórico padrão</th></tr></thead>
                  <tbody>
                    {cfg.eventos.filter((e) => e.grupo === g).map((e) => {
                      const x = ed[e.evento] ?? { d: null, c: null, h: "" };
                      const set = (p: Partial<typeof x>) => setEd((s) => ({ ...s, [e.evento]: { ...x, ...p } }));
                      return (
                        <tr key={e.evento} className={mudou(e) ? "bg-amber-50/60" : ""}>
                          <td>
                            <p className="font-medium text-slate-700">{e.rotulo}</p>
                            {e.nota && <p className="text-xs text-slate-400">{e.nota}</p>}
                            {empresaId && (e.excecao ? <span className="mt-1 inline-flex items-center gap-2"><Selo cor="azul">Exceção da empresa</Selo>
                              <button className="text-xs text-marca-600 hover:underline" onClick={() => voltarAoPlano(e.evento)}><Undo2 className="mr-0.5 inline h-3 w-3" />voltar ao plano</button></span>
                              : <Selo>Segue o plano</Selo>)}
                          </td>
                          <td>{e.debito_fixo ? <span className="text-sm text-slate-400">definido em outra aba</span>
                            : <SeletorConta contas={contas} valor={x.d} onChange={(d) => set({ d })} vazio="Sem conta" />}
                            {!e.debito_fixo && !x.d && <p className="mt-1 text-xs text-rose-600">Sem conta: o evento fica pendente</p>}</td>
                          <td><SeletorConta contas={contas} valor={x.c} onChange={(c) => set({ c })} vazio="Sem conta" />
                            {!x.c && <p className="mt-1 text-xs text-rose-600">Sem conta: o evento fica pendente</p>}</td>
                          <td><input className="input" value={x.h} onChange={(ev) => set({ h: ev.target.value })} /></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Cartao>
          ))}
          <p className="text-xs text-slate-400">No histórico: {"{numero}"} número da nota ou do documento, {"{nome}"} cliente, fornecedor ou sócio, {"{competencia}"} mês, {"{codigo}"} código de receita, {"{tipo}"} DAS ou DARF.</p>
        </div>
      ) : aba === "despesas" ? (
        <Cartao titulo="Conta de despesa das notas tomadas" subtitulo={`Primeiro pelo CNPJ/CPF do fornecedor, depois pelo código de serviço; sem regra, usa o evento "Nota tomada". ${empresaId ? "Nova regra vale só para " + nomeEmpresa(empresaId) + "." : ""}`} semPadding>
          <form onSubmit={addDespesa} className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-[1fr_1fr_2fr_auto] sm:items-end">
            <Campo rotulo="CNPJ/CPF do fornecedor"><input className="input" value={novaDesp.documento} onChange={(e) => setNovaDesp({ ...novaDesp, documento: e.target.value })} placeholder="00.000.000/0000-00" /></Campo>
            <Campo rotulo="ou código de serviço (cTribNac)"><input className="input" value={novaDesp.codigo_servico} onChange={(e) => setNovaDesp({ ...novaDesp, codigo_servico: e.target.value })} placeholder="010701" /></Campo>
            <Campo rotulo="Conta de despesa"><SeletorConta contas={contas} valor={novaDesp.conta_id} onChange={(c) => setNovaDesp({ ...novaDesp, conta_id: c })} /></Campo>
            <Botao type="submit" icone={<Plus className="h-4 w-4" />}>Incluir</Botao>
          </form>
          {cfg.despesas.length ? (
            <div className="overflow-x-auto"><table className="tabela">
              <thead><tr><th>Fornecedor ou serviço</th><th>Vale para</th><th>Conta de despesa</th><th /></tr></thead>
              <tbody>{cfg.despesas.map((r) => (
                <tr key={r.id}><td>{r.documento ? fmtCnpj(r.documento) : `cTribNac ${r.codigo_servico}`}</td><td>{nomeEmpresa(r.empresa_id)}</td><td>{rotuloConta(r.conta)}</td>
                  <td className="text-right"><button className="rounded p-1 text-slate-400 hover:text-rose-600" title="Excluir" onClick={() => remover(`/api/contabil/config/${pid}/despesas/${r.id}`)}><Trash2 className="h-4 w-4" /></button></td></tr>
              ))}</tbody></table></div>
          ) : <Vazio icone={<SlidersHorizontal className="h-6 w-6" />} titulo="Nenhuma regra por fornecedor" texto={`As notas tomadas vão para a conta do evento "Nota tomada".`} />}
        </Cartao>
      ) : aba === "receitas" ? (
        <Cartao titulo="Códigos de receita do DARF" subtitulo="Conta de passivo que o pagamento de cada código baixa (Pagamentos e-CAC). Confira os códigos com as guias reais dos clientes. O DAS sempre baixa o evento Pagamento do DAS." semPadding>
          <form onSubmit={addReceita} className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-[120px_2fr_2fr_auto] sm:items-end">
            <Campo rotulo="Código"><input className="input" value={novaRec.codigo} onChange={(e) => setNovaRec({ ...novaRec, codigo: e.target.value })} placeholder="1099" /></Campo>
            <Campo rotulo="Descrição"><input className="input" value={novaRec.descricao} onChange={(e) => setNovaRec({ ...novaRec, descricao: e.target.value })} /></Campo>
            <Campo rotulo="Conta a baixar"><SeletorConta contas={contas} valor={novaRec.conta_id} onChange={(c) => setNovaRec({ ...novaRec, conta_id: c })} /></Campo>
            <Botao type="submit" icone={<Plus className="h-4 w-4" />}>Salvar</Botao>
          </form>
          <div className="overflow-x-auto"><table className="tabela">
            <thead><tr><th>Código</th><th>Descrição</th><th>Conta a baixar</th><th /></tr></thead>
            <tbody>{cfg.receitas.map((r) => (
              <tr key={r.id}><td className="font-medium">{r.codigo}</td><td>{r.descricao}</td><td>{rotuloConta(r.conta)}</td>
                <td className="text-right"><button className="rounded p-1 text-slate-400 hover:text-rose-600" title="Excluir" onClick={() => remover(`/api/contabil/config/${pid}/receitas/${r.id}`)}><Trash2 className="h-4 w-4" /></button></td></tr>
            ))}</tbody></table></div>
          <p className="px-4 py-3 text-xs text-slate-500">Código sem regra: o pagamento fica pendente no Contabilizar, com aviso.</p>
        </Cartao>
      ) : (
        <Cartao titulo="Opções">
          <label className="flex items-start gap-3">
            <input type="checkbox" className="mt-1 h-4 w-4 accent-marca-600" checked={cfg.baixa_automatica}
              onChange={async (e) => { await api.put("/api/contabil/opcoes", { baixa_automatica: e.target.checked }).catch((x) => avisar("erro", x.message)); await carregar(); }} />
            <span><span className="font-medium text-slate-700">Baixa automática de clientes e fornecedores na data da nota</span>
              <span className="block text-sm text-slate-500">Lança o recebimento das notas emitidas e o pagamento das notas tomadas no mesmo dia da nota (pelo valor líquido do ISS retido). Vale para todas as empresas.</span></span>
          </label>
          <p className="mt-4 text-sm text-slate-500">Regime de competência. O DAS é lançado inteiro (com a CPP) em Tributos sobre Vendas, no último dia da competência.</p>
        </Cartao>
      )}
    </div>
  );
}
