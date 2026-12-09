# Fomizero PDV · ficha de cadastro e gate do piloto 99Food

## Cadastro e estado comprovado

| Campo | Valor proposto |
|---|---|
| Nome comercial | Fomizero PDV |
| Nome técnico sugerido pelo padrão CountryCode_AppType_AppName | BR_P_FomizeroPDV |
| País e tipo | Brasil · Ambiente de produção |
| Descrição | Integração do PDV Fomizero com a 99Food Marketplace para validar o vínculo de uma loja autorizada, receber pedidos, consultar detalhes, apresentar pedidos no KDS e registrar aceite manual e comprovante. Piloto inicial de uma loja e um pedido com pagamento online, condicionado à aprovação da 99Food. |
| Callback HTTPS candidato | `https://www.fomizero.com.br/api/webhooks/99food/production` |
| Contato de notificações | Pendente. Confirmar caixa institucional monitorada e responsável operacional antes de submeter. |
| Escopo mínimo pretendido | Autorização/vínculo da loja, token e renovação da loja, consulta de pedidos e aceite manual. Selecionar no formulário somente os escopos equivalentes, quando a conta mostrar os nomes e permissões. |

A origem `www.fomizero.com.br` é o frontend público do Fomizero. O proxy da main encaminha `/api/webhooks/…` ao backend mantendo método, corpo e cabeçalho de assinatura. Na consulta pública somente por GET, `/test` retornou 405 e `/production` retornou 404. A URL acima é candidata após publicação aprovada e validação do proxy. Preserve o callback, o app e as credenciais do Sandbox atuais. A supervisão confirmou o cadastro de **BR_P_FomizeroPDV** e, em **09/12/2026 às 00:29 UTC** (08/12 às 21:29 em Brasília), a emissão oficial para esse app. O POST para `/v1/auth/authorizationpage/getUrl` continha apenas `app_id` no corpo, retornou HTTP 200 e `errno: 0` e o resultado tinha assinatura, app e host/caminho esperados. O link não foi aberto nem guardado. Essa evidência comprova emissão e não comprova consentimento, vínculo ativo, permissões de pedidos, acordo ou homologação da 99Food.

## Protocolo e pré-requisitos

- **Nomes oficiais de operações**, conforme Store API e Order API. Para autorização consultar **Get Authorization Web Page**, **List Authorized Stores** e **List Bind Stores**. Para pedidos, **Get Order Details** e **Confirm Order**. Solicitar somente o necessário para obter/renovar token da loja e usar essas operações. A loja autoriza via superadmin. O vínculo local exige concordância entre `getAuthorizedShops` e `shop/list` sobre app, loja e `bound_flag=1`, e tenant autorizado explícito. Sem vinculação direta por `shopBind`.
- **Eventos**. Pedir `orderNew` e `shopBindStatus`, se a conta permitir selecionar. O POST recebe JSON, valida `didi-header-sign` no corpo bruto com o segredo do app e retorna `errno:0` somente após retenção durável ou repetição já retida. O guia prevê seis segundos para resposta e reentregas se não houver ACK. Outros eventos, incluindo `orderCancel`, `orderFinish` e `deliveryStatus`, ficam fora deste candidato e podem gerar reentregas. Se forem obrigatórios para o app, o piloto fica bloqueado até aprovar o recorte ou implementar e testar o tratamento exigido.
- **Desafio cadastral**. A documentação pública consultada descreve POST assinado e teste de injeção, mas não especifica se o cadastro desta conta exige desafio de propriedade, o método ou o formato de verificação. Confirmar no formulário antes de submeter. A rota desligada retorna 404 e não retém eventos. Se o portal exigir uma verificação, obter o protocolo oficial e testar um caminho específico antes de habilitar pedidos. Não responder sucesso a eventos sem autenticação nem abrir exceção na assinatura.
- **Credenciais**. Após autorização formal, guardar `FOOD99_PRODUCTION_APP_ID` e `FOOD99_PRODUCTION_APP_SECRET` em configuração restrita do backend. Manter token por app/loja no servidor, fora de URLs geradas ao usuário, relatórios e logs. `FOOD99_PRODUCTION_INGRESS_ENABLED` e `FOOD99_PRODUCTION_KDS_ENABLED` permanecem desligadas até o gate. Nenhuma variável do Sandbox muda.
- **Acordo e primeira loja**. Os termos da 99Food, §§ 4 e 12.1.2, exigem registro regular e documentos do estabelecimento, e acordo adicional de cooperação para integração por fornecedor terceiro. O responsável legal deve verificar o acordo do Fomizero e a autorização da primeira loja, além dos termos comerciais aplicáveis, antes de usar produção. Confirmar que a loja está regular, que o superadmin autoriza o par app/loja e que o modo da loja prevê aceite manual. A aprovação da conta da empresa no portal é distinta do acordo e da aprovação do app.
- **Prazo operacional**. Aceite manual dentro de cinco minutos da notificação. Timeout preserva a tentativa e consulta o estado via detalhe. Sem nova confirmação enquanto o resultado estiver incerto.

Fontes públicas: [Plataforma Aberta, Tools Introduction, Webhooks, Store API, Order API e Before Going Live](https://developer-food.99app.com/pt-BR/openapi) · [Termos da 99Food para estabelecimentos parceiros, §§ 4, 7, 9 e 12](https://99app.com/legal/termos/99food-estabelecimentos-parceiros/).

## Liberação do código com todas as chaves desligadas

1. Confira a revisão exata do PR e a base atual, os checks e o escopo. Este
   PR não adiciona migração. Compare também com as revisões **ativas** dos
   serviços que o merge publicaria, para identificar migrações ou mudanças
   acumuladas. Confirme um backup recente, íntegro por metadados, com
   recuperação viável, e que não há rollout concorrente. Sem ponto de
   recuperação ou revisão ativa comprovada, adie o merge.
2. Confirme `FOOD99_CONNECTION_PILOT_ENABLED`,
   `FOOD99_PRODUCTION_INGRESS_ENABLED` e `FOOD99_PRODUCTION_KDS_ENABLED`
   ausentes ou diferentes de `1`. Preserve a configuração do Sandbox.
   Após um release autorizado em separado, confronte os SHAs ativos,
   saúde do backend e entrada do painel. A tela não deve entregar link,
   o webhook desligado deve retornar 404 e a Cozinha não deve oferecer
   o painel de produção.
3. Prepare rollback para a última revisão saudável compatível com o
   esquema efetivo de cada serviço. Após eventual pre-deploy com Alembic,
   confirme a compatibilidade antes de recuar a imagem. Não faça downgrade
   destrutivo. Para suspender operação, desligue ingress e KDS, remova o
   link e preserve vínculos, recibos, tentativas e auditoria.

## Gates do piloto

- **Antes de configurar o piloto.** Confirme acordo de cooperação,
  liberação expressa da 99Food e superadmin autorizado para uma única
  loja isolada. Confirme escopos reais de autorização, vínculo, leitura
  e aceite manual, eventos obrigatórios, desafio cadastral do callback
  e TLS/proxy no SHA publicado. O código atual trata `orderNew` e
  `shopBindStatus`. Se o parceiro exigir evento adicional ou desafio sem
  cobertura, mantenha ingress e KDS desligados.
- **Primeiro pedido, em autorização separada.** Depois do vínculo
  local verificado, confirme a aprovação para um único pedido online e
  que apenas o par piloto está elegível. Confira o modo de aceite no
  portal, sem alterá-lo neste roteiro. Libere recebimento e KDS somente
  na janela aprovada, tire cotação, despacho e confirmação de dinheiro
  do ensaio e combine a conclusão/cancelamento pelo portal. Prove um ID
  completo no portal, um recibo após reentrega, detalhe no KDS, um único
  aceite manual auditado, estado correspondente no portal e comprovante.
  Em timeout, preserve a tentativa e reconcilie por leitura, sem repetir
  aceite. Suspenda só o par piloto pelo comando `suspend` ou desligue as
  flags se o escopo ficar incerto. Preserve Sandbox e evidências. Não
  presuma ausência de cobrança ou de entregador em produção.

## Conexão assistida no painel

1. **Preflight, sem vincular.** Depois de confirmar que o app de produção
   tem acesso autorizado à operação **Get Authorization Web Page**, em
   um canal administrativo restrito faça POST para
   `https://openapi.99food.com/v1/auth/authorizationpage/getUrl` com o corpo
   documentado contendo só `app_id`. Use o mecanismo de autenticação
   oficial aplicável à conta, sem registrar corpo ou resposta. Registre
   como evidência apenas êxito lógico, app mascarado, host/path, hora de
   emissão e validade de sete dias. Nunca copie a URL assinada para
   relatórios, logs ou telemetria. A prova acima confirma emissão; obtenha um link vigente no canal restrito somente quando o piloto for liberado.
2. **Apresentar autorização.** Provisionar `FOOD99_CONNECTION_PILOT_TENANT`
   para uma única loja e definir a flag independente
   `FOOD99_CONNECTION_PILOT_ENABLED=1` após liberação. Antes da escolha da
   unidade, deixe `FOOD99_CONNECTION_PILOT_APP_SHOP` e
   `FOOD99_CONNECTION_PILOT_SHOP` totalmente ausentes. Strings vazias
   e pares parciais bloqueiam a tela. Configure
   juntos, pelo canal restrito, os metadados da mesma emissão:
   `FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL`,
   `FOOD99_CONNECTION_PILOT_AUTHORIZATION_APP_ID` (igual ao app do POST e a
   `FOOD99_PRODUCTION_APP_ID`) e
   `FOOD99_CONNECTION_PILOT_AUTHORIZATION_EXPIRES_AT` (UTC ISO 8601).
   A tela só entrega o link para o proprietário piloto, com origem HTTPS e
   caminho exato do portal `merchant.99app.com/pt-BR/manager/app-authorize`.
   Uma URL opaca depende da proveniência registrada por quem a obteve.
   A tela não consegue provar criptograficamente o app de um link opaco.
   Nunca use um link copiado de outro app ou inclua senha ou token na
   configuração. Confirme que o ingresso, APM e demais coletores não
   capturam o corpo da resposta desse endpoint.
3. **Consentimento isolado.** Somente o superadmin da loja escolhe a
   unidade isolada e autorizada no portal. Antes disso, confirme que a
   unidade não está vinculada a outro integrador, pois a autorização pode
   afetar o vínculo existente. Não execute Bind Store. Não altere modo de
   aceite, nem gere pedidos. O retorno do navegador nunca confirma vínculo.
4. **Confirmação posterior.** Consulte **List Authorized Stores**
   (`/v3/auth/authorization/getAuthorizedShops`) e **List Bind Stores**
   (`/v1/shop/shop/list`) pelo mesmo app, verificando paginação e identidade.
   Confirme explicitamente o par correto e `bound_flag=1`. Ignore
   `app_shop_id` quando `bound_flag=0` mesmo que apareça em um exemplo.
   Preserve IDs longos como texto sem arredondar em planilhas ou JavaScript.
   Somente após identificar inequivocamente a unidade, configure
   `FOOD99_CONNECTION_PILOT_APP_SHOP` e `FOOD99_CONNECTION_PILOT_SHOP`
   e rode, em job restrito no backend,
   `python -m scripts.manage_food99_production_binding verify --tenant-id <TENANT> --app-shop-id <APP_SHOP> --shop-id <SHOP>`.
   Se necessário, habilite ingress somente no processo do comando, com o
   serviço web ainda desligado. O
   painel só confirma a verificação persistida. Divergência ou suspensão
   bloqueia a autorização pelo painel.
5. **Desligar.** Remova o link ou desligue a flag da conexão. Preserve o
   vínculo, os registros e o histórico. Ingress e KDS permanecem
   desligados durante toda a autorização. A tela não altera essas flags.
