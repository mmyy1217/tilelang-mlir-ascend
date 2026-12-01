---
name: harness-tracer-show
description: 打开当前 Operator Harness 项目的实时预览或离线演进图，自检并恢复停更的预览。用户说“给我看”“打开实时窗口”“看时间线”时使用。
---

# Harness Tracer Show

用户显式调用 show 时打开项目的实时预览。协调者在开工、阶段汇报与交付时也使用下面的回复入口，将可点击链接直接发在对话里。先确定目标项目并读取配置。若关闭，单独询问是否开启；用户已经明确选择开启时直接沿用。若已启用，打开前执行一次项目配置的幂等 sync-harness，使最后一次 accept 之后新增的交付文档也进入视图。脚本会核对项目、store 和 trace 身份并复用服务。只有用户要求打开窗口时才打开浏览器。用户要求离线文件时给出 viewer_path。解释优化取舍使用同级 [harness-tracer-explain](../harness-tracer-explain/SKILL.md)。

## 边界与铁律

1. **不造第二套事实源**：`.workspace/<project>/`（`project.json`、`search/tree.json`、候选与评测证据）是唯一权威事实源。在 Operator Harness 项目中**绝不**让 Agent 手动调用 `harness-tracer init/attempt/run/action` 双写事件，所有追踪记录均通过 `sync-harness` 幂等派生。
2. **安装与启用分离**：工作区只安装一次 `harness-tracer` CLI，每个项目独立决定是否开启；安装/检查时只运行只读 `harness-tracer doctor`，**绝不**默认执行会改写历史 trace 的 `--repair`。
3. **私有存储边界**：所有追踪产物与离线页面固定落在 `.workspace/<project>/tracing`（或其子目录）下，受 `.gitignore` 保护，不污染源码或受管技能目录。
4. **只读查询不触发写操作**：查询状态时只调只读 `searchctl.py tracing-status` / `projectctl.py tracing status`，不隐式触发同步或修复。

## 确定目标项目

按 [项目管理契约](../harness-new-project/references/project-management.md) 确定 `workspace_root`、`project_id` 与当前会话 `owner`：

- 多项目时先只读运行 `projectctl.py --workspace <ws> list`，显式确认目标项目，不按修改时间猜测。
- 涉及写配置（`enable` / `disable`）前核对项目处于 `active` 且 `owner` 一致。

## 支持的操作

### 1. 按项目开启追踪

用户确认「开启（推荐）」一次，即授权安装本发行版配套 CLI、开启项目并启动本地预览。新建或接入流程已取得选择时直接执行以下命令；尚未表态时单独询问一次。用户选择暂不开启时跳过安装。

```bash
python3 .agents/skills/harness-tracer-show/scripts/enable.py \
  --workspace . --project <project_id> --owner <owner>
```

当前宿主是 pi 时，在上述命令末尾加 `--pi`，沿用本次开启确认。新安装的扩展用 `/reload` 加载。其他宿主直接使用上述命令。

脚本按随包 release.json 校验 SHA-256，将固定版 CLI 安装到工作区私有目录并复用，使用当前 Python 执行。无需联网、pip、Git 或系统级安装。检查通过后按项目开启，同步已有记录或启动等待首轮同步的页面。把返回的 `live_url` 作为可点击链接放入本次回复。失败时报告错误，修复后重试同一命令，项目建档可继续。已开启的项目平时查看用下文 preview.py，沿用既有配置。

### 2. 只读查看状态与页面路径（`状态` / `status`）

```bash
python3 .agents/skills/harness-resume/scripts/searchctl.py \
  --workspace <ws> --project <project_id> tracing-status
```

只读汇报：`enabled`、`state`（`disabled` / `synced` / `lagging` / `error`）、`upstream_event_count` / `synced_event_count` / `lag_events`、`promoted_candidate_id`、`viewer_path`（以及若为 `lagging`/`error` 时的 `last_error` 与 `retry_command`）。

### 3. 手动同步 / 失败重试（`同步` / `sync`）

从 `tracing-status` 读取 `retry_command`（或拼接等价 `harness-tracer --dir <ws>/.workspace/<project_id>/tracing --trace <trace_id> sync-harness --project-dir <ws>/.workspace/<project_id>`）并执行，追平水位且无需重跑 NPU 作业。

### 4. 打开离线页面 / 实时预览（`预览` / `serve`）

项目已启用 tracing 时，协调者在**开工回复发出前**从工作区运行：

```bash
python3 .agents/skills/harness-tracer-show/scripts/preview.py --workspace . --project <project_id>
```

脚本读取项目配置，有搜索树时先同步。它复用已验证的服务，或在本机回环地址上申请空闲端口。将返回的 `live_url` 直接写成 Markdown 链接，例如“正在准备 Ascend C 基线。[查看 SwiGLU 实时追踪](实际返回的 live_url)”。项目刚建档、尚无搜索树时同一地址先显示等待页，首次同步后自动显示 DAG。常规进展、里程碑、暂停和交付回复都附上当前项目的链接；进入下一轮工作时可以再次运行以恢复已退出的服务。阶段数据随 Harness 同步刷新。用户要复核任务、精度检查或对标实现时，给已验证的实时地址追加 `#materials`，在“契约与基线”中查看原文。

**只读进展汇报**在同一命令末尾加 `--status`。有 `live_url` 时给实时链接；服务已退出时，若有 `viewer_path`，给出标为“上次同步快照”的文件链接。启动或同步失败时说明实际原因，仍可用 `--status` 查询已有链接。未启用时沿用项目选择。

### 页面自检与问题报告

打开实时页、阶段汇报和交付时运行上述 `preview.py`。配套版本会核对项目绑定、最新事件、run、候选、晋升及各批次证据摘要；已打开的实时页也会跟随 RESULT、交付文档和已引用测量文件的更新。能恢复时返回已校验链接。若重建后证据仍不一致，向用户转述异常字段和本地 `selfcheck-report.json` 路径。用户可选择分享报告。只读状态查询仍使用 `--status`。

运行中的 worker 阶段表示最后一次心跳所观测的进度，最终耗时取自进程回执绑定的日志。只有编译开始时显示“结束时间未知”，嵌套编译显示在外层阶段耗时中。远端手写 SSH 任务需要发布可归属的测量或回执。

### 5. 同步升级（`升级` / `upgrade`）

随 Harness 受管技能一起升级发行包。按 Harness 仓库的 `docs/installation-upgrades.md` 运行安装器的 `upgrade --plan` 和 `upgrade --apply <PLAN_ID>`；对要升级的项目再次执行上方 enable.py，然后给出返回的链接。既有项目仍绑定此前配置的 CLI，直至显式切换。

### 6. 关闭项目追踪（`关闭` / `disable`）

```bash
python3 .agents/skills/harness-new-project/scripts/projectctl.py \
  --workspace <ws> --project <project_id> --owner <owner> tracing disable
```

关闭后保留已有账本与已生成的历史页面，后续搜索、作业、测量与验收事件停止触发同步。
