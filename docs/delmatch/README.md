# Del Match · revisão da prévia em Entregas

## Estado atual

O app fornece prévia autenticada para o proprietário da loja elegível em
homologação. O botão valida o pedido e confirma que nenhuma entrega foi
enviada. A prévia é somente leitura. Produção e a configuração padrão ficam
desligadas. O app não envia, consulta, lista, repete nem cancela pedidos na
Del Match. A reconciliação positiva existe apenas na fixture de testes.

Entregas exibe a reserva local da loja piloto. “Aguardando confirmação da
Del Match” bloqueia despacho próprio, iFood On-Demand e 99Entrega para o
mesmo pedido. A confirmação correlacionada no simulador passa para “Entrega
solicitada”. Os dois estados preservam a reserva. “Entrega solicitada” não
indica atribuição ou deslocamento de entregador. Cotações, consultas e ações
de marketplace fora do escopo seguem seus fluxos.

Gabriel executou o **único POST fictício autorizado** pelo utilitário
Windows, com resultado `post_aceito_consulta_pendente`. O primeiro GET
retornou HTTP 301 com corpo não JSON. O utilitário encerrou a consulta
antes do redirecionamento. O GET direto de homologação com barra final
para a referência gravada retornou HTTP 200, `success: true` booleano,
`response.status: Awaiting acceptance` e `response.message` vazia.
O diagnóstico não detectou correspondência nos campos estruturados
que inspeciona. O resultado registra o status retornado pelo provedor.
A identidade e o aceite da entrega continuam sem comprovação.

O app não possui adaptador GET nem interpreta esse status. A regressão
entrega o formato sanitizado à fixture de reconciliação e verifica que ela
conserva a reserva pendente, mesmo após reiniciar a aplicação de teste.
O caminho normal do app continua lendo e aplicando a guarda local.

Uma evidência independente pode vir de um painel de homologação já
autorizado, se ele mostrar no mesmo registro a loja/conta, a referência
exata e a entrega correspondente. A disponibilidade desse painel ainda
não foi verificada. Essa evidência fecharia a revisão manual deste
ensaio. A confirmação automática continuaria dependendo de uma
resposta de consulta com identidade verificável.

## Ativação futura da prévia, somente para a loja piloto

1. Aprovar uma homologação segregada com configuração de ambiente reconhecida
   como staging. Confirmar as revisões aditivas da reserva em ensaio
   descartável antes de aplicar qualquer migração autorizada.
2. Preparar um pedido interno fictício, pago, pronto para entrega e sem
   despacho. Identificar o tenant e o proprietário que farão a validação.
3. Incluir apenas o ID da loja em `NATIVE_DISPATCH_RESERVATION_TENANTS`.
   Gerar um envelope Fernet isolado de homologação com `tenant_id`,
   `environment: staging` e `restaurant_token`. Provisionar a chave em
   `DEL_MATCH_CONNECTION_KEY` e somente o envelope cifrado da loja
   em `DEL_MATCH_STAGING_CONNECTIONS`, por canal privado. O servidor
   recusa chave, vínculo ou ambiente inválidos.
4. Ativar `DEL_MATCH_PREVIEW_ENABLED=1` apenas no ambiente aprovado.
   O acesso continua condicionado ao vínculo da loja e à sessão de
   proprietário. Validar loja off e usuário sem permissão separadamente.
   Nenhum desses passos está sendo aplicado por este rascunho.

## Pendência, observação e rollback

Não repetir o cadastro nem liberar envio por outro provedor enquanto a
reserva estiver pendente. Timeout, 404, redirect, duplicata e identidade
ausente ou divergente exigem revisão manual. O avanço depende de evidência
inequívoca da mesma conta, ambiente e referência. A consulta externa não
faz parte desta entrega.

Acompanhar, de forma sanitizada, contagens de reservas e estados, bloqueios
de contratação e erros da prévia por loja. Não registrar referência,
token, corpo, endereço ou dados do cliente. Para suspender só a loja piloto,
remover seu vínculo cifrado da configuração de prévia. Não retirar a loja
da guarda de despacho enquanto houver reserva ativa. Para suspender toda a
prévia, desligar `DEL_MATCH_PREVIEW_ENABLED`. A revisão de interface pode
ser revertida separadamente. Preservar a guarda e a tabela até reconciliar
as reservas. O downgrade que remove a tabela recusa executá-lo com reservas
presentes. Nunca apagar a reserva para permitir novo despacho.

## Critérios de aceite

- O proprietário da loja habilitada consegue validar o pedido fictício
  sem criar intenção, reserva ou despacho pela prévia. Outra loja, usuário
  sem permissão e produção não veem a prévia.
- Reserva pendente persiste após reinício e bloqueia entrega própria,
  iFood On-Demand e 99Entrega antes da criação. Cotações e consultas continuam
  disponíveis e pedidos sem reserva mantêm o fluxo normal.
- Sem prova de identidade mantém-se a pendência. Uma prova positiva na
  fixture muda apenas o rótulo para “Entrega solicitada”.
- Nenhuma rota de envio, reenvio, lookup externo ou alteração de flags
  faz parte deste rascunho. Utilitários e estados locais ficam fora do diff.

## Regressões reproduzíveis

Rode a partir da raiz do backend, com dependências de desenvolvimento:

```sh
python -m pytest -q tests/test_manual_delivery_rehearsal.py \
  tests/test_delivery_dispatch_service.py tests/test_delivery_role_guard.py \
  tests/test_delivery_mobile_backend.py tests/test_99entrega_quote.py \
  tests/test_ifood_on_demand.py tests/test_ifood_production_connection.py \
  tests/test_checkout_policy.py
```

Para testar locks de PostgreSQL, use cluster descartável UTF-8 sem TCP, com
papel local `fz_fixture` e socket 55432 em diretório privado
`/dev/shm/fz-delmatch-…`. Aponte `FZ_MANUAL_REHEARSAL_PG_SOCKET` a esse
diretório. Os testes criam e removem somente tabelas sintéticas. No frontend,
rode `node --test tests/delMatchPreview.test.cjs` após instalar as
dependências. A confirmação sintética e o simulador ficam apenas na suíte.
