# Ручная выкладка в dev

В GitHub Actions есть три workflow: **Deploy dev backend**, **Deploy dev frontend**
и **Deploy dev db**. Каждый обновляет один контейнер в общем Compose-проекте
`ivi-dev`.

## Выкладка через SSH

Выберите `connection=ssh`, чтобы запустить джобу на GitHub-hosted runner.
Dev-хост должен быть доступен по SSH с этого runner. На dev-хосте нужен
Docker Engine, а пользователь SSH должен запускать `docker info` без `sudo`.

В **Settings → Environments → dev** добавьте:

| Тип | Имя | Значение |
| --- | --- | --- |
| Variable | `DEV_SSH_HOST` | DNS-имя или IPv4 dev-хоста, без схемы и порта |
| Variable | `DEV_SSH_USER` | Linux-пользователь для выкладки |
| Variable | `DEV_SSH_PORT` | По умолчанию `22` |
| Variable | `DEV_SSH_KNOWN_HOSTS` | Проверенный публичный ключ SSH-сервера в формате `known_hosts` |
| Secret | `DEV_SSH_PRIVATE_KEY` | Приватный ключ OpenSSH без парольной фразы, целиком |

Добавьте публичную часть ключа выкладки в `~/.ssh/authorized_keys`
пользователя на dev-хосте. Для `DEV_SSH_KNOWN_HOSTS` получите публичный ключ
сервера через доверенный доступ, например из `/etc/ssh/ssh_host_ed25519_key.pub`.
Впишите перед ним имя хоста для порта 22 или `[хост]:порт` для другого порта.
Пример записи — `dev.example.com ssh-ed25519 AAAA…`.

В обоих режимах Compose обновляет один проект `ivi-dev`. В режиме SSH
контекст сборки отправляется в Docker на dev-хосте по SSH. Сертификаты
Let’s Encrypt и том PostgreSQL остаются на сервере. Устанавливать
GitHub runner на dev-хост и открывать TCP-порт Docker не требуется.

[Docker Docs — подключение к Docker Engine через SSH](https://docs.docker.com/engine/security/protect-access/#use-ssh-to-protect-the-docker-daemon-socket)

## Создание runner на dev-хосте

Понадобятся права владельца организации `AI-Calls-Think-Faster` и доступ к
выделенному Linux-серверу с systemd, Docker Engine и Docker Compose с
поддержкой `up --wait`. Runner сам подключается к GitHub по исходящему HTTPS
и запускает Docker на dev-хосте. Для выкладки через этот runner SSH-ключ в
GitHub не требуется.

### Создайте группу в GitHub

1. В настройках организации откройте **Actions → Runner groups → New runner group**
   и создайте группу `ivi-dev`.
2. В **Repository access → Selected repositories** разрешите доступ репозиторию
   `ai-calls-work`.
3. В **Workflow access → Selected workflows** укажите общий workflow из основной
   ветки. Именно в нём определена джоба, которая использует runner.

```text
AI-Calls-Think-Faster/ai-calls-work/.github/workflows/deploy-dev-container.yml@main
```

[GitHub Docs — управление группами runner](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access)

### Зарегистрируйте runner на сервере

1. В настройках организации откройте **Actions → Runners → New runner →
   New self-hosted runner**. Выберите **Linux** и архитектуру dev-хоста.
2. Под учётной записью Linux, от которой будет работать служба, выполните
   команды из блока **Download** на странице GitHub. Страница подбирает версию,
   архив и контрольную сумму для выбранной архитектуры.
3. В каталоге распакованного runner выполните показанную GitHub команду
   `./config.sh`, добавив `--runnergroup ivi-dev --labels ivi-dev`.
   Используйте URL организации и временный регистрационный токен со страницы
   GitHub. Токен действует один час. Если runner уже зарегистрирован, проверьте
   его группу и метку в настройках организации.

Под той же учётной записью проверьте доступ к Docker и наличие Compose:

```bash
docker info
docker compose version
```

[GitHub Docs — добавление runner](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners#adding-a-self-hosted-runner-to-an-organization) · [GitHub Docs — метки runner](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/apply-labels)

### Запустите службу с автозапуском

Если `./run.sh` уже работает в терминале, остановите его через **Ctrl+C**.
Из каталога runner выполните:

```bash
sudo ./svc.sh install "$(id -un)"
sudo ./svc.sh start
sudo ./svc.sh status
```

`install` выполняется один раз и включает автозапуск. После запуска службы
SSH-сессию можно закрыть. Проверьте, что служба активна, а runner в
**Settings → Actions → Runners** имеет статус **Idle** и метку `ivi-dev`.
Для остановки службы используйте `sudo ./svc.sh stop`.

[GitHub Docs — запуск в качестве службы](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/configure-the-application?platform=linux)

## Настройка окружения GitHub

- В **Settings → Environments → dev** разрешите деплой из основной ветки.
  В **Environment secrets** добавьте `POSTGRES__PASSWORD` и хотя бы один ключ провайдера поиска.
  Основной провайдер использует `ITMAI_API_KEY`, резервный — `GROQ_API_KEY`. В **Environment variables** доступны `POSTGRES__USER` и
  `POSTGRES__DB` (оба по умолчанию `ivi`), `FRONTEND_PORT` (`8080`),
  `VITE_USE_MOCKS` (`false`) и `LLM_BASE_URL` (`https://api.groq.com/openai/v1`).
  Смена переменных и секретов применяется при следующей выкладке соответствующего сервиса.
- Добавьте правила GitHub для тегов релизов, запрещающие перенос и удаление
  опубликованных версий. При необходимости настройте подтверждение выкладки
  через правила окружения `dev`.

## HTTPS для фронтенда

Если сертификат выпущен Certbot на dev-хосте, задайте переменные окружения
`dev` в GitHub:

| Переменная | Значение |
| --- | --- |
| `FRONTEND_DOMAIN` | Домен из сертификата, например `dev.example.com`. Укажите только имя хоста, без схемы, порта и пути. |
| `FRONTEND_CERT_NAME` | Необязательно. Имя сертификата, если папка отличается от домена, например `dev.example.com-0001`. Посмотреть имя можно через `sudo certbot certificates`. |
| `FRONTEND_HTTPS_PORT` | Необязательно. Порт на dev-хосте, по умолчанию `443`. |

Убедитесь, что DNS указывает на dev-хост, HTTPS-порт доступен клиентам и
свободен на сервере. Если этот порт уже занимает прокси на хосте, можете
оставить `FRONTEND_DOMAIN` пустой и завершать TLS на прокси, направив запросы
на `127.0.0.1:8080` или свой `FRONTEND_PORT`.

Запустите **Deploy dev frontend** с тегом, который включает настройку HTTPS.
Джоба подключит Compose-файл `deploy/compose.dev.tls.yaml`, смонтирует
каталоги выбранного сертификата из `/etc/letsencrypt/live/` и
`/etc/letsencrypt/archive/` только для чтения и проверит конфигурацию Nginx
перед заменой контейнера. Nginx читает `fullchain.pem` и `privkey.pem` с
dev-хоста. Закрытый ключ хранится на сервере. HTTP на loopback остаётся
доступен для проверки контейнера и локального прокси.

После автоматического обновления сертификата перечитайте его в работающем
Nginx. В deploy-hook Certbot для этого сертификата можно использовать
следующие команды. Docker Compose присваивает контейнеру указанные метки.

```sh
for container in $(docker ps -q \
  --filter label=com.docker.compose.project=ivi-dev \
  --filter label=com.docker.compose.service=frontend); do
  docker exec "$container" nginx -s reload
done
```

[Хранение и обновление сертификатов в Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html#where-are-my-certificates) · [Настройка HTTPS в Nginx](https://nginx.org/en/docs/http/configuring_https_servers.html)

## Запуск

1. После слияния изменений в основную ветку опубликуйте новый Git-тег на нужном
   коммите, например `v0.1.0` или `v0.1.0-rc.1`. При первом запуске тег должен
   включать файлы контейнеризации и Compose. Workflow доступны после слияния в
   основную ветку.
2. В **Actions** откройте workflow нужного контейнера. Нажмите **Run workflow**,
   оставьте основную ветку, введите точный тег в **version** и выберите
   **connection** — `runner` или `ssh`.
3. Дождитесь успешного завершения. В логах проверки указаны тег и SHA, в логах
   деплоя — состояние контейнера. На новом хосте запустите `db`, затем
   `backend` и `frontend`. Сайт слушает на loopback dev-хоста, по умолчанию
   `http://127.0.0.1:8080`. Для внешнего доступа подключите существующий прокси
   хоста.

При запуске workflow проверяет тег и его принадлежность основной ветке,
затем собирает выбранный контейнер из точного SHA и ждёт его готовности.
Compose не перезапускает зависимости. Данные PostgreSQL хранятся в томе
`ivi-dev_pgdata`. Импорт каталога и изменения схемы выполняются отдельно.
Значения PostgreSQL при создании БД действуют только для пустого тома, поэтому
смену пароля существующей БД нужно согласованно применить к роли и backend.

Для отката приложения запустите тот же workflow с предыдущим совместимым тегом.
Перед сменой версии БД проверьте совместимость данных и наличие резервной копии.
Тег фиксирует исходники, а окружение задаёт конфигурацию запуска.

Перед первым запуском API выполните сид по [инструкции стенда](../../backend/README.md#стенд-и-импорт-каталога). В окружение GitHub `dev` добавьте secrets `ITMAI_API_KEY`, `AUTH__JWT_SECRET`, `AUTH__RESET_CODE_SECRET` и переменную `CORS_ORIGINS` с JSON-массивом разрешённых адресов фронтенда.

После запуска бэкенда workflow выполняет `python -m scripts.check_live_search` в его контейнере. Запрос «Полосатый рейс» должен вернуть карточку `(movie, 19761)` из дампа, запрос про атмосферу морских путешествий — непустую выдачу; у обоих ответов `request_id` совпадает с заголовком `X-Request-ID`. Затем парсер обращается к провайдеру без кэша LLM. Вызов эмбеддера на запросе проверяется по трассе, когда в ней появятся `retrieval_method` и `models`; до этого скрипт сообщает, что не проверял его. Ошибка проверки помечает выкладку как неуспешную, контейнер остаётся работать для диагностики.
