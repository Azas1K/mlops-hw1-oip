# ДЗ1 · MNIST по Open Inference Protocol (REST + gRPC)

Сервис инференса модели **[onnxmodelzoo/mnist-12](https://huggingface.co/onnxmodelzoo/mnist-12)** (CNN, распознавание рукописных цифр, ONNX, 26 КБ) по контракту **[KServe Open Inference Protocol v2](https://github.com/kserve/open-inference-protocol)** — и по HTTP/REST, и по gRPC. Образ собирается и публикуется в GHCR через GitHub Actions.

| | |
|---|---|
| Образ | `ghcr.io/azas1k/mlops-hw1-oip:latest` (см. «[Публикация](#публикация-один-раз)») |
| REST | порт **8080** (`/v2/...`, OpenAPI: `/openapi.json`, Swagger: `/docs`) |
| gRPC | порт **8081** (`inference.GRPCInferenceService`, [proto](proto/open_inference_grpc.proto)) |
| Размер образа | **измерено сборкой:** 75 МБ сжатый контент / 354 МБ распакованный (arm64, macOS). Лимит 1 ГБ (см. «[Размер образа](#размер-образа-и-зависимости)») |
| Python-зависимости образа | fastapi, uvicorn, grpcio, onnx (+ их транзитивные: numpy, protobuf, pydantic, starlette …). **Нет** onnxruntime/torch/pip |
| Качество модели | 98.3% accuracy на 2000 картинках test-сплита MNIST (заявлено в карточке: 1.1% top-1 error) |

## Как устроено

```
app/
  model.py        загрузка модели: sha256 артефакта, onnx.checker, прогрев; инференс
  core.py         общая логика REST/gRPC: метаданные, лимит конкурентности (→ 503)
  schemas.py      строгие pydantic-схемы OIP (они же — OpenAPI для фаззера)
  http_server.py  FastAPI: /v2/health/*, /v2, /v2/models/mnist[/versions/1][/ready|/infer]
  grpc_server.py  gRPC-сервис OIP (стабы генерируются из proto при сборке)
  main.py         точка входа: uvicorn с WORKERS процессами, в каждом — HTTP + gRPC
model/metadata.json  «lock» модели: репо и ревизия на HF, sha256, контракт входа/выхода
proto/               open_inference_grpc.proto из репозитория KServe
scripts/             fetch_model.py, gen_proto.sh, smoke.py, fuzz_grpc.py
tests/               pytest: REST, gRPC, некорректные входы
loadtest/            locustfile.py (REST и gRPC)
.github/workflows/   ci-cd.yml (тесты → сборка → проверки → фаззинг → push), loadtest.yml
```

**Инференс без onnxruntime.** В списке разрешённых зависимостей есть `onnx`, но нет `onnxruntime`, поэтому модель исполняется встроенным в пакет `onnx` эталонным рантаймом `onnx.reference.ReferenceEvaluator` (numpy). Для маленькой CNN это ~5 мс на картинку; выход совпадает с onnxruntime до 3·10⁻⁷.

**Модель в образе.** Модель не хранится в git: builder-стадия Docker скачивает её с Hugging Face по зафиксированной ревизии и сверяет sha256 из `model/metadata.json`. При старте сервис ещё раз проверяет хэш, прогоняет `onnx.checker` и делает прогрев — любая ошибка роняет старт, а не первый запрос.

**Многопроцессность.** `WORKERS` процессов uvicorn (по умолчанию 4 = числу CPU на стенде). gRPC-сервер поднимается в каждом процессе на общем порту через `SO_REUSEPORT`, ядро само распределяет соединения.

## Контракт

Метаданные модели (`GET /v2/models/mnist`):

```json
{
  "name": "mnist", "versions": ["1"], "platform": "onnx_onnxv1",
  "inputs":  [{"name": "input", "datatype": "FP32", "shape": [1, 1, 28, 28]}],
  "outputs": [{"name": "logits", "datatype": "FP32", "shape": [1, 10]},
              {"name": "probabilities", "datatype": "FP32", "shape": [1, 10]},
              {"name": "label", "datatype": "INT64", "shape": [1]}]
}
```

Вход — одна картинка 28×28 в градациях серого, **значения в [0, 1]**, чёрный фон, белая цифра (как в карточке модели), плоский массив из 784 чисел в row-major. Батч не поддерживается — так устроена сама модель (`Reshape` с фиксированным `[1, 256]`).

```bash
curl -s localhost:8080/v2/models/mnist/infer -H 'content-type: application/json' -d '{
  "id": "42",
  "inputs": [{"name": "input", "shape": [1,1,28,28], "datatype": "FP32", "data": [0.0, 0.0, ... 784 values]}],
  "outputs": [{"name": "label"}]
}'
# {"model_name":"mnist","model_version":"1","outputs":[{"name":"label","datatype":"INT64","shape":[1],"data":[7]}],"id":"42"}
```

gRPC: `ModelInfer` принимает вход либо в `contents.fp32_contents` (784 значения), либо в `raw_input_contents` (3136 байт little-endian FP32).

### Ошибки

| Ситуация | REST | gRPC |
|---|---|---|
| Вход не соответствует схеме (тип, форма, длина, диапазон, NaN/Inf, лишние поля, битый JSON) | 400 `{"error": "..."}` | `INVALID_ARGUMENT` |
| Неизвестная модель / версия | 404 | `NOT_FOUND` |
| Тело больше 256 КБ / сообщение больше 1 МБ | 413 | `RESOURCE_EXHAUSTED` |
| Все слоты инференса заняты дольше `QUEUE_TIMEOUT_S` | 503 + `Retry-After` | `RESOURCE_EXHAUSTED` |

OpenAPI-схема сделана строгой (`additionalProperties: false`, точные `enum`/`const`, `minItems = maxItems = 784`, `0 ≤ x ≤ 1`): всё, что фаззер сгенерирует валидным по схеме, сервер обработает с 200, а всё невалидное отклонит с 4xx до вызова модели.

## Запуск

```bash
docker run --rm -p 8080:8080 -p 8081:8081 ghcr.io/azas1k/mlops-hw1-oip:latest
python scripts/smoke.py --http http://localhost:8080 --grpc localhost:8081
```

Переменные окружения: `WORKERS` (4), `HTTP_PORT` (8080), `GRPC_PORT` (8081, `0` — выключить), `MAX_INFLIGHT` (4 инференса на процесс), `QUEUE_TIMEOUT_S` (2), `MAX_BODY_BYTES` (262144), `LOG_LEVEL` (info), `ACCESS_LOG` (0).

Локально без Docker:

```bash
python -m venv .venv && . .venv/bin/activate
pip install --no-deps -r requirements.txt && pip install -r requirements-build.txt -r requirements-dev.txt
sh scripts/gen_proto.sh && python scripts/fetch_model.py model
python -m pytest -q tests   # именно `python -m pytest`: нужен текущий каталог в sys.path
python -m app.main
```

## CI/CD

`.github/workflows/ci-cd.yml` на каждый push/PR:

1. **test** — pytest (REST + gRPC, корректные цифры и ~40 видов некорректных запросов).
2. **build** — сборка образа → проверка размера < 1 ГБ → SBOM (syft, артефакт `sbom.spdx.json`) → запуск контейнера с `--cpus=4 --memory=16g` → смоук REST/gRPC → **фаззинг OpenAPI через schemathesis** (`--checks all`) → push в GHCR (только не для PR) с тегами `latest`, `sha-xxxxxxx`, `vX.Y.Z` для git-тегов, плюс SBOM- и provenance-аттестации.

`.github/workflows/loadtest.yml` — ручной запуск нагрузочного теста опубликованного образа на раннере GitHub.

### Публикация (один раз)

Репозиторий: **`Azas1K/mlops-hw1-oip`** → образ **`ghcr.io/azas1k/mlops-hw1-oip`** (GHCR приводит имя к нижнему регистру).

> **[ГЛЕБ: проверь]** имя репозитория `mlops-hw1-oip` выбрано мной. Если переименуешь — поменяй его
> в `setup_repo.sh` (переменная `REPO`), в этом README и в `SUBMISSION.md`: имя образа формируется
> из `${{ github.repository }}`, поэтому в workflow править ничего не нужно.

1. Установить и авторизовать GitHub CLI (**только ты**, токен нигде не сохраняется):
   ```bash
   brew install gh
   gh auth login          # scopes: repo, read:org, workflow
   ```
2. Создать публичный репозиторий и запушить эту папку:
   ```bash
   cd "~/Desktop/HW HSE/mlops-hw1" && ./setup_repo.sh
   ```
3. Дождаться зелёного workflow **CI/CD** на вкладке *Actions*.
4. Новые пакеты в GHCR создаются **приватными** — открыть публичность **вручную**
   (через CLI нужен отдельный PAT, поэтому только руками):
   *github.com → Profile → Packages → `mlops-hw1-oip` → Package settings → Change visibility → Public*.
5. Проверить, что образ тянется анонимно, и прогнать смоук по контейнеру:
   ```bash
   docker logout ghcr.io
   docker pull ghcr.io/azas1k/mlops-hw1-oip:latest
   docker run --rm -d --name mnist -p 8080:8080 -p 8081:8081 --cpus=4 --memory=16g ghcr.io/azas1k/mlops-hw1-oip:latest
   python scripts/smoke.py --http http://localhost:8080 --grpc localhost:8081
   docker rm -f mnist
   ```

### Команда для проверяющего

```bash
docker run --rm -p 8080:8080 -p 8081:8081 --cpus=4 --memory=16g ghcr.io/azas1k/mlops-hw1-oip:latest
```

Сервис готов, когда `GET http://localhost:8080/v2/health/ready` отвечает `200 {"ready": true}`
(холодный старт — около 2 с). Сигнатура входа берётся из `GET /v2/models/mnist`
или из OpenAPI `GET /openapi.json`; gRPC — `inference.GRPCInferenceService` на порту 8081.

### Размер образа и зависимости

**Измерено реальной сборкой** 10.12.2026 на macOS (M3, arm64, Docker 29.5.2,
хранилище образов containerd):

| Что | Размер |
|---|---|
| `docker image ls` (распакованный, с базой) | **354 МБ** |
| `docker image inspect --format '{{.Size}}'` (сжатый контент; именно это число проверяет CI) | **75 МБ** (78 892 562 байта) |
| `/opt/venv` внутри образа | 104 МБ |
| стандартная библиотека Python базового образа | 23 МБ |
| `app/` + `model/` (модель 26 КБ) | меньше 1 МБ |
| Лимит задания | 1 ГБ — проходится с запасом в три раза |

Шаг CI «Check image size < 1 GB» печатает фактический размер при каждой сборке
и сверяет его с лимитом, так что на образе из registry число подтвердится ещё раз
(там сборка под linux/amd64, размер того же порядка).

Крупнейшие пакеты venv: numpy 57 МБ (с `numpy.libs`), onnx 27 МБ, grpcio 18 МБ, pydantic-core 5 МБ.

Все 19 пакетов образа — это разрешённые `fastapi`, `uvicorn`, `grpcio`, `onnx` и их обязательные
транзитивные зависимости; ничего лишнего нет (проверено по метаданным пакетов, см. таблицу в
[COMPLIANCE.md](COMPLIANCE.md#7-зависимости-в-образе-sbom)). `safetensors` разрешён, но не нужен.
`pip`/`setuptools`/`wheel` удаляются и из базы, и из venv, чтобы не попадали в SBOM.

> **[ГЛЕБ: заполнить]** фактический размер образа и список пакетов из настоящего SBOM
> после первой сборки: в логе CI шаг *«Check image size < 1 GB»* и артефакт `sbom.spdx.json`.

## Нагрузочное тестирование

См. [LOADTEST.md](LOADTEST.md).
