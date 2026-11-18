# Copyright 2026 DeepMind Technologies Limited
# Licensed under the Apache License, Version 2.0
"""中文语言包与术语本地化支持模块 (Chinese Localization & Terminology Support)."""

from typing import Any, Dict

# 专业术语保留与中文释义对照表 (Terminology Glossary)
GLOSSARY = {
    "MuJoCo": "MuJoCo 物理引擎",
    "Simulation": "物理仿真 (Simulation)",
    "Workspace": "工作空间 (Workspace)",
    "Hot-Reload": "实时热重载 (Hot-Reload)",
    "Actuator": "执行器 (Actuator)",
    "qpos": "广义位移 (qpos)",
    "qvel": "广义速度 (qvel)",
    "qacc": "广义加速度 (qacc)",
    "MjModel": "静态模型对象 (MjModel)",
    "MjData": "动态状态数据 (MjData)",
    "MjSpec": "模型规范对象 (MjSpec)",
    "Bake": "固化为场景 (Bake)",
    "Step Control": "单步/连续步进控制 (Step Control)",
    "SimHistory": "仿真帧历史 (SimHistory)",
}

# 界面及控制台提示词典 (UI & Console Dictionary)
TRANSLATIONS_ZH = {
    # 控制台与启动提示
    "banner_title": "MuJoCo Studio Web 仿真服务已就绪",
    "webviewer_url": "3D WebViewer 界面",
    "control_api": "控制端点 (Control API)",
    "workspace_path": "当前工作空间 (Workspace)",
    "browser_opened": "已在系统默认浏览器中打开仿真视图",
    "manual_open_hint": "如未自动打开，请复制上方 WebViewer 地址到 Chrome/Edge 访问",
    "hot_reload_enabled": "实时热重载 (Hot-Reload): 已启用 (保存 Python/XML 即可实时生效)",
    "step_control_enabled": "步进控制 (Step Control): 已就绪",
    "ready_hint": "提示: 在工作空间编辑并保存 sim_plugin.py / viewer_plugin.py 即可自动重载仿真模型！",
    
    # 插件 UI 面板 (Dear ImGui)
    "ui_playground_title": "仿真试验控制台 (Simulation Playground)###SimulationPlaygroundWindow",
    "ui_workspace_label": "工作空间 (Workspace): {path}",
    "ui_workspace_tooltip": "编辑并保存以下任意文件即可热重载 (Hot-Reload) 运行中的仿真:\n{files}",
    "ui_seed": "随机种子 (Seed)",
    "ui_drop_height": "投放高度 Drop Height (m)",
    "ui_toy_scale": "物体尺寸 Scale",
    "ui_drop_again": "重新投放 (Drop Again)",
    "ui_status_moving": "运动中 (Moving)... t = {sim_time:.2f} s",
    "ui_status_settled": "已稳定 (Settled) 于 {settled_at:.2f} s",
    "ui_bake_button": "固化为 scene.xml (Bake)",
    "ui_bake_tooltip": "将当前 Python 生成的场景写入工作空间下的 scene.xml，并在后续以此文件运行。\n固化后上方的动态参数控制将停止生效。",
    
    # 错误与状态提示
    "err_missing_mujoco": "未检测到 MuJoCo 4.0.1+ 或 mujoco.studio 模块，请在 Python 环境中执行: pip install --upgrade 'mujoco>=4.0.1'",
    "err_bind_failed": "WebViewer 启动失败或未能绑定 HTTP 端口 (is_running={is_running}, http_port={http_port})",
}

def t(key: str, **kwargs: Any) -> str:
    """获取本地化翻译文本，支持变量格式化。"""
    text = TRANSLATIONS_ZH.get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
