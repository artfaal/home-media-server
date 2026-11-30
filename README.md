# Home Media Server

Torrent Manager — Telegram-бот для одного владельца. Бот принимает `.torrent` и magnet-ссылки, предлагает выбрать одну из четырёх папок и показывает очередь Transmission. В списке бота первыми идут раздачи, добавленные последними. В карточке раздачи доступны пауза и продолжение. Уведомления «Готово» и «Ошибка» приходят по раздачам, добавленным через бота.

## Настройка

Нужны macOS, Python 3.11+ и Transmission 4.1+ с доступным JSON-RPC. Запускайте бота на том же хосте, что и Transmission. У обоих процессов должны совпадать пути к папкам загрузки.

При первой установке создайте окружение Python и защищённый каталог состояния. Команды выполняются из корня репозитория.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r torrent-manager-requirements.txt
mkdir -m 700 -p "$HOME/.config/torrent-manager"
install -m 600 torrent-manager.example.toml "$HOME/.config/torrent-manager/config.toml"
```

Заполните `config.toml`:

- `telegram_owner_id` — числовой ID владельца в Telegram. Команды и кнопки работают только в его личном чате с ботом.
- `telegram_token` — токен Telegram-бота. Храните файл конфига вне Git с правами `600`.
- `state_path` — абсолютный путь к локальной базе SQLite в существующем каталоге, например `/Users/имя/.config/torrent-manager/state.sqlite3`.
- `transmission.url` — полный адрес RPC. Пример конфига использует loopback. Если Transmission требует аутентификацию, заполните `username` и `password`.
- `volumes.stuff` и `volumes.cold` — точки монтирования, UUID томов и абсолютные пути к существующим папкам `movies` и `series`. UUID берите из поля `VolumeUUID` в выводе `diskutil info -plist /Volumes/stuff` и `diskutil info -plist /Volumes/COLD`. Используйте фактический регистр пути.

## Запуск вручную

```sh
.venv/bin/python -m torrent_manager --config "$HOME/.config/torrent-manager/config.toml"
```

Запускайте один экземпляр. Команда `/start` открывает подсказку, `/queue` — очередь. Пришлите файл или ссылку и нажмите кнопку нужной папки в ответе бота. Если Transmission не подтвердил действие, повторите его той же кнопкой. Ctrl+C останавливает бота. Transmission продолжает работать.

Кнопка «Прогресс» в очереди и команда `/progress` показывают сообщение с активными загрузками. Бот проверяет прогресс примерно каждые 10 секунд и обновляет сообщение при изменении показаний. Кнопка «Остановить обновления» отключает только обновление сообщения. Когда активных загрузок больше нет, обновления прекращаются автоматически.

Когда владелец вводит `/` в личном чате с ботом, Telegram показывает подсказки ко всем командам.

Перед добавлением и продолжением бот проверяет UUID известного тома и доступность папки. Для новых и незавершённых раздач бот также проверяет временную папку на известном томе, если она включена в настройках Transmission. RPC сообщает текущую настройку сессии. Исторические временные пути отдельных раздач хранятся во внутренних файлах Transmission. При продолжении раздачи Transmission использует её текущий путь. Бот добавляет раздачу только в существующую папку.

SQLite хранит заявки и отметки о доставке уведомлений. Бот присваивает каждой добавленной через него раздаче метку `torrent-manager:…` в Transmission. Если ответ RPC потерялся, бот находит раздачу по этой метке. Сохраняйте базу при обновлении бота и оставляйте его метки на раздачах. Если Telegram успел принять уведомление, но подтверждение потерялось или процесс завершился до записи в SQLite, уведомление может прийти повторно.

## Эксплуатация на Forge

На Forge `@CopernicusCuriosity_bot` работает под пользователем `forge`.
LaunchAgent `local.torrent-manager` запускает бота при входе пользователя и
перезапускает его после завершения. Бот обращается к Transmission по
`http://127.0.0.1:9091/transmission/rpc`. Для ручного запуска на Forge сначала
выгрузите LaunchAgent, чтобы одновременно работал только один экземпляр.

Код и `.venv` лежат в `/Users/forge/PROJECTS/home-media-server`. В файле
`REVISION` указана ревизия развёрнутого кода. В `~/.config/torrent-manager`
с правами `0700` лежат `config.toml`, база `state.sqlite3` и журнал `bot.log`.
Права этих файлов — `0600`. Токен берите из записи Vaultwarden
**Torrent Manager Telegram**.

Перед запуском проверьте, что `/Volumes/stuff` и `/Volumes/COLD` смонтированы.
Сверьте их UUID с конфигурацией и убедитесь, что пользователь `forge` может
писать в папки `movies` и `series` на обоих томах.

Выполняйте команды на Forge от пользователя `forge` при открытом графическом
сеансе. Для пуска после остановки загрузите LaunchAgent.

```sh
launchctl bootstrap gui/501 /Users/forge/Library/LaunchAgents/local.torrent-manager.plist
```

В выводе `launchctl print` найдите `state = running` и PID. `pgrep` должен
показать только процесс с этим PID. Проверьте свежие строки журнала на ошибки
запуска и конфликты Telegram polling. В личном чате с ботом выполните `/queue`
и сверьте ответ с текущей очередью Transmission.

```sh
launchctl print gui/501/local.torrent-manager
pgrep -fl '[Pp]ython.*-m torrent_manager'
tail -n 50 "$HOME/.config/torrent-manager/bot.log"
```

Для перезапуска загруженного задания выполните
`launchctl kickstart -k gui/501/local.torrent-manager` и повторите проверку.
Для остановки выгрузите задание и дождитесь, пока `launchctl print` перестанет
находить службу. Transmission и Plex продолжат работать. При следующем входе
`forge` в графический сеанс LaunchAgent загрузится снова.

```sh
launchctl bootout gui/501/local.torrent-manager
```

### Восстановление

Храните защищённую копию развёрнутого кода, `REVISION`, `config.toml` и
`state.sqlite3`. Копируйте базу после остановки бота. Файл LaunchAgent для
Forge хранится в [deploy/forge](deploy/forge/local.torrent-manager.plist).

1. Восстановите код по ревизии из `REVISION` в исходном каталоге. Выполните
   первые две команды из раздела [Настройка](#настройка), чтобы создать
   `.venv` и установить зависимости.
2. Верните прежние `config.toml` и `state.sqlite3` в `~/.config/torrent-manager`
   с правами `0600`. Убедитесь, что `state_path` указывает на восстановленную
   базу. Используйте прежние пути к томам и ту же очередь Transmission, чтобы
   бот смог сопоставить записи в базе с раздачами.
3. Создайте `bot.log` в том же каталоге и задайте ему права `0600`. Скопируйте
   plist из репозитория в `~/Library/LaunchAgents/local.torrent-manager.plist` и проверьте его
   командой `plutil -lint ~/Library/LaunchAgents/local.torrent-manager.plist`.
   Загрузите LaunchAgent и повторите проверку процесса, журнала и `/queue`.

## Проверки и история

Локальная проверка фильтра доступа выполняется командой `.venv/bin/python -m unittest discover -s tests -v`. Для сквозной проверки используйте отдельную очередь Transmission и отдельные тестовые тома. Сценарии описаны в [спецификации бота](docs/specs/2026-11-30-torrent-manager-bot.md).

Предыдущая версия на FastAPI, Docker Compose и Storage Monitor сохранена в
`services/`, `shared/`, `docker-compose.yml` и `Makefile`. Это архив. Инструкции
к ней доступны в истории командой `git show 9f17060:README.md`. Старый Compose
публиковал API управления Transmission. Для текущего бота используйте
[ручной запуск](#запуск-вручную) или [LaunchAgent на Forge](#эксплуатация-на-forge).
