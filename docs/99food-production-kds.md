# 99Food Marketplace · piloto no KDS

O painel na área Cozinha é separado do Sandbox. Exige as chaves de recebimento e KDS, ambas desligadas por padrão, app de produção configurado, operador/admin/owner autorizado e vínculo verificado e ativo do tenant. As referências de ingress entram na lista sem replicar pedidos nativos. O detalhe e o comprovante são lidos novamente com token específico de app e loja, incluindo recuperação de token na leitura. O aceite depende do clique explícito e usa a tentativa durável anterior. A auditoria na mesma transação guarda operador interno, tenant e ID do pedido, sem dados do cliente ou credenciais. Uma resposta ambígua não autoriza outro POST.

## Checklist oficial

- Antes de publicar, valide com [Before Going Live e Get Order Details](https://developer-food.99app.com/pt-BR/openapi). O comprovante inclui o ID completo da 99Food como texto, o número de conferência (`order_index`), itens e modalidade. Reabrir o comprovante faz somente leitura. O operador imprime pelo navegador.
- O total vem do `real_pay_price` oficial em centavos. As promoções de itens, de entrega e cupons são apresentadas separadamente como informadas pelo provedor. O painel não soma essas parcelas, não recalcula o preço e não usa esse resumo como conciliação financeira.
- Dinheiro (`pay_type=2`) exibe `shop_paid_money` quando fornecido, sem converter ausência em zero. O valor pode aparecer só após a atribuição do entregador. A confirmação de recebimento do dinheiro e o processamento integral da estrutura de preços seguem pendentes, portanto este recorte isolado ainda não satisfaz todo o checklist.
- Modalidades reconhecidas: retirada, entrega pela plataforma e entrega pela loja. O recorte não usa endereço, não aciona logística nem escreve em pedidos nativos, iFood ou Sandbox.

Antes do piloto, verificar o mesmo fluxo no navegador e a impressão física com a loja de homologação configurada para aceite manual, usando mapeamento e credencial oficiais já autorizados. Fechar confirmação de dinheiro e estrutura financeira completa antes de liberar os respectivos cenários. Para reversão do painel, desligar somente a chave do KDS e preservar os recibos, vínculos e tentativas duráveis.
