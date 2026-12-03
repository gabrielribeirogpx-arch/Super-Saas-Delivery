# Convites para a equipe de operações

- Configure `FOMIZERO_PLATFORM_OWNER_IDS` com os IDs administrativos autorizados a convidar e revogar operadores. Esses IDs também precisam constar em `FOMIZERO_PLATFORM_OPERATOR_IDS`. Titulares de restaurantes e operadores legados comuns não podem gerenciar a equipe.
- Configure `FOMIZERO_PLATFORM_WEB_ORIGIN` com a origem HTTPS da interface, por exemplo `https://operacoes.fomizero.com.br`, e configure `RESEND_API_KEY` no backend. Use o mesmo endereço para abrir os links de acesso dos convidados. A interface precisa encaminhar `/api/platform/team/*` ao backend, como já faz o proxy do Next.js para rotas da API.
- Aplique a revisão Alembic `20261202_11_platform_password` antes de usar a funcionalidade.

Na página **Central de Operações → Equipe e permissões**, use **Convidar operador** e indique nome, e-mail e perfil. Os IDs das lojas são opcionais. O operador pode entrar só com o e-mail e consultar chamados após a autorização de uma loja. O convite vale três dias. O operador aceita o convite, cria a senha e passa a entrar com e-mail e senha em `/operacoes/acesso`. A opção **Criar ou recuperar senha** também serve para contas já ativadas antes desta mudança. O link de recuperação vale 15 minutos. Convites e links de recuperação são de uso único. Cada conta usa uma sessão por vez, com duração de oito horas.

**Atendimento** consulta, assume, responde e atualiza chamados das lojas autorizadas. **Consulta** acompanha os chamados dessas lojas em modo de leitura. A área dos convidados é dedicada à fila de suporte. Os perfis convidados não têm acesso a finanças, dados globais, recuperação de acesso de clientes e ações de integração.

Revogar um acesso encerra a sessão e libera os chamados ainda em andamento. Reduzir o escopo libera os chamados das lojas removidas. Mudar o perfil para Consulta libera os chamados em andamento antes atribuídos à pessoa. Convites, confirmações de acesso, alterações de permissão e revogações ficam em **Auditoria da equipe**.

O endereço oficial da equipe é `https://operacoes.fomizero.com.br/acesso`. Depois de publicar o frontend com essa rota, atualize `FOMIZERO_PLATFORM_WEB_ORIGIN` no backend. Os links já emitidos continuam usando a origem e o caminho anteriores.
