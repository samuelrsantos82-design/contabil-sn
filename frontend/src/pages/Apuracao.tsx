import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, Calculator, FileDown, Save, Send, ShieldCheck } from "lucide-react";
import { api, brl, compAtual, fmtCnpj } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Parcela = { anexo: string; iss_retido: boolean; receita: string; faixa: number; aliquota_efetiva: string; tributos: Record<string, string>; valor: string };
type Calculo = { rbt12: string; receita_mes: string; valor_das: string; parcelas: Parcela[]; avisos: string[] };
type Salva = { situacao: string; valor_das: string; resposta_serpro?: any; atualizado_em: string };
type Previa = { calculo: Calculo; quantidade_notas: number; folha12: string; salva: Salva | null };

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
                <Etapa n={2} titulo="Conferir no PGDAS-D" texto="Envia ao Integra Contador só para calcular, sem transmitir.">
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
