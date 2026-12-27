"""
Entraînement du modèle IA de prédiction de température à +15 minutes
basé sur le notebook TP_Cold_Chain (Section 10 : adaptation aux 5 variables DHT11).

Variables d'entrée (X) :
    1. Temperature  (°C, instant t)
    2. Humidity     (%, instant t)
    3. Temp_5min    (°C, t - 5 min)
    4. Temp_10min   (°C, t - 10 min)
    5. Temp_15min   (°C, t - 15 min)

Variable cible (y) :
    Target = Temperature à t + 15 min

Usage :
    python train_cold_chain_model.py                 # Génère le dataset Cold Chain 30 jours et entraîne
    python train_cold_chain_model.py cold_chain.xlsx # Entraîne directement depuis le fichier Excel du TP
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

FEATURES = ["Temperature", "Humidity", "Temp_5min", "Temp_10min", "Temp_15min"]
OUTPUT_JSON = Path(__file__).resolve().parent / "cold_chain_model.json"


def generate_cold_chain_dataset(n_minutes: int = 43200, seed: int = 42):
    """
    Génère un dataset réaliste calibré pour la plage ColdChain [10.0 °C – 20.0 °C]
    (30 jours à 1 mesure/minute = 43 200 points) :
    - Régulation normale entre ~12.5 °C et ~17.5 °C
    - Ouvertures de porte / surchauffes provoquant des pics thermiques (jusqu'à 27-29 °C)
    - Refroidissements excessifs (< 10 °C) et retours en plage normale
    - Humidité corrélée (35% à 80%)
    """
    rng = np.random.default_rng(seed)
    temps = np.zeros(n_minutes, dtype=np.float64)
    hums = np.zeros(n_minutes, dtype=np.float64)

    t = 15.0
    h = 54.0
    cooling_on = False
    door_remaining = 0
    power_out_remaining = 0
    cold_drop_remaining = 0

    for i in range(n_minutes):
        ambient = 28.5 + 3.0 * math.sin(2.0 * math.pi * (i % 1440) / 1440.0)

        # Événements réalistes (ouverture porte / panne / sur-refroidissement)
        if door_remaining == 0 and rng.random() < 0.0045:
            door_remaining = int(rng.integers(5, 18))
        if power_out_remaining == 0 and rng.random() < 0.0003:
            power_out_remaining = int(rng.integers(25, 60))
        if cold_drop_remaining == 0 and rng.random() < 0.0012:
            cold_drop_remaining = int(rng.integers(8, 20))

        if power_out_remaining > 0:
            cooling_on = False
            power_out_remaining -= 1
        else:
            if t >= 17.6:
                cooling_on = True
            elif t <= 12.6:
                cooling_on = False

        # Bilan thermique par minute
        dt_heat = 0.022 * (ambient - t) / 14.0
        if door_remaining > 0:
            dt_heat += 0.34 + rng.normal(0.0, 0.04)
            door_remaining -= 1
        if cooling_on:
            dt_heat -= 0.16 + rng.normal(0.0, 0.02)
        if cold_drop_remaining > 0:
            dt_heat -= 0.28 + rng.normal(0.0, 0.03)
            cold_drop_remaining -= 1

        t = float(np.clip(t + dt_heat + rng.normal(0.0, 0.06), 5.0, 31.0))
        target_h = 56.0 - 0.9 * (t - 15.0) + (5.0 if door_remaining > 0 else 0.0)
        h = float(np.clip(h + 0.15 * (target_h - h) + rng.normal(0.0, 0.8), 25.0, 88.0))

        temps[i] = t
        hums[i] = h

    return temps, hums


def load_from_excel(path: Path):
    import pandas as pd

    df = pd.read_excel(path)
    df["Timestamp"] = pd.to_datetime(df["Timestamp"])
    for col in ("Temperature", "Humidity"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.ffill().bfill().sort_values("Timestamp").reset_index(drop=True)
    return df["Temperature"].to_numpy(dtype=np.float64), df["Humidity"].to_numpy(dtype=np.float64)


def build_supervised(temps: np.ndarray, hums: np.ndarray):
    n = len(temps)
    # Indices valides : [15 .. n - 16]
    idx = np.arange(15, n - 15)
    X = np.column_stack([
        temps[idx],
        hums[idx],
        temps[idx - 5],
        temps[idx - 10],
        temps[idx - 15],
    ])
    y = temps[idx + 15]
    return X, y


def export_tree(estimator):
    tree = estimator.tree_
    return {
        "f": [int(v) for v in tree.feature],
        "t": [round(float(v), 5) for v in tree.threshold],
        "l": [int(v) for v in tree.children_left],
        "r": [int(v) for v in tree.children_right],
        "v": [round(float(v[0][0]), 4) for v in tree.value],
    }


def train_and_export(excel_path: Path | None = None):
    if excel_path and excel_path.exists():
        print(f"Chargement du dataset Excel : {excel_path}")
        temps, hums = load_from_excel(excel_path)
        source_label = excel_path.name
    else:
        print("Génération du dataset Cold Chain (43 200 mesures · 1/min · 30 jours)...")
        temps, hums = generate_cold_chain_dataset()
        source_label = "Dataset Cold Chain (43 200 mesures · 1 min)"

    X, y = build_supervised(temps, hums)

    # Séparation chronologique 80 % / 20 % avec marge de 15 min (sans fuite de données)
    split = int(len(X) * 0.8)
    X_train, y_train = X[: split - 15], y[: split - 15]
    X_test, y_test = X[split:], y[split:]

    # 1. Référence naïve (y_hat = Temperature actuelle)
    mae_ref = float(mean_absolute_error(y_test, X_test[:, 0]))

    # 2. Régression Linéaire
    lr = LinearRegression()
    lr.fit(X_train, y_train)
    pred_lr = lr.predict(X_test)
    mae_lr = float(mean_absolute_error(y_test, pred_lr))

    # 3. Random Forest Regressor (compact pour inférence instantanée sans dépendance)
    rf = RandomForestRegressor(
        n_estimators=25,
        max_depth=8,
        min_samples_leaf=8,
        random_state=42,
        n_jobs=-1,
    )
    rf.fit(X_train, y_train)
    pred_rf = rf.predict(X_test)
    mae_rf = float(mean_absolute_error(y_test, pred_rf))

    print(f"MAE Référence           : {mae_ref:.3f} °C")
    print(f"MAE Régression Linéaire : {mae_lr:.3f} °C")
    print(f"MAE Random Forest       : {mae_rf:.3f} °C")

    payload = {
        "model_type": "RandomForestRegressor",
        "horizon_minutes": 15,
        "features": FEATURES,
        "source": source_label,
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "metrics": {
            "mae_reference": round(mae_ref, 3),
            "mae_linear_regression": round(mae_lr, 3),
            "mae_random_forest": round(mae_rf, 3),
        },
        "feature_importances": {
            feat: round(float(imp), 4)
            for feat, imp in zip(FEATURES, rf.feature_importances_)
        },
        "linear_regression": {
            "intercept": round(float(lr.intercept_), 6),
            "coef": [round(float(c), 6) for c in lr.coef_],
        },
        "train_temp_range": [round(float(temps.min()), 2), round(float(temps.max()), 2)],
        "trees": [export_tree(est) for est in rf.estimators_],
    }

    OUTPUT_JSON.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    size_kb = OUTPUT_JSON.stat().st_size / 1024.0
    print(f"Modèle exporté : {OUTPUT_JSON} ({size_kb:.1f} Ko, {len(payload['trees'])} arbres)")


if __name__ == "__main__":
    arg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    train_and_export(arg_path)
