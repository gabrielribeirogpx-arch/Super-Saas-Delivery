# Fase 3 — Transporte das credenciais do entregador

Base local: `38a5c001b1fcefe57872c1214fcd9d3451d7bb67` do Super-Saas-Delivery. O PR #1156 está integrado nessa revisão, com frontend e backend confirmados em homologação conforme o registro da tarefa. Gabriel adiou o teste físico de confirmação por passkey e a validação do Wazza em homologação. Ambos seguem pendentes e a Fase 3 pode avançar.

## Inventário

| Cliente ou fluxo | Transporte observado | Tratamento |
| --- | --- | --- |
| Entregador web | Login via POST em `/api/driver/auth/login`. Sessão no armazenamento do navegador e enviada nas chamadas da API. A localização usa POST em `/api/driver/deliveries/{delivery_id}/location`. | Preservar login e localização neste recorte. Rever armazenamento e expiração em recorte próprio. |
| Entregador Android | O APK público é construído a partir do projeto separado `driver_app`. A API oferece login e renovação via POST e rotas de localização por HTTP e WebSocket. O transporte usado por cada APK e pela frota instalada ainda precisa ser confirmado. | Manter compatibilidade, obter correspondência entre artefato, versão e código-fonte do cliente e validar login, GPS em primeiro e segundo plano e reconexão. |
| WebSockets do entregador | Os três WebSockets de sessão compartilham compatibilidade de transporte e revalidam a sessão durante o uso. | Preferir Bearer no cliente Android. Se um cliente web precisar de WebSocket autenticado, avaliar cookie HttpOnly com validação explícita de origem ou ticket descartável. |
| Status administrativo | `/ws/admin/delivery-status` usa a sessão administrativa. | Fluxo separado. |
| Rastreamento público | `/api/public/track/{tracking_token}` e o SSE do pedido usam a capacidade pública do pedido, com validação própria. | Preservar links e reconexão do SSE. Tratar esses identificadores como dados sensíveis para logs. |
| Recuperação de senha | O link de recuperação usa um token temporário de finalidade própria, enviado na troca da senha pelo endpoint específico. | Preservar o link e seu uso único. Manter o token separado de Bearer, renovação e credenciais de WebSocket. |

Em 4 de dezembro de 2026, a [página oficial](https://www.fomizero.com.br/baixar-entregador) apontava para o [APK 1.0.10](https://github.com/gabrielribeirogpx-arch/Super-Saas-Delivery/releases/tag/entregador-v1.0.10). A listagem pública mostrava 1.0.10 como release mais recente, com 1.0.9, 1.0.8, 1.0.7 e 1.0.6 também publicados. Isso confirma distribuição, enquanto versões instaladas, transportes efetivamente usados e canais alternativos continuam sem confirmação.

## Incremento local e migração

1. O backend preserva os transportes existentes por padrão e emite o evento fixo `driver_ws_legacy_query_token_selected` quando seleciona a via legada. A emissão é limitada a um evento por minuto por processo, sem dados da requisição. Use-o como indício de uso, complementado por validação dos clientes. Ele não representa uma contagem de sessões. Evite coletar URLs integrais nos logs do proxy e da plataforma.
2. Em homologação, teste as versões suportadas com loja, entregador e pedido sintéticos. Confira login, renovação, publicação de localização, reconexão com credencial atual, encerramento por sessão expirada e rastreamento público independente.
3. Migre os clientes confirmados para Bearer ou outro transporte autenticado apropriado. Depois, teste `DRIVER_WS_ALLOW_QUERY_TOKEN=0` em homologação. Só avalie a ativação em produção após identificar o transporte das versões suportadas, validar a atualização de aparelhos e observar a adoção.
4. Após uma janela acompanhada por suporte, retorne ao plano para decidir a retirada definitiva da via legada e revisar armazenamento de sessão e validação de origem.

## Riscos e rollback

Desligar a via legada antes da migração pode impedir conexão e reconexão, interrompendo atualizações de GPS em versões antigas. A opção afeta apenas o seletor dos três WebSockets de entregador. Para reverter uma ativação futura, remover a variável ou ajustá-la para `1` e republicar o backend. Para retirar também o evento, reverter o diff. Nenhuma migração de banco é necessária.

Próximo recorte para a supervisão: validar o transporte por versão do APK em homologação e decidir se é necessária uma versão atualizada antes de testar o bloqueio.

## Validação local

As seis suítes selecionadas passaram com 79 testes sintéticos. A cobertura
inclui precedência dos transportes, modo compatível, bloqueio configurável,
evento sem credenciais, reconexão com Bearer, login, renovação, revogação,
localização e rastreamento público. A primeira execução teve dois erros ao
criar diretórios temporários por falta de espaço. A repetição com diretório
temporário dedicado passou integralmente. O teste de APK em dispositivo e
a observação de tráfego real ficam para a supervisão.
