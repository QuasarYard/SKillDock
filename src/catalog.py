"""The finite set of upstream directories managed by SkillDock."""
from dataclasses import dataclass, asdict

REPOS = {"cursor": "cursor/plugins", "matt": "mattpocock/skills"}
GROUPS = ["需求设计", "工程质量", "测试验证", "沟通交接", "关联依赖"]


@dataclass(frozen=True)
class Skill:
    key: str
    group: int
    source: str
    icon: str
    title: str
    summary: str
    example: str
    tip: str
    deps: tuple = ()

    @property
    def repo(self):
        return "cursor" if self.source == "cursor" else "matt"

    @property
    def upstream(self):
        return "tdd" if self.key == "tdd-bugfix" else self.key

    @property
    def path(self):
        prefix = "pstack/skills" if self.repo == "cursor" else f"skills/{self.source}"
        return f"{prefix}/{self.upstream}"

    def public(self):
        return {**asdict(self), "repo": self.repo, "path": self.path, "category": GROUPS[self.group],
                "url": f"https://github.com/{REPOS[self.repo]}/tree/main/{self.path}"}


C, P, E = "cursor", "productivity", "engineering"
SETUP = "setup-matt-pocock-skills"
CATALOG = [
    Skill("in-your-own-words", 0, C, "message", "复述需求，核对理解",
          "用自己的话复述你想解决的问题、预期结果和边界，方便你在动手前发现理解偏差。",
          "先复述你对这个需求的理解，列出目标和不做的事，等我确认再动手。",
          "适合刚讲完需求时使用。把复述里遗漏或理解错的地方直接补充给 Codex。"),
    Skill("grill-me", 0, P, "questions", "逐轮追问，厘清方案",
          "把方案拆成相互依赖的决策。每轮先问当前能回答的问题，并给出建议，直到关键分歧都解决。",
          "我要做一个离线素材库。请分轮追问我的方案，每个问题都给一个推荐答案。",
          "这是追问流程的入口。实际访谈由 grilling 完成，回答完当前一轮后再进入下一轮。", ("grilling",)),
    Skill("reframe", 0, C, "frame", "学习术语，重新描述问题",
          "从你的项目和描述里找出关键术语，结合相邻领域的实例解释它们，再用这些术语重写需求。",
          "我想让不同设备上的笔记自动合并。请解释相关术语，再帮我改写需求。",
          "最好附上一个真实场景，尤其是你还不知道专业名称的现象。"),
    Skill("sharpen", 0, C, "spark", "打磨提示词和验收方法",
          "补齐原始材料、专业方法、工具和独立验证方式。能通过实验判断的选择，先设计实验再给建议。",
          "用 delusional 的思路挑战「把冷启动耗时降低 50%」。先定义基线、实验和验收方法，再改写提示词。",
          "delusional 和 100×、降低 50% 都是可选的挑战目标。实际效果需要按同一基线实测。"),
    Skill("to-spec", 0, E, "file", "把讨论整理成规格文档",
          "汇总已有讨论，整理问题、用户故事、实现决策、测试范围和明确排除项，并确认验证边界。",
          "把当前讨论整理为规格，只写到本地 .scratch/，不要发布到外部平台。",
          "项目首次使用时，先用 $setup-matt-pocock-skills 选择本地 Markdown。已配置在线跟踪器的项目请明确要求仅本地保存。", (SETUP,)),
    Skill("to-tickets", 0, E, "list", "拆分任务，标明阻塞关系",
          "把规格或方案拆成能独立验证的端到端任务，标明依赖、阻塞项和验收条件，确认后再写入。",
          "按这份规格拆分开发任务，标明依赖和验收条件。确认后只生成本地 Markdown。",
          "先为项目配置任务保存位置。选择本地 Markdown 后，每项任务会单独成文，依赖关系写进文件。", (SETUP,)),
    Skill("correct", 1, C, "shield", "把反复发生的错误变成约束",
          "追溯反复出错的代码，优先通过结构、类型、静态检查或测试阻止重犯，并用旧错误验证约束。",
          "我们总是漏掉权限校验。查出共同原因，补上能拦住旧错误的项目约束。",
          "会涉及项目改动。附上一次真实错误或对应的提交，便于验证新规则能否拦住它。"),
    Skill("retro", 1, E, "history", "复盘编程过程和工作环境",
          "回看本轮工作中反复试错的地方，按影响列出可改进的导航、项目说明、检查和工具。",
          "复盘本次调试，按影响排序，给出下次能少走弯路的三项改进。",
          "适合在会话结束前调用，此时来回修改、报错和验证记录还在上下文里。", ("writing-for-agents",)),
    Skill("no-prose", 1, C, "eraser", "精简给 AI 看的项目说明",
          "逐条审查项目说明，把可执行的规则转为类型、检查或测试，通过对照验证判断哪些文字可以移除。",
          "检查 AGENTS.md，列出能用代码强制执行的规则。先给出改动建议。",
          "默认可能审查整个仓库。给出具体文件或目录就能限定范围。"),
    Skill("improve-codebase-architecture", 1, E, "blocks", "发现值得重构的模块",
          "找出接口复杂、行为分散或难以测试的模块，生成可视化 HTML 报告，再围绕你选中的方向深入讨论。",
          "扫描当前仓库，生成架构改进候选报告，优先关注难测试的模块，等我选方向。",
          "适合重构前评估。报告会结合项目术语与模块边界说明每个候选的收益和代价。",
          ("codebase-design", "grilling", "domain-modeling")),
    Skill("create-verification-skill", 2, C, "monitor", "建立可重复的真实功能验证",
          "为当前项目生成专用验证技能，记录启动、健康检查、用户操作、结果证据和清理流程，并实跑一条路径。",
          "用 empirical 的方式为本项目建立验证技能。实际启动程序，走完一个用户流程，保留验证证据。",
          "已适配 Codex，生成位置为项目下的 .agents/skills/verify-<app>/。empirical 是可选的提示用词。"),
    Skill("tdd-bugfix", 2, C, "bug", "土豆姐的 TDD · 复现并修复 Bug",
          "先用成本低、可重复的测试复现缺陷，确认失败后再修复，最后重跑同一测试证明修复有效。",
          "快速双击保存时会创建两条记录。先写一个失败的回归测试，再修复并验证。",
          "上游名称为 tdd。这里使用 tdd-bugfix 区分两个版本。复现代价高时会改用针对性验证。"),
    Skill("tdd", 2, E, "flask", "Matt 的 TDD · 测试驱动开发",
          "每次只推进一个可观察行为。先让测试失败，再用最小实现通过，逐步覆盖功能并避免过度模拟。",
          "为批量导入功能做测试驱动开发，先测试一个行为，看到失败后再实现。",
          "提到测试先行、TDD 或集成测试时，Codex 可能自动选用。想指定 Matt 这一版可直接输入 $tdd。", ("codebase-design",)),
    Skill("handoff", 3, P, "send", "为下一次会话整理交接文档",
          "汇总当前进度、关键决定、相关文件和下一步，去除敏感信息，生成供新会话读取的交接文档。",
          "下一次会话要继续排查导入失败。整理进度、证据和下一步，并告诉我交接文件路径。",
          "Windows 下默认写到 %TEMP%。在新会话中把生成的文件路径发给 Codex。"),
    Skill("bro", 3, C, "chat", "用大白话重讲上一条回复",
          "用简洁的日常语言重述刚才的回答，减少术语，让你更快看懂重点和下一步。",
          "把上一条回复讲得更直白，三句话讲清楚。",
          "紧接在需要解释的回复后使用。只输入 $bro 也可以。"),
    Skill("grilling", 4, P, "questions", "为方案讨论提供追问流程",
          "按决策依赖组织问题，分轮提出建议并等待你的选择。用于 grill-me 和架构讨论。",
          "逐轮帮我检验这个计划。", "通常直接调用 $grill-me 即可。"),
    Skill("writing-for-agents", 4, P, "file", "为智能体编写清晰指引",
          "帮助编写便于智能体查找、理解和执行的说明。用于 retro 复盘。",
          "检查 AGENTS.md 的导航和触发条件是否清楚。", "用于项目指引、技能文档和上下文索引。"),
    Skill("codebase-design", 4, E, "blocks", "统一模块设计的术语和方法",
          "提供模块、接口、隔离点和可测试性的设计原则，供架构分析及 Matt 的 TDD 使用。",
          "从接口复杂度和行为覆盖角度评估这个模块。", "可供其他技能在需要讨论接口设计时引用。"),
    Skill("domain-modeling", 4, E, "book", "维护领域词汇和架构决策",
          "梳理业务术语、边界与例外，维护 GLOSSARY.md 和架构决策记录。",
          "梳理订单和支付的术语，列出存在歧义的概念。", "用于架构讨论。可能更新项目中的术语表和决策记录。"),
    Skill(SETUP, 4, E, "settings", "配置规格与任务的保存方式",
          "按项目设置任务跟踪方式、分类标签和文档目录。供 to-spec 和 to-tickets 使用。",
          "当前项目只用本地 Markdown 存放规格和任务，不连接外部平台。请先说明将修改哪些文件。",
          "在目标项目中单独运行一次。安装管理器时不会改动任何项目的配置。")
]
BY_KEY = {s.key: s for s in CATALOG}
