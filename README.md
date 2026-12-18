# Contábil SN

Sistema para escritórios contábeis que atendem empresas do **Simples Nacional**:

- **Esteira de entregas**: painel em colunas mostrando em que etapa cada empresa está na competência (aguardando notas → notas importadas → apurado → transmitido → DAS gerado), com vencimento do DAS e pendências.
- **Importação de NFS-e** direto do **Portal Nacional da NFS-e** (API de Distribuição do ADN), com o certificado A1 de cada empresa. Também aceita XML/ZIP enviados manualmente e **lançamento manual** colando linhas do Excel (Número da NF, Data de emissão, CNPJ do tomador, Serviço e Valor), com validação de cada linha antes de importar.
- **Apuração do Simples Nacional**: prévia calculada no sistema (RBT12, faixa, alíquota efetiva, repartição dos tributos, ISS retido, Fator R) e cálculo/transmissão oficial do **PGDAS-D** e geração do **DAS** via **Integra Contador (SERPRO)**.
  - Tela de apuração com abas por anexo, blocos de Receitas, Faturamento (RBT12 e RBA) e DAS com o percentual de cada tributo sobre a receita, e **Painel de auditoria** (certificado, faturamento, Anexo V (vermelho para validar quando a apuração cai no Anexo V), inconsistências e quebra de sequência de notas, guia vencida, distorção de alíquota, Fator R e ISS retido).
  - **Etapas da competência** (v0.15.0): quando uma etapa dá erro (apurar, fechar, conferir no PGDAS-D, transmitir, gerar DAS), a mensagem fica registrada na própria etapa, em vermelho, com data e hora, até a etapa dar certo.
  - **Fechar/abrir apuração** (congela valores e notas), ciência obrigatória da quebra de sequência antes de transmitir, **Relatório de conferência** em Excel (tributação nota a nota) e impressão do painel.
  - **Faturamento 12 M**: declaração de faturamento dos últimos 12 meses em PDF (RBT12), com dados da empresa, local e data, e assinaturas do representante legal e do contador.
  - **Apuração em lote** (Todas as empresas): filtros por situação, seleção de empresas e operação em lote (calcular e salvar, fechar, abrir).
- **Radar PGDAS** (Tributário, v0.14.0): uma linha por empresa com Código, Razão social, CNPJ e os meses **JAN a DEZ** do ano. Bolinha **verde** = declaração transmitida (documentos para baixar), **cinza** = sem documentos, traço = antes da Competência início. Clique na bolinha para ver o Log (transmissão, nº da declaração e do DAS, DAS pago) e abrir **Recibo**, **Declaração**, **Extrato** e **DAS**. Consulta por código, razão social e CNPJ, seleção de empresas, **Consultar na Receita** e **Baixar** em lote (todos os meses transmitidos ou um mês; DAS, Recibo, Extrato e Declaração) num ZIP com uma pasta. Os PDFs ficam guardados para não consultar o SERPRO de novo.
- **Transmitir/Gerar DAS** (v0.14.0): na Apuração, uma ação só transmite a declaração e já baixa o DAS. O DAS **não é emitido duas vezes**: cada GERARDAS12 cria uma linha nova no PGDAS-D/e-CAC, então o sistema reaproveita o DAS guardado (só gera outro depois do vencimento), bloqueia dois pedidos simultâneos da mesma empresa e competência e, se a Receita não responder (504, estado indeterminado), só gera de novo com confirmação. As chamadas levam o `X-Request-Tag` (contratante, contribuinte e serviço), que aparece no relatório de consumo do SERPRO.
- **DEFIS** (Tributário, v0.14.0): declaração anual do Simples pelo Integra Contador (TRANSDECLARACAO141, CONSDECLARACAO142, CONSULTIMADECREC143 e CONSDECREC144). Lista por ano-calendário com a situação de cada empresa e tela em abas (Geral, Empresa, Sócios, Estabelecimentos, Não optante) com todos os campos da API, pré-preenchida com sócios e participação (Quadro Societário), pró-labore e IRRF do ano, ISS retido por município (NFS-e, código TOM da Receita) e inatividade. Validação das regras da Receita antes de transmitir (participação = 100%, total de entradas, 2 casas decimais, municípios), recibo e declaração em PDF, consulta das DEFIS já entregues e retificação (transmitir o mesmo ano de novo).
- **Empresas**: cadastro em abas, com Código e CNPJ como chave e o botão Buscar preenchendo tudo pela base pública da Receita ([OpenCNPJ](https://opencnpj.org)).
  - **Empresa**: razão social, nome fantasia, natureza jurídica, início das atividades, endereço completo, telefone, e-mail, contador responsável (se houver só um cadastrado, ele vem por padrão), **Competência início** (mês/ano, obrigatória em empresa nova) e situação (Ativo/Inativo).
  - **Atividades**: CNAEs com Fator R e anexo, e o anexo padrão automático (segue o CNAE principal, a menos que seja fixado à mão).
  - **Quadro Societário**: capital social total e sócios (CPF, nome, responsável legal, valor das cotas e participação % calculada). Só pode haver um responsável legal, e a soma das cotas tem de fechar com o capital social. O responsável legal é quem assina a declaração de faturamento.
  - **Observação**: texto livre.
  - Importação e exportação em Excel (a importação exige Código, CNPJ e, para empresas novas, a Competência início).
- **Contadores**: cadastro com código, nome, CPF e CRC, usado nas declarações.
- **CNAE**: base oficial de subclasses do IBGE com a classificação para o Simples (permitido, vedado ou ambíguo; anexo; Fator R). O botão **Analista** sugere a classificação com IA (Google Gemini, cota gratuita) e tudo pode ser alterado à mão. O anexo padrão de cada empresa segue o CNAE principal, a menos que seja fixado manualmente.
- **Central de alertas**: avisos antecipados por competência, com gravidade (crítico, atenção, informativo): DAS perto do vencimento sem guia, RBT12 perto ou acima do sublimite e do limite, Fator R perto de 28%, folha não informada, CNAE impeditivo ou ambíguo, quebra de sequência de NFS-e, certificado vencido ou vencendo, erro na busca de notas e variação da alíquota efetiva.
- **Relatório analítico** por empresa (12 meses): evolução da receita e do DAS, alíquota efetiva mês a mês, distribuição por tributo, principais tomadores, entradas x saídas e mapa de calor de emissão de notas. Imprime em PDF.
- **Simulador do Fator R**: compara o DAS no Anexo III e no V, mostra quanto de folha falta para chegar a 28% e projeta os próximos 12 meses conforme o aumento de folha e a receita simulados.
- **Trabalhista / e-Social (v0.13.0)**: sócios com pró-labore e os eventos do e-Social (leiaute S-1.3).
  - **Quadro Societário**: no sócio, "Tem pró-labore?" (Sim/Não) ao lado do Responsável legal, com valor, início, categoria (723), dependentes de IR, CBO e cargo, e os dados pessoais do S-2300 (sexo, nacionalidade, país de nascimento, município IBGE, contato, deficiência).
  - **Empresa › aba e-Social**: dados do S-1000 (início da validade, classificação tributária, desoneração, ME/EPP...) e do S-1005 (CNAE preponderante, RAT e FAP).
  - **Cadastro Pró-labore** (v0.17.0): dados do pró-labore de cada sócio com "Tem pró-labore?" = Sim no Quadro Societário (valor, início, categoria, dependentes de IR, matrícula, CBO e cargo), coluna **Status S-2300** (aceito, enviado, rejeitado, cadastro incompleto, não enviado) e envio do S-2300 das empresas selecionadas. No Quadro Societário ficou só a pergunta Sim/Não. **Alteração Pró-labore**: reservado.
  - **Cálculo Folha** (v0.17.0): folha mensal do pró-labore com os filtros de competência e empresa do topo; só aparecem os sócios cuja competência é igual ou posterior ao Início do pró-labore. Tabela com pró-labore, INSS, IRRF e líquido, **Calcular folha**, **Enviar eventos** (remuneração e pagamento, fechamento S-1299 e, opcional, transmitir a DCTFWeb; se a remuneração ainda está em processamento, o fechamento fica agendado e sai em Consultar retornos), resultado por empresa e etapa, status S-1200/S-1210/S-1299/DCTF-WEB, PDFs do **holerite** (duas vias por página A4), **Recibo** e **DARF** da DCTFWeb (Integra Contador: CONSRECIBO32 e GERARGUIA31; o DARF é emitido uma vez e fica salvo) e **Baixar PDFs** em lote: várias empresas vêm numa mesma pasta (ZIP).
- **Filtro de empresas** (v0.17.1): no menu lateral, acima da competência, escolhe todas ou algumas empresas. Fica salvo e vale para todas as telas com filtro de competência e empresa (Painel, Radar PGDAS, Radar e-Social, Cálculo Folha, Apuração, Notas e demais). Com uma só empresa marcada, as telas de uma empresa (Fator R, Eventos e-Social, Notas) abrem nela.
- **S-2300** (v0.17.1): passa a levar o estabelecimento (localTrabGeral, CNPJ da empresa) e o cargo, obrigatórios para as categorias 721, 722 e 723 com início desde 22/01/2024 (erro 8 do e-Social).
- **Datas de pagamento** (v0.17.2): no Cadastro Pró-labore, cada sócio tem **Data Pagamento Pró-labore** e **Data Pagamento Lucros**: último dia da competência do cálculo (padrão) ou 5º dia útil do mês seguinte (sábado conta; domingo e feriado nacional não). O Cálculo Folha usa a regra do sócio quando a data de pagamento fica vazia; a data vai para o S-1210 (no mês do pagamento) e para o holerite.
- **Alteração Pró-labore** (v0.17.3): novo valor do pró-labore a partir de uma data, para um sócio (lápis) ou em lote (marque sócios de várias empresas; filtro "Pró-labore de ... até ..."), com envio do **S-2306** ao e-Social e coluna de status. Os meses anteriores à data continuam com o valor antigo no cálculo. **Rubricas** e **Lotação Tributária** ganharam a coluna **Status e-Social** (S-1010 e S-1020). O detalhe do S-2300 mostra a versão que gerou o XML, baixa o XML enviado e permite reenviar.
- **Pró-labore e CPP no RBT12** (v0.17.4): na Apuração Simples, a tabela do RBT12 mostra **Pró-labore**, **CPP** e **Folha (Fator R)** = pró-labore + CPP. O botão **Importar dados** atualiza só o mês da apuração: pró-labore do Cálculo Folha (apenas sócios com S-1200 aceito) e a CPP calculada no DAS do mês (apuração salva ou prévia). Meses anteriores não mudam.
- **Multa e malha nos radares** (v0.17.5): no Radar PGDAS (agora o primeiro item de Tributário), triângulo vermelho abaixo da bolinha = declaração entregue depois do prazo (dia 20 do mês seguinte; regras da MAED para entregas a partir de 2026) e triângulo amarelo = declaração em malha (Retida, Intimada ou Rejeitada, lido no CONSDECLARACAO13). No Radar e-Social, triângulo vermelho na DCTF-WEB = transmitida depois do dia 15 (dia útil anterior quando não há expediente). Correção: a lista de folhas só vai ao PGDAS-D quando há atividade sujeita ao Fator R (empresa com Fator R ou receita no Anexo V).
- **Tabela cTribNac da NFS-e** (v0.19.1): novo menu Cadastros › cTribNac da NFS-e com os códigos de tributação nacional e a descrição oficial (Anexo B do Sistema Nacional NFS-e), já cadastrada e atualizável pela planilha oficial (Excel ou CSV). O cadastro de serviços e a tela de Notas Fiscais passam a mostrar a descrição oficial pelo código, no lugar do texto digitado na NFS-e (que fica no detalhe ao passar o mouse).
- **Analista de IA nos Serviços** (v0.18.2): em Tributário › Serviço, o botão "Analista de IA" pede ao Gemini a sugestão de anexo e Fator R dos serviços sem anexo (pelo código de tributação nacional e pela descrição), com a justificativa e um aviso quando a confiança é baixa. É só sugestão: o anexo muda quando você clica em "usar", "Aplicar sugestões" ou "Usar sugestão" no cadastro do serviço.
- **Transmissão e esteira** (v0.18.1): quando o PGDAS-D responde erro 500 (ou não responde) na transmissão, o sistema confere na Receita se a declaração foi entregue e, se foi, marca como transmitida; o card Transmitir ganhou "Confirmar entrega na Receita" para erros antigos. A etapa 3 da esteira virou obrigatória: "Conferir PGDAS / Importar Folha" (importa pró-labore e CPP do mês e calcula no PGDAS-D). Declaração com valor 0,00 não tem DAS: o card Gerar DAS fica em atenção (amarelo) com "Sem DAS a pagar", sem erro.
- **Resetar a apuração** (v0.20.3): em Apuração Simples › Outras ações, **Resetar** volta a competência para Calcular e salvar (desfaz fechamento, conferência, transmissão e erros guardados no sistema, sem mexer na Receita). Antes, mostra como a apuração ficou marcada como transmitida e consulta a Receita: se lá existe declaração, a próxima transmissão sai como retificadora; se não existe, o recibo, a declaração e o DAS guardados também saem.
- **Holerite clean** (v0.20.1): o recibo do pró-labore ficou só em tons de cinza, com o título "RECIBO DE PAGAMENTO" maior, a Data de Admissão no cabeçalho, "Contribuinte" no lugar de "Sócio" e a tabela de verbas com linhas suaves e fundo alternado.
- **Agendador da Apuração automática** (v0.20.2): o horário agendado roda mesmo que a rotina já tenha sido executada à mão no mesmo dia ("Executar agora" não conta mais como a execução agendada) e passa por todas as empresas, inclusive as paradas. O agendador confere as rotinas logo ao abrir o sistema e depois a cada minuto; a tela mostra se ele está ligado e quando conferiu por último. Na busca de notas, o aviso E2220 do Portal Nacional (nenhum documento novo a partir do NSU) passa a ser tratado como "sem notas novas", e não como erro, também na importação manual. Se a busca no Portal falhar por outro motivo e a empresa já tiver notas da competência em Notas fiscais, a rotina segue com elas e registra um aviso.
- **Apuração automática** (Tributário, v0.20.0): rotinas agendadas (dia do mês e horário) que fazem sozinhas a esteira da Apuração Simples de todas ou algumas empresas: Buscar notas, Calcular e salvar, **Auditoria 1**, Fechar, Conferir PGDAS / Importar Folha, **Auditoria 2**, Transmitir e Gerar DAS. Nos dois portões a rotina lê o Painel de auditoria: item vermelho sempre para a empresa; item amarelo segue a regra escolhida na rotina (Parar ou Seguir, com sugestão pronta). Antes de transmitir, o PGDAS x Sistema precisa estar verde. Três modos, para ir ganhando confiança: **Só conferir** (padrão: vai até Conferir PGDAS e não entrega nada), **Transmitir com minha aprovação** (aprova a transmissão de todas as prontas com um clique) e **Sozinha até o DAS**. A rotina nunca dá ciência de quebra de sequência, nunca transmite retificadora e não gera DAS duplicado. Erro técnico (SERPRO ou Portal fora do ar) tenta de novo em 30 minutos, até 3 vezes; erro de regra espera o usuário. Tela da execução com uma coluna por etapa, **Liberar** item conferido (ex.: Anexo V, fica registrado quem liberou), **Reexecutar**, **Fazer à mão**, registro do robô, **Testar** (Auditoria 1 sem gravar nada), aviso na Apuração da empresa e alerta crítico na Central de alertas. A "Rotina mensal" (dia 5, 07:00, Só conferir) já vem criada e pausada para revisar e ativar. O sistema precisa estar aberto no horário; se estava desligado, executa ao abrir (até o dia limite).
- **Serviços e tributação por anexo do serviço** (v0.18.0): novo menu Tributário › Serviço, com cadastro manual e automático (ao importar o XML das notas), pelo código de tributação nacional (cTribNac), com o Anexo do Simples (I a V) e o Fator R (sim ou não). Em Empresas › Atividades, o quadro "Tributação Simples Nacional" tem duas opções (uma ou outra): Anexo padrão automático (como antes) ou Tributar conforme anexo do serviço. A apuração e a coluna Anexo do Simples das Notas Fiscais seguem a opção da empresa; serviço sem anexo usa o anexo padrão e gera aviso. Quem fica no padrão automático não tem nenhuma mudança no cálculo.
- **DEFIS** (v0.17.8): o ano-calendário é escolhido por botões dos últimos 6 anos. Verde = DEFIS entregue por todas as empresas do filtro naquele ano; cinza = falta entregar. Cada botão mostra quantas foram entregues (ex.: 2/6).
- **Usabilidade** (v0.17.7): o filtro de empresas e a competência ficam só no alto da tela e valem para todas as telas até você trocar (o último escolhido fica salvo). Radar PGDAS e Radar e-Social têm o próprio filtro de empresas (Todas por padrão), antes do ano ou da competência. Na Apuração Simples, as ações viraram uma esteira de cards na ordem (Calcular e salvar, Fechar apuração, Conferir no PGDAS-D, Transmitir declaração, Gerar DAS); cada card fica cinza e bloqueado até a etapa obrigatória anterior ser feita.
- **Notas Fiscais** (v0.17.6): filtro por data início e data fim (data de emissão, no lugar da competência), botão **Exportar** (Excel da tabela), botão **Lote** (ZIP com o XML das notas da tela, uma pasta por empresa) e, em cada nota, **XML** ou **PDF** (espelho gerado pelo sistema). A coluna "Anexo do Simples" é o anexo usado no DAS da nota.
  - **Rubricas** (S-1010, tabela do escritório com as rubricas do pró-labore já criadas), **Lotação Tributária** (S-1020, FPAS 515/terceiros 0115 por padrão) e **Eventos e-Social**: pendências de cada evento, XML de S-1000, S-1005, S-1010, S-1020, S-2300, S-1200, S-1210 e S-1299 validados contra os esquemas oficiais e assinados com o certificado, ZIP na ordem de envio.
  - **Importar do e-Social**: XML/ZIP de eventos (S-1000, S-1005, S-1010, S-1020, S-2300) copia os cadastros para o sistema; "Buscar no e-Social" usa o download cirúrgico (S-1005, S-1010, S-1020). 
  - **Envio pelo webservice (v0.15.0)**: em Eventos e-Social › **Acompanhamento do envio**, três quadros com o status de cada empresa: **Fase 1 · S-1000 - Eventos** (S-1000, depois S-1005, S-1010 e S-1020), **Fase 2 · S-2000 - Eventos** (S-2300) e **Fase 3 · Eventos Periódicos** (S-1200 e S-1210, depois S-1299). O sistema assina e envia o lote (EnviarLoteEventos, até 50 eventos, grupo 1/2/3), consulta o retorno (ConsultarLoteEventos) e mostra recibo ou erro com código e descrição de cada ocorrência. Uma fase só libera depois da anterior concluída; um evento rejeitado é corrigido e reenviado.
  - **Configurações › e-Social**: ambiente (1 Produção ou 2 Produção restrita, que vai no tpAmb dos eventos), certificado do transmissor (e-CNPJ do escritório com procuração eletrônica de cada cliente para o e-Social) e opção de usar o certificado da própria empresa.
- **Radar e-Social** (Trabalhista, v0.16.0, antigo menu e-Social): painel mensal no estilo do Radar PGDAS, uma linha por empresa com as colunas **S-1200 Remuneração**, **S-1210 Pagamento**, **S-1299 Fechamento** e **DCTF-WEB**. Bolinha verde = aceito/transmitida, azul = enviado, vermelha = rejeitado (clique para ver o erro e as ocorrências), amarela = DCTFWeb em andamento ou prazo do fechamento vencido (dia 15 do mês seguinte), cinza = não enviado, traço = sem evento. Seleção de empresas, **Consultar retornos** e **Fechar e-Social**. A antiga tela de folha por competência ficou na aba **Folha (Fator R)**.
  - **Fechamento S-1299**: o S-1299 saiu da Fase 3 automática e é pedido no Radar. Só fecha quando: a competência não é futura, o S-1000 está aceito, o pró-labore do mês foi gerado (se há sócio com pró-labore) e todos os S-1200 e S-1210 da competência foram aceitos; não fecha de novo uma competência fechada ou aguardando retorno. Sem remuneração nem pagamento, fecha sem movimento.
  - **Transmitir a DCTFWeb** (opcional, marcável): o S-1299 vai com `transDCTFWeb = S` e a Receita transmite a DCTFWeb assim que o e-Social aceitar. Desmarcado, a DCTFWeb fica em andamento. No MEI (classificação 04) vai sempre, porque o leiaute exige.
- **Tabelas de Cálculo** (Trabalhista, v0.16.0): tabelas de **INSS** (salário mínimo, teto, alíquota do contribuinte individual e faixas progressivas) e de **Imposto de Renda Pessoa Física** (faixas, parcela a deduzir, dedução por dependente, desconto simplificado e a redução da Lei 15.270/2025) por vigência. O pró-labore usa a tabela vigente na competência. Já vêm cadastradas as de 2025 e 2026. Regras: uma por vigência, faixas e alíquotas crescentes, INSS da 1ª faixa no salário mínimo até o teto, IRRF com 1ª faixa isenta, última sem limite e parcela a deduzir coerente; não apaga a última tabela.
- **Competência principal** no menu lateral (abaixo do Buscar): fica salva até escolher outra e todas as telas com competência seguem ela. Em **Alertas, Notas Fiscais, Apuração, Trabalhista (eSocial) e Balancete** a competência fica em destaque no alto, ao lado do filtro de empresas; trocar ali vale só para aquela tela (aparece "Só nesta tela" com o botão para voltar à principal).
- **Competência início** da empresa (antigo "Cliente desde"): em todas as telas com competência (Painel, Alertas, Notas Fiscais, Apuração, Apuração em lote, Radar PGDAS, e-Social, Fator R e Relatório) só aparecem as empresas que já eram clientes naquela competência, ou seja, com Competência início igual ou anterior. Empresas sem Competência início (cadastradas antes da v0.12.0 sem "Cliente desde") aparecem em todas as competências. Na importação por Excel a coluna Competência início é obrigatória para empresas novas.
- **Consumo API** (Sistemas): cada chamada ao Integra Contador é registrada (empresa, serviço, data e resultado). Tabela por categoria (consulta, emissão e declaração) com a faixa atingida, por empresa, por serviço e dos últimos 6 meses, valor estimado pela tabela de preços do SERPRO (editável), simulador de valores e planilha Excel.
- Busca rápida (**Ctrl+K**) de telas e empresas e seletor de empresa com busca.
- Cadastro de usuários (administrador e operador) e certificados (guardados criptografados). As NFS-e são buscadas com o certificado do escritório (procuração) ou, se cadastrado, com o da própria empresa.

## Como usar no dia a dia (Windows)

1. Instale com `ContabilSN-Setup-X.Y.Z.exe` (não precisa de administrador).
2. Abra pelo atalho **Contábil SN**: o navegador abre em `http://localhost:8765`.
3. No primeiro acesso, crie o usuário administrador.
4. Atualizações: o sistema avisa quando há versão nova. Basta baixar e rodar o instalador novo; os dados ficam em `%APPDATA%\ContabilSN` e são preservados.

> Faça backup da pasta `%APPDATA%\ContabilSN`. Ela contém o banco (`contabil.db`) **e a chave de criptografia** (`cripto.key`). Sem a chave, os certificados salvos não podem ser lidos.

## O que você precisa providenciar

| Para | O quê |
|---|---|
| Buscar NFS-e no Portal Nacional | Certificado **e-CNPJ A1 (.pfx)** do escritório com procuração dos clientes (ou o certificado de cada empresa) |
| Analista (IA) dos CNAEs | Chave gratuita do Google Gemini, criada em https://aistudio.google.com/apikey |
| Integra Contador | Contrato na [Loja SERPRO](https://loja.serpro.gov.br/integracontador) → **Consumer Key** e **Consumer Secret**; **e-CNPJ A1 do escritório**; **procuração eletrônica no e-CAC** de cada cliente para o escritório |

O Integra Contador tem um **modo demonstração** (dados fictícios, sem custo) ativado por padrão em Configurações.

### Pontos a validar antes de produção
- **Códigos `idAtividade` do PGDAS-D** (`backend/app/services/integra_contador.py`, `ATIVIDADES_PADRAO`): conferir na tabela do manual do Integra Contador/PGDAS-D antes de transmitir de verdade. Use primeiro "Calcular no SERPRO" (não transmite).
- **API do ADN**: testar com o ambiente de produção restrita (`CONTABIL_AMBIENTE=homologacao`).

## Desenvolvimento

Requisitos: Python 3.12+ e Node 20+.

```bash
# backend
python -m venv .venv && .venv/Scripts/activate   # Linux/Mac: source .venv/bin/activate
pip install -r backend/requirements.txt pytest
cd backend && python -m pytest -q && python iniciar.py

# frontend (em outro terminal, com recarga automática em http://localhost:5173)
cd frontend && npm install && npm run dev
```

`npm run build` gera a interface em `backend/app/static`, que o backend serve.

### Configurações (variáveis de ambiente ou arquivo `.env`)
| Variável | Padrão | Uso |
|---|---|---|
| `CONTABIL_DATA_DIR` | `%APPDATA%\ContabilSN` | Pasta dos dados |
| `CONTABIL_DATABASE_URL` | SQLite na pasta de dados | PostgreSQL na nuvem |
| `CONTABIL_PORT` | `8765` | Porta local |
| `CONTABIL_AMBIENTE` | `producao` | `homologacao` usa a produção restrita da NFS-e |
| `CONTABIL_UPDATE_URL` | vazio | Ex.: `https://api.github.com/repos/USUARIO/REPO/releases/latest` |

## Gerar o instalador
- Local (Windows): `powershell -ExecutionPolicy Bypass -File packaging\build.ps1` (precisa do Inno Setup 6).
- Automático: altere a versão em `backend/app/__init__.py` e envie para a branch `main`; o workflow `.github/workflows/release.yml` roda os testes, gera o `.exe` e publica no Releases. Também dá para rodar manualmente em Actions > release > Run workflow.

## Nuvem
`Dockerfile` pronto: `docker build -t contabil-sn . && docker run -p 8765:8765 -v dados:/data contabil-sn`. Em produção use PostgreSQL (`CONTABIL_DATABASE_URL`), HTTPS e `CONTABIL_COOKIE_SECURE=true`.

## Estrutura
```
backend/app/
  routers/     auth, empresas, certificados, notas, apuracao, esteira, sistema
  services/    nfse_adn (Portal Nacional), nfse_parser, simples (cálculo), integra_contador, certificados
frontend/src/  React + Tailwind (páginas em pages/)
packaging/     PyInstaller + Inno Setup
```
