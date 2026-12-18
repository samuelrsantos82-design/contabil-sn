import { FormEvent, useEffect, useMemo, useState } from "react";
import { BriefcaseBusiness, FileSearch, Info, Loader2, Pencil, Plus, Search, Sparkles, Trash2 } from "lucide-react";
import { api } from "../api";
import { Botao, Cabecalho, Campo, Cartao, Modal, Paginacao, Selo, useAviso, Vazio } from "../components/ui";

/** v0.18.0: cadastro de serviços (código de tributação nacional da NFS-e) com o anexo do Simples e o Fator R. */
export type Servico = {
  id: number; codigo: number; codigo_tributacao: string; codigo_formatado: string; descricao: string;
  anexo: string | null; fator_r: boolean; observacao: string | null; origem: string | null; notas: number; empresas: number;
  classificado_por: "manual" | "analista" | null; descricao_oficial: boolean | null;
  ia: { anexo: string; fator_r: boolean; justificativa: string | null; confianca: "alta" | "baixa" | null; em: string; igual: boolean } | null;
};
const rotuloIa = (ia: NonNullable<Servico["ia"]>) => ia.fator_r ? "III ou V (Fator R)" : `Anexo ${ia.anexo}`;
type Form = { id?: number; codigo?: number; codigo_tributacao: string; descricao: string; anexo: string; fator_r: boolean; observacao: string };
const VAZIO: Form = { codigo_tributacao: "", descricao: "", anexo: "", fator_r: false, observacao: "" };
const ANEXOS = ["I", "II", "III", "IV", "V"];
const POR_PAGINA = 25;
const mascaraCod = (v: string) => v.replace(/\D/g, "").slice(0, 6).replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{2})(\d)/, "$1.$2.$3");

export default function Servicos() {
  const avisar = useAviso();
  const [lista, setLista] = useState<Servico[] | null>(null);
  const [porServico, setPorServico] = useState(0);
  const [busca, setBusca] = useState("");
  const [fAnexo, setFAnexo] = useState("");
  const [pagina, setPagina] = useState(1);
  const [form, setForm] = useState<Form | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [sincronizando, setSincronizando] = useState(false);
  const [remover, setRemover] = useState<Servico | null>(null);
  const [analisando, setAnalisando] = useState(false);
  const [aplicando, setAplicando] = useState(false);
  const [sugestaoForm, setSugestaoForm] = useState<Servico["ia"]>(null);
  // v0.19.1: descrição oficial da tabela cTribNac para o código digitado (null = buscando ou incompleto; false = fora da tabela)
  const [oficial, setOficial] = useState<{ descricao: string; incidencia_texto: string | null } | false | null>(null);
  const codForm = form?.codigo_tributacao.replace(/\D/g, "") ?? "";
  useEffect(() => {
    setOficial(null);
    if (codForm.length !== 6) return;
    let vivo = true;
    api.get<{ descricao: string; incidencia_texto: string | null }>(`/api/ctribnac/${codForm}`)
      .then((r) => { if (vivo) setOficial(r); })
      .catch(() => { if (vivo) setOficial(false); });
    return () => { vivo = false; };
  }, [codForm]);

  const carregar = () => api.get<{ servicos: Servico[]; empresas_por_servico: number }>("/api/servicos")
    .then((r) => { setLista(r.servicos); setPorServico(r.empresas_por_servico); })
    .catch((e) => avisar("erro", e.message));
  useEffect(() => { carregar(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setPagina(1), [busca, fAnexo]);

  const filtrados = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (lista ?? [])
      .filter((x) => !fAnexo || (fAnexo === "sem" ? !x.anexo : x.anexo === fAnexo))
      .filter((x) => !t || `${x.codigo} ${x.descricao}`.toLowerCase().includes(t) || (dig.length >= 2 && x.codigo_tributacao.includes(dig)));
  }, [lista, busca, fAnexo]);
  const pagina_ = filtrados.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA);
  const semAnexo = (lista ?? []).filter((s) => !s.anexo).length;
  const proximoCodigo = (lista ?? []).reduce((m, s) => Math.max(m, s.codigo), 0) + 1;

  const editar = (s: Servico) => {
    setSugestaoForm(s.ia);
    setForm({ id: s.id, codigo: s.codigo, codigo_tributacao: mascaraCod(s.codigo_tributacao), descricao: s.descricao,
    anexo: s.anexo ?? "", fator_r: s.fator_r, observacao: s.observacao ?? "" });
  };

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      const corpo = { codigo_tributacao: form.codigo_tributacao, descricao: form.descricao, anexo: form.anexo || null,
        fator_r: form.fator_r, observacao: form.observacao || null };
      const s = form.id ? await api.put<Servico>(`/api/servicos/${form.id}`, corpo) : await api.post<Servico>("/api/servicos", corpo);
      avisar("ok", form.id ? "Serviço salvo" : `Serviço cadastrado com o código ${s.codigo}`);
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const sincronizar = async () => {
    setSincronizando(true);
    try {
      const r = await api.post<{ novos: number }>("/api/servicos/importar-das-notas");
      avisar("ok", r.novos ? `${r.novos} serviço(s) cadastrado(s) a partir das notas` : "Todos os serviços das notas já estão cadastrados");
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSincronizando(false);
    }
  };

  // v0.18.2: Analista de IA. Só sugere: o anexo muda quando o usuário usa a sugestão.
  const analisar = async (ids?: number[]) => {
    setAnalisando(true);
    try {
      const r = await api.post<{ analisados: number; erros: string[] }>("/api/servicos/analista", ids ? { escopo: "ids", ids } : { escopo: "sem_anexo" });
      avisar(r.erros.length ? "erro" : "ok", `${r.analisados} serviço(s) analisado(s) pelo Analista de IA${r.erros.length ? `. ${r.erros[0]}` : ". Confira as sugestões e use as que estiverem certas."}`);
      const l = await api.get<{ servicos: Servico[]; empresas_por_servico: number }>("/api/servicos");
      setLista(l.servicos); setPorServico(l.empresas_por_servico);
      return l.servicos;
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setAnalisando(false);
    }
  };
  const aplicar = async (ids: number[]) => {
    setAplicando(true);
    try {
      const r = await api.post<{ aplicados: number }>("/api/servicos/aplicar-sugestoes", { ids });
      avisar("ok", `${r.aplicados} serviço(s) classificado(s) com a sugestão do Analista`);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setAplicando(false);
    }
  };
  const pendentesIa = (lista ?? []).filter((x) => !x.anexo && x.ia);
  const analisarForm = async () => {
    if (!form?.id) return;
    const l = await analisar([form.id]);
    const sv = l?.find((x) => x.id === form.id);
    if (sv?.ia) setSugestaoForm(sv.ia);
  };

  const confirmarRemocao = async () => {
    if (!remover) return;
    try {
      await api.del(`/api/servicos/${remover.id}`);
      avisar("ok", "Serviço excluído");
      setRemover(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="Serviços"
        subtitulo="Serviços prestados pelas empresas, pelo código de tributação nacional da NFS-e. Cadastrados automaticamente ao importar o XML das notas."
        acoes={<>
          <Botao variante="secundario" carregando={sincronizando} icone={<FileSearch className="h-4 w-4" />} onClick={sincronizar}>Buscar nas notas</Botao>
          {pendentesIa.length > 0 && (
            <Botao variante="secundario" carregando={aplicando} onClick={() => aplicar(pendentesIa.map((x) => x.id))}
              title="Usa a sugestão do Analista nos serviços que ainda estão sem anexo">Aplicar sugestões ({pendentesIa.length})</Botao>
          )}
          <Botao variante="secundario" carregando={analisando && !form} icone={<Sparkles className="h-4 w-4" />} disabled={!semAnexo}
            onClick={() => analisar()} title={semAnexo ? "O Analista de IA sugere o anexo e o Fator R dos serviços sem anexo" : "Todos os serviços já têm anexo. Para analisar um serviço, abra-o no lápis."}>
            Analista de IA{semAnexo ? ` (${semAnexo})` : ""}
          </Botao>
          <Botao icone={<Plus className="h-4 w-4" />} onClick={() => { setSugestaoForm(null); setForm({ ...VAZIO }); }}>Novo serviço</Botao>
        </>} />

      <div className="mb-5 flex items-start gap-3 rounded-2xl border border-marca-200 bg-marca-50 px-4 py-3 text-sm text-marca-900">
        <Info className="mt-0.5 h-4 w-4 shrink-0" />
        <p>
          O anexo do serviço só é usado nas empresas marcadas com <b>Tributar conforme anexo do serviço</b> (Empresas › Atividades), hoje <b>{porServico}</b> empresa(s).
          As outras seguem o anexo padrão automático. Serviço com Fator R vai ao Anexo III ou V conforme o Fator R do mês.
          {semAnexo > 0 && <> <b>{semAnexo}</b> serviço(s) ainda sem anexo: nessas notas a apuração usa o anexo padrão da empresa e avisa.</>}
        </p>
      </div>

      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <div className="flex min-w-64 flex-1 items-center gap-2">
            <Search className="h-4 w-4 text-slate-400" />
            <input className="w-full bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" placeholder="Buscar por código, código de tributação ou descrição"
              value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            Anexo
            <select className="input w-40!" value={fAnexo} onChange={(e) => setFAnexo(e.target.value)}>
              <option value="">Todos</option>
              <option value="sem">Sem anexo</option>
              {ANEXOS.map((a) => <option key={a} value={a}>Anexo {a}</option>)}
            </select>
          </label>
          <span className="whitespace-nowrap text-xs text-slate-400">{filtrados.length} serviço(s)</span>
        </div>
        {lista === null ? (
          <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
        ) : filtrados.length === 0 ? (
          <Vazio icone={<BriefcaseBusiness className="h-6 w-6" />} titulo="Nenhum serviço encontrado" texto="Importe o XML das notas fiscais ou cadastre um serviço." />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr><th className="w-20">Código</th><th>Cód. tributação</th><th>Descrição</th><th>Anexo do Simples</th><th>Fator R</th><th>Sugestão do Analista</th><th className="text-right">Notas</th><th className="w-20" /></tr></thead>
              <tbody>
                {pagina_.map((s) => (
                  <tr key={s.id}>
                    <td className="font-mono text-xs text-slate-500">{s.codigo}</td>
                    <td className="whitespace-nowrap font-mono text-xs">{s.codigo_formatado}</td>
                    <td className="min-w-64">
                      <div className="flex items-center gap-2">
                        <span className="line-clamp-2 font-medium" title={s.descricao}>{s.descricao}</span>
                        {s.origem === "nota" && <Selo>Da nota</Selo>}
                        {s.descricao_oficial === false && <span title="Código fora da tabela cTribNac da NFS-e: a descrição é a informada no cadastro"><Selo cor="amarelo">Fora da tabela</Selo></span>}
                      </div>
                      {s.observacao && <p className="text-xs text-slate-400">{s.observacao}</p>}
                    </td>
                    <td className="whitespace-nowrap">{s.anexo ? <Selo cor="azul">Anexo {s.anexo}</Selo> : <Selo cor="amarelo">Sem anexo</Selo>}
                      {s.classificado_por === "analista" && <span className="ml-1 text-[11px] font-medium text-marca-600" title="Anexo definido pela sugestão do Analista de IA">IA</span>}</td>
                    <td>{s.fator_r ? <Selo cor="verde">Sim</Selo> : <span className="text-xs text-slate-400">Não</span>}</td>
                    <td className="max-w-72">
                      {!s.ia ? <span className="text-xs text-slate-300">—</span> : (
                        <div title={s.ia.justificativa ?? ""}>
                          <div className="flex items-center gap-1.5">
                            <Sparkles className="h-3.5 w-3.5 text-marca-500" />
                            <span className={`text-xs font-medium ${s.ia.igual ? "text-slate-500" : "text-marca-700"}`}>{rotuloIa(s.ia)}</span>
                            {s.ia.confianca === "baixa" && <Selo cor="amarelo">confira</Selo>}
                            {!s.ia.igual && <button className="text-xs font-medium text-marca-600 hover:underline disabled:opacity-50" disabled={aplicando} onClick={() => aplicar([s.id])}>usar</button>}
                          </div>
                          {s.ia.justificativa && <p className="truncate text-[11px] text-slate-400">{s.ia.justificativa}</p>}
                        </div>
                      )}
                    </td>
                    <td className="text-right tabular-nums">{s.notas}</td>
                    <td className="whitespace-nowrap pr-4 text-right">
                      <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600" title="Editar" onClick={() => editar(s)}><Pencil className="h-4 w-4" /></button>
                      <button className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-30" title={s.notas ? "Tem notas: não pode ser excluído" : "Excluir"}
                        disabled={s.notas > 0} onClick={() => setRemover(s)}><Trash2 className="h-4 w-4" /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Paginacao pagina={pagina} total={filtrados.length} porPagina={POR_PAGINA} onPagina={setPagina} />
      </Cartao>

      <Modal aberto={!!form} titulo={form?.id ? `Editar serviço ${form.codigo}` : "Novo serviço"} onFechar={() => setForm(null)} largura="max-w-2xl">
        {form && (
          <form onSubmit={salvar} className="grid grid-cols-6 gap-4">
            <div className="col-span-1"><Campo rotulo="Código" dica="Automático"><input className="input bg-slate-50" value={form.codigo ?? proximoCodigo} readOnly tabIndex={-1} /></Campo></div>
            <div className="col-span-2">
              <Campo rotulo="Cód. tributação nacional" dica="cTribNac da NFS-e (item da LC 116)">
                <input className="input font-mono" value={form.codigo_tributacao} onChange={(e) => setForm({ ...form, codigo_tributacao: mascaraCod(e.target.value) })}
                  required autoFocus placeholder="01.07.01" />
              </Campo>
            </div>
            <div className="col-span-3">
              <Campo rotulo="Descrição do serviço" dica={oficial === false ? "Código fora da tabela cTribNac: informe a descrição" : "Descrição oficial da tabela cTribNac da NFS-e"}>
                {oficial === false ? (
                  <input className="input border-amber-300" value={form.descricao} onChange={(e) => setForm({ ...form, descricao: e.target.value })} required minLength={3} />
                ) : (
                  <div className="input min-h-[2.5rem] bg-slate-50 text-slate-600" title={oficial ? oficial.descricao : ""}>
                    {codForm.length !== 6 ? <span className="text-slate-400">Digite o código para buscar a descrição</span>
                      : oficial ? <span className="line-clamp-3">{oficial.descricao}</span>
                      : <Loader2 className="h-4 w-4 animate-spin text-violet-500" />}
                  </div>
                )}
              </Campo>
            </div>
            <div className="col-span-3">
              <Campo rotulo="Anexo do Simples">
                <select className="input" value={form.anexo} onChange={(e) => setForm({ ...form, anexo: e.target.value, fator_r: ["III", "V"].includes(e.target.value) ? form.fator_r : false })}>
                  <option value="">Não classificado</option>
                  {ANEXOS.map((a) => <option key={a} value={a}>Anexo {a}</option>)}
                </select>
              </Campo>
            </div>
            <div className="col-span-3">
              <Campo rotulo="Fator R" dica="Só para serviços do Anexo III ou V">
                <div className="flex gap-2">
                  {[["Não", false], ["Sim", true]].map(([rot, v]) => {
                    const pode = v === false || ["III", "V"].includes(form.anexo);
                    const sel = form.fator_r === v;
                    return (
                      <label key={String(v)} className={`flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-xl border px-3 py-2 text-sm ${sel ? "border-marca-500 bg-marca-50 font-medium text-marca-800" : "border-slate-200 text-slate-600"} ${pode ? "" : "cursor-not-allowed opacity-40"}`}>
                        <input type="radio" name="fator_r" className="accent-marca-600" checked={sel} disabled={!pode} onChange={() => setForm({ ...form, fator_r: v as boolean })} />
                        {rot as string}
                      </label>
                    );
                  })}
                </div>
              </Campo>
            </div>
            {form.fator_r && <p className="col-span-6 -mt-2 text-xs text-slate-500">Com Fator R, a apuração calcula a folha dos 12 meses sobre o RBT12: 28% ou mais vai ao Anexo III; abaixo disso, ao Anexo V.</p>}
            {form.id && (
              <div className="col-span-6 rounded-xl border border-marca-100 bg-marca-50/60 p-3 text-sm">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-marca-600" />
                  <span className="font-medium text-marca-900">Analista de IA</span>
                  <Botao type="button" variante="secundario" className="ml-auto !px-2.5 !py-1 text-xs" carregando={analisando} onClick={analisarForm}>
                    {sugestaoForm ? "Analisar de novo" : "Analisar este serviço"}
                  </Botao>
                </div>
                {sugestaoForm ? (
                  <div className="mt-2 flex items-start gap-3">
                    <div className="flex-1">
                      <p>Sugere <b>{rotuloIa(sugestaoForm)}</b>{sugestaoForm.confianca === "baixa" && <span className="ml-1 text-xs text-amber-700">(baixa confiança: confira a atividade real)</span>}</p>
                      {sugestaoForm.justificativa && <p className="mt-0.5 text-xs text-slate-500">{sugestaoForm.justificativa}</p>}
                    </div>
                    <Botao type="button" className="!px-2.5 !py-1 text-xs" onClick={() => setForm({ ...form, anexo: sugestaoForm.anexo, fator_r: sugestaoForm.fator_r,
                      observacao: form.observacao || sugestaoForm.justificativa || "" })}>Usar sugestão</Botao>
                  </div>
                ) : <p className="mt-1 text-xs text-slate-500">Sugere o anexo e o Fator R pelo código e pela descrição do serviço. É uma sugestão: confira antes de salvar.</p>}
              </div>
            )}
            <div className="col-span-6"><Campo rotulo="Observação"><input className="input" value={form.observacao} onChange={(e) => setForm({ ...form, observacao: e.target.value })} /></Campo></div>
            <div className="col-span-6 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!remover} titulo="Excluir serviço?" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600">O serviço <b>{remover?.codigo_formatado} · {remover?.descricao}</b> será excluído do cadastro.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={confirmarRemocao}>Excluir</Botao>
        </div>
      </Modal>
    </>
  );
}
