import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, Empresa, Usuario } from "./api";

type Ctx = {
  usuario: Usuario | null;
  setUsuario: (u: Usuario | null) => void;
  empresas: Empresa[];
  recarregarEmpresas: () => Promise<void>;
  empresaId: number | null;
  setEmpresaId: (id: number | null) => void;
  empresa: Empresa | undefined;
};

const C = createContext<Ctx>(null!);
export const useApp = () => useContext(C);

export function ProvedorApp({ usuario, setUsuario, children }: { usuario: Usuario | null; setUsuario: (u: Usuario | null) => void; children: ReactNode }) {
  const [empresas, setEmpresas] = useState<Empresa[]>([]);
  const [empresaId, setEmpresaIdState] = useState<number | null>(() => Number(localStorage.getItem("empresaId")) || null);

  const recarregarEmpresas = useCallback(async () => {
    const lista = await api.get<Empresa[]>("/api/empresas");
    setEmpresas(lista);
    setEmpresaIdState((atual) => (atual && lista.some((e) => e.id === atual) ? atual : lista[0]?.id ?? null));
  }, []);

  useEffect(() => {
    if (usuario) recarregarEmpresas().catch(() => {});
  }, [usuario, recarregarEmpresas]);

  const setEmpresaId = (id: number | null) => {
    setEmpresaIdState(id);
    if (id) localStorage.setItem("empresaId", String(id));
  };

  return (
    <C.Provider value={{ usuario, setUsuario, empresas, recarregarEmpresas, empresaId, setEmpresaId, empresa: empresas.find((e) => e.id === empresaId) }}>
      {children}
    </C.Provider>
  );
}
