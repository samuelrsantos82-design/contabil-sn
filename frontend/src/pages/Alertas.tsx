import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, BadgeAlert, CalendarClock, CheckCircle2, FileWarning, Gauge, KeyRound, Loader2, Percent, Scale, Search, ShieldAlert, Tags } from "lucide-react";
import { Alerta, api, compAtual, fmtCnpj, fmtComp, Gravidade, ResumoAlertas } from "../api";
import { useApp } from "../contexto";
import { Cabecalho, Cartao, Kpi, Vazio } from "../components/ui";

export const GRAVIDADE: Record<Gravidade, { rotulo: string; ponto: string; selo: string; borda: string }> = {
  alta: { rotulo: "Crítico", ponto: "bg-rose-500", selo: "bg-rose-50 text-rose-700 ring-rose-200", borda: "before:bg-rose-500" },
  media: { rotulo: "Atenção", ponto: "bg-amber-500", selo: "bg-amber-50 text-amber-800 ring-amber-200", borda: "before:bg-amber-500" },
  baixa: { rotulo: "Informativo", ponto: "bg-sky-500", selo: "bg-sky-50 text-sky-700 ring-sky-200", borda: "before:bg-sky-500" },
};

export const CATEGORIAS: Record<string, { rotulo: string; icone: typeof Tags }> = {
  prazo: { rotulo: "Prazo do DAS", icone: CalendarClock },
  limite: { rotulo: "Limites do Simples", icone: Scale },
  fator_r: { rotulo: "Fator R", icone: Gauge },
  cnae: { rotulo: "CNAE", icone: Tags },
  notas: { rotulo: "Notas fiscais", icone: FileWarning },
  certificado: { rotulo: "Certificado", icone: KeyRound },
  aliquota: { rotulo: "Alíquota efetiva", icone: Percent },
};

export default function Alertas() {
  const { empresa, todas, setEmpresaId } = useApp();
  const navegar = useNavigate();
  const [comp, setComp] = useState(compAtual());
  const [dados, setDados] = useState<ResumoAlertas | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [gravidade, setGravidade] = useState<Gravidade | null>(null);
  const [categoria, setCategoria] = useState<string | null>(null);
  const [busca, setBusca] = useState("");
  const [soEmpresa, setSoEmpresa] = useState(false);

  useEffect(() => {
    setCarregando(true);
    api.get<ResumoAlertas>(`/api/analise/alertas?competencia=${comp}`).then(setDados).finally(() => setCarregando(false));
  }, [comp]);

  const base = useMemo(() => {
    const t = busca.trim().toLowerCase();
    return (dados?.alertas ?? [])
      .filter((a) => !soEmpresa || todas || !empresa || a.empresa_id === empresa.id)
      .filter((a) => !t || `${a.codigo ?? ""} ${a.razao_social} ${a.titulo} ${a.detalhe}`.toLowerCase().includes(t) || (t.replace(/\D/g, "").length >= 3 && a.cnpj.includes(t.replace(/\D/g, ""))));
  }, [dados, busca, soEmpresa, empresa, todas]);
  const lista = base.filter((a) => (!gravidade || a.gravidade === gravidade) && (!categoria || a.categoria === categoria));
  const porCategoria = useMemo(() => {
    const n: Record<string, number> = {};
    base.filter((a) => !gravidade || a.gravidade === gravidade).forEach((a) => { n[a.categoria] = (n[a.categoria] ?? 0) + 1; });
    return n;
  }, [base, gravidade]);
  const conta = (g: Gravidade) => base.filter((a) => a.gravidade === g).length;

  const abrir = (a: Alerta) => {
    setEmpresaId(a.empresa_id);
    navegar(a.destino === "/apuracao" ? `/apuracao?comp=${comp}` : a.destino === "/fator-r" ? `/fator-r?comp=${comp}` : a.destino);
  };

  // agrupa por empresa para leitura rápida
  const grupos = useMemo(() => {
    const m = new Map<number, Alerta[]>();
    lista.forEach((a) => m.set(a.empresa_id, [...(m.get(a.empresa_id) ?? []), a]));
    return [...m.values()];
  }, [lista]);

  return (
    <>
      <Cabecalho sobretitulo="Painel/Alerta" titulo="Central de alertas"
        subtitulo={`Riscos e pendências encontrados antes do fechamento de ${fmtComp(comp)}`}
        acoes={<>
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Buscar empresa ou alerta" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          <div className="w-44"><input type="month" className="input" value={comp} onChange={(e) => e.target.value && setComp(e.target.value)} /></div>
        </>} />

      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi icone={<BadgeAlert />} rotulo="Alertas na competência" valor={base.length} destaque rodape={`${new Set(base.map((a) => a.empresa_id)).size} empresa(s) afetada(s)`} />
        {(["alta", "media", "baixa"] as Gravidade[]).map((g) => (
          <button key={g} onClick={() => setGravidade(gravidade === g ? null : g)} className={`rounded-2xl text-left transition ${gravidade === g ? "ring-2 ring-marca-400 ring-offset-2 ring-offset-[#f6f6fb]" : ""}`}>
            <Kpi icone={g === "alta" ? <ShieldAlert /> : g === "media" ? <BadgeAlert /> : <CheckCircle2 />} tom={g === "alta" ? "rosa" : g === "media" ? "ambar" : "azul"}
              rotulo={GRAVIDADE[g].rotulo} valor={conta(g)} rodape={gravidade === g ? "Filtrando — clique para limpar" : "Clique para filtrar"} />
          </button>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-[240px_1fr]">
        <div className="space-y-4">
          <Cartao titulo="Categorias" semPadding>
            <div className="p-2">
              <BotaoFiltro ativo={!categoria} onClick={() => setCategoria(null)} rotulo="Todas" qtd={Object.values(porCategoria).reduce((s, n) => s + n, 0)} />
              {Object.entries(CATEGORIAS).map(([k, c]) => (
                <BotaoFiltro key={k} ativo={categoria === k} onClick={() => setCategoria(categoria === k ? null : k)} rotulo={c.rotulo} qtd={porCategoria[k] ?? 0} icone={<c.icone className="h-4 w-4" />} />
              ))}
            </div>
          </Cartao>
          {!todas && empresa && (
            <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-600">
              <input type="checkbox" className="accent-marca-600" checked={soEmpresa} onChange={(e) => setSoEmpresa(e.target.checked)} />
              Só {empresa.codigo || empresa.razao_social.split(" ")[0]}
            </label>
          )}
        </div>

        <div className="space-y-4">
          {carregando && !dados && <div className="flex justify-center py-16"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>}
          {dados && grupos.length === 0 && (
            <Cartao><Vazio icone={<CheckCircle2 className="h-6 w-6" />} titulo="Tudo em ordem por aqui" texto="Nenhum alerta para os filtros escolhidos nesta competência." /></Cartao>
          )}
          {grupos.map((g) => (
            <Cartao key={g[0].empresa_id} semPadding>
              <div className="flex items-center gap-3 border-b border-slate-100 px-5 py-3">
                <span className="font-mono text-xs text-slate-400">{g[0].codigo || "—"}</span>
                <span className="truncate font-semibold text-slate-800">{g[0].razao_social}</span>
                <span className="text-xs text-slate-400">{fmtCnpj(g[0].cnpj)}</span>
                <span className="ml-auto flex gap-1">
                  {(["alta", "media", "baixa"] as Gravidade[]).map((gr) => {
                    const n = g.filter((a) => a.gravidade === gr).length;
                    return n ? <span key={gr} className={`rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${GRAVIDADE[gr].selo}`}>{n} {GRAVIDADE[gr].rotulo.toLowerCase()}</span> : null;
                  })}
                </span>
              </div>
              <ul className="divide-y divide-slate-100">
                {g.map((a, i) => {
                  const C = CATEGORIAS[a.categoria]?.icone ?? BadgeAlert;
                  return (
                    <li key={i}>
                      <button onClick={() => abrir(a)}
                        className={`group relative flex w-full items-start gap-3 px-5 py-3.5 text-left transition before:absolute before:inset-y-3 before:left-0 before:w-[3px] before:rounded-r-full hover:bg-slate-50/80 ${GRAVIDADE[a.gravidade].borda}`}>
                        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500"><C className="h-4 w-4" /></span>
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="font-medium text-slate-800">{a.titulo}</span>
                            <span className={`rounded-full px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide ring-1 ring-inset ${GRAVIDADE[a.gravidade].selo}`}>{GRAVIDADE[a.gravidade].rotulo}</span>
                          </span>
                          <span className="mt-0.5 block text-sm text-slate-500">{a.detalhe}</span>
                        </span>
                        <span className="mt-1 flex items-center gap-1 text-xs font-medium text-marca-600 opacity-0 transition group-hover:opacity-100">Resolver <ArrowRight className="h-3.5 w-3.5" /></span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </Cartao>
          ))}
        </div>
      </div>
    </>
  );
}

function BotaoFiltro({ ativo, onClick, rotulo, qtd, icone }: { ativo: boolean; onClick: () => void; rotulo: string; qtd: number; icone?: React.ReactNode }) {
  return (
    <button onClick={onClick} className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm transition ${ativo ? "bg-marca-50 font-medium text-marca-700" : "text-slate-600 hover:bg-slate-50"}`}>
      <span className={ativo ? "text-marca-600" : "text-slate-400"}>{icone}</span>
      {rotulo}
      <span className={`ml-auto rounded-full px-1.5 text-xs tabular-nums ${qtd ? (ativo ? "bg-marca-600 text-white" : "bg-slate-100 text-slate-600") : "text-slate-300"}`}>{qtd}</span>
    </button>
  );
}
