import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, FileText, Landmark, Search } from "lucide-react";
import { api, ApiError, brl, compararCodigo, fmtCnpj } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Kpi, Modal, Selo, useAviso, Vazio } from "../components/ui";

/** v0.22.0: Pagamentos e-CAC > Consulta Pagamentos (Integra Contador, PAGTOWEB / PAGAMENTOS71). */
type Parte = { codigo_receita: string | null; descricao_receita: string | null; periodo_apuracao: string | null; valor_total: string; valor_principal: string; valor_multa: string; valor_juros: string };
type Pagamento = {
  id: number; empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; numero_documento: string; tipo: string | null;
  tipo_descricao: string | null; periodo_apuracao: string | null; data_arrecadacao: string | null; data_vencimento: string | null;
  codigo_receita: string | null; descricao_receita: string | null; valor_total: string; valor_principal: string; valor_multa: string; valor_juros: string;
  partes: Parte[]; vinculo: string | null; contabilizado: boolean; comprovante: boolean; atrasado: boolean; consultado_em: string | null;
};
type Resultado = { empresa_id: number; razao_social: string; ok: boolean; novos?: number; atualizados?: number; erro?: string };

const dia = (d?: string | null) => (d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("pt-BR") : "—");
const per = (d?: string | null) => (d ? `${d.slice(5, 7)}/${d.slice(0, 4)}` : "—");
const fimDoMes = (c: string) => { const [a, m] = c.split("-").map(Number); return `${c}-${String(new Date(a, m, 0).getDate()).padStart(2, "0")}`; };
const fmtDoc = (n: string) => n.replace(/^(\d{2})(\d{2})(\d{5})(\d{7})(\d)$/, "$1.$2.$3.$4-$5");

export default function ConsultaPagamentos() {
  const { empresasSel, naSelecao } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  // pagamentos de uma competência costumam sair no mês seguinte: o padrão é o mês após a competência
  const [ini, setIni] = useState("");
  const [fim, setFim] = useState("");
  const [lista, setLista] = useState<Pagamento[] | null>(null);
  const [tipo, setTipo] = useState("");
  const [busca, setBusca] = useState("");
  const [abertos, setAbertos] = useState<Set<number>>(new Set());
  const [consultando, setConsultando] = useState(false);
  const [resultados, setResultados] = useState<Resultado[] | null>(null);
  const [comprovante, setComprovante] = useState<Pagamento | null>(null);
  const [abrindo, setAbrindo] = useState(false);

  useEffect(() => {
    const [a, m] = comp.split("-").map(Number);
    const x = new Date(a, m, 1);
    const prox = `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`;
    setIni(`${prox}-01`); setFim(fimDoMes(prox));
  }, [comp]);

  const carregar = useCallback(async () => {
    if (!ini || !fim) return;
    setLista(await api.get<Pagamento[]>(`/api/pagamentos-ecac?inicio=${ini}&fim=${fim}`));
  }, [ini, fim]);
  useEffect(() => { setLista(null); carregar().catch((e) => avisar("erro", e.message)); }, [carregar, avisar]);

  const linhas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    return (lista ?? []).filter((p) => naSelecao(p.empresa_id))
      .filter((p) => !tipo || (tipo === "DAS" ? (p.tipo ?? "").toUpperCase().includes("DAS") : !(p.tipo ?? "").toUpperCase().includes("DAS")))
      .filter((p) => !t || `${p.codigo ?? ""} ${p.razao_social} ${p.numero_documento} ${p.codigo_receita ?? ""}`.toLowerCase().includes(t) || p.cnpj.includes(t.replace(/\D/g, "") || "x"))
      .sort((a, b) => (a.data_arrecadacao ?? "").localeCompare(b.data_arrecadacao ?? "") || compararCodigo(a, b));
  }, [lista, naSelecao, tipo, busca]);

  const varias = new Set(linhas.map((p) => p.empresa_id)).size > 1;
  const soma = (k: keyof Pagamento) => linhas.reduce((s, p) => s + Number(p[k] || 0), 0);
  const semVinculo = linhas.filter((p) => !p.vinculo).length;
  const pendentes = linhas.filter((p) => !p.contabilizado).length;

  const consultar = async () => {
    if (!empresasSel.length) { avisar("erro", "Nenhuma empresa no filtro"); return; }
    setConsultando(true);
    try {
      const r = await api.post<{ resultados: Resultado[] }>("/api/pagamentos-ecac/consultar", { empresa_ids: empresasSel.map((e) => e.id), inicio: ini, fim });
      setResultados(r.resultados);
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); } finally { setConsultando(false); }
  };

  const abrirComprovante = async (p: Pagamento) => {
    setAbrindo(true);
    try {
      const r = await fetch(`/api/pagamentos-ecac/${p.id}/comprovante`, { credentials: "include" });
      if (!r.ok) throw new ApiError((await r.json().catch(() => null))?.detail ?? r.statusText, r.status);
      window.open(URL.createObjectURL(await r.blob()), "_blank");
      setComprovante(null);
      await carregar();
    } catch (ex) { avisar("erro", (ex as Error).message); } finally { setAbrindo(false); }
  };

  const alternar = (id: number) => setAbertos((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  return (
    <div>
      <Cabecalho sobretitulo="Pagamentos e-CAC" titulo="Consulta Pagamentos"
        subtitulo={`DAS e DARF pagos segundo a Receita Federal, com principal, multa e juros (Integra Contador)${!varias && linhas[0] ? ` · ${linhas[0].razao_social}` : ""}.`}
        acoes={<Botao icone={<Landmark className="h-4 w-4" />} carregando={consultando} onClick={consultar}>Consultar na Receita ({empresasSel.length})</Botao>} />

      <div className="mb-5 flex flex-wrap items-end gap-3">
        <label><span className="label">Pagas de</span><input type="date" className="input" value={ini} onChange={(e) => setIni(e.target.value)} /></label>
        <label><span className="label">até</span><input type="date" className="input" value={fim} onChange={(e) => setFim(e.target.value)} /></label>
        <label><span className="label">Tipo</span>
          <select className="input" value={tipo} onChange={(e) => setTipo(e.target.value)}><option value="">DAS e DARF</option><option value="DAS">Só DAS</option><option value="DARF">Só DARF e outros</option></select></label>
        <label className="min-w-[220px] flex-1"><span className="label">Buscar</span>
          <span className="relative block"><Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input !pl-9" value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Empresa, CNPJ, documento ou código de receita" /></span></label>
      </div>

      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi rotulo="Pago no período" valor={brl(soma("valor_total"))} destaque />
        <Kpi rotulo="Multa e juros" valor={brl(soma("valor_multa") + soma("valor_juros"))} tom="laranja" />
        <Kpi rotulo="Sem vínculo no sistema" valor={semVinculo} tom="ambar" rodape="DAS sem apuração ou DARF sem DCTFWeb guardada" />
        <Kpi rotulo="Ainda não contabilizados" valor={pendentes} tom="azul" rodape="Contabilize no Balancete" />
      </div>

      {resultados && (
        <Cartao titulo="Resultado da consulta" className="mb-5" acoes={<Botao variante="fantasma" onClick={() => setResultados(null)}>Fechar</Botao>}>
          <ul className="space-y-1 text-sm">{resultados.map((r) => (
            <li key={r.empresa_id} className={r.ok ? "text-slate-600" : "text-rose-700"}>{r.razao_social}: {r.ok ? `${r.novos} novos, ${r.atualizados} atualizados` : r.erro}</li>
          ))}</ul>
        </Cartao>
      )}

      <Cartao semPadding>
        {!lista ? <p className="p-5 text-sm text-slate-500">Carregando…</p> : !linhas.length ? (
          <Vazio icone={<Landmark className="h-6 w-6" />} titulo="Nenhum pagamento neste período"
            texto="Clique em Consultar na Receita para buscar os DAS e DARF pagos das empresas do filtro. Cada empresa é uma consulta ao Integra Contador." />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr><th />{varias && <th>Empresa</th>}<th>Data pagamento</th><th>Tipo</th><th>Período</th><th>Documento</th>
                <th className="text-right">Principal</th><th className="text-right">Multa</th><th className="text-right">Juros</th><th className="text-right">Total</th><th>Vínculo</th><th>Contábil</th><th /></tr></thead>
              <tbody>
                {linhas.map((p) => (
                  <Fragment key={p.id}>
                    <tr>
                      <td>{p.partes.length > 0 && <button className="rounded p-1 text-slate-400 hover:bg-slate-100" onClick={() => alternar(p.id)} title="Desmembramentos">
                        {abertos.has(p.id) ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}</button>}</td>
                      {varias && <td className="min-w-[180px]"><p className="font-medium text-slate-700">{p.codigo ? `${p.codigo} · ` : ""}{p.razao_social}</p><p className="text-xs text-slate-400">{fmtCnpj(p.cnpj)}</p></td>}
                      <td className="whitespace-nowrap">{dia(p.data_arrecadacao)}{p.atrasado && <p className="mt-0.5"><Selo cor="vermelho">após o vencimento</Selo></p>}</td>
                      <td>{p.tipo}{p.codigo_receita && <p className="text-xs text-slate-400">{p.codigo_receita}</p>}</td>
                      <td>{per(p.periodo_apuracao)}</td>
                      <td className="whitespace-nowrap font-mono text-xs">{fmtDoc(p.numero_documento)}</td>
                      <td className="text-right tabular-nums">{brl(p.valor_principal)}</td>
                      <td className="text-right tabular-nums">{brl(p.valor_multa)}</td>
                      <td className="text-right tabular-nums">{brl(p.valor_juros)}</td>
                      <td className="text-right font-medium tabular-nums">{brl(p.valor_total)}</td>
                      <td>{p.vinculo ? <Selo cor="azul">{p.vinculo}</Selo> : <Selo cor="amarelo">Sem vínculo</Selo>}</td>
                      <td>{p.contabilizado ? <Selo cor="verde">Contabilizado</Selo> : <Selo>Pendente</Selo>}</td>
                      <td><button className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-marca-700 hover:bg-marca-50"
                        onClick={() => (p.comprovante ? abrirComprovante(p) : setComprovante(p))}><FileText className="h-3.5 w-3.5" />Comprovante</button></td>
                    </tr>
                    {abertos.has(p.id) && p.partes.map((x, i) => (
                      <tr key={i} className="bg-slate-50/70 text-xs text-slate-600">
                        <td />{varias && <td />}<td colSpan={2} className="pl-6">{x.codigo_receita} {x.descricao_receita ?? ""}</td><td>{per(x.periodo_apuracao)}</td><td />
                        <td className="text-right tabular-nums">{brl(x.valor_principal)}</td><td className="text-right tabular-nums">{brl(x.valor_multa)}</td>
                        <td className="text-right tabular-nums">{brl(x.valor_juros)}</td><td className="text-right tabular-nums">{brl(x.valor_total)}</td><td colSpan={3} />
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Cartao>

      <Modal aberto={!!comprovante} titulo="Emitir comprovante" onFechar={() => setComprovante(null)}>
        <p className="text-sm text-slate-600">O comprovante de arrecadação do documento {comprovante && fmtDoc(comprovante.numero_documento)} é emitido pelo Integra Contador
          (serviço de emissão, cobrado pelo SERPRO). Ele fica guardado: abrir de novo não gera outra cobrança.</p>
        <div className="mt-5 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setComprovante(null)}>Cancelar</Botao>
          <Botao carregando={abrindo} onClick={() => comprovante && abrirComprovante(comprovante)}>Emitir e abrir</Botao>
        </div>
      </Modal>
    </div>
  );
}
