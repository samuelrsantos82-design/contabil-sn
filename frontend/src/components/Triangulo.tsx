/** v0.17.5: triângulo de alerta dos radares (vermelho = multa por atraso; amarelo = malha). */
export function Triangulo({ cor, titulo, tamanho = 10 }: { cor: "vermelho" | "amarelo"; titulo?: string; tamanho?: number }) {
  const fill = cor === "vermelho" ? "#e11d48" : "#f59e0b";
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 10 9" aria-label={titulo} role="img" className="shrink-0">
      {titulo && <title>{titulo}</title>}
      <path d="M5 0.4 9.7 8.6H0.3Z" fill={fill} stroke={fill} strokeWidth="0.6" strokeLinejoin="round" />
    </svg>
  );
}
