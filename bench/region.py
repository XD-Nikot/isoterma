"""Сверка API для 12 месяцев CRU TS по исходному CSV в отдельном профиле Windows."""
import csv
import json
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench.deploy import live, request

OUT = ROOT / "evidence" / "1.2.0"


def regional_means():
    # Для целых ячеек одинакового углового размера общие множители площади сокращаются.
    data = np.loadtxt(ROOT / "data/europe-russia.csv", delimiter=";", skiprows=1, encoding="utf-8-sig")
    assert data.shape == (2579, 410)
    temp = data[:, 2:].reshape(-1, 34, 12)
    anomalies = temp[:, -1, :] - temp[:, :30, :].mean(axis=1)
    return np.average(anomalies, weights=np.cos(np.deg2rad(data[:, 0])), axis=0)


def main():
    reference = regional_means()
    rows = []
    with tempfile.TemporaryDirectory() as tmp, live(Path(tmp) / "profile") as (base, control, _, _):
        assert control["id"] == "D524D7FDF1CB416D"
        url = base + "v1/calculations"

        def calculate(month, box):
            body = dict(dataset="europe", year=2024, month=month, box=box)
            return request(url, body, {"Content-Type": "application/json"})

        for month, expected in enumerate(reference, 1):
            result = calculate(month, [20, 41, 69, 82])
            assert result["valid_cells"] == 2579 and result["coverage_pct"] == 100
            assert result["state"] == "ok"
            observed = result["anomaly_c"]
            error = abs(observed - expected)
            assert error < 1e-6, (month, error)
            rows.append([month, result["id"], result["valid_cells"], observed, expected, error])
        assert rows[6][1] == "1A6BA032D917F025"
        sample = calculate(7, [36, 54, 39, 57])
        assert sample["id"] == "65ACD3EF4A7E8726" and sample["valid_cells"] == 36
        assert abs(sample["anomaly_c"] - 1.7986735323003207) < 1e-6
        assert request(url + "/" + sample["id"]) == sample
        for box in ([20, 41, 21, 42], [36, 54, 36, 57]):
            try:
                calculate(7, box)
            except HTTPError as exc:
                if exc.code != 400:
                    raise
            else:
                raise AssertionError(f"Принят недопустимый участок {box}")

    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / "region.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["month_2024", "id", "cells", "api_C", "numpy_C", "abs_error_C"])
        writer.writerows(rows)
    (OUT / "request-summary.json").write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf8")
    print("12 months, 2579 cells. Max abs error:", max(row[-1] for row in rows))


if __name__ == "__main__":
    main()
