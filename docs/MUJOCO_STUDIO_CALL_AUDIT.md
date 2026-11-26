# 反重力调用核对

日期：2026-11-18（Asia/Hong_Kong）。用户提供截图显示 Gemini 周额度、5 小时额度均剩余 98%，要求结合记录核查调用。

## 当前修复结果

后续核对官方发布清单，确认本任务一直使用的 1.4.10 已过时；“Already on the latest version”缓存实际停在 10 月 29 日。已在项目隔离目录安装官方 **1.5.11**，通过官方 SHA-512 校验，并将本项目任务调用入口切换为 `scripts/run-antigravity-task.py`。

新版 High 真实返回 `SRTP_CALL_OK`，耗时 118.57 秒，无工具事件、无内部超时。另一次有意设置 1 秒限时的检查返回 **CLI 退出码 3、ERROR、finished_reason=print_timeout、AGY_ERROR**，入口正确报告未完成。证据见 `evidence/studio-zh-community-20261118/runtime-repair.json`。调用通路已恢复；汉化补丁仍未实施。

全局 config、CLI settings 与 agentapi 入口哈希保持一致；共享 `Agent协作` 旧程序未覆盖，用户其他入口不会被本次任务切换。此次成功不构成所有历史等待均由同一原因造成的证明。

## 修复前审计结论（保留历史）

没有找到模型名称、CLI 入口、登录或任务临时权限配置错误的证据；也没有额度耗尽的证据。但当前调用尚未通过实际回复检查，不能报告“调用完全正常”。历史调用中有 503 服务容量错误和一次 EOF 连接中断；本轮两次新建极短请求均在 CLI 内部超时，返回空回复。

最明确的客户端问题是：agy 1.4.10 在 print 超时且 turn 仍运行时，会返回进程退出码 0、`status=SUCCESS`、空回复和零 token usage。必须同时检查 stderr 的 `print timeout`、实际回复和任务完成条件，不能单凭退出码或 SUCCESS 判定成功。零 token usage 是该次返回的数据，不足以证明服务没有接收或处理请求。

## 参数与记录核对

| 项目 | 证据 | 判断 |
| --- | --- | --- |
| 程序入口 | 本机 `.gemini/antigravity-cli/bin/agentapi.bat` 指向本轮使用的 `Agent协作/work/antigravity-validation/bin/agy.exe`；运行日志版本为 1.4.10 | 未发现调用了另一份无关 CLI；不据此宣称它是最新版本 |
| 模型名称 | High 日志解析 `gemini-3.8-flash-high` 并传播标签 `Gemini 3.8 Flash (High)`；Medium 同样正确解析和传播 | 未见未知模型或参数错误 |
| 登录 | 先前启动早期有未登录提示，随后 keyring 成功加载未过期凭据，并成功获取模型列表、执行模型工具步骤 | 不能把启动早期提示视作最终登录失败；本轮新调用同样成功加载凭据 |
| 代理 | 直接调用复用既有记录中的 HTTP 127.0.0.1:65532，NO_PROXY 为 localhost/127.0.0.1/::1；历史模型请求确有成功执行步骤 | 配置与已验证路线一致；EOF 表明仍有连接不稳定记录，未独立排除代理或上游传输因素 |
| 临时权限 | CLI 日志明确加载两个具体 command 许可；目录和 Python 检查命令实跑退出 0 | 先前的无交互权限拒绝已解决；全局配置哈希未变 |
| 会话续接 | High、Medium 的 init 都为 `240db338-82b4-4234-8da9-332e960ff705`；Medium 使用继续增长的步骤编号 | 原生会话续接有效，不是新建会话后丢失上下文 |
| 实际执行 | High 有 5 个 read_file、3 个 run_command、3 个 write_file DONE；Medium 有 2 个 write_file、1 个 run_command DONE | 调用并非从未成功。write_file 是临时检查脚本，不能计为补丁交付 |

## 对前次报告的修正

- High 日志确有两次 503，之后还有一次 EOF。它们支持部分生成请求失败，不能证明账号额度耗尽。
- Medium 的 step 34 是 error_message，但其后仍有 step 35 agent_response 和 step 36 write_file DONE。此前将它概括为持续不可用、尚未返回实现步骤过于笼统；实际是间歇失败后仍继续执行，随后被主会话终止。
- 主会话先前通过 PowerShell 重定向文件监控，有输出滞后；不应把文件一时没有新增内容当作模型没有进展。现有诊断改为子进程直接写日志，保留原始事件和 stderr。
- 先前补丁未产出、全局文件未变、进程已停止等结论仍成立。

## 本轮最小实测

两次都新建会话、指定 High，只要求回复 `SRTP_CALL_OK`，没有工具执行事件，没有启动补丁任务。

| 测试 | 结果 | 完成判断 |
| --- | --- | --- |
| 90 秒 print 限时 | 总耗时 99.51 秒；CLI stderr 明确 print timeout；退出 0 / SUCCESS / 空回复 | 未通过。此测试加了 `--disable-slash-commands`，CLI 警告 `--mode plan` 因此不生效；该组合仅出现在本次首轮诊断，原补丁调用没有使用 |
| 去掉上述参数、3 分钟 print 限时 | 总耗时 195.98 秒；同样 print timeout、退出 0 / SUCCESS / 空回复 | 未通过。消除参数组合警告后仍无回复，不能据首测警告认定它是历史 503 的原因 |

本轮未得到新 503 的充分证据，不将两次超时直接改称服务容量错误。当前表现为生成请求无法在限定时间内完成；具体是上游、传输还是客户端流处理因素，尚未独立隔离。按照同类重试上限，没有发起第三次模型请求。

原始结果：

- `work/studio-zh-supervision/call-audit/fresh-high.jsonl`、`fresh-high.stderr.log`、`fresh-high-summary.json`
- `work/studio-zh-supervision/call-audit/fresh-high-clean.jsonl`、`fresh-high-clean.stderr.log`、`fresh-high-clean-summary.json`
- 历史 503 / EOF：`.gemini/antigravity-cli/log/cli-20261118_225041.log` 第 231–233 行；Medium 503：`cli-20261118_230620.log` 第 202 行。日志位于本机用户目录，本文不复制凭据。

## 后续执行约束

恢复补丁前需取得一次实际回复成功的调用结果。只使用已授权的任务内临时许可；不重新要求既有授权，不无条件重跑目录检查。监督时按实际事件、回复与 stderr 判断，出现 print timeout 必须标记未完成，即使进程返回 0 / SUCCESS。

本轮两次诊断进程均自然退出，没有后台测试服务或保活。本轮只完成调用核对与判定修正，尚未制作汉化补丁。

## 社区与官方依据

- [官方 CHANGELOG](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)：1.4.11 增加 `finished_reason`；1.5.0 修复 print timeout 仍成功退出；1.5.8 修复失效共享 HTTP/2 连接、部分代理/自定义 CA 下慢响应 60 秒超时；1.5.10 支持服务要求的最长四分钟重试等待，并将真实额度/余额错误区分为立即停止。
- [#1012](https://github.com/google-antigravity/antigravity-cli/issues/1012)：与旧版本退出0/SUCCESS、实际print timeout直接对应。
- [#1635](https://github.com/google-antigravity/antigravity-cli/issues/1635)：相同模型等待与短print限时问题；维护者说明新版等待策略。该议题不能单独证明本机根因。
- [#1255](https://github.com/google-antigravity/antigravity-cli/issues/1255)：EOF与代理/连接经验，包含第三方分析。没有采用二进制补丁、禁用TLS或未经验证的HTTP/2开关。
- 官方下载来源按 [Windows 安装脚本](https://antigravity.google/cli/install.ps1) 中的平台发布清单获取，使用 `sha512` 校验；没有执行安装脚本修改全局环境。

## 当前调用与恢复入口

在项目根目录运行：

```powershell
python scripts/run-antigravity-task.py --prompt-file <任务文本路径> --timeout-seconds 480
```

需要续接时加 `--conversation <真实会话ID>`；已授权的任务具体命令通过 `--settings <临时JSON路径>` 传入；需要编辑模式时加 `--mode accept-edits`。入口未默认扩大权限，授权范围与本次用户约定一致。`--expect SRTP_CALL_OK` 只用于纯回复检查。

- 版本、可执行文件位置、SHA-512和代理集中在 `scripts/antigravity-runtime.json`，不再直接使用历史固定旧程序路径。
- 原始输出直接写入 `work/antigravity-runs/<唯一编号>/`；该目录与隔离运行包排除Git。`summary.json` 的 `response_completed` 仅表示模型回复完整，不代替下游补丁的功能验收。
- 默认八分钟print限时，另有三十秒外层收尾余量；超时、空回复、异常结束原因、AGY_ERROR和拒绝动作都会返回未完成，不自动重放任务。
- 运行包缺失时，用已留存的 `work/studio-zh-supervision/repair/download-cli.py` 从留存官方清单恢复同版并校验。未来升级应重新读取官方平台清单，核对版本和SHA-512后同步运行配置；不把旧缓存当作最新版证据。当前固定已验证版本，避免测试期间后台自动替换运行文件。
- 旧程序和旧审计日志保留供回溯；全局配置备份在确认哈希不变后清理，仅留校验清单。新版及两个检查进程均已退出，没有新增常驻服务或保活。
