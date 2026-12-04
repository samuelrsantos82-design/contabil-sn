import { useCallback, useEffect, useRef, useState } from "react";
import { CloudDownload, FileText, Upload, Download, PlugZap, CheckCircle2, XCircle } from "lucide-react";
import { api, brl, fmtCnpj, fmtComp, fmtData, Nota } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Tentativa = { modo: string; ok: boolean; conectou?: boolean; mensagem?: string; codigo?: string; tecnico?: string; tipo_consulta?: string };
type Teste = {
  empresa: string; ambiente: string; usa_procuracao: boolean;
  certificado: { descricao: string; titular: string; documento: string };
  tentativas: Tentativa[];
};

type Resp = { notas: Nota[]; totais: { quantidade: number; canceladas: number; valor_servico: string; valor_iss: string } };
type Resumo = { nova: number; repetida: number; cancelada: number; ignorado: number; documentos?: number };

export default function Notas() {
  const { empresa, recarregarEmpresas } = useApp();
  const avisar = useAviso();
  const [comps, setComps] = useState<string[]>([]);
  const [comp, setComp] = useState("");
  const [tipo, setTipo] = useState("emitida");
  const [dados, setDados] = useState<Resp | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [testando, setTestando] = useState(false);
  const [teste, setTeste] = useState<Teste | null>(null);
  const arquivo = useRef<HTMLInputElement>(null);

  const carregar = useCallback(async () => {
    if (!empresa) return;
    const cs = await api.get<string[]>(`/api/empresas/${empresa.id}/competencias`);
    setComps(cs);
    const c = comp && cs.includes(comp) ? comp : cs[0] ?? "";
    setComp(c);
    const qs = new URLSearchParams({ ...(c && { competencia: c }), ...(tipo && { tipo }) });
    setDados(await api.get<Resp>(`/api/empresas/${empresa.id}/notas?${qs}`));
  }, [empresa, comp, tipo]);

  useEffect(() => { carregar(); }, [carregar]);

  const resumo = (r: Resumo) =>
    `${r.nova} nova(s), ${r.repetida} já existente(s)${r.cancelada ? `, ${r.cancelada} cancelamento(s)` : ""}${r.ignorado ? `, ${r.ignorado} ignorado(s)` : ""}.`;

  const buscarPortal = async () => {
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
    if (!empresa || !files?.length) return;
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("arquivos", f));
    try {
      const r = await api.post<Resumo>(`/api/empresas/${empresa.id}/importar-xml`, fd);
      avisar("ok", `Importação: ${resumo(r)}`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
    if (arquivo.current) arquivo.current.value = "";
  };

  const mudarAnexo = async (n: Nota, anexo: string) => {
    await api.patch(`/api/notas/${n.id}`, { anexo: anexo || null });
    carregar();
  };

  if (!empresa) return <Vazio icone={<FileText />} titulo="Cadastre uma empresa primeiro" />;

  return (
    <>
      <Cabecalho
        titulo="Notas fiscais de serviço"
        subtitulo={`${empresa.razao_social} · ${fmtCnpj(empresa.cnpj)}`}
        acoes={<>
          <input ref={arquivo} type="file" accept=".xml,.zip" multiple hidden onChange={(e) => enviarXml(e.target.files)} />
          <Botao variante="secundario" icone={<Upload className="h-4 w-4" />} onClick={() => arquivo.current?.click()}>Importar XML/ZIP</Botao>
          <Botao variante="secundario" icone={<PlugZap className="h-4 w-4" />} carregando={testando} onClick={testarPortal}
            title="Verifica se o certificado e a procuração estão funcionando, sem importar nada">Testar conexão</Botao>
          <Botao icone={<CloudDownload className="h-4 w-4" />} carregando={buscando} onClick={buscarPortal}
            title="Usa o certificado do escritório (procuração) ou o da própria empresa">Buscar no Portal Nacional</Botao>
        </>}
      />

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
                {t.ok ? <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" /> : <XCircle className={`h-5 w-5 shrink-0 ${t.conectou ? "text-amber-500" : "text-rose-500"}`} />}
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
            <button key={v} onClick={() => setTipo(v)} className={`rounded-md px-3 py-1.5 text-sm ${tipo === v ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-50"}`}>{r}</button>
          ))}
        </div>
        <div className="w-44"><select className="input" value={comp} onChange={(e) => setComp(e.target.value)}>
          {comps.length === 0 && <option value="">Sem notas</option>}
          {comps.map((c) => <option key={c} value={c} className="capitalize">{fmtComp(c)}</option>)}
        </select></div>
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
          <Vazio icone={<FileText />} titulo="Nenhuma nota neste filtro" texto="Busque no Portal Nacional (com o certificado do escritório, por procuração) ou importe arquivos XML." />
        ) : (
          <div className="-m-5 overflow-x-auto">
            <table className="tabela">
              <thead><tr><th>Nº</th><th>Emissão</th><th>{tipo === "emitida" ? "Tomador" : "Prestador"}</th><th>Serviço</th><th className="text-right">Valor</th><th>ISS</th>{tipo === "emitida" && <th>Anexo</th>}<th></th></tr></thead>
              <tbody>
                {dados.notas.map((n) => (
                  <tr key={n.id} className={n.cancelada ? "opacity-50" : ""}>
                    <td className="font-medium">{n.numero}{n.cancelada && <> <Selo cor="vermelho">cancelada</Selo></>}</td>
                    <td>{fmtData(n.data_emissao)}</td>
                    <td><p className="max-w-56 truncate">{tipo === "emitida" ? n.tomador_nome : n.prestador_nome}</p><p className="font-mono text-xs text-slate-400">{fmtCnpj(tipo === "emitida" ? n.tomador_doc : n.prestador_doc)}</p></td>
                    <td><p className="max-w-64 truncate" title={n.descricao_servico}>{n.descricao_servico}</p><p className="text-xs text-slate-400">{n.codigo_servico}</p></td>
                    <td className="text-right font-medium tabular-nums">{brl(n.valor_servico)}</td>
                    <td>{n.iss_retido ? <Selo cor="amarelo">retido</Selo> : <span className="tabular-nums">{brl(n.valor_iss)}</span>}</td>
                    {tipo === "emitida" && (
                      <td>
                        <select className="rounded border border-slate-200 px-1 py-0.5 text-xs" value={n.anexo ?? ""} onChange={(e) => mudarAnexo(n, e.target.value)}>
                          <option value="">padrão</option>
                          {["I", "II", "III", "IV", "V"].map((a) => <option key={a} value={a}>{a}</option>)}
                        </select>
                      </td>
                    )}
                    <td><a href={`/api/notas/${n.id}/xml`} className="text-slate-400 hover:text-emerald-600" title="Baixar XML"><Download className="h-4 w-4" /></a></td>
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
