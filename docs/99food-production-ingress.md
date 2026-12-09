# 99Food Marketplace · recebimento de produção

Base da main `6202630202d7eca091aeab88967e4176ccb8b4ff`. Continuação do plano local `8bca6b56d92f784fb81765ad9004ecaa4143a3f3`.

A rota local tem chave própria desligada por padrão. Usa configuração exclusiva de app de produção e tabelas exclusivas. O Sandbox mantém o cliente, a rota e as tabelas existentes. A entrada verifica a assinatura do corpo antes de interpretar o JSON, resolve a loja por vínculo explícito, exige tenant ativo e preserva o ID longo como string. A transação guarda somente os identificadores necessários para recuperação posterior. Um replay válido da mesma loja/pedido encontra o registro já retido e recebe o mesmo ACK. Um erro de gravação, evento fora do recorte ou loja sem vínculo recebe resposta de erro. Nenhum pedido é aceito ou importado no KDS por esta rota.

No [guia oficial](https://developer-food.99app.com/pt-BR/openapi), Food → 99Food Protocol → Store API apresenta Get Authorization Web Page e List Authorized Stores. A URL de autorização é fornecida por `/v1/auth/authorizationpage/getUrl`, no host `openapi.99food.com`. O superadmin da loja aprova a vinculação. `/v3/auth/authorization/getAuthorizedShops` devolve `shop_id`, `app_shop_id` e `bound_flag` (1 vinculada, 0 desvinculada). Antes de provisionar, confrontar isso com List Bind Stores (`/v1/shop/shop/list`) no mesmo app e mapear explicitamente para o tenant interno. O webhook `shopBindStatus` usa `data.appShopIDList` e `data.bindStatus`. Este recorte suspende vínculos existentes diante de uma mudança assinada e exige nova comprovação por fonte autorizada, inclusive para evento de vínculo. Eventos jamais concedem ou reativam acesso. O ACK documentado é `{"errno":0,"errmsg":"ok"}`.

## Cobertura atual após o #1172

| Requisito | Evidência automatizada | Gate operacional |
| --- | --- | --- |
| Vínculo app/loja/tenant e suspensão | O provisionador restrito confere as duas listagens e exige o par exato. Testes cobrem paginação, resposta atrasada, duplicidade e falha no commit. | Obter consentimento autorizado e verificar o par real. |
| Receber → consultar → KDS → aceite manual | `tests/staging/test_food99_production.py::test_production_kds_receipt_and_manual_accept` percorre o POST assinado e os endpoints usados pelo KDS, com PostgreSQL e transporte 99 simulado. Valida reentrega, isolamento de operadores, recuperação do token, aceite único, timeout e desvínculo. | Exercitar a autorização do parceiro e verificar o pedido aprovado no navegador e no portal. |
| IDs, itens e comprovante | O teste confere ID externo inteiro, número de conferência, valores em centavos e reabertura do comprovante. O painel de produção fica na Cozinha, separado da projeção do Sandbox. | Correlacionar o pedido online autorizado e registrar a validação do comprovante. |
| Eventos e escopo | `orderNew` retém a referência. `shopBindStatus` suspende vínculos existentes e jamais concede acesso. Outros eventos recebem erro. | Confirmar permissões e eventos obrigatórios no portal antes de ligar ingress. |

O release de código mantém todas as flags desligadas. A ordem de
configuração, consentimento, validação do vínculo e primeiro pedido está
no [runbook de produção](99food-production-registration.md).

Para reversão futura, desligar a chave conserva as duas tabelas, os recibos e as suspensões. O downgrade elimina tabelas e só é apropriado no ensaio vazio. Cotações e 99Entrega têm trilha própria.
