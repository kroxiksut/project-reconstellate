# Документация Reconstellate

Эта папка содержит подробные архитектурные контракты, описание интерфейса,
исследовательские обзоры и критерии качества Reconstellate.

README пока написан по-русски как навигация для разработчика. Нормативные технические
документы внутри `docs/` ведутся на английском, чтобы их терминология совпадала с API,
именами сущностей и backend contracts. Полноценная англоязычная пользовательская
документация появится ближе к публичному выпуску.

> [!IMPORTANT]
> Не каждый документ в этой папке имеет одинаковый статус. Архитектурный контракт с
> версией описывает реализованную или явно зафиксированную границу. Research-документ
> фиксирует источники и выводы, но сам по себе не является разрешением реализовать метод.
> UI-макет показывает согласованное поведение интерфейса, но не переносит business rules
> в виджеты.

## С чего начать

Перед чтением отдельных документов полезно пройти корневые файлы:

1. [README проекта](../README.md) — назначение, текущее состояние и план развития.
2. [TECH_SPEC.md](../TECH_SPEC.md) — продуктовые требования и пользовательские сценарии.
3. [ARCHITECTURE.md](../ARCHITECTURE.md) — слои системы и направление зависимостей.
4. [DATA_MODEL.md](../DATA_MODEL.md) — доменные и сохраняемые сущности.
5. [MODULES.md](../MODULES.md) — владельцы функциональных областей.
6. [TASKS.md](../TASKS.md) — межмодульный план и актуальные незакрытые зависимости.
7. `modules/<module>/AGENTS.md` и `modules/<module>/TASKS.md` — правила и backlog
   конкретного модуля.

`AI_CONTEXT.md` можно использовать для быстрой ориентации, но он не заменяет нормативные
спецификации и версионированные контракты.

## Структура папки

```text
docs/
├── architecture/   реализованные и зафиксированные технические контракты
├── quality/        измеримые критерии качества и acceptance gates
├── research/       обзоры методов, стандартов, datasets и внешних проектов
└── ui/             desktop flows, состояния интерфейса и wireframes
```

## `architecture/` — технические контракты

Документы этой группы отвечают на вопросы:

- какой слой владеет сущностью или правилом;
- какие данные пересекают границу между core, services, storage, backend и desktop;
- какие идентификаторы и ревизии считаются стабильными;
- что сохраняется в проекте и как обеспечивается совместимость;
- какие ограничения уже защищены тестами;
- что сознательно отложено на следующую версию.

### Общая архитектура и хранение

- [CONTRACT_OWNERSHIP.md](architecture/CONTRACT_OWNERSHIP.md) — владельцы контрактов и
  допустимое направление зависимостей.
- [STORAGE_V1.md](architecture/STORAGE_V1.md) — политика SQLite, lifecycle базы и
  совместимость.
- [PROJECT_MANIFEST_V1.md](architecture/PROJECT_MANIFEST_V1.md) — manifest проекта и
  политика внешних исходных файлов.
- [THIRD_PARTY_REGISTRY_V1.md](architecture/THIRD_PARTY_REGISTRY_V1.md) — формат реестра
  сторонних компонентов и его проверка.
- [GROUND_TRUTH_V1.md](architecture/GROUND_TRUTH_V1.md) — ground truth сборки и
  совместимость с данными RePAIR.
- [HYPOTHESIS_IMPORT_STORAGE_V1.md](architecture/HYPOTHESIS_IMPORT_STORAGE_V1.md) —
  orchestration гипотез, импорт и persistence boundary.

### Профили и растровые источники

- [BASELINE_A_V1.md](architecture/BASELINE_A_V1.md) — реализованный vertical slice от
  исходного листа до редактируемого профиля.
- [SOURCE_WORKSPACE_V1.md](architecture/SOURCE_WORKSPACE_V1.md) — страницы, ROI, ось,
  калибровка, freshness и передача в digitiser.
- [RASTER_BACKEND_V2.md](architecture/RASTER_BACKEND_V2.md) — снимок запроса и результат
  растрового backend.
- [PROFILE_CORE_V2_CONTRACT.md](architecture/PROFILE_CORE_V2_CONTRACT.md) — основной
  контракт Profile Core v2.
- [PROFILE_CORE_V2_HANDOFF.md](architecture/PROFILE_CORE_V2_HANDOFF.md) — lineage DAG,
  staleness, persistence и service handoff.
- [PROFILE_EDITOR_V1.md](architecture/PROFILE_EDITOR_V1.md) — review, ручная правка,
  accept/reject и история изменений.
- [PROFILE_LIBRARY_V1.md](architecture/PROFILE_LIBRARY_V1.md) — локальная библиотека,
  коллекции, metadata и reference corpus.
- [PROFILE_WORKFLOW_CONTRACTS_V1.md](architecture/PROFILE_WORKFLOW_CONTRACTS_V1.md) —
  сквозные контракты профильного workflow, matching и hypotheses.
- [PROFILE_APPROXIMATION_STORAGE_V1.md](architecture/PROFILE_APPROXIMATION_STORAGE_V1.md) —
  аппроксимация профиля и её хранение.
- [CDR_ADAPTER_REVIEW.md](architecture/CDR_ADAPTER_REVIEW.md) — границы и ограничения
  optional CDR adapter.

### 3D, сборка и реконструкция

- [MESH_WORKSPACE_V1.md](architecture/MESH_WORKSPACE_V1.md) — mesh identity, units,
  readers, ручные transforms и orientation constraints.
- [REGISTRATION_V1.md](architecture/REGISTRATION_V1.md) — registration request,
  manual seed, ICP и controlled comparison.
- [ASSEMBLY_SECTION_V1.md](architecture/ASSEMBLY_SECTION_V1.md) — физическая сборка
  фрагментов и извлечение 3D-сечений.
- [FRAGMENT_PLACEMENT_STORAGE_V1.md](architecture/FRAGMENT_PLACEMENT_STORAGE_V1.md) —
  placement hypotheses и общий frame.
- [RECONSTRUCTION_ILLUSTRATION_V1.md](architecture/RECONSTRUCTION_ILLUSTRATION_V1.md) —
  reconstruction contracts и техническая иллюстрация.

### Desktop

- [DESKTOP_ARCHITECTURE_V1.md](architecture/DESKTOP_ARCHITECTURE_V1.md) — composition,
  project session, shell, workspaces, selection, background tasks, локализация и error policy.

## `ui/` — интерфейс и пользовательские сценарии

- [DESKTOP_UI_V1.md](ui/DESKTOP_UI_V1.md) — нормативный UI baseline: persona,
  поддерживаемая среда, user flows UF-01–UF-10, состояния, меню, навигация, desktop
  workspaces и правила восстановления после ошибок.
- [Каталог wireframes](ui/wireframes/README.md) — перечень русскоязычных SVG-макетов по
  сценариям: shell, источники, оцифровка, библиотека, matching, 3D, reconstruction и export.

Wireframes нужны для проверки терминологии, состава действий и состояний. Они не являются
готовыми Qt-компонентами и не определяют domain/storage contracts. Если макет требует нового
правила или сохраняемой сущности, сначала изменяется документ владельца соответствующего
контракта.

## `research/` — исследования и внешние источники

- [REUSE_AUDIT_2026-08-30.md](research/REUSE_AUDIT_2026-08-30.md) — аудит RePAIR,
  AAFR, TEASER++, Open3D и ground-truth подходов.
- [AUTOMATA_REVIEW.md](research/AUTOMATA_REVIEW.md) — выводы из доступных материалов
  AUTOMATA и границы их применения.
- [ARCHAEOLOGY_METADATA_INTEROPERABILITY.md](research/ARCHAEOLOGY_METADATA_INTEROPERABILITY.md) —
  CIDOC CRM, CRMarchaeo, Spectrum, LIDO, Linked Art, ARIADNE и controlled vocabularies.
- [BENCHMARK_EXTENSIONS_V1.md](research/BENCHMARK_EXTENSIONS_V1.md) — sampled surface
  overlap, сравнительная готовность backends и кандидаты исследовательских cases.
- [TVOROGOVO_B120_CANDIDATE_V1.md](research/TVOROGOVO_B120_CANDIDATE_V1.md) — статус
  и promotion gate конкретного research-case candidate.

Research-документы не означают, что внешняя реализация разрешена к копированию или уже
подключена как dependency. Лицензия, upstream URL, версия и локальные изменения отдельно
фиксируются в [THIRD_PARTY.md](../THIRD_PARTY.md) и `third_party/registry.toml`.

## `quality/` — измеримые критерии

- [OPENCV_RASTER_BASELINE.md](quality/OPENCV_RASTER_BASELINE.md) — текущий baseline
  автоматической оцифровки OpenCV, известные ограничения и условие пересмотра решения о
  Potrace.

Здесь должны находиться воспроизводимые quality gates, benchmark criteria и ограничения,
подтверждённые тестом или измерением. Общий roadmap и списки задач сюда не переносятся.

## Как выбрать документ по задаче

| Если нужно… | Начать с… |
|---|---|
| Понять продуктовый сценарий | [TECH_SPEC.md](../TECH_SPEC.md) |
| Изменить сущность или provenance | [DATA_MODEL.md](../DATA_MODEL.md), затем профильный/3D contract |
| Изменить SQLite или manifest | [STORAGE_V1.md](architecture/STORAGE_V1.md), [PROJECT_MANIFEST_V1.md](architecture/PROJECT_MANIFEST_V1.md) |
| Работать с PDF, raster, ROI или calibration | [SOURCE_WORKSPACE_V1.md](architecture/SOURCE_WORKSPACE_V1.md) |
| Менять извлечение профиля | [RASTER_BACKEND_V2.md](architecture/RASTER_BACKEND_V2.md), [OPENCV_RASTER_BASELINE.md](quality/OPENCV_RASTER_BASELINE.md) |
| Менять review/editor/library | [PROFILE_EDITOR_V1.md](architecture/PROFILE_EDITOR_V1.md), [PROFILE_LIBRARY_V1.md](architecture/PROFILE_LIBRARY_V1.md) |
| Менять matching или combined profiles | [PROFILE_WORKFLOW_CONTRACTS_V1.md](architecture/PROFILE_WORKFLOW_CONTRACTS_V1.md) |
| Работать с mesh, registration или section | [MESH_WORKSPACE_V1.md](architecture/MESH_WORKSPACE_V1.md), [REGISTRATION_V1.md](architecture/REGISTRATION_V1.md), [ASSEMBLY_SECTION_V1.md](architecture/ASSEMBLY_SECTION_V1.md) |
| Менять desktop shell или background jobs | [DESKTOP_ARCHITECTURE_V1.md](architecture/DESKTOP_ARCHITECTURE_V1.md) |
| Менять интерфейс | [DESKTOP_UI_V1.md](ui/DESKTOP_UI_V1.md) и каталог wireframes |
| Добавить внешний алгоритм | [RESEARCH_PROJECTS.md](../RESEARCH_PROJECTS.md), [THIRD_PARTY.md](../THIRD_PARTY.md), затем backend contract |

## Как изменять документацию

1. Определить владельца требования или контракта, а не создавать ещё одно параллельное
   описание.
2. Сначала обновить нормативный корневой документ, если меняется продуктовая, архитектурная
   или data-model граница.
3. Для сохраняемого формата или backend contract указать версию, migration/compatibility
   path и соответствующие тесты.
4. Обновить связанный `TASKS.md` на русском языке.
5. Проверить относительные ссылки и согласованность терминов.
6. Не выдавать research proposal или wireframe за реализованный контракт.

Технические спецификации и agent-facing документы пишутся на английском; `TASKS.md` и этот
навигационный README — на русском. Имена API, сущностей, полей и кодов сохраняются на
английском во всех документах.
