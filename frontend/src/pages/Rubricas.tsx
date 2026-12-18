import { FormEvent, useEffect, useState } from "react";
import { Loader2, Pencil, Plus, Receipt, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { SeloEsocial, STATUS_ESOCIAL, Situacao, StatusEvento } from "../components/StatusEsocial";

export type Rubrica = {
  id?: number; codigo: string; tabela: string; descricao: string; natureza: string; tipo: number; inc_cp: string; inc_irrf: string; inc_fgts: string;
  papel: string | null; inicio_validade: string; observacao: string | null; ativa: boolean;
  status?: (StatusEvento & { empresa_id: number; codigo: string | null; razao_social: string })[];
};
const ORDEM: Situacao[] = ["rejeitado", "pendente", "pronto", "enviado", "aceito"];
const NOVA: Rubrica = { codigo: "", tabela: "CONTSN", descricao: "", natureza: "", tipo: 1, inc_cp: "00", inc_irrf: "9", inc_fgts: "00", papel: null,
  inicio_validade: "2021-05", observacao: null, ativa: true };
const TIPOS: Record<number, string> = { 1: "Provento", 2: "Desconto", 3: "Informativa", 4: "Informativa dedutora" };
const PAPEIS: Record<string, string> = { pro_labore: "Pró-labore", inss: "INSS do pró-labore", irrf: "IRRF" };
// Tabela 21 (principais códigos usados com pró-labore)
const INC_CP: [string, string][] = [["00", "00 - Não é base de cálculo"], ["11", "11 - Base de cálculo mensal"], ["12", "12 - Base 13º salário"],
  ["31", "31 - Contribuição descontada do segurado (mensal)"], ["32", "32 - Contribuição descontada (13º)"]];
const INC_IRRF: [string, string][] = [["0", "0 - Rendimento não tributável"], ["9", "9 - Verba sem incidência de IR"], ["11", "11 - Remuneração mensal"],
  ["12", "12 - 13º salário"], ["31", "31 - Retenção do IRRF (mensal)"], ["32", "32 - Retenção do IRRF (13º)"], ["41", "41 - Dedução: previdência oficial (mensal)"]];
const INC_FGTS: [string, string][] = [["00", "00 - Não é base do FGTS"], ["11", "11 - Base do FGTS mensal"], ["12", "12 - Base do FGTS 13º"]];
const opcoes = (lista: [string, string][], atual: string) => (lista.some(([v]) => v === atual) ? lista : [[atual, atual] as [string, string], ...lista]);

/** Trabalhista › Rubricas: Tabela de Rubricas do escritório (S-1010), enviada a cada empresa. */
export default function Rubricas() {
  const avisar = useAviso();
  const [lista, setLista] = useState<Rubrica[] | null>(null);
  const [form, setForm] = useState<Rubrica | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [remover, setRemover] = useState<Rubrica | null>(null);
  const [vendo, setVendo] = useState<Rubrica | null>(null);
  const { naSelecao } = useApp();
  const doFiltro = (r: Rubrica) => (r.status ?? []).filter((x) => naSelecao(x.empresa_id));

  const carregar = () => api.get<Rubrica[]>("/api/trabalhista/rubricas").then(setLista);
  useEffect(() => { carregar(); }, []);

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      if (form.id) await api.put(`/api/trabalhista/rubricas/${form.id}`, form);
      else await api.post("/api/trabalhista/rubricas", form);
      avisar("ok", "Rubrica salva");
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const confirmar = async () => {
    if (!remover?.id) return;
    try {
      await api.del(`/api/trabalhista/rubricas/${remover.id}`);
      setRemover(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const faltaPapel = lista ? Object.keys(PAPEIS).filter((p) => !lista.some((r) => r.papel === p && r.ativa)) : [];

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Rubricas"
        subtitulo="Tabela de rubricas (S-1010) do escritório: a mesma tabela é enviada ao e-Social de cada empresa."
        acoes={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => setForm({ ...NOVA })}>Nova rubrica</Botao>} />
      {faltaPapel.length > 0 && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Para gerar o S-1200 do pró-labore, marque uma rubrica com a função: {faltaPapel.map((p) => PAPEIS[p]).join(", ")}.
        </div>
      )}
      <Cartao semPadding>
        {lista === null ? <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
          : lista.length === 0 ? <Vazio icone={<Receipt className="h-6 w-6" />} titulo="Nenhuma rubrica" texto="Cadastre as rubricas ou importe do e-Social em Eventos e-Social." />
          : (
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr><th>Código</th><th>Tabela</th><th>Descrição</th><th>Natureza</th><th>Tipo</th><th>INSS</th><th>IRRF</th><th>FGTS</th><th>Função</th><th>Início</th><th>Status e-Social</th><th className="w-20" /></tr></thead>
                <tbody>
                  {lista.map((r) => (
                    <tr key={r.id} className={r.ativa ? "" : "opacity-50"}>
                      <td className="font-mono text-xs">{r.codigo}</td>
                      <td className="font-mono text-xs text-slate-500">{r.tabela}</td>
                      <td className="font-medium">{r.descricao}{!r.ativa && <span className="ml-2"><Selo>inativa</Selo></span>}</td>
                      <td className="font-mono text-xs">{r.natureza}</td>
                      <td>{TIPOS[r.tipo]}</td>
                      <td className="font-mono text-xs">{r.inc_cp}</td><td className="font-mono text-xs">{r.inc_irrf}</td><td className="font-mono text-xs">{r.inc_fgts}</td>
                      <td>{r.papel ? <Selo cor="azul">{PAPEIS[r.papel]}</Selo> : "—"}</td>
                      <td className="tabular-nums">{r.inicio_validade.split("-").reverse().join("/")}</td>
                      <td><ResumoStatus itens={doFiltro(r)} onClick={() => setVendo(r)} /></td>
                      <td className="whitespace-nowrap pr-4 text-right">
                        <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600" title="Editar" onClick={() => setForm({ ...r })}><Pencil className="h-4 w-4" /></button>
                        <button className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600" title="Excluir" onClick={() => setRemover(r)}><Trash2 className="h-4 w-4" /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Cartao>
      <p className="mt-3 text-xs text-slate-400">Natureza: Tabela 03 do e-Social (3508 = retiradas de pró-labore; 9201 = contribuição previdenciária; 9203 = IRRF). Incidências: Tabela 21.</p>

      <Modal aberto={!!form} titulo={form?.id ? `Editar rubrica ${form.codigo}` : "Nova rubrica"} onFechar={() => setForm(null)} largura="max-w-2xl">
        {form && (
          <form onSubmit={salvar} className="grid grid-cols-6 gap-4">
            <div className="col-span-2"><Campo rotulo="Código"><input className="input" maxLength={30} required value={form.codigo} onChange={(e) => setForm({ ...form, codigo: e.target.value })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Tabela" dica="ideTabRubr"><input className="input" maxLength={8} required value={form.tabela} onChange={(e) => setForm({ ...form, tabela: e.target.value.toUpperCase() })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Início da validade"><input type="month" className="input" required value={form.inicio_validade} onChange={(e) => setForm({ ...form, inicio_validade: e.target.value })} /></Campo></div>
            <div className="col-span-4"><Campo rotulo="Descrição"><input className="input" maxLength={100} required value={form.descricao} onChange={(e) => setForm({ ...form, descricao: e.target.value })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Natureza (Tabela 03)"><input className="input font-mono" inputMode="numeric" maxLength={4} required value={form.natureza} onChange={(e) => setForm({ ...form, natureza: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Tipo">
              <select className="input" value={form.tipo} onChange={(e) => setForm({ ...form, tipo: Number(e.target.value) })}>
                {Object.entries(TIPOS).map(([v, r]) => <option key={v} value={v}>{r}</option>)}
              </select></Campo></div>
            <div className="col-span-4"><Campo rotulo="Função no pró-labore" dica="O sistema usa esta rubrica ao gerar o S-1200">
              <select className="input" value={form.papel ?? ""} onChange={(e) => setForm({ ...form, papel: e.target.value || null })}>
                <option value="">— Nenhuma —</option>{Object.entries(PAPEIS).map(([v, r]) => <option key={v} value={v}>{r}</option>)}
              </select></Campo></div>
            <div className="col-span-2"><Campo rotulo="Incidência INSS">
              <select className="input" value={form.inc_cp} onChange={(e) => setForm({ ...form, inc_cp: e.target.value })}>
                {opcoes(INC_CP, form.inc_cp).map(([v, r]) => <option key={v} value={v}>{r}</option>)}</select></Campo></div>
            <div className="col-span-2"><Campo rotulo="Incidência IRRF">
              <select className="input" value={form.inc_irrf} onChange={(e) => setForm({ ...form, inc_irrf: e.target.value })}>
                {opcoes(INC_IRRF, form.inc_irrf).map(([v, r]) => <option key={v} value={v}>{r}</option>)}</select></Campo></div>
            <div className="col-span-2"><Campo rotulo="Incidência FGTS">
              <select className="input" value={form.inc_fgts} onChange={(e) => setForm({ ...form, inc_fgts: e.target.value })}>
                {opcoes(INC_FGTS, form.inc_fgts).map(([v, r]) => <option key={v} value={v}>{r}</option>)}</select></Campo></div>
            <div className="col-span-5"><Campo rotulo="Observação"><input className="input" maxLength={255} value={form.observacao ?? ""} onChange={(e) => setForm({ ...form, observacao: e.target.value || null })} /></Campo></div>
            <label className="col-span-1 mt-6 flex items-center gap-2 text-sm"><input type="checkbox" checked={form.ativa} onChange={(e) => setForm({ ...form, ativa: e.target.checked })} /> Ativa</label>
            <div className="col-span-6 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!vendo} titulo={`Status no e-Social: ${vendo?.codigo} · ${vendo?.descricao}`} onFechar={() => setVendo(null)} largura="max-w-3xl">
        {vendo && (
          <>
            <p className="mb-3 text-sm text-slate-500">S-1010 desta rubrica em cada empresa do filtro. O envio é feito em Eventos e-Social, na Fase 1.</p>
            <div className="max-h-[60vh] overflow-y-auto">
              <table className="tabela">
                <thead><tr><th>Empresa</th><th>Status</th><th>Recibo</th></tr></thead>
                <tbody>
                  {[...doFiltro(vendo)].sort((a, b) => ORDEM.indexOf(a.situacao) - ORDEM.indexOf(b.situacao)).map((x) => (
                    <tr key={x.empresa_id}>
                      <td className="font-medium"><span className="mr-1 font-mono text-xs text-slate-400">{x.codigo}</span>{x.razao_social}</td>
                      <td><SeloEsocial st={x} /></td>
                      <td className="font-mono text-[11px] text-slate-500">{x.recibo ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-5 flex justify-end"><Botao variante="secundario" onClick={() => setVendo(null)}>Fechar</Botao></div>
          </>
        )}
      </Modal>

      <Modal aberto={!!remover} titulo="Excluir rubrica?" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600">A rubrica <b>{remover?.codigo} · {remover?.descricao}</b> será excluída do sistema. Se ela já foi enviada ao e-Social, a exclusão lá é feita à parte.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={confirmar}>Excluir</Botao>
        </div>
      </Modal>
    </>
  );
}

/** Resumo do S-1010 nas empresas do filtro: um selo quando todas estão iguais, senão a contagem por situação. */
function ResumoStatus({ itens, onClick }: { itens: StatusEvento[]; onClick: () => void }) {
  if (itens.length === 0) return <span className="text-slate-400">—</span>;
  const cont: Partial<Record<Situacao, number>> = {};
  for (const x of itens) cont[x.situacao] = (cont[x.situacao] ?? 0) + 1;
  const chaves = ORDEM.filter((k) => cont[k]);
  return (
    <button type="button" onClick={onClick} className="flex flex-col items-start gap-0.5 rounded-lg p-0.5 text-left hover:bg-slate-50" title="Ver por empresa">
      {itens.length === 1 ? <SeloEsocial st={itens[0]} />
        : chaves.length === 1 ? <Selo cor={STATUS_ESOCIAL[chaves[0]][1]}>{STATUS_ESOCIAL[chaves[0]][0]} ({itens.length})</Selo>
        : chaves.map((k) => <Selo key={k} cor={STATUS_ESOCIAL[k][1]}>{STATUS_ESOCIAL[k][0]}: {cont[k]}</Selo>)}
    </button>
  );
}
