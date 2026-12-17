# MuJoCo Studio WebViewer 汉化补丁

更新：2026-11-19（Asia/Hong_Kong）；正式版本：1.0.5；实测：Windows Python 3.13 / MuJoCo 4.0.1。

## 交付与范围

本页的 1.0.5 补丁和一键开关适用于浏览器中的 Studio WebViewer。Windows 独立 MuJoCo Studio 入口为桌面 srtp 文件夹的「25 启动 MuJoCo Studio」，其汉化进度见 [当前状态](../02_STATUS.md)。

反重力完成菜单翻译模块和启动接入，Codex完成审查、字体整理、缺陷修正及独立关键检验。源码位于 [codex-robotics-skills/](../codex-robotics-skills/)，另有从相同源码导出的 [ZIP](../codex-robotics-skills.zip)；项目安装入口为 `.agents/skills/mujoco-studio-web/`，与维护源 `codex-robotics-skills/skills/mujoco-studio-web/` 一致。

已覆盖Python层File/Simulation/View/Help、Quit、保存/重置配置和窗口开关，以及Options/Inspector、物理/渲染/可见性/可视化、噪声/关节/控制/传感器/监视/状态等窗口和侧栏标题。主菜单末尾语言项在中文与英文之间切换，未知标签原样保留；示例面板的English only/Show Chinese仍独立控制示例文字。

API、MJCF、qpos/qvel等标识符保持原文。C++面板内部仿真按钮、字段及主题子菜单仍为英文，本次不声称全界面汉化。仅4.0.1启用补丁，其他版本提示并跳过原生包装；没有修改全局MuJoCo包。

## 一键开启/关闭

在项目安装目录 `.agents/skills/mujoco-studio-web/scripts/` 中，双击 **开启汉化.cmd** 或 **关闭汉化.cmd**。它们分别以原生汉化开启或关闭的模式启动；运行中的语言按钮、示例面板的独立语言按钮仍保留。

无参数时默认工作区为 `%USERPROFILE%\mujoco_studio_default`；不会在技能脚本目录生成场景。原生关闭模式下示例面板可能仍显示其独立中文，这是已约定的范围。

需要自定工作区或端口时：

```powershell
& ".agents/skills/mujoco-studio-web/scripts/开启汉化.cmd" -WorkspaceDir "D:\仿真工程" -Port 8098 -NoBrowser
```

PowerShell入口新增 `-Localization On`、`Off`、`Default`。Default保持原调用者设置，两个CMD明确选择On/Off；退出或失败后恢复原先值或缺省状态，不写持久环境。失败窗口会保留错误码供查看。

## 原有启动与关闭方式

在项目根目录运行项目安装入口，使用独立工作区：

```powershell
python .agents/skills/mujoco-studio-web/scripts/studiod.py --workspace_dir=work/studio-demo --no-compact_ui --open_browser
```

完全关闭原生补丁后启动：

```powershell
$env:MUJOCO_STUDIO_ZH="0"
python .agents/skills/mujoco-studio-web/scripts/studiod.py --workspace_dir=work/studio-demo --no-compact_ui --open_browser
Remove-Item Env:MUJOCO_STUDIO_ZH
```

关闭原生补丁会跳过函数包装及字体资产变量注入，不删除场景。原生菜单恢复英文并移除原生语言项；示例面板仍有原先独立的中文字形，这是预期范围。正常退出会恢复函数引用及资产环境变量。

## 已通过的关键检验

- 实际GUI点击完成中文→英文→中文，只有一个原生语言开关；暂停状态、仿真时间、qpos和布局保留。实时英文快照确认仿真时间131.218、全部qpos未变。
- 中文View菜单实际关闭Inspector，Shift+Tab恢复；Pause和Run实际停止/恢复推进，恢复后的实时仿真时间大于暂停值；Align恢复视角。
- 设置MUJOCO_STUDIO_ZH=0重启后，原生菜单/侧栏恢复英文，原生语言项消失，3D和图标正常。
- 既有检查继续有效：实际ImGui中英标签ID等于原ID，示例Seed保留，Hot-Reload执行新处理器；六组版本/禁用/重复安装/函数及环境恢复/每帧去重边界检查通过。
- 开放许可字体保留原Atkinson全部362字符，加入本轮270中文字形；缺字检查为0，不含系统微软雅黑。许可与第三方声明随assets分发。
- 正式安装与源文件、正式ZIP逐项一致；从安装目录完成一次有界启动/退出检查。测试服务全部结束，无保活。

最终截图为 `evidence/studio-zh-community-20261118/gui-chinese-final.jpg`、`gui-english-final.jpg`、`gui-original-final.jpg`。原始预检截图保留并明确是重复开关修正前的历史画面。最终验收清单见同目录 `final-acceptance.json`。

## 已修正的问题与限制

原型曾重复显示语言项，现按帧去重；修正了未改变资产变量时卸载误删原值的边界，并把安装置于启动try/finally保护区，保留原有缺依赖提示。初版系统字体子集缺269个原字符，已换开放字形并保留原字库；字体合并去除仅竖排使用的表后通过。

反重力准备探针耗时偏长后，主会话收拢为直接实现。自检首次出现studiod命名空间导入冲突，修正测试导入后通过。续接终端曾标记ERROR并指向Medium503，本轮日志没有对应新容量错误，疑似历史会话状态沿用，未将其改写为SUCCESS；文件交付按独立检查验收。

前次电脑操作连接中断，留下preview；本次连接恢复后仅补缺失GUI复验，没有重跑环境部署或研究。恢复推进的首个API检查误用了缓存context，切换为 `context?fresh=1` 后重新取证，原始失败及修正留在历史；不将缓存读数当作实时证据。

预览包与早期失败证据当天保留。源代码尚未提交/上传，本轮完成本地正式包与项目安装，不代表发布到外部服务。没有验证其他MuJoCo版本、其他操作系统、完整C++汉化或LeKiwi WebViewer接入。

## 1.0.5入口增量验证

反重力实现三个启动文件，Codex检查后修正了默认用户目录空格引号和缺省环境恢复。8项原生PowerShell/CMD执行检查通过：On、Off、Default未设置/继承、失败恢复、带中文及空格参数、含空格用户目录默认启动、CMD错误码传递。使用记录用Python子程序接收真实启动器参数和环境，没有为这些入口检查启动浏览器或重跑MuJoCo功能；底层汉化模块未改，复用1.0.4的GUI证据。

首次测试记录保留在 `one-click-first-check.json`，修正后结果为 `one-click-check.json`，与 `one-click-acceptance.json` 同处既有证据目录。受限执行环境创建临时目录后访问失败，改在正常Windows环境运行同一套检查；没有修改系统权限。
