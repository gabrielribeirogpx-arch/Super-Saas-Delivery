# Central de Operações do Fomizero

A rota `/operacoes` abre na visão geral do Super Admin. A navegação lateral reúne lojas, assinaturas e planos, financeiro, chamados, integrações, monitoramento, relatórios e equipe. O sino abre os filtros correspondentes a cada alerta. Em telas menores, a navegação rola horizontalmente e as tabelas podem ser lidas como cartões.

## Implementação

- `super_saas_frontend/app/operacoes/page.tsx` concentra navegação, identidade da sessão, busca de lojas, filtros por situação e plano, e abertura da ficha em diálogo.
- `Overview.tsx` contém indicadores, série de cadastros, saúde da plataforma, alertas e atividades. `CommercialWorkspace.tsx` reúne assinaturas, catálogo, eventos de cobrança e equipe.
- `SupportCases.tsx`, `Food99Pending.tsx` e `food99Retry.tsx` atualizam os indicadores após operações locais. A ficha reaproveita recuperação de acesso, cobrança, chamados, integrações, diagnóstico de pedido e histórico. A fila de chamados e as pendências 99Food continuam nos módulos correspondentes.
- `app/routers/platform_overview.py` reúne as novas consultas. `app/main.py` registra o roteador. `app/routers/platform_operations.py` amplia o GET /stores com os filtros opcionais `active` e `plan` e compartilha a regra de pendências 99Food. O esquema atual é suficiente para esta entrega.
- O painel usa Next.js, React Query, Tailwind, Lucide, Recharts, FastAPI e SQLAlchemy existentes. As agregações ocorrem no banco. Lojas, assinaturas e cobranças usam paginação por cursor. As requisições de cada módulo ocorrem sob demanda, sem polling ou chamadas externas aos provedores no painel inicial.

## Endpoints e métricas

| GET em `/api/platform/operations` | Dados e critérios |
| --- | --- |
| `/overview` · lojas | Total de registros em `Tenant`, com ativas e inativas por `is_active`. Cadastros são agrupados nos últimos 12 meses pelo horário de Brasília. |
| `/overview` · assinaturas | Vigentes têm status ativo, plano habilitado e período vigente, conforme as datas preenchidas. Testes também exigem loja ativa e consideram o menor vencimento informado. Vencimentos de testes até sete dias entram nos alertas. |
| `/overview` · inadimplência | Assinaturas em atraso divididas pela soma de vigentes e em atraso. Quando a base é vazia, o indicador fica indisponível. |
| `/overview` · cancelamentos | Eventos `subscription.canceled` na auditoria durante o mês civil de Brasília. |
| `/overview` · chamados | Chamados criados no mês, agrupados pela situação atual. O selo do menu conta todos os chamados ainda não resolvidos. |
| `/overview` · alertas e atividades | Atrasos, testes próximos do vencimento e falhas pendentes da 99Food no ambiente de teste configurado. As cinco atividades recentes combinam cadastros, abertura de chamados e eventos de assinatura disponíveis na auditoria. |
| `/commercial` | Assinaturas por situação e catálogo de planos, com atalho para lojas vinculadas. |
| `/billing-events` | Metadados de eventos de cobrança SaaS em produção, com situação de verificação e processamento. |
| `/team` | Operadores configurados e permissões de atendimento, recuperação de acesso e reprocessamento 99Food. |

As rotas globais exigem sessão administrativa e inclusão explícita em `FOMIZERO_PLATFORM_OPERATOR_IDS` no backend. As respostas recebem `Cache-Control: private, no-store`. A API de cobrança seleciona campos operacionais e a de equipe consulta apenas os operadores configurados. Os fluxos por loja continuam sujeitos ao escopo do estabelecimento e às permissões específicas da ação.

## Limites dos dados e dependências

- O MRR e sua evolução exigem preço recorrente contratado por assinatura, moeda, periodicidade e histórico de vigência. O catálogo atual guarda planos e mapeamentos comerciais, mas não garante esses dados para cada contrato.
- A evolução da base usa novos cadastros por mês. A base ativa histórica, as comparações mensais de situação, a conversão de testes e o churn retrospectivo dependem de histórico confiável de transições e de uma referência comercial por competência.
- O painel de saúde verifica a resposta administrativa e as consultas ao banco. PDV, cardápio, parceiros e entregas exigem telemetria própria para indicar disponibilidade. Os diagnósticos de iFood e 99Food continuam disponíveis na ficha. Um inventário global de vínculos e incidentes depende de registros abrangentes por ambiente e integração.
- A gestão comercial e de equipe é consultiva. Alterações de plano, suspensão, cancelamento e concessão de permissões dependem de fluxos próprios com confirmação e auditoria. Último acesso depende de um registro confiável de login por loja.
- Configurações globais e Central de Ajuda interna dependem de funcionalidades e conteúdo de operação. A ajuda dos restaurantes fica em `/ajuda`.

## Validação

O teste `tests/test_platform_overview.py` cobre sessão ausente, operador sem autorização, resposta privada, filtros e exclusão das assinaturas com vigência expirada. A validação inclui regressões de plataforma, 99Food, Hotmart, recuperação de acesso e frontend. O build de produção local encontrou falta de espaço em disco. O repositório não configura lint para o frontend.

- TypeScript passou com `tsc --noEmit`. A validação local resolveu a dependência `@playwright/test` do teste existente em um diretório temporário.
- `npm test` passou com 49 testes.
- Os 94 cenários de backend selecionados passaram em execuções complementares. Dois cenários de recuperação foram repetidos após liberar espaço.
- O teste no Chromium, com respostas simuladas somente no ambiente local, passou em desktop (1440 px) e celular (390 px). Verificou carregamento do gráfico, navegação, sino, filtro, modal com Escape e acesso restrito, sem erros JavaScript. A autorização e os cálculos também foram validados separadamente pela API com banco de teste.
