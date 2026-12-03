from runpy import run_path

import airflow_pydantic
import pytest

from airflow_config import Configuration


def test_yaml_loop_with_inherited_retry_policy(tmp_path):
    sdk = pytest.importorskip("airflow.sdk")
    if not hasattr(sdk, "LoopDecision") or not hasattr(airflow_pydantic, "TaskGroup"):
        pytest.skip("Airflow 3.4 and airflow-pydantic task group support required")

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "loop.yaml").write_text(
        """# @package _global_
_target_: airflow_config.Configuration
default_dag_args:
  start_date: [2026-01-01, UTC]
default_task_args:
  retries: 3
  retry_policy:
    kind: exception
    rules:
      - exception: builtins.PermissionError
        action: fail
default_operator_args:
  - operator: airflow.providers.standard.operators.empty.EmptyOperator
    pool_slots: 2
dags:
  loop_dag:
    schedule: null
    tasks:
      pages:
        _target_: airflow_pydantic.TaskGroup
        loop:
          max_iterations: 2
        tasks:
          fetch:
            _target_: airflow_pydantic.EmptyTask
      done:
        _target_: airflow_pydantic.EmptyTask
        dependencies: [pages]
"""
    )
    cfg = Configuration.load("config", "loop", basepath=str(tmp_path))
    loader = tmp_path / "in_memory.py"
    loader.write_text("cfg.generate_in_mem()\n")
    in_memory = run_path(str(loader), init_globals={"cfg": cfg})
    cfg.generate(tmp_path, airflow_major_version=3)
    rendered = run_path(str(tmp_path / "loop_dag.py"))

    for dag in (in_memory["loop_dag"], rendered["dag"]):
        assert dag.get_task("done").upstream_task_ids == {"pages.__loop_gate"}
        task = dag.get_task("pages.fetch")
        assert task.pool_slots == 2
        assert task.retry_policy.evaluate(PermissionError(), 1, 3).action == sdk.RetryAction.FAIL
