# 99Food Marketplace · verificação de vínculo e aceite manual

Base local: `9a498760afb707c32577f9b292babe34efef0e26`. Produção desligada pela chave existente. O serviço é interno, com portas de provedor injetadas. Neste recorte só há adaptador simulado nos testes. A identidade do app e o tenant são selecionados pelo chamador confiável. Antes de criar uma rota para operador, integrar a autorização de tenant e de função, associar o operador à ação explícita e criar o adaptador autenticado com token isolado por loja, timeouts limitados e logs redigidos.

## Vínculo

As páginas Food → 99Food Protocol → Store API → List Authorized Stores e List Bind Stores do [guia oficial](https://developer-food.99app.com/pt-BR/openapi) documentam POST para `/v3/auth/authorization/getAuthorizedShops` e `/v1/shop/shop/list`, com `app_id`, `timestamp`, `sign`, `page_no` e `page_size`. Os limites documentados são 50 e 100, respectivamente. O recorte pede 10 por página e tolera até 100 páginas completas, com contagem consistente. Em cada lista exige um único par exato `shop_id` / `app_shop_id`, com `bound_flag` inteiro 1. A resposta usual não ecoa o app, então essa parte da identidade vem do escopo do cliente e da requisição assinada.

A linha local começa pendente antes das consultas. Mudança assinada na janela suspende a linha, e uma resposta atrasada não restaura a autorização. Reativação de vínculo suspenso exige procedimento próprio. Como a documentação não promete snapshots atômicos entre páginas e APIs, o recorte exige consistência observável e usa a suspensão local para ordenar mudanças recebidas.

## Pedido

Order API → Get Order Details documenta `order_id` e os dois identificadores em `shop`, e status 100 para pedido criado. Confirm Order documenta resposta lógica booleana e janela de cinco minutos após a notificação. O serviço faz uma checagem conservadora a partir do menor instante entre criação e recibo local. O aceite explícito reserva uma única tentativa no banco antes do POST e revalida janela e vínculo no envio. Timeout, expiração no POST ou resposta ambígua deixam a reserva e pedem nova leitura do detalhe. Apenas evidência positiva do pedido e da loja muda o estado para aceito. Após interrupção, só a inspeção poderá reconciliar a reserva. Nenhuma tela de KDS ou rota de operador usa este serviço ainda.

Para piloto, ainda faltam o adaptador real com contrato de autenticação testado, o controle de acesso e auditoria do operador, limites de transporte compatíveis com a janela e verificação homologada da configuração da loja para confirmação manual. O laboratório usa duas lojas sintéticas e PostgreSQL isolado. O Sandbox não requer migração de dados. Em rollback operacional, desligar a chave e preservar as tabelas. Reverter a revisão de esquema apaga a evidência de aceite e só foi ensaiado em banco descartável.
