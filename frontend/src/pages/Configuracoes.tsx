import { FormEvent, useEffect, useState } from "react";
import { api, Certificado, fmtCnpj } from "../api";
import { useApp } from "../contexto";
import { Botao, Cabecalho, Campo, Cartao, Selo, useAviso } from "../components/ui";

type CfgIntegra = { cnpj_contratante: string; certificado_id: number | null; modo_teste: boolean; credenciais_salvas: boolean };

export default function Configuracoes() {
  const { usuario } = useApp();
  return (
    <>
      <Cabecalho titulo="Configurações" />
      <div className="grid gap-6 lg:grid-cols-2">
        {usuario?.admin && <IntegraContador />}
        {usuario?.admin && <ConfigEsocial />}
        {usuario?.admin && <Analista />}
        {usuario?.login !== false && <TrocarSenha />}
        <Atualizacao />
      </div>
    </>
  );
}

function IntegraContador() {
  const avisar = useAviso();
  const [certs, setCerts] = useState<Certificado[]>([]);
  const [cfg, setCfg] = useState<CfgIntegra>({ cnpj_contratante: "", certificado_id: null, modo_teste: true, credenciais_salvas: false });
  const [key, setKey] = useState("");
  const [secret, setSecret] = useState("");
  const [testando, setTestando] = useState(false);

  const testar = async () => {
    setTestando(true);
    try {
      const r = await api.post<{ modo_teste: boolean }>("/api/sistema/integra-contador/testar");
      avisar("ok", r.modo_teste ? "Modo demonstração: conexão OK (dados fictícios)." : "SERPRO aceitou as credenciais e o certificado. Tudo certo!");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    } finally {
      setTestando(false);
    }
  };

  useEffect(() => {
    api.get<Certificado[]>("/api/certificados").then(setCerts);
    api.get<CfgIntegra | null>("/api/sistema/integra-contador").then((c) => c && setCfg(c));
  }, []);

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const r = await api.put<CfgIntegra>("/api/sistema/integra-contador", { ...cfg, consumer_key: key || null, consumer_secret: secret || null });
      setCfg(r); setKey(""); setSecret("");
      avisar("ok", "Configuração do Integra Contador salva");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };

  return (
    <Cartao titulo="Escritório e Integra Contador (SERPRO)" acoes={cfg.credenciais_salvas ? <Selo cor="verde">credenciais salvas</Selo> : <Selo cor="amarelo">não configurado</Selo>}>
      <form onSubmit={salvar} className="space-y-4">
        <Campo rotulo="CNPJ do contratante (escritório)"><input className="input" value={fmtCnpj(cfg.cnpj_contratante.replace(/\D/g, "")) || cfg.cnpj_contratante} onChange={(e) => setCfg({ ...cfg, cnpj_contratante: e.target.value })} required /></Campo>
        <div className="grid grid-cols-2 gap-3">
          <Campo rotulo="Consumer Key" dica={cfg.credenciais_salvas ? "Deixe em branco para manter" : "Fornecida pela Loja SERPRO"}><input className="input" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" /></Campo>
          <Campo rotulo="Consumer Secret" dica={cfg.credenciais_salvas ? "Deixe em branco para manter" : undefined}><input type="password" className="input" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" /></Campo>
        </div>
        <Campo rotulo="Certificado e-CNPJ do escritório" dica="Usado no Integra Contador e para buscar as NFS-e dos clientes por procuração">
          <select className="input" value={cfg.certificado_id ?? ""} onChange={(e) => setCfg({ ...cfg, certificado_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">— selecione —</option>
            {certs.map((c) => <option key={c.id} value={c.id}>{c.descricao} ({fmtCnpj(c.documento)})</option>)}
          </select>
        </Campo>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={cfg.modo_teste} onChange={(e) => setCfg({ ...cfg, modo_teste: e.target.checked })} />
          <span>Modo demonstração<span className="block text-xs text-slate-500">Usa o ambiente de testes do SERPRO, com dados fictícios e sem custo. Desmarque para usar de verdade.</span></span>
        </label>
        <div className="flex justify-end gap-2">
          <Botao type="button" variante="secundario" carregando={testando} onClick={testar} disabled={!cfg.credenciais_salvas && !cfg.modo_teste}
            title="Testa só o login no SERPRO, sem custo de consulta. Salve antes de testar.">Testar credenciais</Botao>
          <Botao type="submit">Salvar</Botao>
        </div>
      </form>
    </Cartao>
  );
}

type CfgEsocial = {
  ambiente: number; ambiente_nome: string; certificado_id: number | null; certificado: string | null;
  transmissor: string | null; transmissor_nome: string | null; certificado_validade: string | null; usar_cert_empresa: boolean;
};

/** v0.15.0: envio dos eventos ao e-Social pelo webservice. */
function ConfigEsocial() {
  const avisar = useAviso();
  const [certs, setCerts] = useState<Certificado[]>([]);
  const [cfg, setCfg] = useState<CfgEsocial | null>(null);

  useEffect(() => {
    api.get<Certificado[]>("/api/certificados").then(setCerts);
    api.get<CfgEsocial>("/api/trabalhista/esocial-config").then(setCfg);
  }, []);

  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    if (!cfg) return;
    try {
      setCfg(await api.put<CfgEsocial>("/api/trabalhista/esocial-config", cfg));
      avisar("ok", "Configuração do e-Social salva");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };
  if (!cfg) return null;
  const cert = certs.find((c) => c.id === cfg.certificado_id);
  const vencido = cert ? new Date(cert.validade) < new Date() : false;

  return (
    <Cartao titulo="e-Social (envio por webservice)" acoes={cfg.ambiente === 1 ? <Selo cor="verde">Produção</Selo> : <Selo cor="amarelo">Produção restrita</Selo>}>
      <form onSubmit={salvar} className="space-y-4">
        <Campo rotulo="Ambiente" dica="Produção restrita é o ambiente de testes do e-Social: os eventos não valem. Vai no tpAmb de cada evento.">
          <select className="input" value={cfg.ambiente} onChange={(e) => setCfg({ ...cfg, ambiente: Number(e.target.value) })}>
            <option value={1}>1 - Produção (envio oficial)</option>
            <option value={2}>2 - Produção restrita (testes)</option>
          </select>
        </Campo>
        <Campo rotulo="Certificado do transmissor (escritório)" dica="e-CNPJ A1 do escritório, com procuração eletrônica de cada cliente para o e-Social. Sem escolha, usa o do Integra Contador.">
          <select className="input" value={cfg.certificado_id ?? ""} onChange={(e) => setCfg({ ...cfg, certificado_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">— o mesmo do Integra Contador —</option>
            {certs.map((c) => <option key={c.id} value={c.id}>{c.descricao} ({fmtCnpj(c.documento)})</option>)}
          </select>
        </Campo>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={cfg.usar_cert_empresa} onChange={(e) => setCfg({ ...cfg, usar_cert_empresa: e.target.checked })} />
          <span>Usar o certificado da própria empresa quando ela tiver<span className="block text-xs text-slate-500">Assim a empresa transmite em nome próprio e não precisa de procuração.</span></span>
        </label>
        <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-600">
          <p><b>Transmissor (ideTransmissor):</b> {cfg.transmissor ? <>{fmtCnpj(cfg.transmissor)} - {cfg.transmissor_nome}</> : <span className="text-rose-600">nenhum certificado escolhido</span>}{vencido && <span className="ml-1 text-rose-600">(vencido)</span>}</p>
          <p className="mt-1.5 font-semibold text-slate-700">O que precisa para enviar:</p>
          <ul className="ml-4 list-disc space-y-0.5">
            <li>Certificado digital A1 (e-CNPJ) válido: conecta (mTLS), assina cada evento e identifica o transmissor.</li>
            <li>Procuração eletrônica de cada cliente para o escritório com acesso ao e-Social (e-CAC), se transmitir com o certificado do escritório.</li>
            <li>Empresa › aba e-Social: início da validade, classificação tributária, CNAE preponderante, RAT e FAP (S-1000 e S-1005).</li>
            <li>Trabalhista › Rubricas e Lotação Tributária (S-1010 e S-1020).</li>
            <li>Sócios com pró-labore: CPF, nascimento, sexo, raça/cor, endereço, categoria e data de início (S-2300).</li>
            <li>Pró-labore do mês gerado em Cadastro Pró-labore (S-1200, S-1210 e S-1299).</li>
          </ul>
        </div>
        <div className="flex justify-end"><Botao type="submit">Salvar</Botao></div>
      </form>
    </Cartao>
  );
}

function TrocarSenha() {
  const avisar = useAviso();
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const salvar = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/api/auth/trocar-senha", { senha_atual: atual, nova_senha: nova });
      avisar("ok", "Senha alterada");
      setAtual(""); setNova("");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };
  return (
    <Cartao titulo="Minha senha">
      <form onSubmit={salvar} className="space-y-4">
        <Campo rotulo="Senha atual"><input type="password" className="input" value={atual} onChange={(e) => setAtual(e.target.value)} required /></Campo>
        <Campo rotulo="Nova senha" dica="Mínimo de 8 caracteres"><input type="password" className="input" value={nova} onChange={(e) => setNova(e.target.value)} required minLength={8} /></Campo>
        <div className="flex justify-end"><Botao type="submit">Alterar senha</Botao></div>
      </form>
    </Cartao>
  );
}

function Atualizacao() {
  const [info, setInfo] = useState<any>(null);
  const [verificando, setVerificando] = useState(false);
  const verificar = async () => {
    setVerificando(true);
    setInfo(await api.get("/api/sistema/atualizacao").finally(() => setVerificando(false)));
  };
  useEffect(() => { verificar(); }, []);
  return (
    <Cartao titulo="Atualizações">
      {info && (
        <div className="space-y-3 text-sm">
          <p>Versão instalada: <b>{info.versao_atual}</b></p>
          {info.disponivel ? (
            <div className="rounded-lg bg-marca-50 p-3">
              <p className="font-medium text-marca-800">Nova versão {info.versao_nova} disponível</p>
              <a href={info.download} target="_blank" className="mt-2 inline-block"><Botao>Baixar e instalar</Botao></a>
              <p className="mt-2 text-xs text-marca-700">Seus dados são mantidos: basta executar o instalador.</p>
            </div>
          ) : <p className="text-slate-500">{info.motivo ?? "Você está na versão mais recente."}</p>}
        </div>
      )}
      <Botao variante="secundario" className="mt-4" carregando={verificando} onClick={verificar}>Verificar agora</Botao>
    </Cartao>
  );
}

function Analista() {
  const avisar = useAviso();
  const [cfg, setCfg] = useState<{ configurado: boolean; final: string | null; modelo: string; modelo_padrao: string } | null>(null);
  const [chave, setChave] = useState("");
  const [modelo, setModelo] = useState("");
  useEffect(() => { api.get<any>("/api/sistema/analista").then((c) => { setCfg(c); setModelo(c.modelo); }); }, []);
  const salvar = async (remover = false) => {
    try {
      const c = await api.put<any>("/api/sistema/analista", remover ? { remover: true } : { api_key: chave || null, modelo });
      setCfg(c); setModelo(c.modelo); setChave("");
      avisar("ok", remover ? "Chave removida" : "Configuração salva");
    } catch (ex) {
      avisar("erro", (ex as Error).message);
    }
  };
  return (
    <Cartao titulo="Analista (IA) - Google Gemini" acoes={cfg?.configurado ? <Selo cor="verde">chave ...{cfg.final}</Selo> : <Selo cor="amarelo">não configurado</Selo>}>
      <div className="mb-4 space-y-2 text-sm text-slate-500">
        <p>O Analista classifica os CNAEs (anexo, Fator R e vedações) usando o Google Gemini, na <b>cota gratuita</b>. Para criar a chave:</p>
        <ol className="list-decimal space-y-0.5 pl-5">
          <li>Abra o <a className="text-marca-700 underline" href="https://aistudio.google.com/apikey" target="_blank">Google AI Studio</a> e entre com sua conta Google</li>
          <li>Clique em <b>Create API key</b> (ou "Criar chave de API")</li>
          <li>Copie a chave (começa com <code>AIza</code>) e cole abaixo</li>
        </ol>
        <p className="text-xs text-slate-400">Na cota gratuita o Google pode usar os dados enviados para melhorar seus produtos. O Analista envia apenas códigos e descrições públicas de CNAE.</p>
      </div>
      <Campo rotulo="Chave da API do Gemini" dica="Guardada criptografada neste computador">
        <input type="password" className="input" value={chave} onChange={(e) => setChave(e.target.value)} placeholder={cfg?.configurado ? "Deixe em branco para manter" : "AIza..."} autoComplete="off" />
      </Campo>
      <div className="mt-3">
        <Campo rotulo="Modelo" dica={`Padrão: ${cfg?.modelo_padrao ?? ""}. Só mude se o Google descontinuar o modelo.`}>
          <input className="input" value={modelo} onChange={(e) => setModelo(e.target.value)} />
        </Campo>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        {cfg?.configurado && <Botao variante="fantasma" onClick={() => salvar(true)}>Remover chave</Botao>}
        <Botao onClick={() => salvar()}>Salvar</Botao>
      </div>
    </Cartao>
  );
}
