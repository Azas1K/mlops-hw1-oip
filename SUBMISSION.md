# Сдача ДЗ1 — MLOps

**Студент:** Кругликов Глеб Александрович
**GitHub:** [@Azas1K](https://github.com/Azas1K)
**Задание:** ДЗ №1 — веб-сервис инференса по Open Inference Protocol, Docker-образ, CI/CD,
публичный registry (+ доп. балл за нагрузочное тестирование)

## Ссылки

| | |
|---|---|
| Репозиторий | `https://github.com/Azas1K/mlops-hw1-oip` |
| Образ | `ghcr.io/azas1k/mlops-hw1-oip:latest` |
| Пакет в GHCR | `https://github.com/Azas1K/mlops-hw1-oip/pkgs/container/mlops-hw1-oip` |
| CI/CD | `https://github.com/Azas1K/mlops-hw1-oip/actions/workflows/ci-cd.yml` |
| Модель | [onnxmodelzoo/mnist-12](https://huggingface.co/onnxmodelzoo/mnist-12) |

## Фактические данные опубликованной сборки

Репозиторий создан и запушен **10.12.2026**. Два зелёных прогона CI/CD:
[48553858453](https://github.com/Azas1K/mlops-hw1-oip/actions/runs/48553858453) — первая публикация,
[48555147230](https://github.com/Azas1K/mlops-hw1-oip/actions/runs/48555147230) — сборка под две архитектуры.
Актуален второй.

| | |
|---|---|
| Коммит | `72ec313` (`CI: публикация образа под linux/amd64 и linux/arm64`) |
| **Digest образа** | `sha256:d35e98ae9d6a3d158c2828d5917ad71b7904b0aaaa2afcbee81007f50c448337` — digest мультиарх-индекса тега `sha-72ec313`. Тег `sha-<коммит>` закреплён за своим коммитом навсегда; `latest` сдвигается при каждом новом прогоне CI, поэтому сдавать надо именно тег коммита или digest |
| **Архитектуры** | `linux/amd64` (`sha256:9a37feda9166221e…`) и `linux/arm64` (`sha256:20071c80577ce827…`) |
| **Размер образа** | **76 МиБ** amd64 (шаг CI «Check image size < 1 GB», лимит 1 ГБ), **75 МиБ** arm64 (78 884 031 байт, измерено `docker image inspect` после загрузки из registry) |
| **Дата сборки** | 10.12.2026 |
| Теги в GHCR | `latest` и `sha-72ec313` |
| **Тег для сдачи** | `sha-72ec313` — привязан к конкретному коммиту, воспроизводимее `latest` |

Образ по digest (самая строгая форма ссылки):

```
ghcr.io/azas1k/mlops-hw1-oip@sha256:d35e98ae9d6a3d158c2828d5917ad71b7904b0aaaa2afcbee81007f50c448337
```

### Проверено 10.12.2026 на опубликованном образе

- [x] репозиторий публичный, ссылки открываются;
- [x] CI/CD прогнан, оба джоба зелёные: «Unit tests (REST + gRPC)» и «Build, check, fuzz, push»;
- [x] пакет в GHCR **публичный** — анонимный токен `ghcr.io/token` выдаётся, манифесты обоих тегов отвечают 200 без авторизации;
- [x] `docker pull` без логина работает **на двух архитектурах**. Первая сборка была только amd64 и падала на Apple Silicon с `no matching manifest for linux/arm64/v8`; исправлено в коммите `72ec313` (`setup-qemu-action` + `platforms` в шаге публикации);
- [x] **смоук по контейнеру из registry пройден полностью: REST 10/10 и gRPC 10/10** распознанных цифр MNIST. Сервис готов через 3 с после старта (`/v2/health/ready` → 200).

Команда проверки (порты 18090/18091 вместо 8080/8081, если они заняты):

```bash
docker run --rm -d --name mnist -p 8080:8080 -p 8081:8081 --cpus=4 --memory=16g ghcr.io/azas1k/mlops-hw1-oip:sha-72ec313
```
