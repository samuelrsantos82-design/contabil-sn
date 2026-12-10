import { NavLink, Outlet } from "react-router-dom";
import { Building2, Calculator, FileText, KeyRound, LayoutDashboard, LogOut, Settings, Users, Download, Tags, Briefcase, PanelLeftClose, PanelLeftOpen, Building } from "lucide-react";
import { useEffect, useState } from "react";
import { api, compararCodigo, fmtCnpj } from "../api";
import { useApp } from "../contexto";

type Atualizacao = { disponivel: boolean; versao_nova?: string; download?: string };

export default function Layout() {
  const { usuario, setUsuario, empresas, empresaId, setEmpresaId } = useApp();
  const [versao, setVersao] = useState("");
  const [atualizacao, setAtualizacao] = useState<Atualizacao | null>(null);
  const [recolhido, setRecolhido] = useState(() => localStorage.getItem("menuRecolhido") === "1");
  const alternarMenu = () => setRecolhido((r) => { localStorage.setItem("menuRecolhido", r ? "0" : "1"); return !r; });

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

  const empresasOrdenadas = [...empresas].sort(compararCodigo);

  const sair = async () => {
    await api.post("/api/auth/logout");
    setUsuario(null);
  };

  const largura = recolhido ? "w-[72px]" : "w-64";
  const margem = recolhido ? "ml-[72px]" : "ml-64";

  return (
    <div className="flex min-h-screen">
      <aside className={`fixed inset-y-0 left-0 z-40 flex ${largura} flex-col bg-gradient-to-b from-marca-950 via-marca-900 to-marca-950 text-marca-100 shadow-xl transition-[width] duration-200`}>
        <div className={`flex items-center gap-3 py-5 ${recolhido ? "justify-center px-2" : "px-5"}`}>
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-orange-400 to-orange-600 text-sm font-extrabold tracking-tight text-white shadow-lg shadow-orange-900/30">SN</div>
          {!recolhido && (
            <div className="min-w-0">
              <p className="truncate font-semibold tracking-tight text-white">Contábil SN</p>
              <p className="truncate text-xs text-marca-300">Simples Nacional</p>
            </div>
          )}
        </div>
        <nav className={`flex-1 space-y-1 overflow-y-auto ${recolhido ? "px-2" : "px-3"}`}>
          {itens.map(({ para, rotulo, icone: I }) => (
            <NavLink key={para} to={para} end={para === "/"} title={recolhido ? rotulo : undefined}
              className={({ isActive }) => `group relative flex items-center gap-3 rounded-lg py-2.5 text-sm font-medium transition ${recolhido ? "justify-center px-0" : "px-3"} ${isActive ? "bg-white/10 text-white" : "text-marca-200 hover:bg-white/5 hover:text-white"}`}>
              {({ isActive }) => (<>
                {isActive && <span className="absolute inset-y-1.5 left-0 w-1 rounded-r-full bg-orange-500" />}
                <I className={`h-[18px] w-[18px] shrink-0 ${isActive ? "text-orange-400" : ""}`} />
                {!recolhido && <span className="truncate">{rotulo}</span>}
              </>)}
            </NavLink>
          ))}
        </nav>
        {atualizacao?.disponivel && (
          <a href={atualizacao.download} target="_blank" title={`Atualizar para ${atualizacao.versao_nova}`}
            className={`mx-3 mb-3 flex items-center gap-2 rounded-lg bg-orange-500 px-3 py-2 text-sm font-medium text-white hover:bg-orange-600 ${recolhido ? "justify-center px-0" : ""}`}>
            <Download className="h-4 w-4" />{!recolhido && <>Atualizar para {atualizacao.versao_nova}</>}
          </a>
        )}
        <div className={`border-t border-white/10 py-4 ${recolhido ? "px-2 text-center" : "px-5"}`}>
          {!recolhido && (
            <>
              <p className="truncate text-sm font-medium text-white">{usuario?.nome}</p>
              <p className="truncate text-xs text-marca-300">{usuario?.email}</p>
            </>
          )}
          <div className={`mt-3 flex items-center ${recolhido ? "flex-col gap-3" : "justify-between"}`}>
            <span className="text-xs text-marca-400">v{versao}</span>
            {usuario?.login !== false && <button onClick={sair} title="Sair" className="flex items-center gap-1 text-xs text-marca-300 hover:text-white"><LogOut className="h-3.5 w-3.5" />{!recolhido && " Sair"}</button>}
          </div>
          <button onClick={alternarMenu} title={recolhido ? "Expandir menu" : "Recolher menu"}
            className={`mt-3 flex w-full items-center gap-2 rounded-lg py-1.5 text-xs text-marca-300 hover:bg-white/5 hover:text-white ${recolhido ? "justify-center" : "px-2"}`}>
            {recolhido ? <PanelLeftOpen className="h-4 w-4" /> : <><PanelLeftClose className="h-4 w-4" /> Recolher menu</>}
          </button>
        </div>
      </aside>
      <div className={`${margem} min-w-0 flex-1 transition-[margin] duration-200`}>
        <div className="sticky top-0 z-30 flex items-center justify-end gap-3 border-b border-slate-200/70 bg-white/85 px-8 py-3 backdrop-blur">
          <Building className="h-4 w-4 text-marca-500" />
          <select className="input max-w-md" value={empresaId ?? ""} onChange={(e) => setEmpresaId(Number(e.target.value))}>
            {empresas.length === 0 && <option value="">Nenhuma empresa cadastrada</option>}
            {empresas.length > 0 && <option value={0}>Todas as empresas ({empresas.length})</option>}
            {empresasOrdenadas.map((e) => <option key={e.id} value={e.id}>{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social} — {fmtCnpj(e.cnpj)}</option>)}
          </select>
        </div>
        <main className="mx-auto max-w-[1400px] px-8 py-8"><Outlet /></main>
      </div>
    </div>
  );
}
