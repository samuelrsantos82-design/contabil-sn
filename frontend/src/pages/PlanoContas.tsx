import { ChangeEvent, FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Copy, Download, FilePlus2, FileUp, ListTree, Loader2, Lock, Pencil, Plus, Search, Settings2, Trash2 } from "lucide-react";
import { api, ApiError, baixar, PlanoContas } from "../api";
import { Botao, Cabecalho, Campo, Cartao, MenuAcoes, Modal, Selo, useAviso, Vazio } from "../components/ui";

/** v0.21.0: Contábil > Plano de Contas. Vários planos (código e nome); cada empresa usa um. */
type Conta = {
  id: number; classificacao: string; codigo: number | null; nome: string; tipo: "S" | "A"; natureza: "D" | "C";
  nivel: number; lancamentos: number; subcontas: number;
};
type Detalhe = { plano: PlanoContas; proximo_codigo: number; contas: Conta[] };
type FormPlano = { id?: number; codigo: string; nome: string; copiar_de: string };
type FormConta = { id?: number; classificacao: string; codigo: string; nome: string; tipo: "S" | "A"; natureza: "D" | "C" };
type FormImportarNovo = { codigo: string; nome: string; arquivo: File | null };

const SELECIONADO = "plano-contas-selecionado";

export default function PlanoContasPagina() {
  const avisar = useAviso();
  const [planos, setPlanos] = useState<PlanoContas[] | null>(null);
  const [pid, setPid] = useState<number | null>(() => Number(localStorage.getItem(SELECIONADO)) || null);
  const [det, setDet] = useState<Detalhe | null>(null);
  const [busca, setBusca] = useState("");
  const [formPlano, setFormPlano] = useState<FormPlano | null>(null);
  const [formConta, setFormConta] = useState<FormConta | null>(null);
  const [novoImport, setNovoImport] = useState<FormImportarNovo | null>(null);
  const [removerConta, setRemoverConta] = useState<Conta | null>(null);
  const [removerPlano, setRemoverPlano] = useState(false);
  const [salvando, setSalvando] = useState(false);
  const [importando, setImportando] = useState(false);
  const arquivo = useRef<HTMLInputElement>(null);

  const carregarPlanos = async (escolher?: number) => {
    const l = await api.get<PlanoContas[]>("/api/planos-contas");
    setPlanos(l);
    const alvo = escolher ?? pid;
    const valido = l.find((p) => p.id === alvo) ? alvo : l[0]?.id ?? null;
    setPid(valido);
    if (valido === pid && valido) carregarContas(valido);
  };
  const carregarContas = (id: number) => api.get<Detalhe>(`/api/planos-contas/${id}/contas`).then(setDet).catch((e) => avisar("erro", e.message));

  useEffect(() => { carregarPlanos().catch((e) => avisar("erro", e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!pid) { setDet(null); return; }
    localStorage.setItem(SELECIONADO, String(pid));
    carregarContas(pid);
  }, [pid]); // eslint-disable-line react-hooks/exhaustive-deps

  const plano = planos?.find((p) => p.id === pid) ?? null;
  const recarregar = () => { carregarPlanos(); if (pid) carregarContas(pid); };

  const filtradas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    if (!t) return det?.contas ?? [];
    return (det?.contas ?? []).filter((c) => c.classificacao.startsWith(t) || String(c.codigo ?? "") === t || c.nome.toLowerCase().includes(t));
  }, [det, busca]);

  const salvarPlano = async (e: FormEvent) => {
    e.preventDefault();
    if (!formPlano) return;
    setSalvando(true);
    try {
      const corpo = { codigo: formPlano.codigo, nome: formPlano.nome, copiar_de: formPlano.copiar_de ? Number(formPlano.copiar_de) : null };
      const r = formPlano.id ? await api.put<PlanoContas>(`/api/planos-contas/${formPlano.id}`, corpo) : await api.post<PlanoContas>("/api/planos-contas", corpo);
      avisar("ok", formPlano.id ? "Plano de contas alterado" : `Plano ${r.codigo} criado${r.contas ? ` com ${r.contas} contas` : ""}`);
      setFormPlano(null);
      await carregarPlanos(r.id);
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const salvarConta = async (e: FormEvent) => {
    e.preventDefault();
    if (!formConta || !pid) return;
    setSalvando(true);
    try {
      const corpo = { classificacao: formConta.classificacao, codigo: formConta.codigo ? Number(formConta.codigo) : null, nome: formConta.nome, tipo: formConta.tipo, natureza: formConta.natureza };
      if (formConta.id) await api.put(`/api/planos-contas/${pid}/contas/${formConta.id}`, corpo);
      else await api.post(`/api/planos-contas/${pid}/contas`, corpo);
      avisar("ok", formConta.id ? "Conta alterada" : "Conta incluída");
      setFormConta(null);
      recarregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const excluirConta = async () => {
    if (!removerConta || !pid) return;
    try {
      await api.del(`/api/planos-contas/${pid}/contas/${removerConta.id}`);
      avisar("ok", "Conta excluída");
      setRemoverConta(null);
      recarregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const excluirPlano = async () => {
    if (!plano) return;
    try {
      await api.del(`/api/planos-contas/${plano.id}`);
      avisar("ok", "Plano de contas excluído");
      setRemoverPlano(false);
      await carregarPlanos();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const importarNoPlano = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f || !pid) return;
    setImportando(true);
    try {
      const fd = new FormData();
      fd.append("arquivo", f);
      const r = await api.post<{ lidas: number; novas: number; alteradas: number }>(`/api/planos-contas/${pid}/importar`, fd);
      avisar("ok", `${r.lidas} contas lidas: ${r.novas} novas e ${r.alteradas} alteradas.`);
      recarregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setImportando(false);
    }
  };

  const importarNovo = async (e: FormEvent) => {
    e.preventDefault();
    if (!novoImport?.arquivo) { avisar("erro", "Escolha a planilha"); return; }
    setSalvando(true);
    try {
      const fd = new FormData();
      fd.append("codigo", novoImport.codigo);
      fd.append("nome", novoImport.nome);
      fd.append("arquivo", novoImport.arquivo);
      const r = await api.post<{ novas: number; plano: PlanoContas }>("/api/planos-contas/importar-novo", fd);
      avisar("ok", `Plano ${r.plano.codigo} criado com ${r.novas} contas`);
      setNovoImport(null);
      await carregarPlanos(r.plano.id);
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const baixarExcel = () => {
    if (!plano) return;
    baixar(`/api/planos-contas/${plano.id}/excel`, `plano_de_contas_${plano.codigo}.xlsx`).catch((e: ApiError) => avisar("erro", e.message));
  };

  /** Próxima classificação livre abaixo de uma conta sintética (ex.: 1.1.1 -> 1.1.1.04). */
  const proximaSubconta = (pai: Conta) => {
    const filhas = (det?.contas ?? []).filter((c) => c.classificacao.startsWith(pai.classificacao + ".") && c.nivel === pai.nivel + 1);
    if (!filhas.length) return `${pai.classificacao}.01`;
    const ultima = filhas[filhas.length - 1].classificacao.split(".").pop()!;
    const n = String(Number(ultima) + 1).padStart(ultima.length, "0");
    return `${pai.classificacao}.${n}`;
  };

  const novaConta = (pai?: Conta) => setFormConta({
    classificacao: pai ? proximaSubconta(pai) : "", codigo: "", nome: "", tipo: "A", natureza: pai?.natureza ?? "D",
  });

  return (
    <>
      <Cabecalho sobretitulo="Contábil" titulo="Plano de Contas"
        subtitulo="Planos de contas do escritório. Cada empresa usa um plano, escolhido no cadastro da empresa (aba Empresa)."
        acoes={<>
          <input ref={arquivo} type="file" accept=".xlsx,.xlsm" className="hidden" onChange={importarNoPlano} />
          <MenuAcoes rotulo="Excel" icone={importando ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />} itens={[
            { rotulo: "Baixar Excel", icone: <Download />, dica: "Plano selecionado, com código reduzido, tipo e natureza", onClick: baixarExcel, desativado: !plano },
            { rotulo: "Importar Excel neste plano", icone: <FileUp />, dica: "Inclui contas novas e atualiza as existentes pela classificação", onClick: () => arquivo.current?.click(), desativado: !plano },
            { rotulo: "Importar Excel como novo plano", icone: <FilePlus2 />, dica: "Informe código e nome do plano novo", onClick: () => setNovoImport({ codigo: "", nome: "", arquivo: null }), separador: true },
          ]} />
          <Botao icone={<Plus className="h-4 w-4" />} onClick={() => setFormPlano({ codigo: "", nome: "", copiar_de: pid ? String(pid) : "" })}>Novo plano de contas</Botao>
        </>} />

      {planos && planos.length > 0 && (
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <div className="w-96"><Campo rotulo="Plano de contas">
            <select className="input" value={pid ?? ""} onChange={(e) => setPid(Number(e.target.value))}>
              {planos.map((p) => <option key={p.id} value={p.id}>{p.codigo} · {p.nome}</option>)}
            </select>
          </Campo></div>
          {plano && <>
            <div className="flex gap-2 pb-0.5 text-sm text-slate-500">
              <Selo>{plano.contas} contas</Selo>
              <Selo cor="azul">{plano.empresas} empresa(s)</Selo>
              {plano.lancamentos > 0 && <Selo cor="amarelo">{plano.lancamentos} lançamento(s)</Selo>}
            </div>
            <div className="ml-auto">
              <MenuAcoes rotulo="Plano" icone={<Settings2 className="h-4 w-4" />} itens={[
                { rotulo: "Alterar código e nome", icone: <Pencil />, onClick: () => setFormPlano({ id: plano.id, codigo: plano.codigo, nome: plano.nome, copiar_de: "" }) },
                { rotulo: "Duplicar plano", icone: <Copy />, dica: "Novo plano com as mesmas contas", onClick: () => setFormPlano({ codigo: "", nome: `${plano.nome} (cópia)`, copiar_de: String(plano.id) }) },
                { rotulo: "Excluir plano", icone: <Trash2 />, perigo: true, separador: true, onClick: () => setRemoverPlano(true),
                  desativado: plano.lancamentos > 0 || plano.empresas > 0,
                  dica: plano.lancamentos > 0 ? "Tem contas com lançamentos" : plano.empresas > 0 ? "Usado por empresas" : undefined },
              ]} />
            </div>
          </>}
        </div>
      )}

      <Cartao semPadding>
        {planos && planos.length === 0 ? (
          <Vazio icone={<ListTree className="h-6 w-6" />} titulo="Nenhum plano de contas"
            texto="Crie um plano informando código e nome, ou importe uma planilha do Excel."
            acao={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => setFormPlano({ codigo: "", nome: "", copiar_de: "" })}>Novo plano de contas</Botao>} />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-4">
              <div className="relative min-w-64 flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Buscar por classificação, código reduzido ou descrição" value={busca} onChange={(e) => setBusca(e.target.value)} />
              </div>
              <span className="text-sm text-slate-400">{filtradas.length} conta(s)</span>
              <Botao icone={<Plus className="h-4 w-4" />} onClick={() => novaConta()} disabled={!plano}>Nova conta</Botao>
            </div>
            {!det ? (
              <div className="flex justify-center py-16"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
            ) : filtradas.length === 0 ? (
              <Vazio icone={<ListTree className="h-6 w-6" />} titulo="Nenhuma conta encontrada" texto="Confira a busca ou inclua uma conta." />
            ) : (
              <div className="overflow-x-auto">
                <table className="tabela">
                  <thead>
                    <tr><th>Classificação</th><th className="text-right">Código reduzido</th><th>Descrição da conta</th><th>Tipo</th><th>Natureza</th><th className="text-right">Lançamentos</th><th /></tr>
                  </thead>
                  <tbody>
                    {filtradas.map((c) => {
                      const bloqueio = c.lancamentos > 0 ? "Conta com lançamentos não pode ser excluída" : c.subcontas > 0 ? "Exclua as subcontas antes" : "";
                      return (
                        <tr key={c.id} className={c.tipo === "S" ? "bg-slate-50/60" : ""}>
                          <td className="whitespace-nowrap font-mono text-slate-700">{c.classificacao}</td>
                          <td className="whitespace-nowrap text-right font-mono tabular-nums text-slate-500">{c.codigo ?? "—"}</td>
                          <td className={c.tipo === "S" ? "font-semibold text-slate-800" : "text-slate-700"} style={{ paddingLeft: `${0.75 + (c.nivel - 1) * 1.25}rem` }}>{c.nome}</td>
                          <td>{c.tipo === "S" ? <Selo>Sintética</Selo> : <Selo cor="verde">Analítica</Selo>}</td>
                          <td className="text-slate-600">{c.natureza === "D" ? "Devedora" : "Credora"}</td>
                          <td className="text-right tabular-nums text-slate-500">{c.lancamentos || ""}</td>
                          <td className="whitespace-nowrap text-right">
                            {c.tipo === "S" && <Botao variante="fantasma" title="Incluir subconta" icone={<Plus className="h-4 w-4" />} onClick={() => novaConta(c)} />}
                            <Botao variante="fantasma" title="Alterar" icone={<Pencil className="h-4 w-4" />}
                              onClick={() => setFormConta({ id: c.id, classificacao: c.classificacao, codigo: c.codigo ? String(c.codigo) : "", nome: c.nome, tipo: c.tipo, natureza: c.natureza })} />
                            <Botao variante="fantasma" title={bloqueio || "Excluir"} disabled={!!bloqueio}
                              icone={bloqueio ? <Lock className="h-4 w-4" /> : <Trash2 className="h-4 w-4" />} onClick={() => setRemoverConta(c)} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Cartao>

      <Modal aberto={!!formPlano} titulo={formPlano?.id ? "Alterar plano de contas" : "Novo plano de contas"} onFechar={() => setFormPlano(null)}>
        {formPlano && (
          <form onSubmit={salvarPlano} className="grid grid-cols-3 gap-4">
            <div className="col-span-1"><Campo rotulo="Código"><input className="input" value={formPlano.codigo} onChange={(e) => setFormPlano({ ...formPlano, codigo: e.target.value })} required maxLength={20} autoFocus /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Nome do plano de contas"><input className="input" value={formPlano.nome} onChange={(e) => setFormPlano({ ...formPlano, nome: e.target.value })} required minLength={2} /></Campo></div>
            {!formPlano.id && (
              <div className="col-span-3"><Campo rotulo="Contas iniciais" dica="Copie as contas de um plano existente ou comece vazio">
                <select className="input" value={formPlano.copiar_de} onChange={(e) => setFormPlano({ ...formPlano, copiar_de: e.target.value })}>
                  <option value="">Começar vazio</option>
                  {(planos ?? []).map((p) => <option key={p.id} value={p.id}>Copiar de {p.codigo} · {p.nome} ({p.contas} contas)</option>)}
                </select>
              </Campo></div>
            )}
            <div className="col-span-3 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setFormPlano(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!formConta} titulo={formConta?.id ? "Alterar conta" : "Nova conta"} onFechar={() => setFormConta(null)}>
        {formConta && (
          <form onSubmit={salvarConta} className="grid grid-cols-2 gap-4">
            <Campo rotulo="Classificação" dica="Ex.: 1.1.1.04. A conta superior precisa existir e ser sintética.">
              <input className="input font-mono" value={formConta.classificacao} onChange={(e) => setFormConta({ ...formConta, classificacao: e.target.value.replace(/[^\d.]/g, "") })} required autoFocus={!formConta.id} />
            </Campo>
            <Campo rotulo="Código reduzido" dica={formConta.tipo === "A" ? `Vazio: usa o próximo (${det?.proximo_codigo ?? ""})` : "Opcional em conta sintética"}>
              <input className="input font-mono" inputMode="numeric" value={formConta.codigo} onChange={(e) => setFormConta({ ...formConta, codigo: e.target.value.replace(/\D/g, "") })} />
            </Campo>
            <div className="col-span-2"><Campo rotulo="Descrição da conta"><input className="input" value={formConta.nome} onChange={(e) => setFormConta({ ...formConta, nome: e.target.value })} required autoFocus={!!formConta.id} /></Campo></div>
            <Campo rotulo="Tipo" dica="Sintética agrupa contas; analítica recebe lançamentos">
              <select className="input" value={formConta.tipo} onChange={(e) => setFormConta({ ...formConta, tipo: e.target.value as "S" | "A" })}>
                <option value="A">Analítica</option><option value="S">Sintética</option>
              </select>
            </Campo>
            <Campo rotulo="Natureza">
              <select className="input" value={formConta.natureza} onChange={(e) => setFormConta({ ...formConta, natureza: e.target.value as "D" | "C" })}>
                <option value="D">Devedora</option><option value="C">Credora</option>
              </select>
            </Campo>
            <div className="col-span-2 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setFormConta(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!novoImport} titulo="Importar Excel como novo plano" onFechar={() => setNovoImport(null)}>
        {novoImport && (
          <form onSubmit={importarNovo} className="grid grid-cols-3 gap-4">
            <div className="col-span-1"><Campo rotulo="Código"><input className="input" value={novoImport.codigo} onChange={(e) => setNovoImport({ ...novoImport, codigo: e.target.value })} required maxLength={20} autoFocus /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Nome do plano de contas"><input className="input" value={novoImport.nome} onChange={(e) => setNovoImport({ ...novoImport, nome: e.target.value })} required minLength={2} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Planilha (.xlsx)" dica="Colunas: Classificação, Código reduzido, Descrição, Tipo (Sintética/Analítica) e Natureza (Devedora/Credora). Use Baixar Excel para ver o modelo.">
              <input type="file" accept=".xlsx,.xlsm" className="input" onChange={(e) => setNovoImport({ ...novoImport, arquivo: e.target.files?.[0] ?? null })} required />
            </Campo></div>
            <div className="col-span-3 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setNovoImport(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando} icone={<FileUp className="h-4 w-4" />}>Importar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!removerConta} titulo="Excluir conta?" onFechar={() => setRemoverConta(null)}>
        <p className="text-sm text-slate-600"><b className="font-mono">{removerConta?.classificacao}</b> {removerConta?.nome} sai do plano <b>{plano?.codigo} · {plano?.nome}</b>.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemoverConta(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={excluirConta}>Excluir</Botao>
        </div>
      </Modal>

      <Modal aberto={removerPlano} titulo="Excluir plano de contas?" onFechar={() => setRemoverPlano(false)}>
        <p className="text-sm text-slate-600">O plano <b>{plano?.codigo} · {plano?.nome}</b> e as suas {plano?.contas} contas serão excluídos.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemoverPlano(false)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={excluirPlano}>Excluir</Botao>
        </div>
      </Modal>
    </>
  );
}
