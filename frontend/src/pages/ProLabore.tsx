import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, HandCoins, Loader2, Pencil, Search, Send } from "lucide-react";
import { api, brl, compararCodigo, fmtCnpj, fmtComp, fmtCpf } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type S2300 = {
  situacao: "aceito" | "enviado" | "rejeitado" | "pendente" | "pronto"; recibo: string | null; erro: string | null;
  enviado_em: string | null; pendencias: string[]; importado?: boolean;
  ocorrencias: { codigo: string; descricao: string }[];
  xml_id?: number | null; versao?: string | null; com_local_trabalho?: boolean;
};
type Linha = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; socio_id: number; socio: string; cpf: string | null;
  valor: string | null; inicio: string | null; categoria: string; dependentes: number; matricula: string | null; cbo: string | null; cargo: string | null;
  ultima_competencia: string | null; s2300: S2300; pagamento_pro_labore: Regra; pagamento_lucros: Regra;
};
type Regra = "ultimo_dia" | "quinto_dia_util";
type Resp = { linhas: Linha[]; categorias: Record<string, string>; regras_pagamento: Record<Regra, string> };
type ResultadoEnvio = { enviados: number; erros: number; resultados: { empresa_id: number; razao_social: string; ok: boolean; mensagem: string }[] };
type Form = { valor: string; inicio: string; categoria: string; dependentes: number; matricula: string; cbo: string; cargo: string;
  pagamento_pro_labore: Regra; pagamento_lucros: Regra };
const REGRA_CURTA: Record<Regra, string> = { ultimo_dia: "Último dia", quinto_dia_util: "5º dia útil" };

const STATUS: Record<S2300["situacao"], [string, "slate" | "verde" | "amarelo" | "vermelho" | "azul"]> = {
  aceito: ["Aceito", "verde"], enviado: ["Enviado, aguardando retorno", "azul"], rejeitado: ["Rejeitado", "vermelho"],
  pendente: ["Cadastro incompleto", "amarelo"], pronto: ["Não enviado", "slate"],
};
const fmtDia = (d?: string | null) => (d ? new Date(d + "T12:00:00").toLocaleDateString("pt-BR") : "—");
const fmtDH = (d?: string | null) => (d ? new Date(d.endsWith("Z") || d.includes("+") ? d : d + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "");

/** Trabalhista › Cadastro Pró-labore: dados do pró-labore de cada sócio e o status do S-2300 no e-Social. */
export default function ProLabore() {
  const { empresa, todas, naSelecao } = useApp();
  const avisar = useAviso();
  const [dados, setDados] = useState<Resp | null>(null);
  const [busca, setBusca] = useState("");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [editando, setEditando] = useState<Linha | null>(null);
  const [vendo, setVendo] = useState<Linha | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [consultando, setConsultando] = useState(false);
  const [resultado, setResultado] = useState<ResultadoEnvio | null>(null);

  const carregar = useCallback(async () => {
    setDados(await api.get<Resp>("/api/trabalhista/pro-labore/cadastro"));
  }, []);
  useEffect(() => { carregar().catch((e) => avisar("erro", (e as Error).message)); }, [carregar, avisar]);

  const linhas = useMemo(() => {
    const t = busca.trim().toLowerCase();
    const dig = t.replace(/\D/g, "");
    return (dados?.linhas ?? [])
      .filter((l) => naSelecao(l.empresa_id))
      .filter((l) => !t || `${l.codigo ?? ""} ${l.razao_social} ${l.socio}`.toLowerCase().includes(t) || (dig.length >= 3 && (l.cnpj.includes(dig) || (l.cpf ?? "").includes(dig))))
      .sort(compararCodigo);
  }, [dados, busca, todas, empresa, naSelecao]);

  const alternar = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const todosMarcados = linhas.length > 0 && linhas.every((l) => sel.has(l.socio_id));
  const escolhidas = linhas.filter((l) => sel.has(l.socio_id));
  const empresasEscolhidas = [...new Set(escolhidas.map((l) => l.empresa_id))];

  const enviar = () => enviarEmpresas(empresasEscolhidas);
  const enviarEmpresas = async (empresas: number[]) => {
    setEnviando(true);
    try {
      setResultado(await api.post<ResultadoEnvio>("/api/trabalhista/pro-labore/s2300/enviar", { empresas }));
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  const consultar = async () => {
    setConsultando(true);
    try {
      const r = await api.post<{ lotes: number; processado: number; aguardando: number; mensagens: string[] }>(
        "/api/trabalhista/fases/consultar", { empresas: empresasEscolhidas.length ? empresasEscolhidas : null });
      if (!r.lotes) avisar("ok", "Nenhum lote aguardando retorno do e-Social");
      else if (r.mensagens.length) avisar("erro", r.mensagens.join(" · "));
      else avisar("ok", `${r.processado} lote(s) processado(s)${r.aguardando ? `, ${r.aguardando} ainda em processamento` : ""}`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setConsultando(false);
    }
  };

  const contagem = useMemo(() => {
    const c: Record<string, number> = {};
    for (const l of linhas) c[l.s2300.situacao] = (c[l.s2300.situacao] ?? 0) + 1;
    return c;
  }, [linhas]);

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista" titulo="Cadastro Pró-labore"
        subtitulo='Dados do pró-labore dos sócios marcados com "Tem pró-labore?" = Sim no Quadro Societário, e o envio do S-2300 (início do trabalhador sem vínculo).'
        acoes={<>
          <Botao variante="secundario" carregando={consultando} onClick={consultar} title="Consulta o retorno dos S-2300 enviados">Consultar retornos</Botao>
          <Botao icone={<Send className="h-4 w-4" />} carregando={enviando} onClick={enviar} disabled={!escolhidas.length}
            title={escolhidas.length ? "Envia o S-2300 dos sócios das empresas selecionadas" : "Marque os sócios para enviar"}>
            {escolhidas.length ? `Enviar S-2300 (${empresasEscolhidas.length} empresa${empresasEscolhidas.length > 1 ? "s" : ""})` : "Enviar S-2300"}
          </Botao>
        </>} />

      <Cartao semPadding>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <Search className="h-4 w-4 text-slate-400" />
          <input className="min-w-64 flex-1 bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" placeholder="Buscar código, empresa, sócio, CNPJ ou CPF"
            value={busca} onChange={(e) => setBusca(e.target.value)} />
          {(Object.keys(STATUS) as S2300["situacao"][]).filter((k) => contagem[k]).map((k) => (
            <Selo key={k} cor={STATUS[k][1]}>{STATUS[k][0]}: {contagem[k]}</Selo>
          ))}
        </div>
        {dados === null ? (
          <div className="flex justify-center py-14"><Loader2 className="h-6 w-6 animate-spin text-marca-500" /></div>
        ) : linhas.length === 0 ? (
          <Vazio icone={<HandCoins className="h-6 w-6" />} titulo="Nenhum sócio com pró-labore"
            texto='Em Empresas › Quadro Societário, marque "Tem pró-labore?" = Sim no sócio. Os dados do pró-labore são preenchidos aqui.' />
        ) : (
          <div className="overflow-x-auto">
            <table className="tabela">
              <thead><tr>
                <th className="w-8"><input type="checkbox" checked={todosMarcados} onChange={() => setSel(todosMarcados ? new Set() : new Set(linhas.map((l) => l.socio_id)))} /></th>
                <th>Código</th><th>Empresa</th><th>Sócio</th><th className="text-right">Pró-labore</th><th>Início</th><th>Categoria<div className="text-[10px] font-normal normal-case text-slate-400">Dep. IR</div></th><th>CBO / Cargo</th><th>Pagamento</th><th>Status S-2300</th><th className="w-10" />
              </tr></thead>
              <tbody>
                {linhas.map((l) => {
                  const st = STATUS[l.s2300.situacao];
                  return (
                    <tr key={l.socio_id} className={sel.has(l.socio_id) ? "bg-marca-50/40" : ""}>
                      <td><input type="checkbox" checked={sel.has(l.socio_id)} onChange={() => alternar(l.socio_id)} /></td>
                      <td className="font-mono text-xs text-slate-500">{l.codigo || "—"}</td>
                      <td className="min-w-48"><div className="font-medium">{l.razao_social}</div><div className="text-xs tabular-nums text-slate-400">{fmtCnpj(l.cnpj)}</div></td>
                      <td className="min-w-44"><div>{l.socio}</div><div className="text-xs tabular-nums text-slate-400">{fmtCpf(l.cpf) || "sem CPF"}</div></td>
                      <td className="text-right font-medium tabular-nums">{l.valor ? brl(l.valor) : <span className="text-xs font-normal text-amber-600">Informar</span>}</td>
                      <td className="whitespace-nowrap">{l.inicio ? fmtDia(l.inicio) : <span className="text-xs text-amber-600">Informar</span>}</td>
                      <td className="whitespace-nowrap text-xs" title={dados.categorias[l.categoria]}>{l.categoria}<div className="text-slate-400">{l.dependentes} dep.</div></td>
                      <td className="min-w-36 text-xs"><div className="font-mono">{l.cbo || "—"}</div><div className="text-slate-400">{l.cargo || ""}</div></td>
                      <td className="whitespace-nowrap text-xs" title={`Pró-labore: ${dados.regras_pagamento[l.pagamento_pro_labore]}\nLucros: ${dados.regras_pagamento[l.pagamento_lucros]}`}>
                        <div>Pró-labore: <b className="font-medium">{REGRA_CURTA[l.pagamento_pro_labore]}</b></div>
                        <div className="text-slate-500">Lucros: {REGRA_CURTA[l.pagamento_lucros]}</div>
                      </td>
                      <td>
                        <button className="text-left" onClick={() => setVendo(l)} title="Ver detalhes do S-2300">
                          <Selo cor={st[1]}>{st[0]}</Selo>
                          {l.s2300.situacao === "aceito" && l.s2300.recibo && <div className="mt-0.5 font-mono text-[10px] text-slate-400">{l.s2300.recibo}</div>}
                          {l.s2300.situacao === "pendente" && <div className="mt-0.5 max-w-52 truncate text-[11px] text-amber-600">{l.s2300.pendencias[0]}</div>}
                          {l.s2300.situacao === "rejeitado" && <div className="mt-0.5 max-w-52 truncate text-[11px] text-rose-600">{l.s2300.erro}</div>}
                        </button>
                      </td>
                      <td><button className="rounded-lg p-1.5 text-slate-400 hover:bg-marca-50 hover:text-marca-700" title="Editar dados do pró-labore" onClick={() => setEditando(l)}><Pencil className="h-4 w-4" /></button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Cartao>
      <p className="mt-3 text-xs text-slate-400">O cálculo mensal, o envio da remuneração, do pagamento e do fechamento e os holerites ficam em Trabalhista › Cálculo Folha.
        O S-2300 é enviado uma vez por sócio, com a data de início do pró-labore. Os dados pessoais (endereço, nascimento, sexo) ficam no Quadro Societário da empresa.</p>

      {editando && dados && <EditarCadastro linha={editando} categorias={dados.categorias} regras={dados.regras_pagamento} onFechar={() => setEditando(null)}
        onSalvo={() => { setEditando(null); avisar("ok", "Pró-labore salvo"); carregar(); }} />}

      <Modal aberto={!!vendo} titulo={vendo ? `S-2300 · ${vendo.socio}` : ""} onFechar={() => setVendo(null)} largura="max-w-xl">
        {vendo && (
          <div className="space-y-3 text-sm">
            <p className="text-slate-500">{vendo.razao_social}</p>
            <Selo cor={STATUS[vendo.s2300.situacao][1]}>{STATUS[vendo.s2300.situacao][0]}</Selo>
            {vendo.s2300.recibo && <p>Recibo <span className="font-mono">{vendo.s2300.recibo}</span>{vendo.s2300.importado && " (trazido do e-Social)"}</p>}
            {vendo.s2300.enviado_em && <p className="text-xs text-slate-500">Último envio em {fmtDH(vendo.s2300.enviado_em)}{vendo.s2300.versao ? `, gerado pelo ${vendo.s2300.versao}` : ""}
              {vendo.s2300.xml_id && <> · estabelecimento (localTrabGeral): <b>{vendo.s2300.com_local_trabalho ? "informado" : "não informado"}</b></>}</p>}
            {vendo.s2300.situacao === "rejeitado" && vendo.s2300.xml_id && !vendo.s2300.com_local_trabalho && (
              <div className="rounded-xl border border-sky-200 bg-sky-50 px-3 py-2 text-sky-800">
                Este erro é de um envio feito antes da correção (versão 0.17.1), sem o estabelecimento. Use <b>Enviar novamente</b>: o XML novo já leva o CNPJ do estabelecimento.
              </div>
            )}
            {vendo.s2300.erro && <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-rose-700">{vendo.s2300.erro}
              {vendo.s2300.ocorrencias.map((o) => <div key={o.codigo + o.descricao} className="mt-1 text-xs">{o.codigo} - {o.descricao}</div>)}</div>}
            {vendo.s2300.pendencias.length > 0 && <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
              <p className="mb-1 font-medium">Falta para enviar:</p><ul className="list-disc pl-5">{vendo.s2300.pendencias.map((p) => <li key={p}>{p}</li>)}</ul></div>}
            {vendo.ultima_competencia && <p className="text-xs text-slate-500">Último pró-labore calculado: <span className="capitalize">{fmtComp(vendo.ultima_competencia)}</span></p>}
            <div className="flex flex-wrap justify-end gap-2">
              {vendo.s2300.xml_id && <Botao variante="secundario" onClick={() => window.open(`/api/trabalhista/eventos/xml/${vendo.s2300.xml_id}`, "_blank")}>Baixar XML enviado</Botao>}
              {["rejeitado", "pronto"].includes(vendo.s2300.situacao) && (
                <Botao icone={<Send className="h-4 w-4" />} carregando={enviando} onClick={async () => { const l = vendo; setVendo(null); await enviarEmpresas([l.empresa_id]); }}>
                  {vendo.s2300.situacao === "rejeitado" ? "Enviar novamente" : "Enviar S-2300"}</Botao>
              )}
              <Botao variante={vendo.s2300.situacao === "rejeitado" ? "secundario" : "primario"} onClick={() => setVendo(null)}>Fechar</Botao>
            </div>
          </div>
        )}
      </Modal>

      <Modal aberto={!!resultado} titulo="Envio do S-2300" onFechar={() => setResultado(null)} largura="max-w-2xl">
        {resultado && (
          <div className="space-y-2">
            {resultado.resultados.map((r) => (
              <div key={r.empresa_id} className={`flex gap-2 rounded-xl border px-3 py-2 text-sm ${r.ok ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-rose-200 bg-rose-50 text-rose-700"}`}>
                {r.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />}
                <div><b>{r.razao_social}</b><div>{r.mensagem}</div></div>
              </div>
            ))}
            <div className="flex justify-end pt-1"><Botao onClick={() => setResultado(null)}>Fechar</Botao></div>
          </div>
        )}
      </Modal>
    </>
  );
}

function EditarCadastro({ linha, categorias, regras, onFechar, onSalvo }: { linha: Linha; categorias: Record<string, string>; regras: Record<Regra, string>; onFechar: () => void; onSalvo: () => void }) {
  const [f, setF] = useState<Form>({
    valor: linha.valor ? Number(linha.valor).toFixed(2).replace(".", ",") : "", inicio: linha.inicio ?? "", categoria: linha.categoria || "723",
    dependentes: linha.dependentes, matricula: linha.matricula ?? "", cbo: linha.cbo ?? "", cargo: linha.cargo ?? "",
    pagamento_pro_labore: linha.pagamento_pro_labore ?? "ultimo_dia", pagamento_lucros: linha.pagamento_lucros ?? "ultimo_dia",
  });
  const [erro, setErro] = useState("");
  const [salvando, setSalvando] = useState(false);
  const set = (p: Partial<Form>) => setF((x) => ({ ...x, ...p }));
  const travado = linha.s2300.situacao === "aceito" || linha.s2300.situacao === "enviado";

  const salvar = async () => {
    const valor = Number(f.valor.replace(/\./g, "").replace(",", "."));
    if (!valor || valor <= 0) return setErro("Informe o valor do pró-labore.");
    if (!f.inicio) return setErro("Informe o início do pró-labore.");
    if (f.cbo && f.cbo.length !== 6) return setErro("O CBO tem 6 dígitos.");
    setSalvando(true);
    setErro("");
    try {
      await api.put(`/api/trabalhista/pro-labore/socio/${linha.socio_id}`, {
        valor: valor.toFixed(2), inicio: f.inicio, categoria: f.categoria, dependentes: f.dependentes,
        matricula: f.matricula || null, cbo: f.cbo || null, cargo: f.cargo || null,
        pagamento_pro_labore: f.pagamento_pro_labore, pagamento_lucros: f.pagamento_lucros,
      });
      onSalvo();
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  return (
    <Modal aberto titulo={`Pró-labore · ${linha.socio}`} onFechar={onFechar} largura="max-w-2xl">
      <p className="-mt-2 mb-4 text-sm text-slate-500">{linha.razao_social} · CPF {fmtCpf(linha.cpf) || "não informado"}</p>
      <div className="grid grid-cols-12 gap-3">
        <div className="col-span-4"><Campo rotulo="Valor do pró-labore *">
          <input className="input text-right tabular-nums" inputMode="decimal" placeholder="0,00" value={f.valor}
            onChange={(e) => set({ valor: e.target.value.replace(/[^\d.,]/g, "") })} /></Campo></div>
        <div className="col-span-4"><Campo rotulo="Início do pró-labore *" dica={travado ? "S-2300 já enviado: a data não muda aqui" : "Data de início no S-2300"}>
          <input type="date" className="input" value={f.inicio} disabled={travado} onChange={(e) => set({ inicio: e.target.value })} /></Campo></div>
        <div className="col-span-4"><Campo rotulo="Dependentes IR">
          <input type="number" min={0} max={99} className="input" value={f.dependentes} onChange={(e) => set({ dependentes: Math.max(0, Math.min(99, Number(e.target.value) || 0)) })} /></Campo></div>
        <div className="col-span-12"><Campo rotulo="Categoria e-Social">
          <select className="input" value={f.categoria} onChange={(e) => set({ categoria: e.target.value })}>
            {Object.entries(categorias).map(([c, d]) => <option key={c} value={c}>{c} - {d}</option>)}
          </select></Campo></div>
        <div className="col-span-4"><Campo rotulo="Matrícula"><input className="input" maxLength={30} placeholder="Opcional" value={f.matricula} onChange={(e) => set({ matricula: e.target.value })} /></Campo></div>
        <div className="col-span-3"><Campo rotulo="CBO"><input className="input" inputMode="numeric" maxLength={6} placeholder="121010" value={f.cbo} onChange={(e) => set({ cbo: e.target.value.replace(/\D/g, "") })} /></Campo></div>
        <div className="col-span-5"><Campo rotulo="Cargo"><input className="input" maxLength={100} placeholder="Sócio administrador" value={f.cargo} onChange={(e) => set({ cargo: e.target.value })} /></Campo></div>
        {([["pagamento_pro_labore", "Data Pagamento Pró-labore"], ["pagamento_lucros", "Data Pagamento Lucros"]] as const).map(([campo, rotulo]) => (
          <fieldset key={campo} className="col-span-6 rounded-xl border border-slate-200 px-3 pb-2.5 pt-1.5">
            <legend className="label px-1">{rotulo}</legend>
            {(Object.keys(regras) as Regra[]).map((r) => (
              <label key={r} className="flex cursor-pointer items-start gap-2 py-1 text-sm">
                <input type="radio" className="mt-1" name={campo} checked={f[campo] === r} onChange={() => set({ [campo]: r } as Partial<Form>)} />
                <span>{regras[r]}{r === "ultimo_dia" && <span className="text-xs text-slate-400"> (padrão)</span>}</span>
              </label>
            ))}
          </fieldset>
        ))}
        <p className="col-span-12 -mt-1 text-xs text-slate-400">5º dia útil: conta o sábado e não conta domingo nem feriado nacional. A data entra no S-1210 (pagamento) e no holerite.</p>
      </div>
      {erro && <div className="mt-3 flex gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{erro}</div>}
      <div className="mt-5 flex justify-end gap-2">
        <Botao variante="secundario" onClick={onFechar}>Cancelar</Botao>
        <Botao carregando={salvando} onClick={salvar}>Salvar</Botao>
      </div>
    </Modal>
  );
}
