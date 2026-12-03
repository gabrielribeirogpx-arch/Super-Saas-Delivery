# Backup externo criptografado do PostgreSQL

O executor gera um dump lógico do PostgreSQL em rede privada, criptografa
com a chave pública `age` e envia a cópia para armazenamento S3 compatível
fora do Railway. O único arquivo temporário do executor já está criptografado.
O objeto recebe uma chave por execução e um SHA-256 para conferência.
Um dump incompleto ou uma falha de criptografia impede o envio.

## Implantação

### Destino no Cloudflare R2

Crie um bucket privado dedicado à homologação, por exemplo
`fomizero-postgres-backups-staging`. Deixe a URL pública `r2.dev` desativada
e mantenha o bucket sem domínio público. Use um bucket separado com
credenciais próprias para produção após validar a recuperação em homologação.

No Cloudflare, em **R2 → Manage R2 API Tokens**, crie uma credencial S3
com **Object Read & Write** restrita ao bucket do executor. Esse perfil
também concede exclusão. Se houver requisito de retenção imutável,
configure uma regra de **Bucket Locks** antes de habilitar a agenda.
Para baixar cópias durante a recuperação, use uma credencial distinta
com **Object Read only**.

Configure no serviço agendado do Railway:

| Variável | Valor de exemplo para homologação |
|---|---|
| `BACKUP_BUCKET` | `fomizero-postgres-backups-staging` |
| `BACKUP_PREFIX` | `postgres` |
| `BACKUP_S3_REGION` | `auto` |
| `BACKUP_S3_ENDPOINT` | `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Access Key ID e Secret Access Key da credencial S3, nas variáveis privadas do serviço. |

Use o endpoint da API S3 exibido pelo Cloudflare, incluindo a jurisdição
quando aplicável. Para homologar, execute com dados fictícios, confira o
SHA-256 do objeto e complete o ensaio de recuperação abaixo.

### Executor no Railway

Use um serviço agendado separado do backend, com raiz em
`/ops/postgres-backup`, no mesmo projeto e ambiente do banco para resolver
o endereço privado. Configure `BACKUP_POSTGRES_MAJOR` na compilação para
corresponder à versão principal do servidor. Em **Fomizero Staging**, use
`18`. A imagem usa `17` por padrão. Confira a versão de produção antes
de configurar seu executor. Configure um executor por
banco, sem política de reinício permanente. Confirme que a cota de disco
comporta o arquivo criptografado e que a execução termina antes do ciclo
seguinte. O horário inicial sugerido é `0 6 * * *` em UTC, equivalente a
03h em São Paulo. Valide carga, disco, duração e volume transferido na
primeira execução antes de habilitar a agenda recorrente.

| Variável | Configuração |
|---|---|
| `BACKUP_POSTGRES_MAJOR` | Versão principal do cliente usada no build Docker. Em homologação, `18`. |
| `PGHOST`, `PGPORT`, `PGDATABASE` | Endereço privado `.railway.internal`, porta interna e banco. |
| `PGUSER`, `PGPASSWORD` | Papel dedicado ao backup e senha no cofre. Conceder leitura do esquema e dos dados necessários ao dump, incluindo objetos novos. |
| `PGSSLMODE`, `PGSSLROOTCERT` | Preferir `verify-full` com a CA adequada. O padrão exige TLS por meio de `require`. |
| `BACKUP_AGE_RECIPIENT` | Chave pública nativa do age, clássica `age1…` ou híbrida pós-quântica `age1pq1…`. Guardar a chave privada em cofre independente, acessível aos responsáveis pela recuperação. |
| `BACKUP_BUCKET`, `BACKUP_PREFIX`, `BACKUP_S3_REGION` | Bucket independente, prefixo exclusivo por ambiente e região. Para R2, usar região `auto` e endpoint S3 HTTPS da conta. |
| `BACKUP_S3_ENDPOINT` | Endpoint HTTPS opcional para armazenamento S3 compatível. Para AWS S3, deixar vazio. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Credencial dedicada com gravação e cancelamento de uploads multipart no prefixo. Usar credencial separada e de leitura no processo de recuperação. |
| `BACKUP_HEARTBEAT_URL` | URL HTTPS opcional de confirmação. Configurar alerta externo por ausência de sinal, por exemplo após 26 horas em uma agenda diária. |
| `BACKUP_DUMP_TIMEOUT_SECONDS` | Tempo limite da geração em segundos, com padrão de 1.800. A falha termina a execução sem enviar o dump incompleto. |

Gerar o par de chaves em estação segura com `age-keygen`. Usar age 1.4
ou superior na recuperação de backups com chave pós-quântica. Armazenar e
testar a chave privada antes de iniciar a agenda. Definir retenção,
versionamento ou política de retenção imutável com o responsável pelo
bucket. Começar com uma janela de retenção acordada e gerida pelo bucket.
Revisar permissões, tabelas com RLS, sequências e extensões em homologação.
O dump não inclui arquivos do R2 usados pelo produto, roles globais, WAL
ou outros bancos do cluster. Documentar esses itens separadamente.

## Recuperação

1. Em um ambiente autorizado e segregado do aplicativo, criar um PostgreSQL
   vazio com versão compatível, extensões necessárias e acesso restrito.
   O alvo de ensaio deve ser descartável e independente do banco de origem.
2. Baixar o objeto com a credencial de leitura e comparar `sha256sum` com
   os metadados do objeto. Montar a chave de recuperação como arquivo privado
   no ambiente isolado.
3. Restaurar primeiro pelo endpoint local do banco isolado. Substituir
   somente o caminho do arquivo e os identificadores do banco descartável.
   Usar um shell com `pipefail` para detectar erro do decifrador ou da
   restauração e descartar o ambiente se algum comando falhar.

   ```bash
   set -o pipefail
   age --decrypt --identity /caminho/privado/chave-age /caminho/copia.dump.age |
     pg_restore --host 127.0.0.1 --dbname fomizero_restore_test \
       --no-owner --no-privileges --single-transaction --exit-on-error
   ```

4. Conferir revisão Alembic, tabelas, contagens, integridade e dois cenários
   de negócio em modo isolado. Reaplicar papéis e privilégios conforme o
   ambiente. Registrar duração, timestamp da cópia e resultado. Liberar
   integração e tráfego somente após uma decisão explícita de recuperação.

Uma agenda diária visa uma janela de perda de até 24 horas com a última cópia
bem-sucedida. A duração real da recuperação deve ser medida em homologação.
Ao reverter, parar a agenda, manter as cópias existentes e revogar a
credencial do executor conforme o plano de retenção. Preservar a chave de
recuperação até vencer a última cópia que depende dela.
