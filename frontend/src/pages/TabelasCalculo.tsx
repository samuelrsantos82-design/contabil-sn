import { useEffect, useState } from "react";
import { Copy, Pencil, Plus, Table2, Trash2 } from "lucide-react";
import { api, brl, fmtComp } from "../api";
import { useCompetencia } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type FaixaInss = { ate: string; aliquota: string };
type FaixaIrrf = { ate: string | null; aliquota: string; deduzir: string };
type Inss = { id?: number; vigencia: string; salario_minimo: string; teto: string; aliquota_ci: string; faixas: FaixaInss[]; observacao: string | null };
type Irrf = {
  id?: number; vigencia: string; faixas: FaixaIrrf[]; deducao_dependente: string; desconto_simplificado: string;
  isencao_ate: string | null; reducao_ate: string | null; reducao_a: string | null; reducao_b: string | null; observacao: string | null;
};
type Resp = { competencia: string; inss: Inss[]; irrf: Irrf[]; vigente: { inss: number | null; irrf: number | null } };
type Aba = "inss" | "irrf";

const pctFmt = (v: string) => `${Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 4 })}%`;
const proxAno = (v: string) => `${Number(v.slice(0, 4)) + 1}-01`;

export default function TabelasCalculo() {
  const avisar = useAviso();
  const [comp] = useCompetencia();
  const [aba, setAba] = useState<Aba>("inss");
  const [dados, setDados] = useState<Resp | null>(null);
  const [inss, setInss] = useState<Inss | null>(null);
  const [irrf, setIrrf] = useState<Irrf | null>(null);

  const carregar = () => api.get<Resp>(`/api/tabelas-calculo?competencia=${comp}`).then(setDados).catch((e) => avisar("erro", e.message));
  useEffect(() => { carregar(); }, [comp]); // eslint-disable-line react-hooks/exhaustive-deps

  const excluir = async (tipo: Aba, id: number, vig: string) => {
    if (!confirm(`Excluir a tabela de ${tipo === "inss" ? "INSS" : "IRRF"} com vigência ${fmtComp(vig)}?`)) return;
    try {
      await api.del(`/api/tabelas-calculo/${tipo}/${id}`);
      avisar("ok", "Tabela excluída");
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  // "Nova tabela" parte da mais recente, com a vigência no ano seguinte
  const nova = () => {
    if (aba === "inss") {
      const b = dados?.inss[0];
      setInss(b ? { ...b, id: undefined, vigencia: proxAno(b.vigencia), faixas: b.faixas.map((f) => ({ ...f })), observacao: "" }
        : { vigencia: comp, salario_minimo: "", teto: "", aliquota_ci: "11", faixas: [{ ate: "", aliquota: "" }], observacao: "" });
    } else {
      const b = dados?.irrf[0];
      setIrrf(b ? { ...b, id: undefined, vigencia: proxAno(b.vigencia), faixas: b.faixas.map((f) => ({ ...f })), observacao: "" }
        : { vigencia: comp, faixas: [{ ate: "", aliquota: "0", deduzir: "0" }, { ate: null, aliquota: "", deduzir: "" }], deducao_dependente: "", desconto_simplificado: "0",
          isencao_ate: null, reducao_ate: null, reducao_a: null, reducao_b: null, observacao: "" });
    }
  };

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Tabelas de Cálculo"
        subtitulo="Tabelas de INSS e Imposto de Renda Pessoa Física usadas no cálculo do pró-labore. Vale a tabela com a vigência mais recente até a competência."
        acoes={<Botao icone={<Plus className="h-4 w-4" />} onClick={nova}>Nova tabela {aba === "inss" ? "de INSS" : "de IRRF"}</Botao>} />

      <div className="mb-4 flex gap-1 border-b border-slate-200">
        {([["inss", "INSS"], ["irrf", "Imposto de Renda (IRRF)"]] as const).map(([id, rot]) => (
          <button key={id} onClick={() => setAba(id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${aba === id ? "border-marca-500 text-marca-700" : "border-transparent text-slate-500 hover:text-slate-700"}`}>{rot}</button>
        ))}
      </div>

      {dados && (aba === "inss" ? dados.inss : dados.irrf).length === 0 && (
        <Cartao><Vazio icone={<Table2 />} titulo="Nenhuma tabela" texto="Cadastre a tabela para calcular o pró-labore." /></Cartao>
      )}

      <div className="space-y-4">
        {aba === "inss" && dados?.inss.map((t) => (
          <Cartao key={t.id} semPadding
            titulo={<span className="flex items-center gap-2">Vigência {fmtComp(t.vigencia)} {dados.vigente.inss === t.id && <Selo cor="verde">Vigente em {fmtComp(dados.competencia)}</Selo>}</span>}
            subtitulo={t.observacao ?? undefined}
            acoes={<Acoes onEditar={() => setInss({ ...t, faixas: t.faixas.map((f) => ({ ...f })) })} onCopiar={() => setInss({ ...t, id: undefined, vigencia: proxAno(t.vigencia), faixas: t.faixas.map((f) => ({ ...f })) })} onExcluir={() => excluir("inss", t.id!, t.vigencia)} />}>
            <div className="grid gap-5 p-5 md:grid-cols-[1fr_1.4fr]">
              <dl className="grid grid-cols-[auto_1fr] content-start gap-x-4 gap-y-1.5 text-sm">
                <dt className="text-slate-500">Salário mínimo</dt><dd className="font-medium">{brl(t.salario_minimo)}</dd>
                <dt className="text-slate-500">Teto do INSS</dt><dd className="font-medium">{brl(t.teto)}</dd>
                <dt className="text-slate-500">Contribuinte individual (pró-labore)</dt><dd className="font-medium">{pctFmt(t.aliquota_ci)} até o teto</dd>
                <dt className="text-slate-500">INSS máximo do sócio</dt><dd className="font-medium">{brl(Number(t.teto) * Number(t.aliquota_ci) / 100)}</dd>
              </dl>
              <table className="tabela">
                <thead><tr><th>Faixa (empregado)</th><th className="text-right">Salário de contribuição</th><th className="text-right">Alíquota</th></tr></thead>
                <tbody>
                  {t.faixas.map((f, i) => (
                    <tr key={i}><td>{i + 1}ª</td><td className="text-right">{i === 0 ? "até " : `de ${brl(Number(t.faixas[i - 1].ate) + 0.01)} até `}{brl(f.ate)}</td><td className="text-right">{pctFmt(f.aliquota)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Cartao>
        ))}

        {aba === "irrf" && dados?.irrf.map((t) => (
          <Cartao key={t.id} semPadding
            titulo={<span className="flex items-center gap-2">Vigência {fmtComp(t.vigencia)} {dados.vigente.irrf === t.id && <Selo cor="verde">Vigente em {fmtComp(dados.competencia)}</Selo>}</span>}
            subtitulo={t.observacao ?? undefined}
            acoes={<Acoes onEditar={() => setIrrf({ ...t, faixas: t.faixas.map((f) => ({ ...f })) })} onCopiar={() => setIrrf({ ...t, id: undefined, vigencia: proxAno(t.vigencia), faixas: t.faixas.map((f) => ({ ...f })) })} onExcluir={() => excluir("irrf", t.id!, t.vigencia)} />}>
            <div className="grid gap-5 p-5 md:grid-cols-[1fr_1.4fr]">
              <dl className="grid grid-cols-[auto_1fr] content-start gap-x-4 gap-y-1.5 text-sm">
                <dt className="text-slate-500">Dedução por dependente</dt><dd className="font-medium">{brl(t.deducao_dependente)}</dd>
                <dt className="text-slate-500">Desconto simplificado</dt><dd className="font-medium">{brl(t.desconto_simplificado)}</dd>
                <dt className="text-slate-500">Redução do imposto</dt>
                <dd className="font-medium">{t.isencao_ate ? <>zera até {brl(t.isencao_ate)}; até {brl(t.reducao_ate)} reduz {brl(t.reducao_a)} − {t.reducao_b} × rendimento</> : "não há"}</dd>
              </dl>
              <table className="tabela">
                <thead><tr><th>Base de cálculo</th><th className="text-right">Alíquota</th><th className="text-right">Parcela a deduzir</th></tr></thead>
                <tbody>
                  {t.faixas.map((f, i) => (
                    <tr key={i}>
                      <td>{f.ate === null ? `acima de ${brl(t.faixas[i - 1]?.ate)}` : i === 0 ? `até ${brl(f.ate)}` : `de ${brl(Number(t.faixas[i - 1].ate) + 0.01)} até ${brl(f.ate)}`}</td>
                      <td className="text-right">{Number(f.aliquota) ? pctFmt(f.aliquota) : "isento"}</td>
                      <td className="text-right">{Number(f.deduzir) ? brl(f.deduzir) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Cartao>
        ))}
      </div>

      <p className="mt-3 px-1 text-xs text-slate-400">
        Regras do cadastro: uma tabela por vigência; faixas com limites e alíquotas crescentes; no INSS a 1ª faixa vai até o salário mínimo e a última até o teto;
        no IRRF a 1ª faixa é isenta, a última não tem limite e a parcela a deduzir segue a fórmula da Receita. O pró-labore já gerado não muda: gere de novo para recalcular.
      </p>

      {inss && <EditarInss t={inss} onFechar={() => setInss(null)} aoSalvar={() => { setInss(null); carregar(); }} />}
      {irrf && <EditarIrrf t={irrf} onFechar={() => setIrrf(null)} aoSalvar={() => { setIrrf(null); carregar(); }} />}
    </>
  );
}

function Acoes({ onEditar, onCopiar, onExcluir }: { onEditar: () => void; onCopiar: () => void; onExcluir: () => void }) {
  return (
    <div className="flex gap-1">
      <Botao variante="fantasma" icone={<Pencil className="h-4 w-4" />} onClick={onEditar}>Alterar</Botao>
      <Botao variante="fantasma" icone={<Copy className="h-4 w-4" />} onClick={onCopiar} title="Nova tabela a partir desta">Copiar</Botao>
      <Botao variante="fantasma" icone={<Trash2 className="h-4 w-4" />} onClick={onExcluir}>Excluir</Botao>
    </div>
  );
}

function useSalvar(tipo: Aba, aoSalvar: () => void) {
  const avisar = useAviso();
  const [salvando, setSalvando] = useState(false);
  const salvar = async (t: Inss | Irrf) => {
    setSalvando(true);
    try {
      if (t.id) await api.put(`/api/tabelas-calculo/${tipo}/${t.id}`, t);
      else await api.post(`/api/tabelas-calculo/${tipo}`, t);
      avisar("ok", "Tabela salva");
      aoSalvar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setSalvando(false);
    }
  };
  return { salvando, salvar };
}

function EditarInss({ t: inicial, onFechar, aoSalvar }: { t: Inss; onFechar: () => void; aoSalvar: () => void }) {
  const [t, setT] = useState(inicial);
  const { salvando, salvar } = useSalvar("inss", aoSalvar);
  const faixa = (i: number, k: keyof FaixaInss, v: string) => setT({ ...t, faixas: t.faixas.map((f, j) => (j === i ? { ...f, [k]: v } : f)) });
  return (
    <Modal aberto largura="max-w-2xl" titulo={t.id ? "Alterar tabela de INSS" : "Nova tabela de INSS"} onFechar={onFechar}>
      <div className="grid gap-3 sm:grid-cols-4">
        <Campo rotulo="Vigência (início)"><input className="input" type="month" value={t.vigencia} onChange={(e) => setT({ ...t, vigencia: e.target.value })} /></Campo>
        <Campo rotulo="Salário mínimo"><input className="input" inputMode="decimal" value={t.salario_minimo} onChange={(e) => setT({ ...t, salario_minimo: e.target.value })} /></Campo>
        <Campo rotulo="Teto do INSS"><input className="input" inputMode="decimal" value={t.teto} onChange={(e) => setT({ ...t, teto: e.target.value })} /></Campo>
        <Campo rotulo="Contrib. individual %" dica="Pró-labore do sócio (11%)"><input className="input" inputMode="decimal" value={t.aliquota_ci} onChange={(e) => setT({ ...t, aliquota_ci: e.target.value })} /></Campo>
      </div>
      <p className="mb-2 mt-4 text-sm font-semibold text-slate-700">Faixas (empregado, progressiva)</p>
      <table className="tabela">
        <thead><tr><th>Faixa</th><th>Até (R$)</th><th>Alíquota %</th><th className="w-10" /></tr></thead>
        <tbody>
          {t.faixas.map((f, i) => (
            <tr key={i}>
              <td>{i + 1}ª</td>
              <td><input className="input py-1" inputMode="decimal" value={f.ate} onChange={(e) => faixa(i, "ate", e.target.value)} /></td>
              <td><input className="input py-1" inputMode="decimal" value={f.aliquota} onChange={(e) => faixa(i, "aliquota", e.target.value)} /></td>
              <td><button className="text-slate-400 hover:text-rose-600" title="Remover faixa" onClick={() => setT({ ...t, faixas: t.faixas.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" /></button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <button className="mt-2 text-sm font-medium text-marca-700" onClick={() => setT({ ...t, faixas: [...t.faixas, { ate: "", aliquota: "" }] })}>+ Adicionar faixa</button>
      <Campo rotulo="Observação (base legal)"><input className="input" value={t.observacao ?? ""} onChange={(e) => setT({ ...t, observacao: e.target.value })} /></Campo>
      <div className="mt-4 flex justify-end gap-2">
        <Botao variante="secundario" onClick={onFechar}>Cancelar</Botao>
        <Botao carregando={salvando} onClick={() => salvar({ ...t, vigencia: t.vigencia.replace(/^(\d{4}-\d{2}).*/, "$1") })}>Salvar</Botao>
      </div>
    </Modal>
  );
}

function EditarIrrf({ t: inicial, onFechar, aoSalvar }: { t: Irrf; onFechar: () => void; aoSalvar: () => void }) {
  const [t, setT] = useState(inicial);
  const { salvando, salvar } = useSalvar("irrf", aoSalvar);
  const faixa = (i: number, k: keyof FaixaIrrf, v: string) => setT({ ...t, faixas: t.faixas.map((f, j) => (j === i ? { ...f, [k]: v } : f)) });
  const campo = (k: keyof Irrf) => ({ value: (t[k] as string | null) ?? "", onChange: (e: React.ChangeEvent<HTMLInputElement>) => setT({ ...t, [k]: e.target.value || null }) });
  const salvarTudo = () => salvar({
    ...t, faixas: t.faixas.map((f, i) => ({ ...f, ate: i === t.faixas.length - 1 ? null : f.ate })),
  });
  return (
    <Modal aberto largura="max-w-2xl" titulo={t.id ? "Alterar tabela de IRRF" : "Nova tabela de IRRF"} onFechar={onFechar}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Campo rotulo="Vigência (início)"><input className="input" type="month" value={t.vigencia} onChange={(e) => setT({ ...t, vigencia: e.target.value })} /></Campo>
        <Campo rotulo="Dedução por dependente"><input className="input" inputMode="decimal" {...campo("deducao_dependente")} /></Campo>
        <Campo rotulo="Desconto simplificado"><input className="input" inputMode="decimal" {...campo("desconto_simplificado")} /></Campo>
      </div>
      <p className="mb-2 mt-4 text-sm font-semibold text-slate-700">Tabela progressiva mensal</p>
      <table className="tabela">
        <thead><tr><th>Faixa</th><th>Base até (R$)</th><th>Alíquota %</th><th>Parcela a deduzir</th><th className="w-10" /></tr></thead>
        <tbody>
          {t.faixas.map((f, i) => {
            const ultima = i === t.faixas.length - 1;
            return (
              <tr key={i}>
                <td>{i + 1}ª</td>
                <td>{ultima ? <span className="text-sm text-slate-500">acima da anterior</span> : <input className="input py-1" inputMode="decimal" value={f.ate ?? ""} onChange={(e) => faixa(i, "ate", e.target.value)} />}</td>
                <td><input className="input py-1" inputMode="decimal" value={f.aliquota} onChange={(e) => faixa(i, "aliquota", e.target.value)} /></td>
                <td><input className="input py-1" inputMode="decimal" value={f.deduzir} onChange={(e) => faixa(i, "deduzir", e.target.value)} /></td>
                <td><button className="text-slate-400 hover:text-rose-600" title="Remover faixa" onClick={() => setT({ ...t, faixas: t.faixas.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" /></button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <button className="mt-2 text-sm font-medium text-marca-700" onClick={() => setT({ ...t, faixas: [...t.faixas.slice(0, -1), { ate: "", aliquota: "", deduzir: "" }, ...t.faixas.slice(-1)] })}>+ Adicionar faixa</button>
      <p className="mb-1 mt-4 text-sm font-semibold text-slate-700">Redução do imposto (Lei 15.270/2025) <span className="font-normal text-slate-400">opcional</span></p>
      <div className="grid gap-3 sm:grid-cols-4">
        <Campo rotulo="Zera até (R$)"><input className="input" inputMode="decimal" {...campo("isencao_ate")} /></Campo>
        <Campo rotulo="Reduz até (R$)"><input className="input" inputMode="decimal" {...campo("reducao_ate")} /></Campo>
        <Campo rotulo="Valor a (R$)"><input className="input" inputMode="decimal" {...campo("reducao_a")} /></Campo>
        <Campo rotulo="Fator b"><input className="input" inputMode="decimal" {...campo("reducao_b")} /></Campo>
      </div>
      <p className="text-xs text-slate-400">Redução = a − b × rendimento, entre o "zera até" e o "reduz até".</p>
      <Campo rotulo="Observação (base legal)"><input className="input" {...campo("observacao")} /></Campo>
      <div className="mt-4 flex justify-end gap-2">
        <Botao variante="secundario" onClick={onFechar}>Cancelar</Botao>
        <Botao carregando={salvando} onClick={salvarTudo}>Salvar</Botao>
      </div>
    </Modal>
  );
}
