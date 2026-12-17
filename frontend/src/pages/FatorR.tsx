import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowRight, Gauge, Info, Sparkles, TrendingDown, TrendingUp } from "lucide-react";
import { api, brl, fmtComp, pct } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Cabecalho, Cartao, Kpi, Selo, Vazio } from "../components/ui";
import { Anel, Linha } from "../components/graficos";

type Dados = {
  empresa: { id: number; razao_social: string; fator_r: boolean; anexo_padrao: string };
  rbt12: string; folha12: string; fator_r: string; anexo: "III" | "V"; folha_faltante: string; folha_mensal_faltante: string;
  meses: { competencia: string; receita: string; folha: string | null }[];
  comparacao: { receita_base: string; anexo_iii: { aliquota: string; das: string }; anexo_v: { aliquota: string; das: string }; economia_mensal: string };
  premissas: { receita_mensal: string; folha_mensal: string; folha_extra: string };
  projecao: { competencia: string; fator_r: string; anexo: "III" | "V"; rbt12: string; folha12: string }[];
};

export default function FatorR() {
  const { empresa, todas } = useApp();
  const [params, setParams] = useSearchParams();
  const [comp, setComp] = useCompetencia();
  useEffect(() => {
    const c = params.get("comp");
    if (c) { setComp(c); setParams({}, { replace: true }); }
  }, [params, setComp, setParams]);
  const [extra, setExtra] = useState(0);
  const [receita, setReceita] = useState<string>("");
  const [dados, setDados] = useState<Dados | null>(null);

  useEffect(() => {
    if (!empresa || todas) return;
    const t = setTimeout(() => {
      const q = new URLSearchParams({ competencia: comp, folha_extra: String(extra || 0), meses_projecao: "12" });
      if (receita) q.set("receita_mes", receita);
      api.get<Dados>(`/api/analise/empresas/${empresa.id}/fator-r?${q}`).then(setDados);
    }, 250);
    return () => clearTimeout(t);
  }, [empresa, todas, comp, extra, receita]);

  if (todas || !empresa)
    return (
      <>
        <Cabecalho sobretitulo="Análises" titulo="Simulador do Fator R" />
        <Cartao><Vazio icone={<Gauge className="h-6 w-6" />} titulo="Escolha uma empresa" texto="A simulação é feita por empresa. Escolha uma no seletor do topo da tela." /></Cartao>
      </>
    );

  const fr = Number(dados?.fator_r ?? 0);
  const noIII = dados?.anexo === "III";
  const economia = Number(dados?.comparacao.economia_mensal ?? 0);
  const virada = dados?.projecao.find((p) => p.anexo !== dados.anexo);

  return (
    <>
      <Cabecalho sobretitulo="Análises" titulo="Simulador do Fator R"
        subtitulo="Compare o Anexo III com o V e veja quanto de folha mantém a empresa na tabela mais barata"
        acoes={<input type="month" className="input w-44" value={comp} onChange={(e) => e.target.value && setComp(e.target.value)} />} />

      {!empresa.fator_r && (
        <div className="mb-5 flex items-start gap-2 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-800">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          Esta empresa não está marcada como sujeita ao Fator R no cadastro. A simulação mostra o efeito caso a atividade fosse do Anexo III/V.
        </div>
      )}

      {dados && (
        <div className="space-y-6">
          <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr_1fr]">
            <div className={`surgir relative overflow-hidden rounded-2xl p-6 text-white shadow-lg ${noIII ? "bg-gradient-to-br from-emerald-500 to-teal-700 shadow-emerald-900/20" : "bg-gradient-to-br from-orange-500 to-rose-600 shadow-rose-900/20"}`}>
              <div className="pointer-events-none absolute -right-12 -top-12 h-40 w-40 rounded-full bg-white/15 blur-2xl" />
              <div className="relative flex items-center gap-5">
                <Anel pct={(fr / 40) * 100} tamanho={96} espessura={9}>
                  <span className="text-lg font-semibold tabular-nums">{pct(fr, 1)}</span>
                </Anel>
                <div>
                  <p className="text-sm text-white/80">Fator R atual ({fmtComp(comp)})</p>
                  <p className="text-2xl font-semibold">Anexo {dados.anexo}</p>
                  <p className="mt-1 text-sm text-white/85">
                    {noIII ? `Folha ${pct(fr - 28, 1)} acima do mínimo de 28%` : `Faltam ${brl(dados.folha_faltante)} de folha em 12 meses`}
                  </p>
                </div>
              </div>
              <div className="relative mt-5 h-2 rounded-full bg-white/20">
                <div className="h-full rounded-full bg-white" style={{ width: `${Math.min(100, (fr / 40) * 100)}%` }} />
                <span className="absolute -top-1 h-4 w-0.5 bg-white/90" style={{ left: "70%" }} title="28%" />
              </div>
              <div className="relative mt-1 flex justify-between text-[11px] text-white/70"><span>0%</span><span style={{ marginLeft: "60%" }}>28%</span><span>40%</span></div>
            </div>
            <Kpi icone={<TrendingUp />} tom="marca" rotulo="Folha em 12 meses" valor={brl(dados.folha12)} rodape={`RBT12 ${brl(dados.rbt12)}`} />
            <Kpi icone={<Sparkles />} tom={economia > 0 ? "verde" : "ambar"} rotulo="Diferença por mês (V − III)" valor={brl(economia)}
              rodape={`Sobre receita de ${brl(dados.comparacao.receita_base)}`} />
          </div>

          <div className="grid gap-6 xl:grid-cols-[1fr_1.3fr]">
            <Cartao titulo="Anexo III x Anexo V" subtitulo="DAS do mês com a mesma receita, em cada tabela" icone={<Gauge />}>
              <div className="grid grid-cols-2 gap-3">
                {(["III", "V"] as const).map((a) => {
                  const c = a === "III" ? dados.comparacao.anexo_iii : dados.comparacao.anexo_v;
                  const atual = dados.anexo === a;
                  return (
                    <div key={a} className={`rounded-xl border p-4 ${atual ? "border-marca-300 bg-marca-50/60 ring-1 ring-marca-200" : "border-slate-200"}`}>
                      <div className="flex items-center justify-between"><span className="text-sm font-semibold">Anexo {a}</span>{atual && <Selo cor="azul">Atual</Selo>}</div>
                      <p className="mt-3 text-2xl font-semibold tabular-nums">{brl(c.das)}</p>
                      <p className="text-xs text-slate-500">alíquota efetiva {pct(c.aliquota)}</p>
                    </div>
                  );
                })}
              </div>
              <p className="mt-4 text-sm text-slate-600">
                {noIII ? <>Manter o Fator R em 28% ou mais evita pagar <b>{brl(economia)}</b> a mais por mês.</>
                  : <>Se a empresa chegar a 28%, o DAS cai cerca de <b>{brl(economia)}</b> por mês. Isso pede em média <b>{brl(dados.folha_mensal_faltante)}</b> a mais de folha por mês nos próximos 12 meses.</>}
              </p>
            </Cartao>

            <Cartao titulo="Simulação" subtitulo="Mude a folha e a receita para ver a projeção" icone={<Sparkles />}>
              <div className="grid gap-5 sm:grid-cols-2">
                <div>
                  <label className="label">Aumento mensal da folha (pró-labore, salários)</label>
                  <input type="range" min={0} max={Math.max(5000, Math.ceil(Number(dados.folha_mensal_faltante) * 2 / 500) * 500)} step={100} value={extra}
                    onChange={(e) => setExtra(Number(e.target.value))} className="w-full accent-marca-600" />
                  <div className="mt-1 flex items-center justify-between text-sm"><span className="text-slate-500">+ por mês</span><b className="tabular-nums">{brl(extra)}</b></div>
                </div>
                <div>
                  <label className="label">Receita mensal projetada</label>
                  <input className="input" inputMode="decimal" placeholder={`Média: ${brl(dados.premissas.receita_mensal)}`} value={receita}
                    onChange={(e) => setReceita(e.target.value.replace(/[^\d.,]/g, "").replace(/\./g, "").replace(",", "."))} />
                  <p className="mt-1 text-xs text-slate-400">Vazio = média dos últimos 3 meses</p>
                </div>
              </div>
              <div className="mt-5 rounded-xl bg-slate-50 p-3 text-sm">
                <p className="text-slate-500">Folha mensal projetada <b className="text-slate-800">{brl(dados.premissas.folha_mensal)}</b> · receita <b className="text-slate-800">{brl(dados.premissas.receita_mensal)}</b></p>
                <p className="mt-1 flex items-center gap-1.5 font-medium">
                  {virada ? (
                    virada.anexo === "III"
                      ? <><TrendingUp className="h-4 w-4 text-emerald-600" /> Vai para o Anexo III em {fmtComp(virada.competencia)} <ArrowRight className="h-3.5 w-3.5" /> Fator R {pct(virada.fator_r, 1)}</>
                      : <><TrendingDown className="h-4 w-4 text-rose-600" /> Cai para o Anexo V em {fmtComp(virada.competencia)} <ArrowRight className="h-3.5 w-3.5" /> Fator R {pct(virada.fator_r, 1)}</>
                  ) : <>Continua no Anexo {dados.anexo} nos próximos 12 meses.</>}
                </p>
              </div>
            </Cartao>
          </div>

          <Cartao titulo="Projeção do Fator R" subtitulo="Fator R atual (bolinha cheia) e dos próximos 12 meses (bolinhas vazias), com a folha e a receita simuladas. Linha tracejada: 28%" icone={<TrendingUp />}>
            <Linha cor="#257de0" inicio={Math.max(0, Math.floor(Math.min(fr, 28, ...dados.projecao.map((p) => Number(p.fator_r))) / 5) * 5 - 5)} linhaRef={{ valor: 28, rotulo: "28% · Anexo III" }} formatar={(v) => `${v.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`}
              dados={[
                { rotulo: fmtComp(comp).replace("/20", "/"), valor: fr, dica: <><b>{fmtComp(comp)} (atual)</b><br />Fator R {pct(fr, 1)} · Anexo {dados.anexo}</> },
                ...dados.projecao.map((p) => ({ rotulo: fmtComp(p.competencia).replace("/20", "/"), valor: Number(p.fator_r), destaque: false,
                  dica: <><b>{fmtComp(p.competencia)} (projeção)</b><br />Fator R {pct(p.fator_r, 1)} · Anexo {p.anexo}</> })),
              ]} />
          </Cartao>
          <p className="text-center text-xs text-slate-400">Simulação aproximada pelas tabelas da LC 123/2006. Não substitui o cálculo oficial do PGDAS-D.</p>
        </div>
      )}
    </>
  );
}

