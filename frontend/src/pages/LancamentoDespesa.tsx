import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, Paperclip, Pencil, Plus, Repeat, ReceiptText, Trash2 } from "lucide-react";
import { api, ApiError, brl, compararCodigo, fmtCompLongo } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { ContaRef, rotuloConta, SeletorConta, useContas } from "../components/Contas";

/** v0.22.0: Contábil > Lançamento Despesa. Despesas sem nota nem guia e lançamentos livres. */
type Despesa = {
  id: number; empresa_id: number; tipo: "despesa" | "livre"; data: string; modelo: string | null; historico: string; valor: string;
  data_pagamento: string | null; recorrente: boolean; anexo_nome: string | null; conta: ContaRef | null; conta_credito: ContaRef | null;
  situacao: "paga" | "a_pagar" | "livre";
};
type Modelo = { modelo: string; conta: ContaRef | null };
type Situacao = "paga" | "a_pagar" | "paga_depois";
type Form = {
  id?: number; empresa_id: number | null; tipo: "despesa" | "livre"; modelo: string; data: string; valor: string; historico: string;
  conta_id: number | null; conta_credito_id: number | null; situacao: Situacao; data_pagamento: string; recorrente: boolean;
  anexo: File | null; anexo_nome: string | null; remover_anexo: boolean;
};

const dia = (d?: string | null) => (d ? new Date(d + "T12:00:00").toLocaleDateString("pt-BR") : "—");
const hoje = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

export default function LancamentoDespesa() {
  const { empresasSel, todasEmpresas } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [lista, setLista] = useState<Despesa[] | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [modelos, setModelos] = useState<Modelo[]>([]);
  const [salvando, setSalvando] = useState(false);
  const [remover, setRemover] = useState<Despesa | null>(null);
  const [baixa, setBaixa] = useState<{ d: Despesa; data: string } | null>(null);
  const [repetindo, setRepetindo] = useState(false);

  const empresaForm = todasEmpresas.find((e) => e.id === form?.empresa_id);
  const planoForm = empresaForm?.plano_contas_id ?? null;
  const contas = useContas(planoForm);

  const carregar = useCallback(async () => {
    const ids = empresasSel.map((e) => e.id).join(",");
    setLista(ids ? await api.get<Despesa[]>(`/api/contabil/despesas?competencia=${comp}&empresa_ids=${ids}`) : []);
  }, [comp, empresasSel]);
  useEffect(() => { setLista(null); carregar().catch((e) => avisar("erro", e.message)); }, [carregar, avisar]);
  useEffect(() => {
    if (planoForm) api.get<Modelo[]>(`/api/contabil/despesas/modelos/${planoForm}`).then(setModelos).catch(() => setModelos([]));
  }, [planoForm]);

  const nome = (id: number) => { const e = todasEmpresas.find((x) => x.id === id); return e ? `${e.codigo ? e.codigo + " · " : ""}${e.razao_social}` : ""; };
  const ordenadas = useMemo(() => [...(lista ?? [])].sort((a, b) => a.data.localeCompare(b.data) || a.id - b.id), [lista]);
  const total = ordenadas.filter((d) => d.tipo === "despesa").reduce((s, d) => s + Number(d.valor), 0);
  const aPagar = ordenadas.filter((d) => d.situacao === "a_pagar").reduce((s, d) => s + Number(d.valor), 0);

  const nova = (tipo: "despesa" | "livre") => {
    const dataPadrao = hoje().startsWith(comp) ? hoje() : `${comp}-01`;
    setForm({ empresa_id: empresasSel.length === 1 ? empresasSel[0].id : null, tipo, modelo: "", data: dataPadrao, valor: "", historico: "",
      conta_id: null, conta_credito_id: null, situacao: "paga", data_pagamento: "", recorrente: false, anexo: null, anexo_nome: null, remover_anexo: false });
  };
  const editar = (d: Despesa) => setForm({
    id: d.id, empresa_id: d.empresa_id, tipo: d.tipo, modelo: d.modelo ?? "", data: d.data, valor: d.valor.replace(".", ","), historico: d.historico,
    conta_id: d.conta?.id ?? null, conta_credito_id: d.conta_credito?.id ?? null,
    situacao: d.situacao === "a_pagar" ? "a_pagar" : d.data_pagamento && d.data_pagamento !== d.data ? "paga_depois" : "paga",
    data_pagamento: d.data_pagamento ?? "", recorrente: d.recorrente, anexo: null, anexo_nome: d.anexo_nome, remover_anexo: false,
  });

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    if (!form.empresa_id) { avisar("erro", "Escolha a empresa"); return; }
    if (!form.conta_id) { avisar("erro", form.tipo === "livre" ? "Escolha a conta de débito" : "Escolha a conta da despesa"); return; }
    const fd = new FormData();
    fd.append("empresa_id", String(form.empresa_id));
    fd.append("tipo", form.tipo);
    fd.append("data", form.data);
    fd.append("valor", form.valor);
    fd.append("historico", form.historico);
    fd.append("conta_id", String(form.conta_id));
    if (form.modelo) fd.append("modelo", form.modelo);
    if (form.tipo === "livre" && form.conta_credito_id) fd.append("conta_credito_id", String(form.conta_credito_id));
    if (form.tipo === "despesa") {
      const pag = form.situacao === "paga" ? form.data : form.situacao === "paga_depois" ? form.data_pagamento : "";
      if (pag) fd.append("data_pagamento", pag);
      fd.append("recorrente", String(form.recorrente));
    }
    if (form.anexo) fd.append("anexo", form.anexo);
    if (form.remover_anexo) fd.append("remover_anexo", "true");
    setSalvando(true);
    try {
      if (form.id) await api.put(`/api/contabil/despesas/${form.id}`, fd); else await api.post("/api/contabil/despesas", fd);
      avisar("ok", form.id ? "Lançamento alterado" : "Lançamento incluído");
      setForm(null);
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); } finally { setSalvando(false); }
  };

  const excluir = async () => {
    if (!remover) return;
    try { await api.del(`/api/contabil/despesas/${remover.id}`); setRemover(null); avisar("ok", "Lançamento excluído"); await carregar(); }
    catch (ex) { avisar("erro", (ex as Error).message); }
  };
  const baixar = async () => {
    if (!baixa) return;
    try { await api.post(`/api/contabil/despesas/${baixa.d.id}/baixar`, { data_pagamento: baixa.data }); setBaixa(null); avisar("ok", "Pagamento registrado"); await carregar(); }
    catch (ex) { avisar("erro", (ex as Error).message); }
  };
  const repetir = async () => {
    setRepetindo(true);
    try {
      const r = await api.post<{ criadas: number; erros: string[] }>("/api/contabil/despesas/repetir", { competencia: comp, empresa_ids: empresasSel.map((e) => e.id) });
      avisar(r.erros.length ? "erro" : "ok", r.criadas ? `${r.criadas} despesas recorrentes copiadas do mês anterior` : "Nenhuma despesa recorrente nova no mês anterior");
      if (r.erros.length) avisar("erro", r.erros.join("; "));
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); } finally { setRepetindo(false); }
  };
  const abrirAnexo = async (d: Despesa) => {
    try {
      const r = await fetch(`/api/contabil/despesas/${d.id}/anexo`, { credentials: "include" });
      if (!r.ok) throw new ApiError(r.statusText, r.status);
      window.open(URL.createObjectURL(await r.blob()), "_blank");
    } catch (ex) { avisar("erro", (ex as Error).message); }
  };

  const escolherModelo = (m: string) => {
    if (!form) return;
    const mo = modelos.find((x) => x.modelo === m);
    setForm({ ...form, modelo: m, conta_id: mo?.conta?.id ?? form.conta_id, historico: form.historico || m });
  };

  return (
    <div>
      <Cabecalho sobretitulo="Contábil" titulo="Lançamento Despesa"
        subtitulo={`Despesas sem nota nem guia (aluguel, energia, tarifas) e lançamentos livres · ${fmtCompLongo(comp)}`}
        acoes={<>
          <Botao variante="secundario" icone={<Repeat className="h-4 w-4" />} carregando={repetindo} onClick={repetir}>Repetir do mês anterior</Botao>
          <Botao variante="secundario" onClick={() => nova("livre")}>Lançamento livre</Botao>
          <Botao icone={<Plus className="h-4 w-4" />} onClick={() => nova("despesa")}>Nova despesa</Botao>
        </>} />

      <div className="mb-5 grid gap-3 sm:grid-cols-3">
        <Cartao><p className="text-sm text-slate-500">Despesas da competência</p><p className="text-2xl font-semibold tabular-nums">{brl(total)}</p></Cartao>
        <Cartao><p className="text-sm text-slate-500">A pagar</p><p className="text-2xl font-semibold tabular-nums">{brl(aPagar)}</p></Cartao>
        <Cartao><p className="text-sm text-slate-500">Lançamentos</p><p className="text-2xl font-semibold tabular-nums">{ordenadas.length}</p></Cartao>
      </div>

      <Cartao semPadding>
        {!lista ? <p className="p-5 text-sm text-slate-500">Carregando…</p> : !ordenadas.length ? (
          <Vazio icone={<ReceiptText className="h-6 w-6" />} titulo="Nenhum lançamento nesta competência"
            texto="Lance aqui o que não chega por nota fiscal nem por guia. Cada despesa já gera o lançamento contábil e aparece no Balancete."
            acao={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => nova("despesa")}>Nova despesa</Botao>} />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr>{empresasSel.length > 1 && <th>Empresa</th>}<th>Data</th><th>Histórico</th><th>Débito</th><th>Crédito</th><th className="text-right">Valor</th><th>Situação</th><th /></tr></thead>
              <tbody>{ordenadas.map((d) => (
                <tr key={d.id}>
                  {empresasSel.length > 1 && <td className="text-slate-600">{nome(d.empresa_id)}</td>}
                  <td className="whitespace-nowrap">{dia(d.data)}</td>
                  <td><p className="text-slate-700">{d.historico}</p>{d.recorrente && <p className="text-xs text-slate-400">Repete todo mês</p>}</td>
                  <td className="text-slate-600">{rotuloConta(d.conta)}</td>
                  <td className="text-slate-600">{d.tipo === "livre" ? rotuloConta(d.conta_credito) : d.situacao === "a_pagar" ? "Contas a pagar" : "Banco"}</td>
                  <td className="text-right font-medium tabular-nums">{brl(d.valor)}</td>
                  <td>{d.situacao === "paga" ? <Selo cor="verde">Paga {d.data_pagamento !== d.data ? dia(d.data_pagamento) : ""}</Selo>
                    : d.situacao === "a_pagar" ? <Selo cor="amarelo">A pagar</Selo> : <Selo cor="azul">Livre</Selo>}</td>
                  <td className="whitespace-nowrap text-right">
                    {d.situacao === "a_pagar" && <button className="rounded p-1 text-slate-400 hover:text-emerald-600" title="Registrar pagamento" onClick={() => setBaixa({ d, data: hoje() })}><CheckCircle2 className="h-4 w-4" /></button>}
                    {d.anexo_nome && <button className="rounded p-1 text-slate-400 hover:text-marca-600" title={d.anexo_nome} onClick={() => abrirAnexo(d)}><Paperclip className="h-4 w-4" /></button>}
                    <button className="rounded p-1 text-slate-400 hover:text-marca-600" title="Alterar" onClick={() => editar(d)}><Pencil className="h-4 w-4" /></button>
                    <button className="rounded p-1 text-slate-400 hover:text-rose-600" title="Excluir" onClick={() => setRemover(d)}><Trash2 className="h-4 w-4" /></button>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Cartao>

      <Modal aberto={!!form} titulo={form?.id ? "Alterar lançamento" : form?.tipo === "livre" ? "Lançamento livre" : "Nova despesa"} onFechar={() => setForm(null)} largura="max-w-2xl">
        {form && (
          <form onSubmit={salvar} className="grid gap-4 sm:grid-cols-2">
            <Campo rotulo="Empresa">
              <select className="input" value={form.empresa_id ?? ""} disabled={!!form.id} onChange={(e) => setForm({ ...form, empresa_id: Number(e.target.value) || null, conta_id: null, conta_credito_id: null })}>
                <option value="">Escolha a empresa</option>
                {[...empresasSel].sort(compararCodigo).map((e) => <option key={e.id} value={e.id}>{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</option>)}
              </select>
            </Campo>
            {form.tipo === "despesa" ? (
              <Campo rotulo="Modelo">
                <select className="input" value={form.modelo} onChange={(e) => escolherModelo(e.target.value)}>
                  <option value="">Sem modelo</option>
                  {modelos.map((m) => <option key={m.modelo} value={m.modelo}>{m.modelo}</option>)}
                </select>
              </Campo>
            ) : <div className="hidden sm:block" />}
            {empresaForm && !planoForm && <p className="text-sm text-rose-600 sm:col-span-2">Esta empresa não tem plano de contas: escolha no cadastro da empresa.</p>}
            <Campo rotulo={form.tipo === "livre" ? "Conta de débito" : "Conta da despesa (débito)"}>
              <SeletorConta contas={contas} valor={form.conta_id} onChange={(c) => setForm({ ...form, conta_id: c })} />
            </Campo>
            {form.tipo === "livre" ? (
              <Campo rotulo="Conta de crédito"><SeletorConta contas={contas} valor={form.conta_credito_id} onChange={(c) => setForm({ ...form, conta_credito_id: c })} /></Campo>
            ) : (
              <Campo rotulo="Situação">
                <select className="input" value={form.situacao} onChange={(e) => setForm({ ...form, situacao: e.target.value as Situacao })}>
                  <option value="paga">Paga na data da despesa</option><option value="paga_depois">Paga em outra data</option><option value="a_pagar">A pagar</option>
                </select>
              </Campo>
            )}
            <Campo rotulo="Data (competência)"><input type="date" className="input" value={form.data} onChange={(e) => setForm({ ...form, data: e.target.value })} required /></Campo>
            <Campo rotulo="Valor (R$)"><input className="input" inputMode="decimal" value={form.valor} onChange={(e) => setForm({ ...form, valor: e.target.value })} placeholder="0,00" required /></Campo>
            {form.tipo === "despesa" && form.situacao === "paga_depois" && (
              <Campo rotulo="Data do pagamento"><input type="date" className="input" value={form.data_pagamento} onChange={(e) => setForm({ ...form, data_pagamento: e.target.value })} required /></Campo>
            )}
            <div className="sm:col-span-2"><Campo rotulo="Histórico"><input className="input" value={form.historico} onChange={(e) => setForm({ ...form, historico: e.target.value })} required /></Campo></div>
            <Campo rotulo="Comprovante (opcional, até 5 MB)">
              <input type="file" className="input" onChange={(e) => setForm({ ...form, anexo: e.target.files?.[0] ?? null })} />
              {form.anexo_nome && !form.anexo && (
                <label className="mt-1 flex items-center gap-2 text-xs text-slate-500"><input type="checkbox" checked={form.remover_anexo} onChange={(e) => setForm({ ...form, remover_anexo: e.target.checked })} />Remover {form.anexo_nome}</label>
              )}
            </Campo>
            {form.tipo === "despesa" && (
              <label className="flex items-center gap-2 self-end pb-2 text-sm text-slate-600">
                <input type="checkbox" className="h-4 w-4 accent-marca-600" checked={form.recorrente} onChange={(e) => setForm({ ...form, recorrente: e.target.checked })} />Repetir todo mês
              </label>
            )}
            <p className="text-xs text-slate-400 sm:col-span-2">
              {form.tipo === "livre" ? "Débito e crédito livres, para ajustes, empréstimos ou distribuição de lucros."
                : "Paga: credita o banco. A pagar: credita Contas a Pagar e depois o pagamento baixa. As contas do banco e de contas a pagar vêm da Configuração Contábil."}
            </p>
            <div className="flex justify-end gap-2 sm:col-span-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!remover} titulo="Excluir lançamento" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600">Excluir "{remover?.historico}" de {brl(remover?.valor)}? O lançamento contábil também sai.</p>
        <div className="mt-5 flex justify-end gap-2"><Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao><Botao variante="perigo" onClick={excluir}>Excluir</Botao></div>
      </Modal>

      <Modal aberto={!!baixa} titulo="Registrar pagamento" onFechar={() => setBaixa(null)}>
        {baixa && <>
          <p className="mb-3 text-sm text-slate-600">{baixa.d.historico}: {brl(baixa.d.valor)}</p>
          <Campo rotulo="Data do pagamento"><input type="date" className="input" value={baixa.data} onChange={(e) => setBaixa({ ...baixa, data: e.target.value })} /></Campo>
          <div className="mt-5 flex justify-end gap-2"><Botao variante="secundario" onClick={() => setBaixa(null)}>Cancelar</Botao><Botao onClick={baixar}>Registrar</Botao></div>
        </>}
      </Modal>
    </div>
  );
}
