# Copyright 2026 DeepMind Technologies Limited
# Licensed under the Apache License, Version 2.0
"""MuJoCo Studio Web 原生菜单与窗口标签中英切换补丁 (v4.0.1 专用).

通过在 Python 运行时包装 imgui 的 BeginMenu, MenuItem, Begin, TreeNodeEx 等基础控件，
以极简、安全、透明且可逆的方式为 MuJoCo Studio 原生 Python UI 注入双语切换能力。
"""

import contextlib
import logging
import os
from typing import Any, Callable, Dict, Generator, Optional
import mujoco

logger = logging.getLogger(__name__)

SUPPORTED_MUJOCO_VERSION = "4.0.1"

# 中英双语映射字典 (原生标签 -> 中文显示名称)
# 渲染时若为中文模式，转换为: f"{zh}###{original_id}"
# 若为英文模式，转换为: f"{en}###{original_id}"
MENU_TRANSLATIONS: Dict[str, str] = {
    # 顶部主菜单
    "File": "文件 (File)",
    "Simulation": "仿真 (Simulation)",
    "View": "视图 (View)",
    "Help": "帮助 (Help)",
    # File 菜单项
    "Quit": "退出 (Quit)",
    # View 菜单项
    "Save Config": "保存配置 (Save Config)",
    "Reset Config": "重置配置 (Reset Config)",
    "Options": "选项面板 (Options)",
    "Inspector": "检查器 (Inspector)",
    "Toolbar": "工具栏 (Toolbar)",
    "View Gizmo": "视角小部件 (View Gizmo)",
    "Status Bar": "状态栏 (Status Bar)",
    "Info": "信息 (Info)",
    "Profiler": "性能分析器 (Profiler)",
    "Console": "控制台 (Console)",
    # 浮动与侧边栏主窗口标题 (Begin)
    "ToolBar": "工具栏 (ToolBar)",
    "StatusBar": "状态栏 (StatusBar)",
    # Options 面板折叠树 (TreeNodeEx)
    "Physics Settings": "物理设置 (Physics Settings)",
    "Rendering Settings": "渲染设置 (Rendering Settings)",
    "Visibility Groups": "可见性分组 (Visibility Groups)",
    "Visualization": "可视化 (Visualization)",
    # Inspector 面板折叠树 (TreeNodeEx)
    "Noise": "噪声配置 (Noise)",
    "Joints": "关节状态 (Joints)",
    "Controls": "执行器控制 (Controls)",
    "Sensors": "传感器 (Sensors)",
    "Watch": "监视 (Watch)",
    "State": "物理状态 (State)",
}

# 内部语言状态：'zh' 为中文，'en' 为英文
_CURRENT_LANGUAGE = "zh"
_IS_INSTALLED = False

# 保存原生 imgui 函数引用
_ORIGINAL_FUNCS: Dict[str, Callable[..., Any]] = {}
_IMGUI_MODULE: Any = None
_SAVED_ASSETS_DIR_ENV: Optional[str] = None
_ASSETS_ENV_CHANGED = False
_LANGUAGE_DRAW_FRAME = -1


def get_language() -> str:
  """获取当前语言状态 ('zh' 或 'en')."""
  return _CURRENT_LANGUAGE


def set_language(lang: str) -> None:
  """设置当前语言状态 ('zh' 或 'en')."""
  global _CURRENT_LANGUAGE
  if lang in ("zh", "en"):
    _CURRENT_LANGUAGE = lang


def toggle_language() -> str:
  """切换当前语言并返回新状态."""
  global _CURRENT_LANGUAGE
  _CURRENT_LANGUAGE = "en" if _CURRENT_LANGUAGE == "zh" else "zh"
  return _CURRENT_LANGUAGE


def _split_label_id(label: str) -> tuple[str, str]:
  """提取 ImGui 标签的纯文本和持久化 ID."""
  if "###" in label:
    text, stable_id = label.split("###", 1)
    return text, stable_id
  return label, label


def _translate_label(label: str) -> str:
  """将已知标签转换为带稳定 ID 的双语格式，未知标签原样返回."""
  if not isinstance(label, str):
    return label
  text, stable_id = _split_label_id(label)
  if text in MENU_TRANSLATIONS:
    zh = MENU_TRANSLATIONS[text]
    display = zh if _CURRENT_LANGUAGE == "zh" else text
    return f"{display}###{stable_id}"
  return label


def install_patch(assets_dir: Optional[str] = None) -> bool:
  """为当前进程安装 MuJoCo Studio 双语菜单补丁.

  Args:
      assets_dir: 可选的项目内置 assets 目录路径，若提供将定向 MUJOCO_STUDIO_ASSETS_DIR.

  Returns:
      bool: 是否安装成功.
  """
  global _IS_INSTALLED, _IMGUI_MODULE, _SAVED_ASSETS_DIR_ENV
  global _ASSETS_ENV_CHANGED, _LANGUAGE_DRAW_FRAME

  if os.environ.get("MUJOCO_STUDIO_ZH", "1") == "0":
    logger.info("[studio_zh] 检测到 MUJOCO_STUDIO_ZH=0，跳过补丁安装")
    return False

  current_version = getattr(mujoco, "__version__", "")
  if current_version != SUPPORTED_MUJOCO_VERSION:
    logger.warning(
        "[studio_zh] 当前 MuJoCo 版本为 %s，本补丁严格限定为 %s。"
        " 如需禁用补丁请设置环境变量 MUJOCO_STUDIO_ZH=0。",
        current_version,
        SUPPORTED_MUJOCO_VERSION,
    )
    return False

  if _IS_INSTALLED:
    return True

  try:
    from mujoco.studio.app import plugins as app_plugins
    imgui = app_plugins.imgui
  except Exception as e:
    logger.error("[studio_zh] 无法导入 mujoco.studio.app.plugins.imgui: %s", e)
    return False

  _IMGUI_MODULE = imgui
  _LANGUAGE_DRAW_FRAME = -1

  # 保存原始函数
  _ORIGINAL_FUNCS["BeginMenu"] = imgui.BeginMenu
  _ORIGINAL_FUNCS["MenuItem"] = imgui.MenuItem
  _ORIGINAL_FUNCS["Begin"] = imgui.Begin
  _ORIGINAL_FUNCS["TreeNodeEx"] = imgui.TreeNodeEx
  _ORIGINAL_FUNCS["EndMainMenuBar"] = imgui.EndMainMenuBar

  # 包装 BeginMenu
  def patched_BeginMenu(label: str, *args: Any, **kwargs: Any) -> Any:
    return _ORIGINAL_FUNCS["BeginMenu"](_translate_label(label), *args, **kwargs)

  # 包装 MenuItem
  def patched_MenuItem(label: str, *args: Any, **kwargs: Any) -> Any:
    return _ORIGINAL_FUNCS["MenuItem"](_translate_label(label), *args, **kwargs)

  # 包装 Begin (窗口标题)
  def patched_Begin(name: str, *args: Any, **kwargs: Any) -> Any:
    return _ORIGINAL_FUNCS["Begin"](_translate_label(name), *args, **kwargs)

  # 包装 TreeNodeEx (折叠树标题)
  def patched_TreeNodeEx(label: str, *args: Any, **kwargs: Any) -> Any:
    return _ORIGINAL_FUNCS["TreeNodeEx"](_translate_label(label), *args, **kwargs)

  # 包装 EndMainMenuBar，在主菜单末尾追加一个无侵入的语言切换菜单项
  def patched_EndMainMenuBar(*args: Any, **kwargs: Any) -> Any:
    global _LANGUAGE_DRAW_FRAME
    frame = imgui.GetFrameCount()
    # App and DaemonViewerPlugin both append to this bar each frame.
    if frame != _LANGUAGE_DRAW_FRAME:
      _LANGUAGE_DRAW_FRAME = frame
      lang_display = "语言: 中文 (ZH)" if _CURRENT_LANGUAGE == "zh" else "Lang: EN"
      # 使用稳定 ID ###StudioGlobalLangSwitch
      if _ORIGINAL_FUNCS["MenuItem"](f"{lang_display}###StudioGlobalLangSwitch"):
        toggle_language()
    return _ORIGINAL_FUNCS["EndMainMenuBar"](*args, **kwargs)

  # 替换 imgui 模块上的函数
  imgui.BeginMenu = patched_BeginMenu
  imgui.MenuItem = patched_MenuItem
  imgui.Begin = patched_Begin
  imgui.TreeNodeEx = patched_TreeNodeEx
  imgui.EndMainMenuBar = patched_EndMainMenuBar

  # 配置资产目录环境变量 (仅为当前进程设置)
  if assets_dir and os.path.isdir(assets_dir):
    _SAVED_ASSETS_DIR_ENV = os.environ.get("MUJOCO_STUDIO_ASSETS_DIR")
    os.environ["MUJOCO_STUDIO_ASSETS_DIR"] = os.path.abspath(assets_dir)
    _ASSETS_ENV_CHANGED = True

  _IS_INSTALLED = True
  logger.info("[studio_zh] MuJoCo Studio 原生双语菜单补丁已成功安装")
  return True


def uninstall_patch() -> None:
  """卸载补丁，完全恢复原始 imgui 函数及环境变量."""
  global _IS_INSTALLED, _IMGUI_MODULE, _SAVED_ASSETS_DIR_ENV
  global _ASSETS_ENV_CHANGED, _LANGUAGE_DRAW_FRAME

  if not _IS_INSTALLED or _IMGUI_MODULE is None:
    return

  for name, orig_func in _ORIGINAL_FUNCS.items():
    setattr(_IMGUI_MODULE, name, orig_func)

  _ORIGINAL_FUNCS.clear()

  if _ASSETS_ENV_CHANGED:
    if _SAVED_ASSETS_DIR_ENV is not None:
      os.environ["MUJOCO_STUDIO_ASSETS_DIR"] = _SAVED_ASSETS_DIR_ENV
    else:
      os.environ.pop("MUJOCO_STUDIO_ASSETS_DIR", None)
  _SAVED_ASSETS_DIR_ENV = None
  _ASSETS_ENV_CHANGED = False
  _LANGUAGE_DRAW_FRAME = -1

  _IS_INSTALLED = False
  logger.info("[studio_zh] MuJoCo Studio 补丁已安全卸载，环境已复原")


@contextlib.contextmanager
def studio_zh_context(assets_dir: Optional[str] = None) -> Generator[None, None, None]:
  """便捷上下文管理器：进入时安装补丁，退出时安全复原."""
  installed = install_patch(assets_dir)
  try:
    yield
  finally:
    if installed:
      uninstall_patch()
