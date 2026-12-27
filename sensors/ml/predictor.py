"""
Moteur d'inférence IA (+15 min) pour ColdChain — zéro dépendance lourde à l'exécution.
Exécute les 25 arbres du RandomForestRegressor entraîné (TP Cold Chain) + la
Régression Linéaire de comparaison, directement sur l'historique SQLite DHT11.
"""

import json
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from django.utils import timezone

from sensors.models import Dht11
from sensors.services import TEMP_MIN, TEMP_MAX

MODEL_PATH = Path(__file__).resolve().parent / "cold_chain_model.json"


@lru_cache(maxsize=1)
def _load_model():
    if not MODEL_PATH.exists():
        return None
    with MODEL_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _eval_tree(tree: dict, x: list[float]) -> float:
    node = 0
    f = tree["f"]
    t = tree["t"]
    left = tree["l"]
    right = tree["r"]
    val = tree["v"]
    while f[node] >= 0:
        if x[f[node]] <= t[node]:
            node = left[node]
        else:
            node = right[node]
    return val[node]


def _predict_rf(model: dict, x: list[float]) -> float:
    trees = model["trees"]
    return sum(_eval_tree(tr, x) for tr in trees) / len(trees)


def _predict_lr(model: dict, x: list[float]) -> float:
    lr = model["linear_regression"]
    return lr["intercept"] + sum(c * v for c, v in zip(lr["coef"], x))


def _find_temp_at_lag(readings: list, latest_dt, minutes_ago: int, fallback_index: int):
    """
    Cherche la mesure la plus proche de (latest_dt - minutes_ago).
    Si les relevés sont très rapprochés (ex. démo ESP8266 toutes les 10 s ou
    simulation rapide), bascule proprement sur un échantillonnage par rang
    afin de capturer fidèlement la pente récente.
    """
    target_dt = latest_dt - timedelta(minutes=minutes_ago)
    best = None
    best_diff = None
    for r in readings:
        if r.temp is None or r.dt is None:
            continue
        diff = abs((r.dt - target_dt).total_seconds())
        if best_diff is None or diff < best_diff:
            best_diff = diff
            best = r

    # Si une mesure existe dans une tolérance de ±4 min, on l'utilise directement
    if best is not None and best_diff is not None and best_diff <= 240:
        return float(best.temp), True

    # Sinon repli propre sur les mesures récentes par indice (démo temps réel)
    idx = min(fallback_index, len(readings) - 1)
    return float(readings[idx].temp), False


def get_temperature_prediction_15min() -> dict:
    """
    Construit le vecteur [Temperature, Humidity, Temp_5min, Temp_10min, Temp_15min]
    à partir de la base Dht11 et retourne la prédiction à +15 minutes ainsi que
    la classification exacte du TP Cold Chain :
      - Incident actuel    : t hors [TEMP_MIN, TEMP_MAX]
      - Alerte préventive  : t conforme, mais prédiction +15 min hors [TEMP_MIN, TEMP_MAX]
      - Situation normale  : t et prédiction +15 min conformes
    """
    model = _load_model()
    if model is None:
        return {
            "available": False,
            "reason": "Modèle IA introuvable (cold_chain_model.json).",
        }

    recent = list(
        Dht11.objects.filter(temp__isnull=False, dt__isnull=False)
        .order_by("-dt", "-id")[:60]
    )

    if len(recent) < 4:
        return {
            "available": False,
            "reason": "Historique insuffisant : au moins 4 mesures sont nécessaires pour estimer la tendance à +15 min.",
            "readings_count": len(recent),
            "metrics": model["metrics"],
            "n_trees": len(model["trees"]),
        }

    latest = recent[0]
    t0 = float(latest.temp)
    hum = float(latest.hum) if latest.hum is not None else 50.0

    t5, exact5 = _find_temp_at_lag(recent, latest.dt, 5, 1)
    t10, exact10 = _find_temp_at_lag(recent, latest.dt, 10, 2)
    t15, exact15 = _find_temp_at_lag(recent, latest.dt, 15, 3)

    x_vec = [t0, hum, t5, t10, t15]

    pred_rf = _predict_rf(model, x_vec)
    pred_lr = _predict_lr(model, x_vec)

    # Le Random Forest ne sait pas extrapoler au-delà de sa plage d'entraînement
    # (ex. lors d'un test capteur à température ambiante > 15 °C).
    # Dans ce cas hors-domaine, on combine proprement la régression linéaire.
    tr_min, tr_max = model.get("train_temp_range", [0.5, 14.5])
    if t0 < tr_min or t0 > tr_max:
        predicted = pred_lr
        active_algo = "Régression Linéaire (extrapolation hors plage RF)"
    else:
        predicted = pred_rf
        active_algo = f"Random Forest ({len(model['trees'])} arbres)"

    # Garde-fou physique réaliste
    predicted = max(-10.0, min(50.0, predicted))
    delta = predicted - t0

    if delta >= 0.25:
        trend_code = "up"
        trend_label = "Hausse prévue"
    elif delta <= -0.25:
        trend_code = "down"
        trend_label = "Refroidissement prévu"
    else:
        trend_code = "stable"
        trend_label = "Température stable"

    # Logique d'alerte exacte de la Cellule 27 du TP Cold Chain
    if not (TEMP_MIN <= t0 <= TEMP_MAX):
        status_code = "incident"
        status_label = "Incident actuel"
        status_detail = (
            f"Température actuelle ({t0:.1f} °C) déjà hors plage {TEMP_MIN:.0f}–{TEMP_MAX:.0f} °C. "
            f"Évolution prévue à +15 min : {predicted:.1f} °C."
        )
    elif not (TEMP_MIN <= predicted <= TEMP_MAX):
        status_code = "preventive"
        status_label = "Alerte préventive"
        direction = "dépasser le seuil max" if predicted > TEMP_MAX else "passer sous le seuil min"
        status_detail = (
            f"Température actuelle normale ({t0:.1f} °C), mais le modèle prévoit de {direction} "
            f"({predicted:.1f} °C dans 15 min). Vérifiez porte et compresseur."
        )
    else:
        status_code = "normal"
        status_label = "Situation normale"
        status_detail = (
            f"Trajectoire thermique conforme : température prévue à {predicted:.1f} °C "
            f"dans 15 min (plage {TEMP_MIN:.0f}–{TEMP_MAX:.0f} °C)."
        )

    horizon_dt = timezone.localtime(latest.dt + timedelta(minutes=15))

    return {
        "available": True,
        "current_temp": round(t0, 1),
        "predicted_temp": round(predicted, 1),
        "pred_rf": round(pred_rf, 1),
        "pred_lr": round(pred_lr, 1),
        "delta": round(delta, 1),
        "delta_str": f"{delta:+.1f} °C",
        "trend_code": trend_code,
        "trend_label": trend_label,
        "status_code": status_code,
        "status_label": status_label,
        "status_detail": status_detail,
        "horizon_time": horizon_dt.strftime("%H:%M"),
        "horizon_minutes": 15,
        "active_algo": active_algo,
        "exact_lags": bool(exact5 and exact10 and exact15),
        "features": {
            "t0": round(t0, 1),
            "hum": round(hum, 1),
            "t5": round(t5, 1),
            "t10": round(t10, 1),
            "t15": round(t15, 1),
        },
        "metrics": model["metrics"],
        "n_trees": len(model["trees"]),
    }
