import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CloudDownload, Download, Search, Upload, Users } from "lucide-react";
import { api, baixar, brl, fmtCnpj, fmtComp } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Cartao, Modal, Selo, useAviso, Vazio } from "../components/ui";

type Linha = {
  empresa_id: number; codigo?: string | null; razao_social: string; cnpj: string; fator_r: boolean;
  folha: string | null; origem: string | null; atualizado_em: string | null;
};
type Resp = { competencia: string; empresas: Linha[]; bloqueio_esocial: string | null; consultas_hoje: number; limite_diario: number };

const ORIGEM: Record<string, [string, "verde" | "azul" | "slate" | "amarelo"]> = {
  esocial: ["eSocial", "verde"],
  planilha: ["Planilha", "azul"],
  serpro: ["PGDAS-D", "azul"],
  manual: ["Digitado", "slate"],
};

function mesAnterior() {
  const d = new Date();
  const m = new Date(d.getFullYear(), d.getMonth() - 1, 1);
  return `${m.getFullYear()}-${String(m.getMonth() + 1).padStart(2, "0")}`;
}

export default function Esocial() {
  const { empresa, todas } = useApp();
  const avisar = useAviso();
  const [comp, setComp] = useState(mesAnterior());
  const [dados, setDados] = useState<Resp | null>(null);
  const [valores, setValores] = useState<Record<number, string>>({});
  const [busca, setBusca] = useState("");
  const [consultando, setConsultando] = useState<number | null>(null);
  const [erros, setErros] = useState<string[] | null>(null);
  const arquivo = useRef<HTMLInputElement>(null);

  const carregar = useCallback(async () => {
    if (!comp) return;
    const r = await api.get<Resp>(`/api/esocial?competencia=${comp}`);
    setDados(r);
    setValores(Object.fromEntries(r.empresas.map((l) => [l.empresa_id, l.folha ?? ""])));
  }, [comp]);

  useEffect(() => { carregar().catch((e) => avisar("erro", (e as Error).message)); }, [carregar, avisar]);

  const linhas = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    const dig = termo.replace(/\D/g, "");
    return (dados?.empresas ?? [])
      .filter((l) => todas || !empresa || l.empresa_id === empresa.id)
      .filter((l) => !termo || `${l.codigo ?? ""} ${l.razao_social}`.toLowerCase().includes(termo) || (dig.length >= 3 && l.cnpj.includes(dig)));
  }, [dados, busca, todas, empresa]);

  const salvar = async (l: Linha) => {
    const v = valores[l.empresa_id];
    if ((v === "" ? null : Number(v).toFixed(2)) === (l.folha === null ? null : Number(l.folha).toFixed(2))) return;
    try {
      await api.put(`/api/esocial/${l.empresa_id}?competencia=${comp}`, { folha: v === "" ? null : v });
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
  };

  const consultar = async (l: Linha) => {
    setConsultando(l.empresa_id);
    try {
      const r = await api.post<{ folha: string; remuneracao: string; fgts: string }>(`/api/esocial/${l.empresa_id}/consultar?competencia=${comp}`);
      avisar("ok", `${l.razao_social}: folha ${brl(r.folha)} (remunerações ${brl(r.remuneracao)} + FGTS ${brl(r.fgts)})`);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
      carregar();
    } finally {
      setConsultando(null);
    }
  };

  const importar = async (files: FileList | null) => {
    if (!files?.length) return;
    const fd = new FormData();
    fd.append("arquivo", files[0]);
    try {
      const r = await api.post<{ gravadas: number; erros: string[] }>(`/api/esocial/importar?competencia=${comp}`, fd);
      avisar(r.erros.length ? "erro" : "ok", `Planilha: ${r.gravadas} folha(s) gravada(s)${r.erros.length ? `, ${r.erros.length} linha(s) com problema` : ""}.`);
      if (r.erros.length) setErros(r.erros);
      await carregar();
    } catch (e) {
      avisar("erro", (e as Error).message);
    }
    if (arquivo.current) arquivo.current.value = "";
  };

  const total = linhas.reduce((s, l) => s + Number(l.folha ?? 0), 0);
  const faltando = linhas.filter((l) => l.folha === null).length;

  return (
    <>
      <Cabecalho sobretitulo="Trabalhista"
        titulo="eSocial · Folha de salários"
        subtitulo="A folha informada aqui é usada no RBT12, no Fator R e enviada ao PGDAS-D"
        acoes={<>
          <div className="w-44"><input type="month" className="input" value={comp} onChange={(e) => setComp(e.target.value)} /></div>
          <Botao variante="secundario" icone={<Download className="h-4 w-4" />} onClick={() => baixar(`/api/esocial/planilha?competencia=${comp}`, `folha_${comp}.xlsx`)}>Baixar planilha</Botao>
          <input ref={arquivo} type="file" accept=".xlsx" hidden onChange={(e) => importar(e.target.files)} />
          <Botao icone={<Upload className="h-4 w-4" />} onClick={() => arquivo.current?.click()}>Importar planilha</Botao>
        </>}
      />

      {dados?.bloqueio_esocial && (
        <div className="mb-4 flex gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{dados.bloqueio_esocial}
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-72">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input className="input" style={{ paddingLeft: "2.25rem" }} placeholder="Buscar código, empresa ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </div>
        {!todas && empresa && <span className="text-xs text-slate-500">Mostrando só a empresa selecionada no topo. Escolha "Todas as empresas" para ver a lista completa.</span>}
        {dados && (
          <div className="ml-auto flex gap-6 text-sm">
            <span><span className="text-slate-500">Competência:</span> <b className="capitalize">{fmtComp(comp)}</b></span>
            <span><span className="text-slate-500">Total da folha:</span> <b>{brl(total)}</b></span>
            <span><span className="text-slate-500">Sem folha informada:</span> <b className={faltando ? "text-amber-600" : ""}>{faltando}</b></span>
            <span className="text-slate-500" title="O eSocial permite até 10 consultas por dia">Consultas hoje: <b className="text-slate-700">{dados.consultas_hoje}/{dados.limite_diario}</b></span>
          </div>
        )}
      </div>

      <Cartao>
        {linhas.length === 0 ? (
          <Vazio icone={<Users />} titulo="Nenhuma empresa" />
        ) : (
          <div className="-m-5 overflow-x-auto">
            <table className="tabela">
              <thead><tr><th>Código</th><th>Razão social</th><th>CNPJ</th><th className="text-right">Valor folha</th><th>Origem</th><th></th></tr></thead>
              <tbody>
                {linhas.map((l) => (
                  <tr key={l.empresa_id}>
                    <td className="font-mono text-xs">{l.codigo ?? "—"}</td>
                    <td><p className="max-w-80 truncate font-medium" title={l.razao_social}>{l.razao_social}</p>{l.fator_r && <p className="text-[11px] text-marca-600">Fator R</p>}</td>
                    <td className="whitespace-nowrap font-mono text-xs">{fmtCnpj(l.cnpj)}</td>
                    <td className="text-right">
                      <input className={`input ml-auto w-40 py-1 text-right ${l.folha === null ? "border-amber-300" : ""}`} type="number" step="0.01" min="0" placeholder="não informada"
                        value={valores[l.empresa_id] ?? ""} onChange={(e) => setValores({ ...valores, [l.empresa_id]: e.target.value })}
                        onBlur={() => salvar(l)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
                    </td>
                    <td>
                      {l.origem ? <Selo cor={ORIGEM[l.origem]?.[1] ?? "slate"}>{ORIGEM[l.origem]?.[0] ?? l.origem}</Selo> : <span className="text-xs text-slate-400">—</span>}
                      {l.atualizado_em && <p className="mt-0.5 text-[11px] text-slate-400">{new Date(l.atualizado_em).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</p>}
                    </td>
                    <td className="text-right">
                      <Botao variante="secundario" icone={<CloudDownload className="h-4 w-4" />} carregando={consultando === l.empresa_id}
                        disabled={!!dados?.bloqueio_esocial || (consultando !== null && consultando !== l.empresa_id)}
                        title="Busca no eSocial os totalizadores da folha (S-5011 e S-5013) com o certificado do escritório (procuração)"
                        onClick={() => consultar(l)}>Consultar e-social</Botao>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Cartao>
      <p className="mt-3 px-1 text-xs text-slate-400">Valor da folha = salários + pró-labore + 13º + FGTS do mês. Digite direto na tabela (Enter ou clique fora salva). Use 0 quando não houve folha.</p>

      <Modal aberto={!!erros} titulo="Linhas da planilha não importadas" onFechar={() => setErros(null)}>
        <ul className="max-h-80 list-disc space-y-1 overflow-y-auto pl-5 text-sm">{erros?.map((e) => <li key={e}>{e}</li>)}</ul>
      </Modal>
    </>
  );
}
