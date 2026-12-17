import { useMemo, useState } from "react";
import { CheckCircle2, ClipboardPaste, Copy, ShieldCheck, XCircle } from "lucide-react";
import { api, brl, fmtCnpj } from "../api";
import { Botao, Modal, useAviso } from "./ui";

type Linha = { linha: number; numero: string; data_emissao: string; tomador_doc: string; tomador_nome?: string | null; servico: string; valor: string; erros: string[]; ok: boolean };
type Validacao = { linhas: Linha[]; validas: number; com_erro: number; total: string };

const COLUNAS = ["Número da NF", "Data de emissão", "CNPJ do tomador", "Serviço", "Valor"];
const EXEMPLO = "1025\t05/11/2026\t12.345.678/0001-95\tConsultoria contábil\t1.500,00";

/** Lançamento manual de NFS-e: cola as linhas copiadas do Excel, valida e importa. */
export default function LancamentoManual({ empresaId, empresaNome, onFechar, onImportou }: { empresaId: number; empresaNome: string; onFechar: () => void; onImportou: () => void }) {
  const avisar = useAviso();
  const [texto, setTexto] = useState("");
  const [validacao, setValidacao] = useState<Validacao | null>(null);
  const [ocupado, setOcupado] = useState("");
  const linhasColadas = useMemo(() => texto.split("\n").filter((l) => l.trim()).length, [texto]);

  const validar = async () => {
    setOcupado("validar");
    try {
      setValidacao(await api.post<Validacao>(`/api/empresas/${empresaId}/notas-manuais/validar`, { texto }));
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };

  const importar = async () => {
    setOcupado("importar");
    try {
      const r = await api.post<{ importadas: number; total: string }>(`/api/empresas/${empresaId}/notas-manuais`, { texto });
      avisar("ok", `${r.importadas} nota(s) lançada(s), total de ${brl(r.total)}`);
      onImportou();
      onFechar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };

  const copiarCabecalho = async () => {
    await navigator.clipboard?.writeText(COLUNAS.join("\t") + "\n" + EXEMPLO);
    avisar("ok", "Cabeçalho copiado: cole na primeira linha da sua planilha");
  };

  return (
    <Modal aberto titulo="Lançamento manual de notas fiscais" onFechar={onFechar} largura="max-w-5xl">
      <p className="mb-4 text-sm text-slate-500">Empresa <b className="text-slate-700">{empresaNome}</b>. Copie as linhas no Excel (Ctrl+C) e cole abaixo (Ctrl+V), nesta ordem de colunas:</p>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {COLUNAS.map((c, i) => (
          <span key={c} className="flex items-center gap-1.5 rounded-lg bg-marca-50 px-2.5 py-1 text-xs font-medium text-marca-700 ring-1 ring-marca-100">
            <span className="flex h-4 w-4 items-center justify-center rounded bg-marca-600 text-[10px] text-white">{String.fromCharCode(65 + i)}</span>{c}
          </span>
        ))}
        <button onClick={copiarCabecalho} className="ml-auto flex items-center gap-1 text-xs font-medium text-marca-600 hover:underline"><Copy className="h-3.5 w-3.5" /> Copiar modelo</button>
      </div>

      {!validacao ? (
        <>
          <div className="relative">
            <textarea className="input h-64 resize-y font-mono text-xs leading-5" spellCheck={false} autoFocus value={texto}
              onChange={(e) => setTexto(e.target.value)} placeholder={`${COLUNAS.join("\t")}\n${EXEMPLO}`} />
            {!texto && <ClipboardPaste className="pointer-events-none absolute bottom-4 right-4 h-8 w-8 text-slate-200" />}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-400">
            <span>A linha de cabeçalho é ignorada</span><span>Datas: dd/mm/aaaa</span><span>Valores: 1.500,00 ou 1500.00</span><span>Notas entram como emitidas, na competência da data de emissão</span>
          </div>
          <div className="mt-5 flex items-center justify-end gap-2">
            <span className="mr-auto text-sm text-slate-500">{linhasColadas} linha(s) colada(s)</span>
            <Botao variante="secundario" onClick={onFechar}>Cancelar</Botao>
            <Botao icone={<ShieldCheck className="h-4 w-4" />} disabled={!texto.trim()} carregando={ocupado === "validar"} onClick={validar}>Validar dados</Botao>
          </div>
        </>
      ) : (
        <>
          <div className="mb-3 grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3"><p className="text-xs text-emerald-700">Linhas válidas</p><p className="text-xl font-semibold text-emerald-800">{validacao.validas}</p></div>
            <div className={`rounded-xl border px-4 py-3 ${validacao.com_erro ? "border-rose-200 bg-rose-50" : "border-slate-200 bg-slate-50"}`}><p className={`text-xs ${validacao.com_erro ? "text-rose-700" : "text-slate-500"}`}>Com erro</p><p className={`text-xl font-semibold ${validacao.com_erro ? "text-rose-800" : "text-slate-700"}`}>{validacao.com_erro}</p></div>
            <div className="rounded-xl border border-marca-200 bg-marca-50 px-4 py-3"><p className="text-xs text-marca-700">Total das válidas</p><p className="text-xl font-semibold text-marca-800">{brl(validacao.total)}</p></div>
          </div>
          <div className="max-h-[45vh] overflow-auto rounded-xl border border-slate-200">
            <table className="tabela">
              <thead className="sticky top-0"><tr><th className="w-10" /><th>Linha</th><th>Nº</th><th>Emissão</th><th>Tomador</th><th>Serviço</th><th className="text-right">Valor</th></tr></thead>
              <tbody>
                {validacao.linhas.map((l) => (
                  <tr key={l.linha} className={l.ok ? "" : "bg-rose-50/60"}>
                    <td>{l.ok ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : <XCircle className="h-4 w-4 text-rose-500" />}</td>
                    <td className="text-xs text-slate-400">{l.linha}</td>
                    <td className="font-medium">{l.numero || "—"}</td>
                    <td className="whitespace-nowrap">{/^\d{4}-\d{2}-\d{2}$/.test(l.data_emissao) ? l.data_emissao.split("-").reverse().join("/") : l.data_emissao}</td>
                    <td><p className="whitespace-nowrap font-mono text-xs">{fmtCnpj(l.tomador_doc)}</p>{l.tomador_nome && <p className="max-w-48 truncate text-xs text-slate-400">{l.tomador_nome}</p>}</td>
                    <td>
                      <p className="max-w-64 truncate">{l.servico}</p>
                      {!l.ok && <p className="mt-0.5 text-xs font-medium text-rose-600">{l.erros.join(" · ")}</p>}
                    </td>
                    <td className="text-right tabular-nums">{/^-?\d+(\.\d+)?$/.test(l.valor) ? brl(l.valor) : l.valor}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-5 flex items-center justify-end gap-2">
            {validacao.com_erro > 0 && <p className="mr-auto text-sm text-rose-600">Corrija as linhas em vermelho na planilha e cole de novo. Nada é importado enquanto houver erro.</p>}
            <Botao variante="secundario" onClick={() => setValidacao(null)}>Voltar e editar</Botao>
            <Botao icone={<CheckCircle2 className="h-4 w-4" />} disabled={validacao.com_erro > 0} carregando={ocupado === "importar"} onClick={importar}>
              Importar {validacao.validas} nota(s)
            </Botao>
          </div>
        </>
      )}
    </Modal>
  );
}
