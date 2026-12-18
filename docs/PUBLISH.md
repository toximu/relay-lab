# Загрузка в GitHub

Репозиторий: https://github.com/toximu/relay-lab.
Команды выполняются в обычном терминале, в папке проекта:

```sh
cd "/home/toximu/Downloads/relay lab"
git init
git add .github .gitignore .dockerignore Dockerfile docker-compose.yml LICENSE THIRD_PARTY.md README.md relaylab scripts tests docker docs reports
git status --short
git commit -m "Add RelayLab CLI, tests, Docker lab and report"
git branch -M main
git remote add origin git@github.com:toximu/relay-lab.git
git push -u origin main
```

`.env` и `dist/` исключены через `.gitignore`. Пакет соберёт CI.
В список для загрузки входят исходники, workflow, отчёт и проверенные сырые JSON/CSV.

Если Git пишет `remote origin already exists`, сначала проверь:

```sh
git remote -v
```

Если `origin` уже указывает на этот репозиторий, повторно добавлять его не нужно.
При другой ссылке сначала выясни, к какому проекту относится существующий remote.

Если этот репозиторий ранее был добавлен по HTTPS, переключи его на SSH,
чтобы использовать уже настроенный ключ GitHub:

```sh
git remote set-url origin git@github.com:toximu/relay-lab.git
git push -u origin main
```

Если Git просит настроить имя и email, укажи их локально через `git config user.name`
и `git config user.email`; используй email или noreply-адрес из настроек своего GitHub.
Не присылай пароли и токены в чат.

После push открой https://github.com/toximu/relay-lab/actions.
Дождись успешного job `verify`. В нём выполняются unit, сборка, smoke из
распакованного пакета и churn на Docker coturn.

После успешной проверки создай выпуск:

```sh
git tag v1.0
git push origin v1.0
```

Workflow повторит проверки и опубликует ZIP и SHA256SUMS в GitHub Releases.
Скачай оба файла из одного выпуска в новую папку, проверь checksum и запусти
пакет по README. Затем внеси ссылку на успешный CI, release и commit SHA в отчёт.
Теги v0.1/v0.2 требуют отдельных реальных этапов; они не создаются автоматически.
