# research/run_adapter.py
# SAMSUNG V4 — NEW STRATEGY ENGINE. STAGE G.2.
# RESEARCH RUN ADAPTER & HISTORICAL PIPELINE INTEGRATION.
#
# РЕАЛИЗОВАН ВАРИАНТ B ИЗ STAGE G.1 (RECOMMENDED_ARCHITECTURE.md):
#   Strategy Profile (Stage G) + ОТДЕЛЬНЫЙ Research Run Adapter (новый
#   слой композиции) + принятый исторический движок (Stage E/E.1).
#
# Публичный API:
#   run_research(spec, feed, *, sidecar_dir, registry=None)
#     -> ResearchRunResult(report, run_id, sidecar, sidecar_path,
#                          identity, spec_fingerprint, adapter_version)
#
# Последовательность (ТЗ Stage G.2 §6):
#   1. Проверить ResearchRunSpec (fail-closed);
#   2. Разрешить профиль Stage G публичным resolve_profile();
#   3. Создать EngineConfig через ResolvedProfile.to_engine_config();
#   4. Получить конфигурацию входа Stage A через публичный
#      LegacySamsungV4Strategy().build_regression_config(profile);
#   5. Проверить совместимость конфигураций (спека vs профиль,
#      спека vs фид, фид vs профиль — принятая функция Stage E.1
#      validate_feed_engine_config_consistency);
#   6. Передать конфигурации в принятый BacktestEngine;
#   7. Выполнить исторический прогон через run_full() Stage E;
#   8. Получить результат принятого движка;
#   9. Создать identity sidecar (canonical JSON, атомарная запись);
#  10. Вернуть результат с run_id и путём к sidecar.
#
# ЖЁСТКИЕ ПРАВИЛА (ТЗ §3, §6, §12):
#   * ИСПОЛЬЗУЮТСЯ ТОЛЬКО публичные принятые API Stage A/G/E; ни одна
#     реализация НЕ копируется; вторых реализаций BacktestEngine нет;
#     внутренняя механика движка не меняется;
#   * календарь: схема Stage G не расширяется; to_engine_config()
#     канонически даёт calendar=None; если календарь участвует
#     (calendar_mode=PRESENT), он берётся ТОЛЬКО из принятой
#     конфигурации фида Stage E и передаётся в финальную EngineConfig
#     ЯВНО через ПРИНЯТЫЙ конструктор EngineConfig (ТЗ §9);
#     fingerprint Stage G (resolved_config_hash, calendar=None)
#     сохраняется в sidecar как отдельное поле;
#   * никакой оптимизации, подбора параметров, новых фильтров;
#   * никакой сети, брокера, ордеров; только офлайн.
#
# ADX (ТЗ §8): адаптер НЕ исправляет поведение ADX hysteresis legacy-
#   стратегии (правки Stage A запрещены). Фактическое поведение
#   задокументировано в ADX_HYSTERESIS_AUDIT.md и проверено тестами
#   tests/test_research_adx_semantics.py.
#
# STRATEGY LOGIC: UNCHANGED. RESEARCH ONLY. NO LIVE ORDERS. NO BROKER.
# NO NETWORK. OFFLINE ONLY.

from __future__ import annotations

import platform
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional

from historical_engine.data_feed import HistoricalDataFeed
from historical_engine.engine import (
    BacktestEngine,
    validate_feed_engine_config_consistency,
)
from historical_engine.models import EngineConfig, EngineConfigError
from strategy_profiles.models import (
    ProfileCompatibilityError,
    ResolvedProfile,
    UnknownProfileError,
)
from strategy_profiles.registry import ProfileRegistry
from strategy_profiles.resolver import resolve_profile
from strategies.legacy_samsung_v4.strategy import LegacySamsungV4Strategy

from .identity_sidecar import (
    build_identity_core,
    build_run_id,
    build_sidecar,
    now_utc_iso,
    write_sidecar,
)
from .run_spec import (
    CALENDAR_MODE_ABSENT,
    CALENDAR_MODE_PRESENT,
    ResearchRunSpec,
)
from .validation import (
    ResearchCompatibilityError,
    ResearchError,
    ResearchSpecError,
)

# Версия адаптера (входит в identity core; смена версии = смена
# исследовательского контура).
ADAPTER_VERSION = "stage_g2_research_adapter_v1"

# ПРИНЯТЫЕ ЯКОРЯ (реальные коммиты репозитория Samsung-V4-BASELINE;
# каждый хеш проверен git cat-file -t commit). Используются в sidecar
# для связывания результата с принятым исходным состоянием (ТЗ §7).
STAGE_ANCHORS: Dict[str, str] = {
    "baseline_initial": "884cefd6f12a99f6adc14b5ed4c9eeda21d32e04",
    "stage_a_2_1_accepted": "103d22d34d483fbb7179d1fef07dd0e24b51dfcd",
    "stage_b_1_accepted": "e413c5bd6bdec436ffd7aeece4c28b5e969c6306",
    "stage_c_1_accepted": "ee5080828dc71af5091d172568c7f6072c91196a",
    "stage_e_1_accepted": "b6bcc5bc1e49a753d5903884b3d446471d7073d0",
    "stage_f_accepted": "7ab2b360388535914a9e3206890860d67dd17fb8",
    "stage_g_accepted": "bfe8f54ee19c69a94d5b126c9e166ee8e467a8fd",
    "repo_head_after_stage_g1": "674182f729aecfc9157900c69bf57ed9148d37b4",
}


@dataclass(frozen=True)
class ResearchRunResult:
    """Результат исследования: отчёт принятого движка + идентификация.

    report          — dict отчёта BacktestEngine.run_full() (Stage E);
                      НЕ изменяется адаптером;
    run_id          — идентификатор экземпляра прогона (может
                      различаться между запусками, ТЗ §7);
    sidecar         — dict identity sidecar (canonical JSON записан);
    sidecar_path    — путь к записанному sidecar;
    identity        — identity-ядро (детерминированные хеши
                      конфигураций; у повторных прогонов с теми же
                      настройками и данными совпадают);
    spec_fingerprint — SHA-256 канонического ResearchRunSpec;
    adapter_version — версия адаптера.
    """
    report: Mapping[str, Any]
    run_id: str
    sidecar: Mapping[str, Any]
    sidecar_path: str
    identity: Mapping[str, Any]
    spec_fingerprint: str
    adapter_version: str


def _require_feed_data_identity(feed: HistoricalDataFeed) -> str:
    """Данные БЕЗ проверяемой идентичности — отказ (ТЗ §7 правило 5).

    data_sha256 фида — детерминированный SHA-256 серии (принятый Stage E);
    подменять отсутствующее значение фиктивным запрещено: если хеша нет,
    прогон невозможен.
    """
    data_sha256 = feed.data_sha256
    if not isinstance(data_sha256, str) or len(data_sha256) != 64:
        raise ResearchCompatibilityError(
            "фид не предоставляет проверяемой идентичности данных "
            f"(data_sha256={data_sha256!r}); прогон запрещён (ТЗ §7: "
            "отсутствующий data_sha256 не подменяется фиктивным)")
    return data_sha256


def _check_spec_matches_profile(spec: ResearchRunSpec,
                                resolved: ResolvedProfile) -> None:
    """Заявленная идентичность spec обязана совпадать с разрешённым
    профилем Stage G (fail-closed; профиль — единственный источник
    параметров движка, ТЗ §5 «не дублировать параметры»)."""
    params = resolved.parameters
    differences = []
    if spec.figi != params["figi"]:
        differences.append(
            f"figi: spec={spec.figi!r} != "
            f"profile={params['figi']!r}")
    if spec.ticker != params["ticker"]:
        differences.append(
            f"ticker: spec={spec.ticker!r} != "
            f"profile={params['ticker']!r}")
    if repr(float(spec.initial_cash)) != repr(float(params["initial_cash"])):
        differences.append(
            f"initial_cash: spec={spec.initial_cash!r} != "
            f"profile={params['initial_cash']!r}")
    if int(spec.lot_size) != int(params["lot_size"]):
        differences.append(
            f"lot_size: spec={spec.lot_size!r} != "
            f"profile={params['lot_size']!r}")
    if repr(float(spec.contract_multiplier)) \
            != repr(float(params["contract_multiplier"])):
        differences.append(
            f"contract_multiplier: spec={spec.contract_multiplier!r} != "
            f"profile={params['contract_multiplier']!r}")
    if differences:
        raise ResearchCompatibilityError(
            "ResearchRunSpec противоречит разрешённому профилю Stage G "
            f"{resolved.profile_id!r}: " + "; ".join(differences) +
            ". Профиль — единственный источник параметров движка; "
            "спека их переопределять не может (fail-closed)")


def _final_engine_config(base_cfg: EngineConfig,
                         feed_cfg: EngineConfig,
                         spec: ResearchRunSpec) -> EngineConfig:
    """Финальная EngineConfig прогона.

    ABSENT: ровно ResolvedProfile.to_engine_config() (calendar=None) —
    ТЗ §6 шаг 3 без отступлений.

    PRESENT: та же конфигурация через ПРИНЯТЫЙ конструктор EngineConfig
    с calendar, взятым ИЗ принятой конфигурации фида (единственный
    источник календаря; параллельная сборка календаря запрещена,
    ТЗ §9). Все значения полей — ТОЛЬКО из base_cfg (никакого
    пере-вывода); спецификация параметров не расширяется.
    """
    if spec.calendar_mode == CALENDAR_MODE_ABSENT:
        return base_cfg
    calendar = feed_cfg.calendar
    return EngineConfig(
        figi=base_cfg.figi,
        ticker=base_cfg.ticker,
        initial_cash=base_cfg.initial_cash,
        commission_rate=base_cfg.commission_rate,
        slippage_rate=base_cfg.slippage_rate,
        stop_loss_fraction=base_cfg.stop_loss_fraction,
        take_profit_fraction=base_cfg.take_profit_fraction,
        lot_size=base_cfg.lot_size,
        contract_multiplier=base_cfg.contract_multiplier,
        risk_per_trade_fraction=base_cfg.risk_per_trade_fraction,
        max_position_notional_fraction=base_cfg \
            .max_position_notional_fraction,
        expected_candle_interval_seconds=base_cfg \
            .expected_candle_interval_seconds,
        gap_policy=base_cfg.gap_policy,
        calendar=calendar,
    )


def run_research(spec: ResearchRunSpec, feed: HistoricalDataFeed, *,
                 sidecar_dir: str,
                 registry: Optional[ProfileRegistry] = None
                 ) -> ResearchRunResult:
    """Выполнить воспроизводимый исторический прогон по spec (ТЗ §6).

    Аргументы:
      spec         — ResearchRunSpec (полное описание прогона);
      feed         — ПРИНЯТЫЙ HistoricalDataFeed Stage E (данные уже
                     собраны и валидированы принятым конвейером;
                     адаптер данные не загружает — сети нет, ТЗ §3);
      sidecar_dir  — СУЩЕСТВУЮЩИЙ каталог для identity sidecar
                     (обязателен: каждый успешный прогон обязан иметь
                     идентификационную запись, ТЗ §7);
      registry     — необязательный реестр профилей Stage G (None =
                     DEFAULT_REGISTRY поставки — то же умолчание, что
                     у принятого resolve_profile).

    Fail-closed: любое нарушение — исключение (ResearchSpecError,
    ResearchCompatibilityError, ProfileError/UnknownProfileError
    Stage G, EngineConfigError Stage E, DataFeedError Stage E);
    частичного результата и sidecar при отказе НЕ существует.
    """
    # 1. Spec (повторная валидация: защита от повреждения после сборки)
    if not isinstance(spec, ResearchRunSpec):
        raise ResearchSpecError(
            "run_research: требуется ResearchRunSpec; получено "
            f"{type(spec).__name__}")
    spec.validate()

    # 2. Фид — точный принятый тип (конвенция Stage E).
    if type(feed) is not HistoricalDataFeed:
        raise ResearchCompatibilityError(
            "run_research: требуется точный тип HistoricalDataFeed "
            f"(Stage E); получено {type(feed).__name__}")

    # 3. Профиль Stage G — публичный резолвер (fail-closed, без
    #    fallback; UnknownProfileError при неизвестном id).
    resolved = resolve_profile(spec.engine_profile_id, registry)

    # 4. EngineConfig через ПРИНЯТЫЙ ResolvedProfile.to_engine_config()
    #    (calendar=None — канонический fingerprint Stage G).
    base_cfg = resolved.to_engine_config()

    # 5a. Идентичность spec == разрешённый профиль.
    _check_spec_matches_profile(spec, resolved)

    # 5b. Конфигурация входа Stage A — публичный
    #     build_regression_config(profile_name) (единственный легальный
    #     путь; неизвестный профиль — отказ Stage A, без fallback).
    strategy = LegacySamsungV4Strategy()
    strategy_config = strategy.build_regression_config(
        spec.legacy_entry_profile)

    # 5c. Совместимость с фидом (данные уже собраны принятым
    #     конвейером; инструмент обязан совпадать; проверка
    #     интерпретации данных выполняется ниже — после сборки
    #     финальной конфигурации, включая календарный режим).
    feed_cfg = feed.engine_config
    if feed_cfg.figi != spec.figi:
        raise ResearchCompatibilityError(
            f"figi фида {feed_cfg.figi!r} != figi spec {spec.figi!r}")
    if feed_cfg.ticker != spec.ticker:
        raise ResearchCompatibilityError(
            f"ticker фида {feed_cfg.ticker!r} != ticker spec "
            f"{spec.ticker!r}")

    # 5d. Календарная идентичность (ТЗ §9): режим spec обязан точно
    #     соответствовать факту; несоответствие — отказ (никакой
    #     «незаметной замены календаря»).
    feed_calendar = feed_cfg.calendar
    if spec.calendar_mode == CALENDAR_MODE_PRESENT \
            and feed_calendar is None:
        raise ResearchCompatibilityError(
            "calendar_mode=PRESENT, но конфигурация фида без календаря "
            "(calendar=None): прогон лишился бы календарной "
            "идентичности; отказ (fail-closed)")
    if spec.calendar_mode == CALENDAR_MODE_ABSENT \
            and feed_calendar is not None:
        raise ResearchCompatibilityError(
            "calendar_mode=ABSENT, но конфигурация фида содержит "
            "календарь: скрытый календарь запрещён; приведите "
            "конфигурацию фида в соответствие spec (fail-closed)")
    calendar_sha256 = None
    if spec.calendar_mode == CALENDAR_MODE_PRESENT:
        calendar_sha256 = feed_calendar.calendar_sha256()
        if spec.calendar_sha256_expected is not None \
                and calendar_sha256 != spec.calendar_sha256_expected:
            raise ResearchCompatibilityError(
                "отпечаток календаря фида не совпал с ожидаемым: "
                f"фид={calendar_sha256} != "
                f"spec={spec.calendar_sha256_expected}")

    # 5e. Идентичность данных (ТЗ §7 правила 4-5).
    data_sha256 = _require_feed_data_identity(feed)
    if spec.data_sha256_expected is not None \
            and data_sha256 != spec.data_sha256_expected:
        raise ResearchCompatibilityError(
            "data_sha256 фида не совпал с ожидаемым: "
            f"фид={data_sha256} != spec={spec.data_sha256_expected}; "
            "данные иного состава не сопоставимы с заявленным прогоном")

    # 6-7. Финальная конфигурация и принятый движок.
    final_cfg = _final_engine_config(base_cfg, feed_cfg, spec)

    # Принятая проверка Stage E.1 (Correction 3): интервал/политика
    # гэпов/календарь между ФИНАЛЬНОЙ конфигурацией прогона и
    # конфигурацией фида (при PRESENT финальная конфигурация несёт
    # календарь фида — проверка обязана сравнивать одинаковые режимы,
    # иначе честный календарный прогон был бы отвергнут ошибочно).
    validate_feed_engine_config_consistency(final_cfg, feed_cfg)

    # Инвариант Stage G: fingerprint разрешённого профиля совпадает с
    # config_sha256() конфигурации calendar=None (свойство проверяется
    # и тестами Stage G; здесь — повторная проверка перед прогоном).
    if resolved.resolved_config_hash != base_cfg.config_sha256():
        raise ProfileCompatibilityError(
            "resolved_config_hash не совпал с config_sha256() "
            "to_engine_config(): fingerprint канонизации повреждён")

    engine = BacktestEngine(strategy=strategy,
                            strategy_config=strategy_config,
                            engine_config=final_cfg,
                            feed=feed)

    # 8. Полный исторический прогон через принятый интерфейс Stage E.
    report = engine.run_full()

    # 9. Identity sidecar (ТЗ §7).
    identity = build_identity_core(
        spec_fingerprint=spec.fingerprint(),
        engine_profile_id=resolved.profile_id,
        engine_profile_version=resolved.profile_version,
        engine_profile_hash=resolved.profile_hash,
        resolved_config_hash=resolved.resolved_config_hash,
        engine_config_sha256=final_cfg.config_sha256(),
        legacy_entry_profile=spec.legacy_entry_profile,
        strategy_id=strategy_config.strategy_id,
        strategy_version=strategy_config.strategy_version,
        strategy_config_hash=strategy_config.config_hash,
        figi=final_cfg.figi,
        ticker=final_cfg.ticker,
        initial_cash=final_cfg.initial_cash,
        lot_size=final_cfg.lot_size,
        contract_multiplier=final_cfg.contract_multiplier,
        data_sha256=data_sha256,
        data_source_id=spec.data_source_id,
        candle_count=feed.length,
        calendar={
            "mode": spec.calendar_mode,
            "sha256": calendar_sha256,
            "coverage_start_date": (
                feed_cfg.calendar.coverage_start_date.isoformat()
                if feed_calendar is not None else None),
            "coverage_end_date": (
                feed_cfg.calendar.coverage_end_date.isoformat()
                if feed_calendar is not None else None),
            "session_count": (
                feed_cfg.calendar.session_count
                if feed_calendar is not None else None),
        },
        adapter_version=ADAPTER_VERSION,
        stage_anchors=STAGE_ANCHORS,
    )
    created_at_utc = now_utc_iso()
    run_id = build_run_id(identity, created_at_utc=created_at_utc)
    sidecar = build_sidecar(
        identity_core=identity,
        run_id=run_id,
        created_at_utc=created_at_utc,
        python_version=platform.python_version(),
        engine_report_run_id=str(report["metadata"]["run_id"]),
        report_sha256=str(report["report_sha256"]),
        segment_label=str(report["metadata"]["segment_label"]),
        engine_version=str(report["metadata"]["engine_version"]),
    )
    sidecar_path = write_sidecar(sidecar, sidecar_dir)

    # 10. Результат + идентификатор прогона + путь к sidecar.
    return ResearchRunResult(
        report=report,
        run_id=run_id,
        sidecar=sidecar,
        sidecar_path=sidecar_path,
        identity=identity,
        spec_fingerprint=spec.fingerprint(),
        adapter_version=ADAPTER_VERSION,
    )


# Экспорт исключений слоя для харнесов (удобство публичного API).
__all__ = [
    "ADAPTER_VERSION",
    "STAGE_ANCHORS",
    "ResearchRunResult",
    "run_research",
    "ResearchError",
    "ResearchSpecError",
    "ResearchCompatibilityError",
    "UnknownProfileError",
    "EngineConfigError",
]
