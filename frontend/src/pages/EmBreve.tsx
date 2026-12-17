import { Hammer } from "lucide-react";
import { Cabecalho, Cartao, Vazio } from "../components/ui";

/** Tela reservada para módulos que ainda serão desenvolvidos. */
export default function EmBreve({ grupo, titulo, texto }: { grupo: string; titulo: string; texto?: string }) {
  return (
    <>
      <Cabecalho sobretitulo={grupo} titulo={titulo} />
      <Cartao>
        <Vazio icone={<Hammer className="h-6 w-6" />} titulo="Em breve" texto={texto ?? "Este módulo está em desenvolvimento e estará disponível numa próxima versão."} />
      </Cartao>
    </>
  );
}
