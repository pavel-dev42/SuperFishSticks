from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "output"
ARTIFACTS_DIR = ROOT / "artifacts"
ARTIFACTS_DIR.mkdir(exist_ok=True)

# Горизонты и границы периодов (в номерах дней 1..90)
N_DAYS = 90
TRAIN_END = 57        # метка D+1..D+3 не выходит за день 60
VAL_START = 61
VAL_END = 72          # метка D+1..D+3 не выходит за день 75
HOLDOUT_START = 76
HOLDOUT_END = 90
# Экзаменационное продолжение: дни 91..105 без writeoffs (прогноз строится отдельно)
HISTORY_END = 90
FORECAST_START = 91
FORECAST_END = 105

LABEL_HORIZON = 3
WEEK_HORIZON = 7
WEEK_TRAIN_END = 53   # 53 + 7 = 60
WEEK_VAL_END = 68     # 68 + 7 = 75

TOP_N = 20
MAX_DISCOUNT = (20, 30, 50)
SALES_RATE_WINDOW = 14  # основная скорость продаж: sales_14d / 14
COVERAGE_CAP = 999.0

RANDOM_STATE = 42
