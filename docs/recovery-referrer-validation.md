# Política de referência nas páginas de recuperação

As páginas de redefinição de senha do administrador e do entregador servem
`Referrer-Policy: no-referrer`. O recorte preserva o contrato dos links, as
rotas da API e o fluxo de recuperação. As páginas de login e de rastreamento
ficam fora dessa regra de cabeçalho.

## Evidência local

- Build de produção com a versão fixada do Next.js, 15.5.29, iniciado em
  loopback a partir da saída standalone. As duas páginas de recuperação
  responderam HTTP 200 com `Referrer-Policy: no-referrer`. O login do
  entregador respondeu sem a regra.
- Vinte testes de recuperação de administrador e entregador passaram no
  backend local. As fixtures usam dados sintéticos e substituem o envio
  externo por um provedor simulado.
- Cinco testes de frontend passaram, incluindo a regra de cabeçalho, o proxy
  de cliente e a configuração de PWA.

## Revisão em homologação e reversão

Após autorização para publicar em homologação, verifique o cabeçalho nas
duas respostas HTML e confirme o fluxo com uma fixture de recuperação
sintética, usando um provedor de e-mail simulado. Confira também o retorno
ao login após redefinir a senha.

Para reverter, remova as duas regras de cabeçalho e o teste que exige sua
presença. O recorte não depende de alterações em banco ou em configuração
dos ambientes.
