<p align="center">
  <img src="web/logo.svg" alt="SkillDock" width="68" height="68">
</p>

<h1 align="center">SkillDock</h1>

<p align="center"><strong>Windows 上的 Codex 技能管理器</strong></p>
<p align="center">从 GitHub 安装技能，查看中文用法和版本差异，换台电脑也能沿用同一份清单。</p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#技能放在哪里">技能管理</a> ·
  <a href="#换一台电脑">换机同步</a> ·
  <a href="docs/guide.md">完整指南</a>
</p>

![SkillDock 全局技能库，左侧按来源和调用方式筛选，中间列出技能状态，右侧展示 grill-me 的中文说明和调用示例](docs/images/library.png)

## 快速开始

准备 **Windows x64、Python 3.13 x64** 和 Git for Windows。安装 Python 时保留 pip、Python Launcher 和 Tcl/Tk。要生成中文简述，请先在本机登录 Codex。

在 PowerShell 中运行以下命令，或者下载源码、解压后双击 [启动管理器.cmd](启动管理器.cmd)。

```powershell
git clone https://github.com/QuasarYard/SKillDock.git
cd SKillDock
.\启动管理器.cmd
```

首次启动会联网安装依赖，在项目目录创建独立的 `.venv-source`。之后可直接双击启动。

1. 打开 **全局技能库**，点「一键安装到 Codex」，或勾选需要的技能。内置的 15 个主技能和 5 个配套依赖有离线快照，安装时会跳过已有同名目录。
2. 打开 **本机已装 → 扫描本机**，核对以前安装的技能。需要换目录时，点左下角 **后台检查 → 更改目录**。
3. 在 Codex 里试试下面这条指令。如果新技能还没出现，重新打开 Codex。

```text
$grill-me 我想做一个离线素材库，请逐轮追问我，每个问题都给出一个建议答案。
```

## 技能放在哪里

**全局技能库** 决定哪些技能随项目走，**本机已装** 显示这台电脑实际有哪些技能。一项技能可以同时出现在两处。

| 想做的事 | 在界面里操作 | 结果 |
| --- | --- | --- |
| 试用一个技能 | 添加技能 → 安装到本机 | 在当前电脑安装并跟踪来源，全局清单保持原样 |
| 先收藏，稍后安装 | 添加技能 → 加入全局库 | 只保存公开来源链接和可用的中文说明 |
| 把已有技能带到其他电脑 | 本机已装 → 未入库 → 勾选 → 加入全局库 | 有核实来源时保存链接。携带无来源的文件需要逐项同意 |
| 只从清单移除 | 全局技能库 → 勾选 → 移出全局库 | 移除自选条目和随库副本，保留本机安装 |
| 卸载本机技能 | 本机已装 → 勾选 → 删除本机 | 核对路径并确认后永久删除目录，全局清单保留 |

> [!WARNING]
> 「删除本机」会直接删除所选目录中的本地修改和独立 Git 历史，不经过回收站。执行前请核对路径并自行备份。

### 从链接添加

「添加技能」支持一次粘贴最多 20 个 HTTPS 链接。可以使用 GitHub 仓库、技能目录、`SKILL.md` 或 README。粘贴公开说明页时，先选择页面中识别出的 GitHub 来源，再核对文件、脚本和调用方式。

启用 **自动生成中文简述** 后，SkillDock 会调用本机 Codex 生成用途、示例和提示。公开技能使用上游描述和部分正文，本机扫描到的技能只提供名称和描述。生成可能联网并消耗账号额度，可以关闭或跳过。

### 怎么调用

选中技能后，右侧可以复制调用命令或完整示例。标为「手动」的技能需要在 Codex 里输入 `$技能名`，标为「可自动」的技能也能手动指定。

| 场景 | 试试这些技能 |
| --- | --- |
| 整理需求 | `$in-your-own-words` 复述需求 · `$grill-me` 逐轮追问 · `$to-spec` 整理规格 |
| 拆分任务 | `$to-tickets` 拆解任务和依赖 · `$handoff` 准备交接材料 |
| 修复与开发 | `$tdd-bugfix` 先复现再修复 · `$tdd` 用行为测试推动实现 |
| 复盘改进 | `$retro` 复盘工作过程 · `$correct` 将反复出现的问题转成约束 |

[查看全部内置技能和调用方式](docs/guide.md#在-codex-中使用) · [Cursor 技能源](https://github.com/cursor/plugins/tree/main/pstack/skills) · [Matt Pocock 技能源](https://github.com/mattpocock/skills/tree/main/skills)

## 检查和更新

- **检查更新** 或 `F5` 只比较技能目录。可在「待更新」中预览文件差异，再决定更新哪些技能。
- **拉取更新** 会直接更新已安装且未修改的受管技能。遇到本地改动会跳过，保留给你处理。
- **后台检查** 可选。启用后登录时检查一次，之后约每 6 小时检查。后台不会替换本机文件。

默认优先使用 `git fetch`。Git 不可用或拉取失败时，才尝试 GitHub 的 HTTPS 接口。希望只走 Git 时，可在设置中打开「仅使用 Git」。

## 换一台电脑

**用 Git 同步清单**　将 [library/catalog.json](library/catalog.json) 和确认要携带的文件提交到你有写入权限的仓库。首次在新电脑上克隆自己的仓库，已有克隆可运行 `git pull --ff-only`。启动 SkillDock，点击「一键补齐缺失项」。链接技能会按清单里的来源重新获取。

**用离线包恢复版本**　在「换机迁移」中导出 `SkillDock.skills`，在新电脑导入。离线包使用已保存的安装快照，未核实来源的文件和手动修改需要另行保存。

> [!TIP]
> 界面里的「拉取更新」只更新技能。管理器本身和全局清单通过项目 Git 仓库同步。SkillDock 不会自动提交或推送。公开仓库中的清单、中文说明和随库文件都能被其他人看到。

## 开发与测试

```powershell
.\启动管理器.cmd --prepare
.\启动管理器.cmd --test
```

应用使用 Python、PySide6 和 Qt WebEngine，界面位于 [web/](web/)，核心逻辑位于 [src/](src/)。双击 [配置个人Git.cmd](配置个人Git.cmd) 可单独设置当前仓库的提交署名，其他仓库的配置保持原样。

[完整使用指南](docs/guide.md) · [测试用例](tests/) · [内置第三方技能许可](SKILL-LICENSES.txt)
