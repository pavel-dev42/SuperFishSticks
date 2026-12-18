"""JSON API для MVP «Прогноз риска списания и рекомендации по уценке».

Читает готовые артефакты из каталога artifacts/ (их создаёт `python -m src.pipeline`).
Никаких вычислений модели на запросе нет: только чтение, фильтрация и отдача данных.
"""
import csv
import json
import math

import pandas as pd
from django.conf import settings
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.views.decorators.http import require_GET

ARTIFACTS = settings.BASE_DIR / "artifacts"

# mtime -> DataFrame, чтобы не перечитывать CSV на каждый запрос
_CACHE: dict[str, tuple[float, pd.DataFrame]] = {}


class ArtifactMissing(Exception):
    pass


def artifact_path(name: str):
    path = ARTIFACTS / name
    if not path.exists():
        raise ArtifactMissing(
            "Нет файла artifacts/" + name + ". Запустите: python -m src.pipeline"
        )
    return path


def load_csv(name: str) -> pd.DataFrame:
    path = artifact_path(name)
    mtime = path.stat().st_mtime
    cached = _CACHE.get(name)
    if cached and cached[0] == mtime:
        return cached[1]
    frame = pd.read_csv(path)
    _CACHE[name] = (mtime, frame)
    return frame


def load_json(name: str) -> dict:
    path = artifact_path(name)
    return json.loads(path.read_text(encoding="utf-8-sig"))


def clean_value(value):
    """NaN/NaT -> None, numpy-типы -> обычные Python-типы для строгого JSON."""
    if value is None:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        return value.item()
    return value


def records(frame: pd.DataFrame) -> list[dict]:
    return [
        {key: clean_value(value) for key, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def api_view(func):
    @require_GET
    def wrapper(request, *args, **kwargs):
        try:
            return func(request, *args, **kwargs)
        except ArtifactMissing as exc:
            return error(str(exc), status=503)
        except (ValueError, KeyError) as exc:
            return error("Некорректные параметры запроса: " + str(exc), status=400)
    wrapper.__name__ = func.__name__
    wrapper.__doc__ = func.__doc__
    return wrapper


def _int_param(request, name: str, default=None, required: bool = False):
    raw = request.GET.get(name, "").strip()
    if raw == "":
        if required:
            raise ValueError("не задан параметр " + name)
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError("параметр " + name + " должен быть целым числом") from exc


@api_view
def overview(request):
    summary = load_json("final_summary.json")
    recs = load_csv("recommendations_top20.csv")
    metrics = summary.get("metrics_validation", {})
    scenarios = load_csv("scenarios_validation.csv")
    weekly = load_csv("weekly_forecast_summary.csv")
    models = load_csv("model_comparison_validation.csv")
    scenario_c = scenarios[scenarios["scenario"].str.startswith("C.")]
    return JsonResponse({
        "summary": summary,
        "kpi": {
            "final_model": summary.get("final_model"),
            "prob_threshold": summary.get("prob_threshold"),
            "precision_at_20": metrics.get("precision_at_20"),
            "recall_at_20": metrics.get("recall_at_20"),
            "f1_at_20": metrics.get("f1_at_20"),
            "saved_margin_top20": metrics.get("saved_margin_top20"),
            "n_recommended_validation": metrics.get("n_recommended"),
            "n_markdown_validation": metrics.get("n_markdown"),
            "n_positive_validation": metrics.get("n_positives"),
            "net_effect_c": float(scenario_c["net_effect_vs_A"].iloc[0]) if len(scenario_c) else None,
            "total_recommendations": int(len(recs)),
            "holdout_recommendations": int((recs["day_num"] >= 76).sum()),
            "n_models": int(len(models)),
            "weekly_corr": float(weekly["corr"].iloc[0]) if len(weekly) else None,
            "weekly_forecast_total": float(weekly["forecast_total"].iloc[0]) if len(weekly) else None,
            "weekly_fact_total": float(weekly["fact_total"].iloc[0]) if len(weekly) else None,
        },
        "stores": sorted(int(x) for x in recs["store_id"].unique()),
        "days": [
            {"day_num": int(day), "date": str(group["date"].iloc[0]), "split": "validation" if day <= 72 else "holdout"}
            for day, group in recs.groupby("day_num", sort=True)
        ],
        "actions": [
            {"action": str(action), "count": int(count)}
            for action, count in recs["action"].value_counts().sort_index().items()
        ],
    })


def _filtered_recommendations(request) -> pd.DataFrame:
    frame = load_csv("recommendations_top20.csv")
    store_id = _int_param(request, "store_id")
    day_num = _int_param(request, "day_num")
    if store_id is not None:
        frame = frame[frame["store_id"] == store_id]
    if day_num is not None:
        frame = frame[frame["day_num"] == day_num]
    action = request.GET.get("action", "").strip()
    if action == "markdown":
        frame = frame[frame["is_markdown_rec"] == 1]
    elif action == "shelf":
        frame = frame[frame["is_shelf_rec"] == 1]
    elif action:
        raise ValueError("неизвестный фильтр action")
    text = request.GET.get("q", "").strip().casefold()
    if text:
        mask = pd.Series(False, index=frame.index)
        for column in ("batch_id", "category", "reason", "product_id"):
            mask |= frame[column].astype(str).str.casefold().str.contains(text, regex=False)
        frame = frame[mask]
    return frame.sort_values(["day_num", "store_id", "rank_in_store_day"], kind="stable")


@api_view
def recommendations(request):
    frame = _filtered_recommendations(request)
    size = _int_param(request, "size", 25)
    page = _int_param(request, "page", 1)
    if size not in (10, 25, 50, 100):
        raise ValueError("size должен быть 10, 25, 50 или 100")
    total = int(len(frame))
    last_page = max(1, math.ceil(total / size))
    if not 1 <= page <= last_page:
        raise ValueError("страница вне диапазона")
    start = (page - 1) * size
    page_frame = frame.iloc[start:start + size]
    validation = frame[frame["day_num"] <= 72]
    labelled = validation[validation["label_validation_only"].notna()]
    return JsonResponse({
        "rows": records(page_frame),
        "total": total,
        "page": page,
        "size": size,
        "last_page": last_page,
        "summary": {
            "markdown": int((frame["is_markdown_rec"] == 1).sum()),
            "shelf": int((frame["is_shelf_rec"] == 1).sum()),
            "validation_total": int(len(labelled)),
            "validation_true": int((labelled["label_validation_only"] == 1).sum()),
            "validation_false": int((labelled["label_validation_only"] == 0).sum()),
            "expected_loss_sum": float(frame["expected_loss"].sum()) if total else 0.0,
            "qty_on_hand_sum": int(frame["qty_on_hand"].sum()) if total else 0,
            "is_holdout": bool(total and frame["day_num"].min() >= 76),
        },
    })


@api_view
def recommendations_export(request):
    frame = _filtered_recommendations(request)
    columns = list(frame.columns)

    class Echo:
        def write(self, value):
            return value

    def stream():
        writer = csv.writer(Echo())
        yield "\ufeff" + writer.writerow(columns)
        for row in frame.itertuples(index=False, name=None):
            yield "".join(writer.writerow(["" if clean_value(v) is None else v for v in row]))

    response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="recommendations_top20.csv"'
    return response


@api_view
def models(request):
    frame = load_csv("model_comparison_validation.csv")
    summary = load_json("final_summary.json")
    rows = records(frame)
    for row in rows:
        row["selected"] = row.get("model") == summary.get("final_model")
    return JsonResponse({"rows": rows, "selected": summary.get("final_model"),
                         "threshold": summary.get("prob_threshold"),
                         "selection_rule": summary.get("selection_rule")})


@api_view
def scenarios(request):
    frame = load_csv("scenarios_validation.csv")
    uplift = load_json("final_summary.json").get("uplift", {})
    return JsonResponse({"rows": records(frame), "uplift": uplift})


@api_view
def weekly(request):
    summary_frame = load_csv("weekly_forecast_summary.csv")
    frame = load_csv("weekly_forecast.csv")
    stores = sorted(int(x) for x in frame["store_id"].unique())
    categories = sorted(str(x) for x in frame["category"].unique())
    days_all = sorted(int(x) for x in frame["day_num"].unique())
    store_id = _int_param(request, "store_id")
    day_num = _int_param(request, "day_num")
    category = request.GET.get("category", "").strip()
    filtered = frame
    if store_id is not None:
        filtered = filtered[filtered["store_id"] == store_id]
    if day_num is not None:
        filtered = filtered[filtered["day_num"] == day_num]
    if category:
        filtered = filtered[filtered["category"] == category]
    filtered = filtered.sort_values(["day_num", "store_id", "category"], kind="stable")
    return JsonResponse({
        "summary": records(summary_frame),
        "rows": records(filtered),
        "stores": stores,
        "categories": categories,
        "days": days_all,
    })


@api_view
def checks(request):
    data_checks = load_csv("checks_data.csv")
    solution_checks = load_csv("checks_solution.csv")
    log = load_csv("cleaning_log.csv")
    return JsonResponse({
        "data_checks": records(data_checks),
        "solution_checks": records(solution_checks),
        "cleaning_log": records(log),
        "solution_passed": bool(solution_checks["passed"].astype(str).str.lower().isin(["true", "1"]).all()),
    })


def _filtered_future(request) -> pd.DataFrame:
    frame = load_csv("recommendations_future.csv")
    store_id = _int_param(request, "store_id")
    day_num = _int_param(request, "day_num")
    if store_id is not None:
        frame = frame[frame["store_id"] == store_id]
    if day_num is not None:
        frame = frame[frame["day_num"] == day_num]
    action = request.GET.get("action", "").strip()
    if action == "markdown":
        frame = frame[frame["is_markdown_rec"] == 1]
    elif action == "shelf":
        frame = frame[frame["is_shelf_rec"] == 1]
    elif action:
        raise ValueError("неизвестный фильтр action")
    text = request.GET.get("q", "").strip().casefold()
    if text:
        mask = pd.Series(False, index=frame.index)
        for column in ("batch_id", "category", "reason", "product_id"):
            mask |= frame[column].astype(str).str.casefold().str.contains(text, regex=False)
        frame = frame[mask]
    return frame.sort_values(["day_num", "store_id", "rank_in_store_day"], kind="stable")


@api_view
def future(request):
    meta = load_json("future_summary.json")
    frame = _filtered_future(request)
    size = _int_param(request, "size", 25)
    page = _int_param(request, "page", 1)
    if size not in (10, 25, 50, 100):
        raise ValueError("size должен быть 10, 25, 50 или 100")
    total = int(len(frame))
    last_page = max(1, math.ceil(total / size))
    if not 1 <= page <= last_page:
        raise ValueError("страница вне диапазона")
    start = (page - 1) * size
    return JsonResponse({
        "meta": meta,
        "rows": records(frame.iloc[start:start + size]),
        "total": total,
        "page": page,
        "size": size,
        "last_page": last_page,
        "summary": {
            "markdown": int((frame["is_markdown_rec"] == 1).sum()),
            "shelf": int((frame["is_shelf_rec"] == 1).sum()),
            "expected_loss_sum": float(frame["expected_loss"].sum()) if total else 0.0,
            "qty_on_hand_sum": int(frame["qty_on_hand"].sum()) if total else 0,
            "mean_risk": float(frame["risk_prob"].mean()) if total else None,
        },
    })


@api_view
def future_export(request):
    frame = _filtered_future(request)
    columns = list(frame.columns)

    class Echo:
        def write(self, value):
            return value

    def stream():
        writer = csv.writer(Echo())
        yield "\ufeff" + writer.writerow(columns)
        for row in frame.itertuples(index=False, name=None):
            yield "".join(writer.writerow(["" if clean_value(v) is None else v for v in row]))

    response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="recommendations_days_91_105.csv"'
    return response


@api_view
def metrics_daily(request):
    frame = load_csv("metrics_validation_by_store_day.csv")
    store_id = _int_param(request, "store_id")
    if store_id is not None:
        frame = frame[frame["store_id"] == store_id]
    frame = frame.sort_values(["store_id", "day_num"], kind="stable")
    return JsonResponse({"rows": records(frame), "stores": sorted(int(x) for x in frame["store_id"].unique())})


def not_found(request, exception=None):
    return JsonResponse({"error": "Не найдено"}, status=404)
