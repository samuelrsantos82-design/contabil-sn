import { useEffect, useState } from "react";
import { BarChart3, Clock, FileText, Landmark, Percent, PieChart, Printer, Receipt, Users, Wallet } from "lucide-react";
import { api, brl, fmtCnpj, fmtComp, pct } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Kpi, Vazio } from "../components/ui";
import { Colunas, Linha, MapaCalor, Ranking, Rosca, SERIES } from "../components/graficos";

type Mes = { competencia: string; receita: string; das: string; rbt12: string; aliquota: string | null; entradas: string; notas: number; apuracao_salva: boolean };
type Dados = {
  empresa: { id: number; codigo?: string | null; razao_social: string; cnpj: string; municipio?: string; uf?: string; anexo_padrao: string; fator_r: boolean };
  inicio: string; fim: string; meses: Mes[]; tributos: Record<string, string>;
  tomadores: { total_tomadores: number; lista: { nome: string; documento?: string; valor: string; notas: number; participacao: string }[] };
  calor: number[][];
  resumo: { receita: string; das: string; notas: number; carga: string | null; ticket_medio: string; maior_mes: { competencia: string; receita: string } | null; variacao_trimestre: string | null; rbt12_atual: string };
};

const mesCurto = (c: string) => fmtComp(c).replace("/20", "/");

export default function Relatorio() {
  const { empresa, todas } = useApp();
  const [fim, setFim] = useCompetencia();
  const [dados, setDados] = useState<Dados | null>(null);

  useEffect(() => {
    if (!empresa || todas) return;
    setDados(null);
    api.get<Dados>(`/api/analise/empresas/${empresa.id}/relatorio?fim=${fim}`).then(setDados);
  }, [empresa, todas, fim]);

  if (todas || !empresa)
    return (
      <>
        <Cabecalho sobretitulo="Análises" titulo="Relatório analítico" />
        <Cartao><Vazio icone={<PieChart className="h-6 w-6" />} titulo="Escolha uma empresa" texto="O relatório é feito por empresa. Escolha uma no seletor do topo da tela." /></Cartao>
      </>
    );

  const r = dados?.resumo;
  const meses = dados?.meses ?? [];
  const entradas = meses.reduce((s, m) => s + Number(m.entradas), 0);

  return (
    <>
      <Cabecalho sobretitulo="Análises" titulo="Relatório analítico"
        subtitulo={<>{empresa.razao_social} · {fmtCnpj(empresa.cnpj)}{dados && <> · {fmtComp(dados.inicio)} a {fmtComp(dados.fim)}</>}</>}
        acoes={<>
          <div className="flex items-center gap-2 text-sm text-slate-500">Até
            <input type="month" className="input w-44" value={fim} onChange={(e) => e.target.value && setFim(e.target.value)} />
          </div>
          <Botao icone={<Printer className="h-4 w-4" />} onClick={() => window.print()} disabled={!dados}>Imprimir / PDF</Botao>
        </>} />

      {/* cabeçalho só na impressão */}
      <div className="so-imprimir mb-6 border-b border-slate-200 pb-4">
        <p className="text-xs uppercase tracking-widest text-slate-500">Relatório analítico · Simples Nacional</p>
        <p className="text-xl font-semibold">{empresa.razao_social}</p>
        <p className="text-sm text-slate-500">CNPJ {fmtCnpj(empresa.cnpj)}{dados && <> · período {fmtComp(dados.inicio)} a {fmtComp(dados.fim)}</>} · emitido em {new Date().toLocaleDateString("pt-BR")}</p>
      </div>

      {!dados ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="h-32 animate-pulse rounded-2xl bg-white/70" />)}</div>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi destaque icone={<Wallet />} rotulo="Receita em 12 meses" valor={brl(r!.receita)}
              variacao={r!.variacao_trimestre ? { valor: Number(r!.variacao_trimestre), texto: "trimestre" } : null}
              rodape={`${r!.notas} nota(s) emitida(s)`} />
            <Kpi icone={<Landmark />} tom="laranja" rotulo="DAS no período" valor={brl(r!.das)} rodape="Soma das apurações dos 12 meses" />
            <Kpi icone={<Percent />} tom="azul" rotulo="Carga tributária média" valor={pct(r!.carga)} rodape="DAS ÷ receita do período" />
            <Kpi icone={<Receipt />} tom="verde" rotulo="Ticket médio por nota" valor={brl(r!.ticket_medio)}
              rodape={r!.maior_mes ? `Maior mês: ${fmtComp(r!.maior_mes.competencia)} (${brl(r!.maior_mes.receita)})` : undefined} />
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <Cartao titulo="Evolução da receita" subtitulo="Receita bruta mensal (notas emitidas ou valor informado)" icone={<BarChart3 />}>
              <Colunas dados={meses.map((m) => ({ rotulo: mesCurto(m.competencia), valor: Number(m.receita), dica: <><b>{fmtComp(m.competencia)}</b><br />Receita {brl(m.receita)}<br />{m.notas} nota(s)</> }))} />
            </Cartao>
            <Cartao titulo="Evolução do DAS" subtitulo="Valor do DAS por competência" icone={<Landmark />}>
              <Colunas cor="#f47230" dados={meses.map((m) => ({ rotulo: mesCurto(m.competencia), valor: Number(m.das), destaque: m.apuracao_salva,
                dica: <><b>{fmtComp(m.competencia)}</b><br />DAS {brl(m.das)}<br />{m.apuracao_salva ? "Apuração salva" : "Prévia calculada"}</> }))} />
              <p className="mt-2 text-xs text-slate-400">Barras mais claras: prévia calculada pelo sistema (apuração ainda não salva).</p>
            </Cartao>
          </div>

          <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
            <Cartao titulo="Alíquota efetiva mês a mês" subtitulo="Monitore variações que mudam o fechamento" icone={<Percent />}>
              <Linha dados={meses.filter((m) => m.aliquota !== null).map((m) => ({ rotulo: mesCurto(m.competencia), valor: Number(m.aliquota), dica: <><b>{fmtComp(m.competencia)}</b><br />Alíquota efetiva {pct(m.aliquota)}<br />RBT12 {brl(m.rbt12)}</> }))}
                formatar={(v) => `${v.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`} />
            </Cartao>
            <Cartao titulo="Distribuição por tributo" subtitulo="Quanto do DAS foi para cada tributo" icone={<PieChart />}>
              {Object.keys(dados.tributos).length ? (
                <Rosca partes={Object.entries(dados.tributos).map(([t, v]) => ({ rotulo: t, valor: Number(v) }))} formatar={(v) => brl(v)}
                  centro={<><span className="text-xs text-slate-500">Total</span><span className="text-sm font-semibold">{brl(r!.das)}</span></>} />
              ) : <p className="text-sm text-slate-400">Sem DAS no período.</p>}
            </Cartao>
          </div>

          <div className="grid gap-6 xl:grid-cols-[1fr_1.4fr]">
            <Cartao titulo="Principais tomadores" subtitulo={`${dados.tomadores.total_tomadores} cliente(s) atendidos no período`} icone={<Users />}>
              {dados.tomadores.lista.length ? (
                <Ranking formatar={(v) => brl(v)} itens={dados.tomadores.lista.map((t) => ({ rotulo: t.nome, valor: Number(t.valor), extra: `${t.participacao.replace(".", ",")}%`, sub: `${t.notas} nota(s)${t.documento ? " · " + fmtCnpj(t.documento) : ""}` }))} />
              ) : <p className="text-sm text-slate-400">Nenhuma nota emitida no período.</p>}
              {Number(dados.tomadores.lista[0]?.participacao) >= 40 && (
                <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">Concentração: o maior cliente responde por {dados.tomadores.lista[0].participacao.replace(".", ",")}% da receita.</p>
              )}
            </Cartao>
            <Cartao titulo="Mapa de calor de emissão" subtitulo="Notas emitidas por dia da semana e hora (horário de Brasília)" icone={<Clock />}>
              <MapaCalor matriz={dados.calor} />
            </Cartao>
          </div>

          <Cartao titulo="Entradas x saídas" subtitulo="Serviços tomados (NFS-e recebidas) e prestados (emitidas)" icone={<FileText />}>
            <div className="mb-4 flex flex-wrap gap-6 text-sm">
              <Legenda cor={SERIES[0]} rotulo="Saídas (receita)" valor={brl(r!.receita)} />
              <Legenda cor={SERIES[1]} rotulo="Entradas (serviços tomados)" valor={brl(entradas)} />
            </div>
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr><th>Competência</th><th className="text-right">Saídas</th><th className="text-right">Entradas</th><th className="text-right">Notas</th><th className="text-right">DAS</th><th className="text-right">Alíquota</th><th className="text-right">RBT12</th></tr></thead>
                <tbody>
                  {meses.map((m) => (
                    <tr key={m.competencia}>
                      <td className="font-medium">{fmtComp(m.competencia)}</td>
                      <td className="text-right tabular-nums">
                        <span className="inline-flex items-center gap-2"><Barrinha cor={SERIES[0]} v={Number(m.receita)} max={Math.max(...meses.map((x) => Math.max(Number(x.receita), Number(x.entradas))))} />{brl(m.receita)}</span>
                      </td>
                      <td className="text-right tabular-nums">
                        <span className="inline-flex items-center gap-2"><Barrinha cor={SERIES[1]} v={Number(m.entradas)} max={Math.max(...meses.map((x) => Math.max(Number(x.receita), Number(x.entradas))))} />{brl(m.entradas)}</span>
                      </td>
                      <td className="text-right tabular-nums">{m.notas}</td>
                      <td className="text-right tabular-nums">{brl(m.das)}</td>
                      <td className="text-right tabular-nums">{pct(m.aliquota)}</td>
                      <td className="text-right tabular-nums text-slate-500">{brl(m.rbt12)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Cartao>
          <p className="text-center text-xs text-slate-400">Valores de DAS de meses sem apuração salva são prévias calculadas pelo sistema (LC 123/2006). O valor oficial é o do PGDAS-D.</p>
        </div>
      )}
    </>
  );
}

function Legenda({ cor, rotulo, valor }: { cor: string; rotulo: string; valor: string }) {
  return <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: cor }} /><span className="text-slate-500">{rotulo}</span><b className="tabular-nums text-slate-800">{valor}</b></span>;
}

function Barrinha({ cor, v, max }: { cor: string; v: number; max: number }) {
  return <span className="inline-block h-1.5 w-20 overflow-hidden rounded-full bg-slate-100"><span className="block h-full rounded-full" style={{ width: `${max ? (v / max) * 100 : 0}%`, background: cor }} /></span>;
}
