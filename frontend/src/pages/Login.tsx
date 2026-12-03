import { FormEvent, useEffect, useState } from "react";
import { api, Usuario } from "../api";
import { Botao, Campo } from "../components/ui";

export default function Login({ onEntrar }: { onEntrar: (u: Usuario) => void }) {
  const [primeiro, setPrimeiro] = useState(false);
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [carregando, setCarregando] = useState(false);

  useEffect(() => {
    api.get<{ precisa_configurar: boolean }>("/api/auth/estado").then((r) => setPrimeiro(r.precisa_configurar));
  }, []);

  const enviar = async (e: FormEvent) => {
    e.preventDefault();
    setErro("");
    setCarregando(true);
    try {
      const u = primeiro
        ? await api.post<Usuario>("/api/auth/primeiro-acesso", { nome, email, senha })
        : await api.post<Usuario>("/api/auth/login", { email, senha });
      onEntrar(u);
    } catch (ex) {
      setErro((ex as Error).message);
    } finally {
      setCarregando(false);
    }
  };

  return (
    <div className="flex min-h-screen">
      <div className="hidden flex-1 flex-col justify-between bg-gradient-to-br from-emerald-600 to-teal-800 p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/20 font-bold">SN</div>
          <span className="text-lg font-semibold">Contábil SN</span>
        </div>
        <div>
          <h1 className="text-4xl font-bold leading-tight">Notas e apuração do<br />Simples Nacional<br />em poucos cliques.</h1>
          <p className="mt-4 max-w-md text-emerald-50/90">Importe NFS-e direto do Portal Nacional e calcule o DAS com o Integra Contador do SERPRO.</p>
        </div>
        <p className="text-sm text-emerald-100/70">Seus dados ficam no seu computador.</p>
      </div>
      <div className="flex flex-1 items-center justify-center p-8">
        <form onSubmit={enviar} className="w-full max-w-sm space-y-4">
          <div>
            <h2 className="text-2xl font-bold">{primeiro ? "Bem-vindo! Crie o administrador" : "Entrar"}</h2>
            <p className="mt-1 text-sm text-slate-500">
              {primeiro ? "Este é o primeiro acesso. O usuário criado agora terá acesso total." : "Use seu e-mail e senha."}
            </p>
          </div>
          {primeiro && <Campo rotulo="Nome"><input className="input" value={nome} onChange={(e) => setNome(e.target.value)} required /></Campo>}
          <Campo rotulo="E-mail"><input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus /></Campo>
          <Campo rotulo="Senha" dica={primeiro ? "Mínimo de 8 caracteres" : undefined}>
            <input className="input" type="password" value={senha} onChange={(e) => setSenha(e.target.value)} required minLength={primeiro ? 8 : 1} />
          </Campo>
          {erro && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{erro}</p>}
          <Botao type="submit" carregando={carregando} className="w-full py-2.5">{primeiro ? "Criar e entrar" : "Entrar"}</Botao>
        </form>
      </div>
    </div>
  );
}
