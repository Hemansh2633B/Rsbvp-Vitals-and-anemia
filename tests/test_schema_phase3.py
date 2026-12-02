"""Phase 3 schema tests: BenchmarkRecord fields, missing != zero, CSV/JSON round-trip."""
import numpy as np
import pytest

from research.backends.schema import (
    BenchmarkRecord, BACKEND_RECORD_SCHEMA_VERSION,
    records_to_json, records_from_json, write_records_json, read_records_json,
    write_records_csv, read_records_csv, validate_record, SchemaError,
)
from research.backends.base import configuration_hash


def _base_record(**overrides):
    data = dict(
        recording_id="rec-1",
        timestamp_s=0.0,
        algorithm="POS",
        roi="forehead",
        pulse_signal=None,
        estimated_hr_bpm=None,
        signal_quality="ok",
        sampling_rate_hz=30.0,
        backend="rsbvp_reference",
        backend_version="1.0.0",
        model_checkpoint=None,
        configuration_hash=configuration_hash({"a": 1}),
        window_end_s=12.0,
    )
    data.update(overrides)
    return BenchmarkRecord(**data)


def test_missing_is_none_not_zero():
    rec = _base_record(estimated_hr_bpm=None)
    assert rec.estimated_hr_bpm is None
    assert rec.measurement_available is False
    assert rec.pulse_signal is None


def test_measurement_available_derived_from_bpm():
    rec = _base_record(estimated_hr_bpm=72.0)
    assert rec.measurement_available is True
    # setting measurement_available=False while bpm present is corrected to True
    rec2 = _base_record(estimated_hr_bpm=72.0, measurement_available=False)
    assert rec2.measurement_available is True


def test_window_duration_derived():
    rec = _base_record(timestamp_s=0.0, window_end_s=12.0)
    assert rec.window_duration_s == 12.0


def test_session_config_engine_fields():
    rec = _base_record(session_id="sess-1", config_id="cfg-abc",
                       engine="rppg_toolbox", engine_version="b7500b8",
                       model_version="DeepPhys")
    assert rec.session_id == "sess-1"
    assert rec.config_id == "cfg-abc"
    assert rec.engine == "rppg_toolbox"
    assert rec.engine_version == "b7500b8"
    assert rec.model_version == "DeepPhys"


def test_config_id_defaults_to_hash_prefix():
    rec = _base_record()
    assert rec.config_id == rec.configuration_hash[:16]


def test_json_roundtrip_preserves_none_and_new_fields():
    recs = [
        _base_record(estimated_hr_bpm=None, session_id="s1", config_id="c1",
                     engine="rsbvp_reference", engine_version="1.0.0",
                     window_duration_s=12.0),
        _base_record(estimated_hr_bpm=72.5, pulse_signal=[0.1, -0.2, None, 0.3],
                     signal_quality="low_quality:low_snr_3.1db"),
    ]
    json_text = records_to_json(recs)
    assert BACKEND_RECORD_SCHEMA_VERSION in json_text
    back = records_from_json(json_text)
    assert len(back) == 2
    assert back[0].estimated_hr_bpm is None
    assert back[0].measurement_available is False
    assert back[0].session_id == "s1"
    assert back[0].window_duration_s == 12.0
    assert back[1].estimated_hr_bpm == 72.5
    assert back[1].measurement_available is True
    assert back[1].pulse_signal == [0.1, -0.2, None, 0.3]


def test_csv_roundtrip_new_fields(tmp_path):
    p = tmp_path / "records.csv"
    recs = [_base_record(estimated_hr_bpm=72.0, session_id="s1", config_id="c1",
                         engine="rsbvp_reference", engine_version="1.0.0",
                         model_version=None, window_duration_s=12.0)]
    write_records_csv(recs, p)
    back = read_records_csv(p)
    assert len(back) == 1
    assert back[0].session_id == "s1"
    assert back[0].config_id == "c1"
    assert back[0].engine == "rsbvp_reference"
    assert back[0].engine_version == "1.0.0"
    assert back[0].window_duration_s == 12.0
    assert back[0].measurement_available is True


def test_rejects_nonfinite_hr_and_bad_hash():
    # NaN/inf are treated as missing (None), never as zero or as a value.
    rec = _base_record(estimated_hr_bpm=float("nan"))
    assert rec.estimated_hr_bpm is None
    assert rec.measurement_available is False
    rec2 = _base_record(estimated_hr_bpm=float("inf"))
    assert rec2.estimated_hr_bpm is None
    with pytest.raises(SchemaError):
        _base_record(configuration_hash="not-a-hash")
    # unknown key rejected by from_dict
    with pytest.raises(SchemaError):
        BenchmarkRecord.from_dict({**_base_record().__dict__, "bogus_key": 1})


def test_quality_token_rejection_buckets():
    rec = _base_record(signal_quality="rejected:excessive_gaps",
                       estimated_hr_bpm=None)
    head = rec.signal_quality.split(":", 1)[0]
    assert head == "rejected"
    assert rec.measurement_available is False


def test_configuration_hash_stable():
    h1 = configuration_hash({"algorithm": "POS", "window_seconds": 12.0})
    h2 = configuration_hash({"window_seconds": 12.0, "algorithm": "POS"})
    assert h1 == h2
    assert len(h1) == 64
