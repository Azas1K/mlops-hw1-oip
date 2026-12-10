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

> **[ГЛЕБ: заполнить]** после публикации подставь сюда фактические значения и вычеркни этот блок:
>
> - [ ] ссылки выше открываются (репозиторий публичный);
> - [ ] **digest образа:** `sha256:…` — из лога CI, шаг *Summary* или *Push image*;
> - [ ] **размер образа:** `…` МБ — из лога CI, шаг *Check image size < 1 GB*;
> - [ ] **дата сборки:** `…` — дата успешного прогона workflow;
> - [ ] **тег, который сдаёшь:** `latest` или конкретный `sha-xxxxxxx` (воспроизводимее);
> - [ ] пакет в GHCR переключён в **Public** (руками, см. README → «Публикация»);
> - [ ] `docker pull` без логина работает.

## Как запустить и проверить

```bash
docker run --rm -p 8080:8080 -p 8081:8081 --cpus=4 --memory=16g ghcr.io/azas1k/mlops-hw1-oip:latest
```

Сервис готов, когда `GET http://localhost:8080/v2/health/ready` → `200 {"ready": true}`
(холодный старт около 2 с).

- **REST** (Open Inference Protocol v2): порт **8080**, OpenAPI — `GET /openapi.json`,
  Swagger — `/docs`
- **gRPC** (`inference.GRPCInferenceService`): порт **8081**

Сигнатура входа — `GET /v2/models/mnist`: один тензор `input`, `FP32`, форма `[1, 1, 28, 28]`,
784 значения яркости в диапазоне `[0, 1]` (row-major, чёрный фон, белая цифра).
Выходы: `logits` `[1,10]` FP32, `probabilities` `[1,10]` FP32, `label` `[1]` INT64.

Смоук-тест по 10 реальным цифрам MNIST сразу по обоим протоколам:

```bash
python scripts/smoke.py --http http://localhost:8080 --grpc localhost:8081
```

## Что сделано по пунктам задания

1. **Модель с HF** — `onnxmodelzoo/mnist-12` (CNN, CV, 26 КБ, Apache-2.0), зафиксирована по
   ревизии коммита и `sha256`.
2. **Сервис по OIP** — реализованы **обе** схемы протокола, REST и gRPC: health, server/model
   metadata, model ready, infer (в том числе версионированные пути).
3. **Docker-образ** — многостадийный `Dockerfile`, непривилегированный пользователь,
   `HEALTHCHECK`, только разрешённые Python-зависимости, ~245 МБ при лимите 1 ГБ.
4. **CI/CD** — GitHub Actions: тесты → сборка → проверка размера → SBOM → запуск контейнера →
   смоук → фаззинг REST и gRPC → push в GHCR с тегами и аттестациями.
5. **Публичный registry** — GHCR.
6. **Доп. балл** — [LOADTEST.md](LOADTEST.md): нагрузочное тестирование REST и gRPC
   (RPS, p50/p95/p99, память, поведение при перегрузке) и фаззинг.

Подробный разбор по критериям — [COMPLIANCE.md](COMPLIANCE.md).
Техническое описание — [README.md](README.md).

## Устойчивость к fuzzing-проверке

Проверяющий сервер начнёт fuzzing по сигнатуре входа, поэтому это проверялось отдельно:

| Прогон | Результат |
|---|---|
| `schemathesis --checks all` по `/openapi.json`, все 9 операций | 1020 тестов, 0 проблем |
| `scripts/fuzz_grpc.py`, 3000 запросов (в том числе случайные байты вместо protobuf) | только `INVALID_ARGUMENT` / `NOT_FOUND`, ни одного `INTERNAL` |
| pytest + ручные проверки, ~60 видов некорректных входов | все 4xx, ни одного 5xx |

OpenAPI-схема строгая (`additionalProperties: false`, точные `enum`/`const`, длина ровно 784,
диапазон `[0, 1]`, `allow_inf_nan=False`), поэтому всё валидное по схеме обрабатывается с 200,
а всё невалидное отклоняется с 4xx **до** вызова модели.
