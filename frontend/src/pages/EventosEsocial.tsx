import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Building2, CheckCircle2, CloudDownload, Download, FileCode, FileUp, Info, Loader2, Send } from "lucide-react";
import { api, baixar, fmtComp, fmtData } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";
import QuadrosEsocial from "../components/QuadrosEsocial";

type Item = {
  tipo: string; referencia: string; descricao: string; pendencias: string[];
  ultimo: { id: number; situacao: string; assinado: boolean; id_evento: string; gerado_em: string } | null;
};
type Resp = { empresa_id: number; competencia: string; eventos: Item[]; certificado: string | null; ambiente: string; consultas_hoje: number; limite_diario: number };
type Importacao = { importados: Record<string, number>; mensagens: string[]; encontrados?: number; consultas?: number };

const GRUPOS: [string, string, string[]][] = [
  ["Cadastro do empregador", "Enviar uma vez (e quando mudar)", ["S-1000", "S-1005"]],
  ["Tabelas", "Rubricas e lotações", ["S-1010", "S-1020"]],
  ["Sócios com pró-labore", "Trabalhador sem vínculo - início", ["S-2300"]],
  ["Folha do mês", "Remuneração, pagamento e fechamento", ["S-1200", "S-1210", "S-1299"]],
];

/** Trabalhista › Eventos e-Social: o que cada empresa precisa enviar, XML dos eventos e importação. */
export default function EventosEsocial() {
  const { empresa, todas } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [dados, setDados] = useState<Resp | null>(null);
  const [gerando, setGerando] = useState<string | null>(null);
  const [importando, setImportando] = useState(false);
  const [buscando, setBuscando] = useState(false);
  const [resultado, setResultado] = useState<{ titulo: string; linhas: string[] } | null>(null);
  const arquivo = useRef<HTMLInputElement>(null);
  const [aba, setAba] = useState<"envio" | "eventos">("envio");

  const carregar = useCallback(async () => {
    if (!empresa || todas) { setDados(null); return; }
    setDados(await api.get<Resp>(`/api/trabalhista/eventos/${empresa.id}?competencia=${comp}`));
  }, [empresa, todas, comp]);
  useEffect(() => { carregar().catch((e) => avisar("erro", (e as Error).message)); }, [carregar, avisar]);

  const gerar = async (itens?: string[]) => {
    if (!empresa) return;
    setGerando(itens?.[0] ?? "todos");
    try {
      const r = await api.post<{ gerados: number; pendencias: string[]; assinado: boolean }>(`/api/trabalhista/eventos/${empresa.id}/gerar`, { competencia: comp, itens });
      if (r.pendencias.length) setResultado({ titulo: `${r.gerados} XML gerado(s); ${r.pendencias.length} com pendência`, linhas: r.pendencias });
      else avisar("ok", `${r.gerados} XML gerado(s)${r.assinado ? " e assinado(s)" : " (sem assinatura: cadastre o certificado)"}`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setGerando(null);
    }
  };

  const mostrarImportacao = (r: Importacao, titulo: string) => {
    const resumo = Object.entries(r.importados).filter(([, n]) => n).map(([t, n]) => `${t}: ${n}`).join(" · ");
    setResultado({ titulo, linhas: [resumo ? `Importados - ${resumo}` : "Nenhum cadastro importado", ...r.mensagens] });
  };

  const importar = async (files: FileList | null) => {
    if (!files?.length) return;
    setImportando(true);
    try {
      const fd = new FormData();
      fd.append("arquivo", files[0]);
      const r = await api.post<Importacao>(`/api/trabalhista/importar-xml${empresa && !todas ? `?empresa_id=${empresa.id}` : ""}`, fd);
      mostrarImportacao(r, "Importação dos XML do e-Social");
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setImportando(false);
      if (arquivo.current) arquivo.current.value = "";
    }
  };

  const buscarNoEsocial = async () => {
    if (!empresa) return;
    setBuscando(true);
    try {
      const r = await api.post<Importacao>(`/api/trabalhista/eventos/${empresa.id}/buscar-esocial`);
      mostrarImportacao(r, `Busca no e-Social: ${r.encontrados ?? 0} evento(s) de tabela, ${r.consultas ?? 0} consulta(s)`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setBuscando(false);
    }
  };

  const prontos = dados?.eventos.filter((e) => !e.pendencias.length).length ?? 0;
  const gerados = dados?.eventos.filter((e) => e.ultimo && e.ultimo.situacao !== "importado").length ?? 0;

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Eventos e-Social"
        subtitulo="Acompanhe o envio ao e-Social em 3 fases, confira o que falta preencher, gere o XML dos eventos (leiaute S-1.3) e importe cadastros que já estão no e-Social."
        acoes={<>
          <input ref={arquivo} type="file" accept=".xml,.zip" hidden onChange={(e) => importar(e.target.files)} />
          <Botao variante="secundario" icone={<FileUp className="h-4 w-4" />} carregando={importando} onClick={() => arquivo.current?.click()}
            title="XML ou ZIP baixado do e-Social (S-1000, S-1005, S-1010, S-1020, S-2300)">Importar XML</Botao>
          {dados && <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} carregando={buscando} onClick={buscarNoEsocial}
            title={`Busca S-1005, S-1010 e S-1020 pelo webservice de download (consultas hoje: ${dados.consultas_hoje}/${dados.limite_diario})`}>Buscar no e-Social</Botao>}
          {dados && aba === "eventos" && <Botao variante="secundario" icone={<Download className="h-4 w-4" />} disabled={!gerados}
            onClick={() => baixar(`/api/trabalhista/eventos/${empresa!.id}/zip?competencia=${comp}`, `esocial_${empresa!.codigo || empresa!.cnpj}_${comp}.zip`)}>Baixar ZIP</Botao>}
          {dados && aba === "eventos" && <Botao icone={<FileCode className="h-4 w-4" />} carregando={gerando === "todos"} disabled={!prontos} onClick={() => gerar()}>Gerar XML ({prontos})</Botao>}
        </>} />

      <div className="mb-4 flex gap-1 border-b border-slate-200">
        {([["envio", "Acompanhamento do envio"], ["eventos", "Eventos da empresa"]] as const).map(([id, rot]) => (
          <button key={id} onClick={() => setAba(id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${aba === id ? "border-marca-500 text-marca-700" : "border-transparent text-slate-500 hover:text-slate-700"}`}>{rot}</button>
        ))}
      </div>

      {aba === "envio" ? (
        <QuadrosEsocial comp={comp} empresaId={empresa && !todas ? empresa.id : null} aoMudar={() => { if (empresa && !todas) carregar().catch(() => {}); }} />
      ) : (!empresa || todas) ? (
        <Cartao><Vazio icone={<Building2 className="h-6 w-6" />} titulo="Escolha uma empresa" texto="Selecione a empresa no alto da tela para ver os eventos do e-Social dela. A importação de XML funciona com todas as empresas." /></Cartao>
      ) : !dados ? (
        <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
            <span><span className="text-slate-500">Empresa:</span> <b>{empresa.razao_social}</b></span>
            <span><span className="text-slate-500">Competência:</span> <b className="capitalize">{fmtComp(comp)}</b></span>
            <span><span className="text-slate-500">Ambiente:</span> <b>{dados.ambiente}</b></span>
            <span><span className="text-slate-500">Assinatura:</span> {dados.certificado ? <b>{dados.certificado}</b> : <span className="text-amber-600">sem certificado (XML sai sem assinatura)</span>}</span>
          </div>
          {GRUPOS.map(([titulo, dica, tipos]) => {
            const itens = dados.eventos.filter((e) => tipos.includes(e.tipo));
            return (
              <Cartao key={titulo} titulo={titulo} subtitulo={dica} semPadding>
                {itens.length === 0 ? (
                  <p className="px-5 py-4 text-sm text-slate-400">{tipos.includes("S-2300") ? 'Nenhum sócio com "Tem pró-labore?" = Sim.' : tipos.includes("S-1200") ? `Nenhum pró-labore gerado em ${fmtComp(comp)} (Trabalhista › Cadastro Pró-labore).` : "Nada a enviar."}</p>
                ) : (
                  <table className="tabela">
                    <thead><tr><th className="w-24">Evento</th><th className="w-[32%]">Descrição</th><th className="w-[32%]">Situação</th><th>Último XML</th><th className="w-44" /></tr></thead>
                    <tbody>
                      {itens.map((it) => {
                        const chave = `${it.tipo}|${it.referencia}`;
                        return (
                          <tr key={chave}>
                            <td><Selo cor="azul">{it.tipo}</Selo></td>
                            <td>{it.descricao}</td>
                            <td>{it.pendencias.length ? (
                              <div className="flex gap-1.5 text-xs text-amber-700"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /><ul>{it.pendencias.map((p) => <li key={p}>{p}</li>)}</ul></div>
                            ) : <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600"><CheckCircle2 className="h-3.5 w-3.5" />Pronto</span>}</td>
                            <td className="text-xs text-slate-500">{it.ultimo ? (<>
                              {it.ultimo.situacao === "importado" ? <Selo cor="verde">veio do e-Social</Selo> : <Selo cor={it.ultimo.assinado ? "verde" : "amarelo"}>{it.ultimo.assinado ? "assinado" : "sem assinatura"}</Selo>}
                              <span className="ml-1.5">{fmtData(it.ultimo.gerado_em)}</span></>) : "—"}</td>
                            <td className="whitespace-nowrap text-right">
                              {it.ultimo && <button className="mr-1 rounded-lg px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-marca-700"
                                onClick={() => baixar(`/api/trabalhista/eventos/xml/${it.ultimo!.id}`, `${it.tipo}_${it.referencia.replace("/", "-")}.xml`)}>Baixar</button>}
                              <Botao variante="secundario" className="px-2.5! py-1! text-xs" disabled={!!it.pendencias.length} carregando={gerando === chave} onClick={() => gerar([chave])}>Gerar XML</Botao>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </Cartao>
            );
          })}
          <div className="flex gap-2.5 rounded-xl border border-marca-100 bg-marca-50/60 px-4 py-3 text-xs text-marca-800">
            <Info className="mt-0.5 h-4 w-4 shrink-0" />
            <div className="space-y-1">
              <p><b>Envio ao e-Social:</b> na aba <b>Acompanhamento do envio</b> o sistema assina e transmite os eventos pelo webservice (lote assíncrono com o certificado configurado em Configurações › e-Social) e consulta o retorno com o recibo ou o erro de cada evento. Aqui você ainda pode gerar e baixar os XML para conferir ou enviar por outro transmissor.</p>
              <p><b>Ordem de envio:</b> Fase 1 (S-1000, depois S-1005, S-1010 e S-1020) → Fase 2 (S-2300) → Fase 3 (S-1200 e S-1210) → fechamento (S-1299, com a opção de transmitir a DCTFWeb) no Radar e-Social. O ZIP já vem nessa ordem.</p>
              <p><b>Importar do e-Social:</b> "Importar XML" lê o XML/ZIP baixado no portal ou por outro sistema. "Buscar no e-Social" usa o download cirúrgico com o certificado do escritório (S-1005, S-1010 e S-1020; até {dados.limite_diario} consultas por dia e nenhuma do dia 1 ao dia 7).</p>
            </div>
          </div>
        </div>
      )}

      <Modal aberto={!!resultado} titulo={resultado?.titulo ?? ""} onFechar={() => setResultado(null)} largura="max-w-2xl">
        <ul className="max-h-96 space-y-1 overflow-y-auto text-sm text-slate-600">{resultado?.linhas.map((l, i) => <li key={i} className="flex gap-2"><Send className="mt-1 h-3 w-3 shrink-0 text-slate-300" />{l}</li>)}</ul>
        <div className="mt-6 flex justify-end"><Botao onClick={() => setResultado(null)}>Fechar</Botao></div>
      </Modal>
    </>
  );
}
