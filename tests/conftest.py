import pytest
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"

@pytest.fixture
def fixtures_dir():
    return FIXTURES

@pytest.fixture
def sample_spec_path(tmp_path, fixtures_dir):
    """Copy sample spec to a tmp update dir so local asset refs resolve."""
    spec = (fixtures_dir / "sample-spec.md").read_text()
    (tmp_path / "spec.md").write_text(spec)
    return tmp_path / "spec.md"

@pytest.fixture
def template_dir(tmp_path, fixtures_dir):
    """Copy fixture templates to a tmp templates dir."""
    import shutil
    tdir = tmp_path / "templates"
    tdir.mkdir()
    shutil.copy(fixtures_dir / "hero-landing.yaml", tdir / "hero-landing.yaml")
    return tdir

@pytest.fixture
def wp_config():
    return {
        "base_url": "https://example.com",
        "user": "pipeline-user",
        "app_password": "xxxx xxxx xxxx xxxx",
    }
