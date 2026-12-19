import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Calculator, Download, Lock, LockOpen, Scale } from "lucide-react";
import { api, baixar, brl, compararCodigo, fmtCompLongo } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Kpi, Modal, Selo, useAviso, Vazio } from "../components/ui";

/** v0.22.0: Contábil > Balancete. Saldos por conta a partir dos lançamentos, com o razão de cada conta. */
type Linha = { conta_id: number; classificacao: string; codigo: number | null; nome: string; tipo: "S" | "A"; natureza: "D" | "C"; nivel: number;
  saldo_anterior: string; debito: string; credito: string; saldo_atual: string };
type Balancete = {
  empresa: { id: number; codigo?: string | null; razao_social: string; cnpj: string }; plano: { id: number; codigo: string; nome: string };
  inicio: string; fim: string; linhas: Linha[]; totais: { saldo_anterior: string; debito: string; credito: string; saldo_atual: string };
  resultado: string; alertas: string[]; fechadas: string[]; contabilizado_em: string | null;
};
type Razao = { conta: { classificacao: string; codigo: number | null; nome: string }; saldo_anterior: string; saldo_final: string;
  linhas: { id: number; data: string; historico: string | null; debito: string; credito: string; saldo: string; contrapartida: string | null; origem_rotulo: string }[] };
type Resultado = { empresa_id: number; razao_social: string; ok: boolean; erro?: string; lancamentos: number; pendencias: string[] };

const num = (v: string | number) => Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const sd = (v: string) => { const n = Number(v); return Math.abs(n) < 0.005 ? "0,00" : `${num(Math.abs(n))} ${n > 0 ? "D" : "C"}`; };
const dia = (d: string) => new Date(d + "T12:00:00").toLocaleDateString("pt-BR");
const fimDoMes = (c: string) => { const [a, m] = c.split("-").map(Number); return `${c}-${String(new Date(a, m, 0).getDate()).padStart(2, "0")}`; };

export default function BalancetePagina() {
  const { empresa, empresasSel } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [eid, setEid] = useState<number | null>(null);
  const [ini, setIni] = useState(`${comp}-01`);
  const [fim, setFim] = useState(fimDoMes(comp));
  const [nivel, setNivel] = useState("");
  const [zeradas, setZeradas] = useState(false);
  const [b, setB] = useState<Balancete | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [contabilizando, setContabilizando] = useState(false);
  const [resultados, setResultados] = useState<Resultado[] | null>(null);
  const [razao, setRazao] = useState<Razao | null>(null);

  useEffect(() => { setIni(`${comp}-01`); setFim(fimDoMes(comp)); }, [comp]);
  const empresas = useMemo(() => [...empresasSel].sort(compararCodigo), [empresasSel]);
  useEffect(() => { setEid((x) => (empresa ? empresa.id : x && empresas.some((e) => e.id === x) ? x : empresas[0]?.id ?? null)); }, [empresa, empresas]);

  const qs = `empresa_id=${eid}&inicio=${ini}&fim=${fim}${nivel ? `&nivel=${nivel}` : ""}${zeradas ? "&zeradas=true" : ""}`;
  const carregar = useCallback(async () => {
    if (!eid || !ini || !fim) return;
    setErro(null);
    try { setB(await api.get<Balancete>(`/api/contabil/balancete?${qs}`)); } catch (ex) { setB(null); setErro((ex as Error).message); }
  }, [eid, ini, fim, qs]);
  useEffect(() => { setB(null); carregar(); }, [carregar]);

  const contabilizar = async (ids: number[]) => {
    setContabilizando(true);
    try {
      const r = await api.post<{ resultados: Resultado[] }>("/api/contabil/contabilizar", { empresa_ids: ids, competencia: comp });
      setResultados(r.resultados);
      const ok = r.resultados.filter((x) => x.ok).length;
      avisar(ok === r.resultados.length ? "ok" : "erro", `${ok} de ${r.resultados.length} empresas contabilizadas em ${fmtCompLongo(comp)}`);
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); } finally { setContabilizando(false); }
  };
  const fechada = !!b?.fechadas.includes(`${comp}-01`);
  const alternarFechamento = async () => {
    if (!eid) return;
    try { await api.post("/api/contabil/fechamento", { empresa_id: eid, competencia: comp, fechar: !fechada }); avisar("ok", fechada ? "Período aberto" : "Período fechado"); await carregar(); }
    catch (ex) { avisar("erro", (ex as Error).message); }
  };
  const abrirRazao = async (l: Linha) => {
    try { setRazao(await api.get<Razao>(`/api/contabil/razao?empresa_id=${eid}&conta_id=${l.conta_id}&inicio=${ini}&fim=${fim}`)); }
    catch (ex) { avisar("erro", (ex as Error).message); }
  };
  const excel = () => b && baixar(`/api/contabil/balancete/excel?${qs}`, `balancete-${b.empresa.codigo || b.empresa.cnpj}-${ini}-a-${fim}.xlsx`).catch((e) => avisar("erro", e.message));

  const dif = b ? Number(b.totais.debito) - Number(b.totais.credito) : 0;

  return (
    <div>
      <Cabecalho sobretitulo="Contábil" titulo="Balancete de Verificação"
        subtitulo={b ? `${b.empresa.codigo ? b.empresa.codigo + " · " : ""}${b.empresa.razao_social} · Plano ${b.plano.codigo} - ${b.plano.nome}` : "Saldos por conta a partir dos lançamentos"}
        acoes={<>
          {empresas.length > 1 && <Botao variante="secundario" carregando={contabilizando} onClick={() => contabilizar(empresas.map((e) => e.id))}>Contabilizar todas ({empresas.length})</Botao>}
          <Botao variante="secundario" icone={<Calculator className="h-4 w-4" />} carregando={contabilizando} disabled={!eid || fechada} onClick={() => eid && contabilizar([eid])}>Contabilizar competência</Botao>
          <Botao variante="secundario" icone={<Download className="h-4 w-4" />} disabled={!b} onClick={excel}>Excel</Botao>
          <Botao icone={fechada ? <LockOpen className="h-4 w-4" /> : <Lock className="h-4 w-4" />} disabled={!b} onClick={alternarFechamento}>{fechada ? "Abrir período" : "Fechar período"}</Botao>
        </>} />

      <div className="mb-5 flex flex-wrap items-end gap-3">
        {!empresa && (
          <label className="min-w-[260px]"><span className="label">Empresa</span>
            <select className="input" value={eid ?? ""} onChange={(e) => setEid(Number(e.target.value))}>
              {empresas.map((e) => <option key={e.id} value={e.id}>{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</option>)}
            </select></label>
        )}
        <label><span className="label">De</span><input type="date" className="input" value={ini} onChange={(e) => setIni(e.target.value)} /></label>
        <label><span className="label">Até</span><input type="date" className="input" value={fim} onChange={(e) => setFim(e.target.value)} /></label>
        <label><span className="label">Nível</span>
          <select className="input" value={nivel} onChange={(e) => setNivel(e.target.value)}>
            <option value="">Até a analítica</option><option value="1">1</option><option value="2">2</option><option value="3">3</option>
          </select></label>
        <label className="flex items-center gap-2 pb-2.5 text-sm text-slate-600"><input type="checkbox" className="h-4 w-4 accent-marca-600" checked={zeradas} onChange={(e) => setZeradas(e.target.checked)} />Mostrar contas zeradas</label>
        {fechada && <span className="pb-2"><Selo cor="azul">Competência fechada</Selo></span>}
      </div>

      {resultados && (
        <Cartao titulo="Contabilização" className="mb-5" acoes={<Botao variante="fantasma" onClick={() => setResultados(null)}>Fechar</Botao>}>
          <ul className="space-y-2 text-sm">{resultados.map((r) => (
            <li key={r.empresa_id}>
              <span className={r.ok ? "font-medium text-slate-700" : "font-medium text-rose-700"}>{r.razao_social}: </span>
              {r.ok ? `${r.lancamentos} lançamentos` : r.erro}
              {r.pendencias?.length > 0 && <ul className="mt-1 list-disc pl-5 text-amber-700">{r.pendencias.map((p, i) => <li key={i}>{p}</li>)}</ul>}
            </li>
          ))}</ul>
        </Cartao>
      )}

      {!eid ? <Cartao><Vazio icone={<Scale className="h-6 w-6" />} titulo="Nenhuma empresa no filtro" /></Cartao>
        : erro ? <Cartao><p className="text-sm text-rose-700">{erro}</p></Cartao>
        : !b ? <Cartao><p className="text-sm text-slate-500">Carregando…</p></Cartao> : (
          <>
            <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Kpi rotulo="Débitos do período" valor={brl(b.totais.debito)} />
              <Kpi rotulo="Créditos do período" valor={brl(b.totais.credito)} />
              <Kpi rotulo="Diferença" valor={brl(dif)} tom={Math.abs(dif) < 0.005 ? "verde" : "rosa"} rodape={Math.abs(dif) < 0.005 ? "Débito = crédito" : "Confira os lançamentos"} />
              <Kpi rotulo="Resultado do período" valor={brl(b.resultado)} destaque
                rodape={b.contabilizado_em ? `Contabilizado em ${new Date(b.contabilizado_em.endsWith("Z") || b.contabilizado_em.includes("+") ? b.contabilizado_em : b.contabilizado_em + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}` : "Ainda não contabilizado"} />
            </div>
            {b.alertas.length > 0 && (
              <div className="mb-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                {b.alertas.map((a, i) => <p key={i} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{a}</p>)}
              </div>
            )}
            <Cartao semPadding>
              {!b.linhas.length ? (
                <Vazio icone={<Scale className="h-6 w-6" />} titulo="Sem lançamentos no período"
                  texto="Clique em Contabilizar competência para gerar os lançamentos das notas, da apuração, da folha e dos pagamentos."
                  acao={<Botao icone={<Calculator className="h-4 w-4" />} carregando={contabilizando} onClick={() => contabilizar([eid])}>Contabilizar competência</Botao>} />
              ) : (
                <div className="overflow-x-auto">
                  <table className="tabela">
                    <thead><tr><th>Classificação</th><th className="text-right">Cód.</th><th>Conta</th><th className="text-right">Saldo anterior</th>
                      <th className="text-right">Débito</th><th className="text-right">Crédito</th><th className="text-right">Saldo atual</th></tr></thead>
                    <tbody>
                      {b.linhas.map((l) => (
                        <tr key={l.conta_id} className={`cursor-pointer ${l.tipo === "S" ? "bg-slate-50/60 font-semibold text-slate-800" : "text-slate-700"}`} onClick={() => abrirRazao(l)} title="Abrir o razão da conta">
                          <td className="whitespace-nowrap">{l.classificacao}</td>
                          <td className="text-right tabular-nums">{l.codigo ?? ""}</td>
                          <td style={{ paddingLeft: `${0.75 + (l.nivel - 1) * 0.9}rem` }}>{l.nome}</td>
                          <td className="whitespace-nowrap text-right tabular-nums">{sd(l.saldo_anterior)}</td>
                          <td className="whitespace-nowrap text-right tabular-nums">{Number(l.debito) ? num(l.debito) : ""}</td>
                          <td className="whitespace-nowrap text-right tabular-nums">{Number(l.credito) ? num(l.credito) : ""}</td>
                          <td className="whitespace-nowrap text-right tabular-nums">{sd(l.saldo_atual)}</td>
                        </tr>
                      ))}
                      <tr className="bg-marca-50 font-semibold"><td /><td /><td>Total</td><td className="text-right tabular-nums">{sd(b.totais.saldo_anterior)}</td>
                        <td className="text-right tabular-nums">{num(b.totais.debito)}</td><td className="text-right tabular-nums">{num(b.totais.credito)}</td>
                        <td className="text-right tabular-nums">{sd(b.totais.saldo_atual)}</td></tr>
                    </tbody>
                  </table>
                </div>
              )}
            </Cartao>
            <p className="mt-3 text-xs text-slate-400">Clique numa conta para ver o razão. D = saldo devedor, C = saldo credor.</p>
          </>
        )}

      <Modal aberto={!!razao} titulo={razao ? `Razão · ${razao.conta.codigo ?? razao.conta.classificacao} ${razao.conta.nome}` : ""} onFechar={() => setRazao(null)} largura="max-w-5xl">
        {razao && (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr><th>Data</th><th>Origem</th><th>Histórico</th><th>Contrapartida</th><th className="text-right">Débito</th><th className="text-right">Crédito</th><th className="text-right">Saldo</th></tr></thead>
              <tbody>
                <tr className="text-slate-500"><td colSpan={6}>Saldo anterior</td><td className="text-right tabular-nums">{sd(razao.saldo_anterior)}</td></tr>
                {razao.linhas.map((l) => (
                  <tr key={l.id}><td className="whitespace-nowrap">{dia(l.data)}</td><td><Selo>{l.origem_rotulo}</Selo></td><td>{l.historico}</td><td className="text-slate-500">{l.contrapartida}</td>
                    <td className="text-right tabular-nums">{Number(l.debito) ? num(l.debito) : ""}</td><td className="text-right tabular-nums">{Number(l.credito) ? num(l.credito) : ""}</td>
                    <td className="whitespace-nowrap text-right tabular-nums">{sd(l.saldo)}</td></tr>
                ))}
                <tr className="font-semibold"><td colSpan={6}>Saldo final</td><td className="text-right tabular-nums">{sd(razao.saldo_final)}</td></tr>
              </tbody>
            </table>
          </div>
        )}
      </Modal>
    </div>
  );
}
