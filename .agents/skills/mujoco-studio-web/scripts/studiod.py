# Copyright 2026 DeepMind Technologies Limited
# Licensed under the Apache License, Version 2.0
"""MuJoCo Studio Web 守护进程 (专为 Codex 优化，支持浏览器直连与中文语言包).

启动 `mujoco.studio.launch_web`，为 Codex Agent 和开发者提供实时的 3D 物理仿真与可视化环境。
具备以下核心能力:
  - 自动脚手架 (Scaffolding): 自动创建 starter 模板文件 (sim_plugin.py / viewer_plugin.py / messages.py)；
  - 实时热重载 (Hot-Reload): 编辑保存 Python 插件或 XML 场景，内核毫秒级无缝重载；
  - 浏览器直连与控制端点: 可以在浏览器中直接打开 3D 交互界面，保留所有专业物理术语。
"""

from collections.abc import Sequence
import importlib.util
import logging
import os
import pathlib
import sys
import time
import traceback
import types
import webbrowser
from typing import Any

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
  sys.path.insert(0, _SCRIPTS_DIR)

_STUDIOD_PKG_DIR = os.path.join(_SCRIPTS_DIR, 'studiod')
if (
    'studiod' not in sys.modules
    and os.path.isdir(_STUDIOD_PKG_DIR)
    and not os.path.isfile(os.path.join(_STUDIOD_PKG_DIR, '__init__.py'))
):
  _studiod_pkg = types.ModuleType('studiod')
  _studiod_pkg.__path__ = [_STUDIOD_PKG_DIR]
  _studiod_pkg.__package__ = 'studiod'
  sys.modules['studiod'] = _studiod_pkg

from studiod import discovery
from studiod import options
from studiod import scaffold
from studiod import i18n

if __name__ == '__main__' and any(
    arg in ('-h', '--help') for arg in sys.argv[1:]
):
  options.parse_daemon_options()

try:
  from mujoco.studio import app as studio_app
  from mujoco.studio import launch_web
  from mujoco.studio import plugin
  from mujoco.studio import sim_history
  from mujoco.studio import step_control
  from mujoco.studio import viewer_handle
  from mujoco.studio import viewer_protocol
except ModuleNotFoundError as exc:
  if exc.name == 'mujoco' or (exc.name or '').startswith('mujoco.'):
    msg = (
        "[studiod] 缺少 `mujoco.studio` 模块。\n"
        "请在 Python 环境中安装 MuJoCo 4.0.1+:\n"
        "  pip install --upgrade 'mujoco>=4.0.1'\n"
        "或使用 uv:\n"
        "  uv pip install --upgrade 'mujoco>=4.0.1'"
    )
    raise SystemExit(msg) from exc
  raise

from studiod import control
from studiod import plugins as daemon_plugins
from studiod import state
from studiod import studio_zh

logger = logging.getLogger(__name__)


def _load_workspace_plugins(
    workspace_dir: pathlib.Path, daemon_state: state.DaemonState
) -> list[plugin.Plugin]:
  """加载工作空间中的 sim_plugin.py 和 viewer_plugin.py。"""
  loaded: list[plugin.Plugin] = []
  if str(workspace_dir) not in sys.path:
    sys.path.insert(0, str(workspace_dir))
  for comp in ('sim_plugin', 'viewer_plugin'):
    py_path = workspace_dir / f'{comp}.py'
    if not py_path.is_file():
      continue
    try:
      loaded.extend(plugin.load_plugins([py_path]))
      daemon_state.record_status(comp, ok=True, error=None)
    except Exception:
      tb = traceback.format_exc()
      logger.error('加载插件 %s 失败:\n%s', py_path, tb)
      daemon_state.record_status(comp, ok=False, error=tb)
  return loaded


def main(argv: Sequence[str] | None = None) -> None:
  """运行 studiod WebViewer 与 控制服务器。"""
  opts = options.parse_daemon_options(argv)
  workspace_dir = discovery.resolve_workspace_dir(opts.workspace_dir)
  if opts.scaffold:
    created = scaffold.scaffold_workspace(workspace_dir, opts.scene_file)
    if created:
      print(f'[studiod] 已在工作空间自动生成脚手架模板: {created}', flush=True)

  session_paths = discovery.default_session_paths(opts.session_file)
  discovery.shutdown_previous_daemon_if_running(session_paths)

  handle_ref: list[viewer_handle.ViewerHandle | None] = [None]
  sim_plugin_ref: list[daemon_plugins.DaemonSimPlugin | None] = [None]
  control_port_holder: list[int] = [0]

  daemon_state = state.DaemonState(
      workspace_dir=workspace_dir,
      runtime_dir=state.default_runtime_dir(workspace_dir, opts.runtime_dir),
      scene_file=opts.scene_file,
  )

  unsubscribe_hot_reload = state.subscribe_hot_reload_status(
      state.make_hot_reload_status_listener(daemon_state)
  )

  server, actual_control_port = control.start_control_server(
      daemon_state,
      handle_ref,
      sim_plugin_ref,
      control_port=opts.control_port,
  )
  control_port_holder[0] = actual_control_port

  daemon_sim_plugin = daemon_plugins.DaemonSimPlugin(daemon_state)
  sim_plugin_ref[0] = daemon_sim_plugin
  daemon_viewer_plugin = daemon_plugins.DaemonViewerPlugin(
      daemon_state, compact_ui=opts.compact_ui
  )
  user_plugins = _load_workspace_plugins(workspace_dir, daemon_state)
  hot_reload_spec = ','.join(
      ['model', *(type(p).__name__ for p in user_plugins)]
  )
  config = viewer_protocol.ViewerConfig(
      title='MuJoCo Studio Web',
      gfx='web',
      http_port=opts.http_port,
      open_browser=opts.open_browser,
      hot_reload=hot_reload_spec,
  )
  app_config = studio_app.Config(
      show_options=not opts.compact_ui,
      show_inspector=not opts.compact_ui,
  )
  session_published = False
  assets_path = os.path.join(_STUDIOD_PKG_DIR, 'assets')
  patch_installed = studio_zh.install_patch(
      assets_dir=assets_path if os.path.isdir(assets_path) else None
  )

  try:
    with launch_web.launch(
        config,
        plugins=[
            studio_app.App(app_config),
            daemon_viewer_plugin,
            daemon_sim_plugin,
            step_control.StepControl(),
            sim_history.SimHistory(),
            *user_plugins,
        ],
    ) as handle:
      handle_ref[0] = handle
      viewer_http_port = daemon_state.wait_for_viewer_http_port(
          timeout=10.0, is_alive_fn=handle.is_running
      )
      if not handle.is_running() or viewer_http_port <= 0:
        raise RuntimeError(
            f'WebViewer 启动失败或未能绑定端口 (is_running={handle.is_running()}, http_port={viewer_http_port})'
        )
      session_payload = {
          'pid': os.getpid(),
          'http_port': viewer_http_port,
          'control_port': actual_control_port,
          'workspace_dir': str(daemon_state.workspace_dir),
          'runtime_dir': str(daemon_state.runtime_dir),
          'status_file': str(daemon_state.status_file),
          'snapshot_file': str(daemon_state.snapshot_file),
          'scene_source': daemon_state.scene_source_name(),
          'started_at': time.time(),
          'auto_open_pane': False,
      }
      discovery.write_session_files(session_paths, session_payload)
      session_published = True

      web_url = f"http://127.0.0.1:{viewer_http_port}"
      ctrl_url = f"http://127.0.0.1:{actual_control_port}"

      # 输出清晰美观的中文就绪状态横幅
      print("=" * 68, flush=True)
      print("  [MuJoCo Studio Web] 实时 3D 物理仿真服务已就绪", flush=True)
      print(f"  * 3D WebViewer 界面: {web_url}", flush=True)
      print(f"  * 控制 API (Control):  {ctrl_url}", flush=True)
      print(f"  * 仿真工作空间 (Workspace): {daemon_state.workspace_dir}", flush=True)
      print("  * 实时热重载 (Hot-Reload): 已启用 (保存 Python/XML 实时生效)", flush=True)
      print("=" * 68, flush=True)

      # 如果指定了 --open_browser 或自动打开，调用系统浏览器
      if opts.open_browser:
        try:
          webbrowser.open(web_url)
          print(f"  [浏览器] 已自动打开: {web_url}", flush=True)
        except Exception:
          pass

      if opts.headless_test_steps > 0:
        for _ in range(opts.headless_test_steps):
          if not handle.is_running():
            break
          handle.sync()
      else:
        viewer_handle.run_sim_loop(handle)
  finally:
    if session_published:
      discovery.remove_session_files(session_paths, pid=os.getpid())
    unsubscribe_hot_reload()
    server.shutdown()
    server.server_close()
    if patch_installed:
      studio_zh.uninstall_patch()


if __name__ == '__main__':
  main()
