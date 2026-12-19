import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle, BadgeCheck, Calculator, CheckCircle2, CircleAlert, CircleCheck, CircleX, FileDown,
  FileJson, FilePen, FileSpreadsheet, FileText, Layers, Loader2, Lock, Printer, RefreshCw, RotateCcw, Save, Search, Send, ShieldCheck, Wallet,
} from "lucide-react";
import { api, ApiError, baixar, brl, fmtCnpj, fmtComp, mesVizinho, pct } from "../api";
import { useApp, useCompetencia } from "../contexto";
import { Botao, Cabecalho, Cartao, ItemMenu, MenuAcoes, Modal, Selo, useAviso, Vazio } from "../components/ui";
import { SERIES } from "../components/graficos";
import { AvisoRotina } from "../components/AvisoRotina";

type Parcela = { anexo: string; iss_retido: boolean; receita: string; faixa: number; aliquota_efetiva: string; tributos: Record<string, string>; valor: string };
type Calculo = { rbt12: string; receita_mes: string; valor_das: string; parcelas: Parcela[]; avisos: string[] };
type Salva = {
  situacao: string; valor_das: string; resposta_serpro?: any; atualizado_em: string; numero_declaracao?: string | null;
  das_gerado_em?: string | null; fechada: boolean; fechada_em?: string | null; ciencia_quebra: boolean;
  exige_retificadora: boolean; pgdas_valor?: string | null; erro_etapa?: string | null; erro_msg?: string | null; erro_em?: string | null;
  sem_das?: boolean; // v0.18.1: transmitida com valor 0,00
};
type Mes = { competencia: string; receita: string; folha: string | null; pro_labore: string | null; cpp: string | null; origem: "informado" | "notas" | "sem dados"; notas: number };
type ItemAuditoria = { id: string; titulo: string; status: "ok" | "atencao" | "erro"; detalhe: string; acao: string | null };
type Previa = {
  calculo: Calculo; quantidade_notas: number; folha12: string; salva: Salva | null; meses: Mes[]; folha_pa: string | null; pro_labore_pa: string | null; cpp_pa: string | null; folha_origem_pa: string | null; folha_atualizada_pa: string | null; exige_folha: boolean;
  rba: string; fator_r: string | null; auditoria: ItemAuditoria[];
  receitas: { servicos: string; iss_retido: string; sem_retencao: string; canceladas: number; canceladas_valor: string; liquida: string };
};

const SITUACAO: Record<string, [string, "slate" | "azul" | "verde"]> = {
  rascunho: ["Prévia salva", "slate"],
  calculada_serpro: ["Calculada no PGDAS-D", "azul"],
  transmitida: ["Transmitida", "verde"],
};
const TRIBUTOS = ["IRPJ", "CSLL", "COFINS", "PIS", "CPP", "ICMS", "IPI", "ISS"];


/** v0.20.3: diagnóstico do Resetar */
type DiagReset = {
  situacao: string; fechada: boolean; origem: "modo_teste" | "confirmada" | "transmissao" | null;
  transmitida_em: string | null; numero_declaracao: string | null;
  receita: { consultada: boolean; erro?: string; modo_teste?: boolean; tem_declaracao?: boolean; numero_declaracao?: string | null };
};
const ORIGEM_RESET: Record<string, string> = {
  transmissao: "A transmissão foi respondida com sucesso pelo PGDAS-D.",
  confirmada: "A transmissão deu erro e a entrega foi confirmada depois pela consulta à Receita.",
  modo_teste: "A transmissão foi feita com o Integra Contador em modo de teste (demonstração), que não entrega a declaração.",
};

export default function Apuracao() {
  const { empresa, todas, setEmpresaId, todasEmpresas } = useApp();
  const avisar = useAviso();
  const navegar = useNavigate();
  const [params, setParams] = useSearchParams();
  const [comp, setComp] = useCompetencia();
  // Link vindo de outra tela (ex.: Alertas) com ?comp=AAAA-MM: troca só nesta tela
  useEffect(() => {
    const c = params.get("comp");
    if (c) { setComp(c); setParams({}, { replace: true }); }
  }, [params, setComp, setParams]);
  const [previa, setPrevia] = useState<Previa | null>(null);
  const [ocupado, setOcupado] = useState("");
  const [confirmar, setConfirmar] = useState<"" | "original" | "retificadora">("");
  // v0.14.0: a última tentativa de gerar o DAS ficou sem resposta da Receita (pode ter gerado)
  const [pendente, setPendente] = useState<{ msg: string; retificadora: boolean } | null>(null);
  const emCurso = useRef(false); // trava contra duplo clique enquanto o SERPRO responde
  const [aba, setAba] = useState("geral");
  // v0.20.3: Resetar (Outras ações): diagnóstico antes de voltar para Calcular e salvar
  const [reset, setReset] = useState<DiagReset | "carregando" | null>(null);

  const carregar = useCallback(async () => {
    if (!empresa || !comp) return;
    try {
      setPrevia(await api.get<Previa>(`/api/empresas/${empresa.id}/apuracoes/${comp}/previa`));
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  }, [empresa, comp, avisar]);

  useEffect(() => { carregar(); }, [carregar]);
  useEffect(() => { setAba("geral"); }, [empresa, comp]);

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
  const salvar = () => acao("salvar", () => api.post(base), "Apuração calculada e salva");
  const fechar = () => acao("fechar", () => api.post(base + "/fechar"), "Apuração fechada: valores congelados");
  const reabrir = () => acao("reabrir", () => api.post(base + "/reabrir"), "Apuração reaberta");
  const reabrirRecalcular = () => acao("salvar", async () => { await api.post(base + "/reabrir"); await api.post(base); }, "Apuração reaberta e recalculada: feche de novo para seguir");
  const ciencia = () => acao("ciencia", () => api.post(base + "/ciencia-quebra"), "Ciência da quebra de sequência registrada");
  const calcularSerpro = () => acao("serpro", () => api.post(base + "/serpro", { transmitir: false }), "Cálculo recebido do PGDAS-D");
  // v0.18.1: etapa 3 obrigatória = Importar dados (pró-labore e CPP do mês) + Calcular no PGDAS-D
  const conferirImportar = () => acao("serpro", async () => {
    await api.post(base + "/importar-folha");
    await api.post(base + "/serpro", { transmitir: false });
  }, "Folha do mês importada e cálculo recebido do PGDAS-D");
  // v0.18.1: a transmissão deu erro, mas a declaração aparece entregue no e-CAC
  const confirmarEntrega = () => acao("confirmar", () => api.post(base + "/confirmar-transmissao"), "Entrega confirmada na Receita: declaração marcada como transmitida");
  const abrirResetar = async () => {
    setReset("carregando");
    try {
      setReset(await api.get<DiagReset>(base + "/resetar"));
    } catch (e) {
      setReset(null);
      avisar("erro", (e as Error).message);
    }
  };
  const resetar = () => acao("resetar", async () => {
    const r = await api.post<{ retificadora: boolean }>(base + "/resetar", { confirmo: true });
    setReset(null);
    if (r.retificadora) avisar("ok", "A Receita tem declaração desta competência: a próxima transmissão sai como retificadora");
  }, "Apuração resetada: recomece por Calcular e salvar");
  const baixarPdf = (b64: string) => {
    const a = document.createElement("a");
    a.href = `data:application/pdf;base64,${b64}`;
    a.download = `DAS_${empresa!.cnpj}_${comp}.pdf`;
    a.click();
  };
  type RespTransmitirDas = {
    transmitiu: boolean; das_erro: string | null; das_pendente: boolean; sem_das?: boolean;
    das: { pdf_base64: string; reaproveitado: boolean; numero_das: string | null } | null;
  };
  /** Transmitir/Gerar DAS: transmite (se ainda não foi) e já traz o DAS. Uma chamada por vez. */
  const transmitirDas = async (retificadora = false, confirmarPendente = false) => {
    if (emCurso.current) return;
    emCurso.current = true;
    setConfirmar("");
    setPendente(null);
    setOcupado("transmitir");
    try {
      const r = await api.post<RespTransmitirDas>(base + "/transmitir-das",
        { confirmo: true, retificadora, confirmar_pendente: confirmarPendente });
      const decl = r.transmitiu ? (retificadora ? "Retificadora transmitida" : "Declaração transmitida") : "";
      if (r.sem_das) {
        avisar("ok", `${decl || "Declaração transmitida"}. Sem DAS a pagar (valor 0,00).`);
      } else if (r.das) {
        baixarPdf(r.das.pdf_base64);
        const das = r.das.reaproveitado ? "DAS já gerado baixado de novo (não foi emitido outro na Receita)" : "DAS gerado";
        avisar("ok", decl ? `${decl} e ${das.charAt(0).toLowerCase()}${das.slice(1)}` : das);
      } else if (r.das_pendente) {
        avisar("ok", `${decl}.`);
        setPendente({ msg: r.das_erro ?? "", retificadora: false });
      } else {
        avisar("erro", `${decl}, mas o DAS não veio: ${r.das_erro}`);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setPendente({ msg: e.message, retificadora });
      else avisar("erro", (e as Error).message);
    } finally {
      emCurso.current = false;
      setOcupado("");
      await carregar();
    }
  };
  const consultarPgdas = () => acao("pgdas", () => api.post(base + "/consultar-pgdas"), "Declaração consultada na Receita: veja PGDAS x Sistema na auditoria");
  const conferencia = () => acao("conferencia", () => baixar(base + "/conferencia", `conferencia_${empresa!.cnpj}_${comp}.xlsx`), "Relatório de conferência baixado");
  const declaracaoFat = () => acao("declaracao", () => baixar(base + "/declaracao-faturamento", `declaracao_faturamento_${empresa!.cnpj}_${comp}.pdf`), "Declaração de faturamento gerada");
  const declaracao = () => {
    const blob = new Blob([JSON.stringify(previa?.salva?.resposta_serpro ?? {}, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `PGDAS-D_${empresa!.cnpj}_${comp}.json`;
    a.click();
  };

  if (todas) return <ApuracaoTodas comp={comp} abrir={setEmpresaId} />;
  if (!empresa) return <Vazio icone={<Calculator />} titulo={todasEmpresas.length ? "Escolha uma empresa no seletor do topo" : "Cadastre uma empresa primeiro"} />;
  const c = previa?.calculo;
  const s = previa?.salva;
  const transmitida = s?.situacao === "transmitida";
  const fechada = !!s?.fechada;
  const quebraPendente = previa?.auditoria.some((a) => a.id === "quebra" && a.status === "erro");
  const conferida = s?.situacao === "calculada_serpro" || transmitida;
  const semDas = !!s?.sem_das;
  // v0.15.0: o último erro fica registrado na etapa em que aconteceu
  const erroDa = (etapa: string): ErroEtapa => (s?.erro_etapa === etapa && s.erro_msg ? { msg: s.erro_msg, em: s.erro_em } : null);
  const anexos = [...new Set((c?.parcelas ?? []).map((p) => p.anexo))];
  const parcelas = (c?.parcelas ?? []).filter((p) => aba === "geral" || p.anexo === aba);
  const somar = (campo: (p: Parcela) => number) => parcelas.reduce((t, p) => t + campo(p), 0);
  const receitaAba = somar((p) => Number(p.receita));
  const dasAba = somar((p) => Number(p.valor));
  const tributosAba = TRIBUTOS.map((t) => ({ t, v: somar((p) => Number(p.tributos[t] ?? 0)) })).filter((x) => x.v > 0);

  const outras: ItemMenu[] = [
    { rotulo: "Faturamento 12 M", icone: <FileText />, onClick: declaracaoFat, dica: `Declaração em PDF: ${fmtComp(mesVizinho(comp, -11))} a ${fmtComp(comp)}` },
    { rotulo: "Relatório de conferência", icone: <FileSpreadsheet />, onClick: conferencia, dica: "Excel com a tributação nota a nota" },
    { rotulo: "Imprimir relatório", icone: <Printer />, onClick: () => window.print(), dica: "Painel e auditoria em PDF" },
    { rotulo: "Consultar declaração na Receita", icone: <Search />, onClick: consultarPgdas, separador: true, dica: "Valor do PGDAS-D para comparar com o sistema" },
    ...(s ? [{ rotulo: "Resetar", icone: <RotateCcw />, onClick: abrirResetar, separador: true, perigo: true, dica: "Recomeça a apuração desde Calcular e salvar" }] : []),
    ...(s?.resposta_serpro ? [{ rotulo: "Declaração (resposta do PGDAS-D)", icone: <FileJson />, onClick: declaracao, dica: s.numero_declaracao ? `Nº ${s.numero_declaracao}` : "Dados devolvidos pelo SERPRO" }] : []),
  ];

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="Apuração do Simples Nacional"
        subtitulo={<>{empresa.codigo ? `${empresa.codigo} · ` : ""}{empresa.razao_social} · {fmtCnpj(empresa.cnpj)}</>}
        acoes={<MenuAcoes rotulo="Outras ações" itens={outras} carregando={["conferencia", "declaracao", "pgdas"].includes(ocupado)} />} />

      {/* v0.20.0: a Apuração automática passou por esta empresa: onde parou e por quê */}
      <AvisoRotina empresaId={empresa.id} comp={comp} versao={previa?.salva?.atualizado_em ?? ""} aoMudar={carregar} />

      {/* v0.17.7: esteira das etapas, na ordem. Cada card só libera quando a etapa obrigatória anterior foi feita. */}
      <Esteira etapas={[
        {
          titulo: "Calcular e salvar", icone: <RefreshCw />, feito: !!s,
          texto: transmitida ? "Declaração já transmitida: a apuração não muda mais" : !s ? "Calcula a prévia com as notas do mês e salva" : fechada ? `Salva em ${dataLocal(s.atualizado_em).toLocaleDateString("pt-BR")}. Para recalcular, a apuração é reaberta` : `Salva em ${dataLocal(s.atualizado_em).toLocaleDateString("pt-BR")}`,
          botao: !s ? "Calcular e salvar" : fechada ? "Reabrir e recalcular" : "Recalcular",
          liberado: !transmitida, motivo: "A declaração já foi transmitida",
          carregando: ocupado === "salvar", onClick: fechada ? reabrirRecalcular : salvar, erro: erroDa("apurar"),
        },
        {
          titulo: "Fechar apuração", icone: <Lock />, feito: fechada,
          texto: fechada ? "Valores e notas congelados" : "Congela os valores e as notas desta competência",
          botao: fechada ? "Fechada" : "Fechar apuração",
          liberado: !!s && !fechada, motivo: fechada ? "" : "Antes: Calcular e salvar",
          carregando: ocupado === "fechar", onClick: fechar, erro: erroDa("fechar"),
        },
        {
          titulo: "Conferir PGDAS / Importar Folha", icone: <ShieldCheck />, feito: conferida,
          texto: conferida ? "Folha do mês importada e cálculo do PGDAS-D recebido" : "Importa pró-labore e CPP do mês (tabela do RBT12) e calcula no PGDAS-D, sem transmitir",
          botao: conferida && !transmitida ? "Conferir de novo" : "Conferir e importar",
          liberado: fechada && !transmitida, motivo: transmitida ? "" : "Antes: Fechar apuração",
          carregando: ocupado === "serpro", onClick: conferirImportar, erro: erroDa("serpro"),
        },
        {
          titulo: "Transmitir declaração", icone: <Send />, feito: transmitida, alerta: !transmitida && fechada && !!quebraPendente,
          texto: transmitida ? `Declaração ${s?.numero_declaracao ?? "entregue"}` : quebraPendente ? "Bloqueado: resolva a quebra de sequência" : s?.exige_retificadora ? "O PGDAS-D já tem declaração: transmite a retificadora" : "Entrega oficial e já baixa o DAS",
          botao: s?.exige_retificadora && !transmitida ? "Transmitir retificadora" : transmitida ? "Transmitida" : "Transmitir",
          liberado: fechada && !transmitida && !quebraPendente && (conferida || !!s?.exige_retificadora),
          motivo: transmitida ? "" : !fechada ? "Antes: Fechar apuração" : quebraPendente ? "Resolva a quebra de sequência" : "Antes: Conferir PGDAS / Importar Folha",
          carregando: ocupado === "transmitir" && !transmitida, onClick: () => setConfirmar(s?.exige_retificadora ? "retificadora" : "original"), erro: erroDa("transmitir"),
          extra: !transmitida && erroDa("transmitir") ? { rotulo: "Confirmar entrega na Receita", onClick: confirmarEntrega, carregando: ocupado === "confirmar",
            dica: "Use se a declaração aparece como entregue no e-CAC apesar do erro" } : undefined,
        },
        {
          titulo: "Gerar DAS", icone: <FileDown />, feito: !!s?.das_gerado_em, atencao: semDas,
          texto: semDas ? "Sem DAS a pagar" : s?.das_gerado_em ? "Guia gerada: baixa de novo sem emitir outra" : "Gera e baixa a guia em PDF",
          botao: semDas ? "Sem DAS" : s?.das_gerado_em ? "Baixar DAS" : "Gerar DAS",
          liberado: transmitida && !semDas, motivo: semDas ? "Declaração com valor 0,00" : "Antes: Transmitir declaração",
          carregando: ocupado === "transmitir" && transmitida, onClick: () => transmitirDas(), erro: semDas ? null : erroDa("das"),
        },
      ]} />

      {s && (fechada || transmitida) && (
        <div className={`surgir mb-5 flex flex-wrap items-center gap-3 rounded-2xl border px-4 py-3 text-sm ${transmitida ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-marca-200 bg-marca-50 text-marca-800"}`}>
          {transmitida ? <BadgeCheck className="h-5 w-5" /> : <Lock className="h-5 w-5" />}
          <span>
            {transmitida ? <>Declaração <b>transmitida</b>{s.numero_declaracao ? ` (nº ${s.numero_declaracao})` : ""}. </> : <>Apuração <b>fechada</b>. </>}
            Valores e notas congelados{s.fechada_em ? ` em ${new Date(s.fechada_em.endsWith("Z") || s.fechada_em.includes("+") ? s.fechada_em : s.fechada_em + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}` : ""}.
            {s.das_gerado_em ? " DAS já gerado." : transmitida && s.sem_das ? " Sem DAS a pagar." : transmitida ? " Falta gerar o DAS." : " Notas novas só entram ao reabrir."}
          </span>
          {!transmitida && <button onClick={reabrir} className="ml-auto font-medium underline-offset-2 hover:underline">Abrir a apuração</button>}
        </div>
      )}

      {s?.exige_retificadora && !transmitida && (
        <div className="surgir mb-5 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <FilePen className="h-5 w-5" />
          <span>O PGDAS-D informou que esta competência <b>já tem declaração</b>. Para entregar, use o card <b>Transmitir declaração</b>, que agora transmite a retificadora.</span>
          <button onClick={() => setConfirmar("retificadora")} disabled={!!quebraPendente} className="ml-auto font-medium underline-offset-2 hover:underline disabled:opacity-50">Transmitir retificadora</button>
        </div>
      )}

      {!c ? (
        <div className="grid gap-4 sm:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="h-40 animate-pulse rounded-2xl bg-white/70" />)}</div>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1fr_330px]">
          <div className="min-w-0 space-y-6">
            {/* abas por anexo */}
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex rounded-xl bg-slate-100 p-1">
                {["geral", ...anexos].map((a) => (
                  <button key={a} onClick={() => setAba(a)}
                    className={`rounded-lg px-4 py-1.5 text-sm font-medium transition ${aba === a ? "bg-white text-marca-700 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>
                    {a === "geral" ? "Geral" : `Anexo ${a}`}
                  </button>
                ))}
              </div>
              {s ? <Selo cor={SITUACAO[s.situacao]?.[1]}>{SITUACAO[s.situacao]?.[0]}</Selo> : <Selo cor="amarelo">Não salva: prévia ao vivo</Selo>}
              {previa!.fator_r && <Selo cor="azul">Fator R {pct(previa!.fator_r)}</Selo>}
              <span className="ml-auto text-xs text-slate-400">{previa!.quantidade_notas} nota(s) emitida(s) em {fmtComp(comp)}</span>
            </div>

            <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
              <Bloco titulo="Receitas" icone={<Layers />} linhas={aba === "geral" ? [
                ["Serviços", brl(previa!.receitas.sem_retencao)],
                ["Com ISS retido", brl(previa!.receitas.iss_retido)],
                [`Canceladas (${previa!.receitas.canceladas})`, brl(previa!.receitas.canceladas_valor), true],
              ] : parcelas.map((p) => [p.iss_retido ? "Com ISS retido" : "Sem retenção", brl(p.receita)] as [string, string])}
                total={["Receita líquida", brl(aba === "geral" ? previa!.receitas.liquida : receitaAba)]} />
              <Bloco titulo="Faturamento" icone={<Wallet />} linhas={[
                ["RBT12", brl(c.rbt12)],
                ["RBA no ano", brl(previa!.rba)],
                ["Faixa", parcelas[0] ? `${parcelas[0].faixa}ª faixa` : "—"],
              ]} total={["Alíquota efetiva", parcelas.length === 1 ? pct(parcelas[0].aliquota_efetiva) : parcelas.length ? `${pct(Math.min(...parcelas.map((p) => Number(p.aliquota_efetiva))))} a ${pct(Math.max(...parcelas.map((p) => Number(p.aliquota_efetiva))))}` : "—"]} />
              <div className="surgir relative overflow-hidden rounded-2xl bg-gradient-to-br from-marca-600 via-marca-700 to-marca-900 p-5 text-white shadow-lg shadow-marca-900/20 md:col-span-2 2xl:col-span-1">
                <div className="pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full bg-orange-400/30 blur-2xl" />
                <p className="relative text-sm text-marca-100">Valor do DAS {aba !== "geral" && `· Anexo ${aba}`}</p>
                <p className="relative mt-1 text-3xl font-semibold tracking-tight tabular-nums">{brl(dasAba)}</p>
                <div className="relative mt-4 flex items-end justify-between">
                  <div>
                    <p className="whitespace-nowrap text-xs text-marca-200">% da receita</p>
                    <p className="text-lg font-semibold tabular-nums">{pct(receitaAba ? (dasAba / receitaAba) * 100 : 0)}</p>
                  </div>
                  <p className="whitespace-nowrap text-right text-xs text-marca-200">{s && fechada ? "Valor congelado" : "Prévia do sistema"}<br />vence 20/{mesVizinho(comp, 1).split("-").reverse().join("/")}</p>
                </div>
              </div>
            </div>

            {c.avisos.length > 0 && (
              <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                {c.avisos.map((a) => <p key={a} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{a}</p>)}
              </div>
            )}

            <Cartao titulo="Percentual sobre a receita e DAS" subtitulo="Quanto cada tributo representa da receita do mês" icone={<Calculator />}>
              {tributosAba.length === 0 ? (
                <p className="text-sm text-slate-500">Nenhuma nota emitida nesta competência. Importe as notas na tela de Notas fiscais.</p>
              ) : (
                <div className="space-y-2.5">
                  {tributosAba.map(({ t, v }, i) => (
                    <div key={t} className="grid grid-cols-[70px_1fr_110px_70px] items-center gap-3 text-sm">
                      <span className="flex items-center gap-2 font-medium text-slate-700"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES[i] }} />{t}</span>
                      <span className="h-2 overflow-hidden rounded-full bg-slate-100"><span className="block h-full rounded-full" style={{ width: `${(v / Math.max(...tributosAba.map((x) => x.v))) * 100}%`, background: SERIES[i] }} /></span>
                      <span className="text-right tabular-nums text-slate-800">{brl(v)}</span>
                      <span className="text-right text-xs tabular-nums text-slate-500">{pct(receitaAba ? (v / receitaAba) * 100 : 0)}</span>
                    </div>
                  ))}
                  <div className="grid grid-cols-[70px_1fr_110px_70px] gap-3 border-t border-slate-100 pt-2.5 text-sm font-semibold">
                    <span>DAS</span><span /><span className="text-right tabular-nums">{brl(dasAba)}</span><span className="text-right text-xs tabular-nums">{pct(receitaAba ? (dasAba / receitaAba) * 100 : 0)}</span>
                  </div>
                </div>
              )}
            </Cartao>

            {parcelas.length > 0 && (
              <Cartao titulo="Memória de cálculo" subtitulo="Receita × alíquota efetiva de cada parcela" icone={<Layers />} semPadding>
                <div className="overflow-x-auto">
                  <table className="tabela">
                    <thead><tr><th>Parcela</th><th className="text-right">Receita</th><th className="text-right">Faixa</th><th className="text-right">Alíquota efetiva</th>{TRIBUTOS.filter((t) => tributosAba.some((x) => x.t === t)).map((t) => <th key={t} className="text-right">{t}</th>)}<th className="text-right">DAS</th></tr></thead>
                    <tbody>
                      {parcelas.map((p) => (
                        <tr key={p.anexo + p.iss_retido}>
                          <td className="whitespace-nowrap"><span className="font-medium">Anexo {p.anexo}</span>{p.iss_retido && <span className="ml-2"><Selo cor="amarelo">ISS retido</Selo></span>}</td>
                          <td className="text-right tabular-nums">{brl(p.receita)}</td>
                          <td className="text-right">{p.faixa}ª</td>
                          <td className="text-right tabular-nums">{pct(p.aliquota_efetiva, 4)}</td>
                          {TRIBUTOS.filter((t) => tributosAba.some((x) => x.t === t)).map((t) => <td key={t} className="text-right tabular-nums text-slate-600">{brl(p.tributos[t] ?? 0)}</td>)}
                          <td className="text-right font-semibold tabular-nums">{brl(p.valor)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Cartao>
            )}

            {previa!.meses?.length > 0 && aba === "geral" && <Rbt12 empresaId={empresa.id} comp={comp} previa={previa!} rbt12={c.rbt12} aoSalvar={carregar} />}

            {s?.resposta_serpro && (
              <Cartao titulo="Resposta do SERPRO (PGDAS-D)" icone={<ShieldCheck />}>
                {(s.resposta_serpro.mensagens ?? []).map((m: any, i: number) => <p key={i} className="text-sm">{m.codigo}: {m.texto}</p>)}
                <details className="mt-2 text-xs"><summary className="cursor-pointer text-slate-500">Ver dados completos</summary>
                  <pre className="mt-2 max-h-80 overflow-auto rounded bg-slate-900 p-3 text-slate-100">{JSON.stringify(s.resposta_serpro.dados, null, 2)}</pre>
                </details>
              </Cartao>
            )}
          </div>

          <div className="space-y-6">
            <PainelAuditoria itens={previa!.auditoria} onCiencia={ciencia} ocupado={ocupado} onConsultar={consultarPgdas} onIr={(d) => navegar(d === "/fator-r" ? `/fator-r?comp=${comp}` : d)} />
            <p className="px-1 text-xs text-slate-400">A prévia segue a LC 123/2006. O valor oficial é sempre o calculado pelo PGDAS-D.</p>
          </div>
        </div>
      )}

      <Modal aberto={!!confirmar} titulo={confirmar === "retificadora" ? "Transmitir retificadora do PGDAS-D?" : "Transmitir PGDAS-D?"} onFechar={() => setConfirmar("")}>
        <p className="text-sm text-slate-600">
          Você vai transmitir {confirmar === "retificadora" ? <>uma <b>declaração retificadora</b> (substitui a declaração já entregue)</> : "a declaração"} de <b>{empresa.razao_social}</b> da competência <b>{fmtComp(comp)}</b> com receita de <b>{brl(c?.receita_mes)}</b> e DAS de <b>{brl(c?.valor_das)}</b>.
          A transmissão é oficial, tem custo no Integra Contador e congela a apuração. Em seguida o <b>DAS</b> é gerado e baixado.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setConfirmar("")}>Cancelar</Botao>
          <Botao icone={<Send className="h-4 w-4" />} carregando={ocupado === "transmitir"} onClick={() => transmitirDas(confirmar === "retificadora")}>{confirmar === "retificadora" ? "Sim, transmitir retificadora e gerar DAS" : "Sim, transmitir e gerar DAS"}</Botao>
        </div>
      </Modal>

      <Modal aberto={!!reset} titulo={`Resetar a apuração de ${fmtComp(comp)}?`} onFechar={() => setReset(null)}>
        {reset === "carregando" ? (
          <div className="flex items-center gap-2 py-6 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" /> Conferindo a competência na Receita...</div>
        ) : reset && (
          <div className="space-y-3 text-sm text-slate-600">
            <p>
              A apuração volta para o primeiro passo, <b>Calcular e salvar</b>. O sistema desfaz o fechamento, a conferência,
              a transmissão e os erros guardados aqui. <b>Nada é alterado na Receita.</b>
            </p>
            {reset.situacao === "transmitida" && (
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                <p className="font-medium text-slate-700">Como ficou marcada como transmitida</p>
                <p>{ORIGEM_RESET[reset.origem ?? "transmissao"]}{reset.numero_declaracao ? ` Nº ${reset.numero_declaracao}.` : ""}
                  {reset.transmitida_em ? ` Em ${dataLocal(reset.transmitida_em).toLocaleString("pt-BR")}.` : ""}</p>
              </div>
            )}
            {!reset.receita.consultada ? (
              <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">Não consegui consultar a Receita agora ({reset.receita.erro}). Os documentos guardados do Radar PGDAS ficam como estão.</p>
            ) : reset.receita.tem_declaracao && !reset.receita.modo_teste ? (
              <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
                A Receita <b>tem declaração</b> desta competência{reset.receita.numero_declaracao ? ` (nº ${reset.receita.numero_declaracao})` : ""}.
                Depois do reset, a próxima transmissão sai como <b>retificadora</b>.
              </p>
            ) : (
              <p className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-800">
                A Receita <b>não tem declaração</b> desta competência. O recibo, a declaração e o DAS guardados aqui também saem.
              </p>
            )}
          </div>
        )}
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setReset(null)}>Cancelar</Botao>
          <Botao variante="perigo" icone={<RotateCcw className="h-4 w-4" />} carregando={ocupado === "resetar"} disabled={reset === "carregando"} onClick={resetar}>Resetar</Botao>
        </div>
      </Modal>

      <Modal aberto={!!pendente} titulo="Gerar outro DAS?" onFechar={() => setPendente(null)}>
        <p className="text-sm text-slate-600">{pendente?.msg}</p>
        <p className="mt-3 text-sm text-slate-600">Se você conferiu no PGDAS-D e o DAS <b>não</b> foi gerado, pode gerar agora. Se ele foi gerado, gerar outro cria mais uma linha de DAS na Receita.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="secundario" onClick={() => setPendente(null)}>Cancelar</Botao>
          <Botao icone={<FileDown className="h-4 w-4" />} onClick={() => transmitirDas(false, true)}>Conferi, gerar o DAS</Botao>
        </div>
      </Modal>
    </>
  );
}

function Bloco({ titulo, icone, linhas, total }: { titulo: string; icone: React.ReactNode; linhas: [string, string, boolean?][]; total: [string, string] }) {
  return (
    <div className="surgir rounded-2xl border border-slate-200/70 bg-white p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700"><span className="text-marca-500 [&>svg]:h-4 [&>svg]:w-4">{icone}</span>{titulo}</div>
      <dl className="space-y-1.5 text-sm">
        {linhas.map(([r, v, apagado]) => (
          <div key={r} className={`flex justify-between gap-2 ${apagado ? "text-slate-400" : ""}`}><dt className={`whitespace-nowrap ${apagado ? "" : "text-slate-500"}`}>{r}</dt><dd className="whitespace-nowrap tabular-nums">{v}</dd></div>
        ))}
      </dl>
      <div className="mt-3 flex justify-between border-t border-slate-100 pt-2.5 text-sm font-semibold"><span className="whitespace-nowrap">{total[0]}</span><span className="whitespace-nowrap tabular-nums">{total[1]}</span></div>
    </div>
  );
}

const ICONE_STATUS = {
  ok: { icone: CircleCheck, cor: "text-emerald-500", fundo: "bg-emerald-50" },
  atencao: { icone: CircleAlert, cor: "text-amber-500", fundo: "bg-amber-50" },
  erro: { icone: CircleX, cor: "text-rose-500", fundo: "bg-rose-50" },
};

function PainelAuditoria({ itens, onCiencia, onConsultar, ocupado, onIr }: { itens: ItemAuditoria[]; onCiencia: () => void; onConsultar: () => void; ocupado: string; onIr: (d: string) => void }) {
  const n = { erro: itens.filter((i) => i.status === "erro").length, atencao: itens.filter((i) => i.status === "atencao").length };
  return (
    <Cartao titulo="Painel de auditoria" subtitulo={n.erro || n.atencao ? `${n.erro} erro(s) · ${n.atencao} atenção` : "Tudo certo nesta competência"} icone={<ShieldCheck />} semPadding>
      <ul className="divide-y divide-slate-100">
        {itens.map((i) => {
          const st = ICONE_STATUS[i.status];
          return (
            <li key={i.id} className="flex gap-3 px-5 py-3">
              <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${st.fundo}`}><st.icone className={`h-4 w-4 ${st.cor}`} /></span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-800">{i.titulo}</p>
                <p className="text-xs leading-relaxed text-slate-500">{i.detalhe}</p>
                {i.acao === "ciencia" && <Botao variante="secundario" className="mt-2 !px-2.5 !py-1 text-xs" carregando={ocupado === "ciencia"} onClick={onCiencia}>Dar ciência</Botao>}
                {i.acao === "consultar_pgdas" && <Botao variante="secundario" className="mt-2 !px-2.5 !py-1 text-xs" carregando={ocupado === "pgdas"} onClick={onConsultar}>Consultar na Receita</Botao>}
                {i.acao && i.acao.startsWith("/") && <button onClick={() => onIr(i.acao!)} className="mt-1 text-xs font-medium text-marca-600 hover:underline">Resolver →</button>}
              </div>
            </li>
          );
        })}
      </ul>
    </Cartao>
  );
}

/** Datas do backend sem fuso vêm em UTC. */
function dataLocal(d: string) {
  return new Date(d.endsWith("Z") || d.includes("+") ? d : d + "Z");
}

type ErroEtapa = { msg: string; em?: string | null } | null;

type Etapa = {
  titulo: string; icone: React.ReactElement; feito: boolean; texto: string; botao: string; liberado: boolean; motivo: string;
  carregando: boolean; onClick: () => void; erro?: ErroEtapa; opcional?: boolean; alerta?: boolean;
  atencao?: boolean; // bolinha amarela (ex.: sem DAS a pagar)
  extra?: { rotulo: string; onClick: () => void; carregando: boolean; dica?: string };
};

/** v0.17.7: esteira de produção da apuração. Card cinza = bloqueado até a etapa obrigatória anterior. */
function Esteira({ etapas }: { etapas: Etapa[] }) {
  // a etapa "da vez" é a primeira obrigatória liberada e ainda não feita
  const daVez = etapas.findIndex((e) => e.liberado && !e.feito && !e.opcional);
  return (
    <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
      {etapas.map((e, i) => {
        const estado = e.erro ? "erro" : e.atencao ? "atencao" : e.feito ? "feito" : e.liberado ? (i === daVez ? "vez" : "livre") : "bloqueado";
        const cor = {
          erro: "border-rose-300 bg-rose-50",
          feito: "border-emerald-200 bg-emerald-50/60",
          atencao: "border-amber-300 bg-amber-50/70",
          vez: "border-marca-400 bg-white shadow-md ring-2 ring-marca-100",
          livre: "border-slate-200 bg-white",
          bloqueado: "border-slate-200 bg-slate-100 opacity-70",
        }[estado];
        return (
          <div key={e.titulo} className={`relative flex flex-col rounded-2xl border p-4 transition ${cor}`}>
            {i < etapas.length - 1 && <span className="absolute -right-3 top-1/2 z-10 hidden h-6 w-6 -translate-y-1/2 items-center justify-center rounded-full bg-white text-slate-300 shadow-sm lg:flex">›</span>}
            <div className="mb-2 flex items-center gap-2">
              <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold ${estado === "feito" ? "bg-emerald-500 text-white" : estado === "atencao" ? "bg-amber-400 text-white" : estado === "erro" ? "bg-rose-500 text-white" : estado === "bloqueado" ? "bg-slate-300 text-white" : "bg-marca-600 text-white"}`}>
                {estado === "feito" ? <CheckCircle2 className="h-4 w-4" /> : estado === "atencao" ? <AlertTriangle className="h-3.5 w-3.5" /> : estado === "erro" ? <CircleX className="h-4 w-4" /> : estado === "bloqueado" ? <Lock className="h-3.5 w-3.5" /> : i + 1}
              </span>
              <p className={`text-sm font-semibold leading-tight ${estado === "bloqueado" ? "text-slate-500" : "text-slate-800"}`}>{e.titulo}</p>
              {e.opcional && <span className="ml-auto rounded-full bg-slate-200/70 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-500">opcional</span>}
            </div>
            <p className={`mb-3 flex-1 text-xs leading-relaxed ${e.alerta ? "text-rose-600" : e.atencao ? "font-semibold text-amber-700" : "text-slate-500"}`}>{e.texto}</p>
            {e.erro && (
              <div className="mb-3 rounded-lg border border-rose-200 bg-white px-2.5 py-1.5 text-xs text-rose-800">
                <p className="font-semibold">Erro{e.erro.em ? ` em ${dataLocal(e.erro.em).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}` : ""}</p>
                <p className="mt-0.5 line-clamp-4 whitespace-pre-line break-words" title={e.erro.msg}>{e.erro.msg}</p>
              </div>
            )}
            <Botao variante={estado === "vez" ? "primario" : "secundario"} className="w-full justify-center" disabled={!e.liberado} carregando={e.carregando} onClick={e.onClick}
              title={!e.liberado ? e.motivo : undefined}>
              {e.botao}
            </Botao>
            {e.extra && (
              <Botao variante="secundario" className="mt-2 w-full justify-center text-xs" carregando={e.extra.carregando} onClick={e.extra.onClick} title={e.extra.dica}>
                {e.extra.rotulo}
              </Botao>
            )}
            {!e.liberado && e.motivo && <p className="mt-1.5 text-center text-[11px] text-slate-400">{e.motivo}</p>}
          </div>
        );
      })}
    </div>
  );
}

type LinhaTodas = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; receita_mes: string | null;
  rbt12: string | null; valor_das: string | null; quantidade_notas: number; erro: string | null;
  situacao: string | null; das_gerado: boolean; sem_das?: boolean; fechada: boolean; valor_salvo: string | null;
};
type Resultado = { ok: number; erro: number; resultados: { empresa_id: number; razao_social: string; ok: boolean; mensagem: string }[] };

function ApuracaoTodas({ comp, abrir }: { comp: string; abrir: (id: number) => void }) {
  const avisar = useAviso();
  const { naSelecao } = useApp();
  const [linhas, setLinhas] = useState<LinhaTodas[] | null>(null);
  const [marcadas, setMarcadas] = useState<Set<number>>(new Set());
  const [operacao, setOperacao] = useState("salvar");
  const [rodando, setRodando] = useState(false);
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [filtro, setFiltro] = useState<"todas" | "abertas" | "fechadas" | "transmitidas" | "nao">("todas");

  const carregar = useCallback(() => {
    if (!comp) return;
    api.get<LinhaTodas[]>(`/api/esteira/apuracoes?competencia=${comp}`).then((ls) => setLinhas(ls.filter((l) => naSelecao(l.empresa_id))))
      .catch((e) => avisar("erro", (e as Error).message));
  }, [comp, avisar, naSelecao]);
  useEffect(() => { setLinhas(null); setMarcadas(new Set()); carregar(); }, [carregar]);

  const visiveis = (linhas ?? []).filter((l) => filtro === "todas" || (filtro === "nao" && !l.situacao)
    || (filtro === "abertas" && l.situacao && !l.fechada) || (filtro === "fechadas" && l.fechada && l.situacao !== "transmitida")
    || (filtro === "transmitidas" && l.situacao === "transmitida"));
  const totais = useMemo(() => (linhas ?? []).reduce((t, l) => ({
    receita: t.receita + Number(l.receita_mes ?? 0), das: t.das + Number((l.fechada ? l.valor_salvo : l.valor_das) ?? 0), notas: t.notas + l.quantidade_notas,
  }), { receita: 0, das: 0, notas: 0 }), [linhas]);
  const todasMarcadas = visiveis.length > 0 && visiveis.every((l) => marcadas.has(l.empresa_id));
  const alternar = (id: number) => setMarcadas((m) => { const n = new Set(m); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const conta = (f: typeof filtro) => (linhas ?? []).filter((l) => f === "todas" || (f === "nao" && !l.situacao) || (f === "abertas" && l.situacao && !l.fechada) || (f === "fechadas" && l.fechada && l.situacao !== "transmitida") || (f === "transmitidas" && l.situacao === "transmitida")).length;

  const executar = async () => {
    setRodando(true);
    try {
      const r = await api.post<Resultado>("/api/esteira/apuracoes/lote", { competencia: comp, empresas: [...marcadas], operacao });
      setResultado(r);
      setMarcadas(new Set());
      carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setRodando(false);
    }
  };

  const OPERACOES: Record<string, string> = { salvar: "Calcular e salvar apuração", fechar: "Fechar apuração", reabrir: "Abrir apuração" };

  return (
    <>
      <Cabecalho sobretitulo="Tributário" titulo="Apuração em lote" subtitulo={`Todas as empresas${linhas ? ` (${linhas.length})` : ""} · ${fmtComp(comp)} · marque as empresas e escolha a operação`} />
      {linhas && (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-4">
            <Mini rotulo="Receita do mês" valor={brl(totais.receita)} sub={`${totais.notas} nota(s) emitida(s)`} />
            <Mini rotulo="Apuradas" valor={`${linhas.filter((l) => l.situacao).length} de ${linhas.length}`} sub={`${linhas.filter((l) => l.fechada).length} fechada(s)`} />
            <Mini rotulo="Transmitidas" valor={`${linhas.filter((l) => l.situacao === "transmitida").length}`} sub={`${linhas.filter((l) => l.das_gerado).length} com DAS gerado`} />
            <Mini rotulo="DAS da competência" valor={brl(totais.das)} sub="Soma das apurações" destaque />
          </div>
          <Cartao semPadding>
            <div className="flex flex-wrap items-center gap-1 border-b border-slate-100 px-4 py-2.5">
              {([["todas", "Todas"], ["nao", "Não apuradas"], ["abertas", "Abertas"], ["fechadas", "Fechadas"], ["transmitidas", "Transmitidas"]] as const).map(([k, r]) => (
                <button key={k} onClick={() => setFiltro(k)} className={`rounded-lg px-3 py-1.5 text-sm transition ${filtro === k ? "bg-marca-50 font-medium text-marca-700" : "text-slate-500 hover:bg-slate-50"}`}>
                  {r} <span className="text-xs text-slate-400">{conta(k)}</span>
                </button>
              ))}
            </div>
            <div className="overflow-x-auto">
              <table className="tabela">
                <thead><tr>
                  <th className="w-10"><input type="checkbox" className="accent-marca-600" checked={todasMarcadas} onChange={() => setMarcadas(todasMarcadas ? new Set() : new Set(visiveis.map((l) => l.empresa_id)))} /></th>
                  <th>Empresa</th><th className="text-right">Notas</th><th className="text-right">Receita do mês</th><th className="text-right">RBT12</th><th className="text-right">DAS</th><th className="text-right">% receita</th><th>Situação</th><th />
                </tr></thead>
                <tbody>
                  {visiveis.map((l) => {
                    const das = l.fechada ? l.valor_salvo : l.valor_das;
                    return (
                      <tr key={l.empresa_id} className={marcadas.has(l.empresa_id) ? "bg-marca-50/60" : ""}>
                        <td><input type="checkbox" className="accent-marca-600" checked={marcadas.has(l.empresa_id)} onChange={() => alternar(l.empresa_id)} /></td>
                        <td><p className="max-w-72 truncate font-medium">{l.razao_social}</p><p className="font-mono text-xs text-slate-400">{l.codigo ? `${l.codigo} · ` : ""}{fmtCnpj(l.cnpj)}</p></td>
                        <td className="text-right tabular-nums">{l.quantidade_notas}</td>
                        <td className="text-right tabular-nums">{l.erro ? "—" : brl(l.receita_mes)}</td>
                        <td className="text-right tabular-nums text-slate-500">{l.erro ? "—" : brl(l.rbt12)}</td>
                        <td className="text-right font-medium tabular-nums">{l.erro ? <span className="text-xs text-rose-600" title={l.erro}>erro no cálculo</span> : brl(das)}</td>
                        <td className="text-right tabular-nums text-slate-500">{Number(l.receita_mes) ? pct((Number(das) / Number(l.receita_mes)) * 100) : "—"}</td>
                        <td className="whitespace-nowrap">
                          {l.das_gerado ? <Selo cor="verde">DAS gerado</Selo> : l.sem_das ? <Selo cor="amarelo">Sem DAS a pagar</Selo> : l.situacao ? <Selo cor={SITUACAO[l.situacao]?.[1]}>{SITUACAO[l.situacao]?.[0]}</Selo> : <Selo>Não apurada</Selo>}
                          {l.fechada && l.situacao !== "transmitida" && <span className="ml-1 inline-flex align-middle text-marca-500" title="Fechada"><Lock className="h-3.5 w-3.5" /></span>}
                        </td>
                        <td className="text-right"><button onClick={() => abrir(l.empresa_id)} className="rounded-lg px-2 py-1 text-xs font-medium text-marca-600 hover:bg-marca-50">Abrir →</button></td>
                      </tr>
                    );
                  })}
                  {visiveis.length === 0 && <tr><td colSpan={9} className="py-10 text-center text-sm text-slate-400">Nenhuma empresa neste filtro</td></tr>}
                </tbody>
              </table>
            </div>
          </Cartao>
          <div className="h-20" />

          {/* barra de operação em lote */}
          <div className={`fixed bottom-6 right-8 z-30 flex items-center gap-3 rounded-2xl border border-slate-200 bg-white/95 p-2.5 pl-4 shadow-2xl shadow-slate-900/15 backdrop-blur transition ${marcadas.size ? "translate-y-0 opacity-100" : "pointer-events-none translate-y-4 opacity-0"}`}>
            <span className="whitespace-nowrap text-sm"><b>{marcadas.size}</b> empresa(s)</span>
            <select className="input w-56 py-1.5" value={operacao} onChange={(e) => setOperacao(e.target.value)}>
              {Object.entries(OPERACOES).map(([k, r]) => <option key={k} value={k}>{r}</option>)}
            </select>
            <Botao icone={<Save className="h-4 w-4" />} carregando={rodando} onClick={executar} className="whitespace-nowrap">Realizar operação em lote</Botao>
          </div>
        </>
      )}

      <Modal aberto={!!resultado} titulo="Resultado da operação em lote" onFechar={() => setResultado(null)} largura="max-w-2xl">
        {resultado && (
          <>
            <p className="mb-3 text-sm text-slate-600"><b className="text-emerald-700">{resultado.ok}</b> concluída(s) · <b className={resultado.erro ? "text-rose-700" : ""}>{resultado.erro}</b> com erro</p>
            <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-100">
              {resultado.resultados.map((r) => (
                <li key={r.empresa_id} className="flex items-start gap-2 px-3 py-2 text-sm">
                  {r.ok ? <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" /> : <CircleX className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />}
                  <span className="min-w-0"><span className="font-medium">{r.razao_social}</span>{!r.ok && <span className="block text-xs text-rose-600">{r.mensagem}</span>}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </Modal>
    </>
  );
}

function Mini({ rotulo, valor, sub, destaque }: { rotulo: string; valor: string; sub?: string; destaque?: boolean }) {
  return (
    <div className={`surgir rounded-2xl border p-5 ${destaque ? "border-transparent bg-gradient-to-br from-marca-600 via-marca-700 to-marca-900 text-white shadow-lg shadow-marca-900/20" : "border-slate-200/70 bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)]"}`}>
      <p className={`text-sm ${destaque ? "text-marca-100" : "text-slate-500"}`}>{rotulo}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{valor}</p>
      {sub && <p className={`mt-1 text-xs ${destaque ? "text-marca-200" : "text-slate-400"}`}>{sub}</p>}
    </div>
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
  // v0.17.4: a folha do Fator R de cada mês é o pró-labore (Cálculo Folha, S-1200 aceito) + a CPP do DAS
  type Partes = { pro_labore: string; cpp: string };
  const [folhas, setFolhas] = useState<Record<string, Partes>>({});
  const [salvando, setSalvando] = useState(false);
  const [importando, setImportando] = useState(false);
  const [importado, setImportado] = useState<{ pro_labore: string | null; cpp: string; fonte_cpp: string; avisos: string[] } | null>(null);
  useEffect(() => {
    const f: Record<string, Partes> = {};
    meses.forEach((m) => { f[m.competencia] = { pro_labore: m.pro_labore ?? "", cpp: m.cpp ?? "" }; });
    f[comp] = { pro_labore: previa.pro_labore_pa ?? "", cpp: previa.cpp_pa ?? "" };
    setFolhas(f);
  }, [previa, comp, meses]);
  const informada = (c: string) => !!folhas[c] && (folhas[c].pro_labore !== "" || folhas[c].cpp !== "");
  const folhaDe = (c: string) => (informada(c) ? Number(folhas[c].pro_labore || 0) + Number(folhas[c].cpp || 0) : null);
  const faltando = Object.keys(folhas).filter((c) => !informada(c));
  const salvarFolhas = async () => {
    setSalvando(true);
    try {
      await api.put(`/api/empresas/${empresaId}/receitas-historicas`,
        Object.entries(folhas).map(([competencia, v]) => ({ competencia, pro_labore: v.pro_labore === "" ? null : v.pro_labore, cpp: v.cpp === "" ? null : v.cpp })));
      avisar("ok", "Pró-labore e CPP salvos");
      aoSalvar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setSalvando(false);
    }
  };
  const importar = async () => {
    setImportando(true);
    try {
      const r = await api.post<{ pro_labore: string | null; cpp: string; fonte_cpp: string; avisos: string[] }>(`/api/empresas/${empresaId}/apuracoes/${comp}/importar-folha`);
      setImportado(r);
      aoSalvar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    } finally {
      setImportando(false);
    }
  };
  const inputParte = (c: string, k: keyof Partes) => (
    <input className={`input w-32 py-1 text-right ${!informada(c) && previa.exige_folha ? "border-amber-400 bg-amber-50" : ""}`} type="number" step="0.01" min="0"
      placeholder="não informado" value={folhas[c]?.[k] ?? ""}
      onChange={(e) => setFolhas({ ...folhas, [c]: { ...(folhas[c] ?? { pro_labore: "", cpp: "" }), [k]: e.target.value } })} />
  );
  const celFolha = (c: string) => <td className="text-right tabular-nums text-slate-600">{folhaDe(c) === null ? "—" : brl(folhaDe(c))}</td>;
  const soma = (k: keyof Partes) => meses.reduce((t, m) => t + Number(folhas[m.competencia]?.[k] || 0), 0);
  const valores = meses.map((m) => Number(m.receita));
  const max = Math.max(...valores, 0);
  // escala "redonda" para as linhas de grade
  const passo = max > 0 ? Math.pow(10, Math.floor(Math.log10(max))) : 1;
  const topo = max > 0 ? Math.ceil(max / passo) * passo : 1;
  const grades = [topo, topo / 2, 0];
  const curto = (v: number) => v >= 1e6 ? `${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi` : v >= 1e3 ? `${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil` : v.toLocaleString("pt-BR");
  const semDados = meses.filter((m) => m.origem === "sem dados").length;

  return (
    <>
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
                  <div className={`w-full max-w-10 rounded-t ${m.origem === "sem dados" ? "bg-slate-200" : foco === i ? "bg-marca-700" : "bg-marca-600"}`}
                    style={{ height: v > 0 ? `max(${(v / topo) * 100}%, 2px)` : "2px" }} />
                  {foco === i && (
                    <div className="pointer-events-none absolute bottom-full z-10 mb-2 whitespace-nowrap rounded-lg bg-slate-900 px-3 py-2 text-xs text-white shadow-lg">
                      <p className="font-medium capitalize">{fmtComp(m.competencia)}</p>
                      <p className="tabular-nums">Receita: {brl(m.receita)}</p>
                      {fatorR && <p className="tabular-nums">Pró-labore: {brl(m.pro_labore)} · CPP: {brl(m.cpp)}</p>}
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
        <summary className="cursor-pointer text-sm font-medium text-marca-700">Tabela do RBT12, pró-labore e CPP mês a mês</summary>
        {previa.exige_folha && faltando.length > 0 && (
          <p className="mt-3 flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            O PGDAS-D exige a folha dos 12 meses anteriores e do próprio mês{comp >= "2026-11" ? " de todas as empresas a partir de 11/2026" : " nesta atividade"}. Faltam {faltando.length} mês(es) (campos em amarelo). Se não houve pró-labore nem CPP, digite 0.
          </p>
        )}
        {!previa.exige_folha && (
          <p className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
            Esta empresa não tem atividade sujeita ao Fator R neste mês: o pró-labore e a CPP ficam só para controle e não vão para o PGDAS-D.
          </p>
        )}
        <div className="mt-3 overflow-x-auto">
          <table className="tabela">
            <thead><tr><th>Mês</th><th className="text-right">Receita bruta</th>{fatorR && <><th className="text-right">Pró-labore</th><th className="text-right">CPP</th><th className="text-right" title="Pró-labore + CPP: folha de salários usada no Fator R">Folha (Fator R)</th></>}<th>Origem</th></tr></thead>
            <tbody>
              {meses.map((m) => (
                <tr key={m.competencia}>
                  <td className="capitalize">{fmtComp(m.competencia)}</td>
                  <td className="text-right tabular-nums">{brl(m.receita)}</td>
                  {fatorR && <><td className="text-right">{inputParte(m.competencia, "pro_labore")}</td><td className="text-right">{inputParte(m.competencia, "cpp")}</td>{celFolha(m.competencia)}</>}
                  <td><Selo cor={ORIGEM[m.origem][1]}>{ORIGEM[m.origem][0]}</Selo>{m.notas > 0 && m.origem === "informado" && <span className="ml-2 text-xs text-slate-400">{m.notas} nota(s) no sistema</span>}</td>
                </tr>
              ))}
              <tr className="font-semibold"><td>Total (RBT12)</td><td className="text-right tabular-nums">{brl(rbt12)}</td>{fatorR && <><td className="text-right tabular-nums">{brl(soma("pro_labore"))}</td><td className="text-right tabular-nums">{brl(soma("cpp"))}</td><td className="text-right tabular-nums">{brl(soma("pro_labore") + soma("cpp"))}</td></>}<td></td></tr>
              <tr className="bg-marca-50/50">
                <td><span className="capitalize">{fmtComp(comp)}</span> <span className="text-xs font-normal text-slate-500">(mês da apuração)</span></td>
                <td className="text-right tabular-nums">{brl(previa.calculo.receita_mes)}</td>
                <td className="text-right">{inputParte(comp, "pro_labore")}</td>
                <td className="text-right">{inputParte(comp, "cpp")}</td>
                {celFolha(comp)}
                <td><span className="text-xs text-slate-500">{previa.folha_origem_pa === "esocial" && previa.folha_atualizada_pa
                  ? `importado em ${new Date(previa.folha_atualizada_pa.endsWith("Z") || previa.folha_atualizada_pa.includes("+") ? previa.folha_atualizada_pa : previa.folha_atualizada_pa + "Z").toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}`
                  : "folha do próprio mês também é exigida"}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
          <span className="mr-auto max-w-md text-xs text-slate-400">Importar dados atualiza só {fmtComp(comp)}: pró-labore do Cálculo Folha (S-1200 aceito) e CPP do DAS.</span>
          <Botao variante="secundario" icone={<RefreshCw className="h-4 w-4" />} carregando={importando} onClick={importar}
            title={`Atualiza o pró-labore e a CPP de ${fmtComp(comp)}. Os meses anteriores não mudam.`}>Importar dados</Botao>
          <Botao variante="secundario" icone={<Save className="h-4 w-4" />} carregando={salvando} onClick={salvarFolhas}>Salvar</Botao>
        </div>
      </details>
    </Cartao>
    <Modal aberto={!!importado} titulo={`Dados importados: ${fmtComp(comp)}`} onFechar={() => setImportado(null)}>
      {importado && (
        <div className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl bg-slate-50 px-4 py-3"><p className="text-xs text-slate-500">Pró-labore</p>
              <p className="text-lg font-semibold tabular-nums">{importado.pro_labore === null ? "não importado" : brl(importado.pro_labore)}</p></div>
            <div className="rounded-xl bg-slate-50 px-4 py-3"><p className="text-xs text-slate-500">CPP ({importado.fonte_cpp})</p>
              <p className="text-lg font-semibold tabular-nums">{brl(importado.cpp)}</p></div>
          </div>
          {importado.avisos.map((a) => <p key={a} className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-amber-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{a}</p>)}
          <div className="flex justify-end"><Botao onClick={() => setImportado(null)}>Fechar</Botao></div>
        </div>
      )}
    </Modal>
    </>
  );
}
