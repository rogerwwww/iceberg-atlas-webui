import importlib
import time

import pytest
from werkzeug.security import generate_password_hash


ETHANOL_SMILES = "CCO"
ETHANOL_FORMULA = "C2H6O"
ETHANOL_INCHIKEY = "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"


@pytest.fixture
def dual_atlas(monkeypatch, tmp_path):
    monkeypatch.setenv("FLASK_SECRET_KEY", "glacier-model-test")
    module = importlib.import_module("webui.app")

    iceberg_pub = tmp_path / "iceberg_public"
    iceberg_nist = tmp_path / "iceberg_nist"
    glacier_pub = tmp_path / "glacier_public"
    glacier_nist = tmp_path / "glacier_nist"

    for root in (iceberg_pub, iceberg_nist, glacier_pub, glacier_nist):
        (root / "h_plus_out_mgf").mkdir(parents=True)
        (root / "h_minus_out_mgf").mkdir(parents=True)

    monkeypatch.setenv("ICEBERG_MASS_INDEX_DIR", str(tmp_path / "indexes"))
    monkeypatch.setattr(module, "BASE_MGF_DIR", iceberg_pub)
    monkeypatch.setattr(
        module,
        "ADDUCT_TO_DIR",
        {
            "[M+H]+": iceberg_pub / "h_plus_out_mgf",
            "[M-H]-": iceberg_pub / "h_minus_out_mgf",
        },
    )
    monkeypatch.setattr(module, "NIST_MGF_DIR", iceberg_nist)
    monkeypatch.setattr(
        module,
        "NIST_ADDUCT_TO_DIR",
        {
            "[M+H]+": iceberg_nist / "h_plus_out_mgf",
            "[M-H]-": iceberg_nist / "h_minus_out_mgf",
        },
    )
    monkeypatch.setattr(module, "GLACIER_MGF_DIR", glacier_pub)
    monkeypatch.setattr(
        module,
        "GLACIER_ADDUCT_TO_DIR",
        {
            "[M+H]+": glacier_pub / "h_plus_out_mgf",
            "[M-H]-": glacier_pub / "h_minus_out_mgf",
        },
    )
    monkeypatch.setattr(module, "GLACIER_NIST_MGF_DIR", glacier_nist)
    monkeypatch.setattr(
        module,
        "GLACIER_NIST_ADDUCT_TO_DIR",
        {
            "[M+H]+": glacier_nist / "h_plus_out_mgf",
            "[M-H]-": glacier_nist / "h_minus_out_mgf",
        },
    )
    monkeypatch.setattr(module, "JOB_STORE_DIR", tmp_path / "jobs")
    monkeypatch.setattr(module, "_ANALYTICS_DB_PATH", None)
    pw_hash = generate_password_hash("Password!1")
    monkeypatch.setattr(
        module,
        "_load_users",
        lambda: {
            "plain@example.com": {"password": pw_hash, "role": "user", "created": ""},
            "nist@example.com": {"password": pw_hash, "role": "authorized_user", "created": ""},
        },
    )
    monkeypatch.setitem(module.app.config, "TESTING", True)
    monkeypatch.setitem(module.app.config, "SECRET_KEY", "glacier-model-test")
    return module, iceberg_pub, iceberg_nist, glacier_pub, glacier_nist


def _write_mgf(
    module,
    adduct_dir,
    formula,
    inchikey,
    smiles,
    peaks,
    ce=10,
    adduct="[M+H]+",
    description="prediction",
):
    path = adduct_dir / module.common.get_formula_subdir(formula) / f"{formula}.mgf"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(
            f"BEGIN IONS\n"
            f"DESCRIPTION={description}\n"
            f"FORMULA={formula}\n"
            f"INCHIKEY={inchikey}\n"
            f"SMILES={smiles}\n"
            f"ADDUCT={adduct}\n"
            f"COLLISION_ENERGY={ce}\n"
            f"{peaks}\n"
            f"END IONS\n"
        )
    return path


def _run_job(module, client, **form_data):
    response = client.post("/api/retrieve_start", data=form_data)
    assert response.status_code == 200
    job_id = response.get_json()["job_id"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = module._job_get(job_id)
        if job.status in ("done", "error"):
            return job_id, job
        time.sleep(0.01)
    pytest.fail("Retrieval job did not finish")


def test_homepage_model_switcher_and_glacier_mode_ui(dual_atlas):
    module, *_ = dual_atlas
    client = module.app.test_client()

    # Default ICEBERG mode
    resp_iceberg = client.get("/")
    assert resp_iceberg.status_code == 200
    html_iceberg = resp_iceberg.get_data(as_text=True)
    assert "<title>ICEBERG Spectrum Retrieval</title>" in html_iceberg
    assert 'id="model-switcher-btn"' in html_iceberg
    assert 'data-model="glacier"' in html_iceberg
    assert "ICEBERG 2.0" in html_iceberg
    assert "everyday in-silico fragmentation" in html_iceberg
    assert "new state-of-the-art" in html_iceberg
    assert 'name="model" value="iceberg"' in html_iceberg
    assert 'class="model-beta-banner"' not in html_iceberg
    assert '<option value="Orbitrap" selected>Orbitrap</option>' in html_iceberg
    assert '<option value="QTOF">' not in html_iceberg
    assert '<option value="IT-FT">' not in html_iceberg
    assert '<option value="GC">' not in html_iceberg

    # GLACIER mode
    resp_glacier = client.get("/?model=glacier")
    assert resp_glacier.status_code == 200
    html_glacier = resp_glacier.get_data(as_text=True)
    assert "<title>GLACIER (Beta) Spectrum Retrieval</title>" in html_glacier
    assert "Graph Learning of Atomic Component Instances via End-to-end Recognition" in html_glacier
    assert "https://arxiv.org/abs/2606.29161" in html_glacier
    assert "GLACIER atlas" in html_glacier
    assert "NeurIPS 2026" in html_glacier
    assert "glacier_illustration.svg" in html_glacier
    assert "https://iceberg-ms.mit.edu/dav/glacier/" in html_glacier
    assert 'class="model-beta-badge"' in html_glacier
    assert 'class="model-beta-banner"' in html_glacier
    assert 'name="model" value="glacier"' in html_glacier
    assert 'window.ACTIVE_MODEL = "glacier"' in html_glacier

    # Unknown model falls back cleanly to ICEBERG
    resp_unknown = client.get("/?model=doesnotexist")
    assert resp_unknown.status_code == 200
    assert "<title>ICEBERG Spectrum Retrieval</title>" in resp_unknown.get_data(as_text=True)


def test_retrieval_switches_backend_between_iceberg_and_glacier(dual_atlas):
    module, iceberg_pub, _, glacier_pub, _ = dual_atlas
    precursor_mz = module.common.formula_mass(ETHANOL_FORMULA) + module.common.ion2mass["[M+H]+"]
    ce = module.round_ev(module.common.nce_to_ev(30, precursor_mz))

    _write_mgf(
        module,
        iceberg_pub / "h_plus_out_mgf",
        ETHANOL_FORMULA,
        "ICEBERGKEYAAAA-UHFFFAOYSA-N",
        ETHANOL_SMILES,
        "29.0 100\n45.0 80",
        ce=ce,
        description="ICEBERG prediction",
    )
    _write_mgf(
        module,
        glacier_pub / "h_plus_out_mgf",
        ETHANOL_FORMULA,
        "GLACIERKEYAAAA-UHFFFAOYSA-N",
        ETHANOL_SMILES,
        "31.0 100\n45.0 90",
        ce=ce,
        description="GLACIER prediction",
    )

    client = module.app.test_client()

    # Formula mode — ICEBERG
    job_id_i, job_i = _run_job(
        module,
        client,
        model="iceberg",
        search_mode="formula",
        formula=ETHANOL_FORMULA,
        adduct="[M+H]+",
        spectrum_text="29.0 100\n45.0 80",
        spectrum_nce="30",
        spectrum_mode="single",
        spectrum_stepped_nces="",
    )
    assert job_i.status == "done", job_i.error
    assert job_i.result_context["model"] == "iceberg"
    assert [h["inchikey"] for h in job_i.result_context["results"]] == ["ICEBERGKEYAAAA-UHFFFAOYSA-N"]
    page_i = client.get(f"/result/{job_id_i}").get_data(as_text=True)
    assert "<title>ICEBERG Spectrum Retrieval</title>" in page_i

    # Formula mode — GLACIER
    job_id_g, job_g = _run_job(
        module,
        client,
        model="glacier",
        search_mode="formula",
        formula=ETHANOL_FORMULA,
        adduct="[M+H]+",
        spectrum_text="31.0 100\n45.0 90",
        spectrum_nce="30",
        spectrum_mode="single",
        spectrum_stepped_nces="",
    )
    assert job_g.status == "done", job_g.error
    assert job_g.result_context["model"] == "glacier"
    assert [h["inchikey"] for h in job_g.result_context["results"]] == ["GLACIERKEYAAAA-UHFFFAOYSA-N"]
    page_g = client.get(f"/result/{job_id_g}").get_data(as_text=True)
    assert "<title>GLACIER (Beta) Spectrum Retrieval</title>" in page_g
    assert 'window.ACTIVE_MODEL = "glacier"' in page_g

    # Mass mode — GLACIER
    _, job_mass = _run_job(
        module,
        client,
        model="glacier",
        search_mode="mass",
        query_mass=str(precursor_mz),
        mass_type="mz",
        mass_ppm="10",
        adduct="[M+H]+",
        spectrum_text="31.0 100\n45.0 90",
        spectrum_nce="30",
        spectrum_mode="single",
        spectrum_stepped_nces="",
    )
    assert job_mass.status == "done", job_mass.error
    assert job_mass.result_context["model"] == "glacier"
    assert [h["inchikey"] for h in job_mass.result_context["results"]] == ["GLACIERKEYAAAA-UHFFFAOYSA-N"]


def test_explore_and_download_route_by_model_and_gate_nist(dual_atlas):
    module, iceberg_pub, _, glacier_pub, glacier_nist = dual_atlas

    _write_mgf(
        module,
        iceberg_pub / "h_plus_out_mgf",
        ETHANOL_FORMULA,
        ETHANOL_INCHIKEY,
        ETHANOL_SMILES,
        "29.0 100",
        ce=15,
        description="ICEBERG prediction",
    )
    _write_mgf(
        module,
        glacier_pub / "h_plus_out_mgf",
        ETHANOL_FORMULA,
        ETHANOL_INCHIKEY,
        ETHANOL_SMILES,
        "31.0 100",
        ce=15,
        description="GLACIER prediction",
    )
    # Add a NIST-only compound to GLACIER NIST (methanol: CH4O)
    meth_keys = module.smiles_to_lookup_keys("CO")
    _write_mgf(
        module,
        glacier_nist / "h_plus_out_mgf",
        meth_keys["formula"],
        meth_keys["inchikey"],
        meth_keys["canonical_smiles"],
        "31.0 100",
        ce=15,
        description="GLACIER NIST prediction",
    )

    client = module.app.test_client()

    # Explore ICEBERG vs GLACIER returns different peaks
    r_ice = client.get(f"/api/query_smiles?smiles={ETHANOL_SMILES}&adduct=%5BM%2BH%5D%2B&nce=30&model=iceberg")
    assert r_ice.status_code == 200
    d_ice = r_ice.get_json()
    assert d_ice["model"] == "iceberg"
    assert d_ice["pred_spectrum"]["peaks"][0][0] == pytest.approx(29.0)

    r_gla = client.get(f"/api/query_smiles?smiles={ETHANOL_SMILES}&adduct=%5BM%2BH%5D%2B&nce=30&model=glacier")
    assert r_gla.status_code == 200
    d_gla = r_gla.get_json()
    assert d_gla["model"] == "glacier"
    assert d_gla["pred_spectrum"]["peaks"][0][0] == pytest.approx(31.0)

    # Download MGF routes by model
    dl_ice = client.get(f"/download_mgf?formula={ETHANOL_FORMULA}&adduct=%5BM%2BH%5D%2B&model=iceberg")
    assert dl_ice.status_code == 200
    assert b"ICEBERG prediction" in dl_ice.data
    assert b"GLACIER prediction" not in dl_ice.data

    dl_gla = client.get(f"/download_mgf?formula={ETHANOL_FORMULA}&adduct=%5BM%2BH%5D%2B&model=glacier")
    assert dl_gla.status_code == 200
    assert b"GLACIER prediction" in dl_gla.data
    assert b"ICEBERG prediction" not in dl_gla.data

    # GLACIER NIST entry is gated for anonymous users and visible for authorized_user
    # Ensure a public CH4O file exists (without methanol) so NIST 403 path is exercised
    _write_mgf(
        module,
        glacier_pub / "h_plus_out_mgf",
        meth_keys["formula"],
        "OTHERKEYAAAAAA-UHFFFAOYSA-N",
        "CO",
        "15.0 100",
        ce=15,
    )
    r_anon = client.get("/api/query_smiles?smiles=CO&adduct=%5BM%2BH%5D%2B&nce=30&model=glacier")
    assert r_anon.status_code == 403
    assert r_anon.get_json()["requires_nist_access"] is True

    with client.session_transaction() as session:
        session["_user_id"] = "nist@example.com"
        session["_fresh"] = True
    r_auth = client.get("/api/query_smiles?smiles=CO&adduct=%5BM%2BH%5D%2B&nce=30&model=glacier")
    assert r_auth.status_code == 200
    assert r_auth.get_json()["model"] == "glacier"


def test_unconfigured_glacier_returns_clear_error(dual_atlas, monkeypatch):
    module, *_ = dual_atlas
    monkeypatch.setattr(module, "GLACIER_MGF_DIR", None)
    monkeypatch.setattr(module, "GLACIER_ADDUCT_TO_DIR", {})
    client = module.app.test_client()

    r_explore = client.get(f"/api/query_smiles?smiles={ETHANOL_SMILES}&model=glacier")
    assert r_explore.status_code == 503
    assert "not configured" in r_explore.get_json()["error"].lower()

    _, job = _run_job(
        module,
        client,
        model="glacier",
        search_mode="formula",
        formula=ETHANOL_FORMULA,
        adduct="[M+H]+",
        spectrum_text="31.0 100",
        spectrum_nce="30",
        spectrum_mode="single",
        spectrum_stepped_nces="",
    )
    assert job.status == "error"
    assert "not configured" in job.error.lower()


@pytest.mark.parametrize("search_mode", ["formula", "mass"])
def test_gated_retrieval_requires_the_authorized_account(dual_atlas, search_mode):
    module, _, _, _, glacier_nist = dual_atlas
    precursor_mz = module.common.formula_mass(ETHANOL_FORMULA) + module.common.ion2mass["[M+H]+"]
    _write_mgf(
        module,
        glacier_nist / "h_plus_out_mgf",
        ETHANOL_FORMULA,
        ETHANOL_INCHIKEY,
        ETHANOL_SMILES,
        "29.0 100\n45.0 80",
        ce=module.round_ev(module.common.nce_to_ev(30, precursor_mz)),
    )
    form_data = dict(
        model="glacier",
        search_mode=search_mode,
        formula=ETHANOL_FORMULA,
        query_mass=str(precursor_mz),
        adduct="[M+H]+",
        spectrum_text="29.0 100\n45.0 80",
        spectrum_nce="30",
        spectrum_mode="single",
        spectrum_stepped_nces="",
    )
    public = module.app.test_client()
    nist = module.app.test_client()
    with nist.session_transaction() as session:
        session["_user_id"] = "nist@example.com"

    _, public_job = _run_job(module, public, **form_data)
    if search_mode == "formula":
        assert public_job.status == "error"
        assert "No GLACIER atlas spectra found" in public_job.error
    else:
        assert public_job.status == "done"
        assert public_job.result_context["results"] == []

    job_id, nist_job = _run_job(module, nist, **form_data)
    assert nist_job.status == "done", nist_job.error
    assert [hit["inchikey"] for hit in nist_job.result_context["results"]] == [ETHANOL_INCHIKEY]
    progress_url = f"/api/retrieve_progress/{job_id}"
    result_url = f"/result/{job_id}"
    assert nist.get(progress_url).status_code == 200
    result = nist.get(result_url)
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "private, no-store"
    assert public.get(progress_url).status_code == 404
    assert public.get(result_url).status_code == 404


def test_files_route_supports_glacier_model(dual_atlas):
    module, _, _, glacier_pub, _ = dual_atlas
    (glacier_pub / "h_plus_out_mgf" / "glacier_sample.mgf").write_bytes(b"GLACIER_DATA")
    client = module.app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = "plain@example.com"
        session["_fresh"] = True

    listing = client.get("/files/public/h_plus?model=glacier")
    assert listing.status_code == 200
    assert b"glacier_sample.mgf" in listing.data
    assert b"GLACIER Atlas Files" in listing.data

    dl = client.get("/files/download/public/h_plus/glacier_sample.mgf?model=glacier")
    assert dl.status_code == 200
    assert dl.data == b"GLACIER_DATA"
