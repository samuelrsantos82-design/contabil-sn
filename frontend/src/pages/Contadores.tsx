import { FormEvent, useEffect, useState } from "react";
import { Pencil, Plus, Trash2, UserRoundCheck } from "lucide-react";
import { api, Contador, fmtCpf } from "../api";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Form = { id?: number; codigo: string; nome: string; cpf: string; crc: string };
const VAZIO: Form = { codigo: "", nome: "", cpf: "", crc: "" };

export default function Contadores() {
  const avisar = useAviso();
  const [lista, setLista] = useState<Contador[] | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [remover, setRemover] = useState<Contador | null>(null);

  const carregar = () => api.get<Contador[]>("/api/contadores").then(setLista);
  useEffect(() => { carregar(); }, []);

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      const corpo = { codigo: form.codigo || null, nome: form.nome, cpf: form.cpf || null, crc: form.crc || null };
      if (form.id) await api.put(`/api/contadores/${form.id}`, corpo);
      else await api.post("/api/contadores", corpo);
      avisar("ok", lista?.length === 0 && !form.id ? "Contador cadastrado e definido como responsável das empresas" : "Contador salvo");
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const confirmarRemocao = async () => {
    if (!remover) return;
    try {
      await api.del(`/api/contadores/${remover.id}`);
      avisar("ok", "Contador removido");
      setRemover(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const mascaraCpf = (v: string) => {
    const d = v.replace(/\D/g, "").slice(0, 11);
    return d.replace(/^(\d{3})(\d)/, "$1.$2").replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1-$2");
  };

  return (
    <>
      <Cabecalho sobretitulo="Cadastros" titulo="Contadores" subtitulo="Profissionais que assinam as declarações das empresas"
        acoes={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => setForm({ ...VAZIO })}>Novo contador</Botao>} />
      <Cartao semPadding>
        {lista && lista.length === 0 ? (
          <Vazio icone={<UserRoundCheck className="h-6 w-6" />} titulo="Nenhum contador cadastrado"
            texto="O contador aparece na declaração de faturamento. Se houver só um, ele vira o responsável de todas as empresas."
            acao={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => setForm({ ...VAZIO })}>Cadastrar contador</Botao>} />
        ) : (
          <table className="tabela">
            <thead><tr><th className="w-24">Código</th><th>Nome</th><th>CPF</th><th>CRC</th><th>Empresas</th><th /></tr></thead>
            <tbody>
              {(lista ?? []).map((c) => (
                <tr key={c.id}>
                  <td className="font-mono text-xs text-slate-500">{c.codigo || "—"}</td>
                  <td>
                    <div className="flex items-center gap-3">
                      <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-marca-400 to-marca-600 text-xs font-semibold text-white">
                        {c.nome.split(" ").slice(0, 2).map((p) => p[0]).join("").toUpperCase()}
                      </span>
                      <span className="font-medium">{c.nome}</span>
                      {lista!.length === 1 && <Selo cor="azul">Padrão</Selo>}
                    </div>
                  </td>
                  <td className="tabular-nums">{fmtCpf(c.cpf) || "—"}</td>
                  <td>{c.crc || <span className="text-amber-600">não informado</span>}</td>
                  <td className="tabular-nums">{c.empresas}</td>
                  <td className="whitespace-nowrap text-right">
                    <Botao variante="fantasma" icone={<Pencil className="h-4 w-4" />} onClick={() => setForm({ id: c.id, codigo: c.codigo ?? "", nome: c.nome, cpf: mascaraCpf(c.cpf ?? ""), crc: c.crc ?? "" })}>Editar</Botao>
                    <Botao variante="fantasma" icone={<Trash2 className="h-4 w-4" />} onClick={() => setRemover(c)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Cartao>

      <Modal aberto={!!form} titulo={form?.id ? "Editar contador" : "Novo contador"} onFechar={() => setForm(null)}>
        {form && (
          <form onSubmit={salvar} className="grid grid-cols-3 gap-4">
            <div className="col-span-1"><Campo rotulo="Código"><input className="input" value={form.codigo} onChange={(e) => setForm({ ...form, codigo: e.target.value })} /></Campo></div>
            <div className="col-span-2"><Campo rotulo="Nome do contador"><input className="input" value={form.nome} onChange={(e) => setForm({ ...form, nome: e.target.value })} required minLength={3} autoFocus /></Campo></div>
            <div className="col-span-1"><Campo rotulo="CPF"><input className="input" value={form.cpf} onChange={(e) => setForm({ ...form, cpf: mascaraCpf(e.target.value) })} placeholder="000.000.000-00" /></Campo></div>
            <div className="col-span-2"><Campo rotulo="CRC" dica="Ex.: SP-123456/O-7"><input className="input" value={form.crc} onChange={(e) => setForm({ ...form, crc: e.target.value.toUpperCase() })} /></Campo></div>
            <div className="col-span-3 flex justify-end gap-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      <Modal aberto={!!remover} titulo="Remover contador?" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600"><b>{remover?.nome}</b> deixa de ser o responsável de {remover?.empresas ?? 0} empresa(s).</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={confirmarRemocao}>Remover</Botao>
        </div>
      </Modal>
    </>
  );
}
