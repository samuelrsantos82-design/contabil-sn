import { useEffect, useMemo, useRef, useState } from "react";
import { Building2, CloudDownload, Download, FileSpreadsheet, Pencil, Plus, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { api, baixar, brl, compararCodigo, Empresa, fmtCnpj, fmtComp, rotuloAnexo } from "../api";
import { CadastroEmpresa } from "../components/CadastroEmpresa";
import { useApp } from "../contexto";
import { Botao, Cabecalho, CabecalhoOrdenavel, Cartao, Modal, Ordem, Paginacao, Selo, useAviso, Vazio } from "../components/ui";

type ResultadoImportacao = { resumo: Record<string, number>; linhas: { linha: number; codigo?: string; cnpj: string; status: string; mensagem?: string; razao_social?: string }[] };

export function SeloCnae({ c }: { c: { situacao: string | null; anexo: string | null; fator_r: boolean } }) {
  const cor = c.situacao === null ? "slate" : c.situacao === "vedado" ? "vermelho" : c.situacao === "ambiguo" ? "amarelo" : "azul";
  return <Selo cor={cor}>{rotuloAnexo(c)}{c.situacao === "ambiguo" ? " · ambíguo" : ""}</Selo>;
}

export default function Empresas() {
  const { empresas, recarregarEmpresas, setEmpresaId, empresa: selecionada, todas, naSelecao } = useApp();
  const [ordem, setOrdem] = useState<Ordem<"codigo" | "empresa">>({ campo: "codigo", crescente: true });
  const [pagina, setPagina] = useState(1);
  const avisar = useAviso();
  const [cadastro, setCadastro] = useState<{ empresa?: Empresa } | null>(null);
  const [historico, setHistorico] = useState<Empresa | null>(null);
  const [importando, setImportando] = useState(false);
  const [resultado, setResultado] = useState<ResultadoImportacao | null>(null);
  const [busca, setBusca] = useState("");
  const arquivo = useRef<HTMLInputElement>(null);
  const abrir = (e?: Empresa) => setCadastro({ empresa: e });

  const remover = async (e: Empresa) => {
    if (!confirm(`Excluir ${e.razao_social}? Todas as notas e apurações dela serão apagadas.`)) return;
    await api.del(`/api/empresas/${e.id}`);
    await recarregarEmpresas();
    avisar("ok", "Empresa excluída");
  };

  const atualizarCnpj = async (e: Empresa) => {
    try {
      await api.post(`/api/empresas/${e.id}/atualizar-cnpj`);
      await recarregarEmpresas();
      avisar("ok", "Dados atualizados pela Receita");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  const importar = async (files: FileList | null) => {
    if (!files?.length) return;
    const fd = new FormData();
    fd.append("arquivo", files[0]);
    setImportando(true);
    try {
      const r = await api.post<ResultadoImportacao>("/api/empresas/excel/importar", fd);
      setResultado(r);
      await recarregarEmpresas();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setImportando(false);
      if (arquivo.current) arquivo.current.value = "";
    }
  };

  const termo = busca.trim().toLowerCase();
  const digitos = termo.replace(/\D/g, "");
  const filtradas = useMemo(() => {
    const lista = empresas
      .filter((e) => naSelecao(e.id))  // filtro de empresa do topo
      .filter((e) => !termo || `${e.codigo ?? ""} ${e.razao_social} ${e.nome_fantasia ?? ""}`.toLowerCase().includes(termo) || (digitos.length >= 3 && e.cnpj.includes(digitos)));
    lista.sort(ordem.campo === "codigo" ? compararCodigo : (a, b) => a.razao_social.localeCompare(b.razao_social, "pt-BR"));
    if (!ordem.crescente) lista.reverse();
    return lista;
  }, [empresas, todas, selecionada, termo, digitos, ordem, naSelecao]);
  const POR_PAGINA = 25;
  const paginas = Math.max(1, Math.ceil(filtradas.length / POR_PAGINA));
  useEffect(() => { setPagina(1); }, [termo, ordem, todas, selecionada?.id]);
  useEffect(() => { if (pagina > paginas) setPagina(paginas); }, [pagina, paginas]);
  const visiveis = filtradas.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA);

  return (
    <>
      <Cabecalho titulo="Empresas" subtitulo="Clientes do Simples Nacional atendidos pelo escritório" acoes={<>
        <input ref={arquivo} type="file" accept=".xlsx" hidden onChange={(e) => importar(e.target.files)} />
        <Botao variante="secundario" icone={<FileSpreadsheet className="h-4 w-4" />} onClick={() => baixar("/api/empresas/excel/modelo", "modelo_importacao_empresas.xlsx")}>Modelo</Botao>
        <Botao variante="secundario" icone={<Upload className="h-4 w-4" />} carregando={importando} onClick={() => arquivo.current?.click()}>{importando ? "Importando e consultando CNPJs..." : "Importar Excel"}</Botao>
        <Botao variante="secundario" icone={<Download className="h-4 w-4" />} onClick={() => baixar("/api/empresas/excel/exportar", "empresas.xlsx").catch((e) => avisar("erro", e.message))}>Exportar Excel</Botao>
        <Botao icone={<Plus className="h-4 w-4" />} onClick={() => abrir()}>Nova empresa</Botao>
      </>} />
      <Cartao>
        {empresas.length === 0 ? (
          <Vazio icone={<Building2 />} titulo="Nenhuma empresa ainda" texto="Cadastre uma empresa ou importe uma planilha com Código e CNPJ: o resto é preenchido pela Receita." acao={<Botao onClick={() => abrir()}>Cadastrar empresa</Botao>} />
        ) : (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-3">
              <div className="relative w-80">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Buscar por código, nome ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
              </div>
              {!todas && selecionada && (
                <span className="text-xs text-slate-500">Mostrando só a empresa escolhida no topo. Escolha "Todas as empresas" para ver a lista completa.</span>
              )}
              <span className="ml-auto text-sm text-slate-500">{filtradas.length} empresa(s)</span>
            </div>
            <div className="-mx-5 -mb-5 overflow-x-auto">
              <table className="tabela">
                <thead><tr><CabecalhoOrdenavel campo="codigo" ordem={ordem} onOrdem={setOrdem}>Cód.</CabecalhoOrdenavel><CabecalhoOrdenavel campo="empresa" ordem={ordem} onOrdem={setOrdem}>Empresa</CabecalhoOrdenavel><th>CNPJ</th><th>CNAE principal</th><th>Anexo</th><th>Notas</th><th></th></tr></thead>
                <tbody>
                  {visiveis.map((e) => {
                    const p = e.cnaes?.find((c) => c.principal);
                    return (
                      <tr key={e.id}>
                        <td className="font-mono text-xs text-slate-500">{e.codigo ?? "—"}</td>
                        <td><p className="font-medium">{e.razao_social}{!e.ativa && <> <Selo>inativa</Selo></>}</p><p className="text-xs text-slate-500">{e.municipio}{e.uf && `/${e.uf}`}{e.data_abertura && ` · desde ${new Date(e.data_abertura + "T12:00").toLocaleDateString("pt-BR")}`}</p></td>
                        <td className="whitespace-nowrap font-mono text-xs">{fmtCnpj(e.cnpj)}</td>
                        <td className="max-w-72">{p ? <><p className="font-mono text-xs">{p.formatado}</p><p className="truncate text-xs text-slate-500" title={p.descricao ?? ""}>{p.descricao}</p></> : <Selo cor="amarelo">sem CNAE</Selo>}
                          {(e.cnaes?.length ?? 0) > 1 && <p className="text-xs text-slate-400">+{(e.cnaes!.length - 1)} secundário(s)</p>}</td>
                        <td><Selo cor="azul">{e.fator_r ? "III ou V (Fator R)" : `Anexo ${e.anexo_padrao}`}</Selo>{e.anexo_manual && <p className="mt-0.5 text-[11px] text-slate-400">definido à mão</p>}{e.tributacao_anexo === "servico" && <p className="mt-0.5 text-[11px] text-marca-600">conforme anexo do serviço</p>}</td>
                        <td>{e.total_notas}</td>
                        <td className="whitespace-nowrap text-right">
                          <Botao variante="fantasma" onClick={() => atualizarCnpj(e)} title="Atualizar dados pela Receita"><RefreshCw className="h-4 w-4" /></Botao>
                          <Botao variante="fantasma" onClick={() => setHistorico(e)}
                            className={(e.rbt12_meses ?? 0) >= 12 ? "text-marca-600! font-semibold" : (e.rbt12_meses ?? 0) > 0 ? "text-amber-600! font-semibold" : ""}
                            title={(e.rbt12_meses ?? 0) > 0 ? `Receitas anteriores: ${e.rbt12_meses} de 13 meses preenchidos` : "Receitas anteriores: nada preenchido"}>RBT12</Botao>
                          <Botao variante="fantasma" onClick={() => abrir(e)}><Pencil className="h-4 w-4" /></Botao>
                          <Botao variante="fantasma" onClick={() => remover(e)}><Trash2 className="h-4 w-4 text-rose-500" /></Botao>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <Paginacao pagina={pagina} total={filtradas.length} porPagina={POR_PAGINA} onPagina={setPagina} />
            </div>
          </>
        )}
      </Cartao>

      {cadastro && <CadastroEmpresa empresa={cadastro.empresa} onFechar={() => setCadastro(null)}
        onSalvo={async () => { await recarregarEmpresas(); setCadastro(null); }} />}

      <Modal aberto={!!resultado} titulo="Resultado da importação" onFechar={() => setResultado(null)} largura="max-w-2xl">
        {resultado && (
          <>
            <div className="mb-4 flex flex-wrap gap-2">
              <Selo cor="verde">{resultado.resumo.criada} criada(s)</Selo>
              <Selo cor="azul">{resultado.resumo.atualizada} atualizada(s)</Selo>
              {resultado.resumo.pendente > 0 && <Selo cor="amarelo">{resultado.resumo.pendente} sem dados da Receita</Selo>}
              {resultado.resumo.erro > 0 && <Selo cor="vermelho">{resultado.resumo.erro} com erro</Selo>}
            </div>
            <div className="max-h-96 overflow-y-auto">
              <table className="tabela">
                <thead><tr><th>Linha</th><th>Cód.</th><th>CNPJ</th><th>Resultado</th></tr></thead>
                <tbody>
                  {resultado.linhas.map((l) => (
                    <tr key={l.linha}>
                      <td>{l.linha}</td><td>{l.codigo}</td><td className="font-mono text-xs">{fmtCnpj(l.cnpj)}</td>
                      <td className="text-xs">{l.status === "erro" || l.status === "pendente" ? <span className={l.status === "erro" ? "text-rose-600" : "text-amber-600"}>{l.mensagem}</span> : l.razao_social}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {resultado.resumo.pendente > 0 && <p className="mt-3 text-xs text-slate-500">As empresas sem dados foram criadas; use o botão ↻ na lista para consultar de novo.</p>}
          </>
        )}
      </Modal>

      {historico && <ModalHistorico empresa={historico} onFechar={() => { setHistorico(null); recarregarEmpresas(); }} />}
    </>
  );
}

type Linha = { competencia: string; receita: string | null; folha: string | null; receita_sistema?: string | null; fonte_sistema?: string | null };
const FONTE: Record<string, string> = { transmitida: "declarada pelo sistema", "apuração": "apuração do sistema", notas: "notas importadas" };

function ModalHistorico({ empresa, onFechar }: { empresa: Empresa; onFechar: () => void }) {
  const avisar = useAviso();
  const [linhas, setLinhas] = useState<Linha[]>([]);
  const [consultando, setConsultando] = useState(false);
  const [origem, setOrigem] = useState("");

  const consultar = async () => {
    setConsultando(true);
    try {
      const r = await api.post<{ periodo_consultado: string; numero_declaracao?: string; meses: { competencia: string; receita: string | null; folha: string | null }[] }>(
        `/api/empresas/${empresa.id}/receitas-historicas/consultar-serpro`);
      const mapa = Object.fromEntries(r.meses.map((m) => [m.competencia, m]));
      let n = 0;
      setLinhas((ls) => ls.map((l) => {
        const m = mapa[l.competencia];
        if (!m) return l;
        n++;
        return { ...l, receita: m.receita ?? l.receita, folha: m.folha ?? (l.folha || "0") };
      }));
      setOrigem(`Valores da declaração do PGDAS-D de ${fmtComp(r.periodo_consultado)}${r.numero_declaracao ? ` (nº ${r.numero_declaracao})` : ""}. Confira e clique em Salvar.`);
      avisar("ok", `SERPRO: ${n} mês(es) preenchido(s)`);
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  useEffect(() => {
    api.get<Linha[]>(`/api/empresas/${empresa.id}/receitas-historicas`).then(setLinhas);
  }, [empresa.id]);

  const salvar = async () => {
    const vazio = (v: string | null) => (v === null || v === "" ? null : v);
    const itens = linhas.map((l) => ({ competencia: l.competencia, receita: vazio(l.receita), folha: vazio(l.folha) }));
    try {
      await api.put(`/api/empresas/${empresa.id}/receitas-historicas`, itens);
      avisar("ok", "Receitas salvas");
      onFechar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const total = linhas.slice(0, 12).reduce((s, l) => s + Number(l.receita || l.receita_sistema || 0), 0);

  return (
    <Modal aberto titulo={`Receitas anteriores — ${empresa.razao_social}`} onFechar={onFechar} largura="max-w-xl">
      <p className="mb-4 text-sm text-slate-500">
        Informe a receita bruta e a folha (obrigatória no Fator R, pode ser 0) dos meses <b>antes</b> de começar a usar o sistema. Receita em branco usa o valor do próprio sistema (apurações e notas), mostrado em cinza; a cada nova declaração transmitida pelo sistema, o mês é atualizado sozinho.
      </p>
      <div className="mb-3 flex items-center justify-between gap-3 rounded-lg bg-slate-50 p-3">
        <p className="text-xs text-slate-600">{origem || "Busque no Integra Contador a receita bruta e a folha que já foram declaradas no PGDAS-D."}</p>
        <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} carregando={consultando} onClick={consultar}
          title="Consulta a última declaração do PGDAS-D no SERPRO (Integra Contador). Cada consulta pode ter custo no contrato.">Consultar</Botao>
      </div>
      <div className="max-h-96 overflow-y-auto">
        <table className="tabela">
          <thead><tr><th>Mês</th><th>Receita bruta</th><th>Folha de salários</th></tr></thead>
          <tbody>
            {linhas.map((l, i) => (
              <tr key={l.competencia}>
                <td className="capitalize">{fmtComp(l.competencia)}</td>
                {(["receita", "folha"] as const).map((k) => (
                  <td key={k}>
                    <input className="input py-1" type="number" step="0.01" min="0" value={l[k] ?? ""}
                      placeholder={k === "receita" && l.receita_sistema ? Number(l.receita_sistema).toLocaleString("pt-BR", { minimumFractionDigits: 2 }) : ""}
                      onChange={(e) => setLinhas(linhas.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} />
                    {k === "receita" && !l.receita && l.fonte_sistema && <p className="mt-0.5 text-[11px] text-slate-400">{FONTE[l.fonte_sistema] ?? l.fonte_sistema}</p>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 flex items-center justify-between">
        <span className="text-sm text-slate-500">Total dos últimos 12 meses: <b>{brl(total)}</b></span>
        <Botao onClick={salvar}>Salvar</Botao>
      </div>
    </Modal>
  );
}
