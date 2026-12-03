import { FormEvent, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { api, Usuario } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso } from "../components/ui";

export default function Usuarios() {
  const { usuario } = useApp();
  const avisar = useAviso();
  const [lista, setLista] = useState<Usuario[]>([]);
  const [form, setForm] = useState<{ nome: string; email: string; senha: string; admin: boolean } | null>(null);

  const carregar = () => api.get<Usuario[]>("/api/usuarios").then(setLista);
  useEffect(() => { carregar(); }, []);

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/api/usuarios", form);
      avisar("ok", "Usuário criado");
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const alternar = async (u: Usuario, campo: "ativo" | "admin") => {
    try {
      await api.patch(`/api/usuarios/${u.id}`, { [campo]: !u[campo] });
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const redefinir = async (u: Usuario) => {
    const senha = prompt(`Nova senha para ${u.nome} (mínimo 8 caracteres):`);
    if (!senha) return;
    try {
      await api.patch(`/api/usuarios/${u.id}`, { senha });
      avisar("ok", "Senha alterada");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  return (
    <>
      <Cabecalho titulo="Usuários" subtitulo="Quem pode acessar o sistema" acoes={<Botao icone={<Plus className="h-4 w-4" />} onClick={() => setForm({ nome: "", email: "", senha: "", admin: false })}>Novo usuário</Botao>} />
      <Cartao>
        <table className="tabela">
          <thead><tr><th>Nome</th><th>E-mail</th><th>Perfil</th><th>Situação</th><th></th></tr></thead>
          <tbody>
            {lista.map((u) => (
              <tr key={u.id}>
                <td className="font-medium">{u.nome}</td><td>{u.email}</td>
                <td>{u.admin ? <Selo cor="azul">Administrador</Selo> : <Selo>Operador</Selo>}</td>
                <td>{u.ativo ? <Selo cor="verde">Ativo</Selo> : <Selo cor="vermelho">Inativo</Selo>}</td>
                <td className="whitespace-nowrap text-right">
                  {u.id !== usuario?.id && <>
                    <Botao variante="fantasma" onClick={() => alternar(u, "admin")}>{u.admin ? "Tornar operador" : "Tornar admin"}</Botao>
                    <Botao variante="fantasma" onClick={() => alternar(u, "ativo")}>{u.ativo ? "Desativar" : "Ativar"}</Botao>
                  </>}
                  <Botao variante="fantasma" onClick={() => redefinir(u)}>Redefinir senha</Botao>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Cartao>
      <Modal aberto={!!form} titulo="Novo usuário" onFechar={() => setForm(null)}>
        {form && (
          <form onSubmit={salvar} className="space-y-4">
            <Campo rotulo="Nome"><input className="input" value={form.nome} onChange={(e) => setForm({ ...form, nome: e.target.value })} required /></Campo>
            <Campo rotulo="E-mail"><input type="email" className="input" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></Campo>
            <Campo rotulo="Senha inicial" dica="Mínimo de 8 caracteres"><input type="password" className="input" value={form.senha} onChange={(e) => setForm({ ...form, senha: e.target.value })} required minLength={8} /></Campo>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.admin} onChange={(e) => setForm({ ...form, admin: e.target.checked })} />Administrador (gerencia usuários e configurações)</label>
            <div className="flex justify-end gap-2"><Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao><Botao type="submit">Criar</Botao></div>
          </form>
        )}
      </Modal>
    </>
  );
}
