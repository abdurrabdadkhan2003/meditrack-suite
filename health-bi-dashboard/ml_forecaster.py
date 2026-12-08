import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, cast

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier, RandomForestRegressor
from sklearn.metrics import brier_score_loss, mean_absolute_error, roc_auc_score
from sklearn.model_selection import train_test_split

DEPARTMENTS = ["General OPD", "Dental", "Diagnostics", "Pharmacy"]
DEPT_TO_CODE = {dept: idx for idx, dept in enumerate(DEPARTMENTS)}
NO_SHOW_FEATURES = [
    "lead_time_days",
    "day_of_week",
    "appointment_hour",
    "department",
    "prior_no_show_count",
    "sms_reminder_sent",
]


def _generate_synthetic_no_show_dataset(n_samples: int = 800, seed: int = 42) -> pd.DataFrame:
    """Generates a deterministic synthetic appointment dataset for no-show training."""
    rng = np.random.default_rng(seed)
    lead_time = rng.integers(0, 45, size=n_samples)
    day_of_week = rng.integers(0, 7, size=n_samples)
    appt_hour = rng.integers(8, 19, size=n_samples)
    dept_code = rng.integers(0, len(DEPARTMENTS), size=n_samples)
    prior_no_shows = rng.choice([0, 0, 0, 1, 1, 2, 3, 4], size=n_samples)
    sms_sent = rng.choice([0, 1], size=n_samples, p=[0.28, 0.72])

    logits = (
        -2.35
        + 0.045 * lead_time
        + 0.65 * prior_no_shows
        - 1.15 * sms_sent
        + 0.35 * (day_of_week >= 5).astype(float)
        + 0.25 * (appt_hour >= 16).astype(float)
        + 0.15 * (dept_code == 2).astype(float)
    )
    probs = 1.0 / (1.0 + np.exp(-logits))
    labels = rng.binomial(1, probs)

    return pd.DataFrame(
        {
            "lead_time_days": lead_time,
            "day_of_week": day_of_week,
            "appointment_hour": appt_hour,
            "department": dept_code,
            "prior_no_show_count": prior_no_shows,
            "sms_reminder_sent": sms_sent,
            "no_show": labels,
        }
    )


def _resolve_dept_code(appt: dict) -> int:
    dept_val = appt.get("department")
    if isinstance(dept_val, int):
        return dept_val % len(DEPARTMENTS)
    if isinstance(dept_val, str) and dept_val in DEPT_TO_CODE:
        return DEPT_TO_CODE[dept_val]
    return int(appt.get("staff_id", 1) or 1) % len(DEPARTMENTS)


def _encode_feature_frame(records: List[dict]) -> pd.DataFrame:
    """Converts appointment dicts into the numeric feature matrix expected by the classifier."""
    rows = []
    for rec in records:
        ts = pd.to_datetime(rec.get("scheduled_time"), errors="coerce")
        dow = int(rec.get("day_of_week", ts.weekday() if not pd.isna(ts) else 2)) % 7
        hour = int(rec.get("appointment_hour", ts.hour if not pd.isna(ts) else 10))
        rows.append(
            {
                "lead_time_days": float(rec.get("lead_time_days", 7)),
                "day_of_week": dow,
                "appointment_hour": hour,
                "department": _resolve_dept_code(rec),
                "prior_no_show_count": int(rec.get("prior_no_show_count", 0)),
                "sms_reminder_sent": int(bool(rec.get("sms_reminder_sent", 1))),
            }
        )
    return pd.DataFrame(rows, columns=NO_SHOW_FEATURES)


def _build_live_no_show_dataset(live_appointments: Optional[List[dict]]) -> Optional[pd.DataFrame]:
    """Converts live API appointments with COMPLETED/NO_SHOW labels into a training DataFrame."""
    if not live_appointments:
        return None
    rows = []
    for idx, appt in enumerate(live_appointments):
        status_val = str(appt.get("status", "")).upper()
        if status_val not in {"COMPLETED", "NO_SHOW"}:
            continue
        ts = pd.to_datetime(appt.get("scheduled_time"), errors="coerce")
        if pd.isna(ts):
            continue
        rows.append(
            {
                "lead_time_days": int(appt.get("lead_time_days", (idx % 21) + 1)),
                "day_of_week": int(ts.weekday()),
                "appointment_hour": int(ts.hour) if ts.hour else 10,
                "department": _resolve_dept_code(appt),
                "prior_no_show_count": int(appt.get("prior_no_show_count", idx % 3)),
                "sms_reminder_sent": int(bool(appt.get("sms_reminder_sent", 1))),
                "no_show": 1 if status_val == "NO_SHOW" else 0,
            }
        )
    df = pd.DataFrame(rows)
    if len(df) >= 100 and df["no_show"].nunique() == 2 and df["no_show"].value_counts().min() >= 6:
        return df
    return None


class NoShowRiskClassifier:
    """Calibrated GradientBoosting classifier predicting appointment no-show probabilities."""

    def __init__(self, random_state: int = 42, live_appointments: Optional[List[dict]] = None):
        self.random_state = random_state
        base_clf = GradientBoostingClassifier(
            n_estimators=80,
            max_depth=3,
            learning_rate=0.08,
            random_state=self.random_state,
        )
        self.model = CalibratedClassifierCV(estimator=base_clf, method="sigmoid", cv=3)
        self.roc_auc: float = 0.0
        self.brier_score: float = 0.0
        self.training_mode: str = "SYNTHETIC_BOOTSTRAP"
        self._ref_lead_times: np.ndarray = np.array([], dtype=float)
        self._feature_importances: Dict[str, float] = {}
        self._fit(live_appointments=live_appointments)

    def _fit(self, live_appointments: Optional[List[dict]] = None) -> None:
        live_df = _build_live_no_show_dataset(live_appointments)
        if live_df is not None:
            df = live_df
            self.training_mode = "LIVE_DB"
        else:
            df = _generate_synthetic_no_show_dataset(n_samples=800, seed=self.random_state)
            self.training_mode = "SYNTHETIC_BOOTSTRAP"

        self._ref_lead_times = df["lead_time_days"].to_numpy(dtype=float)
        X = df[NO_SHOW_FEATURES]
        y = df["no_show"]
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.25, random_state=self.random_state, stratify=y
        )
        self.model.fit(X_train, y_train)
        y_prob = self.model.predict_proba(X_test)[:, 1]
        self.roc_auc = round(float(roc_auc_score(y_test, y_prob)), 4)
        self.brier_score = round(float(brier_score_loss(y_test, y_prob)), 4)

        raw_importances = np.mean(
            [cast(Any, cal).estimator.feature_importances_ for cal in self.model.calibrated_classifiers_],
            axis=0,
        )
        total = float(np.sum(raw_importances)) or 1.0
        normalized = {
            feat: round(float(val / total), 4)
            for feat, val in zip(NO_SHOW_FEATURES, raw_importances)
        }
        self._feature_importances = dict(
            sorted(normalized.items(), key=lambda item: item[1], reverse=True)
        )

    def predict_proba(self, records: List[dict]) -> np.ndarray:
        """Returns calibrated no-show probability for each appointment record."""
        if not records:
            return np.array([], dtype=float)
        X = _encode_feature_frame(records)
        return self.model.predict_proba(X)[:, 1]

    @staticmethod
    def classify_tier(probability: float) -> str:
        """Maps calibrated probability into LOW, MEDIUM, or HIGH risk tier."""
        if probability >= 0.55:
            return "HIGH"
        if probability >= 0.25:
            return "MEDIUM"
        return "LOW"

    @staticmethod
    def recommended_action(tier: str, sms_sent: int) -> str:
        """Prescribes operational intervention for the assigned risk tier."""
        if tier == "HIGH":
            return "Priority Phone Outreach + Overbook Buffer" if sms_sent else "Urgent SMS + Phone Confirm"
        if tier == "MEDIUM":
            return "Automated SMS Reminder" if not sms_sent else "24h Follow-Up SMS"
        return "Standard Queue"

    def get_feature_importances(self) -> Dict[str, float]:
        """Returns normalized feature importance weights sorted descending."""
        return dict(self._feature_importances)

    def score_appointments(self, records: List[dict]) -> List[dict]:
        """Scores appointment dicts with probabilities, risk tiers, and interventions."""
        probs = self.predict_proba(records)
        scored = []
        for rec, prob in zip(records, probs):
            prob_val = round(float(prob), 4)
            tier = self.classify_tier(prob_val)
            sms_flag = int(bool(rec.get("sms_reminder_sent", 1)))
            dept_name = rec.get("department")
            if not isinstance(dept_name, str) or dept_name not in DEPT_TO_CODE:
                dept_name = DEPARTMENTS[_resolve_dept_code(rec)]
            scored.append(
                {
                    "appointment_id": rec.get("appointment_id"),
                    "patient_id": rec.get("patient_id"),
                    "department": dept_name,
                    "scheduled_time": rec.get("scheduled_time", ""),
                    "lead_time_days": int(rec.get("lead_time_days", 0)),
                    "prior_no_show_count": int(rec.get("prior_no_show_count", 0)),
                    "sms_reminder_sent": bool(sms_flag),
                    "no_show_probability": prob_val,
                    "risk_tier": tier,
                    "recommended_action": self.recommended_action(tier, sms_flag),
                }
            )
        return scored


def generate_synthetic_upcoming_appointments(
    n_records: int = 60,
    start_date: Optional[datetime] = None,
    seed: int = 42,
) -> List[dict]:
    """Builds deterministic upcoming synthetic appointments for risk scoring."""
    rng = np.random.default_rng(seed)
    base = (start_date or (datetime.now() + timedelta(days=1))).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    records = []
    for idx in range(1, n_records + 1):
        day_offset = int(rng.integers(0, 14))
        hour = int(rng.integers(8, 18))
        appt_dt = (base + timedelta(days=day_offset)).replace(hour=hour)
        records.append(
            {
                "appointment_id": 5000 + idx,
                "patient_id": int(rng.integers(1, 201)),
                "department": DEPARTMENTS[int(rng.integers(0, len(DEPARTMENTS)))],
                "scheduled_time": appt_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "lead_time_days": int(rng.integers(2, 42)),
                "day_of_week": appt_dt.weekday(),
                "appointment_hour": hour,
                "prior_no_show_count": int(rng.choice([0, 0, 1, 1, 2, 3, 4])),
                "sms_reminder_sent": int(rng.choice([0, 1], p=[0.38, 0.62])),
            }
        )
    return records


def _build_footfall_features(day_index: int, dow: int, rolling_7d_avg: float) -> List[float]:
    """Encodes cyclical day-of-week and trend features for footfall regression."""
    angle = 2.0 * np.pi * (dow / 7.0)
    return [
        float(day_index),
        float(np.sin(angle)),
        float(np.cos(angle)),
        float(1 if dow >= 5 else 0),
        float(rolling_7d_avg),
    ]


def _build_live_footfall_history(live_appointments: Optional[List[dict]]) -> Optional[pd.DataFrame]:
    """Aggregates historical live appointments (<= latest completed day) if >= 28 days exist."""
    if not live_appointments:
        return None
    today = datetime.now().date()
    hist_dates = []
    for appt in live_appointments:
        status_val = str(appt.get("status", "")).upper()
        ts = pd.to_datetime(appt.get("scheduled_time"), errors="coerce")
        if pd.isna(ts):
            continue
        # Exclude future scheduled bookings from historical arrival counts
        if status_val == "SCHEDULED" and ts.date() > today:
            continue
        hist_dates.append(ts.date())

    if not hist_dates:
        return None
    daily = pd.Series(hist_dates).value_counts().sort_index()
    if len(daily) < 28:
        return None
    rows = [
        {"date": dt, "day_index": idx, "day_of_week": dt.weekday(), "arrivals": int(cnt)}
        for idx, (dt, cnt) in enumerate(daily.items())
    ]
    df = pd.DataFrame(rows)
    df["rolling_7d_avg"] = (
        df["arrivals"].rolling(window=7, min_periods=1).mean().shift(1).fillna(df["arrivals"].iloc[0])
    )
    return df


class FootfallStaffingForecaster:
    """RandomForest multi-day patient footfall forecaster with 95% confidence bounds."""

    def __init__(self, random_state: int = 42, live_appointments: Optional[List[dict]] = None):
        self.random_state = random_state
        self.model = RandomForestRegressor(
            n_estimators=100,
            max_depth=6,
            max_features=0.8,
            random_state=self.random_state,
        )
        self.mae: float = 0.0
        self.residual_std: float = 3.0
        self.training_mode: str = "SYNTHETIC_BOOTSTRAP"
        self.history_df: pd.DataFrame = pd.DataFrame()
        self._fit(live_appointments=live_appointments)

    def _generate_historical_footfall(self, n_days: int = 90) -> pd.DataFrame:
        rng = np.random.default_rng(self.random_state)
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=n_days - 1)
        dow_effect = {0: 14, 1: 11, 2: 9, 3: 10, 4: 6, 5: -16, 6: -24}

        rows = []
        for idx in range(n_days):
            cur_date = start_date + timedelta(days=idx)
            dow = cur_date.weekday()
            base = 62.0 + 0.08 * idx + dow_effect[dow] + float(rng.normal(0, 3.5))
            arrivals = max(22, int(round(base)))
            rows.append({"date": cur_date, "day_index": idx, "day_of_week": dow, "arrivals": arrivals})

        df = pd.DataFrame(rows)
        df["rolling_7d_avg"] = (
            df["arrivals"].rolling(window=7, min_periods=1).mean().shift(1).fillna(df["arrivals"].iloc[0])
        )
        return df

    def _fit(self, live_appointments: Optional[List[dict]] = None) -> None:
        live_df = _build_live_footfall_history(live_appointments)
        if live_df is not None:
            df = live_df
            self.training_mode = "LIVE_DB"
        else:
            df = self._generate_historical_footfall(n_days=90)
            self.training_mode = "SYNTHETIC_BOOTSTRAP"
        self.history_df = df

        features = np.array(
            [
                _build_footfall_features(int(r.day_index), int(r.day_of_week), float(r.rolling_7d_avg))
                for r in df.itertuples(index=False)
            ]
        )
        targets = df["arrivals"].to_numpy(dtype=float)

        split_idx = max(14, len(df) - 14)
        X_train, X_val = features[:split_idx], features[split_idx:]
        y_train, y_val = targets[:split_idx], targets[split_idx:]

        self.model.fit(X_train, y_train)
        if len(X_val) > 0:
            val_preds = self.model.predict(X_val)
            self.mae = round(float(mean_absolute_error(y_val, val_preds)), 2)
            self.residual_std = float(np.std(y_val - val_preds, ddof=1)) if len(y_val) > 1 else 3.0

        self.model.fit(features, targets)

    @staticmethod
    def calculate_required_clinicians(predicted_arrivals: float) -> int:
        """Applies 1:18 clinician-to-patient ratio with a minimum floor of 2 clinicians."""
        return max(2, int(math.ceil(max(0.0, predicted_arrivals) / 18.0)))

    @staticmethod
    def _peak_window_for_day(dow: int) -> str:
        if dow >= 5:
            return "11:00 - 13:00"
        if dow in (0, 1):
            return "09:30 - 11:30"
        return "10:00 - 12:00"

    def forecast_next_7_days(
        self,
        start_date: Optional[datetime] = None,
        horizon_days: int = 7,
    ) -> List[dict]:
        """Generates 7-to-14-day daily arrivals, 95% confidence intervals, peak windows, and staffing."""
        last_hist_date = self.history_df["date"].iloc[-1]
        base_date = start_date.date() if isinstance(start_date, datetime) else (last_hist_date + timedelta(days=1))
        recent_arrivals = list(self.history_df["arrivals"].tail(7).astype(float))
        base_idx = int(self.history_df["day_index"].iloc[-1]) + 1
        z_95 = float(stats.norm.ppf(0.975))

        forecasts = []
        for offset in range(max(1, min(horizon_days, 14))):
            cur_date = base_date + timedelta(days=offset)
            dow = cur_date.weekday()
            rolling_avg = float(np.mean(recent_arrivals[-7:]))
            x_vec = np.array([_build_footfall_features(base_idx + offset, dow, rolling_avg)])

            tree_preds = np.array([float(tree.predict(x_vec)[0]) for tree in self.model.estimators_])
            mean_pred = float(np.mean(tree_preds))
            tree_std = float(np.std(tree_preds, ddof=1)) if len(tree_preds) > 1 else 2.0
            std_pred = math.sqrt(tree_std ** 2 + self.residual_std ** 2)

            pred_arrivals = max(1, int(round(mean_pred)))
            lower_95 = max(0, int(math.floor(mean_pred - z_95 * std_pred)))
            upper_95 = max(pred_arrivals, int(math.ceil(mean_pred + z_95 * std_pred)))
            lower_95 = min(lower_95, pred_arrivals)

            forecasts.append(
                {
                    "date": cur_date.strftime("%Y-%m-%d"),
                    "day_name": cur_date.strftime("%A"),
                    "predicted_arrivals": pred_arrivals,
                    "lower_95": lower_95,
                    "upper_95": upper_95,
                    "peak_hour_window": self._peak_window_for_day(dow),
                    "required_clinicians": self.calculate_required_clinicians(pred_arrivals),
                }
            )
            recent_arrivals.append(float(pred_arrivals))
        return forecasts

    def get_recent_actuals(self, days: int = 14) -> List[dict]:
        """Returns the most recent historical daily arrivals for charting."""
        tail_df = self.history_df.tail(days)
        return [
            {
                "date": row.date.strftime("%Y-%m-%d"),
                "day_name": row.date.strftime("%A"),
                "actual_arrivals": int(row.arrivals),
            }
            for row in tail_df.itertuples(index=False)
        ]


def recommend_overbooking_slots(
    scheduled_slots: int,
    predicted_no_show_rate: float,
    room_capacity: int = 85,
) -> dict:
    """Calculates safe daily overbooking buffer slots without exceeding clinic room capacity."""
    safe_slots = max(0, int(scheduled_slots))
    clamped_rate = min(max(float(predicted_no_show_rate), 0.0), 0.95)
    cap = max(1, int(room_capacity))

    expected_no_shows = safe_slots * clamped_rate
    expected_attending = safe_slots - expected_no_shows
    available_headroom = max(0, cap - int(math.ceil(expected_attending)))
    recommended_buffer = max(0, min(int(math.floor(expected_no_shows)), available_headroom))

    projected_attending = round(expected_attending + recommended_buffer * (1.0 - clamped_rate), 1)
    utilization_pct = round(min(100.0, (projected_attending / cap) * 100.0), 1)

    return {
        "scheduled_slots": safe_slots,
        "predicted_no_show_rate": round(clamped_rate, 4),
        "expected_no_shows": round(expected_no_shows, 1),
        "room_capacity": cap,
        "recommended_overbook_slots": recommended_buffer,
        "projected_attending": projected_attending,
        "projected_utilization_pct": utilization_pct,
    }


def build_overbooking_schedule(
    forecast_days: List[dict],
    avg_no_show_rate: float,
    room_capacity: int = 85,
) -> List[dict]:
    """Builds a multi-day overbooking buffer plan aligned with predicted daily footfall."""
    schedule = []
    for day in forecast_days:
        rec = recommend_overbooking_slots(
            scheduled_slots=int(day["predicted_arrivals"]),
            predicted_no_show_rate=avg_no_show_rate,
            room_capacity=room_capacity,
        )
        rec["date"] = day["date"]
        rec["day_name"] = day["day_name"]
        schedule.append(rec)
    return schedule


def simulate_surge_capacity(
    roster: List[dict],
    surge_pct: int,
    absent_clinicians: int,
    baseline_daily_patients: int = 72,
    patients_per_clinician: int = 18,
) -> dict:
    """Simulates patient surge and staff absences to flag clinical staffing gaps."""
    on_shift = [member for member in roster if member.get("shift_status", "ON_DUTY") == "ON_DUTY"]
    baseline_active = len(on_shift) if on_shift else len(roster)
    available_clinicians = max(0, baseline_active - max(0, int(absent_clinicians)))

    projected_demand = int(round(baseline_daily_patients * (1.0 + max(0, surge_pct) / 100.0)))
    required_clinicians = max(2, int(math.ceil(projected_demand / max(1, patients_per_clinician))))
    staffing_gap = available_clinicians - required_clinicians

    if staffing_gap <= -2:
        alert_level = "CRITICAL"
    elif staffing_gap < 0:
        alert_level = "WARNING"
    else:
        alert_level = "NOMINAL"

    return {
        "surge_pct": int(surge_pct),
        "absent_clinicians": int(absent_clinicians),
        "projected_patient_demand": projected_demand,
        "available_clinicians": available_clinicians,
        "required_clinicians": required_clinicians,
        "staffing_gap": staffing_gap,
        "alert_level": alert_level,
    }


def compute_model_drift_report(
    classifier: NoShowRiskClassifier,
    forecaster: FootfallStaffingForecaster,
    scored_appointments: Optional[List[dict]] = None,
) -> dict:
    """Evaluates Brier probability calibration and KS feature/footfall distribution drift."""
    arrivals = forecaster.history_df["arrivals"].to_numpy(dtype=float)
    if len(arrivals) >= 28:
        ref_window = arrivals[:-14]
        recent_window = arrivals[-14:]
        ks_res = stats.ks_2samp(ref_window, recent_window)
        ks_stat, ks_pval = float(ks_res[0]), float(ks_res[1])
    else:
        ks_stat, ks_pval = 0.0, 1.0

    if scored_appointments and len(classifier._ref_lead_times) > 0:
        cur_leads = np.array([float(r.get("lead_time_days", 7)) for r in scored_appointments])
        lead_res = stats.ks_2samp(classifier._ref_lead_times, cur_leads)
        lead_ks, lead_pval = float(lead_res[0]), float(lead_res[1])
    else:
        lead_ks, lead_pval = 0.0, 1.0

    min_pval = min(float(ks_pval), float(lead_pval))
    return {
        "training_mode": classifier.training_mode,
        "footfall_training_mode": forecaster.training_mode,
        "roc_auc": classifier.roc_auc,
        "brier_score": classifier.brier_score,
        "calibration_status": "WELL_CALIBRATED" if classifier.brier_score < 0.22 else "RECALIBRATION_RECOMMENDED",
        "footfall_mae": forecaster.mae,
        "ks_statistic": round(max(float(ks_stat), float(lead_ks)), 4),
        "ks_pvalue": round(min_pval, 4),
        "drift_detected": bool(min_pval < 0.05),
    }


def _select_appointments_to_score(live_appointments: Optional[List[dict]]) -> List[dict]:
    if live_appointments:
        scheduled = [
            appt for appt in live_appointments
            if str(appt.get("status", "")).upper() == "SCHEDULED"
        ]
        if scheduled:
            return scheduled[:100]
    return generate_synthetic_upcoming_appointments(n_records=60, seed=42)


def run_predictive_pipeline(
    room_capacity: int = 85,
    live_appointments: Optional[List[dict]] = None,
    horizon_days: int = 7,
) -> dict:
    """Executes all ML forecasting, no-show scoring, drift diagnostics, and overbooking engines."""
    classifier = NoShowRiskClassifier(random_state=42, live_appointments=live_appointments)
    forecaster = FootfallStaffingForecaster(random_state=42, live_appointments=live_appointments)

    upcoming_appts = _select_appointments_to_score(live_appointments)
    scored_appts = classifier.score_appointments(upcoming_appts)
    avg_ns_prob = float(np.mean([row["no_show_probability"] for row in scored_appts])) if scored_appts else 0.12

    forecast_horizon = forecaster.forecast_next_7_days(horizon_days=horizon_days)
    actuals_14d = forecaster.get_recent_actuals(days=14)
    overbooking_horizon = build_overbooking_schedule(
        forecast_horizon, avg_no_show_rate=avg_ns_prob, room_capacity=room_capacity
    )
    drift_report = compute_model_drift_report(classifier, forecaster, scored_appointments=scored_appts)

    tier_counts = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
    for row in scored_appts:
        tier_counts[row["risk_tier"]] += 1

    return {
        "model_metrics": {
            "no_show_roc_auc": classifier.roc_auc,
            "brier_score": classifier.brier_score,
            "footfall_mae": forecaster.mae,
            "projected_7d_arrivals": sum(day["predicted_arrivals"] for day in forecast_horizon[:7]),
            "projected_horizon_arrivals": sum(day["predicted_arrivals"] for day in forecast_horizon),
            "avg_no_show_probability": round(avg_ns_prob, 4),
            "total_recommended_overbook_slots": sum(
                item["recommended_overbook_slots"] for item in overbooking_horizon
            ),
        },
        "drift_report": drift_report,
        "feature_importances": classifier.get_feature_importances(),
        "actuals_14d": actuals_14d,
        "daily_forecast": forecast_horizon,
        "no_show_summary": {
            "total_scored": len(scored_appts),
            "tier_counts": tier_counts,
            "avg_no_show_probability": round(avg_ns_prob, 4),
        },
        "scored_appointments": scored_appts,
        "overbooking_recommendations": overbooking_horizon,
    }
