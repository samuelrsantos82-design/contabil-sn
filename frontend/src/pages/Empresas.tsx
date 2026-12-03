import { FormEvent, useEffect, useState } from "react";
import { Building2, Pencil, Plus, Trash2 } from "lucide-react";
import { api, Certificado, Empresa, brl, fmtCnpj, fmtComp, fmtData } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

const VAZIA = { cnpj: "", razao_social: "", nome_fantasia: "", municipio: "", uf: "", data_abertura: "", anexo_padrao: "III", fator_r: false, certificado_id: null as number | null, ativa: true };

export default function Empresas() {
  const { empresas, recarregarEmpresas, setEmpresaId } = useApp();
  const avisar = useAviso();
  const [certs, setCerts] = useState<Certificado[]>([]);
  const [form, setForm] = useState<typeof VAZIA | null>(null);
  const [editando, setEditando] = useState<number | null>(null);
  const [historico, setHistorico] = useState<Empresa | null>(null);
  const [salvando, setSalvando] = useState(false);

  useEffect(() => { api.get<Certificado[]>("/api/certificados").then(setCerts); }, []);

  const abrir = (e?: Empresa) => {
    setEditando(e?.id ?? null);
    setForm(e ? { ...VAZIA, ...Object.fromEntries(Object.entries(e).map(([k, v]) => [k, v ?? ""])), certificado_id: e.certificado_id ?? null } as typeof VAZIA : { ...VAZIA });
  };

  const salvar = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      const corpo = { ...form, data_abertura: form.data_abertura || null };
      const r = editando ? await api.put<Empresa>(`/api/empresas/${editando}`, corpo) : await api.post<Empresa>("/api/empresas", corpo);
      await recarregarEmpresas();
      setEmpresaId(r.id);
      setForm(null);
      avisar("ok", "Empresa salva");
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const remover = async (e: Empresa) => {
    if (!confirm(`Excluir ${e.razao_social}? Todas as notas e apurações dela serão apagadas.`)) return;
    await api.del(`/api/empresas/${e.id}`);
    await recarregarEmpresas();
    avisar("ok", "Empresa excluída");
  };

  // Ao digitar o CNPJ, sugere o certificado com o mesmo CNPJ
  const aoMudarCnpj = (v: string) => {
    const num = v.replace(/\D/g, "");
    const cert = certs.find((c) => c.documento === num);
    setForm((f) => f && { ...f, cnpj: v, certificado_id: f.certificado_id ?? cert?.id ?? null, razao_social: f.razao_social || cert?.titular || "" });
  };

  return (
    <>
      <Cabecalho titulo="Empresas" subtitulo="Clientes do Simples Nacional atendidos pelo escritório" acoes={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => abrir()}>Nova empresa</Botao>} />
      <Cartao>
        {empresas.length === 0 ? (
          <Vazio icone={<Building2 />} titulo="Nenhuma empresa ainda" texto="Cadastre a primeira empresa para importar notas e apurar o Simples." acao={<Botao onClick={() => abrir()}>Cadastrar empresa</Botao>} />
        ) : (
          <table className="tabela">
            <thead><tr><th>Empresa</th><th>CNPJ</th><th>Anexo</th><th>Certificado</th><th>Notas</th><th>Última importação</th><th></th></tr></thead>
            <tbody>
              {empresas.map((e) => (
                <tr key={e.id}>
                  <td><p className="font-medium">{e.razao_social}</p><p className="text-xs text-slate-500">{e.municipio}{e.uf && `/${e.uf}`}</p></td>
                  <td className="font-mono text-xs">{fmtCnpj(e.cnpj)}</td>
                  <td><Selo cor="azul">{e.fator_r ? "III/V (Fator R)" : `Anexo ${e.anexo_padrao}`}</Selo></td>
                  <td>{e.certificado ? <Selo cor={new Date(e.certificado.validade) < new Date() ? "vermelho" : "verde"}>até {fmtData(e.certificado.validade)}</Selo> : <Selo cor="amarelo">sem certificado</Selo>}</td>
                  <td>{e.total_notas}</td>
                  <td className="text-slate-500">{e.ultima_importacao ? new Date(e.ultima_importacao).toLocaleString("pt-BR") : "—"}</td>
                  <td className="whitespace-nowrap text-right">
                    <Botao variante="fantasma" onClick={() => setHistorico(e)} title="Receitas anteriores">RBT12</Botao>
                    <Botao variante="fantasma" onClick={() => abrir(e)}><Pencil className="h-4 w-4" /></Botao>
                    <Botao variante="fantasma" onClick={() => remover(e)}><Trash2 className="h-4 w-4 text-rose-500" /></Botao>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Cartao>

      <Modal aberto={!!form} titulo={editando ? "Editar empresa" : "Nova empresa"} onFechar={() => setForm(null)} largura="max-w-2xl">
        {form && (
          <form onSubmit={salvar} className="grid grid-cols-2 gap-4">
            <Campo rotulo="CNPJ"><input className="input" value={form.cnpj} onChange={(e) => aoMudarCnpj(e.target.value)} required placeholder="00.000.000/0000-00" /></Campo>
            <Campo rotulo="Data de abertura" dica="Usada no cálculo proporcional do 1º ano"><input type="date" className="input" value={form.data_abertura} onChange={(e) => setForm({ ...form, data_abertura: e.target.value })} /></Campo>
            <div className="col-span-2"><Campo rotulo="Razão social"><input className="input" value={form.razao_social} onChange={(e) => setForm({ ...form, razao_social: e.target.value })} required /></Campo></div>
            <Campo rotulo="Nome fantasia"><input className="input" value={form.nome_fantasia} onChange={(e) => setForm({ ...form, nome_fantasia: e.target.value })} /></Campo>
            <div className="grid grid-cols-3 gap-2">
              <div className="col-span-2"><Campo rotulo="Município"><input className="input" value={form.municipio} onChange={(e) => setForm({ ...form, municipio: e.target.value })} /></Campo></div>
              <Campo rotulo="UF"><input className="input" maxLength={2} value={form.uf} onChange={(e) => setForm({ ...form, uf: e.target.value.toUpperCase() })} /></Campo>
            </div>
            <Campo rotulo="Anexo padrão dos serviços">
              <select className="input" value={form.anexo_padrao} onChange={(e) => setForm({ ...form, anexo_padrao: e.target.value })}>
                {["I", "II", "III", "IV", "V"].map((a) => <option key={a} value={a}>Anexo {a}</option>)}
              </select>
            </Campo>
            <Campo rotulo="Certificado digital (busca de notas)">
              <select className="input" value={form.certificado_id ?? ""} onChange={(e) => setForm({ ...form, certificado_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">— nenhum —</option>
                {certs.map((c) => <option key={c.id} value={c.id}>{c.descricao} ({fmtCnpj(c.documento)})</option>)}
              </select>
            </Campo>
            <label className="col-span-2 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.fator_r} onChange={(e) => setForm({ ...form, fator_r: e.target.checked })} />
              Atividade sujeita ao Fator R (Anexo III se folha ≥ 28% da receita, senão Anexo V)
            </label>
            <div className="col-span-2 flex justify-end gap-2 pt-2">
              <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
              <Botao type="submit" carregando={salvando}>Salvar</Botao>
            </div>
          </form>
        )}
      </Modal>

      {historico && <ModalHistorico empresa={historico} onFechar={() => setHistorico(null)} />}
    </>
  );
}

type Linha = { competencia: string; receita: string; folha: string };

function ModalHistorico({ empresa, onFechar }: { empresa: Empresa; onFechar: () => void }) {
  const avisar = useAviso();
  const [linhas, setLinhas] = useState<Linha[]>([]);

  useEffect(() => {
    api.get<Linha[]>(`/api/empresas/${empresa.id}/receitas-historicas`).then((salvas) => {
      const mapa = Object.fromEntries(salvas.map((s) => [s.competencia, s]));
      const d = new Date();
      const ult: Linha[] = [];
      for (let i = 1; i <= 13; i++) {
        const m = new Date(d.getFullYear(), d.getMonth() - i, 1);
        const c = `${m.getFullYear()}-${String(m.getMonth() + 1).padStart(2, "0")}`;
        ult.push(mapa[c] ?? { competencia: c, receita: "", folha: "" });
      }
      setLinhas(ult);
    });
  }, [empresa.id]);

  const salvar = async () => {
    const itens = linhas.filter((l) => l.receita !== "" || l.folha !== "").map((l) => ({ competencia: l.competencia, receita: l.receita || "0", folha: l.folha || "0" }));
    try {
      await api.put(`/api/empresas/${empresa.id}/receitas-historicas`, itens);
      avisar("ok", "Receitas salvas");
      onFechar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const total = linhas.slice(0, 12).reduce((s, l) => s + Number(l.receita || 0), 0);

  return (
    <Modal aberto titulo={`Receitas anteriores — ${empresa.razao_social}`} onFechar={onFechar} largura="max-w-xl">
      <p className="mb-4 text-sm text-slate-500">
        Informe a receita bruta (e a folha, se usa Fator R) dos meses <b>antes</b> de começar a usar o sistema. Meses deixados em branco usam as notas importadas.
      </p>
      <div className="max-h-96 overflow-y-auto">
        <table className="tabela">
          <thead><tr><th>Mês</th><th>Receita bruta</th><th>Folha de salários</th></tr></thead>
          <tbody>
            {linhas.map((l, i) => (
              <tr key={l.competencia}>
                <td className="capitalize">{fmtComp(l.competencia)}</td>
                {(["receita", "folha"] as const).map((k) => (
                  <td key={k}><input className="input py-1" type="number" step="0.01" min="0" value={l[k]} onChange={(e) => setLinhas(linhas.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} /></td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 flex items-center justify-between">
        <span className="text-sm text-slate-500">Informado nos últimos 12 meses: <b>{brl(total)}</b></span>
        <Botao onClick={salvar}>Salvar</Botao>
      </div>
    </Modal>
  );
}
