import { useEffect, useState } from "react";
import { api } from "../api";

/** v0.22.0: conta analítica do plano, como as telas do Contábil mostram. */
export type ContaRef = { id: number; codigo: number | null; classificacao: string; nome: string; natureza?: "D" | "C" };

export const rotuloConta = (c?: ContaRef | null) => (c ? `${c.codigo ?? c.classificacao} · ${c.nome}` : "");

const cache = new Map<number, Promise<ContaRef[]>>();

/** Contas analíticas ativas de um plano (carregadas uma vez por plano). */
export function useContas(planoId?: number | null) {
  const [contas, setContas] = useState<ContaRef[]>([]);
  useEffect(() => {
    if (!planoId) { setContas([]); return; }
    let p = cache.get(planoId);
    if (!p) { p = api.get<ContaRef[]>(`/api/contabil/contas/${planoId}`); cache.set(planoId, p); p.catch(() => cache.delete(planoId)); }
    let vivo = true;
    p.then((l) => vivo && setContas(l)).catch(() => {});
    return () => { vivo = false; };
  }, [planoId]);
  return contas;
}

export const limparCacheContas = () => cache.clear();

/** Seletor de conta analítica: mostra código reduzido, classificação e descrição. */
export function SeletorConta({ contas, valor, onChange, vazio = "Escolha a conta", id, desativado }: {
  contas: ContaRef[]; valor: number | null | undefined; onChange: (id: number | null) => void; vazio?: string; id?: string; desativado?: boolean;
}) {
  return (
    <select id={id} className="input" value={valor ?? ""} disabled={desativado} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">{vazio}</option>
      {contas.map((c) => <option key={c.id} value={c.id}>{c.codigo ?? "—"} · {c.classificacao} · {c.nome}</option>)}
    </select>
  );
}
