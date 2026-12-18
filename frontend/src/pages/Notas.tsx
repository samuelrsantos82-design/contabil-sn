import { useCallback, useEffect, useRef, useState } from "react";
import { CloudDownload, FileText, Upload, PlugZap, CheckCircle2, XCircle, PenLine, Trash2, FileSpreadsheet, FolderDown, CalendarRange } from "lucide-react";
import LancamentoManual from "../components/LancamentoManual";
import { api, baixar, brl, fmtCnpj, fmtComp, fmtData, Nota } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Tentativa = { modo: string; ok: boolean; conectou?: boolean; mensagem?: string; codigo?: string; tecnico?: string; tipo_consulta?: string };
type Teste = {
  empresa: string; ambiente: string; usa_procuracao: boolean;
  certificado: { descricao: string; titular: string; documento: string };
  tentativas: Tentativa[];
};

type Resp = { notas: Nota[]; totais: { quantidade: number; canceladas: number; valor_servico: string; valor_iss: string } };
type Resumo = { nova: number; repetida: number; cancelada: number; ignorado: number; documentos?: number };

/** v0.19.1: cTribNac 010701 -> 01.07.01 */
const fmtCodServ = (c?: string) => { const d = (c ?? "").replace(/\D/g, ""); return d.length === 6 ? `${d.slice(0, 2)}.${d.slice(2, 4)}.${d.slice(4)}` : (c ?? ""); };

export default function Notas() {
  const { empresa, empresasSel: empresas, todas, recarregarEmpresas, todasEmpresas, filtroEmpresas, naSelecao } = useApp();
  const eid = todas ? 0 : empresa?.id;
  const [progresso, setProgresso] = useState("");
  const [falhas, setFalhas] = useState<{ nome: string; erro: string }[] | null>(null);
  const avisar = useAviso();
  const [comps, setComps] = useState<string[]>([]);
  const [comp, setComp] = useCompetencia();
  const [tipo, setTipo] = useState("emitida");
  const [dados, setDados] = useState<Resp | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [testando, setTestando] = useState(false);
  const [teste, setTeste] = useState<Teste | null>(null);
  const arquivo = useRef<HTMLInputElement>(null);
  const [manual, setManual] = useState(false);
  // v0.17.6: período por data de emissão (quando preenchido, vale no lugar da competência)
  const [inicio, setInicio] = useState("");
  const [fim, setFim] = useState("");
  const [baixando, setBaixando] = useState("");
  const periodo = !!(inicio || fim);
  const params = () => new URLSearchParams({
    ...(periodo ? { ...(inicio && { inicio }), ...(fim && { fim }) } : { competencia: comp }), ...(tipo && { tipo }),
    ...(eid === 0 && filtroEmpresas ? { empresas: filtroEmpresas.join(",") } : {}),
  });
  const rotuloPeriodo = periodo
    ? `${inicio ? inicio.split("-").reverse().join("/") : "início"} a ${fim ? fim.split("-").reverse().join("/") : "hoje"}`
    : fmtComp(comp);

  const carregar = useCallback(async () => {
    if (eid === undefined) return;
    const cs = await api.get<string[]>(`/api/empresas/${eid}/competencias`);
    setComps(cs);
    if (inicio && fim && inicio > fim) return;
    const r = await api.get<Resp>(`/api/empresas/${eid}/notas?${params()}`);
    if (eid === 0 && filtroEmpresas) {
      // filtro do menu lateral com algumas empresas: a lista e os totais ficam só com elas
      const notas = r.notas.filter((n) => n.empresa_id !== undefined && naSelecao(n.empresa_id));
      const validas = notas.filter((n) => !n.cancelada);
      const soma = (k: "valor_servico" | "valor_iss") => validas.reduce((t, n) => t + Number(n[k] || 0), 0).toFixed(2);
      setDados({ notas, totais: { quantidade: notas.length, canceladas: notas.length - validas.length, valor_servico: soma("valor_servico"), valor_iss: soma("valor_iss") } });
    } else setDados(r);
  }, [eid, comp, tipo, filtroEmpresas, naSelecao, inicio, fim]); // eslint-disable-line react-hooks/exhaustive-deps

  const exportar = async () => {
    setBaixando("excel");
    try { await baixar(`/api/empresas/${eid}/notas/exportar?${params()}`, `notas_${tipo}_${periodo ? `${inicio || "inicio"}_a_${fim || "hoje"}` : comp}.xlsx`); }
    catch (e) { avisar("erro", (e as Error).message); } finally { setBaixando(""); }
  };
  const lote = async () => {
    setBaixando("lote");
    const ids = (dados?.notas ?? []).filter((n) => !n.manual).map((n) => n.id).join(",");
    try { await baixar(`/api/empresas/${eid}/notas/lote-xml?${params()}&ids=${ids}`, `notas_xml_${periodo ? `${inicio || "inicio"}_a_${fim || "hoje"}` : comp}.zip`); }
    catch (e) { avisar("erro", (e as Error).message); } finally { setBaixando(""); }
  };
  const comXml = (dados?.notas ?? []).filter((n) => !n.manual).length;

  useEffect(() => { carregar(); }, [carregar]);

  const resumo = (r: Resumo) =>
    `${r.nova} nova(s), ${r.repetida} já existente(s)${r.cancelada ? `, ${r.cancelada} cancelamento(s)` : ""}${r.ignorado ? `, ${r.ignorado} ignorado(s)` : ""}.`;

  const buscarTodas = async () => {
    setBuscando(true);
    const ativas = empresas.filter((e) => e.ativa);
    const soma: Resumo = { nova: 0, repetida: 0, cancelada: 0, ignorado: 0 };
    const erros: { nome: string; erro: string }[] = [];
    for (const [i, e] of ativas.entries()) {
      setProgresso(`${i + 1}/${ativas.length}`);
      try {
        const r = await api.post<Resumo>(`/api/empresas/${e.id}/importar-nfse`);
        soma.nova += r.nova; soma.repetida += r.repetida; soma.cancelada += r.cancelada; soma.ignorado += r.ignorado;
      } catch (ex) {
        erros.push({ nome: `${e.codigo ? e.codigo + " · " : ""}${e.razao_social}`, erro: (ex as Error).message });
      }
    }
    setProgresso("");
    setBuscando(false);
    avisar(erros.length ? "erro" : "ok", `Portal Nacional (${ativas.length} empresas): ${resumo(soma)}${erros.length ? ` ${erros.length} empresa(s) com erro.` : ""}`);
    if (erros.length) setFalhas(erros);
    await recarregarEmpresas();
    await carregar();
  };

  const buscarPortal = async () => {
    if (todas) return buscarTodas();
    if (!empresa) return;
    setBuscando(true);
    try {
      const r = await api.post<Resumo>(`/api/empresas/${empresa.id}/importar-nfse`);
      avisar("ok", `Portal Nacional: ${resumo(r)}`);
      await recarregarEmpresas();
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setBuscando(false);
    }
  };

  const testarPortal = async () => {
    if (!empresa) return;
    setTestando(true);
    try {
      setTeste(await api.post<Teste>(`/api/empresas/${empresa.id}/testar-portal`));
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setTestando(false);
    }
  };

  const enviarXml = async (files: FileList | null) => {
    if (eid === undefined || !files?.length) return;
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("arquivos", f));
    try {
      const r = await api.post<Resumo>(`/api/empresas/${eid}/importar-xml`, fd);
      avisar("ok", `Importação: ${resumo(r)}`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
    if (arquivo.current) arquivo.current.value = "";
  };

  // v0.18.0: o anexo vem da regra da empresa; só dá para tirar o anexo escolhido à mão em versões anteriores
  const tirarAnexoManual = async (n: Nota) => {
    try {
      await api.patch(`/api/notas/${n.id}`, { anexo: null });
      avisar("ok", "A nota volta a seguir a Tributação Simples Nacional da empresa");
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const excluir = async (n: Nota) => {
    if (!window.confirm(`Excluir a nota ${n.numero} lançada manualmente?`)) return;
    try {
      await api.del(`/api/notas/${n.id}`);
      avisar("ok", "Nota excluída");
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  if (!empresa && !todas) return <Vazio icone={<FileText />} titulo={todasEmpresas.length ? "Escolha uma empresa no seletor do topo" : "Cadastre uma empresa primeiro"} />;

  return (
    <>
      <Cabecalho
        titulo="Notas fiscais de serviço"
        subtitulo={todas ? `Todas as empresas (${empresas.length})` : `${empresa!.razao_social} · ${fmtCnpj(empresa!.cnpj)}`}
        acoes={<>
          <input ref={arquivo} type="file" accept=".xml,.zip" multiple hidden onChange={(e) => enviarXml(e.target.files)} />
          <Botao variante="secundario" icone={<Upload className="h-4 w-4" />} onClick={() => arquivo.current?.click()}>Importar XML/ZIP</Botao>
          <Botao variante="secundario" icone={<PenLine className="h-4 w-4" />} disabled={todas} onClick={() => setManual(true)}
            title={todas ? "Escolha uma empresa no topo para lançar notas manualmente" : "Colar notas de uma planilha do Excel"}>Manual</Botao>
          {!todas && <Botao variante="secundario" icone={<PlugZap className="h-4 w-4" />} carregando={testando} onClick={testarPortal}
            title="Verifica se o certificado e a procuração estão funcionando, sem importar nada">Testar conexão</Botao>}
          <Botao icone={<CloudDownload className="h-4 w-4" />} carregando={buscando} onClick={buscarPortal}
            title={todas ? "Busca as notas de todas as empresas, uma por vez" : "Usa o certificado do escritório (procuração) ou o da própria empresa"}>
            {todas ? `Buscar no Portal (todas)${progresso ? ` ${progresso}` : ""}` : "Buscar no Portal Nacional"}</Botao>
        </>}
      />

      {manual && empresa && <LancamentoManual empresaId={empresa.id} empresaNome={empresa.razao_social} onFechar={() => setManual(false)} onImportou={carregar} />}

      <Modal aberto={!!falhas} titulo="Empresas que não foram buscadas" onFechar={() => setFalhas(null)} largura="max-w-2xl">
        <div className="max-h-[60vh] space-y-3 overflow-y-auto text-sm">
          {falhas?.map((f, i) => (
            <div key={i} className="rounded-lg border border-rose-100 bg-rose-50/50 p-3">
              <p className="font-medium">{f.nome}</p>
              <p className="text-slate-600">{f.erro}</p>
            </div>
          ))}
        </div>
      </Modal>

      <Modal aberto={!!teste} titulo="Teste de conexão com o Portal Nacional" onFechar={() => setTeste(null)} largura="max-w-xl">
        {teste && (
          <div className="space-y-4 text-sm">
            <div className="rounded-lg bg-slate-50 p-3">
              <p><span className="text-slate-500">Empresa:</span> <b>{fmtCnpj(teste.empresa)}</b></p>
              <p><span className="text-slate-500">Certificado usado:</span> <b>{teste.certificado.titular}</b> ({fmtCnpj(teste.certificado.documento)})</p>
              <p><span className="text-slate-500">Forma de acesso:</span> {teste.usa_procuracao ? "procuração do cliente para o escritório" : "certificado da própria empresa"}</p>
              {teste.ambiente !== "producao" && <p className="text-amber-600">Ambiente de testes (produção restrita)</p>}
            </div>
            {teste.tentativas.map((t, i) => (
              <div key={i} className="flex gap-3">
                {t.ok ? <CheckCircle2 className="h-5 w-5 shrink-0 text-marca-600" /> : <XCircle className={`h-5 w-5 shrink-0 ${t.conectou ? "text-amber-500" : "text-rose-500"}`} />}
                <div>
                  <p className="font-medium">{t.modo}{t.tipo_consulta && <span className="font-normal text-slate-500"> · acesso por {t.tipo_consulta}</span>}</p>
                  <p className="text-slate-700">{t.mensagem}</p>
                  {t.tecnico && <p className="mt-1 break-all font-mono text-xs text-slate-400">{t.codigo ? `${t.codigo}: ` : ""}{t.tecnico}</p>}
                </div>
              </div>
            ))}
            <p className="text-xs text-slate-500">Se der erro, tire um print desta janela e envie para o suporte.</p>
          </div>
        )}
      </Modal>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          {[["emitida", "Emitidas (receita)"], ["recebida", "Recebidas (tomadas)"]].map(([v, r]) => (
            <button key={v} onClick={() => setTipo(v)} className={`rounded-md px-3 py-1.5 text-sm ${tipo === v ? "bg-marca-600 text-white" : "text-slate-600 hover:bg-slate-50"}`}>{r}</button>
          ))}
        </div>
        <div className="flex items-center gap-2 text-sm text-slate-500" title="Filtra pela data de emissão; vale no lugar da competência">
          <CalendarRange className="h-4 w-4" />
          <input type="date" className="input w-40! py-1.5" value={inicio} max={fim || undefined} onChange={(e) => setInicio(e.target.value)} aria-label="Data início" />
          <span>até</span>
          <input type="date" className="input w-40! py-1.5" value={fim} min={inicio || undefined} onChange={(e) => setFim(e.target.value)} aria-label="Data fim" />
          {periodo && <button className="text-xs font-medium text-marca-600 hover:underline" onClick={() => { setInicio(""); setFim(""); }}>limpar</button>}
        </div>
        {comps.length > 0 && !periodo && (
          <div className="w-56" title="Troca a competência só nesta tela"><select className="input" value={comps.includes(comp) ? comp : ""} onChange={(e) => e.target.value && setComp(e.target.value)}>
            {!comps.includes(comp) && <option value="">Ir para mês com notas…</option>}
            {comps.map((c) => <option key={c} value={c} className="capitalize">{fmtComp(c)} (tem notas)</option>)}
          </select></div>
        )}
        <div className="flex gap-2">
          <Botao variante="secundario" icone={<FileSpreadsheet className="h-4 w-4" />} carregando={baixando === "excel"} disabled={!dados?.notas.length}
            onClick={exportar} title="Baixa a tabela de notas desta tela em Excel">Exportar</Botao>
          <Botao variante="secundario" icone={<FolderDown className="h-4 w-4" />} carregando={baixando === "lote"} disabled={comXml < 2}
            onClick={lote} title={comXml < 2 ? "Precisa de mais de uma nota com XML na tela" : `Baixa o XML das ${comXml} notas da tela num ZIP`}>Lote</Botao>
        </div>
        {dados && (
          <div className="ml-auto flex gap-6 text-sm">
            <span><span className="text-slate-500">Notas:</span> <b>{dados.totais.quantidade}</b>{dados.totais.canceladas > 0 && <span className="text-rose-500"> ({dados.totais.canceladas} canc.)</span>}</span>
            <span><span className="text-slate-500">Total serviços:</span> <b>{brl(dados.totais.valor_servico)}</b></span>
            <span><span className="text-slate-500">ISS:</span> <b>{brl(dados.totais.valor_iss)}</b></span>
          </div>
        )}
      </div>

      <Cartao>
        {!dados || dados.notas.length === 0 ? (
          <Vazio icone={<FileText />} titulo={periodo ? `Nenhuma nota de ${rotuloPeriodo}` : `Nenhuma nota em ${fmtComp(comp)}`} texto="Busque no Portal Nacional (com o certificado do escritório, por procuração) ou importe arquivos XML." />
        ) : (
          <div className="-m-5 overflow-x-auto">
            <table className="tabela">
              <thead><tr>{todas && <th>Empresa</th>}<th>Nº</th><th>Emissão</th><th>{tipo === "emitida" ? "Tomador" : "Prestador"}</th><th>Serviço</th><th className="text-right">Valor</th><th>ISS</th>{tipo === "emitida" && <th title="Anexo do Simples Nacional usado no DAS desta nota. Vem da Tributação Simples Nacional da empresa (Empresas › Atividades): anexo padrão automático ou conforme anexo do serviço">Anexo do Simples</th>}<th>Baixar</th></tr></thead>
              <tbody>
                {dados.notas.map((n) => (
                  <tr key={n.id} className={n.cancelada ? "opacity-50" : ""}>
                    {todas && <td><p className="max-w-44 truncate text-xs font-medium" title={n.empresa_nome}>{n.empresa_nome}</p></td>}
                    <td className="whitespace-nowrap font-medium">{n.numero}{n.cancelada && <> <Selo cor="vermelho">cancelada</Selo></>}{n.manual && <> <Selo cor="azul">manual</Selo></>}</td>
                    <td>{fmtData(n.data_emissao)}</td>
                    <td><p className="max-w-56 truncate">{tipo === "emitida" ? n.tomador_nome : n.prestador_nome}</p><p className="font-mono text-xs text-slate-400">{fmtCnpj(tipo === "emitida" ? n.tomador_doc : n.prestador_doc)}</p></td>
                    <td><p className="max-w-64 truncate" title={n.descricao_oficial ? `${n.descricao_servico}\n\nNa NFS-e: ${n.descricao_nf ?? "-"}` : n.descricao_servico}>{n.descricao_servico}</p><p className="font-mono text-xs text-slate-400">{fmtCodServ(n.codigo_servico)}{n.codigo_servico && !n.descricao_oficial && <span className="ml-1 font-sans text-amber-600">· fora da tabela cTribNac</span>}</p></td>
                    <td className="text-right font-medium tabular-nums">{brl(n.valor_servico)}</td>
                    <td>{n.iss_retido ? <Selo cor="amarelo">retido</Selo> : <span className="tabular-nums">{brl(n.valor_iss)}</span>}</td>
                    {tipo === "emitida" && (
                      <td>
                        <CelulaAnexo n={n} onTirar={() => tirarAnexoManual(n)} />
                      </td>
                    )}
                    <td className="whitespace-nowrap">
                      <span className="inline-flex items-center gap-1">
                        {!n.manual && <a href={`/api/notas/${n.id}/xml`} className="rounded border border-slate-200 px-1.5 py-0.5 text-[11px] font-medium text-slate-600 hover:border-marca-300 hover:text-marca-700" title="Baixar o XML da nota">XML</a>}
                        <a href={`/api/notas/${n.id}/pdf`} className="rounded border border-slate-200 px-1.5 py-0.5 text-[11px] font-medium text-slate-600 hover:border-marca-300 hover:text-marca-700" title="Baixar a nota em PDF (espelho gerado pelo sistema)">PDF</a>
                        {n.manual && <button onClick={() => excluir(n)} className="ml-1 text-slate-400 hover:text-rose-600" title="Excluir nota lançada manualmente"><Trash2 className="h-4 w-4" /></button>}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Cartao>
    </>
  );
}

/** v0.18.0: anexo do Simples da nota, pela Tributação Simples Nacional da empresa. */
function CelulaAnexo({ n, onTirar }: { n: Nota; onTirar: () => void }) {
  const o = n.anexo_origem;
  const regra = n.anexo_regra === "servico" ? "Conforme serviço" : "Padrão automático";
  const sub = o === "nota" ? "escolhido à mão na nota" : o === "servico" ? "do serviço" : o === "servico_sem_anexo" ? "serviço sem anexo: padrão" : o === "servico_sem_cadastro" ? "serviço sem cadastro: padrão" : "padrão da empresa";
  const alerta = o === "servico_sem_anexo" || o === "servico_sem_cadastro";
  return (
    <div className="whitespace-nowrap" title={`${regra}: ${sub}. Para mudar, use Empresas › Atividades › Tributação Simples Nacional${n.anexo_regra === "servico" ? " ou Tributário › Serviço" : ""}.`}>
      <Selo cor={o === "nota" ? "amarelo" : alerta ? "amarelo" : n.anexo_regra === "servico" ? "verde" : "azul"}>{n.anexo_exibe ?? "—"}</Selo>
      <p className={`mt-0.5 text-[11px] ${alerta ? "text-amber-600" : "text-slate-400"}`}>
        {sub}
        {o === "nota" && <button onClick={onTirar} className="ml-1 font-medium text-marca-600 hover:underline">seguir a regra</button>}
      </p>
    </div>
  );
}
