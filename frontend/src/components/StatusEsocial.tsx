import { Selo } from "./ui";

export type Situacao = "aceito" | "enviado" | "rejeitado" | "pendente" | "pronto";
export type StatusEvento = {
  situacao: Situacao; recibo: string | null; erro: string | null; cd_resposta?: string | null; enviado_em?: string | null; importado?: boolean;
};
type Cor = "slate" | "verde" | "amarelo" | "vermelho" | "azul";

export const STATUS_ESOCIAL: Record<Situacao, [string, Cor]> = {
  aceito: ["Aceito", "verde"], enviado: ["Enviado, aguardando retorno", "azul"], rejeitado: ["Rejeitado", "vermelho"],
  pendente: ["Cadastro incompleto", "amarelo"], pronto: ["Não enviado", "slate"],
};

/** Selo com a situação do evento no e-Social; o detalhe (recibo ou erro) vai na dica e numa linha abaixo. */
export function SeloEsocial({ st, detalhe = true }: { st: StatusEvento; detalhe?: boolean }) {
  const [rotulo, cor] = STATUS_ESOCIAL[st.situacao] ?? [st.situacao, "slate"];
  const dica = st.situacao === "rejeitado" ? st.erro ?? "" : st.recibo ? `Recibo ${st.recibo}` : "";
  return (
    <span title={dica}>
      <Selo cor={cor}>{rotulo}{st.importado ? " (importado)" : ""}</Selo>
      {detalhe && st.situacao === "rejeitado" && st.erro && <span className="mt-0.5 block max-w-56 truncate text-[11px] text-rose-600">{st.erro}</span>}
    </span>
  );
}
