"""Packaging: entry points, path overrides and the deployment config template."""

import importlib
import os
import tomllib

import yaml

import main
from data_pipeline.utils import cache_path, PROJECT_ROOT


def _pyproject():
    with open(os.path.join(PROJECT_ROOT, 'pyproject.toml'), 'rb') as f:
        return tomllib.load(f)


def test_console_scripts_resolve_to_callables():
    scripts = _pyproject()['project']['scripts']
    assert set(scripts) == {'biotech-eval', 'biotech-eval-api', 'biotech-eval-backtest', 'biotech-dossier'}
    for target in scripts.values():
        module, func = target.split(':')
        assert callable(getattr(importlib.import_module(module), func))


def test_every_packaged_directory_is_a_package():
    for pattern in _pyproject()['tool']['setuptools']['packages']['find']['include']:
        pkg = pattern.rstrip('*')
        assert os.path.exists(os.path.join(PROJECT_ROOT, pkg, '__init__.py')), pkg


def test_yfinance_is_optional():
    deps = ' '.join(_pyproject()['project']['dependencies'])
    assert 'yfinance' not in deps        # personal-use source: opt-in extra only


def test_cache_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv('BIOTECH_CACHE_DIR', str(tmp_path))
    assert cache_path('fda') == os.path.join(str(tmp_path), 'fda')
    from data_pipeline.fetch_fda_data import FDADataFetcher
    assert FDADataFetcher('').cache_dir == os.path.join(str(tmp_path), 'fda')
    monkeypatch.delenv('BIOTECH_CACHE_DIR')
    assert cache_path('fda') == os.path.join(PROJECT_ROOT, 'cache', 'fda')


def test_config_path_db_and_output_overrides(monkeypatch, tmp_path):
    cfg = tmp_path / 'custom.yaml'
    cfg.write_text(yaml.safe_dump({'database': {'type': 'sqlite', 'path': 'x.db'},
                                   'output': {'reports_dir': 'output/reports'}}))
    monkeypatch.setenv('BIOTECH_CONFIG', str(cfg))
    monkeypatch.setenv('BIOTECH_DB_PATH', str(tmp_path / 'data.db'))
    monkeypatch.setenv('BIOTECH_OUTPUT_DIR', str(tmp_path / 'out'))
    config = main.load_config()
    assert config['database']['path'] == str(tmp_path / 'data.db')
    assert config['output']['reports_dir'] == os.path.join(str(tmp_path / 'out'), 'reports')
    assert config['output']['charts_dir'] == os.path.join(str(tmp_path / 'out'), 'charts')

    monkeypatch.delenv('BIOTECH_OUTPUT_DIR')
    monkeypatch.delenv('BIOTECH_DB_PATH')
    config = main.load_config()
    assert os.path.isabs(config['output']['reports_dir']) and os.path.isabs(config['database']['path'])


def test_missing_config_is_a_clear_error(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'PROJECT_ROOT', str(tmp_path))
    monkeypatch.delenv('BIOTECH_CONFIG', raising=False)
    monkeypatch.chdir(tmp_path)
    try:
        main.load_config()
    except FileNotFoundError as e:
        assert 'config.example.yaml' in str(e)
    else:
        raise AssertionError('expected FileNotFoundError')


def test_deployment_template_is_commercial_safe():
    with open(os.path.join(PROJECT_ROOT, 'config.example.yaml'), encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    assert cfg['market_data']['require_licensed'] is True
    assert not any(v for v in (cfg.get('api_keys') or {}).values())     # no secrets in the template
    assert cfg['api']['keys'] == []
    dockerfile = open(os.path.join(PROJECT_ROOT, 'Dockerfile'), encoding='utf-8').read()
    assert 'COPY config.example.yaml ./config.yaml' in dockerfile and 'USER app' in dockerfile
    assert 'yfinance' not in dockerfile.split('RUN pip install')[1].split('\n')[0]
