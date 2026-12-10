import { NavLink, Outlet } from "react-router-dom";
import { Building2, Calculator, FileText, KeyRound, LayoutDashboard, LogOut, Settings, Users, Download, Tags, Briefcase } from "lucide-react";
import { useEffect, useState } from "react";
import { api, fmtCnpj } from "../api";
import { useApp } from "../contexto";

type Atualizacao = { disponivel: boolean; versao_nova?: string; download?: string };

export default function Layout() {
  const { usuario, setUsuario, empresas, empresaId, setEmpresaId } = useApp();
  const [versao, setVersao] = useState("");
  const [atualizacao, setAtualizacao] = useState<Atualizacao | null>(null);

  useEffect(() => {
    api.get<{ versao: string }>("/api/sistema/versao").then((v) => setVersao(v.versao));
    api.get<Atualizacao>("/api/sistema/atualizacao").then(setAtualizacao).catch(() => {});
  }, []);

  const itens = [
    { para: "/", rotulo: "Painel", icone: LayoutDashboard },
    { para: "/empresas", rotulo: "Empresas", icone: Building2 },
    { para: "/notas", rotulo: "Notas fiscais", icone: FileText },
    { para: "/apuracao", rotulo: "Apuração Simples", icone: Calculator },
    { para: "/esocial", rotulo: "eSocial", icone: Briefcase },
    { para: "/cnae", rotulo: "CNAE", icone: Tags },
    { para: "/certificados", rotulo: "Certificados", icone: KeyRound },
    ...(usuario?.admin ? [{ para: "/usuarios", rotulo: "Usuários", icone: Users }] : []),
    { para: "/configuracoes", rotulo: "Configurações", icone: Settings },
  ];

  const sair = async () => {
    await api.post("/api/auth/logout");
    setUsuario(null);
  };

  return (
    <div className="flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 flex w-64 flex-col bg-slate-900 text-slate-300">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500 font-bold text-white">SN</div>
          <div>
            <p className="font-semibold text-white">Contábil SN</p>
            <p className="text-xs text-slate-400">Simples Nacional</p>
          </div>
        </div>
        <nav className="flex-1 space-y-1 px-3">
          {itens.map(({ para, rotulo, icone: I }) => (
            <NavLink key={para} to={para} end={para === "/"}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${isActive ? "bg-slate-800 text-white" : "hover:bg-slate-800/60 hover:text-white"}`}>
              <I className="h-4 w-4" />{rotulo}
            </NavLink>
          ))}
        </nav>
        {atualizacao?.disponivel && (
          <a href={atualizacao.download} target="_blank" className="mx-3 mb-3 flex items-center gap-2 rounded-lg bg-emerald-600 px-3 py-2 text-sm text-white hover:bg-emerald-500">
            <Download className="h-4 w-4" /> Atualizar para {atualizacao.versao_nova}
          </a>
        )}
        <div className="border-t border-slate-800 px-5 py-4">
          <p className="truncate text-sm text-white">{usuario?.nome}</p>
          <p className="truncate text-xs text-slate-400">{usuario?.email}</p>
          <div className="mt-3 flex items-center justify-between">
            <span className="text-xs text-slate-500">v{versao}</span>
            {usuario?.login !== false && <button onClick={sair} className="flex items-center gap-1 text-xs text-slate-400 hover:text-white"><LogOut className="h-3.5 w-3.5" /> Sair</button>}
          </div>
        </div>
      </aside>
      <div className="ml-64 flex-1">
        <div className="sticky top-0 z-30 flex items-center justify-end gap-3 border-b border-slate-200 bg-white/80 px-8 py-3 backdrop-blur">
          <span className="text-xs text-slate-500">Empresa</span>
          <select className="input max-w-md" value={empresaId ?? ""} onChange={(e) => setEmpresaId(Number(e.target.value))}>
            {empresas.length === 0 && <option value="">Nenhuma empresa cadastrada</option>}
            {empresas.length > 0 && <option value={0}>Todas as empresas ({empresas.length})</option>}
            {empresas.map((e) => <option key={e.id} value={e.id}>{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social} — {fmtCnpj(e.cnpj)}</option>)}
          </select>
        </div>
        <main className="mx-auto max-w-7xl px-8 py-8"><Outlet /></main>
      </div>
    </div>
  );
}
