import { FormEvent, useEffect, useState } from "react";
import { KeyRound, Lock, Plus, Trash2 } from "lucide-react";
import { api, Certificado, fmtCnpj, fmtData } from "../api";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

export default function Certificados() {
  const avisar = useAviso();
  const [lista, setLista] = useState<Certificado[]>([]);
  const [aberto, setAberto] = useState(false);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [senha, setSenha] = useState("");
  const [descricao, setDescricao] = useState("");
  const [enviando, setEnviando] = useState(false);

  const carregar = () => api.get<Certificado[]>("/api/certificados").then(setLista);
  useEffect(() => { carregar(); }, []);

  const enviar = async (e: FormEvent) => {
    e.preventDefault();
    if (!arquivo) return;
    const fd = new FormData();
    fd.append("arquivo", arquivo);
    fd.append("senha", senha);
    fd.append("descricao", descricao);
    setEnviando(true);
    try {
      await api.post("/api/certificados", fd);
      avisar("ok", "Certificado cadastrado");
      setAberto(false); setArquivo(null); setSenha(""); setDescricao("");
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  const remover = async (c: Certificado) => {
    if (!confirm(`Remover o certificado ${c.descricao}?`)) return;
    await api.del(`/api/certificados/${c.id}`);
    carregar();
  };

  const status = (v: string) => {
    const dias = (new Date(v).getTime() - Date.now()) / 864e5;
    if (dias < 0) return <Selo cor="vermelho">Vencido</Selo>;
    if (dias < 30) return <Selo cor="amarelo">Vence em {Math.ceil(dias)} dias</Selo>;
    return <Selo cor="verde">Válido</Selo>;
  };

  return (
    <>
      <Cabecalho titulo="Certificados digitais" subtitulo="Certificados A1 (.pfx) usados no Portal Nacional da NFS-e e no Integra Contador"
        acoes={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => setAberto(true)}>Adicionar certificado</Botao>} />
      <Cartao>
        {lista.length === 0 ? (
          <Vazio icone={<KeyRound />} titulo="Nenhum certificado" texto="Adicione o e-CNPJ A1 de cada empresa (para buscar notas) e o do escritório (para o Integra Contador)." />
        ) : (
          <table className="tabela">
            <thead><tr><th>Descrição</th><th>Titular</th><th>CNPJ/CPF</th><th>Validade</th><th>Situação</th><th></th></tr></thead>
            <tbody>
              {lista.map((c) => (
                <tr key={c.id}>
                  <td className="font-medium">{c.descricao}</td><td>{c.titular}</td>
                  <td className="font-mono text-xs">{fmtCnpj(c.documento)}</td><td>{fmtData(c.validade)}</td><td>{status(c.validade)}</td>
                  <td className="text-right"><Botao variante="fantasma" onClick={() => remover(c)}><Trash2 className="h-4 w-4 text-rose-500" /></Botao></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Cartao>

      <Modal aberto={aberto} titulo="Adicionar certificado A1" onFechar={() => setAberto(false)}>
        <form onSubmit={enviar} className="space-y-4">
          <Campo rotulo="Arquivo (.pfx ou .p12)"><input type="file" accept=".pfx,.p12" className="input" onChange={(e) => setArquivo(e.target.files?.[0] ?? null)} required /></Campo>
          <Campo rotulo="Senha do certificado"><input type="password" className="input" value={senha} onChange={(e) => setSenha(e.target.value)} required autoComplete="off" /></Campo>
          <Campo rotulo="Descrição (opcional)"><input className="input" value={descricao} onChange={(e) => setDescricao(e.target.value)} placeholder="Ex.: Padaria Pão Quente" /></Campo>
          <p className="flex gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-500"><Lock className="h-4 w-4 shrink-0" />O arquivo e a senha são guardados criptografados neste computador e nunca são enviados a terceiros, apenas aos servidores do governo nas consultas.</p>
          <div className="flex justify-end gap-2"><Botao type="button" variante="secundario" onClick={() => setAberto(false)}>Cancelar</Botao><Botao type="submit" carregando={enviando}>Salvar</Botao></div>
        </form>
      </Modal>
    </>
  );
}
