import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { api, compAtual, Empresa, Usuario } from "./api";

type Ctx = {
  usuario: Usuario | null;
  setUsuario: (u: Usuario | null) => void;
  /** Empresas da tela: nas telas com competência, só as que já eram clientes nela (Competência início <= competência). */
  empresas: Empresa[];
  /** Todas as empresas cadastradas, sem o filtro da competência. */
  todasEmpresas: Empresa[];
  /** Empresa escolhida no topo que não aparece nesta tela por causa da Competência início. */
  empresaForaDaComp: Empresa | undefined;
  /** Competência que filtra as empresas da tela atual (null = tela sem competência). */
  compFiltro: string | null;
  setCompFiltro: (c: string | null) => void;
  recarregarEmpresas: () => Promise<void>;
  empresaId: number | null;
  /** Escolhe uma empresa (id) ou todas (0/null) no filtro global. */
  setEmpresaId: (id: number | null) => void;
  /** Empresa única do filtro (quando o filtro tem exatamente uma). */
  empresa: Empresa | undefined;
  /** Filtro com mais de uma empresa (todas ou algumas): as telas mostram a lista. */
  todas: boolean;
  /** Filtro de empresas do menu lateral, salvo para todas as telas: null = todas; lista = algumas. */
  filtroEmpresas: number[] | null;
  setFiltroEmpresas: (ids: number[] | null) => void;
  /** A empresa está no filtro? */
  naSelecao: (id: number) => boolean;
  /** Empresas da tela (competência) que estão no filtro. */
  empresasSel: Empresa[];
  /** Competência principal (menu lateral), salva até o usuário escolher outra. */
  competencia: string;
  setCompetencia: (c: string) => void;
  /** Competência trocada só numa tela (não muda a principal). */
  compTela: { tela: string; comp: string } | null;
  setCompTela: React.Dispatch<React.SetStateAction<{ tela: string; comp: string } | null>>;
};

const C = createContext<Ctx>(null!);

/** A empresa já era cliente na competência? Sem Competência início, aparece em todas. */
export const clienteNaCompetencia = (e: Empresa, comp: string) => !e.competencia_inicio || e.competencia_inicio <= comp;
export const useApp = () => useContext(C);

export function ProvedorApp({ usuario, setUsuario, children }: { usuario: Usuario | null; setUsuario: (u: Usuario | null) => void; children: ReactNode }) {
  const [todasEmpresas, setEmpresas] = useState<Empresa[]>([]);
  const [compFiltro, setCompFiltro] = useState<string | null>(null);
  const empresas = useMemo(
    () => (compFiltro ? todasEmpresas.filter((e) => clienteNaCompetencia(e, compFiltro)) : todasEmpresas),
    [todasEmpresas, compFiltro]);
  const [filtroEmpresas, setFiltroState] = useState<number[] | null>(() => {
    try {
      const v = localStorage.getItem("filtroEmpresas");
      if (v !== null) { const a = JSON.parse(v); return Array.isArray(a) && a.length ? a.map(Number) : null; }
    } catch { /* ignora */ }
    const antigo = localStorage.getItem("empresaId"); // até a v0.17.0 o filtro era de uma empresa só
    return antigo && Number(antigo) > 0 ? [Number(antigo)] : null;
  });
  const setFiltroEmpresas = useCallback((ids: number[] | null) => {
    const v = ids && ids.length ? [...new Set(ids)] : null;
    localStorage.setItem("filtroEmpresas", JSON.stringify(v ?? []));
    setFiltroState(v);
  }, []);
  const setEmpresaId = useCallback((id: number | null) => setFiltroEmpresas(id ? [id] : null), [setFiltroEmpresas]);
  const naSelecao = useCallback((id: number) => !filtroEmpresas || filtroEmpresas.includes(id), [filtroEmpresas]);
  const empresasSel = useMemo(() => empresas.filter((e) => naSelecao(e.id)), [empresas, naSelecao]);
  const empresaId = filtroEmpresas?.length === 1 ? filtroEmpresas[0] : todasEmpresas.length ? 0 : null;

  const [competencia, setCompetenciaState] = useState(() => {
    const v = localStorage.getItem("competencia");
    return v && /^\d{4}-\d{2}$/.test(v) ? v : compAtual();
  });
  const [compTela, setCompTela] = useState<{ tela: string; comp: string } | null>(null);
  const setCompetencia = useCallback((c: string) => {
    if (!/^\d{4}-\d{2}$/.test(c)) return;
    localStorage.setItem("competencia", c);
    setCompetenciaState(c);
    setCompTela(null); // a principal mudou: todas as telas voltam a segui-la
  }, []);

  const recarregarEmpresas = useCallback(async () => {
    const lista = await api.get<Empresa[]>("/api/empresas");
    setEmpresas(lista);
    // tira do filtro as empresas que não existem mais
    setFiltroState((atual) => {
      if (!atual) return atual;
      const v = atual.filter((id) => lista.some((e) => e.id === id));
      return v.length ? v : null;
    });
  }, []);

  useEffect(() => {
    if (usuario) recarregarEmpresas().catch(() => {});
  }, [usuario, recarregarEmpresas]);

  return (
    <C.Provider value={{ usuario, setUsuario, empresas, todasEmpresas, compFiltro, setCompFiltro, recarregarEmpresas, empresaId, setEmpresaId,
      empresa: empresaId ? empresas.find((e) => e.id === empresaId) : undefined, todas: empresaId === 0 && empresas.length > 0,
      filtroEmpresas, setFiltroEmpresas, naSelecao, empresasSel,
      empresaForaDaComp: empresaId && !empresas.some((e) => e.id === empresaId) ? todasEmpresas.find((e) => e.id === empresaId) : undefined,
      competencia, setCompetencia, compTela, setCompTela }}>
      {children}
    </C.Provider>
  );
}

/**
 * Competência da tela atual: segue a competência principal (menu lateral). A tela
 * pode trocar, mas a troca vale só para ela e não muda a principal.
 * Devolve [competência, trocar, se está diferente da principal, voltar para a principal].
 */
export function useCompetencia(): [string, (c: string) => void, boolean, () => void] {
  const { competencia, compTela, setCompTela } = useApp();
  const { pathname } = useLocation();
  const comp = compTela && compTela.tela === pathname ? compTela.comp : competencia;
  const trocar = useCallback((c: string) => {
    if (!/^\d{4}-\d{2}$/.test(c)) return;
    setCompTela(c === competencia ? null : { tela: pathname, comp: c });
  }, [competencia, pathname, setCompTela]);
  const voltar = useCallback(() => setCompTela(null), [setCompTela]);
  return [comp, trocar, comp !== competencia, voltar];
}
