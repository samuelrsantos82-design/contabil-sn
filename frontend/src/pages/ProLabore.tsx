import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Calculator, HandCoins, Loader2, Search, Trash2 } from "lucide-react";
import { api, brl, fmtCnpj, fmtComp, fmtCpf, fmtData } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Gerado = { id: number; competencia: string; valor: string; inss: string; irrf: string; liquido: string; data_pagamento: string | null };
type Linha = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; socio_id: number; socio: string; cpf: string | null;
  valor: string; dependentes: number; ultima_competencia: string | null; gerado: Gerado | null; pendencias: string[];
};
type Resp = { competencia: string; linhas: Linha[]; parametros: { salario_minimo: string; teto_inss: string } };
type Resultado = { gerados: (Gerado & { socio: string; avisos: string[]; deducao: string; reducao: string })[]; erros: string[] };

/** Trabalhista › Cadastro Pró-labore: sócios com pró-labore e o último pró-labore gerado. */
export default function ProLabore() {
  const { empresa, todas } = useApp();
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [dados, setDados] = useState<Resp | null>(null);
  const [busca, setBusca] = useState("");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [pagamento, setPagamento] = useState("");
  const [gerando, setGerando] = useState(false);
  const [resultado, setResultado] = useState<Resultado | null>(null);

  const carregar = useCallback(async () => {
    setDados(await api.get<Resp>(`/api/trabalhista/pro-labore?competencia=${comp}`));
  }, [comp]);
  useEffect(() => { setDados(null); setSel(new Set()); carregar().catch((e) => avisar("erro", (e as Error).message)); }, [carregar, avisar]);

  const linhas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (dados?.linhas ?? [])
      .filter((l) => todas || !empresa || l.empresa_id === empresa.id)
      .filter((l) => !t || `${l.codigo ?? ""} ${l.razao_social} ${l.socio}`.toLowerCase().includes(t) || (dig.length >= 3 && (l.cnpj.includes(dig) || (l.cpf ?? "").includes(dig))));
  }, [dados, busca, todas, empresa]);

  const alternar = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const todosMarcados = linhas.length > 0 && linhas.every((l) => sel.has(l.socio_id));

  const gerar = async () => {
    const ids = sel.size ? [...sel] : linhas.map((l) => l.socio_id);
    if (!ids.length) return;
    setGerando(true);
    try {
      const r = await api.post<Resultado>("/api/trabalhista/pro-labore/gerar", { competencia: comp, socio_ids: ids, data_pagamento: pagamento || null });
      setResultado(r);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setGerando(false);
    }
  };

  const excluir = async (g: Gerado) => {
    try {
      await api.del(`/api/trabalhista/pro-labore/${g.id}`);
      avisar("ok", "Pró-labore da competência excluído");
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const total = linhas.reduce((t, l) => t + Number(l.valor || 0), 0);

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Cadastro Pró-labore"
        subtitulo="Sócios marcados com pró-labore no Quadro Societário. O valor e os dados do sócio são alterados no cadastro da empresa."
        acoes={<>
          <label className="flex items-center gap-2 text-xs text-slate-500" title="Data do pagamento (S-1210). Vazio: último dia da competência">
            Pagamento
            <input type="date" className="input w-40" value={pagamento} onChange={(e) => setPagamento(e.target.value)} />
          </label>
          <Botao icone={<Calculator className="h-4 w-4" />} carregando={gerando} onClick={gerar} disabled={!linhas.length}>
            {sel.size ? `Gerar pró-labore (${sel.size})` : "Gerar pró-labore de todos"}
          </Botao>
        </>} />

      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <Search className="h-4 w-4 text-slate-400" />
          <input className="min-w-64 flex-1 bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" placeholder="Buscar código, empresa, sócio, CNPJ ou CPF"
            value={busca} onChange={(e) => setBusca(e.target.value)} />
          <span className="text-xs text-slate-500">Competência <b className="capitalize text-slate-700">{fmtComp(comp)}</b></span>
          <span className="text-xs text-slate-500">Total <b className="text-slate-700">{brl(total)}</b></span>
          {dados && <span className="text-xs text-slate-400" title="Parâmetros do cálculo">Salário mínimo {brl(dados.parametros.salario_minimo)} · teto INSS {brl(dados.parametros.teto_inss)}</span>}
        </div>
        {dados === null ? (
          <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
        ) : linhas.length === 0 ? (
          <Vazio icone={<HandCoins className="h-6 w-6" />} titulo="Nenhum sócio com pró-labore"
            texto='Em Empresas › Quadro Societário, marque "Tem pró-labore?" = Sim no sócio e informe o valor.' />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr>
                <th className="w-8"><input type="checkbox" checked={todosMarcados} onChange={() => setSel(todosMarcados ? new Set() : new Set(linhas.map((l) => l.socio_id)))} /></th>
                <th>Código</th><th>Razão social</th><th>CNPJ</th><th>Sócio</th><th className="text-right">Valor pró-labore</th><th>Última competência</th>
                <th className="text-right">Gerado em {fmtComp(comp)}</th><th className="w-10" />
              </tr></thead>
              <tbody>
                {linhas.map((l) => (
                  <tr key={l.socio_id} className={sel.has(l.socio_id) ? "bg-marca-50/40" : ""}>
                    <td><input type="checkbox" checked={sel.has(l.socio_id)} onChange={() => alternar(l.socio_id)} /></td>
                    <td className="font-mono text-xs text-slate-500">{l.codigo || "—"}</td>
                    <td className="min-w-48 font-medium">{l.razao_social}</td>
                    <td className="whitespace-nowrap tabular-nums">{fmtCnpj(l.cnpj)}</td>
                    <td className="min-w-44">
                      <div>{l.socio}</div>
                      <div className="flex items-center gap-1.5 whitespace-nowrap text-xs text-slate-400">{fmtCpf(l.cpf)}
                        {l.pendencias.length > 0 && <span title={l.pendencias.join("\n")}><Selo cor="amarelo">e-Social incompleto</Selo></span>}</div>
                    </td>
                    <td className="text-right font-medium tabular-nums">{brl(l.valor)}</td>
                    <td>{l.ultima_competencia ? <span className="capitalize">{fmtComp(l.ultima_competencia)}</span> : <span className="text-slate-400">Nenhum gerado</span>}</td>
                    {l.gerado ? (<>
                      <td className="whitespace-nowrap text-right" title={`Pagamento em ${fmtData(l.gerado.data_pagamento ? l.gerado.data_pagamento + "T12:00:00" : null)}`}>
                        <div className="font-medium tabular-nums">{brl(l.gerado.liquido)} <span className="text-xs font-normal text-slate-400">líquido</span></div>
                        <div className="text-xs tabular-nums text-slate-400">INSS {brl(l.gerado.inss)} · IRRF {brl(l.gerado.irrf)}</div>
                      </td>
                      <td><button className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600" title="Excluir o pró-labore desta competência" onClick={() => excluir(l.gerado!)}><Trash2 className="h-4 w-4" /></button></td>
                    </>) : <><td className="text-right text-xs text-slate-400">Não gerado</td><td /></>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Cartao>
      <p className="mt-3 text-xs text-slate-400">INSS: alíquota do contribuinte individual (11%) até o teto e IRRF pela tabela vigente em Trabalhista › Tabelas de Cálculo: tabela mensal com deduções legais ou desconto simplificado (o que for melhor) e a redução da Lei 15.270/2025 até R$ 7.350,00.
        Os eventos S-1200, S-1210 e S-1299 do mês saem em Trabalhista › Eventos e-Social.</p>

      <Modal aberto={!!resultado} titulo="Pró-labore gerado" onFechar={() => setResultado(null)} largura="max-w-3xl">
        {resultado && (
          <div className="space-y-3">
            {resultado.erros.length > 0 && (
              <div className="flex gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <ul>{resultado.erros.map((e) => <li key={e}>{e}</li>)}</ul></div>
            )}
            <table className="tabela">
              <thead><tr><th>Sócio</th><th className="text-right">Pró-labore</th><th className="text-right">INSS</th><th className="text-right">IRRF</th><th className="text-right">Líquido</th><th>Pagamento</th></tr></thead>
              <tbody>{resultado.gerados.map((g) => (
                <tr key={g.id}>
                  <td>{g.socio}{g.avisos.map((a) => <div key={a} className="text-xs text-amber-600">{a}</div>)}
                    <div className="text-xs text-slate-400">IR com {g.deducao === "simplificado" ? "desconto simplificado" : "deduções legais"}{Number(g.reducao) > 0 ? `, redução de ${brl(g.reducao)}` : ""}</div></td>
                  <td className="text-right tabular-nums">{brl(g.valor)}</td><td className="text-right tabular-nums">{brl(g.inss)}</td>
                  <td className="text-right tabular-nums">{brl(g.irrf)}</td><td className="text-right font-medium tabular-nums">{brl(g.liquido)}</td>
                  <td>{fmtData(g.data_pagamento ? g.data_pagamento + "T12:00:00" : null)}</td>
                </tr>))}</tbody>
            </table>
            <div className="flex justify-end"><Botao onClick={() => setResultado(null)}>Fechar</Botao></div>
          </div>
        )}
      </Modal>
    </>
  );
}
