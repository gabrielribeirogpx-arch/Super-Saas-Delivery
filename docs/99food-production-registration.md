# Fomizero PDV · ficha de cadastro e gate do piloto 99Food

## Cadastro para copiar

| Campo | Valor proposto |
|---|---|
| Nome comercial | Fomizero PDV |
| Nome técnico sugerido pelo padrão CountryCode_AppType_AppName | BR_P_FomizeroPDV |
| País e tipo | Brasil · Ambiente de produção |
| Descrição | Integração do PDV Fomizero com a 99Food Marketplace para validar o vínculo de uma loja autorizada, receber pedidos, consultar detalhes, apresentar pedidos no KDS e registrar aceite manual e comprovante. Piloto inicial de uma loja e um pedido com pagamento online, condicionado à aprovação da 99Food. |
| Callback HTTPS candidato | `https://www.fomizero.com.br/api/webhooks/99food/production` |
| Contato de notificações | Pendente. Confirmar caixa institucional monitorada e responsável operacional antes de submeter. |
| Escopo mínimo pretendido | Autorização/vínculo da loja, token e renovação da loja, consulta de pedidos e aceite manual. Selecionar no formulário somente os escopos equivalentes, quando a conta mostrar os nomes e permissões. |

A origem `www.fomizero.com.br` é o frontend público do Fomizero. O proxy da main encaminha `/api/webhooks/…` ao backend mantendo método, corpo e cabeçalho de assinatura. Na consulta pública somente por GET, `/test` retornou 405 e `/production` retornou 404. A URL acima é candidata após publicação aprovada e validação do proxy. Preserve o callback, o app e as credenciais do Sandbox atuais. O último estado autenticado do portal relatado mostrava somente **Fomizero PDV — Teste**. O estado cadastral atual de produção e os nomes exatos das opções da conta ainda precisam ser confirmados.

## Protocolo e pré-requisitos

- **Nomes oficiais de operações**, conforme Store API e Order API. Para autorização consultar **Get Authorization Web Page**, **List Authorized Stores** e **List Bind Stores**. Para pedidos, **Get Order Details** e **Confirm Order**. Solicitar somente o necessário para obter/renovar token da loja e usar essas operações. A loja autoriza via superadmin. O vínculo local exige concordância entre `getAuthorizedShops` e `shop/list` sobre app, loja e `bound_flag=1`, e tenant autorizado explícito. Sem vinculação direta por `shopBind`.
- **Eventos**. Pedir `orderNew` e `shopBindStatus`, se a conta permitir selecionar. O POST recebe JSON, valida `didi-header-sign` no corpo bruto com o segredo do app e retorna `errno:0` somente após retenção durável ou repetição já retida. O guia prevê seis segundos para resposta e reentregas se não houver ACK. Outros eventos, incluindo `orderCancel`, `orderFinish` e `deliveryStatus`, ficam fora deste candidato e podem gerar reentregas. Se forem obrigatórios para o app, o piloto fica bloqueado até aprovar o recorte ou implementar e testar o tratamento exigido.
- **Desafio cadastral**. A documentação pública consultada descreve POST assinado e teste de injeção, mas não especifica se o cadastro desta conta exige desafio de propriedade, o método ou o formato de verificação. Confirmar no formulário antes de submeter. A rota desligada retorna 404 e não retém eventos. Se o portal exigir uma verificação, obter o protocolo oficial e testar um caminho específico antes de habilitar pedidos. Não responder sucesso a eventos sem autenticação nem abrir exceção na assinatura.
- **Credenciais**. Após autorização formal, guardar `FOOD99_PRODUCTION_APP_ID` e `FOOD99_PRODUCTION_APP_SECRET` em configuração restrita do backend. Manter token por app/loja no servidor, fora de URLs geradas ao usuário, relatórios e logs. `FOOD99_PRODUCTION_INGRESS_ENABLED` e `FOOD99_PRODUCTION_KDS_ENABLED` permanecem desligadas até o gate. Nenhuma variável do Sandbox muda.
- **Acordo e primeira loja**. Os termos da 99Food, §§ 4 e 12.1.2, exigem registro regular e documentos do estabelecimento, e acordo adicional de cooperação para integração por fornecedor terceiro. O responsável legal deve verificar o acordo do Fomizero e a autorização da primeira loja, além dos termos comerciais aplicáveis, antes de usar produção. Confirmar que a loja está regular, que o superadmin autoriza o par app/loja e que o modo da loja prevê aceite manual. A aprovação da conta da empresa no portal é distinta do acordo e da aprovação do app.
- **Prazo operacional**. Aceite manual dentro de cinco minutos da notificação. Timeout preserva a tentativa e consulta o estado via detalhe. Sem nova confirmação enquanto o resultado estiver incerto.

Fontes públicas: [Plataforma Aberta, Tools Introduction, Webhooks, Store API, Order API e Before Going Live](https://developer-food.99app.com/pt-BR/openapi) · [Termos da 99Food para estabelecimentos parceiros, §§ 4, 7, 9 e 12](https://99app.com/legal/termos/99food-estabelecimentos-parceiros/).

## Gate verificável e piloto

1. **Antes de cadastrar**: responsável autorizado confirma contato institucional, status do acordo e da loja, nomes dos escopos exibidos, conjunto obrigatório de eventos e requisito de desafio do callback. Se o portal não aceitar o recorte, registrar a exigência e parar antes de submeter.
2. **Antes de ativar**: revisão aprova o candidato e uma publicação separada. Conferir revisão publicada e TLS/proxy da URL candidata, desafio conforme documentação oficial, estado do app e permissões no portal, flags inicialmente desligadas e zero consumo. Confirmar aprovação expressa da 99Food para piloto de apenas uma loja e um pedido online, com procedimento autorizado de conclusão/cancelamento no portal. Não pressupor ausência de cobrança ou de entregador em produção.
3. **Somente no piloto autorizado**: vincular a loja pelo superadmin e verificar as duas listagens. Em job administrativo restrito, executar `python -m scripts.manage_food99_production_binding verify --tenant-id <TENANT> --app-shop-id <APP_SHOP> --shop-id <SHOP>` a partir da pasta do backend. Se necessário, habilitar a chave de ingress apenas no processo administrativo desse comando, mantendo o serviço web desligado. Conferir uma linha verificada e nenhuma outra loja elegível. Na janela aprovada, habilitar apenas o necessário para receber e mostrar aquele pedido. Cotação, despacho e confirmação de dinheiro ficam fora da operação.
4. **Prova esperada**: um ID longo correlacionado por leitura entre portal e KDS, um único registro embora haja reentrega, aceite manual auditado uma vez, estado correspondente no portal e comprovante com ID integral e número de conferência. Em timeout, consultar o portal e o detalhe, conservar a reserva e interromper sem repetir o aceite. Concluir o pedido pelo procedimento combinado, sem deixar pedidos pendentes.
5. **Desligar uma loja**: rodar o mesmo comando com `suspend` e os três identificadores exatos. Confirmar suspensão local, rejeição de novos eventos e ações para aquela loja, e retenção de recibos e auditoria. Suspender/desvincular na plataforma conforme procedimento autorizado e confirmar o estado no portal. Em caso de dúvida, desligar as duas flags do Fomizero, preservar evidência e tratar o pedido aberto no portal. O downgrade de esquema foi ensaiado em banco descartável; o rollback operacional conserva as tabelas.

Status desta entrega: candidato local. Não houve cadastro, aceite de termos, vínculo real, alteração de Railway ou deploy. A aprovação do app e a homologação pela 99Food continuam pendentes.

## Conexão assistida no painel

A tela **Minha Loja → Integrações → 99Food** é restrita ao proprietário da
loja piloto. A operação provisiona um único par exato para o app de produção
(`FOOD99_PRODUCTION_APP_ID`) com `FOOD99_CONNECTION_PILOT_TENANT`,
`FOOD99_CONNECTION_PILOT_APP_SHOP` e `FOOD99_CONNECTION_PILOT_SHOP`.

Após aprovação do parceiro, obtenha **Get Authorization Web Page** para o
app correto pelo canal oficial. Confira origem e destino HTTPS, escopo,
validade e ausência de credenciais na URL antes de fornecer o link em
`FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL`. O painel restringe o link a
subdomínios HTTPS de `99food.com` ou `99app.com` sem porta explícita,
usuário, senha ou fragmento. Se a conta retornar outra origem, revise o
contrato antes de adaptar a validação. Nunca forneça token, segredo ou senha
como parte do link. Sem link válido, a tela orienta a aguardar a operação.

A flag independente `FOOD99_CONNECTION_PILOT_ENABLED=1` disponibiliza a
autorização. Abrir o link não prova vínculo. Depois do consentimento, a
operação roda o comando `verify` acima para o mesmo par; a tela apenas
consulta o resultado persistido. Divergência fica indisponível; suspensão
remove o link da tela. Desligar a flag oculta a autorização e preserva o
vínculo e seu histórico. Mantenha as flags de ingress e KDS desligadas
durante toda a autorização. A tela não altera nenhuma delas.
