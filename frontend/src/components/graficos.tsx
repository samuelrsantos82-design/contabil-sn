// Gráficos leves em SVG/HTML, sem bibliotecas externas.
import { ReactNode, useEffect, useRef, useState } from "react";

/** Largura real do contêiner, para o texto do gráfico não crescer junto com o SVG. */
function useLargura(padrao = 640) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(padrao);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Cores categóricas em ordem fixa (nunca cicladas). */
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];

const curto = (v: number) =>
  Math.abs(v) >= 1e6 ? `${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi`
    : Math.abs(v) >= 1e3 ? `${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil`
      : v.toLocaleString("pt-BR", { maximumFractionDigits: 1 });

function escala(max: number) {
  // topo "redondo" e 4 linhas de grade
  if (max <= 0) return { topo: 1, passos: [0, 1] };
  const bruto = max / 4;
  const pot = 10 ** Math.floor(Math.log10(bruto));
  const passo = [1, 2, 2.5, 5, 10].map((m) => m * pot).find((p) => p >= bruto) ?? bruto;
  const topo = passo * Math.ceil(max / passo);
  return { topo, passos: Array.from({ length: Math.round(topo / passo) + 1 }, (_, i) => i * passo) };
}

function Dica({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  // x e y em % da área do gráfico
  return (
    <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs text-white shadow-lg"
      style={{ left: `${x}%`, top: `calc(${y}% - 8px)` }}>{children}</div>
  );
}

export type Ponto = { rotulo: string; valor: number; dica?: ReactNode; destaque?: boolean };

/** Colunas verticais de uma série (magnitude ao longo do tempo). */
export function Colunas({ dados, altura = 220, cor = "var(--color-marca-500)", formatar = curto, linhaRef }: {
  dados: Ponto[]; altura?: number; cor?: string; formatar?: (v: number) => string;
  linhaRef?: { valor: number; rotulo: string };
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useLargura();
  const esq = 48, base = altura - 24, topoY = 10;
  const max = Math.max(...dados.map((d) => d.valor), linhaRef?.valor ?? 0, 0);
  const { topo, passos } = escala(max);
  const y = (v: number) => base - (v / topo) * (base - topoY);
  const larg = (W - esq) / Math.max(1, dados.length);
  const barra = Math.min(36, larg * 0.62);
  return (
    <div ref={ref} className="relative">
      <svg viewBox={`0 0 ${W} ${altura}`} width={W} height={altura} className="block" role="img">
        {passos.map((p) => (
          <g key={p}>
            <line x1={esq} x2={W} y1={y(p)} y2={y(p)} stroke="#e2e8f0" strokeDasharray={p ? "3 4" : undefined} />
            <text x={esq - 8} y={y(p) + 4} textAnchor="end" className="fill-slate-400 text-[10px]">{formatar(p)}</text>
          </g>
        ))}
        {dados.map((d, i) => {
          const cx = esq + larg * i + larg / 2;
          const h = Math.max(0, base - y(d.valor));
          const r = Math.min(4, h / 2);
          return (
            <g key={d.rotulo} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={esq + larg * i} y={topoY} width={larg} height={base - topoY} fill="transparent" />
              {h > 0 && (
                <path d={`M${cx - barra / 2},${base} v${-(h - r)} q0,${-r} ${r},${-r} h${barra - 2 * r} q${r},0 ${r},${r} v${h - r} z`}
                  fill={cor} opacity={hover === null || hover === i ? (d.destaque === false ? 0.45 : 1) : 0.45} className="transition-opacity" />
              )}
              <text x={cx} y={altura - 6} textAnchor="middle" className="fill-slate-500 text-[10px]">{d.rotulo}</text>
            </g>
          );
        })}
        {linhaRef && (
          <g>
            <line x1={esq} x2={W} y1={y(linhaRef.valor)} y2={y(linhaRef.valor)} stroke="#0f172a" strokeWidth={1.5} strokeDasharray="6 4" />
            <text x={W - 4} y={y(linhaRef.valor) - 6} textAnchor="end" className="fill-slate-700 text-[11px] font-medium">{linhaRef.rotulo}</text>
          </g>
        )}
      </svg>
      {hover !== null && (
        <Dica x={((esq + larg * hover + larg / 2) / W) * 100} y={(y(dados[hover].valor) / altura) * 100}>
          {dados[hover].dica ?? <><b>{dados[hover].rotulo}</b> · {formatar(dados[hover].valor)}</>}
        </Dica>
      )}
    </div>
  );
}

/** Linha de uma série com pontos e cruz de leitura. */
export function Linha({ dados, altura = 200, cor = "#257de0", formatar = curto, linhaRef, inicio = 0 }: {
  dados: Ponto[]; altura?: number; cor?: string; formatar?: (v: number) => string;
  linhaRef?: { valor: number; rotulo: string };
  /** valor do pé do eixo (padrão 0); útil quando a série varia pouco */
  inicio?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useLargura();
  const esq = 48, dir = 24, base = altura - 24, topoY = 12;
  const valores = dados.map((d) => d.valor);
  const max = Math.max(...valores, linhaRef?.valor ?? 0, 0);
  const e = escala(max - inicio);
  const topo = e.topo + inicio, passos = e.passos.map((p) => p + inicio);
  const y = (v: number) => base - ((v - inicio) / (topo - inicio)) * (base - topoY);
  const passoX = (W - esq - dir) / Math.max(1, dados.length - 1);
  const x = (i: number) => esq + passoX * i;
  const caminho = dados.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.valor)}`).join(" ");
  return (
    <div ref={ref} className="relative">
      <svg viewBox={`0 0 ${W} ${altura}`} width={W} height={altura} className="block" role="img" onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id="area-linha" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={cor} stopOpacity="0.18" /><stop offset="100%" stopColor={cor} stopOpacity="0" />
          </linearGradient>
        </defs>
        {passos.map((p) => (
          <g key={p}>
            <line x1={esq} x2={W - dir} y1={y(p)} y2={y(p)} stroke="#e2e8f0" strokeDasharray={p ? "3 4" : undefined} />
            <text x={esq - 8} y={y(p) + 4} textAnchor="end" className="fill-slate-400 text-[10px]">{formatar(p)}</text>
          </g>
        ))}
        {linhaRef && (
          <g>
            <line x1={esq} x2={W - dir} y1={y(linhaRef.valor)} y2={y(linhaRef.valor)} stroke="#0f172a" strokeWidth={1.5} strokeDasharray="6 4" />
            <text x={W - dir} y={y(linhaRef.valor) - 6} textAnchor="end" className="fill-slate-700 text-[11px] font-medium">{linhaRef.rotulo}</text>
          </g>
        )}
        {dados.length > 1 && <path d={`${caminho} L${x(dados.length - 1)},${base} L${x(0)},${base} Z`} fill="url(#area-linha)" />}
        <path d={caminho} fill="none" stroke={cor} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={topoY} y2={base} stroke="#94a3b8" strokeWidth={1} />}
        {dados.map((d, i) => (
          <g key={d.rotulo}>
            <circle cx={x(i)} cy={y(d.valor)} r={hover === i ? 5 : 3.5} fill={d.destaque === false ? "#fff" : cor} stroke={d.destaque === false ? cor : "#fff"} strokeWidth={2} />
            <text x={x(i)} y={altura - 6} textAnchor="middle" className="fill-slate-500 text-[10px]">{d.rotulo}</text>
            <rect x={x(i) - passoX / 2} y={topoY} width={passoX} height={base - topoY} fill="transparent" onMouseEnter={() => setHover(i)} />
          </g>
        ))}
      </svg>
      {hover !== null && (
        <Dica x={(x(hover) / W) * 100} y={(y(dados[hover].valor) / altura) * 100}>
          {dados[hover].dica ?? <><b>{dados[hover].rotulo}</b> · {formatar(dados[hover].valor)}</>}
        </Dica>
      )}
    </div>
  );
}

/** Rosca com legenda e valores (participação de cada parte). */
export function Rosca({ partes, formatar, centro }: { partes: { rotulo: string; valor: number }[]; formatar: (v: number) => string; centro?: ReactNode }) {
  const [hover, setHover] = useState<number | null>(null);
  const total = partes.reduce((s, p) => s + p.valor, 0) || 1;
  const R = 54, esp = 16, C = 2 * Math.PI * R;
  let acum = 0;
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="relative h-40 w-40 shrink-0">
        <svg viewBox="0 0 140 140" className="h-full w-full -rotate-90">
          <circle cx="70" cy="70" r={R} fill="none" stroke="#f1f5f9" strokeWidth={esp} />
          {partes.map((p, i) => {
            const frac = p.valor / total;
            const comp = Math.max(0, frac * C - 2); // 2px de respiro entre as fatias
            const el = (
              <circle key={p.rotulo} cx="70" cy="70" r={R} fill="none" stroke={SERIES[i % SERIES.length]} strokeWidth={hover === i ? esp + 4 : esp}
                strokeDasharray={`${comp} ${C - comp}`} strokeDashoffset={-acum * C} className="transition-all"
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
            );
            acum += frac;
            return el;
          })}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          {hover !== null ? (
            <><span className="text-xs text-slate-500">{partes[hover].rotulo}</span><span className="text-sm font-semibold">{((partes[hover].valor / total) * 100).toFixed(1).replace(".", ",")}%</span></>
          ) : centro}
        </div>
      </div>
      <ul className="min-w-44 flex-1 space-y-1.5 text-sm">
        {partes.map((p, i) => (
          <li key={p.rotulo} className={`flex items-center gap-2 rounded-md px-1.5 py-0.5 ${hover === i ? "bg-slate-50" : ""}`}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: SERIES[i % SERIES.length] }} />
            <span className="text-slate-600">{p.rotulo}</span>
            <span className="ml-auto tabular-nums font-medium text-slate-800">{formatar(p.valor)}</span>
            <span className="w-12 text-right text-xs tabular-nums text-slate-400">{((p.valor / total) * 100).toFixed(1).replace(".", ",")}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Mapa de calor dia da semana x hora (tons de uma só cor, do claro ao escuro). */
export function MapaCalor({ matriz }: { matriz: number[][] }) {
  const dias = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
  const max = Math.max(1, ...matriz.flat());
  const [hover, setHover] = useState<[number, number] | null>(null);
  return (
    <div>
      <div className="grid gap-[3px]" style={{ gridTemplateColumns: "2.5rem repeat(24, minmax(0, 1fr))" }}>
        {matriz.map((linha, d) => (
          <div key={d} className="contents">
            <span className="pr-2 text-right text-[11px] leading-5 text-slate-500">{dias[d]}</span>
            {linha.map((v, h) => (
              <span key={h} className="relative h-5 rounded-[4px]"
                style={{ background: v ? `color-mix(in oklab, var(--color-marca-600) ${15 + (v / max) * 85}%, white)` : "#f1f5f9" }}
                onMouseEnter={() => setHover([d, h])} onMouseLeave={() => setHover(null)}>
                {hover && hover[0] === d && hover[1] === h && (
                  <span className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 -translate-x-1/2 whitespace-nowrap rounded-md bg-slate-900 px-2 py-1 text-[11px] text-white">
                    {dias[d]}, {h}h–{h + 1}h: <b>{v}</b> nota(s)
                  </span>
                )}
              </span>
            ))}
          </div>
        ))}
        <span />
        {Array.from({ length: 24 }, (_, h) => <span key={h} className="text-center text-[10px] text-slate-400">{h % 3 === 0 ? h : ""}</span>)}
      </div>
      <div className="mt-3 flex items-center justify-end gap-2 text-[11px] text-slate-500">
        menos
        {[0.15, 0.4, 0.65, 1].map((f) => <span key={f} className="h-3 w-5 rounded-[3px]" style={{ background: `color-mix(in oklab, var(--color-marca-600) ${f * 100}%, white)` }} />)}
        mais
      </div>
    </div>
  );
}

/** Barras horizontais de ranking (uma cor, rótulo e valor ao lado). */
export function Ranking({ itens, formatar }: { itens: { rotulo: string; sub?: string; valor: number; extra?: string }[]; formatar: (v: number) => string }) {
  const max = Math.max(1, ...itens.map((i) => i.valor));
  return (
    <ol className="space-y-3">
      {itens.map((it, i) => (
        <li key={it.rotulo + i}>
          <div className="mb-1 flex items-baseline gap-2 text-sm">
            <span className="w-5 text-xs font-semibold text-slate-400">{i + 1}</span>
            <span className="min-w-0 flex-1 truncate font-medium text-slate-700" title={it.rotulo}>{it.rotulo}</span>
            <span className="tabular-nums text-slate-800">{formatar(it.valor)}</span>
            {it.extra && <span className="w-12 text-right text-xs tabular-nums text-slate-400">{it.extra}</span>}
          </div>
          <div className="ml-7 h-1.5 overflow-hidden rounded-full bg-slate-100">
            <div className="h-full rounded-full bg-marca-500" style={{ width: `${(it.valor / max) * 100}%` }} />
          </div>
          {it.sub && <p className="ml-7 mt-0.5 text-[11px] text-slate-400">{it.sub}</p>}
        </li>
      ))}
    </ol>
  );
}

/** Anel de progresso (para um único percentual). */
export function Anel({ pct, tamanho = 64, espessura = 7, cor = "#fff", trilho = "rgba(255,255,255,.2)", children }: {
  pct: number; tamanho?: number; espessura?: number; cor?: string; trilho?: string; children?: ReactNode;
}) {
  const r = (tamanho - espessura) / 2, C = 2 * Math.PI * r;
  return (
    <div className="relative shrink-0" style={{ width: tamanho, height: tamanho }}>
      <svg width={tamanho} height={tamanho} className="-rotate-90">
        <circle cx={tamanho / 2} cy={tamanho / 2} r={r} fill="none" stroke={trilho} strokeWidth={espessura} />
        <circle cx={tamanho / 2} cy={tamanho / 2} r={r} fill="none" stroke={cor} strokeWidth={espessura} strokeLinecap="round"
          strokeDasharray={`${(Math.min(100, pct) / 100) * C} ${C}`} className="transition-all duration-700" />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center">{children}</div>
    </div>
  );
}
