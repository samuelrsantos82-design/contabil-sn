import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, Calculator, FileDown, Save, Send, ShieldCheck } from "lucide-react";
import { api, brl, compAtual, fmtCnpj, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Parcela = { anexo: string; iss_retido: boolean; receita: string; faixa: number; aliquota_efetiva: string; tributos: Record<string, string>; valor: string };
type Calculo = { rbt12: string; receita_mes: string; valor_das: string; parcelas: Parcela[]; avisos: string[] };
type Salva = { situacao: string; valor_das: string; resposta_serpro?: any; atualizado_em: string };
type Mes = { competencia: string; receita: string; folha: string | null; origem: "informado" | "notas" | "sem dados"; notas: number };
type Previa = { calculo: Calculo; quantidade_notas: number; folha12: string; salva: Salva | null; meses: Mes[]; folha_pa: string | null; exige_folha: boolean };

const SITUACAO: Record<string, [string, "slate" | "azul" | "verde"]> = {
  rascunho: ["Rascunho salvo", "slate"],
  calculada_serpro: ["Calculada no PGDAS-D", "azul"],
  transmitida: ["Transmitida", "verde"],
};

export default function Apuracao() {
  const { empresa, todas, setEmpresaId } = useApp();
  const avisar = useAviso();
  const [params] = useSearchParams();
  const [comp, setComp] = useState(params.get("comp") || compAtual());
  const [previa, setPrevia] = useState<Previa | null>(null);
  const [ocupado, setOcupado] = useState("");
  const [confirmar, setConfirmar] = useState(false);

  const carregar = useCallback(async () => {
    if (!empresa || !comp) return;
    try {
      setPrevia(await api.get<Previa>(`/api/empresas/${empresa.id}/apuracoes/${comp}/previa`));
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  }, [empresa, comp, avisar]);

  useEffect(() => { carregar(); }, [carregar]);

  const acao = async (nome: string, fn: () => Promise<unknown>, ok: string) => {
    setOcupado(nome);
    try {
      await fn();
      avisar("ok", ok);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };

  const base = empresa ? `/api/empresas/${empresa.id}/apuracoes/${comp}` : "";
  const salvar = () => acao("salvar", () => api.post(base), "Apuração salva");
  const calcularSerpro = () => acao("serpro", () => api.post(base + "/serpro", { transmitir: false }), "Cálculo recebido do PGDAS-D");
  const transmitir = () => { setConfirmar(false); acao("transmitir", () => api.post(base + "/serpro", { transmitir: true, confirmo: true }), "Declaração transmitida!"); };
  const gerarDas = () => acao("das", async () => {
    const r = await api.post<{ pdf_base64?: string }>(base + "/das");
    if (!r.pdf_base64) throw new Error("O SERPRO não devolveu o PDF do DAS");
    const a = document.createElement("a");
    a.href = `data:application/pdf;base64,${r.pdf_base64}`;
    a.download = `DAS_${empresa!.cnpj}_${comp}.pdf`;
    a.click();
  }, "DAS gerado");

  if (todas) return <ApuracaoTodas comp={comp} setComp={setComp} abrir={setEmpresaId} />;
  if (!empresa) return <Vazio icone={<Calculator />} titulo="Cadastre uma empresa primeiro" />;
  const c = previa?.calculo;
  const s = previa?.salva;

  return (
    <>
      <Cabecalho titulo="Apuração do Simples Nacional" subtitulo={`${empresa.razao_social} · ${fmtCnpj(empresa.cnpj)}`}
        acoes={<div className="w-48"><input type="month" className="input" value={comp} onChange={(e) => setComp(e.target.value)} /></div>} />

      {c && (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <div className="grid gap-4 sm:grid-cols-3">
              <Indicador rotulo="Receita do mês" valor={brl(c.receita_mes)} sub={`${previa!.quantidade_notas} nota(s) emitida(s)`} />
              <Indicador rotulo="RBT12" valor={brl(c.rbt12)} sub="Receita dos 12 meses anteriores" />
              <Indicador rotulo="DAS estimado" valor={brl(c.valor_das)} destaque sub="Prévia calculada no sistema" />
            </div>

            {c.avisos.length > 0 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                {c.avisos.map((a) => <p key={a} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{a}</p>)}
              </div>
            )}

            {previa!.meses?.length > 0 && <Rbt12 empresaId={empresa.id} comp={comp} previa={previa!} rbt12={c.rbt12} aoSalvar={carregar} />}

            <Cartao titulo="Memória de cálculo">
              {c.parcelas.length === 0 ? (
                <p className="text-sm text-slate-500">Nenhuma nota emitida nesta competência. Importe as notas na tela de Notas fiscais.</p>
              ) : c.parcelas.map((p) => (
                <div key={p.anexo + p.iss_retido} className="mb-5 last:mb-0">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <Selo cor="azul">Anexo {p.anexo}</Selo><Selo>Faixa {p.faixa}</Selo>
                    {p.iss_retido && <Selo cor="amarelo">ISS retido</Selo>}
                    <span className="ml-auto text-sm text-slate-500">Receita {brl(p.receita)} × alíquota efetiva <b>{Number(p.aliquota_efetiva).toFixed(2).replace(".", ",")}%</b></span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                    {Object.entries(p.tributos).map(([t, v]) => (
                      <div key={t} className="rounded-lg bg-slate-50 px-3 py-2"><p className="text-xs text-slate-500">{t}</p><p className="text-sm font-medium tabular-nums">{brl(v)}</p></div>
                    ))}
                  </div>
                  <p className="mt-2 text-right text-sm">Subtotal: <b>{brl(p.valor)}</b></p>
                </div>
              ))}
            </Cartao>

            {s?.resposta_serpro && (
              <Cartao titulo="Resposta do SERPRO (PGDAS-D)">
                {(s.resposta_serpro.mensagens ?? []).map((m: any, i: number) => <p key={i} className="text-sm">{m.codigo}: {m.texto}</p>)}
                <details className="mt-2 text-xs"><summary className="cursor-pointer text-slate-500">Ver dados completos</summary>
                  <pre className="mt-2 max-h-80 overflow-auto rounded bg-slate-900 p-3 text-slate-100">{JSON.stringify(s.resposta_serpro.dados, null, 2)}</pre>
                </details>
              </Cartao>
            )}
          </div>

          <div className="space-y-4">
            <Cartao titulo="Etapas">
              {s && <div className="mb-4"><Selo cor={SITUACAO[s.situacao]?.[1]}>{SITUACAO[s.situacao]?.[0]}</Selo></div>}
              <div className="space-y-3">
                <Etapa n={1} titulo="Salvar a prévia" texto="Grava o cálculo do sistema para esta competência.">
                  <Botao variante="secundario" icone={<Save className="h-4 w-4" />} carregando={ocupado === "salvar"} onClick={salvar} disabled={s?.situacao === "transmitida"} className="w-full">Salvar apuração</Botao>
                </Etapa>
                <Etapa n={2} titulo="Conferir no PGDAS-D" texto={Number(c.receita_mes) > 0 ? "Envia ao Integra Contador só para calcular, sem transmitir." : "Sem faturamento no mês: vai como declaração SEM MOVIMENTO (sem atividades)."}>
                  <Botao variante="secundario" icone={<ShieldCheck className="h-4 w-4" />} carregando={ocupado === "serpro"} onClick={calcularSerpro} disabled={!s || s.situacao === "transmitida"} className="w-full">Calcular no SERPRO</Botao>
                </Etapa>
                <Etapa n={3} titulo="Transmitir declaração" texto="Entrega o PGDAS-D oficialmente. Não pode ser desfeito (só retificado).">
                  <Botao icone={<Send className="h-4 w-4" />} carregando={ocupado === "transmitir"} onClick={() => setConfirmar(true)} disabled={!s || s.situacao === "transmitida"} className="w-full">Transmitir</Botao>
                </Etapa>
                <Etapa n={4} titulo="Gerar o DAS" texto="Baixa a guia em PDF.">
                  <Botao variante="secundario" icone={<FileDown className="h-4 w-4" />} carregando={ocupado === "das"} onClick={gerarDas} disabled={s?.situacao !== "transmitida"} className="w-full">Gerar DAS</Botao>
                </Etapa>
              </div>
            </Cartao>
            <p className="px-1 text-xs text-slate-400">A prévia segue a LC 123/2006 (tabelas de 2026). O valor oficial é sempre o calculado pelo PGDAS-D.</p>
          </div>
        </div>
      )}

      <Modal aberto={confirmar} titulo="Transmitir PGDAS-D?" onFechar={() => setConfirmar(false)}>
        <p className="text-sm text-slate-600">
          Você vai transmitir a declaração de <b>{empresa.razao_social}</b> da competência <b>{comp}</b> com receita de <b>{brl(c?.receita_mes)}</b>.
          A transmissão é oficial e tem custo no Integra Contador.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setConfirmar(false)}>Cancelar</Botao>
          <Botao onClick={transmitir}>Sim, transmitir</Botao>
        </div>
      </Modal>
    </>
  );
}

function Indicador({ rotulo, valor, sub, destaque }: { rotulo: string; valor: string; sub?: string; destaque?: boolean }) {
  return (
    <div className={`rounded-xl border p-5 shadow-sm ${destaque ? "border-emerald-200 bg-gradient-to-br from-emerald-600 to-teal-700 text-white" : "border-slate-200 bg-white"}`}>
      <p className={`text-sm ${destaque ? "text-emerald-50" : "text-slate-500"}`}>{rotulo}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums">{valor}</p>
      {sub && <p className={`mt-1 text-xs ${destaque ? "text-emerald-100" : "text-slate-400"}`}>{sub}</p>}
    </div>
  );
}

function Etapa({ n, titulo, texto, children }: { n: number; titulo: string; texto: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-slate-100 p-3">
      <p className="text-sm font-medium"><span className="mr-2 text-emerald-600">{n}.</span>{titulo}</p>
      <p className="mb-2 mt-0.5 text-xs text-slate-500">{texto}</p>
      {children}
    </div>
  );
}

type LinhaTodas = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; receita_mes: string | null;
  rbt12: string | null; valor_das: string | null; quantidade_notas: number; erro: string | null;
  situacao: string | null; das_gerado: boolean;
};

function ApuracaoTodas({ comp, setComp, abrir }: { comp: string; setComp: (c: string) => void; abrir: (id: number) => void }) {
  const avisar = useAviso();
  const [linhas, setLinhas] = useState<LinhaTodas[] | null>(null);

  useEffect(() => {
    if (!comp) return;
    setLinhas(null);
    api.get<LinhaTodas[]>(`/api/esteira/apuracoes?competencia=${comp}`).then(setLinhas).catch((e) => avisar("erro", (e as Error).message));
  }, [comp, avisar]);

  const totais = useMemo(() => (linhas ?? []).reduce((t, l) => ({
    receita: t.receita + Number(l.receita_mes ?? 0), das: t.das + Number(l.valor_das ?? 0), notas: t.notas + l.quantidade_notas,
  }), { receita: 0, das: 0, notas: 0 }), [linhas]);

  return (
    <>
      <Cabecalho titulo="Apuração do Simples Nacional" subtitulo={`Todas as empresas${linhas ? ` (${linhas.length})` : ""} · clique numa empresa para apurar`}
        acoes={<div className="w-48"><input type="month" className="input" value={comp} onChange={(e) => setComp(e.target.value)} /></div>} />
      {linhas && (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-3">
            <Indicador rotulo="Receita do mês (todas)" valor={brl(totais.receita)} sub={`${totais.notas} nota(s) emitida(s)`} />
            <Indicador rotulo="Empresas apuradas" valor={`${linhas.filter((l) => l.situacao).length} de ${linhas.length}`} />
            <Indicador rotulo="DAS estimado (todas)" valor={brl(totais.das)} destaque sub="Prévia calculada no sistema" />
          </div>
          <Cartao>
            <div className="-m-5 overflow-x-auto">
              <table className="tabela">
                <thead><tr><th>Empresa</th><th className="text-right">Notas</th><th className="text-right">Receita do mês</th><th className="text-right">RBT12</th><th className="text-right">DAS estimado</th><th>Situação</th></tr></thead>
                <tbody>
                  {linhas.map((l) => (
                    <tr key={l.empresa_id} className="cursor-pointer hover:bg-emerald-50/50" onClick={() => abrir(l.empresa_id)}>
                      <td><p className="max-w-72 truncate font-medium">{l.razao_social}</p><p className="font-mono text-xs text-slate-400">{l.codigo ? `${l.codigo} · ` : ""}{fmtCnpj(l.cnpj)}</p></td>
                      <td className="text-right tabular-nums">{l.quantidade_notas}</td>
                      <td className="text-right tabular-nums">{l.erro ? "—" : brl(l.receita_mes)}</td>
                      <td className="text-right tabular-nums text-slate-500">{l.erro ? "—" : brl(l.rbt12)}</td>
                      <td className="text-right font-medium tabular-nums">{l.erro ? <span className="text-xs text-rose-600" title={l.erro}>erro no cálculo</span> : brl(l.valor_das)}</td>
                      <td>{l.das_gerado ? <Selo cor="verde">DAS gerado</Selo> : l.situacao ? <Selo cor={SITUACAO[l.situacao]?.[1]}>{SITUACAO[l.situacao]?.[0]}</Selo> : <Selo>Não apurada</Selo>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Cartao>
        </>
      )}
    </>
  );
}

const ORIGEM: Record<Mes["origem"], [string, "azul" | "verde" | "slate"]> = {
  informado: ["Informado / SERPRO", "verde"],
  notas: ["Notas importadas", "azul"],
  "sem dados": ["Sem dados", "slate"],
};

function mesCurto(c: string) {
  const [a, m] = c.split("-");
  return `${["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][Number(m) - 1]}/${a.slice(2)}`;
}

function Rbt12({ empresaId, comp, previa, rbt12, aoSalvar }: { empresaId: number; comp: string; previa: Previa; rbt12: string; aoSalvar: () => void }) {
  const avisar = useAviso();
  const meses = previa.meses;
  const fatorR = true; // a folha é sempre mostrada: o PGDAS-D a exige nas atividades do Fator R
  const [foco, setFoco] = useState<number | null>(null);
  const [folhas, setFolhas] = useState<Record<string, string>>({});
  const [salvando, setSalvando] = useState(false);
  useEffect(() => {
    const f: Record<string, string> = {};
    meses.forEach((m) => { f[m.competencia] = m.folha ?? ""; });
    f[comp] = previa.folha_pa ?? "";
    setFolhas(f);
  }, [previa, comp, meses]);
  const faltando = Object.entries(folhas).filter(([, v]) => v === "").map(([c]) => c);
  const salvarFolhas = async () => {
    setSalvando(true);
    try {
      await api.put(`/api/empresas/${empresaId}/receitas-historicas`,
        Object.entries(folhas).map(([competencia, v]) => ({ competencia, folha: v === "" ? null : v })));
      avisar("ok", "Folha de salários salva");
      aoSalvar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setSalvando(false);
    }
  };
  const inputFolha = (c: string) => (
    <input className={`input w-36 py-1 text-right ${folhas[c] === "" && previa.exige_folha ? "border-amber-400 bg-amber-50" : ""}`} type="number" step="0.01" min="0"
      placeholder="não informada" value={folhas[c] ?? ""} onChange={(e) => setFolhas({ ...folhas, [c]: e.target.value })} />
  );
  const valores = meses.map((m) => Number(m.receita));
  const max = Math.max(...valores, 0);
  // escala "redonda" para as linhas de grade
  const passo = max > 0 ? Math.pow(10, Math.floor(Math.log10(max))) : 1;
  const topo = max > 0 ? Math.ceil(max / passo) * passo : 1;
  const grades = [topo, topo / 2, 0];
  const curto = (v: number) => v >= 1e6 ? `${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi` : v >= 1e3 ? `${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil` : v.toLocaleString("pt-BR");
  const semDados = meses.filter((m) => m.origem === "sem dados").length;

  return (
    <Cartao titulo="Faturamento dos 12 meses (RBT12)" acoes={<span className="text-sm text-slate-500">RBT12: <b className="text-slate-800">{brl(rbt12)}</b></span>}>
      <div className="relative pl-14">
        <div className="relative h-48">
          {grades.map((g) => (
            <div key={g} className="absolute inset-x-0 border-t border-slate-100" style={{ bottom: `${(g / topo) * 100}%` }}>
              <span className="absolute -left-14 -translate-y-1/2 w-12 text-right text-[11px] tabular-nums text-slate-400">{curto(g)}</span>
            </div>
          ))}
          <div className="absolute inset-0 flex items-end gap-[2px]">
            {meses.map((m, i) => {
              const v = valores[i];
              return (
                <div key={m.competencia} className="relative flex h-full flex-1 items-end justify-center"
                  onMouseEnter={() => setFoco(i)} onMouseLeave={() => setFoco(null)}>
                  <div className={`w-full max-w-10 rounded-t ${m.origem === "sem dados" ? "bg-slate-200" : foco === i ? "bg-emerald-700" : "bg-emerald-600"}`}
                    style={{ height: v > 0 ? `max(${(v / topo) * 100}%, 2px)` : "2px" }} />
                  {foco === i && (
                    <div className="pointer-events-none absolute bottom-full z-10 mb-2 whitespace-nowrap rounded-lg bg-slate-900 px-3 py-2 text-xs text-white shadow-lg">
                      <p className="font-medium capitalize">{fmtComp(m.competencia)}</p>
                      <p className="tabular-nums">Receita: {brl(m.receita)}</p>
                      {fatorR && <p className="tabular-nums">Folha: {brl(m.folha)}</p>}
                      <p className="text-slate-300">{ORIGEM[m.origem][0]}{m.notas ? ` · ${m.notas} nota(s)` : ""}</p>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
        <div className="mt-1 flex gap-[2px]">
          {meses.map((m) => <span key={m.competencia} className="flex-1 text-center text-[11px] text-slate-500">{mesCurto(m.competencia)}</span>)}
        </div>
      </div>
      {semDados > 0 && (
        <p className="mt-3 flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
          <AlertTriangle className="h-4 w-4 shrink-0" />{semDados} mês(es) sem dados. Informe em Empresas &gt; Receitas anteriores (ou use o botão Consultar do SERPRO).
        </p>
      )}

      <details className="mt-4" open>
        <summary className="cursor-pointer text-sm font-medium text-emerald-700">Tabela do RBT12 e folha de salários mês a mês</summary>
        {previa.exige_folha && faltando.length > 0 && (
          <p className="mt-3 flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            O PGDAS-D exige a folha dos 12 meses anteriores e do próprio mês nesta atividade. Faltam {faltando.length} mês(es) (campos em amarelo). Se não houve folha, digite 0.
          </p>
        )}
        <div className="mt-3 overflow-x-auto">
          <table className="tabela">
            <thead><tr><th>Mês</th><th className="text-right">Receita bruta</th>{fatorR && <th className="text-right">Folha</th>}<th>Origem</th></tr></thead>
            <tbody>
              {meses.map((m) => (
                <tr key={m.competencia}>
                  <td className="capitalize">{fmtComp(m.competencia)}</td>
                  <td className="text-right tabular-nums">{brl(m.receita)}</td>
                  {fatorR && <td className="text-right">{inputFolha(m.competencia)}</td>}
                  <td><Selo cor={ORIGEM[m.origem][1]}>{ORIGEM[m.origem][0]}</Selo>{m.notas > 0 && m.origem === "informado" && <span className="ml-2 text-xs text-slate-400">{m.notas} nota(s) no sistema</span>}</td>
                </tr>
              ))}
              <tr className="font-semibold"><td>Total (RBT12)</td><td className="text-right tabular-nums">{brl(rbt12)}</td>{fatorR && <td className="text-right tabular-nums">{brl(meses.reduce((s, m) => s + Number(folhas[m.competencia] || 0), 0))}</td>}<td></td></tr>
              <tr className="bg-emerald-50/50">
                <td><span className="capitalize">{fmtComp(comp)}</span> <span className="text-xs font-normal text-slate-500">(mês da apuração)</span></td>
                <td className="text-right tabular-nums">{brl(previa.calculo.receita_mes)}</td>
                <td className="text-right">{inputFolha(comp)}</td>
                <td><span className="text-xs text-slate-500">folha do próprio mês também é exigida</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div className="mt-3 flex justify-end">
          <Botao variante="secundario" icone={<Save className="h-4 w-4" />} carregando={salvando} onClick={salvarFolhas}>Salvar folha</Botao>
        </div>
      </details>
    </Cartao>
  );
}
