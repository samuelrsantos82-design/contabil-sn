import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Bot, CalendarClock, CheckCircle2, CircleDashed, CircleX, Clock, FlaskConical, Hand, ListChecks, Loader2, Lock, Pencil,
  Play, Plus, RotateCcw, ScrollText, ShieldCheck, Trash2, TriangleAlert, Unlock,
} from "lucide-react";
import { api, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { SeletorEmpresas } from "../components/FiltroEmpresas";

/** v0.20.0: Tributário > Apuração automática. Rotinas agendadas que seguem a esteira da Apuração
 * e param a empresa quando o Painel de auditoria não passa. */

type Modo = "conferir" | "aprovar" | "automatico";
type Opcoes = {
  modos: { id: Modo; titulo: string; descricao: string }[]; modo_padrao: Modo;
  etapas: { id: string; titulo: string }[];
  itens: { id: string; titulo: string; padrao: "parar" | "seguir" }[];
  nao_liberaveis: Record<string, string>; titulos: Record<string, string>;
};
type Resumo = { id: number; competencia: string; situacao: string; iniciada_em: string; terminada_em: string | null; rodada_em: string | null; total: number; contagem: Record<string, number> };
type Rotina = {
  id: number; nome: string; ativo: boolean; modo: Modo; todas_empresas: boolean; empresas: number[]; competencia_fixa: string | null;
  dia: number; hora: string; dia_limite: number; executar_ao_abrir: boolean; buscar_notas: boolean; regras: Record<string, "parar" | "seguir">;
  proxima_execucao: string | null; proxima_competencia: string | null; ultima_execucao: Resumo | null;
};
type Registro = { em: string; etapa: string | null; status: "ok" | "erro" | "atencao" | "info"; texto: string };
export type LinhaExecucao = {
  empresa_id: number; codigo: string | null; razao_social: string; cnpj: string; etapa: string | null; situacao: string; motivo: string | null;
  itens_parada: string[]; tentativas: number; proxima_tentativa: string | null; aprovada_por: string | null; liberados: { item: string; por: string; em: string }[];
  log: Registro[];
};
type Execucao = Resumo & { agendamento_id: number; agendamento: string; modo: Modo; em_andamento: boolean; empresas: LinhaExecucao[] };
type ExecucaoLista = Resumo & { agendamento_id: number; agendamento: string; modo: Modo };
type Simulacao = { competencia: string; passam: number; param: number; empresas: { empresa_id: number; codigo: string | null; razao_social: string; passa: boolean; motivos: string[] }[] };

const SITUACOES: Record<string, [string, "slate" | "verde" | "amarelo" | "vermelho" | "azul"]> = {
  pendente: ["Na fila", "slate"], executando: ["Executando", "azul"], pronta: ["Pronta para transmitir", "verde"],
  aguardando_aprovacao: ["Aguarda sua aprovação", "amarelo"], concluida: ["Concluída", "verde"], sem_das: ["Sem DAS a pagar", "verde"],
  parada: ["Parada", "vermelho"], erro_tecnico: ["Erro técnico", "azul"], manual: ["Manual", "slate"],
};
export const situacaoRotina = (s: string) => SITUACOES[s] ?? [s, "slate"];
// Horário de Brasília, como o agendador (o sistema roda no Brasil, mas não depende do fuso do computador)
const hora = (d: string | null) => (d ? new Date(d).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" }) : "—");

type Form = Omit<Rotina, "id" | "proxima_execucao" | "proxima_competencia" | "ultima_execucao"> & { id?: number };

export default function ApuracaoAutomatica() {
  const { usuario } = useApp();
  const avisar = useAviso();
  const [params, setParams] = useSearchParams();
  const [opcoes, setOpcoes] = useState<Opcoes | null>(null);
  const [rotinas, setRotinas] = useState<Rotina[] | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [ocupado, setOcupado] = useState("");
  const [simulacao, setSimulacao] = useState<Simulacao | null>(null);
  const [remover, setRemover] = useState<Rotina | null>(null);
  const xid = Number(params.get("execucao")) || null;
  // v0.20.2: mostra se o agendador está rodando e quando conferiu as rotinas por último
  const [agendador, setAgendador] = useState<{ ligado: boolean; ultima_verificacao: string | null; ultimo_erro: string | null } | null>(null);
  useEffect(() => {
    const ver = () => api.get<typeof agendador>("/api/apuracao-automatica/agendador").then(setAgendador).catch(() => {});
    ver();
    const t = setInterval(() => { ver(); carregar(); }, 30000);
    return () => clearInterval(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const carregar = useCallback(() => api.get<Rotina[]>("/api/apuracao-automatica/agendamentos").then(setRotinas)
    .catch((e) => avisar("erro", e.message)), [avisar]);
  useEffect(() => {
    api.get<Opcoes>("/api/apuracao-automatica/opcoes").then(setOpcoes).catch(() => {});
    carregar();
  }, [carregar]);

  const novo = (): Form => ({
    nome: "", ativo: false, modo: opcoes?.modo_padrao ?? "conferir", todas_empresas: true, empresas: [], competencia_fixa: null,
    dia: 5, hora: "07:00", dia_limite: 18, executar_ao_abrir: true, buscar_notas: true,
    regras: Object.fromEntries((opcoes?.itens ?? []).map((i) => [i.id, i.padrao])),
  });
  const editar = (r: Rotina) => setForm({ ...r });

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSalvando(true);
    try {
      const { id, ...corpo } = form;
      if (id) await api.put(`/api/apuracao-automatica/agendamentos/${id}`, corpo);
      else await api.post("/api/apuracao-automatica/agendamentos", corpo);
      avisar("ok", form.ativo ? "Rotina salva e ativa" : "Rotina salva (pausada)");
      setForm(null);
      carregar();
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const executar = async (r: Rotina) => {
    setOcupado(`exec${r.id}`);
    try {
      const ex = await api.post<Resumo>(`/api/apuracao-automatica/agendamentos/${r.id}/executar`, {});
      avisar("ok", `Execução de ${fmtComp(ex.competencia)} iniciada`);
      setParams({ execucao: String(ex.id) });
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };
  const simular = async (r: Rotina) => {
    setOcupado(`sim${r.id}`);
    try {
      setSimulacao(await api.post<Simulacao>(`/api/apuracao-automatica/agendamentos/${r.id}/simular`, {}));
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setOcupado("");
    }
  };
  const excluir = async () => {
    if (!remover) return;
    try {
      await api.del(`/api/apuracao-automatica/agendamentos/${remover.id}`);
      avisar("ok", "Rotina excluída");
      setRemover(null);
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const modoTitulo = (m: Modo) => opcoes?.modos.find((x) => x.id === m)?.titulo ?? m;
  const aguardando = (rotinas ?? []).reduce((s, r) => s + (r.ultima_execucao?.contagem.parada ?? 0), 0);
  const proxima = (rotinas ?? []).filter((r) => r.proxima_execucao).sort((a, b) => a.proxima_execucao!.localeCompare(b.proxima_execucao!))[0];
  const admin = !!usuario?.admin;

  if (xid) return <TelaExecucao xid={xid} opcoes={opcoes} voltar={() => { setParams({}); carregar(); }} />;

  return (
    <div>
      <Cabecalho sobretitulo="Tributário" titulo="Apuração automática"
        subtitulo="Rotinas agendadas que seguem a esteira da Apuração e param a empresa quando algo não passa no Painel de auditoria."
        acoes={admin && <Botao icone={<Plus className="h-4 w-4" />} onClick={() => setForm(novo())} disabled={!opcoes}>Nova rotina</Botao>} />

      <div className="mb-6 grid gap-4 md:grid-cols-3">
        <Resumo_ icone={<CalendarClock />} rotulo="Próxima execução"
          valor={proxima ? (new Date(proxima.proxima_execucao!).getTime() <= Date.now() + 60000 ? "Agora (em até 1 minuto)" : hora(proxima.proxima_execucao)) : "Nenhuma rotina ativa"}
          rodape={proxima ? `${proxima.nome} · competência ${fmtComp(proxima.proxima_competencia!)}` : "Ative uma rotina para agendar"} />
        <Resumo_ icone={<TriangleAlert />} rotulo="Paradas esperando você" valor={`${aguardando} empresa(s)`}
          rodape="Na última execução de cada rotina" alerta={aguardando > 0} />
        <Resumo_ icone={<ShieldCheck />} rotulo="Agendador"
          valor={!agendador ? "…" : !agendador.ligado ? "Desligado" : agendador.ultimo_erro ? "Com erro" : "Ligado"}
          alerta={!!agendador && (!agendador.ligado || !!agendador.ultimo_erro)}
          rodape={agendador?.ultimo_erro ? agendador.ultimo_erro
            : agendador?.ultima_verificacao ? `Conferiu as rotinas às ${hora(agendador.ultima_verificacao)} (a cada minuto)` : "Confere as rotinas a cada minuto com o sistema aberto"} />
      </div>

      <Cartao titulo="Rotinas" icone={<Clock />} subtitulo="O sistema precisa estar aberto no computador no horário da rotina" semPadding>
        {!rotinas ? <div className="p-10 text-center text-slate-400"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></div>
          : !rotinas.length ? <Vazio icone={<Bot className="h-6 w-6" />} titulo="Nenhuma rotina" texto="Crie uma rotina para a apuração rodar sozinha." />
          : (
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr><th>Rotina</th><th>Modo</th><th>Empresas</th><th>Quando</th><th>Última execução</th><th>Situação</th><th /></tr></thead>
                <tbody>
                  {rotinas.map((r) => {
                    const u = r.ultima_execucao;
                    return (
                      <tr key={r.id}>
                        <td><p className="font-medium text-slate-800">{r.nome}</p>
                          <p className="text-xs text-slate-500">{r.competencia_fixa ? `Competência fixa ${fmtComp(r.competencia_fixa)}` : "Mês anterior à execução"}</p></td>
                        <td><Selo cor={r.modo === "conferir" ? "slate" : r.modo === "aprovar" ? "amarelo" : "azul"}>{modoTitulo(r.modo)}</Selo></td>
                        <td>{r.todas_empresas ? "Todas" : `${r.empresas.length} empresa(s)`}</td>
                        <td className="whitespace-nowrap">Dia {r.dia}, {r.hora}<p className="text-xs text-slate-500">repete até o dia {r.dia_limite}</p></td>
                        <td>{u ? (
                          <button className="text-left hover:underline" onClick={() => setParams({ execucao: String(u.id) })}>
                            <span className="font-medium">{fmtComp(u.competencia)}</span>
                            <span className="block text-xs text-slate-500">
                              {u.total} empresa(s){u.contagem.parada ? <b className="text-rose-600"> · {u.contagem.parada} parada(s)</b> : ""}
                              {u.contagem.aguardando_aprovacao ? <b className="text-amber-600"> · {u.contagem.aguardando_aprovacao} p/ aprovar</b> : ""}
                            </span>
                          </button>) : <span className="text-slate-400">Ainda não executou</span>}</td>
                        <td>{r.ativo ? <Selo cor="verde">Ativa</Selo> : <Selo>Pausada</Selo>}</td>
                        <td>
                          <div className="flex justify-end gap-1.5">
                            <Botao variante="secundario" className="!px-2.5 !py-1.5 text-xs" icone={<FlaskConical className="h-3.5 w-3.5" />}
                              carregando={ocupado === `sim${r.id}`} onClick={() => simular(r)} title="Roda a Auditoria 1 sem gravar nada">Testar</Botao>
                            <Botao variante="secundario" className="whitespace-nowrap !px-2.5 !py-1.5 text-xs" icone={<Play className="h-3.5 w-3.5" />}
                              carregando={ocupado === `exec${r.id}`} onClick={() => executar(r)} title="Executa agora (reexecuta também as paradas)">Executar agora</Botao>
                            {admin && <Botao variante="fantasma" className="!px-2 !py-1.5" onClick={() => editar(r)} title="Editar"><Pencil className="h-4 w-4" /></Botao>}
                            {admin && <Botao variante="fantasma" className="!px-2 !py-1.5" onClick={() => setRemover(r)} title="Excluir"><Trash2 className="h-4 w-4" /></Botao>}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>)}
      </Cartao>

      <ComoFunciona />

      {form && opcoes && <EditorRotina form={form} setForm={setForm} opcoes={opcoes} salvar={salvar} salvando={salvando} />}

      <Modal aberto={!!simulacao} titulo={`Teste da Auditoria 1 · ${simulacao ? fmtComp(simulacao.competencia) : ""}`} onFechar={() => setSimulacao(null)} largura="max-w-3xl">
        {simulacao && (
          <div className="space-y-3">
            <p className="text-sm text-slate-600">Nada foi gravado, fechado ou transmitido. <b className="text-emerald-700">{simulacao.passam} passam</b> e <b className="text-rose-700">{simulacao.param} parariam</b> na Auditoria 1 com as regras desta rotina.</p>
            <div className="max-h-[55vh] divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
              {simulacao.empresas.map((e) => (
                <div key={e.empresa_id} className="flex gap-3 px-4 py-2.5 text-sm">
                  {e.passa ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <CircleX className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />}
                  <div><p className="font-medium">{e.codigo ? `${e.codigo} · ` : ""}{e.razao_social}</p>
                    {e.motivos.map((m, i) => <p key={i} className="text-xs text-slate-500">{m}</p>)}</div>
                </div>
              ))}
              {!simulacao.empresas.length && <p className="p-4 text-sm text-slate-500">Nenhuma empresa nesta rotina.</p>}
            </div>
          </div>)}
      </Modal>

      <Modal aberto={!!remover} titulo="Excluir rotina" onFechar={() => setRemover(null)}>
        <p className="text-sm text-slate-600">Excluir a rotina <b>{remover?.nome}</b> e o histórico das execuções dela? As apurações das empresas não mudam.</p>
        <div className="mt-5 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setRemover(null)}>Cancelar</Botao>
          <Botao variante="perigo" onClick={excluir}>Excluir</Botao>
        </div>
      </Modal>
    </div>
  );
}

function Resumo_({ icone, rotulo, valor, rodape, alerta }: { icone: React.ReactNode; rotulo: string; valor: string; rodape: string; alerta?: boolean }) {
  return (
    <div className={`rounded-2xl border p-5 ${alerta ? "border-orange-200 bg-orange-50" : "border-slate-200/70 bg-white"}`}>
      <div className="flex items-center gap-2 text-sm text-slate-500"><span className={`[&>svg]:h-4 [&>svg]:w-4 ${alerta ? "text-orange-600" : "text-marca-600"}`}>{icone}</span>{rotulo}</div>
      <p className={`mt-1 text-xl font-semibold ${alerta ? "text-orange-700" : "text-slate-800"}`}>{valor}</p>
      <p className="mt-1 text-xs text-slate-500">{rodape}</p>
    </div>
  );
}

function ComoFunciona() {
  const passos = ["Buscar notas", "Calcular e salvar", "Auditoria 1", "Fechar", "Conferir PGDAS / Importar Folha", "Auditoria 2", "Transmitir", "Gerar DAS"];
  return (
    <Cartao titulo="Como a rotina decide" icone={<ListChecks />} className="mt-6">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        {passos.map((p, i) => (
          <span key={p} className="flex items-center gap-1.5">
            <span className={`rounded-lg px-2.5 py-1.5 font-medium ${p.startsWith("Auditoria") ? "bg-marca-900 text-white" : "bg-marca-50 text-marca-800"}`}>{p}</span>
            {i < passos.length - 1 && <span className="text-marca-300">›</span>}
          </span>))}
      </div>
      <ul className="mt-4 grid gap-2 text-sm text-slate-600 md:grid-cols-2">
        <li>• <b>Vermelho</b> no Painel de auditoria sempre para a empresa. <b>Amarelo</b> segue a regra da rotina (Parar ou Seguir).</li>
        <li>• A Auditoria 2 também exige o <b>PGDAS x Sistema</b> verde antes de transmitir.</li>
        <li>• A rotina nunca dá ciência de quebra de sequência, nunca transmite retificadora e não gera DAS duplicado.</li>
        <li>• Erro técnico (SERPRO ou Portal fora do ar) tenta de novo em 30 minutos, até 3 vezes. Erro de regra espera você.</li>
      </ul>
    </Cartao>
  );
}

function EditorRotina({ form, setForm, opcoes, salvar, salvando }: {
  form: Form; setForm: (f: Form | null) => void; opcoes: Opcoes; salvar: (e: FormEvent) => void; salvando: boolean;
}) {
  const { todasEmpresas } = useApp();
  const mudar = <K extends keyof Form>(k: K, v: Form[K]) => setForm({ ...form, [k]: v });
  const passos: Record<Modo, string> = { conferir: "Passo 1 · recomendado para começar", aprovar: "Passo 2", automatico: "Passo 3" };
  return (
    <Modal aberto titulo={form.id ? "Editar rotina" : "Nova rotina"} onFechar={() => setForm(null)} largura="max-w-4xl">
      <form onSubmit={salvar} className="space-y-6">
        <div className="grid gap-4 md:grid-cols-[1fr_auto]">
          <Campo rotulo="Nome da rotina"><input className="input" required value={form.nome} onChange={(e) => mudar("nome", e.target.value)} placeholder="Rotina mensal" /></Campo>
          <label className="flex items-end gap-2 pb-2 text-sm font-medium text-slate-700">
            <input type="checkbox" className="h-4 w-4 accent-marca-600" checked={form.ativo} onChange={(e) => mudar("ativo", e.target.checked)} />
            Rotina ativa
          </label>
        </div>

        <section>
          <h4 className="mb-1 font-semibold text-slate-800">Até onde a rotina vai</h4>
          <p className="mb-3 text-xs text-slate-500">Comece no Só conferir e mude quando sentir segurança. Transmitir é definitivo: para corrigir, só com retificadora.</p>
          <div className="grid gap-3 md:grid-cols-3">
            {opcoes.modos.map((m) => (
              <label key={m.id} className={`cursor-pointer rounded-xl border p-4 text-sm transition ${form.modo === m.id ? "border-marca-400 bg-marca-50 ring-2 ring-marca-100" : "border-slate-200 hover:border-slate-300"}`}>
                <input type="radio" name="modo" className="sr-only" checked={form.modo === m.id} onChange={() => mudar("modo", m.id)} />
                <span className="text-[11px] font-semibold uppercase tracking-wider text-marca-600">{passos[m.id]}</span>
                <span className="mt-1 block font-semibold text-slate-800">{m.titulo}</span>
                <span className="mt-1 block text-xs text-slate-500">{m.descricao}</span>
              </label>))}
          </div>
        </section>

        <section className="grid gap-6 md:grid-cols-2">
          <div className="space-y-3">
            <h4 className="font-semibold text-slate-800">Empresas e competência</h4>
            <div className="flex gap-4 text-sm">
              <label className="flex items-center gap-2"><input type="radio" className="accent-marca-600" checked={form.todas_empresas} onChange={() => mudar("todas_empresas", true)} />Todas as ativas</label>
              <label className="flex items-center gap-2"><input type="radio" className="accent-marca-600" checked={!form.todas_empresas} onChange={() => mudar("todas_empresas", false)} />Escolher</label>
            </div>
            {!form.todas_empresas && (
              <SeletorEmpresas valor={form.empresas.length ? form.empresas : null} empresas={todasEmpresas}
                onMudar={(ids) => mudar("empresas", ids ?? todasEmpresas.filter((e) => e.ativa).map((e) => e.id))} subtitulo="Empresas da rotina" />)}
            <p className="text-xs text-slate-500">Só entram as empresas que já eram clientes na competência (Competência início).</p>
            <div className="flex gap-4 text-sm">
              <label className="flex items-center gap-2"><input type="radio" className="accent-marca-600" checked={!form.competencia_fixa} onChange={() => mudar("competencia_fixa", null)} />Mês anterior à execução</label>
              <label className="flex items-center gap-2"><input type="radio" className="accent-marca-600" checked={!!form.competencia_fixa}
                onChange={() => mudar("competencia_fixa", new Date().toISOString().slice(0, 7))} />Competência fixa</label>
            </div>
            {form.competencia_fixa && <input type="month" className="input" value={form.competencia_fixa} onChange={(e) => mudar("competencia_fixa", e.target.value || null)} />}
          </div>
          <div className="space-y-3">
            <h4 className="font-semibold text-slate-800">Quando executar</h4>
            <div className="grid grid-cols-3 gap-3">
              <Campo rotulo="Dia do mês"><input type="number" min={1} max={28} className="input" value={form.dia} onChange={(e) => mudar("dia", Number(e.target.value))} /></Campo>
              <Campo rotulo="Horário"><input type="time" className="input" value={form.hora} onChange={(e) => mudar("hora", e.target.value)} /></Campo>
              <Campo rotulo="Repete até o dia"><input type="number" min={1} max={28} className="input" value={form.dia_limite} onChange={(e) => mudar("dia_limite", Number(e.target.value))} /></Campo>
            </div>
            <label className="flex items-start gap-2 text-sm text-slate-700"><input type="checkbox" className="mt-0.5 h-4 w-4 accent-marca-600" checked={form.executar_ao_abrir} onChange={(e) => mudar("executar_ao_abrir", e.target.checked)} />
              Se o computador estiver desligado no horário, executar quando o sistema abrir (até o dia limite)</label>
            <label className="flex items-start gap-2 text-sm text-slate-700"><input type="checkbox" className="mt-0.5 h-4 w-4 accent-marca-600" checked={form.buscar_notas} onChange={(e) => mudar("buscar_notas", e.target.checked)} />
              Buscar as notas no Portal Nacional antes de calcular</label>
            <p className="text-xs text-slate-500">Todo dia, no mesmo horário e até o dia limite, a rotina passa de novo pelas empresas novas e pelas que tiveram erro técnico. As paradas esperam você.</p>
          </div>
        </section>

        <section>
          <h4 className="mb-1 font-semibold text-slate-800">Regras do Painel de auditoria</h4>
          <p className="mb-3 text-xs text-slate-500">Item vermelho sempre para a empresa. Escolha o que a rotina faz quando cada item fica amarelo.</p>
          <div className="overflow-hidden rounded-xl border border-slate-200">
            <table className="tabela">
              <thead><tr><th>Item amarelo</th><th className="w-48">A rotina</th></tr></thead>
              <tbody>
                {opcoes.itens.map((i) => (
                  <tr key={i.id}>
                    <td>{i.titulo}{i.padrao !== form.regras[i.id] && <span className="ml-2 text-xs text-slate-400">(sugerido: {i.padrao === "parar" ? "Parar" : "Seguir"})</span>}</td>
                    <td>
                      <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-xs font-medium">
                        {(["parar", "seguir"] as const).map((v) => (
                          <button type="button" key={v} onClick={() => mudar("regras", { ...form.regras, [i.id]: v })}
                            className={`rounded-md px-3 py-1 ${form.regras[i.id] === v ? (v === "parar" ? "bg-rose-600 text-white" : "bg-white text-slate-800 shadow-xs") : "text-slate-500"}`}>
                            {v === "parar" ? "Parar" : "Seguir"}</button>))}
                      </div>
                    </td>
                  </tr>))}
                <tr><td>PGDAS x Sistema sem valor ou diferente (antes de transmitir)</td><td><span className="inline-flex items-center gap-1 text-xs font-semibold text-rose-700"><Lock className="h-3.5 w-3.5" />Para sempre</span></td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <div className="flex justify-end gap-2">
          <Botao type="button" variante="secundario" onClick={() => setForm(null)}>Cancelar</Botao>
          <Botao type="submit" carregando={salvando}>Salvar rotina</Botao>
        </div>
      </form>
    </Modal>
  );
}

// ---------- Execução ----------
const COLUNAS = ["notas", "calcular", "auditoria1", "fechar", "conferir", "auditoria2", "transmitir", "das"];
const TITULO_COL: Record<string, string> = { notas: "Notas", calcular: "Calcular", auditoria1: "Auditoria 1", fechar: "Fechar", conferir: "Conferir PGDAS", auditoria2: "Auditoria 2", transmitir: "Transmitir", das: "DAS" };

function Bolinha({ linha, col }: { linha: LinhaExecucao; col: string }) {
  const idx = linha.etapa ? COLUNAS.indexOf(linha.etapa) : -1;
  const i = COLUNAS.indexOf(col);
  const finalOk = ["pronta", "aguardando_aprovacao", "concluida", "sem_das"].includes(linha.situacao);
  let st: "ok" | "erro" | "atencao" | "run" | "nada" = "nada";
  if (i < idx) st = "ok";
  else if (i === idx) st = linha.situacao === "parada" ? "erro" : linha.situacao === "erro_tecnico" ? "atencao"
    : linha.situacao === "executando" ? "run" : finalOk ? "ok" : "nada";
  const ic = { ok: <CheckCircle2 className="h-[18px] w-[18px] text-emerald-600" />, erro: <CircleX className="h-[18px] w-[18px] text-rose-600" />,
    atencao: <TriangleAlert className="h-[18px] w-[18px] text-amber-500" />, run: <Loader2 className="h-[18px] w-[18px] animate-spin text-sky-600" />,
    nada: <CircleDashed className="h-[18px] w-[18px] text-slate-300" /> }[st];
  return <span className="inline-flex" title={`${TITULO_COL[col]}: ${{ ok: "passou", erro: "parou aqui", atencao: "erro técnico", run: "executando", nada: "não chegou" }[st]}`}>{ic}</span>;
}

function TelaExecucao({ xid, opcoes, voltar }: { xid: number; opcoes: Opcoes | null; voltar: () => void }) {
  const avisar = useAviso();
  const { setEmpresaId } = useApp();
  const [ex, setEx] = useState<Execucao | null>(null);
  const [lista, setLista] = useState<ExecucaoLista[]>([]);
  const [filtro, setFiltro] = useState("todas");
  const [registro, setRegistro] = useState<LinhaExecucao | null>(null);
  const [ocupado, setOcupado] = useState("");
  const [, setParams] = useSearchParams();

  const carregar = useCallback(() => api.get<Execucao>(`/api/apuracao-automatica/execucoes/${xid}`).then(setEx)
    .catch((e) => avisar("erro", e.message)), [xid, avisar]);
  useEffect(() => { carregar(); }, [carregar]);
  useEffect(() => {
    if (ex) api.get<ExecucaoLista[]>(`/api/apuracao-automatica/execucoes?agendamento_id=${ex.agendamento_id}`).then(setLista).catch(() => {});
  }, [ex?.agendamento_id]); // eslint-disable-line react-hooks/exhaustive-deps
  // Enquanto o robô trabalha, atualiza a cada 3 segundos
  const rodando = !!ex && (ex.em_andamento || ex.empresas.some((x) => x.situacao === "executando"));
  useEffect(() => {
    if (!rodando) return;
    const t = setInterval(carregar, 3000);
    return () => clearInterval(t);
  }, [rodando, carregar]);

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
  const base = `/api/apuracao-automatica/execucoes/${xid}`;
  const cont = useMemo(() => {
    const c: Record<string, number> = {};
    ex?.empresas.forEach((x) => { c[x.situacao] = (c[x.situacao] ?? 0) + 1; });
    return c;
  }, [ex]);
  if (!ex) return <div className="p-10 text-center text-slate-400"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></div>;
  const linhas = ex.empresas.filter((x) => filtro === "todas" || x.situacao === filtro || (filtro === "ok" && ["pronta", "concluida", "sem_das"].includes(x.situacao)));
  const prontas = (cont.pronta ?? 0) + (cont.concluida ?? 0) + (cont.sem_das ?? 0);
  const barra = (n: number, cor: string) => n ? <div className={cor} style={{ width: `${(n / Math.max(1, ex.total)) * 100}%` }} /> : null;
  const filtros: [string, string, number][] = [["todas", "Todas", ex.total], ["parada", "Paradas", cont.parada ?? 0],
    ["aguardando_aprovacao", "Aguardam aprovação", cont.aguardando_aprovacao ?? 0], ["erro_tecnico", "Erro técnico", cont.erro_tecnico ?? 0], ["ok", "Prontas/concluídas", prontas]];

  return (
    <div>
      <Cabecalho sobretitulo="Tributário · Apuração automática" titulo={`${ex.agendamento} · ${fmtComp(ex.competencia)}`}
        subtitulo="Cada coluna é uma etapa da esteira. A empresa só passa para a próxima coluna se a anterior ficou verde."
        acoes={<>
          <Botao variante="secundario" onClick={voltar}>‹ Rotinas</Botao>
          {lista.length > 1 && (
            <select className="input !w-auto" value={xid} onChange={(e) => setParams({ execucao: e.target.value })}>
              {lista.map((l) => <option key={l.id} value={l.id}>{fmtComp(l.competencia)}</option>)}
            </select>)}
          {ex.modo === "aprovar" && !!cont.aguardando_aprovacao && (
            <Botao icone={<ShieldCheck className="h-4 w-4" />} carregando={ocupado === "aprovar"}
              onClick={() => acao("aprovar", () => api.post(`${base}/aprovar`, { empresas: null }), "Transmissão aprovada: a rotina vai transmitir e gerar o DAS")}>
              Aprovar transmissão de {cont.aguardando_aprovacao}</Botao>)}
        </>} />

      <Cartao className="mb-5">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <Bot className="h-5 w-5 text-marca-600" />
          <span className="font-medium">Iniciada em {hora(ex.iniciada_em)}</span>
          {rodando ? <Selo cor="azul"><Loader2 className="mr-1 h-3 w-3 animate-spin" />Executando</Selo>
            : ex.situacao === "concluida" ? <Selo cor="verde">Terminada {hora(ex.terminada_em)}</Selo> : <Selo cor="amarelo">Com novas tentativas pendentes</Selo>}
          <span className="ml-auto text-slate-500">{ex.total} empresa(s)</span>
        </div>
        <div className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-slate-100">
          {barra(prontas, "bg-emerald-500")}{barra(cont.aguardando_aprovacao ?? 0, "bg-amber-400")}{barra(cont.parada ?? 0, "bg-rose-500")}
          {barra((cont.erro_tecnico ?? 0) + (cont.executando ?? 0), "bg-sky-500")}
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {filtros.map(([id, rot, n]) => (
            <button key={id} onClick={() => setFiltro(id)} className={`rounded-full px-3 py-1 text-xs font-medium ring-1 ${filtro === id ? "bg-marca-600 text-white ring-marca-600" : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50"}`}>{rot} {n}</button>))}
        </div>
      </Cartao>

      <Cartao semPadding>
        <div className="overflow-x-auto">
          <table className="tabela">
            <thead><tr><th>Empresa</th>{COLUNAS.map((c) => <th key={c} className="!text-center">{TITULO_COL[c]}</th>)}<th>Resultado</th><th /></tr></thead>
            <tbody>
              {linhas.map((l) => {
                const [rot, cor] = situacaoRotina(l.situacao);
                return (
                  <tr key={l.empresa_id}>
                    <td className="min-w-48"><Link to={`/apuracao?comp=${ex.competencia}`} onClick={() => setEmpresaId(l.empresa_id)} className="font-medium text-slate-800 hover:underline" title="Abrir na Apuração">{l.codigo ? `${l.codigo} · ` : ""}{l.razao_social}</Link></td>
                    {COLUNAS.map((c) => <td key={c} className="text-center"><Bolinha linha={l} col={c} /></td>)}
                    <td className="min-w-72"><Selo cor={cor}>{rot}</Selo>{l.motivo && <p className="mt-1 text-xs text-slate-600">{l.motivo}</p>}</td>
                    <td><AcoesLinha linha={l} base={base} opcoes={opcoes} ocupado={ocupado} acao={acao} verRegistro={() => setRegistro(l)} /></td>
                  </tr>);
              })}
              {!linhas.length && <tr><td colSpan={COLUNAS.length + 3} className="py-8 text-center text-slate-400">Nenhuma empresa neste filtro</td></tr>}
            </tbody>
          </table>
        </div>
      </Cartao>

      <Modal aberto={!!registro} titulo={`Registro do robô · ${registro?.razao_social ?? ""}`} onFechar={() => setRegistro(null)} largura="max-w-2xl">
        <ol className="space-y-2">
          {registro?.log.map((r, i) => (
            <li key={i} className="flex gap-3 text-sm">
              <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${{ ok: "bg-emerald-500", erro: "bg-rose-500", atencao: "bg-amber-400", info: "bg-marca-500" }[r.status]}`} />
              <span className="w-28 shrink-0 text-xs text-slate-500">{hora(r.em)}</span>
              <span>{r.texto}</span>
            </li>))}
        </ol>
      </Modal>
    </div>
  );
}

/** Ações de uma empresa na rotina (tela da execução e aviso da Apuração). */
export function AcoesLinha({ linha, base, opcoes, ocupado, acao, verRegistro }: {
  linha: LinhaExecucao; base: string; opcoes: Opcoes | null; ocupado: string;
  acao: (nome: string, fn: () => Promise<unknown>, ok: string) => void; verRegistro?: () => void;
}) {
  const url = `${base}/empresas/${linha.empresa_id}`;
  const liberaveis = linha.situacao === "parada" ? linha.itens_parada.filter((i) => !opcoes?.nao_liberaveis[i]) : [];
  const k = (n: string) => `${n}${linha.empresa_id}`;
  return (
    <div className="flex flex-wrap justify-end gap-1.5">
      {liberaveis.map((i) => (
        <Botao key={i} variante="secundario" className="!px-2.5 !py-1.5 text-xs" icone={<Unlock className="h-3.5 w-3.5" />} carregando={ocupado === k(`lib${i}`)}
          title="Você conferiu este item: a rotina segue nesta competência (fica registrado quem liberou)"
          onClick={() => acao(k(`lib${i}`), () => api.post(`${url}/liberar`, { item: i }), `${opcoes?.titulos[i] ?? i} liberado: a rotina continuou`)}>
          Liberar {opcoes?.titulos[i] ?? i}</Botao>))}
      {["parada", "erro_tecnico", "manual"].includes(linha.situacao) && (
        <Botao variante="secundario" className="!px-2.5 !py-1.5 text-xs" icone={<RotateCcw className="h-3.5 w-3.5" />} carregando={ocupado === k("re")}
          title="Depois de corrigir: roda de novo a partir de onde parou"
          onClick={() => acao(k("re"), () => api.post(`${url}/reexecutar`), "Empresa reexecutada")}>Reexecutar</Botao>)}
      {["parada", "erro_tecnico", "aguardando_aprovacao", "pronta"].includes(linha.situacao) && (
        <Botao variante="fantasma" className="!px-2 !py-1.5 text-xs" icone={<Hand className="h-3.5 w-3.5" />} carregando={ocupado === k("man")}
          title="Tira a empresa da rotina nesta competência: você faz pela Apuração"
          onClick={() => acao(k("man"), () => api.post(`${url}/manual`), "Empresa tirada da rotina neste mês")}>Fazer à mão</Botao>)}
      {verRegistro && <Botao variante="fantasma" className="!px-2 !py-1.5" title="Registro do robô" onClick={verRegistro}><ScrollText className="h-4 w-4" /></Botao>}
    </div>
  );
}

export type { Opcoes as OpcoesRotina };
