import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { api, Usuario } from "./api";
import { ProvedorApp } from "./contexto";
import { ProvedorAvisos } from "./components/ui";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Painel from "./pages/Painel";
import Empresas from "./pages/Empresas";
import Notas from "./pages/Notas";
import Apuracao from "./pages/Apuracao";
import ApuracaoAutomatica from "./pages/ApuracaoAutomatica";
import Certificados from "./pages/Certificados";
import CnaePagina from "./pages/Cnae";
import Usuarios from "./pages/Usuarios";
import Configuracoes from "./pages/Configuracoes";
import RadarEsocial from "./pages/RadarEsocial";
import TabelasCalculo from "./pages/TabelasCalculo";
import Alertas from "./pages/Alertas";
import Relatorio from "./pages/Relatorio";
import FatorR from "./pages/FatorR";
import Contadores from "./pages/Contadores";
import PlanoContasPagina from "./pages/PlanoContas";
import Tomadores from "./pages/Tomadores";
import Servicos from "./pages/Servicos";
import CTribNacPagina from "./pages/CTribNac";
import RadarPgdas from "./pages/RadarPgdas";
import Defis from "./pages/Defis";
import ConfiguracaoContabil from "./pages/ConfiguracaoContabil";
import LancamentoDespesa from "./pages/LancamentoDespesa";
import BalancetePagina from "./pages/Balancete";
import ConsultaPagamentos from "./pages/ConsultaPagamentos";
import AlteracaoProLabore from "./pages/AlteracaoProLabore";
import ConsumoApi from "./pages/ConsumoApi";
import ProLabore from "./pages/ProLabore";
import CalculoFolha from "./pages/CalculoFolha";
import Rubricas from "./pages/Rubricas";
import Lotacoes from "./pages/Lotacoes";
import EventosEsocial from "./pages/EventosEsocial";

export default function App() {
  const [usuario, setUsuario] = useState<Usuario | null>(null);
  const [carregando, setCarregando] = useState(true);

  useEffect(() => {
    api.get<Usuario>("/api/auth/eu").then(setUsuario).catch(() => setUsuario(null)).finally(() => setCarregando(false));
    const sair = () => setUsuario(null);
    window.addEventListener("sessao-expirada", sair);
    return () => window.removeEventListener("sessao-expirada", sair);
  }, []);

  if (carregando)
    return <div className="flex h-screen items-center justify-center"><Loader2 className="h-8 w-8 animate-spin text-marca-600" /></div>;

  return (
    <ProvedorAvisos>
      <ProvedorApp usuario={usuario} setUsuario={setUsuario}>
        <BrowserRouter>
          {!usuario ? (
            <Login onEntrar={setUsuario} />
          ) : (
            <Routes>
              <Route element={<Layout />}>
                <Route index element={<Painel />} />
                <Route path="empresas" element={<Empresas />} />
                <Route path="notas" element={<Notas />} />
                <Route path="apuracao" element={<Apuracao />} />
                <Route path="rotinas-apuracao" element={<ApuracaoAutomatica />} />
                <Route path="radar-pgdas" element={<RadarPgdas />} />
                <Route path="defis" element={<Defis />} />
                <Route path="esocial" element={<RadarEsocial />} />
                <Route path="trabalhista/pro-labore" element={<ProLabore />} />
                <Route path="trabalhista/calculo-folha" element={<CalculoFolha />} />
                <Route path="trabalhista/alteracao-pro-labore" element={<AlteracaoProLabore />} />
                <Route path="trabalhista/lotacoes" element={<Lotacoes />} />
                <Route path="trabalhista/rubricas" element={<Rubricas />} />
                <Route path="trabalhista/eventos" element={<EventosEsocial />} />
                <Route path="trabalhista/tabelas-calculo" element={<TabelasCalculo />} />
                <Route path="alertas" element={<Alertas />} />
                <Route path="relatorio" element={<Relatorio />} />
                <Route path="fator-r" element={<FatorR />} />
                <Route path="tomadores" element={<Tomadores />} />
                <Route path="servicos" element={<Servicos />} />
                <Route path="contabil/plano-de-contas" element={<PlanoContasPagina />} />
                <Route path="contabil/configuracao" element={<ConfiguracaoContabil />} />
                <Route path="contabil/lancamento-despesa" element={<LancamentoDespesa />} />
                <Route path="contabil/balancete" element={<BalancetePagina />} />
                <Route path="pagamentos-ecac/consulta" element={<ConsultaPagamentos />} />
                <Route path="contadores" element={<Contadores />} />
                <Route path="cnae" element={<CnaePagina />} />
                <Route path="ctribnac" element={<CTribNacPagina />} />
                <Route path="certificados" element={<Certificados />} />
                {usuario.admin && <Route path="usuarios" element={<Usuarios />} />}
                <Route path="configuracoes" element={<Configuracoes />} />
                <Route path="consumo-api" element={<ConsumoApi />} />
                <Route path="*" element={<Navigate to="/" />} />
              </Route>
            </Routes>
          )}
        </BrowserRouter>
      </ProvedorApp>
    </ProvedorAvisos>
  );
}
