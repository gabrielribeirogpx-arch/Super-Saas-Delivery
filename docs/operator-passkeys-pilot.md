# Piloto de passkeys na Central de Operações

O piloto se aplica a operadores convidados que usam a tela de acesso da
Central. A migração adiciona as colunas necessárias e preserva as contas
existentes. A ativação depende de um domínio HTTPS em homologação.

Configure `FOMIZERO_PLATFORM_WEB_ORIGIN` com o endereço do frontend de
homologação, usado nos links por e-mail. Configure também
`FOMIZERO_PLATFORM_PASSKEY_ORIGIN` com a mesma origem HTTPS, sem caminho.
O fluxo usa o hostname completo como RP ID. Domínios de produção ou de
outras lojas não podem confirmar desafios emitidos no piloto.

## Validação em homologação

1. Use contas fictícias. Abra um convite, defina a senha e cadastre uma
   passkey no dispositivo. Confirme o acesso e a trilha de auditoria.
2. Saia e entre novamente com senha e passkey. Teste um navegador móvel
   e um desktop. Confira que o acesso não é concedido enquanto a segunda
   etapa está pendente. Se o desafio expirar, reinicie o fluxo.
3. Redefina a senha de uma conta cadastrada. A recuperação exige a passkey
   existente para abrir a nova sessão e invalida a sessão anterior.
4. Revogue um operador de teste e confirme que a sessão e desafios pendentes
   deixam de funcionar. Confira a autorização por loja e o perfil.
5. Confirme que o fluxo de restaurante e o acesso legado dos proprietários
   continuam operacionais enquanto a nova identidade de plataforma é preparada.

6. Antes de ativar a configuração, entre com uma conta fictícia usando apenas
   senha. Depois da ativação, confirme que a sessão anterior recebe 401 ao
   consultar ou alterar chamados. Use o link de configuração de senha para
   concluir o cadastro da passkey e abrir uma nova sessão.

## Limites e reversão

Esta etapa suporta uma passkey por operador. A recuperação da perda da
última passkey, credenciais de reserva, migração dos proprietários e nova
confirmação de ações administrativas são etapas seguintes. Use contas
fictícias durante o piloto. A perda do único fator bloqueia a conta.

Sem a variável do piloto, contas que nunca iniciaram o cadastro continuam
no login prévio. Os operadores já inscritos continuam exigindo passkey.
Para parar o piloto em homologação, preservar o schema, encerrar o acesso
das contas inscritas e só então reverter o aplicativo. Evitar liberar sessões
de senha para contas que já passaram a exigir passkey.

## Proprietário da Central em homologação

Configure `FOMIZERO_PLATFORM_OWNER_ORIGIN=https://operacoes.staging.fomizero.com.br`
no backend de homologação para habilitar o login direto de proprietário nessa
origem. Inclua o ID de um administrador da base fictícia nas duas listas
`FOMIZERO_PLATFORM_OWNER_IDS` e `FOMIZERO_PLATFORM_OPERATOR_IDS`.
Use `/operacoes/acesso` e selecione o acesso de super admin para emitir o
convite de teste. Cada navegador mantém sua sessão no host em que fez login.

A homologação pode exigir a sessão dedicada do super admin na Central com
`FOMIZERO_PLATFORM_OWNER_REQUIRE_DEDICATED_SESSION=1`. Habilite a opção
depois de confirmar que a conta entra pela aba **Super admin** em
`/operacoes/acesso`. Confira que a sessão do painel de loja continua
válida no painel e perde acesso às APIs da Central. Para restaurar o
comportamento anterior, remova a variável. Essa opção ainda usa o login
de super admin por senha.

## Passkey do super admin

1. Publique a migração e confirme o login dedicado no endereço de homologação.
2. Gere um código de ativação aleatório de 32 bytes, codificado em Base64 URL
   sem preenchimento. Guarde o código localmente e configure apenas seu
   SHA-256 hexadecimal em `FOMIZERO_PLATFORM_OWNER_ENROLLMENT_DIGEST` no
   backend de homologação. A configuração passa a exigir a passkey na Central
   para os super admins. Use um código diferente em cada ambiente.
3. Na aba **Super admin**, entre com a senha e o código de ativação. Cadastre
   a passkey e guarde o código de recuperação mostrado ao finalizar. Remova a
   configuração de ativação após cadastrar os super admins autorizados.
   Contas cadastradas continuam exigindo a passkey.
4. Saia e entre novamente com senha e passkey. Teste também a opção
   **Usar código de ativação ou recuperação** com uma conta de teste. A
   recuperação exige a senha e o código guardado, substitui a passkey, emite
   um novo código e invalida sessões anteriores da Central. O código anterior
   continua válido até a conclusão do cadastro da nova passkey.
5. Confirme que a sessão do painel da loja funciona no painel e não dá acesso
   à Central para um super admin cadastrado.

Se a senha, a passkey ou o código de recuperação forem perdidos, preserve
os fatores restantes. A perda simultânea da passkey e do código exige
recuperação administrativa fora do fluxo de login. Evite reverter a aplicação
para uma versão que ainda não exige passkey após cadastrar contas.

## Confirmação de ações sensíveis

Para super admins com passkey cadastrada, enviar convites, editar permissões,
revogar operadores e iniciar a recuperação de acesso de usuários de loja
exigem uma confirmação adicional por passkey. A confirmação vale por cinco
minutos na sessão da Central em que foi realizada e não altera a validade
dessa sessão.

Em homologação, entre como super admin, abra **Equipe e permissões** e
inicie uma ação com um operador fictício. Cancele a solicitação de passkey
e confirme que a ação não foi concluída. Repita e confirme com a passkey.
Após sair e entrar novamente, ou após cinco minutos, a próxima ação
sensível deve pedir a confirmação outra vez.
