# Proposta offline da Fase 5

Protótipo local somente de classificação. Recebe metadados sintéticos em
memória e não abre logs, rede, chaves, armazenamento, banco ou serviços.
Não há agendamento nem canal de aviso. A tolerância usada nos testes é
uma fixture e não define uma política operacional.

Na raiz do repositório, execute o teste offline:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s docs/backup-observation -v
```
 A saída separa agenda,
execução, armazenamento, restauração, prazo e saúde do próprio observador.
Atraso da evidência é diferente de início atrasado e de falha
confirmada. Uma leitura incompleta fica separada de uma consulta concluída
sem evidência. A classificação exige uma janela e horários com fuso. Um
início anterior ao horário agendado ou posterior à observação não comprova
a execução daquela janela. Resultado de armazenamento ou restauração precisa apontar para
a execução identificada. Uma execução anterior não comprova a janela atual.

## Fontes e ordem da evidência

- O código do executor emite uma linha de nível INFO para stdout depois
  de concluído o upload. Ela registra identificador do objeto e tamanho.
  Para evidência compartilhável, retenha a confirmação, hora, tamanho e
  uma referência sanitizada. O código também grava o SHA-256 nos metadados
  do objeto. O manifesto ou o conteúdo do dump não é necessário para uma
  coleta futura somente de metadados.
- O heartbeat opcional ocorre depois da confirmação de upload. Se o
  heartbeat falhar, o job pode sair com erro depois de armazenar a cópia.
  Status do job, armazenamento e alerta são sinais separados.
- A restauração tem evidência própria, proveniente de ensaio segregado.
  Só se atribui o resultado à cópia que o ensaio verificou.
- Às 03h11 de Brasília, o relato da supervisão observava apenas entradas
  de ontem na lista de deploys. Isso deixa a execução de hoje sem
  evidência naquela fonte e naquele horário. Não prova que ela não rodou.

Na próxima revisão, primeiro aprovar a fonte de eventos de execução, o
acesso apenas aos metadados, a tolerância e o formato sanitizado. Depois,
validar a associação entre uma janela e seu job sem emitir notificações.

Fontes: [executor versionado](https://github.com/gabrielribeirogpx-arch/Super-Saas-Delivery/blob/4640b02574ea1369069b53ed99e3c73e1cf48fce/ops/postgres-backup/backup.py#L159) e [runbook](https://github.com/gabrielribeirogpx-arch/Super-Saas-Delivery/blob/4640b02574ea1369069b53ed99e3c73e1cf48fce/ops/postgres-backup/README.md).

A documentação do Railway confirma que o cron usa UTC e que uma execução
anterior ainda ativa pode afetar a janela seguinte. São regras gerais da
plataforma. Nenhuma delas estabelece o que aconteceu na janela informada.
[Documentação do Railway](https://docs.railway.com/cron-jobs)

## Proposta de operação para revisão

| Aspecto | Escopo mínimo proposto | Evidência disponível |
| --- | --- | --- |
| Fonte de agenda e execução | Metadados somente leitura do cron e do job no Railway. Coletar janela UTC, referência do job, início e estado. | Configuração da agenda comprovada anteriormente. Execução da janela específica depende de fonte e associação verificadas. |
| Armazenamento | Reaproveitar a confirmação que o executor emite após o upload. Um operador autorizado pode conferir apenas timestamp, tamanho e presença do digest nos metadados do objeto. | Código versionado. Acesso e coleta efetiva continuam pendentes. Nenhuma leitura de objeto ou de credencial pelo observador. |
| Responsável e destino | Responsável operacional proposto: plantonista de infraestrutura/backups. Destino proposto: canal privado de operações com o titular e um suplente. Registrar nomes, destino e recebimento em revisão operacional. | O executor tem heartbeat opcional. Responsável, destino e entrega reais ainda precisam ser confirmados. |
| Retenção | Propor 30 dias para evidências sanitizadas do observador, sujeitos à aprovação. Prazos de logs e objetos de backup devem ser registrados separadamente a partir de políticas verificadas. | A política efetiva de logs e bucket não foi comprovada. O protótipo não persiste a saída. |
| Restauração | Exercício separado com banco sintético descartável e extensão/versão compatíveis. Conferir digest, revisão do schema, integridade e cenários funcionais. Medir duração e correlacionar com a cópia ensaiada. | O classificador reconhece uma evidência ligada à execução certa. O exercício e as metas operacionais precisam de validação separada. |

Autorize a coleta de metadados antes de integrar qualquer fonte. Conserve
somente referências sanitizadas, horários, status e resultados. A tabela
de evidências deve indicar explicitamente cada campo desconhecido. Valide
manualmente a classificação com uma janela completa antes de decidir sobre
agendamento, retenção ou entrega de alertas.

A proposta está em `docs/backup-observation`, fora do diretório de build
`ops/postgres-backup`. O Dockerfile copia somente `backup.py`, que continua
sendo o ponto de entrada. Nenhum código do observador é incorporado à imagem
ou ligado ao cron. Para reverter a proposta, remova este diretório.
