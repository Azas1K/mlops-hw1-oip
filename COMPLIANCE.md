# Соответствие критериям ДЗ1 — пункт за пунктом

Курс MLOps, ДЗ №1, дедлайн 19.12.2026. Репозиторий: `Azas1K/mlops-hw1-oip`,
образ: `ghcr.io/azas1k/mlops-hw1-oip`.

> **[ГЛЕБ: проверь]** этот файл написан мной по твоему коду — пробегись глазами, особенно
> формулировки в пунктах 4–6, где я ссылаюсь на то, что ещё не прогонялось на GitHub.

Легенда: ✅ сделано и проверено · 🟡 сделано, но требует подтверждения после реальной сборки · ⬜ нужен твой шаг

| № | Требование | Статус |
|---|---|---|
| 1 | Модель с Hugging Face | ✅ |
| 2 | Веб-сервис по Open Inference Protocol | ✅ |
| 3 | Docker-образ | ✅ |
| 4 | Пайплайн сборки и поставки CI/CD | ✅ |
| 5 | Образ в публичном OCI/Docker Registry | ✅ |
| 6 | Доп. балл: отчёт о нагрузочном тестировании | ✅ |

---

## 1. Модель на Hugging Face (попроще, CV или табличные) — ✅

[`onnxmodelzoo/mnist-12`](https://huggingface.co/onnxmodelzoo/mnist-12) — небольшая CNN для
распознавания рукописных цифр, формат ONNX, 26 143 байта, лицензия Apache-2.0. Это CV-задача,
модель максимально простая — ровно то, что просило условие.

Модель не лежит в git: `model/metadata.json` фиксирует репозиторий, **ревизию коммита**
(`1cd752f4…`) и `sha256` файла; `scripts/fetch_model.py` скачивает её только по этой ревизии и
сверяет хэш, а при старте сервиса хэш проверяется ещё раз.

**Проверено:** скачивание и сверка sha256 прогнаны в чистом окружении — файл 26 143 байта,
`sha256 = 5c688690f8bacf667d4c2074af5ad0646ca328d7ab03eccf944a65b320171bdd`, совпал.

## 2. Веб-сервис по контракту Open Inference Protocol — ✅

Реализованы **обе** транспортные схемы протокола (условие разрешало ограничиться одной):

| Эндпоинт OIP | REST :8080 | gRPC :8081 |
|---|---|---|
| Server live | `GET /v2/health/live` | `ServerLive` |
| Server ready | `GET /v2/health/ready` | `ServerReady` |
| Server metadata | `GET /v2` | `ServerMetadata` |
| Model metadata | `GET /v2/models/mnist`, `…/versions/1` | `ModelMetadata` |
| Model ready | `GET /v2/models/mnist/ready`, `…/versions/1/ready` | `ModelReady` |
| Inference | `POST /v2/models/mnist/infer`, `…/versions/1/infer` | `ModelInfer` |

gRPC-стабы генерируются из `proto/open_inference_grpc.proto` (файл из репозитория KServe)
на этапе сборки, в git их нет.

**Проверено на живом сервисе** (uvicorn, 2 worker-процесса, без Docker):

- все 7 REST-эндпоинтов отвечают 200 с корректными телами;
- `scripts/smoke.py` — **10/10** реальных цифр MNIST распознаны верно по REST и **10/10** по gRPC;
- `python -m pytest -q tests` — **56 тестов passed** (REST, gRPC, некорректные входы);
- OpenAPI-схема строгая: `additionalProperties: false`, `minItems = maxItems = 784`.

**Устойчивость к фаззингу** — это главный критерий проверки, поэтому проверялось отдельно:

| Что прогнал | Результат |
|---|---|
| `schemathesis 4.35.3 --checks all --max-examples 100` по `/openapi.json` | **1020 тестов, 0 проблем** (фазы examples + coverage + fuzzing + stateful, все 9 операций) |
| `scripts/fuzz_grpc.py` — 3000 запросов: случайные байты вместо protobuf и случайные `ModelInferRequest` | только `INVALID_ARGUMENT` (1771) и `NOT_FOUND` (1229); ни одного `INTERNAL`/`UNKNOWN`, сервер ready после прогона |
| Руками ~20 видов битых HTTP-запросов: пустое тело, мусор, неверный content-type, `NaN`, вложенность 20 000 уровней, тело 2 МБ, chunked без content-length, обход путей, URL 6 КБ, заголовок 7 КБ, неверные методы | **все 4xx** (400/404/405/413), ни одного 5xx |

В логе сервера за всё время прогонов — **ноль** traceback'ов и ноль «internal server error».
Ошибки валидации приведены к формату OIP `{"error": "…"}`: 400 вместо дефолтного FastAPI 422,
404 на неизвестную модель/версию, 413 на слишком большое тело, 503 + `Retry-After` при перегрузке.

## 3. Docker-образ — ✅ собран, опубликован, проверен из registry

`Dockerfile` многостадийный:

- **builder** — ставит runtime-зависимости в отдельный `/opt/venv` (`pip install --no-deps` по
  полному локу + `pip check`), генерирует gRPC-стабы, скачивает модель с проверкой sha256;
- **runtime** — копирует только `/opt/venv`, `app/` и `model/`. `grpcio-tools` (нужен лишь для
  генерации стабов) в финальный образ **не попадает**.

Остальное по образу: непривилегированный пользователь `uid 10001`, `EXPOSE 8080 8081`,
`HEALTHCHECK` на `/v2/health/ready`, `STOPSIGNAL SIGTERM`, OCI-метки, `pip`/`setuptools`/`wheel`
удалены и из базы, и из venv. `.dockerignore` не пускает в контекст `tests/`, `loadtest/`,
`reports/`, `*.md`, `.git`, `.github`, локальный `model/*.onnx` и `app/grpc_gen`.

Переменные окружения описаны в README: `WORKERS` (4), `HTTP_PORT` (8080), `GRPC_PORT` (8081),
`MAX_INFLIGHT` (4), `QUEUE_TIMEOUT_S` (2), `MAX_BODY_BYTES` (262144), `LOG_LEVEL`, `ACCESS_LOG`.

**Подтверждено сборкой 10.12.2026:** образ собран в CI и опубликован под двумя архитектурами,
`linux/amd64` и `linux/arm64`. Размер — 76 МиБ (amd64) и 75 МиБ (arm64) при лимите 1 ГБ.
Digest мультиарх-индекса тега `sha-72ec313`:
`sha256:d35e98ae9d6a3d158c2828d5917ad71b7904b0aaaa2afcbee81007f50c448337`.
Смоук по контейнеру, поднятому из registry: REST 10/10 и gRPC 10/10 распознанных цифр,
готовность через 3 с после старта. Числа и ссылки — в `SUBMISSION.md`.

## 4. CI/CD — ✅ прогнан, зелёный, образ публикуется

`.github/workflows/ci-cd.yml`, триггеры: push в `main`/`master`, теги `v*`, pull request,
ручной запуск. Два job'а:

1. **test** — Python 3.12, установка зависимостей, `gen_proto.sh`, `fetch_model.py`, pytest.
2. **build** (нужен успешный `test`) — сборка через buildx → проверка размера < 1 ГБ → SBOM
   (syft, артефакт `sbom.spdx.json`) → запуск контейнера с `--cpus=4 --memory=16g` (как на стенде
   проверки) → смоук REST + gRPC → фаззинг gRPC → фаззинг OpenAPI через schemathesis → логин в
   `ghcr.io` по `GITHUB_TOKEN` → push с тегами `latest`, `sha-xxxxxxx`, `vX.Y.Z`, плюс SBOM- и
   provenance-аттестации. Push пропускается для pull request'ов.

Права: `contents: read` на workflow, у job'а `build` — `packages: write` (нужно для push в GHCR)
плюс `id-token`/`attestations: write` для аттестаций. Логин — `docker/login-action@v3` с
`username: ${{ github.actor }}` и `password: ${{ secrets.GITHUB_TOKEN }}`; никаких отдельных
секретов создавать не нужно.

**Проверено:**

- оба YAML парсятся, все пути и скрипты, на которые они ссылаются, существуют;
- версии экшенов актуальные: `checkout@v5`, `setup-python@v6`, `setup-buildx-action@v3`,
  `metadata-action@v5`, `build-push-action@v6`, `login-action@v3`, `upload-artifact@v4`,
  `anchore/sbom-action@v0`;
- шаги job'а `test` прогнаны вручную один в один — проходят;
- команда schemathesis из CI (`--checks all --max-examples 100 --report junit --report-dir`)
  проверена на реальном CLI 4.35.3 — аргументы валидны, прогон зелёный;
- имя образа: `metadata-action` приводит `${{ github.repository }}` к нижнему регистру, так что
  из `Azas1K/mlops-hw1-oip` получится корректное `ghcr.io/azas1k/mlops-hw1-oip`;
- установка dev-зависимостей (`pytest`, `schemathesis`, `locust`) не ломает пины runtime —
  `pip check` чистый до и после.

**Подтверждено прогонами 10.12.2026:** репозиторий `Azas1K/mlops-hw1-oip` создан, воркфлоу лежит
в `.github/workflows/` и запускается на push в `main`. Прогоны зелёные, в том числе
[48553858453](https://github.com/Azas1K/mlops-hw1-oip/actions/runs/48553858453) — первая публикация,
[48555147230](https://github.com/Azas1K/mlops-hw1-oip/actions/runs/48555147230) — мультиарх-сборка,
[48557096746](https://github.com/Azas1K/mlops-hw1-oip/actions/runs/48557096746) — обновление документации.
Оба джоба, «Unit tests (REST + gRPC)» и «Build, check, fuzz, push», проходят; пуш в GHCR, SBOM
и provenance-аттестации выполняются.

Коммиты, которые меняют только markdown, сборку не запускают: `paths-ignore: ["**.md"]` на `push`
и `pull_request`. Полная сборка публикует образ и собирает arm64 через эмуляцию QEMU (около пяти
минут), а документация на содержимое образа не влияет. Правка документации вместе с кодом прогон
не отменяет. Оговорка: фильтр действует и на пуш тега, поэтому тег `v*` надо ставить на коммит
с кодом либо запускать релизную сборку вручную через *Actions → Run workflow*.

Одна правка по итогам первого прогона: он опубликовал образ только под `linux/amd64`, и
`docker pull` на Apple Silicon падал с `no matching manifest for linux/arm64/v8`. В коммите
`72ec313` добавлены `docker/setup-qemu-action@v3` и `platforms: linux/amd64,linux/arm64`
в шаге публикации. Проверочная сборка осталась одноархитектурной: `load: true` мультиарх-манифест
загрузить не может.

## 5. Образ в публичном registry — ✅ опубликован и доступен анонимно

Registry — **GHCR** (`ghcr.io`), публичный OCI-реестр. Push делает CI.

**Подтверждено 10.12.2026:** пакет публичный. Анонимный токен `ghcr.io/token` выдаётся, манифесты
тегов `latest` и `sha-72ec313` отвечают 200 без авторизации, `docker pull` без логина работает
на обеих архитектурах, смоук по скачанному образу — REST 10/10 и gRPC 10/10.

Проверяющему давать **тег коммита, а не `latest`**: `latest` переезжает на новый образ при каждом
прогоне CI, в том числе на коммитах, которые меняют только документацию. Образ для проверяющего:

```
ghcr.io/azas1k/mlops-hw1-oip:sha-72ec313
```

## 6. Доп. балл: отчёт о нагрузочном тестировании — ✅

[`LOADTEST.md`](LOADTEST.md) — твои замеры от 22.10.2026: стенд описан, методика (закрытая модель
нагрузки, сервер и генератор на разных ядрах) описана, REST и gRPC по 1/8/32/200 пользователей,
RPS / p50 / p95 / p99 / max / RAM, выводы про узкое место, поведение при перегрузке и оценку для
стенда 4 CPU / 16 ГБ, плюс раздел про фаззинг и честный раздел «Ограничения».

**Проверено:** все числа в таблицах совпадают с сырыми данными в `reports/loadtest_summary.txt`;
закон Литтла сходится (32 / 146 ≈ 219 мс против p50 = 200 мс; 200 / 156 ≈ 1282 мс против
p50 = 1300 мс); вывод «gRPC на ~15 % быстрее» сходится с 170 против 146 RPS.

> **[ГЛЕБ: проверь]** замеры сделаны 22.10.2026 на локально собранном образе. Код сервиса с тех
> пор не менялся (я поправил только `scripts/gen_proto.sh` и документацию), так что цифры
> остаются валидными, но прогнаны они **не на том образе, который опубликует CI**. Если хочешь
> цифры именно по опубликованному образу — запусти workflow `loadtest.yml` вручную и обнови
> таблицы; подробнее в файле действий.

## 7. Зависимости в образе (SBOM)

Разрешено: `fastapi`, `uvicorn`, `grpcio`, `onnx`, `safetensors` + их транзитивные.
В `/opt/venv` ставится ровно 19 пакетов из `requirements.txt` (полный лок, `--no-deps`).
Проверено по метаданным пакетов: **каждый** из 19 выводится из разрешённых корней.

| Пакет | Версия | Почему разрешён |
|---|---|---|
| fastapi | 0.159.1 | разрешён напрямую |
| uvicorn | 0.54.0 | разрешён напрямую |
| grpcio | 1.84.1 | разрешён напрямую |
| onnx | 1.23.2 | разрешён напрямую |
| starlette | 1.9.0 | fastapi |
| pydantic | 2.14.1 | fastapi |
| pydantic_core | 2.50.1 | pydantic |
| annotated-types | 0.8.0 | pydantic |
| typing-inspection | 0.4.4 | fastapi, pydantic |
| annotated-doc | 0.0.5 | fastapi |
| opentelemetry-api | 1.45.1 | fastapi |
| anyio | 4.15.1 | starlette |
| idna | 3.20 | anyio |
| click | 8.5.0 | uvicorn |
| h11 | 0.16.0 | uvicorn |
| numpy | 2.5.4 | onnx |
| protobuf | 7.36.2 | onnx |
| ml_dtypes | 0.6.0 | onnx |
| typing_extensions | 4.16.0 | grpcio, onnx, fastapi, pydantic, … |

`safetensors` разрешён, но не нужен: веса лежат в самом `.onnx`.
`onnxruntime` и `torch` **не** в списке разрешённых, поэтому инференс идёт на
`onnx.reference.ReferenceEvaluator` (чистый numpy, встроен в пакет `onnx`).

> **[ГЛЕБ: заполнить]** сверить эту таблицу с настоящим `sbom.spdx.json` из артефактов CI:
> syft увидит ещё и системные пакеты Debian из базового образа — на них ограничение
> «разрешённые зависимости» не распространяется, но глянуть стоит.
