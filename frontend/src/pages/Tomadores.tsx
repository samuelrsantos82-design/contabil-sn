import { FormEvent, useEffect, useMemo, useState } from "react";
import { Contact, FileSearch, Loader2, MapPin, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { api, fmtCnpj } from "../api";
import { Botao, Cabecalho, Campo, Cartao, Modal, Paginacao, Selo, useAviso, Vazio } from "../components/ui";

export type Tomador = {
  id: number; codigo: number; documento: string; nome: string; cep?: string | null; logradouro?: string | null;
  municipio?: string | null; uf?: string | null; pais?: string | null; origem?: string | null; padrao: boolean; notas: number;
};
type Form = { id?: number; codigo?: number; documento: string; nome: string; cep: string; logradouro: string; municipio: string; uf: string; pais: string };
const VAZIO: Form = { documento: "", nome: "", cep: "", logradouro: "", municipio: "", uf: "", pais: "Brasil" };
const POR_PAGINA = 25;

const fmtCep = (c?: string | null) => (c && c.length === 8 ? `${c.slice(0, 2)}.${c.slice(2, 5)}-${c.slice(5)}` : c ?? "");
const mascaraDoc = (v: string) => {
  const d = v.replace(/\D/g, "").slice(0, 14);
  if (d.length <= 11) return d.replace(/^(\d{3})(\d)/, "$1.$2").replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1-$2");
  return d.replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2");
};
const mascaraCep = (v: string) => v.replace(/\D/g, "").slice(0, 8).replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2-$3");

export default function Tomadores() {
  const avisar = useAviso();
  const [lista, setLista] = useState<Tomador[] | null>(null);
  const [busca, setBusca] = useState("");
  const [pagina, setPagina] = useState(1);
  const [form, setForm] = useState<Form | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [buscandoCep, setBuscandoCep] = useState(false);
  const [sincronizando, setSincronizando] = useState(false);
  const [remover, setRemover] = useState<Tomador | null>(null);

  const carregar = () => api.get<Tomador[]>("/api/tomadores").then(setLista);
  useEffect(() => { carregar(); }, []);
  useEffect(() => setPagina(1), [busca]);

  const filtrados = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (lista ?? []).filter((x) => !t || `${x.codigo} ${x.nome} ${x.municipio ?? ""}`.toLowerCase().includes(t) || (dig.length >= 3 && x.documento.includes(dig)));
  }, [lista, busca]);
  const pagina_ = filtrados.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA);

  const editar = (t: Tomador) => setForm({ id: t.id, codigo: t.codigo, documento: mascaraDoc(t.documento), nome: t.nome, cep: mascaraCep(t.cep ?? ""),
    logradouro: t.logradouro ?? "", municipio: t.municipio ?? "", uf: t.uf ?? "", pais: t.pais ?? "" });

  const proximoCodigo = (lista ?? []).reduce((m, t) => Math.max(m, t.codigo), 0) + 1;

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      const corpo = { documento: form.documento, nome: form.nome, cep: form.cep || null, logradouro: form.logradouro || null,
        municipio: form.municipio || null, uf: form.uf || null, pais: form.pais || null };
      const t = form.id ? await api.put<Tomador>(`/api/tomadores/${form.id}`, corpo) : await api.post<Tomador>("/api/tomadores", corpo);
      avisar("ok", form.id ? "Tomador salvo" : `Tomador cadastrado com o código ${t.codigo}`);
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const buscarCep = async () => {
    if (!form) return;
    const d = form.cep.replace(/\D/g, "");
    if (d.length !== 8) { avisar("erro", "Informe o CEP com 8 dígitos"); return; }
    setBuscandoCep(true);
    try {
      const r = await api.get<{ logradouro?: string; municipio?: string; uf?: string; pais?: string }>(`/api/empresas/consulta-cep/${d}`);
      setForm({ ...form, logradouro: r.logradouro ?? form.logradouro, municipio: r.municipio ?? form.municipio, uf: r.uf ?? form.uf, pais: r.pais ?? form.pais });
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setBuscandoCep(false);
    }
  };

  const sincronizar = async () => {
    setSincronizando(true);
    try {
      const r = await api.post<{ novos: number }>("/api/tomadores/importar-das-notas");
      avisar("ok", r.novos ? `${r.novos} tomador(es) cadastrado(s) a partir das notas` : "Todos os tomadores das notas já estão cadastrados");
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSincronizando(false);
    }
  };

  const confirmarRemocao = async () => {
    if (!remover) return;
    try {
      await api.del(`/api/tomadores/${remover.id}`);
      avisar("ok", "Tomador excluído");
      setRemover(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="Tomadores" subtitulo="Clientes das empresas. Cadastrados automaticamente ao importar o XML das notas (sem duplicar o CNPJ/CPF)."
        acoes={<>
          <Botao variante="secundario" carregando={sincronizando} icone={<FileSearch className="h-4 w-4" />} onClick={sincronizar}>Buscar nas notas</Botao>
          <Botao icone={<Plus className="h-4 w-4" />} onClick={() => setForm({ ...VAZIO })}>Novo tomador</Botao>
        </>} />
      <Cartao semPadding>
        <div className="flex items-center gap-2 border-b border-slate-100 px-5 py-3">
          <Search className="h-4 w-4 text-slate-400" />
          <input className="w-full bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" placeholder="Buscar por código, nome, município ou CNPJ/CPF"
            value={busca} onChange={(e) => setBusca(e.target.value)} />
          <span className="whitespace-nowrap text-xs text-slate-400">{filtrados.length} tomador(es)</span>
        </div>
        {lista === null ? (
          <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
        ) : filtrados.length === 0 ? (
          <Vazio icone={<Contact className="h-6 w-6" />} titulo="Nenhum tomador encontrado" texto="Importe o XML das notas fiscais ou cadastre um tomador." />
        ) : (
          <div className="overflow-x-auto">
          <table className="tabela">
            <thead><tr><th className="w-20">Código</th><th>CNPJ/CPF</th><th>Razão social / Nome</th><th>CEP</th><th>Logradouro</th><th>Município</th><th>UF</th><th>País</th><th className="text-right">Notas</th><th className="w-20" /></tr></thead>
            <tbody>
              {pagina_.map((t) => (
                <tr key={t.id}>
                  <td className="font-mono text-xs text-slate-500">{t.codigo}</td>
                  <td className="whitespace-nowrap tabular-nums">{fmtCnpj(t.documento)}</td>
                  <td className="min-w-48">
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{t.nome}</span>
                      {t.padrao && <Selo cor="azul">Padrão</Selo>}
                      {t.origem === "nota" && <Selo>Da nota</Selo>}
                    </div>
                  </td>
                  <td className="whitespace-nowrap tabular-nums">{fmtCep(t.cep) || "—"}</td>
                  <td className="max-w-48 truncate" title={t.logradouro ?? ""}>{t.logradouro || "—"}</td>
                  <td>{t.municipio || "—"}</td>
                  <td>{t.uf || "—"}</td>
                  <td>{t.pais || "—"}</td>
                  <td className="text-right tabular-nums">{t.notas}</td>
                  <td className="whitespace-nowrap pr-4 text-right">
                    <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-marca-600" title="Editar" onClick={() => editar(t)}><Pencil className="h-4 w-4" /></button>
                    {!t.padrao ? <button className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600" title="Excluir" onClick={() => setRemover(t)}><Trash2 className="h-4 w-4" /></button> : <span className="inline-block w-7" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
        <Paginacao pagina={pagina} total={filtrados.length} porPagina={POR_PAGINA} onPagina={setPagina} />
      </Cartao>

      <Modal aberto={!!form} titulo={form?.id ? `Editar tomador ${form.codigo}` : "Novo tomador"} onFechar={() => setForm(null)} largura="max-w-2xl">
        {form && (
          <form onSubmit={salvar} className="grid grid-cols-6 gap-4">
            <div className="col-span-1"><Campo rotulo="Código" dica="Automático"><input className="input bg-slate-50" value={form.codigo ?? proximoCodigo} readOnly tabIndex={-1} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="CNPJ/CPF"><input className="input" value={form.documento} onChange={(e) => setForm({ ...form, documento: mascaraDoc(e.target.value) })} required autoFocus placeholder="00.000.000/0000-00" /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Razão social / Nome"><input className="input" value={form.nome} onChange={(e) => setForm({ ...form, nome: e.target.value })} required minLength={2} /></Campo></div>
            <div className="col-span-2">
              <Campo rotulo="CEP">
                <div className="flex gap-1.5">
                  <input className="input" value={form.cep} onChange={(e) => setForm({ ...form, cep: mascaraCep(e.target.value) })} placeholder="00.000-000"
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); buscarCep(); } }} />
                  <Botao type="button" variante="secundario" carregando={buscandoCep} icone={<MapPin className="h-4 w-4" />} onClick={buscarCep} title="Buscar endereço pelo CEP" />
                </div>
              </Campo>
            </div>
            <div className="col-span-4"><Campo rotulo="Logradouro"><input className="input" value={form.logradouro} onChange={(e) => setForm({ ...form, logradouro: e.target.value })} /></Campo></div>
            <div className="col-span-3"><Campo rotulo="Município"><input className="input" value={form.municipio} onChange={(e) => setForm({ ...form, municipio: e.target.value })} /></Campo></div>
            <div className="col-span-1"><Campo rotulo="UF"><input className="input uppercase" maxLength={2} value={form.uf} onChange={(e) => setForm({ ...form, uf: e.target.value.toUpperCase() })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="País"><input className="input" value={form.pais} onChange={(e) => setForm({ ...form, pais: e.target.value })} /></Campo></div>
            <div className="col-span-6 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!remover} titulo="Excluir tomador?" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600">O tomador <b>{remover?.codigo} · {remover?.nome}</b> será excluído do cadastro.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={confirmarRemocao}>Excluir</Botao>
        </div>
      </Modal>
    </>
  );
}
