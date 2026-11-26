# MuJoCo Studio 汉化补丁：社区资料与路线核对

核对日期：2026-11-18；目标基线：本机 Python MuJoCo 4.0.1 / Studio Web。

## 结论

本次公开仓库与议题检索未找到可直接安装、已验证适配 MuJoCo Studio 4.0.1 的完整中文补丁。这是本轮检索结果，不代表所有社区均无此成果。最有用的资料是 Dear ImGui 的字体与稳定 ID 说明、尚未合并的简体中文切换提案，以及 MuJoCo 同版字体和界面源码。

建议先解决字体接入，再决定汉化覆盖。Python 主菜单可独立改造；完整汉化底层物理、渲染等面板需要处理 C++ 实现。不要仅修改 Python 的 `imgui` 函数就宣称底层面板已翻译。

## 可复用资料

| 资料 | 本轮核对结果 | 对本项目的价值与限制 |
| --- | --- | --- |
| [mujoco-cn](https://github.com/ywsldxk/mujoco-cn) | Apache-2.0；依赖固定 MuJoCo 3.17.0；`app.py` 使用 Pygame 绘制菜单、加载 Windows 微软雅黑 | 可参考中文菜单、关节术语、左右面板布局；属于独立模拟器，不是 Studio 补丁。未安装或运行，不将 README 截图视为本机验证 |
| [Dear ImGui 中文切换提案 #9438](https://github.com/ocornut/imgui/pull/9438) | API 查询为 open、merged=false；提案针对 `imgui_demo.cpp` 与 Apple Metal 示例，含翻译表、英文回退和运行时语言切换 | 可参考字典结构、保留 API 名称和切换时字体处理；不是已发布能力，也不是 MuJoCo 补丁。提案正文与文件清单同时出现 `i18n/`、`misc/i18n/`，实际复用前应固定提交并审查 |
| [Dear ImGui 字体说明](https://github.com/ocornut/imgui/blob/master/docs/FONTS.md) | 官方说明区分 1.92 前后的字形加载，要求 UTF-8 和包含所需字形的字体；大字形集还涉及字体图集大小 | 字体排障与字体子集策略的主要依据。必须先核对 Studio 实际后端与绑定，不能照搬最新版 C++ 示例作为 Python 可用接口 |
| [Dear ImGui FAQ](https://github.com/ocornut/imgui/blob/master/docs/FAQ.md) | 涵盖 ID、`##` / `###`、非拉丁字符和 IME | 翻译显示文字时保持稳定控件 ID；中文显示与中文输入应分别验收，显示正常不代表浏览器 IME 可用 |
| [官方 robotics-antigravity-plugin](https://github.com/google-deepmind/robotics-antigravity-plugin) | 官方机器人工作流与 Studio 相关技能的来源 | 用于保持现有插件、事件和热重载契约；本轮未发现其中提供完整 Studio 中文语言包，不为汉化目标引入无关机器人依赖 |
| [Windows UTF-8 路径修复 #3155](https://github.com/google-deepmind/mujoco/pull/3155) | API 查询 merged=true，合并时间 2026-11-03 | 中文文件路径是独立问题；修复合并不等于本机 4.0.1 已包含，后续只在补丁涉及路径时做针对性验证 |

## 与 4.0.1 对照后的关键限制

1. 主菜单与顶层面板框架位于 [`python/mujoco/studio/app/plugins.py`](https://github.com/google-deepmind/mujoco/blob/4.0.1/python/mujoco/studio/app/plugins.py)。其中调用 `ux.physics_gui`、`ux.rendering_gui`、`ux.controls_gui` 等底层函数。Python 层替换不能自动翻译这些函数内的文字。
2. 底层 GUI 位于 [`studio/ux/gui.cc`](https://github.com/google-deepmind/mujoco/blob/4.0.1/studio/ux/gui.cc)，例如仿真标题、运行/暂停、状态等。全界面补丁需要固定版本、按源码职责处理，并核对其他 UX 源文件。
3. 字体加载位于 [`studio/ux/fonts.cc`](https://github.com/google-deepmind/mujoco/blob/4.0.1/studio/ux/fonts.cc) 和 [`fonts.h`](https://github.com/google-deepmind/mujoco/blob/4.0.1/studio/ux/fonts.h)：默认主字体、图标字体和等宽字体分别加载。中文字体接入必须保留图标合并，避免按钮图标丢失。
4. [`dear_imgui.cc`](https://github.com/google-deepmind/mujoco/blob/4.0.1/python/mujoco/studio/dear_imgui/dear_imgui.cc) 的 `FontAtlas` 只暴露长度和索引等访问，没有 `AddFontFromFileTTF` 等字体添加方法。不能假设 Python 可直接执行 ImGui C++ 字体教程。
5. 现有技能示例使用字形绘制实现固定中文标签，这一方案不自动覆盖原生菜单、窗口标题与 C++ 控件；本轮实际打开的原始界面仍显示英文主菜单和底层面板。

## 建议交给反重力的下一阶段

优先做一次范围明确的可行性原型：在项目隔离副本中接入中文字体，验证 WebViewer 真正显示中文、原图标仍正常、热重载不崩溃。成功后再加入 Python 主菜单的字典与稳定 ID，实测语言双向切换及菜单行为。底层 C++ 面板若需编译，则单独说明构建成本和交付方式，不把它藏在一次轻量补丁中。

| 可行路线 | 覆盖 | 代价与决策 |
| --- | --- | --- |
| Python 应用层补丁 + 字体接入原型 | 主菜单、顶层窗口与自定义面板 | 优先验证；仍须解决字体接入，底层面板保留英文并明确列出 |
| 同版本 C++ 源码语言表 + 字体补丁 | 可进一步覆盖原生底层面板 | 覆盖较完整，但需要构建、分发和版本维护；原型后再定 |
| Pygame 等重写中文前端 | 自定义中文界面 | 会偏离 Studio 插件、布局和事件体系；本次不推荐 |
| 直接替换已编译文件内的字符串 | 不可靠 | UTF-8 字节长度、字体和控件 ID 均有风险，本次不采用 |

后续关键验收只保留：实际中文显示、图标、菜单/暂停/重置等代表操作、语言切换后状态保留、热重载及撤销。完整覆盖时再检验对应底层面板；不重复 LeKiwi、GPU、训练或文档翻译验收。

## 本轮执行与证据

- 反重力 CLI 可用模型查询成功，已派发 `gemini-3.8-flash-high` 实现任务；其 `run_command` 被无交互权限规则拒绝，最终没有代码交付。会话 ID：`53ad17e8-ecbb-4f61-8003-1df25c5b5e97`。未绕过拒绝、未修改权限。
- 用户随后要求先收集社区资料，已停止实现路线；没有补丁安装、全局依赖修改、Git 提交或上传。
- 本机 Python MuJoCo 4.0.1 的原始 Studio Web 服务启动成功，已用于界面对照并通过 Control API `/shutdown` 关闭。浏览器旧代理预检脚本报缺补丁，但实际 CUA 连接成功；社区搜索导航超时后改用公开 GitHub API 与同版原始源码。
- 来源证据、查询词、PR 状态和源码片段见 [`../evidence/studio-zh-community-20261118/sources.json`](../evidence/studio-zh-community-20261118/sources.json)。这些是资料与源码核对，不是补丁运行验收。
