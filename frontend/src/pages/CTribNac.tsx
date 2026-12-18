import { ChangeEvent, useEffect, useMemo, useRef, useState } from "react";
import { BookOpenText, FileUp, Info, Loader2, Search } from "lucide-react";
import { api } from "../api";
import { Botao, Cabecalho, Cartao, Paginacao, Selo, useAviso, Vazio } from "../components/ui";

/** v0.19.1: Cadastros > cTribNac da NFS-e. Tabela oficial de códigos de tributação nacional (Anexo B do Sistema Nacional NFS-e). */
type Item = {
  codigo: string; codigo_formatado: string; item_lc116: string | null; descricao: string; incidencia: string | null;
  incidencia_texto: string | null; origem: "embutida" | "importada"; servico_cadastrado: boolean; notas: number;
};
type Lista = { itens: Item[]; total: number; importados: number };
const POR_PAGINA = 50;

export default function CTribNacPagina() {
  const avisar = useAviso();
  const [dados, setDados] = useState<Lista | null>(null);
  const [busca, setBusca] = useState("");
  const [soUsados, setSoUsados] = useState(false);
  const [pagina, setPagina] = useState(1);
  const [importando, setImportando] = useState(false);
  const arquivo = useRef<HTMLInputElement>(null);

  const carregar = () => api.get<Lista>("/api/ctribnac").then(setDados).catch((e) => avisar("erro", e.message));
  useEffect(() => { carregar(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setPagina(1), [busca, soUsados]);

  const filtrados = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    const soNumeros = t.replace(/[\d.\s]/g, "") === "";
    return (dados?.itens ?? [])
      .filter((x) => !soUsados || x.servico_cadastrado || x.notas > 0)
      .filter((x) => !t || (soNumeros && dig ? x.codigo.startsWith(dig) : x.descricao.toLowerCase().includes(t)));
  }, [dados, busca, soUsados]);
  const pagina_ = filtrados.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA);

  const importar = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    setImportando(true);
    try {
      const fd = new FormData();
      fd.append("arquivo", f);
      const r = await api.post<{ lidos: number; novos: number; alterados: number; servicos_atualizados: number }>("/api/ctribnac/importar", fd);
      avisar("ok", `${r.lidos} códigos lidos: ${r.novos} novos e ${r.alterados} com descrição atualizada. ${r.servicos_atualizados} serviço(s) atualizado(s).`);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setImportando(false);
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Cadastros" titulo="cTribNac da NFS-e"
        subtitulo="Códigos de tributação nacional da NFS-e com a descrição oficial. É dela que vem a descrição dos serviços e das notas fiscais."
        acoes={<>
          <input ref={arquivo} type="file" accept=".xlsx,.xlsm,.csv" className="hidden" onChange={importar} />
          <Botao variante="secundario" onClick={() => arquivo.current?.click()} disabled={importando}>
            {importando ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />} Importar planilha oficial
          </Botao>
        </>} />

      <div className="mb-4 flex items-start gap-2 rounded-xl border border-violet-100 bg-violet-50/60 px-4 py-3 text-sm text-slate-600">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-violet-500" />
        <p>
          A tabela já vem cadastrada no sistema ({dados?.total ?? "…"} códigos). Quando a Receita publicar uma versão nova, baixe a planilha
          em <b>gov.br/nfse › Códigos de Tributação Nacional</b> e use <b>Importar planilha oficial</b> (Excel ou CSV): as descrições são
          atualizadas e os serviços cadastrados passam a usar a descrição nova.
          {dados && dados.importados > 0 && <> {dados.importados} código(s) vieram de planilha importada.</>}
        </p>
      </div>

      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-4">
          <div className="relative min-w-64 flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Buscar por código (01.07.01) ou descrição" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" className="h-4 w-4 accent-violet-600" checked={soUsados} onChange={(e) => setSoUsados(e.target.checked)} />
            Só os usados nas notas e serviços
          </label>
          <span className="text-sm text-slate-400">{filtrados.length} código(s)</span>
        </div>
        {!dados ? (
          <div className="flex justify-center py-16"><Loader2 className="h-6 w-6 animate-spin text-violet-500" /></div>
        ) : filtrados.length === 0 ? (
          <Vazio icone={<BookOpenText className="h-6 w-6" />} titulo="Nenhum código encontrado" texto="Confira a busca ou importe a planilha oficial." />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead>
                <tr>
                  <th>Cód. tributação nacional</th>
                  <th>Item LC 116</th>
                  <th>Descrição oficial</th>
                  <th>Incidência do ISS</th>
                  <th className="text-right">Uso</th>
                </tr>
              </thead>
              <tbody>
                {pagina_.map((c) => (
                  <tr key={c.codigo}>
                    <td className="whitespace-nowrap font-mono font-medium text-slate-800">{c.codigo_formatado}</td>
                    <td className="whitespace-nowrap font-mono text-slate-500">{c.item_lc116}</td>
                    <td className="min-w-96 text-slate-700">
                      {c.descricao}
                      {c.origem === "importada" && <span className="ml-2"><Selo cor="azul">importado</Selo></span>}
                    </td>
                    <td className="whitespace-nowrap text-slate-500" title={c.incidencia ?? ""}>{c.incidencia_texto ?? "-"}</td>
                    <td className="whitespace-nowrap text-right">
                      {c.servico_cadastrado && <Selo cor="verde">serviço</Selo>}
                      {c.notas > 0 && <span className="ml-2 text-xs text-slate-500">{c.notas} nota(s)</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Paginacao pagina={pagina} total={filtrados.length} porPagina={POR_PAGINA} onPagina={setPagina} />
      </Cartao>
    </>
  );
}
