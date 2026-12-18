import { FormEvent, useEffect, useMemo, useState } from "react";
import { Layers, Loader2, Pencil, Plus, Trash2, Wand2 } from "lucide-react";
import { api, compararCodigo, fmtCnpj } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { SeloEsocial, StatusEvento } from "../components/StatusEsocial";

type Lotacao = {
  id?: number; empresa_id: number; codigo: string; descricao: string | null; tipo: string; fpas: string; cod_terceiros: string;
  inicio_validade: string; ativa: boolean; razao_social?: string; empresa_codigo?: string | null; cnpj?: string; status?: StatusEvento;
};

/** Trabalhista › Lotação Tributária (S-1020): FPAS e terceiros de cada empresa. */
export default function Lotacoes() {
  const { empresas, empresasSel, empresa, todas, naSelecao } = useApp();
  const avisar = useAviso();
  const [lista, setLista] = useState<Lotacao[] | null>(null);
  const [form, setForm] = useState<Lotacao | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [criando, setCriando] = useState(false);
  const [remover, setRemover] = useState<Lotacao | null>(null);

  const carregar = () => api.get<Lotacao[]>("/api/trabalhista/lotacoes").then(setLista);
  useEffect(() => { carregar(); }, []);

  const visiveis = useMemo(() => (lista ?? []).filter((l) => naSelecao(l.empresa_id)), [lista, todas, empresa, naSelecao]);
  const alvo = useMemo(() => (todas || !empresa ? empresasSel.filter((e) => e.ativa) : [empresa]), [todas, empresa, empresasSel]);
  const semLotacao = alvo.filter((e) => !(lista ?? []).some((l) => l.empresa_id === e.id));

  const nova = () => {
    const e = empresa && !todas ? empresa : empresas[0];
    if (!e) return;
    setForm({ empresa_id: e.id, codigo: "001", descricao: "Lotação padrão", tipo: "01", fpas: "515", cod_terceiros: "0115",
      inicio_validade: e.esocial_ini_valid ?? "2021-05", ativa: true });
  };

  const salvar = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      if (form.id) await api.put(`/api/trabalhista/lotacoes/${form.id}`, form);
      else await api.post("/api/trabalhista/lotacoes", form);
      avisar("ok", "Lotação salva");
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const criarPadrao = async () => {
    setCriando(true);
    try {
      const r = await api.post<{ criadas: number }>("/api/trabalhista/lotacoes/padrao", { empresa_ids: semLotacao.map((e) => e.id) });
      avisar("ok", `${r.criadas} lotação(ões) padrão criada(s): código 001, FPAS 515, terceiros 0115`);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setCriando(false);
    }
  };

  const confirmar = async () => {
    if (!remover?.id) return;
    try {
      await api.del(`/api/trabalhista/lotacoes/${remover.id}`);
      setRemover(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Lotação Tributária"
        subtitulo="S-1020: classifica a atividade para o FPAS e as contribuições de terceiros. Empresas do Simples de serviços costumam usar FPAS 515 e terceiros 0115."
        acoes={<>
          {semLotacao.length > 0 && <Botao variante="secundario" icone={<Wand2 className="h-4 w-4" />} carregando={criando} onClick={criarPadrao}
            title="Cria a lotação 001 (FPAS 515, terceiros 0115) nas empresas que ainda não têm">Criar lotação padrão ({semLotacao.length})</Botao>}
          <Botao icone={<Plus className="h-4 w-4" />} onClick={nova}>Nova lotação</Botao>
        </>} />
      <Cartao semPadding>
        {lista === null ? <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
          : visiveis.length === 0 ? <Vazio icone={<Layers className="h-6 w-6" />} titulo="Nenhuma lotação" texto="Use Criar lotação padrão, Nova lotação ou importe do e-Social em Eventos e-Social." />
          : (
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr><th>Empresa</th><th>CNPJ</th><th>Código</th><th>Descrição</th><th>Tipo</th><th>FPAS</th><th>Terceiros</th><th>Início</th><th>Status e-Social</th><th className="w-20" /></tr></thead>
                <tbody>
                  {visiveis.map((l) => (
                    <tr key={l.id} className={l.ativa ? "" : "opacity-50"}>
                      <td className="min-w-48 font-medium"><span className="mr-1 font-mono text-xs text-slate-400">{l.empresa_codigo}</span>{l.razao_social}</td>
                      <td className="whitespace-nowrap tabular-nums">{fmtCnpj(l.cnpj)}</td>
                      <td className="font-mono text-xs">{l.codigo}</td>
                      <td>{l.descricao || "—"}{!l.ativa && <span className="ml-2"><Selo>inativa</Selo></span>}</td>
                      <td className="font-mono text-xs">{l.tipo}</td><td className="font-mono text-xs">{l.fpas}</td><td className="font-mono text-xs">{l.cod_terceiros}</td>
                      <td className="tabular-nums">{l.inicio_validade.split("-").reverse().join("/")}</td>
                      <td>{l.status ? <SeloEsocial st={l.status} /> : "—"}</td>
                      <td className="whitespace-nowrap pr-4 text-right">
                        <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600" title="Editar" onClick={() => setForm({ ...l })}><Pencil className="h-4 w-4" /></button>
                        <button className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600" title="Excluir" onClick={() => setRemover(l)}><Trash2 className="h-4 w-4" /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Cartao>
      <p className="mt-3 text-xs text-slate-400">Tipo: Tabela 10 do e-Social (01 = atividade econômica da própria empresa). FPAS e terceiros: Tabela 04.</p>

      <Modal aberto={!!form} titulo={form?.id ? `Editar lotação ${form.codigo}` : "Nova lotação"} onFechar={() => setForm(null)} largura="max-w-2xl">
        {form && (
          <form onSubmit={salvar} className="grid grid-cols-6 gap-4">
            <div className="col-span-6"><Campo rotulo="Empresa">
              <select className="input" value={form.empresa_id} disabled={!!form.id} onChange={(e) => setForm({ ...form, empresa_id: Number(e.target.value) })}>
                {[...empresas].sort(compararCodigo).map((e) => <option key={e.id} value={e.id}>{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</option>)}
              </select></Campo></div>
            <div className="col-span-2"><Campo rotulo="Código"><input className="input" maxLength={30} required value={form.codigo} onChange={(e) => setForm({ ...form, codigo: e.target.value })} /></Campo></div>
            <div className="col-span-4"><Campo rotulo="Descrição"><input className="input" maxLength={100} value={form.descricao ?? ""} onChange={(e) => setForm({ ...form, descricao: e.target.value || null })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Tipo (Tabela 10)"><input className="input font-mono" maxLength={2} required value={form.tipo} onChange={(e) => setForm({ ...form, tipo: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="FPAS"><input className="input font-mono" maxLength={3} required value={form.fpas} onChange={(e) => setForm({ ...form, fpas: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Código de terceiros" dica="No Simples/MEI (classificação 01 a 04) vai 0000 no e-Social"><input className="input font-mono" maxLength={4} required value={form.cod_terceiros} onChange={(e) => setForm({ ...form, cod_terceiros: e.target.value.replace(/\D/g, "") })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Início da validade"><input type="month" className="input" required value={form.inicio_validade} onChange={(e) => setForm({ ...form, inicio_validade: e.target.value })} /></Campo></div>
            <label className="col-span-3 mt-6 flex items-center gap-2 text-sm"><input type="checkbox" checked={form.ativa} onChange={(e) => setForm({ ...form, ativa: e.target.checked })} /> Ativa</label>
            <div className="col-span-6 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!remover} titulo="Excluir lotação?" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600">A lotação <b>{remover?.codigo}</b> de <b>{remover?.razao_social}</b> será excluída do sistema.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={confirmar}>Excluir</Botao>
        </div>
      </Modal>
    </>
  );
}
