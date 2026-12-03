# Saúde do PDV e do cardápio na Central de Operações

A Central agrega os resultados das requisições existentes de leitura do cardápio,
criação de pedido público e registro de pedido pela API do PDV. A coleta usa o
estabelecimento resolvido no servidor e executa somente operações em memória. As
telas da Central incluem o diagnóstico nas respostas que já carregam. A coleta
passiva dispensa chamadas adicionais de rede, consultas ao banco e código no
navegador do cardápio.

## Leitura dos indicadores

- A janela tem 15 intervalos de um minuto. Respostas 2xx contam como sucesso.
  Respostas 5xx contam como falhas da aplicação. Erros de validação, autorização
  e demais 4xx ficam fora do indicador.
- Três ou mais falhas sem sucessos indicam falha detectada. Três ou mais falhas
  e pelo menos 20% de erros indicam instabilidade. Sem chamadas observadas na
  janela, o estado indica ausência de atividade.
- Na ficha da loja, a referência da última falha é um UUID de requisição,
  quando disponível. Nomes, telefones, conteúdo de pedidos e respostas ficam
  fora das métricas de saúde.
- A memória comporta os últimos 1.024 estabelecimentos com atividade por
  processo. O serviço web usa um worker no comando padrão. Reinícios zeram o
  histórico e múltiplas réplicas têm contadores próprios. Antes de aumentar o
  número de réplicas, planejar agregação em lote fora do caminho da requisição.

## Checagem opcional

Configure `FOMIZERO_HEALTH_TEST_MENU_SLUG` apenas em um ambiente com um
cardápio fictício ativo, cujo slug comece com `synthetic-`. Com a variável
ausente, a checagem permanece desativada. Em uma implantação de worker e
réplica únicos, a checagem faz um GET local a cada cinco minutos com timeout
de três segundos. A primeira falha sinaliza instabilidade. Duas consecutivas
sinalizam falha. A checagem acompanha a resposta da API do cardápio e fica fora
da contagem de acessos reais.

Valide em homologação com tráfego fictício de duas lojas. Compare a latência
do cardápio antes e depois sob a mesma carga e revise a janela e os limiares
antes de usar estes sinais para disparar alertas. Para desativar a checagem,
remova a variável. Para reverter a coleta e a tela, reverta o PR. A etapa
dispensa migrações.
