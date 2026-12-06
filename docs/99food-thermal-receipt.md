# 99Food Marketplace · comprovante térmico e valores

O painel do KDS abre o comprovante de um aceite confirmado em 58 ou 80 mm, com CSS de impressão dedicado e margem de 3 mm. Reabrir usa GET, sem alterar aceite ou caixa. O ID longo é exibido como texto. O comprovante tem o número de conferência em campo separado.

O [contrato oficial](https://developer-food.99app.com/pt-BR/openapi), seção Food → Order API → Get Order Details, documenta `pay_method=1` para online, `pay_method=2` para offline e `pay_channel=153` para dinheiro. O texto de `shop_paid_money` também menciona `pay_type=2`; a identificação usa o canal de dinheiro explicitamente documentado, pois offline abrange outros canais. A inconsistência online + canal dinheiro é exibida como indeterminada.

- Subtotal e frete são `order_price` e `delivery_price`. Frete original é `store_charged_delivery_price`. Os descontos de itens, entrega e cupons são independentes na apresentação.
- O total do cliente vem de `real_pay_price`; frete e promoções não são reaplicados. Taxa de serviço, complemento de pedido mínimo e reembolso aparecem quando oferecidos. `real_price`, demais ajustes de repasse e o saldo a cobrar do consumidor ficam fora deste comprovante.
- Em dinheiro, `shop_paid_money` é a previsão de valor do entregador à loja e pode estar ausente antes da atribuição do entregador. Não é prova de recebimento nem saldo devido pelo consumidor. O texto público menciona Confirm Cash Payment, mas nesta consulta não se confirmou seu contrato operacional (método, endpoint, elegibilidade e efeito). A ação fica bloqueada.
- O JSON entrega centavos como texto decimal, inclusive zero e inteiros acima da faixa exata do JavaScript. A formatação usa divisão inteira no servidor. Campos ausentes continuam ausentes. Total ausente bloqueia novo aceite pelo painel, mas o comprovante de pedido já aceito mostra a ausência.
- Produção permanece desligada. Para reversão, desligar somente o painel e preservar vínculos e tentativas. Sandbox, iFood e comprovantes nativos usam os fluxos existentes.

## Conferência física antes do piloto

Abrir o PDF sintético correspondente ao rolo e selecionar papel de 58 mm ou 80 mm, escala **100% / tamanho real**, cabeçalhos e rodapés desativados. Imprimir duas vezes e comparar a sequência completa de 19 dígitos, o número de conferência, a última linha e a legibilidade nas bordas. Ajustar apenas a configuração de papel/margens do driver se a área útil for menor. PDF do Chromium é evidência digital. O corte da guilhotina, margens da impressora e densidade térmica exigem a impressora de Gabriel. Antes de incluir dinheiro no piloto real, confirmar o contrato operacional específico e exercitá-lo em homologação, separado do aceite e do caixa.
