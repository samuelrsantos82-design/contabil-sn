import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Building2, Calculator, CircleAlert, Download, FlaskConical, Info, Pencil, ReceiptText, RotateCcw, Search, Server, Tags } from "lucide-react";
import { api, baixar, brl, fmtCnpj, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Kpi, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { Colunas } from "../components/graficos";

type Cat = "consulta" | "emissao" | "declaracao";
const CATS: Cat[] = ["consulta", "emissao", "declaracao"];
const NOME: Record<Cat, string> = { consulta: "Consulta", emissao: "Emissão", declaracao: "Declaração" };
const EXEMPLO: Record<Cat, string> = {
  consulta: "Recibo, declaração, extrato e consultas do Radar PGDAS",
  emissao: "Gerar DAS",
  declaracao: "Calcular no SERPRO e transmitir o PGDAS-D",
};
type Faixa = [number | null, number];
type Tabela = Record<Cat, Faixa[]>;
type Precos = { tabela: Tabela; personalizada: boolean; fonte: string };
type LinhaCusto = { quantidade: number; faixa: number; preco: number; valor: number };
type Custo = { categorias: Record<Cat, LinhaCusto>; total: number };
type PorEmpresa = { empresa_id: number | null; codigo?: string | null; razao_social: string; cnpj: string; consulta: number; emissao: number; declaracao: number; total: number; erros: number; demonstracao: number; valor: number; ultima: string | null };
type Resumo = {
  mes: string; precos: Precos; custo: Custo; modo_teste: boolean | null;
  totais: { chamadas: number; cobraveis: number; demonstracao: number; erros: number; empresas: number };
  por_empresa: PorEmpresa[];
  por_servico: { servico: string; nome: string; categoria: Cat; quantidade: number; erros: number; demonstracao: number }[];
  por_dia: { dia: string; quantidade: number }[];
  historico: ({ mes: string; valor: number } & Record<Cat, number>)[];
};
type Chamada = { id: number; data_hora: string; codigo?: string | null; razao_social: string; cnpj: string; nome_servico: string; categoria: Cat; ok: boolean; status_http: number | null; mensagem: string | null; demonstracao: boolean; cobravel: boolean };

const mesHoje = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const preco = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL", minimumFractionDigits: 2, maximumFractionDigits: 4 });
const num = (v: number) => v.toLocaleString("pt-BR");
const fmtHora = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

/** Mesma regra do backend: todo o mês sai pelo preço da faixa atingida. */
function faixaDe(faixas: Faixa[], q: number): [number, number] {
  for (let i = 0; i < faixas.length; i++) if (faixas[i][0] === null || q <= (faixas[i][0] as number)) return [i + 1, faixas[i][1]];
  return [faixas.length, faixas[faixas.length - 1][1]];
}
function calcular(tab: Tabela, q: Record<Cat, number>): Custo {
  const categorias = {} as Record<Cat, LinhaCusto>;
  let total = 0;
  for (const c of CATS) {
    const [faixa, p] = q[c] ? faixaDe(tab[c], q[c]) : [1, tab[c][0][1]];
    const valor = Math.round(q[c] * p * 100) / 100;
    categorias[c] = { quantidade: q[c], faixa, preco: p, valor };
    total += valor;
  }
  return { categorias, total: Math.round(total * 100) / 100 };
}
const rotuloFaixa = (faixas: Faixa[], i: number) => {
  const de = i === 0 ? 1 : (faixas[i - 1][0] as number) + 1;
  return faixas[i][0] === null ? `Acima de ${num(de - 1)}` : `De ${num(de)} até ${num(faixas[i][0] as number)}`;
};

export default function ConsumoApi() {
  const { usuario } = useApp();
  const avisar = useAviso();
  const [mes, setMes] = useState(mesHoje());
  const [dados, setDados] = useState<Resumo | null>(null);
  const [busca, setBusca] = useState("");
  const [detalhe, setDetalhe] = useState<PorEmpresa | null>(null);
  const [editar, setEditar] = useState(false);

  const carregar = useCallback(() => {
    api.get<Resumo>(`/api/consumo-api?mes=${mes}`).then(setDados).catch((e) => avisar("erro", (e as Error).message));
  }, [mes, avisar]);
  useEffect(() => { setDados(null); carregar(); }, [carregar]);

  const empresas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (dados?.por_empresa ?? []).filter((l) => !t || `${l.codigo ?? ""} ${l.razao_social}`.toLowerCase().includes(t) || (dig.length >= 3 && l.cnpj.includes(dig)));
  }, [dados, busca]);

  const t = dados?.totais;
  const medio = t && t.empresas ? dados!.custo.total / t.empresas : 0;

  return (
    <>
      <Cabecalho sobretitulo="Sistemas" titulo="Consumo API"
        subtitulo="Quanto o escritório está usando do Integra Contador (SERPRO) e o valor estimado da fatura"
        acoes={<>
          <div className="w-44" title="Mês do consumo (data da chamada)"><input type="month" className="input" value={mes} onChange={(e) => e.target.value && setMes(e.target.value)} /></div>
          <Botao variante="secundario" icone={<Download className="h-4 w-4" />} onClick={() => baixar(`/api/consumo-api/planilha?mes=${mes}`, `consumo_api_${mes}.xlsx`).catch((e) => avisar("erro", (e as Error).message))}>Baixar planilha</Botao>
        </>} />

      {dados?.modo_teste && (
        <div className="mb-4 flex gap-2 rounded-xl border border-sky-200 bg-sky-50 p-3 text-sm text-sky-800">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" />
          <span>O Integra Contador está em <b>modo demonstração</b> (Configurações). As chamadas aparecem aqui, mas não têm custo e ficam fora do valor estimado.</span>
        </div>
      )}

      {!dados ? <Cartao><p className="py-10 text-center text-sm text-slate-400">Carregando…</p></Cartao> : (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi destaque icone={<ReceiptText />} rotulo={`Valor estimado · ${fmtComp(mes)}`} valor={brl(dados.custo.total)} rodape="Pela faixa de consumo do mês" />
            <Kpi icone={<Activity />} rotulo="Requisições cobradas" valor={num(t!.cobraveis)}
              rodape={`${num(t!.chamadas)} no total${t!.demonstracao ? ` · ${num(t!.demonstracao)} demonstração` : ""}`} />
            <Kpi icone={<Building2 />} tom="verde" rotulo="Empresas atendidas" valor={num(t!.empresas)} rodape={t!.empresas ? `${brl(medio)} por empresa, em média` : "Nenhuma chamada cobrada"} />
            <Kpi icone={<CircleAlert />} tom={t!.erros ? "rosa" : "azul"} rotulo="Chamadas com erro" valor={num(t!.erros)} rodape="Contam se chegaram ao SERPRO" />
          </div>

          <div className="mb-6 grid gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Cartao titulo="Consumo por categoria" subtitulo="O SERPRO cobra cada requisição; o preço cai conforme a faixa atingida no mês" icone={<Tags />} semPadding>
              <div className="overflow-x-auto">
                <table className="tabela">
                  <thead><tr><th>Categoria</th><th className="text-right">Requisições</th><th>Faixa</th><th className="text-right">Preço unit.</th><th className="text-right">Valor</th><th>Próxima faixa</th></tr></thead>
                  <tbody>
                    {CATS.map((c) => {
                      const l = dados.custo.categorias[c];
                      const faixas = dados.precos.tabela[c];
                      const prox = faixas[l.faixa - 1]?.[0];
                      return (
                        <tr key={c}>
                          <td><p className="font-medium text-slate-800">{NOME[c]}</p><p className="text-xs text-slate-400">{EXEMPLO[c]}</p></td>
                          <td className="text-right font-semibold tabular-nums">{num(l.quantidade)}</td>
                          <td><Selo cor="azul">Faixa {l.faixa}</Selo><p className="mt-0.5 text-[11px] text-slate-400">{rotuloFaixa(faixas, l.faixa - 1)}</p></td>
                          <td className="text-right tabular-nums">{preco(l.preco)}</td>
                          <td className="text-right font-semibold tabular-nums">{brl(l.valor)}</td>
                          <td className="text-xs text-slate-500">{prox != null ? <>faltam <b>{num(prox - l.quantidade + 1)}</b> para {preco(faixas[l.faixa][1])}</> : "Última faixa"}</td>
                        </tr>
                      );
                    })}
                    <tr className="font-semibold"><td>Total</td><td className="text-right tabular-nums">{num(t!.cobraveis)}</td><td></td><td></td><td className="text-right tabular-nums">{brl(dados.custo.total)}</td><td></td></tr>
                  </tbody>
                </table>
              </div>
            </Cartao>
            <Cartao titulo="Últimos 6 meses" subtitulo="Valor estimado por mês" icone={<Activity />}>
              <Colunas altura={200} formatar={(v) => brl(v)} dados={dados.historico.map((h) => ({
                rotulo: fmtComp(h.mes).replace("/20", "/"), valor: h.valor, destaque: h.mes === mes,
                dica: <><b>{fmtComp(h.mes)}</b><br />{brl(h.valor)}<br />{h.consulta} consulta(s) · {h.emissao} emissão(ões) · {h.declaracao} declaração(ões)</>,
              }))} />
            </Cartao>
          </div>

          <Cartao className="mb-6" titulo="Consumo por empresa" subtitulo="Clique numa empresa para ver cada chamada" icone={<Building2 />} semPadding
            acoes={<div className="relative w-64"><Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Código, empresa ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} /></div>}>
            {empresas.length === 0 ? (
              <Vazio icone={<Server className="h-6 w-6" />} titulo={busca ? "Nenhuma empresa encontrada" : "Nenhuma chamada neste mês"} texto={busca ? undefined : "As chamadas ao Integra Contador (apuração, DAS, Radar PGDAS) passam a ser registradas a partir da versão 0.11.0."} />
            ) : (
              <div className="overflow-x-auto">
                <table className="tabela">
                  <thead><tr><th>Código</th><th>Empresa</th><th className="text-right">Consultas</th><th className="text-right">Emissões</th><th className="text-right">Declarações</th><th className="text-right">Total</th><th className="text-right">Erros</th><th className="text-right">Valor estimado</th><th>Última chamada</th></tr></thead>
                  <tbody>
                    {empresas.map((l) => (
                      <tr key={l.cnpj} className="cursor-pointer" onClick={() => setDetalhe(l)}>
                        <td className="tabular-nums text-slate-500">{l.codigo ?? "—"}</td>
                        <td><p className="max-w-80 truncate font-medium text-slate-800">{l.razao_social}</p><p className="text-xs text-slate-400">{fmtCnpj(l.cnpj)}{l.demonstracao ? ` · ${l.demonstracao} demonstração` : ""}</p></td>
                        <td className="text-right tabular-nums">{l.consulta || "—"}</td>
                        <td className="text-right tabular-nums">{l.emissao || "—"}</td>
                        <td className="text-right tabular-nums">{l.declaracao || "—"}</td>
                        <td className="text-right font-semibold tabular-nums">{l.total}</td>
                        <td className={`text-right tabular-nums ${l.erros ? "text-rose-600" : "text-slate-400"}`}>{l.erros || "—"}</td>
                        <td className="text-right font-semibold tabular-nums">{brl(l.valor)}</td>
                        <td className="whitespace-nowrap text-xs text-slate-500">{l.ultima ? fmtHora(l.ultima) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Cartao>

          <div className="mb-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <Cartao titulo="Consumo por serviço" icone={<Server />} semPadding>
              {dados.por_servico.length === 0 ? <p className="px-5 py-8 text-center text-sm text-slate-400">Nenhuma chamada neste mês.</p> : (
                <table className="tabela">
                  <thead><tr><th>Serviço</th><th>Categoria</th><th className="text-right">Cobradas</th><th className="text-right">Erros</th><th className="text-right">Demonstração</th></tr></thead>
                  <tbody>
                    {dados.por_servico.map((s) => (
                      <tr key={s.servico}>
                        <td><p className="font-medium text-slate-800">{s.nome}</p><p className="font-mono text-[11px] text-slate-400">{s.servico}</p></td>
                        <td>{NOME[s.categoria]}</td>
                        <td className="text-right font-semibold tabular-nums">{s.quantidade}</td>
                        <td className={`text-right tabular-nums ${s.erros ? "text-rose-600" : "text-slate-400"}`}>{s.erros || "—"}</td>
                        <td className="text-right tabular-nums text-slate-500">{s.demonstracao || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Cartao>
            <Simulador precos={dados.precos} atual={dados.custo} empresasAtuais={t!.empresas} />
          </div>

          <Cartao titulo="Tabela de preços do Integra Contador" subtitulo={dados.precos.fonte} icone={<Info />}
            acoes={usuario?.admin && <Botao variante="secundario" icone={<Pencil className="h-4 w-4" />} onClick={() => setEditar(true)}>Editar preços</Botao>}>
            <div className="grid gap-4 md:grid-cols-3">
              {CATS.map((c) => (
                <div key={c}>
                  <p className="mb-1.5 text-sm font-semibold text-slate-700">{NOME[c]}</p>
                  <table className="w-full text-xs">
                    <tbody>
                      {dados.precos.tabela[c].map((f, i) => (
                        <tr key={i} className={`border-b border-slate-100 ${dados.custo.categorias[c].quantidade && dados.custo.categorias[c].faixa === i + 1 ? "bg-orange-50 font-semibold text-orange-800" : "text-slate-600"}`}>
                          <td className="py-1 pr-2">{i + 1}</td><td className="py-1">{rotuloFaixa(dados.precos.tabela[c], i)}</td><td className="py-1 text-right tabular-nums">{preco(f[1])}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>
            <ul className="mt-4 list-disc space-y-1 pl-5 text-xs text-slate-500">
              <li>Pagamento pós-pago: todas as requisições do mês, em cada categoria, saem pelo preço da faixa atingida.</li>
              <li>Consulta = ação Consultar (recibo, declaração, extrato, consulta de declarações); Emissão = Gerar DAS; Declaração = calcular ou transmitir o PGDAS-D e transmitir a DEFIS. Retificar gera nova declaração. Cada Gerar DAS emite um DAS novo na Receita: o sistema reaproveita o já gerado.</li>
              <li>A autenticação e o modo demonstração não são cobrados. Chamadas que não chegaram ao SERPRO (sem conexão) também não contam.</li>
              <li>É uma estimativa feita com as chamadas deste sistema. A fatura oficial fica na Área do Cliente SERPRO e soma o uso de outros sistemas com o mesmo contrato.</li>
            </ul>
          </Cartao>
        </>
      )}

      {detalhe && <DetalheEmpresa linha={detalhe} mes={mes} onFechar={() => setDetalhe(null)} />}
      {editar && dados && <EditarPrecos precos={dados.precos} onFechar={() => setEditar(false)} onSalvo={() => { setEditar(false); carregar(); }} />}
    </>
  );
}

/** Simula o valor do mês por número de empresas e chamadas por empresa. */
function Simulador({ precos, atual, empresasAtuais }: { precos: Precos; atual: Custo; empresasAtuais: number }) {
  const [empresas, setEmpresas] = useState(Math.max(empresasAtuais, 50));
  // Mês típico de uma empresa do Simples: calcular + transmitir, gerar o DAS e baixar recibo/extrato
  const [por, setPor] = useState<Record<Cat, number>>({ declaracao: 2, emissao: 1, consulta: 3 });
  const q = { consulta: empresas * por.consulta, emissao: empresas * por.emissao, declaracao: empresas * por.declaracao };
  const r = calcular(precos.tabela, q);
  const usarAtual = () => {
    if (!empresasAtuais) return;
    setEmpresas(empresasAtuais);
    setPor({
      consulta: Math.round((atual.categorias.consulta.quantidade / empresasAtuais) * 10) / 10,
      emissao: Math.round((atual.categorias.emissao.quantidade / empresasAtuais) * 10) / 10,
      declaracao: Math.round((atual.categorias.declaracao.quantidade / empresasAtuais) * 10) / 10,
    });
  };
  const campo = "input text-right tabular-nums";
  return (
    <Cartao titulo="Simulador de valores" subtitulo="Quanto custaria um mês com mais (ou menos) empresas" icone={<Calculator />}
      acoes={empresasAtuais > 0 && <Botao variante="secundario" icone={<RotateCcw className="h-4 w-4" />} onClick={usarAtual}>Usar o mês atual</Botao>}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <label className="flex flex-col justify-end gap-1 text-xs text-slate-500">Empresas<input type="number" min={0} className={campo} value={empresas} onChange={(e) => setEmpresas(Math.max(0, Number(e.target.value)))} /></label>
        {(["declaracao", "emissao", "consulta"] as Cat[]).map((c) => (
          <label key={c} className="flex flex-col justify-end gap-1 text-xs text-slate-500">{NOME[c]}s por empresa
            <input type="number" min={0} step={0.5} className={campo} value={por[c]} onChange={(e) => setPor((p) => ({ ...p, [c]: Math.max(0, Number(e.target.value)) }))} />
          </label>
        ))}
      </div>
      <table className="mt-4 w-full text-sm">
        <tbody>
          {CATS.map((c) => (
            <tr key={c} className="border-b border-slate-100">
              <td className="py-1.5">{NOME[c]}</td>
              <td className="py-1.5 text-right tabular-nums">{num(Math.round(r.categorias[c].quantidade))}</td>
              <td className="py-1.5 text-right text-xs text-slate-500">faixa {r.categorias[c].faixa} · {preco(r.categorias[c].preco)}</td>
              <td className="py-1.5 text-right font-medium tabular-nums">{brl(r.categorias[c].valor)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex items-end justify-between rounded-xl bg-marca-50 px-4 py-3">
        <span className="text-sm text-marca-800">Valor estimado do mês<br /><span className="text-xs text-marca-600">{empresas ? `${brl(r.total / empresas)} por empresa` : ""}</span></span>
        <span className="text-2xl font-semibold tabular-nums text-marca-900">{brl(r.total)}</span>
      </div>
    </Cartao>
  );
}

function DetalheEmpresa({ linha, mes, onFechar }: { linha: PorEmpresa; mes: string; onFechar: () => void }) {
  const [lista, setLista] = useState<Chamada[] | null>(null);
  useEffect(() => {
    const q = linha.empresa_id ? `&empresa_id=${linha.empresa_id}` : "";
    api.get<Chamada[]>(`/api/consumo-api/chamadas?mes=${mes}${q}`).then((r) => setLista(linha.empresa_id ? r : r.filter((c) => c.cnpj === linha.cnpj)));
  }, [linha, mes]);
  return (
    <Modal aberto titulo={`${linha.codigo ? linha.codigo + " · " : ""}${linha.razao_social} · ${fmtComp(mes)}`} onFechar={onFechar} largura="max-w-4xl">
      {!lista ? <p className="py-6 text-center text-sm text-slate-400">Carregando…</p> : (
        <div className="-mx-6 max-h-[60vh] overflow-y-auto">
          <table className="tabela">
            <thead><tr><th>Data e hora</th><th>Serviço</th><th>Categoria</th><th>Resultado</th><th>Cobrada</th></tr></thead>
            <tbody>
              {lista.map((c) => (
                <tr key={c.id}>
                  <td className="whitespace-nowrap tabular-nums">{new Date(c.data_hora).toLocaleString("pt-BR")}</td>
                  <td>{c.nome_servico}</td>
                  <td>{NOME[c.categoria]}</td>
                  <td>{c.ok ? <Selo cor="verde">OK</Selo> : <span className="text-xs text-rose-600" title={c.mensagem ?? ""}>{(c.mensagem ?? "Erro").slice(0, 80)}</span>}</td>
                  <td>{c.demonstracao ? <Selo cor="azul">Demonstração</Selo> : c.cobravel ? "Sim" : <span className="text-slate-400" title="Não chegou ao SERPRO">Não</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

function EditarPrecos({ precos, onFechar, onSalvo }: { precos: Precos; onFechar: () => void; onSalvo: () => void }) {
  const avisar = useAviso();
  const [tab, setTab] = useState<Tabela>(() => JSON.parse(JSON.stringify(precos.tabela)));
  const [salvando, setSalvando] = useState(false);
  const mudar = (c: Cat, i: number, k: 0 | 1, v: string) =>
    setTab((t) => ({ ...t, [c]: t[c].map((f, j) => (j === i ? (k === 0 ? [Number(v), f[1]] : [f[0], Number(v.replace(",", "."))]) : f)) as Faixa[] }));
  const salvar = async (tabela: Tabela | null) => {
    setSalvando(true);
    try {
      await api.put("/api/consumo-api/precos", { tabela });
      avisar("ok", tabela ? "Tabela de preços salva." : "Voltou para a tabela oficial do SERPRO.");
      onSalvo();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setSalvando(false);
    }
  };
  return (
    <Modal aberto titulo="Editar tabela de preços" onFechar={onFechar} largura="max-w-4xl">
      <p className="mb-3 text-sm text-slate-500">Use se o SERPRO mudar os preços ou se o seu contrato tiver valores diferentes. Informe o limite de cada faixa (a última vale para "acima de").</p>
      <div className="grid gap-4 md:grid-cols-3">
        {CATS.map((c) => (
          <div key={c}>
            <p className="mb-1.5 text-sm font-semibold text-slate-700">{NOME[c]}</p>
            {tab[c].map((f, i) => (
              <div key={i} className="mb-1 flex items-center gap-1.5 text-xs">
                <span className="w-4 text-slate-400">{i + 1}</span>
                {f[0] === null || i === tab[c].length - 1
                  ? <span className="w-24 text-slate-500">acima</span>
                  : <input type="number" className="input w-24 py-1 text-right" value={f[0]} onChange={(e) => mudar(c, i, 0, e.target.value)} title="Até (requisições)" />}
                <span className="text-slate-400">R$</span>
                <input type="number" step="0.01" className="input w-20 py-1 text-right" value={f[1]} onChange={(e) => mudar(c, i, 1, e.target.value)} title="Preço por requisição" />
              </div>
            ))}
          </div>
        ))}
      </div>
      <div className="mt-5 flex justify-between gap-2">
        <Botao variante="secundario" icone={<RotateCcw className="h-4 w-4" />} disabled={!precos.personalizada} carregando={salvando} onClick={() => salvar(null)}>Voltar para a tabela oficial</Botao>
        <div className="flex gap-2">
          <Botao variante="secundario" onClick={onFechar}>Cancelar</Botao>
          <Botao carregando={salvando} onClick={() => salvar(tab)}>Salvar</Botao>
        </div>
      </div>
    </Modal>
  );
}
