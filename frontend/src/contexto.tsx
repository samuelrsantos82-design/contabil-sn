import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { api, compAtual, Empresa, Usuario } from "./api";

type Ctx = {
  usuario: Usuario | null;
  setUsuario: (u: Usuario | null) => void;
  empresas: Empresa[];
  recarregarEmpresas: () => Promise<void>;
  empresaId: number | null;
  setEmpresaId: (id: number | null) => void;
  empresa: Empresa | undefined;
  /** "Todas as empresas" selecionado no filtro (empresaId = 0) */
  todas: boolean;
  /** Competência principal (menu lateral), salva até o usuário escolher outra. */
  competencia: string;
  setCompetencia: (c: string) => void;
  /** Competência trocada só numa tela (não muda a principal). */
  compTela: { tela: string; comp: string } | null;
  setCompTela: React.Dispatch<React.SetStateAction<{ tela: string; comp: string } | null>>;
};

const C = createContext<Ctx>(null!);
export const useApp = () => useContext(C);

export function ProvedorApp({ usuario, setUsuario, children }: { usuario: Usuario | null; setUsuario: (u: Usuario | null) => void; children: ReactNode }) {
  const [empresas, setEmpresas] = useState<Empresa[]>([]);
  const [empresaId, setEmpresaIdState] = useState<number | null>(() => {
    const v = localStorage.getItem("empresaId");
    return v === null || v === "" ? null : Number(v);
  });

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
    setEmpresaIdState((atual) => (atual === 0 && lista.length ? 0 : atual && lista.some((e) => e.id === atual) ? atual : lista[0]?.id ?? null));
  }, []);

  useEffect(() => {
    if (usuario) recarregarEmpresas().catch(() => {});
  }, [usuario, recarregarEmpresas]);

  const setEmpresaId = (id: number | null) => {
    setEmpresaIdState(id);
    if (id !== null) localStorage.setItem("empresaId", String(id));
  };

  return (
    <C.Provider value={{ usuario, setUsuario, empresas, recarregarEmpresas, empresaId, setEmpresaId, empresa: empresas.find((e) => e.id === empresaId), todas: empresaId === 0 && empresas.length > 0,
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
