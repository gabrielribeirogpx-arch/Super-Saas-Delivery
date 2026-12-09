# Del Match · envio em homologação e cadastro de código

## Estado atual

O app fornece prévia autenticada e sem efeitos externos. Após validação,
o proprietário da loja piloto pode confirmar explicitamente o envio quando
a chave separada de envio estiver ativa em homologação. Por padrão, o
envio está desligado. O transporte aceita somente o POST HTTPS fixo de
homologação, sem redirecionamento, proxy de ambiente, retry ou autenticação
em URL. O token da loja entra em `merchant.restaurantId`. A referência
alfanumérica de 32 caracteres é gerada e registrada uma única vez na reserva
antes de qualquer I/O. O identificador visual do pedido não participa.

Entregas mostra “Solicitação enviada à Del Match” após persistir HTTP 200
JSON com `success: true` estritamente booleano. É o aceite do cadastro pelo
endpoint. O status de aceite ou deslocamento do entregador permanece
desconhecido. Qualquer outro retorno deixa “Aguardando confirmação da
Del Match” e orienta conferir a referência no painel da mesma loja.
A reserva bloqueia entrega própria, iFood On-Demand e 99Entrega antes
de nova contratação. Cotações e ações de marketplace fora do escopo
seguem seus fluxos.

Gabriel executou o **único POST fictício autorizado** pelo utilitário
Windows, com resultado `post_aceito_consulta_pendente`. O primeiro GET
retornou HTTP 301 com corpo não JSON. O utilitário encerrou a consulta
antes do redirecionamento. O GET direto de homologação com barra final
para a referência gravada retornou HTTP 200, `success: true` booleano,
`response.status: Awaiting acceptance` e `response.message` vazia.
O diagnóstico não detectou correspondência nos campos estruturados
que inspeciona. O resultado registra o status retornado pelo provedor.
A identidade e o aceite da entrega continuam sem comprovação.

O cadastro manual não possui adaptador GET nem interpreta esse status.
A regressão entrega o formato sanitizado à fixture de reconciliação e
verifica que ela conserva a reserva pendente, mesmo após reiniciar a aplicação de teste.
O caminho normal do app continua lendo e aplicando a guarda local.

Uma evidência independente pode vir de um painel de homologação já
autorizado, se ele mostrar no mesmo registro a loja/conta, a referência
exata e a entrega correspondente. A disponibilidade desse painel ainda
não foi verificada. Essa evidência fecharia a revisão manual deste
ensaio. A confirmação automática continuaria dependendo de uma
resposta de consulta com identidade verificável.

## Conexão por loja no painel

Daniel deu aceite formal ao cadastro de pedidos via API em 07/12/2026
às 14h06 BRT, conforme confirmação do Gabriel. O aceite cobre o cadastro.
A consulta inconclusiva e o rastreamento seguem sem validação.

O catálogo abre Minha Loja → Integrações → Del Match para donos e admins
ativos com loja na sessão, conforme a permissão existente. O proprietário
de uma loja habilitada pode cadastrar, trocar ou remover o código conforme
as instruções abaixo. Com a função desligada, a página não oferece o campo.
O envio manual em homologação conserva suas permissões e configuração próprias.

A [coleção pública Del Match Entregas](https://www.postman.com/lively-resonance-714115/api-del-match-delivery/collection/1uz40jl/delmatch-entregas)
documenta cadastro e consulta de entrega por referência. A consulta
depende de uma entrega existente. Uma resposta 200 genérica ou lista
vazia não comprova a identidade da unidade. Ainda falta um contrato
oficial de verificação autenticada da credencial sem cadastrar entrega.

O fluxo futuro só poderá persistir vínculo verificado por loja e ambiente
após provar a identidade da unidade. Desconectar deverá revogar o uso local
da credencial sem apagar pedidos, referências, evidências ou reservas.
Somente um vínculo verificado poderá alimentar o atalho lateral. O
recorte atual não oferece desconexão porque não cria vínculos no painel.

## Ação no card de Entregas

O card de entrega própria agrupa o fluxo Del Match com as ações de
despacho. Em homologação, só o dono da loja piloto liberada vê **Entrega
com Del Match** depois da prévia válida. O clique pede confirmação
explícita. O servidor verifica novamente o escopo, o pedido, o pagamento
e a reserva antes do único cadastro. Pedido reservado ou em despacho
mantém seu estado e não recebe um segundo botão de envio.

A tela Pedidos continua sendo histórico. Em produção, o cadastro geral
de código pode estar disponível e o card não oferece envio. O código salvo
não é lido pelo transporte de homologação. Para um futuro piloto de produção,
obtenha prova de que a emissão corresponde à unidade e à revisão do
cadastro, autorize separadamente essa mesma revisão e invalide a liberação
ao trocar/remover o código. Também é necessário aprovar o destino e o
contrato do POST de produção e garantir que todos os despachos concorrentes
da loja usem a mesma guarda em produção antes de qualquer chamada.
Hoje a guarda para novas reservas e o transporte estão limitados à
homologação. Nenhum desses bloqueios é removido por este ajuste de interface.

## Homologação futura, somente para a loja piloto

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
5. Para ensaiar apenas offline, apontar o teste para o stub e confirmar
   que a prévia não chama o transporte. Uma homologação externa futura
   exige autorização específica, provisionamento privado de token exclusivo
   da mesma loja e um novo pedido fictício identificado. O pedido fictício
   anterior permanece em revisão e não deve ser reenviado.
6. Depois de aprovar esse ensaio, configurar `DEL_MATCH_SEND_TENANT_ID` com
   apenas o ID da loja e `DEL_MATCH_SEND_ENABLED=1`. A guarda deve estar
   ativa para a mesma loja em todos os processos que despacham pedidos.
   Nenhum desses passos foi aplicado nesta revisão.

## Pendência, observação e rollback

Não repetir o cadastro nem liberar envio por outro provedor enquanto a
reserva estiver pendente. Timeout, 5xx, resposta negativa ou ambígua,
redirect, duplicata, interrupção e identidade ausente ou divergente exigem
revisão manual. O avanço depende de evidência
inequívoca da mesma conta, ambiente e referência. A consulta externa não
faz parte deste recorte.

Acompanhar, de forma sanitizada, contagens de reservas e estados, bloqueios
de contratação e erros da prévia por loja. Não registrar referência,
token, corpo, endereço ou dados do cliente. Para suspender só a loja piloto,
remover seu vínculo cifrado da configuração de prévia. Não retirar a loja
da guarda de despacho enquanto houver reserva ativa. Para suspender o
envio em homologação, desligar primeiro `DEL_MATCH_SEND_ENABLED`. Isso mantém a prévia,
as reservas e a guarda dos provedores. Para suspender também a prévia,
desligar `DEL_MATCH_PREVIEW_ENABLED`. A revisão de interface pode ser
revertida separadamente. Preserve a guarda, a tabela, a coluna de
referência e seus valores durante o rollback. O downgrade da coluna recusa
remover referências existentes e o da tabela recusa remover reservas
presentes. Nunca apagar a reserva para permitir novo despacho.

## Critérios de aceite

- Prévia somente leitura. O envio manual exige confirmação, proprietário,
  pedido interno pronto, pagamento integral, guarda ativa e vínculo de
  credencial exclusivo da loja selecionada em homologação.
- Um único POST por pedido com reserva comprometida antes da rede. Cliques
  simultâneos, resultado incerto e reinício preservam a mesma referência e
  não geram nova tentativa. Os outros provedores respeitam a reserva.
- Somente o aceite lógico documentado muda o estado para solicitação
  enviada. A consulta anterior sem identidade não reconcilia a reserva.
- Produção e lojas sem a chave de envio não podem cadastrar. O app não
  sincroniza status nem libera reservas automaticamente.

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

A suíte confirma o contrato com um stub de `HTTPSConnection`, incluindo
URL fixa, TLS com validação de hostname, payload sintético, timeout, HTTP
301/400/503, falha lógica, interrupção, clique concorrente e reinício da
aplicação. O teste de migração usa uma tabela descartável. O ensaio de
navegador pode servir o módulo real da tela Entregas localmente com sessão,
pedidos e respostas sintéticas. Nenhum dos ensaios requer credencial real.

## Cadastro do código para revisão local

Quando o cadastro estiver liberado para sua loja, peça à Del Match, por
chamado ou ao franqueado da cidade, **um único código de produção por
unidade**. Em produção, token e `restaurantId` são o mesmo valor. Como
proprietário, abra **Minha Loja → Integrações → Del Match**, cole o valor
somente no campo mascarado **Código da Del Match** e salve.

O painel mostra **Código salvo, aguardando validação**. Salvar ou trocar o
código não valida a unidade nem habilita a entrega. **Remover código**
exclui o valor salvo no Fomizero. Para revogá-lo no fornecedor, solicite a
revogação diretamente à Del Match pelo canal oficial.

Não há GET oficial que comprove a identidade da unidade sem criar pedido.

O cadastro é separado das conexões de homologação do #1165. O valor é
cifrado com Fernet, padrão já usado para credenciais no Fomizero, com uma
chave exclusiva para este cadastro. Nenhum fluxo de despacho lê a tabela
nova. O estado salvo significa somente que existe um código cifrado. A
remoção limpa esse valor para a loja sem tocar em pedidos ou reservas.
A revisão do cadastro impede escrita concorrente sobre estado obsoleto.

A operação nasce desabilitada. Os quatro parâmetros próprios, habilitação, lista explícita de lojas,
origens HTTPS exatas e chave exclusiva, só devem ser provisionados em
mudança futura e separada. Rever elegibilidade por loja antes da primeira
habilitação, garantir que proxies e APM não persistem corpo de requisição,
e confirmar cópia recuperável e acesso de backup à tabela. O backup de
produção permanece um bloqueio. O downgrade recusa remover a tabela com
códigos ainda cadastrados.

### Conferência assistida da primeira unidade

1. O lojista solicita o código à Del Match ou ao franqueado e o introduz
   diretamente na interface autenticada, quando a função for liberada.
   Não solicite código em chat, chamado Fomizero, e-mail ou captura.
2. Um responsável autorizado obtém confirmação independente, em canal
   oficial, de que o chamado de emissão corresponde àquela unidade e
   àquele ambiente. Registre apenas a unidade, ambiente, data, responsável
   e referência não secreta do chamado, quando disponível.
3. Compare com o tenant esperado. Evidência ausente, divergência ou
   impossibilidade de vincular a emissão ao valor cadastrado deixa o
   cadastro pendente. Este recorte não marca a unidade como validada.
4. A conferência não foi executada. O despacho exige autorização separada,
   vínculo comprovado e revisão de reserva/idempotência, homologação e
   plano de rollback. O cadastro não libera qualquer caminho de envio.

### Contingência após aplicar a migração de cadastro

O backend de produção segue `main`, executa
`python -m alembic upgrade head` no pré-deploy e usa `/health` como
healthcheck. No PostgreSQL descartável, o processo já iniciado da revisão
`9991e3c` continuou respondendo ao healthcheck e iniciou uma entrega própria
sintética após a migração. Reiniciar essa revisão falhou: seu pré-deploy
desconhece `20261208_01_delmatch_enroll` e o gate de startup rejeita os
heads diferentes mesmo ao iniciar Uvicorn diretamente.

A contingência verificada é iniciar novamente uma revisão que já conhece
`20261208_01_delmatch_enroll`, mantendo cadastro, prévia e envio desligados.
Em laboratório, a própria candidata `0e64dc8` executou o pré-deploy sem
alterar o head, respondeu a `/health` e iniciou entrega própria. Ao retornar
ao modo de cadastro apenas no laboratório, a mesma revisão da matrícula e
o mesmo valor cifrado permaneciam no banco.

Preserve o head e os registros. Um processo antigo que já esteja rodando
não comprova que a imagem antiga seja capaz de reiniciar. O comportamento
do rollback do Railway não foi executado nem comprovado.

### Cadastro global por subdomínio oficial

O cadastro continua desligado por padrão. Em configuração autorizada,
`DEL_MATCH_CODE_ENROLLMENT_ENABLED=1` com
`DEL_MATCH_CODE_ENROLLMENT_MODE=global` abre o cadastro para donos de
lojas ativas com subdomínio oficial. Lojas novas não precisam entrar
em uma lista. O modo padrão `pilot` conserva a lista de lojas e suas
origens HTTPS previamente aprovadas. Modos desconhecidos ficam fechados.

Em modo global, a origem HTTPS exata de cada mutação é comparada com as
origens construídas no servidor a partir do slug canônico da loja da
sessão e das bases oficiais da plataforma. Cabeçalhos Host e Forwarded
não entram nessa decisão. Domínio personalizado não permite gravar,
trocar ou remover código neste modo. Use o subdomínio oficial da loja.

Antes de habilitar, confirme que nenhum proxy, APM ou coletor guarda o
corpo da rota de cadastro. Provisione uma chave Fernet exclusiva no
gerenciador de segredos do backend, preservando a chave em uso quando
já existir. Nunca compartilhe a chave ou um código de loja. Faça smoke
somente leitura com sessão autorizada e mantenha as configurações de
prévia e envio desligadas. Para fechar novamente o cadastro, desligue
`DEL_MATCH_CODE_ENROLLMENT_ENABLED`; a tabela e os códigos cifrados
são preservados. O cadastro global não altera a disponibilidade de
prévia ou despacho.
