/* LightWorker — Apple HIG Minimal Workbench Console */
const token = document.querySelector('meta[name="lightworker-token"]').content;

function detectInitialTheme() {
  const saved = localStorage.getItem('lw-theme');
  if (saved === 'light' || saved === 'dark') return saved;
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function loadRecentWorkspaces() {
  try {
    const raw = JSON.parse(localStorage.getItem('lw-workspaces') || '[]');
    if (Array.isArray(raw)) return raw.filter((x) => typeof x === 'string' && x.trim()).slice(0, 6);
  } catch (_err) {
    /* ignore corrupted localStorage */
  }
  return [];
}

const state = {
  lang: localStorage.getItem('lw-lang') || 'zh',
  theme: detectInitialTheme(),
  view: 'overview',
  sysTab: 'environment',
  mcpFormat: 'antigravity',
  quickPreset: localStorage.getItem('lw-preset') || 'explore',
  recentWorkspaces: loadRecentWorkspaces(),
  tasks: [],
  runs: [],
  runDetails: {},
  doctor: null,
  auth: null,
  authLoading: false,
  authFailed: false,
  agMcpBusy: false,
  codexMcpMode: null,
  codexMcpBusy: false,
  dshMcpMode: null,
  dshBusy: false,
  grokMcpMode: null,
  grokMcpBusy: false,
  opencodeMcpMode: null,
  opencodeMcpBusy: false,
  workbuddyMcpMode: null,
  workbuddyMcpBusy: false,
  claudeMcpMode: null,
  claudeMcpBusy: false,
  cache: null,
  cacheModel: '',
  cacheWindow: 3600,
  templates: null,
  status: '',
  search: '',
  boardList: localStorage.getItem('lw-view') || 'board',
  selected: null,
  drawerTab: 'summary',
  lastSync: null,
  paletteIndex: 0,
  paletteItems: [],
  selectedTemplateId: localStorage.getItem('lw-template') || 'google_adk_graph',
  templateCategory: 'all',
  dlgTemplateCategory: 'all',
};

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

/* ================= plain-language template taglines ================= */
const PATTERN_TAGLINES = {
  zh: {
    magentic_planner: '开放式复杂目标自动拆解与推进',
    google_adk_graph: '多路并行调研后汇总为一份结论',
    sequential_pipeline: '按顺序执行：调研 → 实现 → 审查',
    generate_review: '先产出改动，再由独立角色审查',
    iterative_refine: '初版 → 审查 → 修订 → 终审闭环',
    supervisor_specialists: '主管分派多位专家并行调查并合并',
    debate_council: '多视角独立提案，裁判对比择优',
    blackboard_probes: '按领域并行取证，汇总到黑板求解',
    paper_orchestra: '论文写作流水线：大纲 → 并行文献与图表 → 撰写 → 审校',
    mass_guided: '由 Planner 从成熟拓扑中自动择型',
  },
  en: {
    magentic_planner: 'Auto-decompose and track open-ended goals',
    google_adk_graph: 'Parallel probes merged into one evidence answer',
    sequential_pipeline: 'Linear stages: investigate → implement → review',
    generate_review: 'Draft changes first, then independent critique',
    iterative_refine: 'Draft → critique → refine → final review',
    supervisor_specialists: 'Coordinator briefs parallel specialists & merges',
    debate_council: 'Independent competing proposals + judge synthesis',
    blackboard_probes: 'Domain probes post findings for one solver',
    paper_orchestra: 'Paper DAG: outline → parallel lit & plots → write → refine',
    mass_guided: 'Planner picks the best researched topology',
  },
};

/* ================= i18n ================= */
const I18N = {
  zh: {
    'brand.sub': '本地智能体工作台',
    'nav.overview': '工作台', 'nav.tasks': '任务', 'nav.patterns': '编排', 'nav.agents': '执行端', 'nav.system': '系统',
    'theme.light': '浅色外观', 'theme.dark': '深色外观',
    'note.eyebrow': '安全隔离默认开启',
    'note.body': '写入任务默认运行在独立 worktree，并在执行前等待你的确认。',
    'health.schedulerActive': '调度运行中', 'health.schedulerIdle': '调度待命', 'top.waiting': '等待同步…',
    'top.refresh': '刷新', 'top.purge': '清空历史', 'top.new': '新建任务', 'top.palette': '命令面板 (Ctrl+K)',
    'view.overview': '工作台', 'view.tasks': '任务', 'view.patterns': '编排方案', 'view.agents': '执行端与登录', 'view.system': '系统',
    'viewSub.overview': '写下目标，让多个 Agent 在本地安全协作',
    'viewSub.tasks': '看板与列表双视图，3 秒自动同步进度',
    'viewSub.patterns': '按场景选择多智能体协作方式，一键发车',
    'viewSub.agents': '管理本地 Agent CLI 执行端、Antigravity、Claude Code、Codex、DeepSeek、Grok Build、OpenCode 与 WorkBuddy 原生接入及 OAuth 登录',
    'viewSub.system': '连接配置、实时模型目录同步与全模型缓存诊断',
    'composer.title': '快速派发任务',
    'composer.sub': '输入你想完成的事和项目目录，默认只读安全分析，需要改动代码前会先请你审批。',
    'composer.ph': '例如：排查登录接口偶发 500 错误的原因，列出关键文件位置并给出修复方案…（Ctrl+Enter 直接发送）',
    'composer.workspacePh': '输入项目目录，如 C:\\projects\\my-app',
    'composer.send': '开始执行',
    'composer.advanced': '高级选项（默认自动路由，通常无需修改）',
    'composer.recentWs': '最近目录：',
    'composer.envReady': '已就绪 · {list}',
    'composer.envMissing': '尚未检测到可用执行端',
    'preset.explore.title': '快速调研', 'preset.explore.sub': '单个只读 Worker',
    'preset.parallel.title': '多路并行', 'preset.parallel.sub': '3 路探测并汇总',
    'preset.orchestrate.title': '自动拆解规划', 'preset.orchestrate.sub': 'Planner 生成任务图',
    'preset.review.title': '实现并审查', 'preset.review.sub': '改动后独立复核',
    'ready.missingTitle': '当前环境尚未就绪，还不能派发任务',
    'ready.missingBody': '未检测到已连通的网关或本地 CLI（Codex / ZCode / Claude / Cursor / Antigravity）。可先初始化配置，或前往系统页查看检测明细。',
    'ready.copyCmd': '复制初始化命令',
    'ready.copied': '已复制初始化命令',
    'ready.viewSystem': '查看系统诊断 →',
    'patterns.title': '选择编排方案',
    'patterns.lead': '按你的任务特点挑选一种多智能体协作方式，填好目标即可一键运行。',
    'patterns.pick': '从左侧选择一种编排', 'patterns.pickSub': '每种方案对应一种多智能体协作拓扑，可直接运行。',
    'patterns.when': '适用场景', 'patterns.avoid': '避免场景', 'patterns.sources': '参考来源',
    'patterns.cat.all': '全部', 'patterns.cat.hierarchical': '分层', 'patterns.cat.parallel': '并行',
    'patterns.cat.sequential': '顺序', 'patterns.cat.iterative': '迭代', 'patterns.cat.collaborative': '协作',
    'patterns.mode.fixed_dag': '固定 DAG', 'patterns.mode.guided_plan': '引导规划',
    'patterns.needTemplate': '请先选择一种编排方案',
    'common.close': '关闭', 'common.details': '详情 →', 'common.allTasks': '全部任务 →', 'common.view': '查看',
    'metrics.total': '任务总数', 'metrics.totalSub': '当前状态库', 'metrics.active': '进行中',
    'metrics.approval': '待审批', 'metrics.approvalSub': '写入前人工确认',
    'metrics.rateSummary': '完成率 {r}',
    'metrics.capacity': '并发上限 {n}',
    'metrics.ready': '可用执行端',
    'metrics.readyNone': '点击前往配置',
    'overview.approvals': '待你审批',
    'overview.runs': '协作会话（MCP Runs）',
    'overview.runNotePh': '给当前会话留言（将进入总控 Agent 收件箱）…',
    'overview.runNoteSend': '发送留言',
    'overview.runNoteSent': '已写入会话收件箱',
    'sys.liteMcp': '轻量编排 MCP',
    'sys.liteMcpDesc': '让 Antigravity、Claude Code、Codex 或 Cursor 直接作为总控协调多个本地 CLI Worker（支持并行、DAG 依赖、收件箱回执与写入审批门）。',
    'sys.copyBtn': '复制命令',
    'sys.mcpCmdCopied': '已复制 MCP 配置生成命令',
    'sys.pathCopied': '已复制路径',
    'sys.cmdCopied': '已复制登录命令',
    'sys.agentsSummary': '{ready} / {total} 已就绪',
    'sys.agentsMissing': '未检测到 {n} 个执行端（点击展开）',
    'sys.agentsNoneReady': '尚未检测到已安装的本地执行端 CLI',
    'sys.agentsManageLink': '管理执行端与 OAuth 登录 →',
    'sys.agentsLinkDesc': '{ready} / {total} 个 CLI 已就绪 · 管理 OAuth 登录及 Antigravity、Claude Code、Codex、DeepSeek、Grok Build、OpenCode 与 WorkBuddy 原生接入',
    'sys.defaultTag': '默认',
    'sys.readonlyEnforced': '强制只读',
    'sys.antigravity': 'Antigravity',
    'sys.modelCatalog': '模型目录与实时同步',
    'sys.syncModelsBtn': '一键同步本机实时模型',
    'sys.syncingModels': '正在同步…',
    'sys.clearSyncedBtn': '仅保留内置',
    'sys.modelSyncDesc': '已内置最新 GPT-6.2 / Gemini 4 / Claude 5.5 / DeepSeek / Kimi / Grok / GLM 系列，并兼容旧模型；也可从本机网关实时同步全部可用模型。',
    'sys.modelSyncMeta': '生效模型 {eff}（内置 {base} + 实时同步 {synced}）',
    'sys.modelSyncAt': '上次同步：{t}',
    'sys.modelSyncSources': '来源：{s}',
    'sys.modelSyncBrowse': '展开查看全部 {n} 个可用模型（按提供方分组）',
    'sys.modelSyncedBadge': '同步完成：共 {total} 个实时模型（生效 {eff} 个）',
    'sys.modelClearedBadge': '已清除实时同步模型，仅保留内置/配置白名单',
    'agents.refreshAuth': '刷新登录态',
    'agents.loading': '正在检测本地执行端与 OAuth 登录状态…',
    'agents.authUnavailable': '登录状态获取失败，请刷新重试。',
    'agents.antigravityTitle': 'Antigravity 原生适配',
    'agents.codexTitle': 'Codex 原生适配',
    'agents.codexMissing': '未检测到 CLI',
    'agents.codexSetupHint': '可先配置 MCP，待 Codex CLI 可用后再登录。',
    'agents.codexVersion': '版本 {version}',
    'agents.codexLocalAuth': '本机登录 · {state}',
    'agents.codexNoLogin': '本机登录不可用',
    'agents.cliPath': 'CLI 路径',
    'agents.configPath': '配置文件',
    'agents.codexMcpMode': 'Codex MCP 模式',
    'agents.mcpLite': '轻量',
    'agents.mcpFull': '完整',
    'agents.mcpCount': '共 {n} 个 MCP 服务',
    'agents.mcpConfigError': 'MCP 配置异常',
    'agents.mcpDisabled': 'MCP 已停用（{mode}）',
    'agents.mcpUnknown': 'MCP 状态未知，请刷新重试',
    'agents.mcpChecking': '正在检测 MCP…',
    'agents.mcpSaving': '正在更新 MCP…',
    'agents.codexConfigError': 'Codex 配置文件有误，请修复后刷新。',
    'agents.installCodexMcp': '接入 Codex',
    'agents.codexMcpSaved': '已保存 Codex 的 LightWorker MCP 配置（{mode}）',
    'agents.codexMcpCurrent': 'Codex 已使用{mode} MCP 配置',
    'agents.codexMcpRemoved': '已从 Codex 移除 LightWorker MCP',
    'agents.grokTitle': 'Grok Build 原生适配',
    'agents.grokMissing': '未检测到 CLI',
    'agents.grokSetupHint': '可先配置 MCP，待 Grok Build 可用后再登录。',
    'agents.dshSetupHint': 'headless 只从 LightWorker 进程环境或 $DSH_HOME/.env 读取 DEEPSEEK_API_KEY，DSH 桌面版登录态不会传入；写入 .env 后点「刷新登录态」。',
    'agents.grokVersion': '版本 {version}',
    'agents.grokLocalAuth': '本机登录 · {state}',
    'agents.grokNoLogin': '本机登录不可用',
    'agents.grokMcpMode': 'Grok Build MCP 模式',
    'agents.installGrokMcp': '接入 Grok Build',
    'agents.grokMcpSaved': '已保存 Grok Build 的 LightWorker MCP 配置（{mode}）',
    'agents.grokMcpCurrent': 'Grok Build 已使用{mode} MCP 配置',
    'agents.grokMcpRemoved': '已从 Grok Build 移除 LightWorker MCP',
    'agents.grokConfigError': 'Grok Build 配置文件有误，请修复后刷新。',
    'agents.opencodeTitle': 'OpenCode 原生适配',
    'agents.opencodeMissing': '未检测到 OpenCode CLI',
    'agents.opencodeSetupHint': '可先配置 MCP，待 OpenCode 可用后再登录。',
    'agents.opencodeVersion': 'OpenCode 版本 {version}',
    'agents.opencodeMcpMode': 'OpenCode MCP 模式',
    'agents.installOpencodeMcp': '接入 OpenCode',
    'agents.opencodeMcpSaved': '已保存 OpenCode 的 LightWorker MCP 配置（{mode}）',
    'agents.opencodeMcpCurrent': 'OpenCode 已使用{mode} MCP 配置',
    'agents.opencodeMcpRemoved': '已从 OpenCode 移除 LightWorker MCP',
    'agents.opencodeConfigError': 'OpenCode 配置文件有误，请修复后刷新。',
    'agents.claudeTitle': 'Claude Code 原生适配',
    'agents.claudeMissing': '未检测到 Claude Code CLI',
    'agents.claudeSetupHint': '安装 Claude Code 后即可登录并接入 MCP。',
    'agents.claudeVersion': 'Claude Code 版本 {version}',
    'agents.claudeMcpMode': 'Claude Code MCP 模式',
    'agents.installClaudeMcp': '接入 Claude Code',
    'agents.claudeMcpSaved': '已保存 Claude Code 的 LightWorker MCP 配置（{mode}），新会话生效',
    'agents.claudeMcpCurrent': 'Claude Code 已使用{mode} MCP 配置',
    'agents.claudeMcpRemoved': '已从 Claude Code 移除 LightWorker MCP',
    'agents.claudeConfigError': 'Claude Code 配置文件 .claude.json 有误，请修复后刷新。',
    'agents.claudeMcpStale': 'MCP 配置已失效（{mode}）',
    'agents.claudeMcpStaleHint': '已注册的 LightWorker MCP 无法启动，点击「更新 MCP 配置」修复：',
    'agents.workbuddyTitle': 'WorkBuddy 原生适配',
    'agents.workbuddyMissing': '未检测到 WorkBuddy CLI',
    'agents.workbuddySetupHint': '可先配置 MCP，在 WorkBuddy 中信任 LightWorker 后重载 MCP。',
    'agents.workbuddyVersion': 'CLI {version} · 桌面端 {app}',
    'agents.workbuddyLocalAuth': '本机登录 · {state}',
    'agents.workbuddyNoLogin': '本机登录不可用',
    'agents.workbuddyMcpMode': 'WorkBuddy MCP 模式',
    'agents.installWorkbuddyMcp': '接入 WorkBuddy',
    'agents.workbuddyMcpSaved': '已保存 WorkBuddy 的 LightWorker MCP 配置（{mode}），请在 WorkBuddy 中信任后重载 MCP',
    'agents.workbuddyMcpCurrent': 'WorkBuddy 已使用{mode} MCP 配置',
    'agents.workbuddyMcpRemoved': '已从 WorkBuddy 移除 LightWorker MCP',
    'agents.workbuddyConfigError': 'WorkBuddy mcp.json 有误，请修复后刷新。',
    'agents.dshTitle': 'DeepSeek Harness 原生适配',
    'agents.dshMissing': '未检测到 DSH',
    'agents.dshReady': '已检测到 DSH',
    'agents.dshInstalled': '已接入 {profiles}',
    'agents.dshNotInstalled': '未接入 DSH',
    'agents.dshBundlePath': '插件包目录',
    'agents.dshMcpMode': 'DeepSeek Harness 插件模式',
    'agents.installDshBundle': '生成插件包',
    'agents.updateDshBundle': '更新插件包',
    'agents.removeDshBundle': '移除插件包',
    'agents.dshBundleSaved': '已生成 DSH 插件包（{mode}）',
    'agents.dshBundleRemoved': '已移除生成的 DSH 插件包',
    'agents.dshBundleCurrent': 'DSH 插件包已是最新（{mode}）',
    'agents.dshBundleReady': '插件包已生成（{mode}）',
    'agents.dshBundleNotPresent': '尚未生成 DSH 插件包',
    'agents.dshInstallSteps': '安装说明',
    'agents.dshBlocked': '插件包已安装到 DSH，请先在 DeepSeek Harness「插件」页移除后再删除生成目录。',
    'agents.copyPath': '复制目录',
    'agents.cliTitle': '本地 Agent CLI 执行端',
    'agents.ocxTitle': 'OpenCodex OAuth 账号池',
    'agents.statCli': '{ready} / {total} CLI 就绪',
    'agents.statCliAuth': '{n} 个 CLI 已登录',
    'agents.statOcx': '{n} 个 OAuth 账号健康',
    'agents.statReauth': '{n} 个账号需重新认证',
    'agents.agDetected': '已检测到本机 Antigravity（{kind}）',
    'agents.agMissing': '未检测到 Antigravity Desktop 或 agy CLI',
    'agents.agMcpOn': 'MCP 已接入 ({mode})',
    'agents.agMcpOff': 'MCP 未接入',
    'agents.installAgMcp': '接入 Antigravity',
    'agents.updateAgMcp': '更新 MCP 配置',
    'agents.removeAgMcp': '移除 MCP',
    'agents.agMcpInstalled': '已将 LightWorker 轻量 MCP 写入 Antigravity mcp_config.json（重启或重载 Antigravity MCP 后生效）',
    'agents.agMcpRemoved': '已从 Antigravity mcp_config.json 移除 LightWorker',
    'agents.authLoggedIn': '已登录',
    'agents.authApiKey': 'API Key',
    'agents.authReauth': '需重新认证',
    'agents.authNotLogged': '未登录',
    'agents.authUnknown': '待检查',
    'agents.loginBtn': 'OAuth 登录',
    'agents.reloginBtn': '重新登录',
    'agents.reauthBtn': '重新认证',
    'agents.deviceBtn': '设备码',
    'agents.useBtn': '切换使用',
    'agents.activeTag': '当前使用',
    'agents.copyCmd': '复制',
    'agents.loginLaunched': '已在本地终端启动 OAuth 登录：{cmd}',
    'agents.accountSwitched': '已切换 {provider} 当前账号为 {id}',
    'agents.ocxMoreProviders': '更多可登录 OAuth 渠道（点击发起登录）',
    'agents.ocxApiKeys': '已配置的 API Key 渠道（{n} 个，已脱敏）',
    'agents.ocxNotRunning': '未检测到运行中的 OpenCodex (`ocx`) 账号池；本地 CLI 执行端仍可独立使用各自 OAuth 登录。',
    'agents.ocxSummary': '{healthy} 个健康 · {reauth} 个需重认证',
    'overview.recent': '最近任务', 'overview.noApprovals': '当前没有需要你确认的写入任务', 'overview.noRecent': '还没有任务，从上方输入框开始第一个任务吧',
    'overview.noGateway': '未配置网关',
    'board.search': '搜索目标、模型或任务 ID', 'board.board': '看板', 'board.list': '列表',
    'board.viewBoard': '看板视图', 'board.viewList': '列表视图',
    'board.colTask': '任务', 'board.colRole': '角色 / 模型', 'board.colStatus': '状态', 'board.colTime': '创建时间', 'board.colAction': '操作',
    'board.empty': '暂时没有任务', 'board.emptySub': '回到工作台写下一句话目标，或直接创建一个任务。', 'kanban.empty': '暂无任务',
    'col.queued': '等待调度', 'col.running': '进行中', 'col.awaiting_approval': '待审批', 'col.completed': '已完成', 'col.failed': '异常',
    'filter.all': '全部', 'filter.failed': '异常',
    'status.queued': '等待调度', 'status.starting': '正在启动', 'status.awaiting_native_dispatch': '等待 Codex 子代理', 'status.native_dispatching': '正在创建 Codex 子代理', 'status.running': '正在运行', 'status.awaiting_approval': '需要审批',
    'status.completed': '已完成', 'status.failed': '失败', 'status.cancelled': '已取消', 'status.blocked': '已阻塞', 'status.orphaned': '已孤立',
    'role.plan': 'Planner', 'role.explore': 'Explorer', 'role.execute': 'Executor', 'role.review': 'Reviewer',
    'cache.targetTitle': '暖缓存命中状态', 'cache.title': '缓存 Cohort 明细', 'cache.colPath': '网关 / 模型', 'cache.colStatus': '状态', 'cache.colSamples': '样本', 'cache.colHit': '命中率',
    'cache.filterModel': '模型范围', 'cache.allModels': '全部模型（聚合）',
    'cache.win1h': '1 小时', 'cache.win24h': '24 小时', 'cache.win7d': '7 天',
    'cache.byModelTitle': '按模型缓存分布', 'cache.byModelMeta': '{n} 个模型有记录',
    'cache.colColdWarm': '冷 / 暖样本', 'cache.colVerified': '已核验', 'cache.colTokens': '缓存 / 输入 Token',
    'cache.noModelSamples': '当前时间窗口内暂无模型缓存记录；运行任务后将自动汇总 GPT / Claude / Gemini / DeepSeek 等全部模型的缓存命中率。',
    'cache.noSamples': '尚无可用缓存样本', 'cache.insufficient': '样本不足', 'cache.warm': '暖', 'cache.cold': '冷',
    'cache.verified': '已核验', 'cache.unverifiedMark': '—（未核验）', 'cache.warmSamples': '{n} 个暖样本 · {v} 已核验',
    'cache.achieved': '已达到 {r} 目标', 'cache.below': '尚未达到目标', 'cache.unverified': '路由未核验',
    'cache.ofTarget': '目标 {r} · 最少 {n} 个暖样本', 'cache.cohortOf': 'Cohort {c}',
    'sys.tabEnv': '环境与连接', 'sys.tabRouting': '模型与角色', 'sys.tabCache': '缓存诊断',
    'sys.runtime': '运行环境', 'sys.budget': '并发与缓存参数', 'sys.gateways': '网关状态', 'sys.models': '模型路由', 'sys.profiles': 'Worker Profile',
    'sys.colName': '名称', 'sys.colProto': '协议', 'sys.colCaps': '能力', 'sys.colCred': '凭据', 'sys.colReach': '连接',
    'sys.colCatalog': '目录', 'sys.catalogCount': '上游目录 {n}', 'sys.allowCount': '白名单 {n}', 'sys.routeCount': '显式路由 {n}',
    'sys.liveMerged': 'live 合并', 'sys.revisionShort': 'rev {r}', 'sys.funnelHint': '仅白名单内且已声明路由的模型可委派；上游目录仅供参照',
    'sys.colModel': '模型', 'sys.colProvider': '提供方', 'sys.colBilling': '计费', 'sys.colPrimary': '主网关', 'sys.colFallback': '备用', 'sys.colRoutable': '可路由',
    'sys.colProfile': 'Profile', 'sys.colDesc': '用途', 'sys.colEffort': '强度', 'sys.colGateway': '网关',
    'sys.home': '状态目录', 'sys.database': '状态库', 'sys.codex': 'Codex CLI', 'sys.dsh': 'DeepSeek Harness', 'sys.grokBuild': 'Grok Build', 'sys.scheduler': '调度器',
    'sys.zcode': 'ZCode CLI', 'sys.defaultHarness': '默认执行端', 'sys.zcodeProvider': 'ZCode Provider 套餐',
    'sys.zcodeModels': '模型 {n}', 'sys.zcodeNoConfig': '未读取到 ZCode 配置',
    'sys.concurrency': '全局并发', 'sys.isolated': '隔离用户配置', 'sys.catalog': '模型目录',
    'sys.maxSub': '单根并发', 'sys.maxAttempts': '尝试上限', 'sys.maxRetries': '备用重试', 'sys.maxEscalations': '深度升级',
    'sys.cacheAffinity': '缓存亲和', 'sys.cacheWindow': '亲和窗口', 'sys.cacheWarm': '暖样本窗口', 'sys.cacheTarget': '目标命中率', 'sys.cacheMin': '最少暖样本',
    'sys.yes': '已就绪', 'sys.no': '未就绪', 'sys.none': '—', 'sys.agents': 'Agent CLI 执行端',
    'dlg.title': '创建协作任务', 'dlg.sub': '先填写目标和目录，底层模型与路由默认自动选择。',
    'dlg.tabOrch': '自动规划', 'dlg.tabTemplate': '编排模板', 'dlg.tabSingle': '单个 Worker', 'dlg.objective': '目标',
    'dlg.objectivePh': '例如：检查登录模块的可靠性，拆成并行只读调查并汇总证据。', 'dlg.workspace': '工作区', 'dlg.mode': '执行模式',
    'dlg.modeAutoReadonly': 'auto_readonly（推荐）', 'dlg.plannerModel': 'Planner 模型', 'dlg.plannerProfile': 'Planner Profile',
    'dlg.gateway': '网关', 'dlg.maxSub': '最大子任务', 'dlg.contextPack': '共享 Context Pack（可选，最多 32KiB）',
    'dlg.contextPackPh': '仅填写多次任务都需要的稳定、已审阅上下文；不要填密钥或动态日志。', 'dlg.submitOrch': '生成任务 DAG',
    'dlg.templateHint': '选择协作模板，一键展开为固定任务图或引导式 Planner。',
    'dlg.submitTemplate': '一键编排', 'toast.templateQueued': '模板编排已入队：{id}',
    'dlg.singleObjective': '任务目标', 'dlg.singleObjectivePh': '给 Worker 一个边界清楚、可验证的目标。', 'dlg.kind': '角色',
    'dlg.workerProfile': 'Worker Profile', 'dlg.model': '模型', 'dlg.channel': '执行通道', 'dlg.channelNative': 'Codex 原生子代理桥接',
    'dlg.harness': 'Worker 执行端', 'meta.harness': '执行端',
    'dlg.capabilities': '所需能力', 'dlg.capabilitiesPh': '例如：web_search', 'dlg.effort': '推理强度', 'dlg.effortAuto': '按 Profile / 自动路由',
    'dlg.timeout': '超时（秒）', 'dlg.success': '成功条件', 'dlg.successPh': '例如：列出文件证据并给出可复现命令',
    'dlg.contextPackPh2': '相同 Cohort 的 Worker 使用完全相同的稳定上下文。', 'dlg.submitSingle': '提交 Worker',
    'detail.title': '任务详情', 'detail.tabSummary': '结论摘要', 'detail.tabResult': '原始 JSON', 'detail.tabGovernance': '技术与治理', 'detail.tabEvents': '时间线',
    'detail.objective': '任务目标', 'detail.route': '路由审计', 'detail.governance': '预算与 Schema', 'detail.result': '结构化结果', 'detail.events': '事件时间线',
    'detail.summaryHead': '结论摘要', 'detail.evidenceHead': '关键证据', 'detail.filesHead': '涉及文件',
    'detail.testsHead': '测试与校验', 'detail.risksHead': '风险提醒', 'detail.followupsHead': '建议后续步骤',
    'detail.errorHead': '执行异常',
    'detail.waitingRoute': '等待调度…', 'detail.noRoute': '旧任务没有路由审计数据', 'detail.waitingWorker': '等待 Worker 返回结果…', 'detail.noEvents': '暂无事件',
    'meta.model': '模型', 'meta.provider': '提供方', 'meta.upstream': '上游', 'meta.gateway': '网关', 'meta.channel': '通道',
    'meta.verified': '核验', 'meta.fallback': '备用', 'meta.profile': 'Profile', 'meta.session': '会话',
    'action.approve': '批准执行', 'action.cancel': '取消任务', 'action.fallback': '改用 {gw} 重试', 'action.escalate': '升级深度模型重试',
    'gw.needHarness': '未检测到可用的执行端，请先前往「系统」页检查环境配置',
    'gw.needZcode': 'ZCode CLI 不可用，无法提交 ZCode 任务',
    'gw.needCodexForTask': 'Codex 或网关不可用，无法提交 Codex 任务',
    'gw.needAgent': '所选 Agent CLI 不可用',
    'protocol.native': 'Native Responses', 'protocol.translated': 'Responses → Chat 转译',
    'opt.autoRoute': '自动路由（推荐）', 'opt.noProfile': '自动匹配 Profile', 'opt.autoGateway': '按模型自动选择（推荐）', 'opt.notRoutable': ' · 当前不可路由',
    'palette.ph': '搜索任务或快捷命令…', 'palette.actions': '快捷命令', 'palette.tasks': '任务', 'palette.noResult': '没有匹配的结果',
    'palette.newTask': '新建任务', 'palette.toggleTheme': '切换浅色 / 深色外观', 'palette.goto': '跳转到{view}', 'palette.gotoCache': '打开缓存诊断',
    'toast.refreshed': '状态已刷新', 'toast.needObjective': '请先填写任务目标和项目目录', 'toast.orchQueued': '自动规划已入队：{id}',
    'toast.workerQueued': 'Worker 已入队：{id}', 'toast.approved': '已批准当前写入范围', 'toast.cancelSent': '已发送取消请求',
    'toast.fallbackQueued': '备用网关重试已入队：{id}', 'toast.escalateQueued': '深度模型重试已入队：{id}', 'toast.purged': '已清空 {n} 条历史任务',
    'toast.langZh': '已切换为中文', 'toast.langEn': 'Switched to English',
    'toast.themeLight': '已切换为浅色外观', 'toast.themeDark': '已切换为深色外观',
    'confirm.cancel': '确定取消这个任务吗？',
    'confirm.fallback': '创建一个新的只读任务并改用备用网关？原任务会保留。',
    'confirm.escalate': '创建一个新的只读深度 Worker 尝试？原任务和原始结果会保留。',
    'confirm.purge': '确定清空所有已结束的历史任务吗？\n\n将删除：已完成、失败、已阻塞、已孤立、已取消的任务及其事件与用量记录。\n排队中、运行中、待审批的任务不会被删除。此操作不可恢复。',
    'rel.now': '刚刚', 'rel.s': '{n} 秒前', 'rel.m': '{n} 分钟前', 'rel.h': '{n} 小时前', 'rel.d': '{n} 天前',
  },
  en: {
    'brand.sub': 'Local Agent Workbench',
    'nav.overview': 'Workbench', 'nav.tasks': 'Tasks', 'nav.patterns': 'Patterns', 'nav.agents': 'Agents', 'nav.system': 'System',
    'theme.light': 'Light appearance', 'theme.dark': 'Dark appearance',
    'note.eyebrow': 'Safe isolation active',
    'note.body': 'Write tasks run in an isolated git worktree and wait for your approval first.',
    'health.schedulerActive': 'Scheduler active', 'health.schedulerIdle': 'Scheduler idle', 'top.waiting': 'Syncing…',
    'top.refresh': 'Refresh', 'top.purge': 'Clear History', 'top.new': 'New Task', 'top.palette': 'Command palette (Ctrl+K)',
    'view.overview': 'Workbench', 'view.tasks': 'Tasks', 'view.patterns': 'Orchestration', 'view.agents': 'Agents & OAuth', 'view.system': 'System',
    'viewSub.overview': 'Describe your goal and let local agents collaborate safely',
    'viewSub.tasks': 'Board and list views, synced every 3 seconds',
    'viewSub.patterns': 'Choose a multi-agent workflow by scenario and launch in one click',
    'viewSub.agents': 'Local Agent CLIs, native Antigravity, Claude Code, Codex, DeepSeek, Grok Build, OpenCode, and WorkBuddy integrations, and OAuth accounts',
    'viewSub.system': 'Connections, live model catalog sync, and multi-model cache diagnostics',
    'composer.title': 'Start a task',
    'composer.sub': 'Describe what you want done and pick a project folder. Read-only by default; edits require your approval.',
    'composer.ph': 'e.g. Investigate intermittent 500 errors on login, list exact file locations, and propose a fix… (Ctrl+Enter to send)',
    'composer.workspacePh': 'Project directory, e.g. C:\\projects\\my-app',
    'composer.send': 'Run Task',
    'composer.advanced': 'Advanced options (auto-routed by default)',
    'composer.recentWs': 'Recent:',
    'composer.envReady': 'Ready · {list}',
    'composer.envMissing': 'No ready harness detected',
    'preset.explore.title': 'Quick Explore', 'preset.explore.sub': 'Single read-only worker',
    'preset.parallel.title': 'Parallel Probes', 'preset.parallel.sub': '3 probes + synthesis',
    'preset.orchestrate.title': 'Auto Plan', 'preset.orchestrate.sub': 'Planner generates a DAG',
    'preset.review.title': 'Build & Review', 'preset.review.sub': 'Draft + independent review',
    'ready.missingTitle': 'Environment not ready to dispatch tasks yet',
    'ready.missingBody': 'No connected gateway or available local CLI (Codex / ZCode / Claude / Cursor / Antigravity) was detected. Initialize your config or inspect System diagnostics.',
    'ready.copyCmd': 'Copy init command',
    'ready.copied': 'Init command copied',
    'ready.viewSystem': 'Open System diagnostics →',
    'patterns.title': 'Choose an orchestration pattern',
    'patterns.lead': 'Pick a collaboration topology tailored to your goal, preview it, and dispatch.',
    'patterns.pick': 'Select a pattern on the left', 'patterns.pickSub': 'Each card is a multi-agent workflow you can run immediately.',
    'patterns.when': 'Best for', 'patterns.avoid': 'Avoid when', 'patterns.sources': 'References',
    'patterns.cat.all': 'All', 'patterns.cat.hierarchical': 'Hierarchical', 'patterns.cat.parallel': 'Parallel',
    'patterns.cat.sequential': 'Sequential', 'patterns.cat.iterative': 'Iterative', 'patterns.cat.collaborative': 'Collaborative',
    'patterns.mode.fixed_dag': 'Fixed DAG', 'patterns.mode.guided_plan': 'Guided plan',
    'patterns.needTemplate': 'Pick an orchestration pattern first',
    'common.close': 'Close', 'common.details': 'Details →', 'common.allTasks': 'All tasks →', 'common.view': 'Inspect',
    'metrics.total': 'Total Tasks', 'metrics.totalSub': 'Current state store', 'metrics.active': 'Running',
    'metrics.approval': 'Needs Approval', 'metrics.approvalSub': 'Confirm before write',
    'metrics.rateSummary': '{r} completion',
    'metrics.capacity': 'Concurrency limit {n}',
    'metrics.ready': 'Ready Harnesses',
    'metrics.readyNone': 'Open System to configure',
    'overview.approvals': 'Needs Your Approval',
    'overview.runs': 'Active Runs (MCP Coordination)',
    'overview.runNotePh': 'Leave a note for the coordinator inbox…',
    'overview.runNoteSend': 'Send Note',
    'overview.runNoteSent': 'Note posted to Run inbox',
    'sys.liteMcp': 'Lightweight Orchestration MCP',
    'sys.liteMcpDesc': 'Let Antigravity, Claude Code, Codex, or Cursor coordinate multiple local CLI workers directly with parallel fan-out, DAG dependencies, inbox receipts, and write approval gates.',
    'sys.copyBtn': 'Copy Command',
    'sys.mcpCmdCopied': 'MCP config command copied',
    'sys.pathCopied': 'Path copied',
    'sys.cmdCopied': 'Login command copied',
    'sys.agentsSummary': '{ready} of {total} ready',
    'sys.agentsMissing': '{n} not installed (expand)',
    'sys.agentsNoneReady': 'No local CLI harness detected yet',
    'sys.agentsManageLink': 'Manage Agents & OAuth →',
    'sys.agentsLinkDesc': '{ready} of {total} CLIs ready · Manage OAuth sign-in and native Antigravity, Claude Code, Codex, DeepSeek, Grok Build, OpenCode, and WorkBuddy integrations',
    'sys.defaultTag': 'Default',
    'sys.readonlyEnforced': 'Read-only safe',
    'sys.antigravity': 'Antigravity',
    'sys.modelCatalog': 'Model Catalog & Live Sync',
    'sys.syncModelsBtn': 'Sync Live Gateway Models',
    'sys.syncingModels': 'Syncing…',
    'sys.clearSyncedBtn': 'Built-in Only',
    'sys.modelSyncDesc': 'Ships updated GPT-6.2, Gemini 4, Claude 5.5, DeepSeek, Kimi, Grok & GLM models (with legacy compatibility), plus one-click live gateway sync.',
    'sys.modelSyncMeta': '{eff} active models ({base} built-in + {synced} live synced)',
    'sys.modelSyncAt': 'Last synced: {t}',
    'sys.modelSyncSources': 'Sources: {s}',
    'sys.modelSyncBrowse': 'Browse all {n} available models by provider',
    'sys.modelSyncedBadge': 'Synced {total} live models ({eff} active)',
    'sys.modelClearedBadge': 'Cleared synced models; using built-in/config allowlist',
    'agents.refreshAuth': 'Refresh Status',
    'agents.loading': 'Checking local agent CLIs and OAuth login status…',
    'agents.authUnavailable': 'Could not load sign-in status. Refresh to retry.',
    'agents.antigravityTitle': 'Native Antigravity Integration',
    'agents.codexTitle': 'Native Codex Integration',
    'agents.codexMissing': 'CLI not detected',
    'agents.codexSetupHint': 'You can configure MCP now and sign in when the Codex CLI is available.',
    'agents.codexVersion': 'Version {version}',
    'agents.codexLocalAuth': 'Local sign-in · {state}',
    'agents.codexNoLogin': 'Local sign-in unavailable',
    'agents.cliPath': 'CLI path',
    'agents.configPath': 'Config file',
    'agents.codexMcpMode': 'Codex MCP mode',
    'agents.mcpLite': 'Lite',
    'agents.mcpFull': 'Full',
    'agents.mcpCount': 'MCP servers · {n}',
    'agents.mcpConfigError': 'MCP config error',
    'agents.mcpDisabled': 'MCP disabled ({mode})',
    'agents.mcpUnknown': 'MCP status unavailable. Refresh to retry.',
    'agents.mcpChecking': 'Checking MCP…',
    'agents.mcpSaving': 'Updating MCP…',
    'agents.codexConfigError': 'Fix the Codex configuration file and refresh.',
    'agents.installCodexMcp': 'Connect Codex',
    'agents.codexMcpSaved': 'Saved the LightWorker MCP configuration for Codex ({mode})',
    'agents.codexMcpCurrent': 'Codex already has the {mode} MCP configuration',
    'agents.codexMcpRemoved': 'Removed LightWorker MCP from Codex',
    'agents.grokTitle': 'Native Grok Build Integration',
    'agents.grokMissing': 'CLI not detected',
    'agents.grokSetupHint': 'You can configure MCP now and sign in when Grok Build is available.',
    'agents.dshSetupHint': 'Headless reads DEEPSEEK_API_KEY only from the LightWorker process environment or $DSH_HOME/.env; the DSH Desktop sign-in is not passed. Refresh auth after writing .env.',
    'agents.grokVersion': 'Version {version}',
    'agents.grokLocalAuth': 'Local sign-in · {state}',
    'agents.grokNoLogin': 'Local sign-in unavailable',
    'agents.grokMcpMode': 'Grok Build MCP mode',
    'agents.installGrokMcp': 'Connect Grok Build',
    'agents.grokMcpSaved': 'Saved the LightWorker MCP configuration for Grok Build ({mode})',
    'agents.grokMcpCurrent': 'Grok Build already has the {mode} MCP configuration',
    'agents.grokMcpRemoved': 'Removed LightWorker MCP from Grok Build',
    'agents.grokConfigError': 'Fix the Grok Build configuration file and refresh.',
    'agents.opencodeTitle': 'OpenCode native integration',
    'agents.opencodeMissing': 'OpenCode CLI not detected',
    'agents.opencodeSetupHint': 'Configure the MCP now; log in once OpenCode is available.',
    'agents.opencodeVersion': 'OpenCode version {version}',
    'agents.opencodeMcpMode': 'OpenCode MCP mode',
    'agents.installOpencodeMcp': 'Connect OpenCode',
    'agents.opencodeMcpSaved': 'Saved the LightWorker MCP configuration for OpenCode ({mode})',
    'agents.opencodeMcpCurrent': 'OpenCode already has the {mode} MCP configuration',
    'agents.opencodeMcpRemoved': 'Removed LightWorker MCP from OpenCode',
    'agents.opencodeConfigError': 'Fix the OpenCode configuration file and refresh.',
    'agents.claudeTitle': 'Claude Code native integration',
    'agents.claudeMissing': 'Claude Code CLI not detected',
    'agents.claudeSetupHint': 'Install Claude Code to log in and register the MCP server.',
    'agents.claudeVersion': 'Claude Code version {version}',
    'agents.claudeMcpMode': 'Claude Code MCP mode',
    'agents.installClaudeMcp': 'Connect Claude Code',
    'agents.claudeMcpSaved': 'Saved the LightWorker MCP configuration for Claude Code ({mode}); new sessions pick it up',
    'agents.claudeMcpCurrent': 'Claude Code already has the {mode} MCP configuration',
    'agents.claudeMcpRemoved': 'Removed LightWorker MCP from Claude Code',
    'agents.claudeConfigError': 'Fix the Claude Code .claude.json file and refresh.',
    'agents.claudeMcpStale': 'MCP entry is stale ({mode})',
    'agents.claudeMcpStaleHint': 'The registered LightWorker MCP cannot start. Click Update MCP to repair it:',
    'agents.workbuddyTitle': 'Native WorkBuddy Integration',
    'agents.workbuddyMissing': 'WorkBuddy CLI not detected',
    'agents.workbuddySetupHint': 'Configure MCP now, then trust LightWorker in WorkBuddy and reload MCP.',
    'agents.workbuddyVersion': 'CLI {version} · desktop {app}',
    'agents.workbuddyLocalAuth': 'Local sign-in · {state}',
    'agents.workbuddyNoLogin': 'Local sign-in unavailable',
    'agents.workbuddyMcpMode': 'WorkBuddy MCP mode',
    'agents.installWorkbuddyMcp': 'Connect WorkBuddy',
    'agents.workbuddyMcpSaved': 'Saved the LightWorker MCP configuration for WorkBuddy ({mode}); trust it in WorkBuddy and reload MCP',
    'agents.workbuddyMcpCurrent': 'WorkBuddy already has the {mode} MCP configuration',
    'agents.workbuddyMcpRemoved': 'Removed LightWorker MCP from WorkBuddy',
    'agents.workbuddyConfigError': 'Fix the WorkBuddy mcp.json file and refresh.',
    'agents.dshTitle': 'DeepSeek Harness native integration',
    'agents.dshMissing': 'DSH not detected',
    'agents.dshReady': 'DSH detected',
    'agents.dshInstalled': 'Installed in {profiles}',
    'agents.dshNotInstalled': 'Not installed in DSH',
    'agents.dshBundlePath': 'Plugin bundle folder',
    'agents.dshMcpMode': 'DeepSeek Harness plugin mode',
    'agents.installDshBundle': 'Generate Plugin Bundle',
    'agents.updateDshBundle': 'Update Plugin Bundle',
    'agents.removeDshBundle': 'Remove Plugin Bundle',
    'agents.dshBundleSaved': 'Generated the DSH plugin bundle ({mode})',
    'agents.dshBundleRemoved': 'Removed the generated DSH plugin bundle',
    'agents.dshBundleCurrent': 'The DSH plugin bundle is up to date ({mode})',
    'agents.dshBundleReady': 'Plugin bundle generated ({mode})',
    'agents.dshBundleNotPresent': 'No DSH plugin bundle generated yet',
    'agents.dshInstallSteps': 'Install steps',
    'agents.dshBlocked': 'The bundle is installed in DSH. Remove it on the DeepSeek Harness Plugins page before deleting the generated folder.',
    'agents.copyPath': 'Copy Folder',
    'agents.cliTitle': 'Local Agent CLI Harnesses',
    'agents.ocxTitle': 'OpenCodex OAuth Account Pool',
    'agents.statCli': '{ready} / {total} CLIs ready',
    'agents.statCliAuth': '{n} CLIs signed in',
    'agents.statOcx': '{n} healthy OAuth accounts',
    'agents.statReauth': '{n} needs reauth',
    'agents.agDetected': 'Detected native Antigravity ({kind})',
    'agents.agMissing': 'Antigravity Desktop or agy CLI not found',
    'agents.agMcpOn': 'MCP Connected ({mode})',
    'agents.agMcpOff': 'MCP Not Connected',
    'agents.installAgMcp': 'Connect Antigravity',
    'agents.updateAgMcp': 'Update MCP',
    'agents.removeAgMcp': 'Disconnect MCP',
    'agents.agMcpInstalled': 'Registered LightWorker MCP in Antigravity mcp_config.json',
    'agents.agMcpRemoved': 'Removed LightWorker from Antigravity mcp_config.json',
    'agents.authLoggedIn': 'Signed in',
    'agents.authApiKey': 'API Key',
    'agents.authReauth': 'Needs Reauth',
    'agents.authNotLogged': 'Signed out',
    'agents.authUnknown': 'Unverified',
    'agents.loginBtn': 'OAuth Sign In',
    'agents.reloginBtn': 'Re-sign In',
    'agents.reauthBtn': 'Reauthenticate',
    'agents.deviceBtn': 'Device Code',
    'agents.useBtn': 'Set Active',
    'agents.activeTag': 'Active',
    'agents.copyCmd': 'Copy',
    'agents.loginLaunched': 'Opened local terminal for OAuth sign-in: {cmd}',
    'agents.accountSwitched': 'Switched active {provider} account to {id}',
    'agents.ocxMoreProviders': 'More OAuth providers (click to sign in)',
    'agents.ocxApiKeys': 'Configured API-key providers ({n}, masked)',
    'agents.ocxNotRunning': 'OpenCodex (`ocx`) pool not detected; local CLI harnesses continue using their own OAuth sign-in.',
    'agents.ocxSummary': '{healthy} healthy · {reauth} needs reauth',
    'overview.recent': 'Recent Tasks', 'overview.noApprovals': 'No write tasks awaiting your approval', 'overview.noRecent': 'No tasks yet — launch your first one above',
    'overview.noGateway': 'No gateway configured',
    'board.search': 'Search objective, model, or task ID', 'board.board': 'Board', 'board.list': 'List',
    'board.viewBoard': 'Board view', 'board.viewList': 'List view',
    'board.colTask': 'Task', 'board.colRole': 'Role / Model', 'board.colStatus': 'Status', 'board.colTime': 'Created', 'board.colAction': 'Action',
    'board.empty': 'No tasks yet', 'board.emptySub': 'Head back to Workbench to write a goal, or create a task now.', 'kanban.empty': 'Empty',
    'col.queued': 'Queued', 'col.running': 'Running', 'col.awaiting_approval': 'Approval', 'col.completed': 'Completed', 'col.failed': 'Failed',
    'filter.all': 'All', 'filter.failed': 'Failed',
    'status.queued': 'Queued', 'status.starting': 'Starting', 'status.awaiting_native_dispatch': 'Waiting for Codex subagent', 'status.native_dispatching': 'Spawning Codex subagent', 'status.running': 'Running', 'status.awaiting_approval': 'Needs Approval',
    'status.completed': 'Completed', 'status.failed': 'Failed', 'status.cancelled': 'Cancelled', 'status.blocked': 'Blocked', 'status.orphaned': 'Orphaned',
    'role.plan': 'Planner', 'role.explore': 'Explorer', 'role.execute': 'Executor', 'role.review': 'Reviewer',
    'cache.targetTitle': 'Warm Cache Performance', 'cache.title': 'Cache Cohort Details', 'cache.colPath': 'Gateway / Model', 'cache.colStatus': 'Status', 'cache.colSamples': 'Samples', 'cache.colHit': 'Hit Rate',
    'cache.filterModel': 'Model Scope', 'cache.allModels': 'All Models (Aggregate)',
    'cache.win1h': '1 Hour', 'cache.win24h': '24 Hours', 'cache.win7d': '7 Days',
    'cache.byModelTitle': 'Cache Breakdown by Model', 'cache.byModelMeta': '{n} models observed',
    'cache.colColdWarm': 'Cold / Warm', 'cache.colVerified': 'Verified', 'cache.colTokens': 'Cached / Input Tokens',
    'cache.noModelSamples': 'No cache telemetry recorded in this window yet. Run tasks to track prompt cache hit rates across GPT, Claude, Gemini, DeepSeek, and more.',
    'cache.noSamples': 'No cache samples available', 'cache.insufficient': 'Insufficient samples', 'cache.warm': 'warm', 'cache.cold': 'cold',
    'cache.verified': 'verified', 'cache.unverifiedMark': '— (unverified)', 'cache.warmSamples': '{n} warm samples · {v} verified',
    'cache.achieved': 'Reached {r} target', 'cache.below': 'Below target', 'cache.unverified': 'Route unverified',
    'cache.ofTarget': 'Target {r} · min {n} warm samples', 'cache.cohortOf': 'Cohort {c}',
    'sys.tabEnv': 'Environment', 'sys.tabRouting': 'Models & Profiles', 'sys.tabCache': 'Cache Diagnostics',
    'sys.runtime': 'Runtime Environment', 'sys.budget': 'Concurrency & Cache', 'sys.gateways': 'Gateways', 'sys.models': 'Model Routes', 'sys.profiles': 'Worker Profiles',
    'sys.colName': 'Name', 'sys.colProto': 'Protocol', 'sys.colCaps': 'Capabilities', 'sys.colCred': 'Credential', 'sys.colReach': 'Reachability',
    'sys.colCatalog': 'Catalog', 'sys.catalogCount': 'Catalog {n}', 'sys.allowCount': 'Allowlist {n}', 'sys.routeCount': 'Routes {n}',
    'sys.liveMerged': 'live merged', 'sys.revisionShort': 'rev {r}', 'sys.funnelHint': 'Only allowlisted models with a declared route can be delegated',
    'sys.colModel': 'Model', 'sys.colProvider': 'Provider', 'sys.colBilling': 'Billing', 'sys.colPrimary': 'Primary', 'sys.colFallback': 'Fallback', 'sys.colRoutable': 'Routable',
    'sys.colProfile': 'Profile', 'sys.colDesc': 'Purpose', 'sys.colEffort': 'Effort', 'sys.colGateway': 'Gateway',
    'sys.home': 'State home', 'sys.database': 'State store', 'sys.codex': 'Codex CLI', 'sys.dsh': 'DeepSeek Harness', 'sys.grokBuild': 'Grok Build', 'sys.scheduler': 'Scheduler',
    'sys.zcode': 'ZCode CLI', 'sys.defaultHarness': 'Default harness', 'sys.zcodeProvider': 'ZCode provider plan',
    'sys.zcodeModels': 'models {n}', 'sys.zcodeNoConfig': 'ZCode config not found',
    'sys.concurrency': 'Global concurrency', 'sys.isolated': 'Isolated user config', 'sys.catalog': 'Model catalog',
    'sys.maxSub': 'Root concurrency', 'sys.maxAttempts': 'Max attempts', 'sys.maxRetries': 'Fallback retries', 'sys.maxEscalations': 'Escalations',
    'sys.cacheAffinity': 'Cache affinity', 'sys.cacheWindow': 'Affinity window', 'sys.cacheWarm': 'Warm window', 'sys.cacheTarget': 'Target rate', 'sys.cacheMin': 'Min warm samples',
    'sys.yes': 'Ready', 'sys.no': 'Unavailable', 'sys.none': '—', 'sys.agents': 'Agent CLI Harnesses',
    'dlg.title': 'Create Task', 'dlg.sub': 'Describe your goal and project directory. Routing is handled automatically.',
    'dlg.tabOrch': 'Auto Plan', 'dlg.tabTemplate': 'Templates', 'dlg.tabSingle': 'Single Worker', 'dlg.objective': 'Objective',
    'dlg.objectivePh': 'e.g. Review the login module reliability, split into parallel read-only probes, and summarize evidence.', 'dlg.workspace': 'Workspace', 'dlg.mode': 'Mode',
    'dlg.modeAutoReadonly': 'auto_readonly (recommended)', 'dlg.plannerModel': 'Planner Model', 'dlg.plannerProfile': 'Planner Profile',
    'dlg.gateway': 'Gateway', 'dlg.maxSub': 'Max Subtasks', 'dlg.contextPack': 'Shared Context Pack (optional, up to 32KiB)',
    'dlg.contextPackPh': 'Only stable, reviewed context reused across tasks; never include secrets.', 'dlg.submitOrch': 'Generate Task DAG',
    'dlg.templateHint': 'Pick a collaboration template: fixed DAG or guided planner.',
    'dlg.submitTemplate': 'Run Template', 'toast.templateQueued': 'Template queued: {id}',
    'dlg.singleObjective': 'Task Objective', 'dlg.singleObjectivePh': 'Give the worker a well-bounded, verifiable objective.', 'dlg.kind': 'Role',
    'dlg.workerProfile': 'Worker Profile', 'dlg.model': 'Model', 'dlg.channel': 'Execution Channel', 'dlg.channelNative': 'Codex native subagent bridge',
    'dlg.harness': 'Worker Harness', 'meta.harness': 'Harness',
    'dlg.capabilities': 'Required Capabilities', 'dlg.capabilitiesPh': 'e.g. web_search', 'dlg.effort': 'Reasoning Effort', 'dlg.effortAuto': 'Auto by profile',
    'dlg.timeout': 'Timeout (s)', 'dlg.success': 'Success Criteria', 'dlg.successPh': 'e.g. List file evidence and a reproducible command',
    'dlg.contextPackPh2': 'Workers in the same cohort share identical stable context.', 'dlg.submitSingle': 'Submit Worker',
    'detail.title': 'Task Details', 'detail.tabSummary': 'Summary', 'detail.tabResult': 'Raw JSON', 'detail.tabGovernance': 'Technical', 'detail.tabEvents': 'Timeline',
    'detail.objective': 'Objective', 'detail.route': 'Route Audit', 'detail.governance': 'Budget & Schema', 'detail.result': 'Structured Result', 'detail.events': 'Event Timeline',
    'detail.summaryHead': 'Summary', 'detail.evidenceHead': 'Evidence', 'detail.filesHead': 'Changed Files',
    'detail.testsHead': 'Tests & Checks', 'detail.risksHead': 'Risks', 'detail.followupsHead': 'Follow-ups',
    'detail.errorHead': 'Execution Error',
    'detail.waitingRoute': 'Waiting to schedule…', 'detail.noRoute': 'Legacy task has no route audit data', 'detail.waitingWorker': 'Waiting for worker to finish…', 'detail.noEvents': 'No events yet',
    'meta.model': 'Model', 'meta.provider': 'Provider', 'meta.upstream': 'Upstream', 'meta.gateway': 'Gateway', 'meta.channel': 'Channel',
    'meta.verified': 'Verified', 'meta.fallback': 'Fallback', 'meta.profile': 'Profile', 'meta.session': 'Session',
    'action.approve': 'Approve', 'action.cancel': 'Cancel', 'action.fallback': 'Retry via {gw}', 'action.escalate': 'Escalate to deep model',
    'gw.needHarness': 'No ready harness detected — open System to verify your CLI or gateway setup',
    'gw.needZcode': 'ZCode CLI is unavailable; cannot submit ZCode tasks',
    'gw.needCodexForTask': 'Codex or gateway unavailable; cannot submit Codex tasks',
    'gw.needAgent': 'Selected agent CLI is unavailable',
    'protocol.native': 'Native Responses', 'protocol.translated': 'Responses → Chat translated',
    'opt.autoRoute': 'Auto route (recommended)', 'opt.noProfile': 'Auto profile', 'opt.autoGateway': 'Auto by model (recommended)', 'opt.notRoutable': ' · not routable',
    'palette.ph': 'Search tasks or commands…', 'palette.actions': 'Commands', 'palette.tasks': 'Tasks', 'palette.noResult': 'No matches',
    'palette.newTask': 'New task', 'palette.toggleTheme': 'Toggle Light / Dark appearance', 'palette.goto': 'Go to {view}', 'palette.gotoCache': 'Open Cache Diagnostics',
    'toast.refreshed': 'Refreshed', 'toast.needObjective': 'Please enter both an objective and workspace directory', 'toast.orchQueued': 'Plan queued: {id}',
    'toast.workerQueued': 'Worker queued: {id}', 'toast.approved': 'Write scope approved', 'toast.cancelSent': 'Cancellation requested',
    'toast.fallbackQueued': 'Fallback queued: {id}', 'toast.escalateQueued': 'Escalation queued: {id}', 'toast.purged': 'Cleared {n} historical tasks',
    'toast.langZh': '已切换为中文', 'toast.langEn': 'Switched to English',
    'toast.themeLight': 'Switched to Light appearance', 'toast.themeDark': 'Switched to Dark appearance',
    'confirm.cancel': 'Cancel this task?',
    'confirm.fallback': 'Create a new read-only task using the fallback gateway? The original task is kept.',
    'confirm.escalate': 'Create a new read-only deep Worker attempt? Original task and result are kept.',
    'confirm.purge': 'Clear all finished historical tasks?\n\nWill delete completed, failed, blocked, orphaned, and cancelled tasks with their events and usage records.\nQueued, running, and pending-approval tasks are kept. This cannot be undone.',
    'rel.now': 'just now', 'rel.s': '{n}s ago', 'rel.m': '{n}m ago', 'rel.h': '{n}h ago', 'rel.d': '{n}d ago',
  },
};

function t(key, vars) {
  let s = I18N[state.lang][key] ?? I18N.zh[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, v);
  return s;
}

function applyTheme(theme, { notify = false, persist = true } = {}) {
  state.theme = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', state.theme);
  const meta = $('#theme-color-meta');
  if (meta) meta.setAttribute('content', state.theme === 'dark' ? '#0b0b0d' : '#f5f5f7');
  $$('.theme-btn').forEach((btn) => btn.classList.toggle('active', btn.dataset.themeChoice === state.theme));
  if (persist) localStorage.setItem('lw-theme', state.theme);
  if (notify) toast(t(state.theme === 'dark' ? 'toast.themeDark' : 'toast.themeLight'));
}

function applyI18n() {
  document.documentElement.lang = state.lang === 'zh' ? 'zh-CN' : 'en';
  $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $$('[data-i18n-ph]').forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
  $$('[data-i18n-title]').forEach((el) => { el.title = t(el.dataset.i18nTitle); });
  $$('[data-i18n-aria]').forEach((el) => { el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
  $$('.lang-btn').forEach((btn) => btn.classList.toggle('active', btn.dataset.lang === state.lang));
  KANBAN_COLUMNS.forEach((col) => { col.label = t(col.labelKey); });
  renderViewTitle();
}

/* ================= utilities ================= */
function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
}

function applyMeters(root) {
  if (!root) return;
  root.querySelectorAll('[data-bar-pct]').forEach((el) => {
    const pct = Math.max(0, Math.min(100, Number(el.dataset.barPct) || 0));
    el.style.width = `${pct}%`;
  });
  root.querySelectorAll('[data-tick-pct]').forEach((el) => {
    const pct = Math.max(0, Math.min(100, Number(el.dataset.tickPct) || 0));
    el.style.left = `${pct}%`;
  });
}

function fmtAbs(value) {
  if (!value) return '—';
  return new Intl.DateTimeFormat(state.lang === 'zh' ? 'zh-CN' : 'en-US', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).format(new Date(value));
}

function relTime(value) {
  if (!value) return '—';
  const seconds = Math.max(0, (Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 8) return t('rel.now');
  if (seconds < 60) return t('rel.s', { n: Math.floor(seconds) });
  if (seconds < 3600) return t('rel.m', { n: Math.floor(seconds / 60) });
  if (seconds < 86400) return t('rel.h', { n: Math.floor(seconds / 3600) });
  return t('rel.d', { n: Math.floor(seconds / 86400) });
}

function roleLabel(kind) { const k = `role.${kind}`; return I18N[state.lang][k] ?? kind; }
function statusLabel(status) { const k = `status.${status}`; return I18N[state.lang][k] ?? status; }
function shortId(id) { return String(id ?? '').slice(0, 10); }
function pathBase(path) {
  const clean = String(path || '').replace(/[\\/]+$/, '');
  const parts = clean.split(/[\\/]/);
  return parts[parts.length - 1] || clean;
}

function prettyJson(value, fallbackText) {
  if (value == null) return escapeHtml(fallbackText || 'null');
  const raw = JSON.stringify(value, null, 2) ?? String(fallbackText ?? '');
  return raw.replace(/("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g, (m, str, colon, bool, num) => {
    if (str) return `<span class="${colon ? 'j-key' : 'j-str'}">${escapeHtml(str)}</span>${colon || ''}`;
    if (bool) return `<span class="j-bool">${bool}</span>`;
    if (num) return `<span class="j-num">${num}</span>`;
    return escapeHtml(m);
  });
}

function toast(message, error = false) {
  const node = $('#toast');
  node.textContent = message;
  node.className = `toast show${error ? ' error' : ''}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { node.className = 'toast'; }, 3400);
}

async function api(path, options = {}) {
  const headers = { Accept: 'application/json', ...(options.headers || {}) };
  if (options.body) headers['Content-Type'] = 'application/json';
  if ((options.method || 'GET') !== 'GET') headers['X-LightWorker-Token'] = token;
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({ error: `HTTP ${response.status}` }));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

/* ================= workspace memory ================= */
const WORKSPACE_INPUT_IDS = [
  'quick-workspace',
  'orchestrate-workspace',
  'template-workspace',
  'single-workspace',
  'pattern-workspace',
];

function rememberWorkspace(path) {
  const clean = String(path || '').trim();
  if (!clean) return;
  const next = [clean, ...state.recentWorkspaces.filter((x) => x !== clean)].slice(0, 6);
  state.recentWorkspaces = next;
  localStorage.setItem('lw-workspaces', JSON.stringify(next));
  syncWorkspaceSuggestions(clean);
}

function seedWorkspacesFromTasks() {
  let changed = false;
  for (const task of state.tasks) {
    const ws = String(task.workspace || '').trim();
    if (ws && !state.recentWorkspaces.includes(ws) && state.recentWorkspaces.length < 6) {
      state.recentWorkspaces.push(ws);
      changed = true;
    }
  }
  if (changed) localStorage.setItem('lw-workspaces', JSON.stringify(state.recentWorkspaces));
  syncWorkspaceSuggestions();
}

function syncWorkspaceSuggestions(preferValue = null) {
  const list = $('#workspace-history-list');
  if (list) {
    list.innerHTML = state.recentWorkspaces
      .map((ws) => `<option value="${escapeHtml(ws)}"></option>`)
      .join('');
  }
  const latest = preferValue || state.recentWorkspaces[0] || '';
  if (latest) {
    for (const id of WORKSPACE_INPUT_IDS) {
      const input = $(`#${id}`);
      if (input && (!input.value.trim() || preferValue)) {
        if (!input.value.trim()) input.value = latest;
      }
    }
  }
  renderRecentWorkspaceChips();
}

function renderRecentWorkspaceChips() {
  const box = $('#recent-workspaces');
  if (!box) return;
  if (!state.recentWorkspaces.length) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  const current = ($('#quick-workspace')?.value || '').trim();
  box.hidden = false;
  box.innerHTML = `<span class="recent-ws-label">${escapeHtml(t('composer.recentWs'))}</span>` +
    state.recentWorkspaces.slice(0, 4).map((ws) => `
      <button type="button" class="ws-chip ${ws === current ? 'active' : ''}" data-pick-ws="${escapeHtml(ws)}" title="${escapeHtml(ws)}">${escapeHtml(pathBase(ws))}</button>
    `).join('');
}

function applyWorkspaceValue(ws) {
  for (const id of WORKSPACE_INPUT_IDS) {
    const input = $(`#${id}`);
    if (input) input.value = ws;
  }
  renderRecentWorkspaceChips();
}

/* ================= router ================= */
const VIEWS = {
  overview: { title: 'view.overview', sub: 'viewSub.overview' },
  tasks: { title: 'view.tasks', sub: 'viewSub.tasks' },
  patterns: { title: 'view.patterns', sub: 'viewSub.patterns' },
  agents: { title: 'view.agents', sub: 'viewSub.agents' },
  system: { title: 'view.system', sub: 'viewSub.system' },
};
const PATTERN_CATEGORIES = ['all', 'hierarchical', 'parallel', 'sequential', 'iterative', 'collaborative'];

function route() {
  const hash = location.hash.replace(/^#\/?/, '').split('?')[0];
  if (hash === 'cachelab') {
    state.sysTab = 'cache';
    return 'system';
  }
  return VIEWS[hash] ? hash : 'overview';
}

function renderViewTitle() {
  const view = state.view;
  $('#view-title').textContent = t(VIEWS[view].title);
  $('#view-subtitle').textContent = t(VIEWS[view].sub);
}

function applySysTab(tabName) {
  state.sysTab = ['environment', 'routing', 'cache'].includes(tabName) ? tabName : 'environment';
  $$('.sys-tab').forEach((btn) => btn.classList.toggle('active', btn.dataset.systab === state.sysTab));
  $$('.sys-pane').forEach((pane) => { pane.hidden = pane.dataset.syspane !== state.sysTab; });
  if (state.sysTab === 'cache') renderCacheLab();
  else renderSystem();
}

function applyRoute() {
  state.view = route();
  $$('.view').forEach((p) => { p.hidden = p.dataset.viewPanel !== state.view; });
  $$('.nav-link').forEach((a) => a.classList.toggle('active', a.dataset.route === state.view));
  renderViewTitle();
  renderCurrentView();
}

function renderCurrentView() {
  if (state.view === 'overview') renderOverview();
  else if (state.view === 'tasks') renderTasks();
  else if (state.view === 'patterns') renderPatterns();
  else if (state.view === 'agents') {
    renderAgents();
    if (!state.auth && !state.authLoading) fetchAuthStatus(false);
  } else if (state.view === 'system') applySysTab(state.sysTab);
}

/* ================= patterns ================= */
function topologyGlyph(id) {
  const stroke = 'currentColor';
  const fill = 'currentColor';
  const nodes = (points) => points.map(([x, y, r = 5]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" opacity=".9"/>`).join('');
  const lines = (segs) => segs.map(([x1, y1, x2, y2]) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" stroke-width="1.8" stroke-linecap="round" opacity=".45"/>`).join('');
  const kind = {
    magentic_planner: 'tree',
    mass_guided: 'tree',
    supervisor_specialists: 'tree',
    google_adk_graph: 'fan',
    blackboard_probes: 'fan',
    debate_council: 'council',
    sequential_pipeline: 'chain',
    generate_review: 'pair',
    iterative_refine: 'loop',
    paper_orchestra: 'diamond',
  }[id] || 'fan';
  let body = '';
  if (kind === 'tree') {
    body = `${lines([[60, 18, 28, 48], [60, 18, 60, 48], [60, 18, 92, 48]])}${nodes([[60, 18, 6], [28, 48], [60, 48], [92, 48]])}`;
  } else if (kind === 'fan') {
    body = `${lines([[24, 22, 60, 54], [60, 22, 60, 54], [96, 22, 60, 54]])}${nodes([[24, 22], [60, 22], [96, 22], [60, 54, 6]])}`;
  } else if (kind === 'council') {
    body = `${lines([[24, 24, 60, 54], [60, 24, 60, 54], [96, 24, 60, 54]])}${nodes([[24, 24], [60, 24], [96, 24], [60, 54, 6.5]])}<rect x="48" y="46" width="24" height="16" rx="4" fill="${fill}" opacity=".18"/>`;
  } else if (kind === 'pair') {
    body = `${lines([[34, 36, 86, 36]])}${nodes([[34, 36, 6], [86, 36, 6]])}`;
  } else if (kind === 'loop') {
    body = `<path d="M34 40c0-14 16-22 32-18s24 18 16 30-28 14-40 4" fill="none" stroke="${stroke}" stroke-width="1.8" opacity=".48"/><path d="M78 52l8-2-2 8" fill="none" stroke="${stroke}" stroke-width="1.8" stroke-linecap="round" opacity=".68"/>${nodes([[34, 40], [66, 24], [86, 48]])}`;
  } else if (kind === 'diamond') {
    body = `${lines([[18, 36, 46, 20], [18, 36, 46, 52], [46, 20, 74, 36], [46, 52, 74, 36], [74, 36, 102, 36]])}${nodes([[18, 36, 5.5], [46, 20, 4.8], [46, 52, 4.8], [74, 36, 5.5], [102, 36, 5.5]])}`;
  } else {
    body = `${lines([[24, 36, 50, 36], [50, 36, 74, 36], [74, 36, 98, 36]])}${nodes([[24, 36], [50, 36], [74, 36], [98, 36]])}`;
  }
  return `<svg viewBox="0 0 120 72" aria-hidden="true">${body}</svg>`;
}

function templateById(id) {
  return (state.templates || []).find((row) => row.id === id) || null;
}

function patternTagline(id) {
  return (PATTERN_TAGLINES[state.lang] && PATTERN_TAGLINES[state.lang][id]) || '';
}

function modeLabel(mode) {
  return t(mode === 'guided_plan' ? 'patterns.mode.guided_plan' : 'patterns.mode.fixed_dag');
}

function categoryLabel(category) {
  const key = `patterns.cat.${category}`;
  return I18N[state.lang][key] ? t(key) : category;
}

function renderPatternFilters(container, active, onSelect) {
  if (!container) return;
  container.innerHTML = PATTERN_CATEGORIES.map((cat) => (
    `<button type="button" class="${cat === active ? 'active' : ''}" data-pattern-cat="${cat}">${escapeHtml(t(`patterns.cat.${cat}`))}</button>`
  )).join('');
  container.querySelectorAll('[data-pattern-cat]').forEach((btn) => {
    btn.addEventListener('click', () => onSelect(btn.dataset.patternCat));
  });
}

function renderPatternCards(container, selectedId, category) {
  if (!container) return;
  const rows = (state.templates || []).filter((row) => category === 'all' || row.category === category);
  container.innerHTML = rows.map((row) => {
    const tagline = patternTagline(row.id);
    return `
      <button type="button" class="pattern-card ${row.id === selectedId ? 'selected' : ''}" role="option" aria-selected="${row.id === selectedId}" data-template-id="${escapeHtml(row.id)}">
        <div class="topo-glyph">${topologyGlyph(row.id)}</div>
        <div class="pattern-card-top">
          <span class="tag ${row.mode === 'guided_plan' ? 'mode-guided' : 'mode-fixed'}">${escapeHtml(modeLabel(row.mode))}</span>
          <span class="tag">${escapeHtml(categoryLabel(row.category))}</span>
        </div>
        <h3>${escapeHtml(row.name)}</h3>
        ${tagline ? `<span class="pattern-tagline">${escapeHtml(tagline)}</span>` : ''}
        <p>${escapeHtml(row.description)}</p>
      </button>
    `;
  }).join('') || `<div class="empty"><p>${escapeHtml(t('patterns.pickSub'))}</p></div>`;
}

function markSelectedPatternCards() {
  for (const root of [$('#pattern-gallery'), $('#dlg-pattern-gallery')]) {
    root?.querySelectorAll('[data-template-id]').forEach((btn) => {
      const selected = btn.dataset.templateId === state.selectedTemplateId;
      btn.classList.toggle('selected', selected);
      btn.setAttribute('aria-selected', selected ? 'true' : 'false');
    });
  }
}

function syncTemplateSelection(id, { persist = true } = {}) {
  if (!id) return;
  state.selectedTemplateId = id;
  if (persist) localStorage.setItem('lw-template', id);
  const hidden = $('#template-id');
  if (hidden) hidden.value = id;
  const row = templateById(id);
  const hint = $('#template-hint');
  if (hint) {
    const tagline = row ? patternTagline(row.id) : '';
    hint.textContent = row ? (tagline ? `${tagline} — ${row.when_to_use}` : `${row.description} · ${row.when_to_use}`) : t('dlg.templateHint');
  }
  markSelectedPatternCards();
  updatePatternInspector();
}

function updatePatternInspector() {
  const empty = $('#pattern-inspector-empty');
  const body = $('#pattern-inspector-body');
  if (!empty || !body) return;
  const row = templateById(state.selectedTemplateId);
  if (!row) {
    empty.hidden = false;
    body.hidden = true;
    return;
  }
  empty.hidden = true;
  body.hidden = false;
  $('#pattern-detail-glyph').innerHTML = topologyGlyph(row.id);
  $('#pattern-detail-mode').textContent = modeLabel(row.mode);
  $('#pattern-detail-mode').className = `tag ${row.mode === 'guided_plan' ? 'mode-guided' : 'mode-fixed'}`;
  $('#pattern-detail-category').textContent = categoryLabel(row.category);
  $('#pattern-detail-name').textContent = row.name;
  const tagline = patternTagline(row.id);
  $('#pattern-detail-desc').textContent = tagline ? `${tagline}。${row.description}` : row.description;
  $('#pattern-detail-when').textContent = row.when_to_use || '—';
  $('#pattern-detail-avoid').textContent = row.avoid_when || '—';
  $('#pattern-detail-sources').textContent = (row.sources || []).join(' · ') || '—';
  if (row.default_mode) $('#pattern-mode').value = row.default_mode;
  if (row.max_tasks) $('#pattern-max').value = row.max_tasks;
}

async function ensureTemplates() {
  if (state.templates) return state.templates;
  try {
    const payload = await api('/api/templates');
    state.templates = payload.templates || [];
  } catch (_error) {
    state.templates = [];
  }
  return state.templates;
}

async function renderPatterns() {
  await ensureTemplates();
  renderPatternFilters($('#pattern-filters'), state.templateCategory, (cat) => {
    state.templateCategory = cat;
    renderPatterns();
  });
  renderPatternCards($('#pattern-gallery'), state.selectedTemplateId, state.templateCategory);
  updatePatternInspector();
  $('#pattern-gallery')?.querySelectorAll('[data-template-id]').forEach((btn) => {
    btn.addEventListener('click', () => syncTemplateSelection(btn.dataset.templateId));
  });
}

/* ================= health & readiness ================= */
function gwOk(g) { return Boolean(g && g.enabled && g.api_reachable && g.credential_configured); }
function codexOk() { return Boolean(state.doctor?.codex_path) && (state.doctor?.gateways || []).some((g) => gwOk(g)); }
function zcodeOk() { return Boolean(state.doctor?.zcode_available); }
function harnessRows() { return state.doctor?.harnesses || []; }
function harnessInfo(name) { return harnessRows().find((item) => item.name === name) || null; }
function harnessAvailable(name) {
  if (name === 'codex') return codexOk();
  if (name === 'zcode') return zcodeOk();
  const row = harnessInfo(name);
  return Boolean(row && row.enabled && row.available);
}
function readyHarnesses() {
  const names = [];
  if (codexOk()) names.push('Codex');
  if (zcodeOk()) names.push('ZCode');
  for (const row of harnessRows()) {
    if (row.name === 'codex' || row.name === 'zcode') continue;
    if (row.enabled && row.available) names.push(row.name);
  }
  return names;
}
function preferredAvailableHarness() {
  const configured = state.doctor?.worker_harness;
  if (configured && harnessAvailable(configured)) return configured;
  if (codexOk()) return 'codex';
  if (zcodeOk()) return 'zcode';
  const row = harnessRows().find((r) => r.enabled && r.available);
  return row ? row.name : (configured || 'codex');
}
function anyHarnessOk() { return readyHarnesses().length > 0; }

function counts() {
  const c = Object.fromEntries(
    ['queued', 'starting', 'awaiting_native_dispatch', 'native_dispatching', 'running', 'awaiting_approval', 'completed', 'failed', 'blocked', 'cancelled', 'orphaned']
      .map((k) => [k, state.tasks.filter((x) => x.status === k).length]),
  );
  c.active = c.running + c.starting + c.awaiting_native_dispatch + c.native_dispatching;
  c.finished = c.completed + c.failed + c.blocked + c.cancelled + c.orphaned;
  c.problem = c.failed + c.blocked + c.orphaned;
  return c;
}

function updateMetrics() {
  const c = counts();
  const cap = state.doctor?.max_concurrency ?? 3;
  const ready = readyHarnesses();

  const activeEl = $('#kpi-active');
  if (activeEl) {
    activeEl.querySelector('strong').textContent = c.active;
    activeEl.querySelector('small').textContent = t('metrics.capacity', { n: cap });
  }
  const approvalEl = $('#kpi-approval');
  if (approvalEl) {
    approvalEl.classList.toggle('hot', c.awaiting_approval > 0);
    approvalEl.querySelector('strong').textContent = c.awaiting_approval;
    approvalEl.querySelector('small').textContent = t('metrics.approvalSub');
  }
  const totalEl = $('#kpi-total');
  if (totalEl) {
    totalEl.querySelector('strong').textContent = state.tasks.length;
    totalEl.querySelector('small').textContent = c.finished
      ? t('metrics.rateSummary', { r: `${Math.round((c.completed / c.finished) * 100)}%` })
      : t('metrics.totalSub');
  }
  const readyEl = $('#kpi-harnesses');
  if (readyEl) {
    readyEl.querySelector('strong').textContent = ready.length;
    readyEl.querySelector('small').textContent = ready.length
      ? ready.slice(0, 3).join(' · ')
      : t('metrics.readyNone');
  }
  const navCount = $('#nav-task-count');
  const badge = c.awaiting_approval > 0 ? c.awaiting_approval : c.active;
  navCount.hidden = badge === 0;
  navCount.textContent = badge;
  navCount.classList.toggle('alert', c.awaiting_approval > 0);
}

function updateHealth() {
  const schedulerCard = $('#scheduler-card');
  const active = state.doctor?.scheduler_role === 'active';
  schedulerCard.classList.toggle('is-active', active);
  $('#scheduler-role').textContent = active ? t('health.schedulerActive') : t('health.schedulerIdle');
  $('#scheduler-sync').textContent = state.lastSync ? `${t('top.refresh')} · ${relTime(state.lastSync)}` : t('top.waiting');

  const ready = readyHarnesses();
  const envPill = $('#composer-env-pill');
  if (envPill) {
    envPill.className = `env-pill ${ready.length ? 'ok' : 'warn'}`;
    envPill.innerHTML = `<i></i>${escapeHtml(
      ready.length ? t('composer.envReady', { list: ready.slice(0, 3).join(' / ') }) : t('composer.envMissing'),
    )}`;
  }

  const banner = $('#readiness-banner');
  if (banner && state.doctor) {
    if (!ready.length) {
      banner.hidden = false;
      banner.className = 'readiness-banner warn';
      banner.innerHTML = `
        <div class="readiness-copy">
          <strong>${escapeHtml(t('ready.missingTitle'))}</strong>
          <p>${escapeHtml(t('ready.missingBody'))}</p>
          <div class="readiness-cmd">
            <code>python -m lightworker init &amp;&amp; python -m lightworker doctor</code>
            <button type="button" class="row-action" data-copy-init>${escapeHtml(t('ready.copyCmd'))}</button>
          </div>
        </div>
        <div class="readiness-pills">
          <a class="card-link" href="#/system">${escapeHtml(t('ready.viewSystem'))}</a>
        </div>
      `;
    } else {
      banner.hidden = true;
      banner.innerHTML = '';
    }
  }
  if (typeof syncHarnessFields === 'function') syncHarnessFields();
}

/* ================= overview (workbench) ================= */
function taskSummaryPreview(task) {
  if (task.result && typeof task.result === 'object' && task.result.summary) {
    return String(task.result.summary);
  }
  return `${task.profile || roleLabel(task.kind)} · ${task.model}`;
}

function renderOverview() {
  const approvals = state.tasks.filter((x) => x.status === 'awaiting_approval');
  const countChip = $('#approval-count-chip');
  countChip.textContent = approvals.length;
  countChip.classList.toggle('hot', approvals.length > 0);
  $('#overview-approvals').innerHTML = approvals.map((task) => `<div class="approval-item">
    <span class="mini-avatar ${escapeHtml(task.kind)}">${escapeHtml((task.profile || roleLabel(task.kind)).slice(0, 1).toUpperCase())}</span>
    <div class="obj">
      <strong title="${escapeHtml(task.objective)}">${escapeHtml(task.objective)}</strong>
      <small>${escapeHtml(pathBase(task.workspace || ''))}${task.workspace ? ' · ' : ''}${escapeHtml(task.model)} · ${escapeHtml(shortId(task.id))}</small>
    </div>
    <div class="actions">
      <button type="button" class="btn approve pill" data-approve="${escapeHtml(task.id)}" data-approval-id="${escapeHtml(task.approval_id || '')}" data-scope-digest="${escapeHtml(task.approval_scope_digest || '')}">${t('action.approve')}</button>
      <button type="button" class="btn danger pill" data-cancel="${escapeHtml(task.id)}">${t('action.cancel')}</button>
    </div>
  </div>`).join('') || `<p class="pempty">${t('overview.noApprovals')}</p>`;

  const recent = state.tasks.slice().sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 8);
  $('#overview-recent').innerHTML = recent.map((task) => `<div class="recent-item" data-open-task="${escapeHtml(task.id)}" role="button" tabindex="0">
    <span class="mini-avatar ${escapeHtml(task.kind)}">${escapeHtml((task.profile || roleLabel(task.kind)).slice(0, 1).toUpperCase())}</span>
    <div class="obj">
      <strong>${escapeHtml(task.objective)}</strong>
      <small>${escapeHtml(taskSummaryPreview(task))}</small>
    </div>
    <span class="status ${escapeHtml(task.status)}">${escapeHtml(statusLabel(task.status))}</span>
    <time title="${escapeHtml(fmtAbs(task.created_at))}">${escapeHtml(relTime(task.created_at))}</time>
  </div>`).join('') || `<p class="pempty">${t('overview.noRecent')}</p>`;

  renderOverviewRuns();
}

function renderOverviewRuns() {
  const card = $('#overview-runs-card');
  const box = $('#overview-runs');
  const chip = $('#runs-count-chip');
  if (!card || !box) return;
  if (!state.runs.length) {
    card.hidden = true;
    box.innerHTML = '';
    return;
  }
  card.hidden = false;
  if (chip) chip.textContent = state.runs.length;
  box.innerHTML = state.runs.slice(0, 6).map((run) => {
    const detail = state.runDetails[run.run_id];
    const workers = detail?.workers || [];
    const msgs = (detail?.messages || []).slice(-4);
    const counts = run.counts || {};
    return `<article class="run-item">
      <div class="run-item-head">
        <strong>${escapeHtml(run.objective)}</strong>
        <span class="status ${run.status === 'completed' ? 'completed' : 'running'}">${escapeHtml(run.status)}</span>
      </div>
      <div class="run-item-meta">
        <span class="mono-cell">${escapeHtml(run.run_id)}</span>
        <span>·</span>
        <span>${escapeHtml(pathBase(run.workspace || ''))}</span>
        <span>·</span>
        <span>${escapeHtml(counts.completed || 0)}/${escapeHtml(counts.total || 0)}</span>
        <span>·</span>
        <time title="${escapeHtml(fmtAbs(run.updated_at))}">${escapeHtml(relTime(run.updated_at))}</time>
      </div>
      ${workers.length ? `<div class="run-workers-row">${workers.map((w) => `
        <button type="button" class="run-worker-chip" data-open-task="${escapeHtml(w.task_id)}">
          <span>${escapeHtml(w.title || shortId(w.task_id))}</span>
          <span class="status ${escapeHtml(w.status)}">${escapeHtml(statusLabel(w.status))}</span>
        </button>
      `).join('')}</div>` : ''}
      ${msgs.length ? `<div class="run-inbox">${msgs.map((m) => `
        <div class="run-msg"><b>[${escapeHtml(m.type)}]</b>${escapeHtml(m.body)}</div>
      `).join('')}</div>` : ''}
      <div class="run-note-form">
        <input type="text" data-run-note-input="${escapeHtml(run.run_id)}" placeholder="${escapeHtml(t('overview.runNotePh'))}">
        <button type="button" class="btn subtle pill" data-send-run-note="${escapeHtml(run.run_id)}">${escapeHtml(t('overview.runNoteSend'))}</button>
      </div>
    </article>`;
  }).join('');
}

/* ================= tasks ================= */
const KANBAN_COLUMNS = [
  { key: 'queued', labelKey: 'col.queued', match: ['queued'] },
  { key: 'running', labelKey: 'col.running', match: ['running', 'starting', 'awaiting_native_dispatch', 'native_dispatching'] },
  { key: 'awaiting_approval', labelKey: 'col.awaiting_approval', match: ['awaiting_approval'] },
  { key: 'completed', labelKey: 'col.completed', match: ['completed'] },
  { key: 'failed', labelKey: 'col.failed', match: ['failed', 'blocked', 'orphaned', 'cancelled'] },
];
const FILTERS = [
  { key: '', labelKey: 'filter.all', match: null },
  { key: 'running', labelKey: 'col.running', match: ['running', 'starting', 'awaiting_native_dispatch', 'native_dispatching'] },
  { key: 'queued', labelKey: 'col.queued', match: ['queued'] },
  { key: 'awaiting_approval', labelKey: 'col.awaiting_approval', match: ['awaiting_approval'] },
  { key: 'completed', labelKey: 'col.completed', match: ['completed'] },
  { key: 'failed', labelKey: 'filter.failed', match: ['failed', 'blocked', 'orphaned', 'cancelled'] },
];

function filteredTasks() {
  const query = state.search.toLowerCase();
  const filter = FILTERS.find((f) => f.key === state.status) || FILTERS[0];
  return state.tasks.filter((task) => {
    const statusMatch = !filter.match || filter.match.includes(task.status);
    const text = `${task.id} ${task.objective} ${task.profile || ''} ${task.model} ${task.upstream_model || ''} ${task.gateway || ''} ${task.kind}`.toLowerCase();
    return statusMatch && (!query || text.includes(query));
  });
}

function renderFilterChips() {
  $('#filter-chips').innerHTML = FILTERS.map((f) => {
    const n = !f.match ? state.tasks.length : state.tasks.filter((task) => f.match.includes(task.status)).length;
    return `<button type="button" class="fchip ${state.status === f.key ? 'active' : ''}" data-status="${escapeHtml(f.key)}">${escapeHtml(t(f.labelKey))}<b>${n}</b></button>`;
  }).join('');
}

function taskCard(task) {
  return `<article class="kcard" data-open-task="${escapeHtml(task.id)}" tabindex="0" role="button" title="${escapeHtml(task.objective)}">
    <div class="kcard-top">
      <span class="mini-avatar ${escapeHtml(task.kind)}">${escapeHtml((task.profile || roleLabel(task.kind)).slice(0, 1).toUpperCase())}</span>
      <div class="kcard-who"><strong>${escapeHtml(task.profile || roleLabel(task.kind))}</strong><small>${escapeHtml(task.model)} · ${escapeHtml(task.gateway || 'legacy')}</small></div>
    </div>
    <p class="kcard-obj">${escapeHtml(task.objective)}</p>
    <div class="kcard-foot"><span class="status ${escapeHtml(task.status)}">${escapeHtml(statusLabel(task.status))}</span><time title="${escapeHtml(fmtAbs(task.created_at))}">${escapeHtml(relTime(task.created_at))}</time></div>
  </article>`;
}

function renderTasks() {
  if (state.view !== 'tasks') return;
  renderFilterChips();
  const tasks = filteredTasks();
  const board = state.boardList === 'board';
  $('#kanban-board').hidden = !board || tasks.length === 0;
  $('#list-card').hidden = board || tasks.length === 0;
  $('#empty-state').hidden = tasks.length > 0;
  if (!tasks.length) return;
  if (board) {
    $('#kanban-board').innerHTML = KANBAN_COLUMNS.map((col) => {
      const items = tasks.filter((task) => col.match.includes(task.status));
      return `<section class="kcol" data-col="${escapeHtml(col.key)}">
        <header class="kcol-head"><span class="kdot"></span><span>${escapeHtml(t(col.labelKey))}</span><b>${items.length}</b></header>
        <div class="kcards">${items.map(taskCard).join('') || `<div class="kempty">${t('kanban.empty')}</div>`}</div>
      </section>`;
    }).join('');
  } else {
    $('#task-body').innerHTML = tasks.map((task) => `<tr data-task-id="${escapeHtml(task.id)}">
      <td class="task-name"><strong title="${escapeHtml(task.objective)}">${escapeHtml(task.objective)}</strong><small>${escapeHtml(task.id)}</small></td>
      <td class="model-cell"><span>${escapeHtml(task.profile || roleLabel(task.kind))}</span><small>${escapeHtml(task.model)} · ${escapeHtml(task.gateway || 'legacy')}</small></td>
      <td><span class="status ${escapeHtml(task.status)}">${escapeHtml(statusLabel(task.status))}</span></td>
      <td><span title="${escapeHtml(fmtAbs(task.created_at))}">${escapeHtml(relTime(task.created_at))}</span></td>
      <td><button type="button" class="row-action" data-open-task="${escapeHtml(task.id)}">${t('common.view')}</button></td>
    </tr>`).join('');
  }
}

/* ================= model provider grouping helper ================= */
function modelProviderGroup(model) {
  const m = String(model || '');
  if (m.startsWith('gpt-') || m.startsWith('o1') || m.startsWith('o3') || m.startsWith('o4') || m.startsWith('codex')) return 'OpenAI GPT';
  if (m.startsWith('google-antigravity/')) return 'Google Antigravity';
  if (m.startsWith('github-copilot/')) return 'GitHub Copilot';
  if (m.startsWith('deepseek/')) return 'DeepSeek';
  if (m.startsWith('kimi/')) return 'Kimi';
  if (m.startsWith('xai/')) return 'xAI Grok';
  if (m.startsWith('zai/')) return 'Z.AI GLM';
  if (m.startsWith('qwen-cloud/') || m.startsWith('qwen')) return 'Qwen';
  if (m.startsWith('cursor/')) return 'Cursor';
  if (m.startsWith('combo/')) return 'Combo';
  if (m.startsWith('openrouter/')) return 'OpenRouter';
  if (m.startsWith('workbuddy/') || m.startsWith('workbuddy-image/')) return 'WorkBuddy';
  return state.lang === 'zh' ? '其他' : 'Other';
}

function groupModels(models) {
  const order = [
    'OpenAI GPT', 'Google Antigravity', 'GitHub Copilot', 'DeepSeek',
    'Kimi', 'xAI Grok', 'Z.AI GLM', 'Qwen', 'Cursor', 'Combo', 'OpenRouter', 'WorkBuddy',
  ];
  const map = new Map();
  for (const model of models || []) {
    const grp = modelProviderGroup(model);
    if (!map.has(grp)) map.set(grp, []);
    map.get(grp).push(model);
  }
  const result = [];
  for (const name of order) {
    if (map.has(name)) {
      result.push([name, map.get(name)]);
      map.delete(name);
    }
  }
  for (const [name, list] of map.entries()) result.push([name, list]);
  return result;
}

function effectiveModelsList(d = state.doctor) {
  return d?.effective_allowed_models || d?.allowed_models || [];
}

function fmtTokenNum(n) {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}K`;
  return String(v);
}

/* ================= agents & OAuth login view ================= */
function updateAuthNavBadge() {
  const badge = $('#nav-auth-badge');
  if (!badge) return;
  const n = state.auth?.summary?.ocx_reauth_needed || 0;
  badge.hidden = n <= 0;
  badge.textContent = String(n);
}

const authRefreshButtons = $$('[data-auth-refresh]');
let authRequestId = 0;

async function fetchAuthStatus(force = false, { notify = false } = {}) {
  if (state.authLoading && !force) return;
  const requestId = ++authRequestId;
  const previousCodex = state.doctor?.codex;
  state.authLoading = true;
  authRefreshButtons.forEach((btn) => { btn.disabled = true; });
  if (state.view === 'agents' && !state.auth) renderAgents();
  try {
    const qs = force ? '?refresh=1' : '';
    const data = await api(`/api/auth/status${qs}`);
    if (requestId !== authRequestId) return;
    if (!data || data.error) throw new Error(data?.error || t('agents.authUnavailable'));
    // Apply a forced read immediately unless a newer poll arrived or Doctor still reports an error.
    if (force && data.codex && previousCodex && previousCodex === state.doctor?.codex && previousCodex.config_error == null) {
      state.doctor.codex = { ...previousCodex, ...data.codex };
    }
    state.auth = data;
    state.authFailed = false;
    updateAuthNavBadge();
    if (state.view === 'system') renderSystem();
    if (notify) toast(t('toast.refreshed'));
  } catch (error) {
    if (requestId !== authRequestId) return;
    state.authFailed = true;
    if (notify) toast(error.message, true);
  } finally {
    if (requestId === authRequestId) {
      state.authLoading = false;
      authRefreshButtons.forEach((btn) => { btn.disabled = false; });
      if (state.view === 'agents') renderAgents();
    }
  }
}

function authBadgeInfo(auth) {
  const st = auth?.state || 'unknown';
  if (st === 'logged_in') return { cls: 'ok', text: t('agents.authLoggedIn') };
  if (st === 'api_key') return { cls: 'ok', text: t('agents.authApiKey') };
  if (st === 'needs_reauth') return { cls: 'warn', text: t('agents.authReauth') };
  if (st === 'not_logged_in') return { cls: 'muted', text: t('agents.authNotLogged') };
  return { cls: 'muted', text: t('agents.authUnknown') };
}

function cliLoginButtonInfo(auth) {
  if (auth?.needs_reauth) return { cls: 'btn warn-soft xs', text: t('agents.reauthBtn') };
  if (auth?.logged_in) return { cls: 'btn subtle xs', text: t('agents.reloginBtn') };
  return { cls: 'btn primary xs', text: t('agents.loginBtn') };
}

function codexMcpState() {
  // Doctor polls more often than the cached login status. Either source can flag a broken file.
  const codex = { ...state.auth?.codex, ...state.doctor?.codex };
  const error = codex.config_error ?? state.auth?.codex?.config_error ?? null;
  const known = typeof codex.mcp_configured === 'boolean';
  const writable = known && error === null && !state.codexMcpBusy;
  const current = codex.mcp_configured && codex.mcp_mode === 'full' ? 'full' : 'lite';
  return { codex, error, known, writable, mode: state.codexMcpMode ?? current };
}

function mcpModeLabel(mode) {
  if (mode === 'lite') return t('agents.mcpLite');
  if (mode === 'full') return t('agents.mcpFull');
  return '—';
}

function renderCodexMcp() {
  const { codex, error, known, writable, mode } = codexMcpState();
  const configured = codex.mcp_configured === true;
  const meta = $('#agents-codex-meta');
  let status = t('agents.agMcpOff');
  if (state.codexMcpBusy) status = t('agents.mcpSaving');
  else if (error !== null) status = t('agents.mcpConfigError');
  else if (!known || (configured && typeof codex.mcp_enabled !== 'boolean')) {
    status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  } else if (configured) {
    status = t(codex.mcp_enabled ? 'agents.agMcpOn' : 'agents.mcpDisabled', { mode: mcpModeLabel(codex.mcp_mode) });
  }
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', !configured || !codex.mcp_enabled || error !== null || state.codexMcpBusy);

  const name = codex.mcp_name || 'lightworker';
  $('#codex-mcp-name').textContent = `${name === 'lightworker' ? 'LightWorker' : name} MCP`;
  $('#codex-mcp-count').textContent = Number.isInteger(codex.mcp_server_count)
    ? t('agents.mcpCount', { n: codex.mcp_server_count }) : '';
  const warning = $('#codex-config-error');
  const message = error === null ? '' : [t('agents.codexConfigError'), error].filter(Boolean).join('\n');
  if (warning.textContent !== message) warning.textContent = message;
  warning.hidden = error === null;

  $$('[data-codex-mode]').forEach((btn) => {
    const selected = btn.dataset.codexMode === mode;
    btn.classList.toggle('active', selected);
    btn.setAttribute('aria-pressed', String(selected));
    btn.disabled = !writable;
  });
  const install = $('[data-codex-mcp="install"]');
  const remove = $('[data-codex-mcp="remove"]');
  install.textContent = t(configured ? 'agents.updateAgMcp' : 'agents.installCodexMcp');
  install.disabled = !writable;
  remove.hidden = !configured;
  remove.disabled = !writable || !configured;
}

function renderNativePaths(card, info) {
  for (const cell of card.querySelectorAll('[data-path-field]')) {
    const path = info[cell.dataset.pathField] || null;
    if (cell.firstElementChild?.getAttribute('data-copy-path') !== path) {
      cell.innerHTML = pathButton(path);
    }
  }
}

function renderAntigravityIntegration(agent) {
  const card = $('#agents-antigravity-card');
  const ag = state.auth?.antigravity || state.doctor?.antigravity || {};
  const known = typeof ag.mcp_configured === 'boolean';
  const meta = $('#agents-ag-meta');
  let status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  if (state.agMcpBusy) status = t('agents.mcpSaving');
  else if (known) status = ag.mcp_configured
    ? t('agents.agMcpOn', { mode: mcpModeLabel(ag.mcp_mode) }) : t('agents.agMcpOff');
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', !ag.mcp_configured || state.agMcpBusy);

  const installed = Boolean(ag.installed || ag.available);
  const cli = $('#ag-cli-state');
  cli.hidden = typeof ag.installed !== 'boolean' && typeof ag.available !== 'boolean';
  cli.className = `auth-pill ${installed ? 'ok' : 'muted'}`;
  cli.textContent = t(installed ? 'sys.yes' : 'sys.no');

  const auth = state.authFailed ? null : agent?.auth;
  const badge = authBadgeInfo(auth);
  const pill = $('#ag-auth-state');
  pill.hidden = !auth;
  pill.className = `auth-pill ${badge.cls}`;
  pill.textContent = badge.text;
  const detection = installed ? t('agents.agDetected', { kind: ag.cli_kind || 'desktop' }) : t('agents.agMissing');
  const details = cli.hidden ? [] : [detection];
  if (state.authFailed) details.push(t('agents.authUnavailable'));
  else if (auth?.account) details.push(auth.account);
  $('#ag-cli-detail').textContent = details.join(' · ');
  card.querySelector('[data-auth-login]').hidden = !state.auth?.opencodex?.installed;

  $('#ag-mcp-count').textContent = Number.isInteger(ag.mcp_server_count)
    ? t('agents.mcpCount', { n: ag.mcp_server_count }) : '';
  const install = card.querySelector('[data-ag-mcp="install"]');
  install.textContent = t(ag.mcp_configured ? 'agents.updateAgMcp' : 'agents.installAgMcp');
  install.disabled = !known || state.agMcpBusy;
  const remove = card.querySelector('[data-ag-mcp="remove"]');
  remove.hidden = !ag.mcp_configured;
  remove.disabled = !ag.mcp_configured || state.agMcpBusy;
  renderNativePaths(card, ag);
}

function renderCodexIntegration(agent) {
  const { codex, error } = codexMcpState();
  const available = codex.available ?? agent?.available ?? codex.installed;
  const missing = available === false;
  const cli = $('#codex-cli-state');
  cli.hidden = typeof available !== 'boolean';
  cli.className = `auth-pill ${available ? 'ok' : 'muted'}`;
  cli.textContent = t(available ? 'sys.yes' : 'agents.codexMissing');

  const auth = state.authFailed ? null : agent?.auth;
  const badge = authBadgeInfo(auth);
  const pill = $('#codex-auth-state');
  pill.className = `auth-pill ${missing ? 'muted' : badge.cls}`;
  pill.textContent = missing ? t('agents.codexNoLogin') : t('agents.codexLocalAuth', { state: badge.text });
  const details = [t('agents.codexVersion', { version: codex.cli_version || '—' })];
  if (missing && error === null) details.push(t('agents.codexSetupHint'));
  else if (state.authFailed) details.push(t('agents.authUnavailable'));
  else if (!missing) details.push(auth?.method, auth?.account);
  $('#codex-cli-detail').textContent = details.filter(Boolean).join(' · ');

  const login = $('#codex-login-btn');
  const loginInfo = cliLoginButtonInfo(auth);
  login.className = loginInfo.cls;
  login.textContent = loginInfo.text;
  login.hidden = missing || !agent?.can_login;
  $('#codex-device-btn').hidden = login.hidden || !agent?.supports_device;

  renderNativePaths($('#agents-codex-card'), codex);
  renderCodexMcp();
}

async function configureCodexMcp(remove) {
  const { codex, writable, mode } = codexMcpState();
  if (!writable || (remove && !codex.mcp_configured)) return;
  state.codexMcpBusy = true;
  renderCodexMcp();
  try {
    const result = await api('/api/integrations/codex/mcp', {
      method: 'POST',
      body: JSON.stringify({ lite: mode === 'lite', remove }),
    });
    if (typeof result?.status?.mcp_configured !== 'boolean') {
      throw new Error(result?.error || t('agents.mcpUnknown'));
    }
    if (state.auth) state.auth.codex = result.status;
    if (state.doctor) state.doctor.codex = result.status;
    state.codexMcpMode = null;
    if (result.status.config_error != null) {
      toast(t('agents.codexConfigError'), true);
    } else {
      const feedback = {
        unchanged: 'agents.codexMcpCurrent',
        not_present: 'agents.agMcpOff',
      }[result.action] || (remove ? 'agents.codexMcpRemoved' : 'agents.codexMcpSaved');
      toast(t(feedback, { mode: mcpModeLabel(result.status.mcp_mode || result.mode) }));
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    await fetchAuthStatus(true);
    state.codexMcpBusy = false;
    if (state.view === 'agents') renderCodexMcp();
  }
}

function grokMcpState() {
  const grok = { ...state.auth?.grok, ...state.doctor?.grok };
  const error = grok.config_error ?? state.auth?.grok?.config_error ?? null;
  const known = typeof grok.mcp_configured === 'boolean';
  const writable = known && error === null && !state.grokMcpBusy;
  const current = grok.mcp_configured && grok.mcp_mode === 'full' ? 'full' : 'lite';
  return { grok, error, known, writable, mode: state.grokMcpMode ?? current };
}

function renderGrokMcp() {
  const { grok, error, known, writable, mode } = grokMcpState();
  const configured = grok.mcp_configured === true;
  const meta = $('#agents-grok-meta');
  if (!meta) return;
  let status = t('agents.agMcpOff');
  if (state.grokMcpBusy) status = t('agents.mcpSaving');
  else if (error !== null) status = t('agents.mcpConfigError');
  else if (!known || (configured && typeof grok.mcp_enabled !== 'boolean')) {
    status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  } else if (configured) {
    status = t(grok.mcp_enabled ? 'agents.agMcpOn' : 'agents.mcpDisabled', { mode: mcpModeLabel(grok.mcp_mode) });
  }
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', !configured || !grok.mcp_enabled || error !== null || state.grokMcpBusy);

  const name = grok.mcp_name || 'lightworker';
  const nameEl = $('#grok-mcp-name');
  if (nameEl) nameEl.textContent = `${name === 'lightworker' ? 'LightWorker' : name} MCP`;
  const countEl = $('#grok-mcp-count');
  if (countEl) {
    countEl.textContent = Number.isInteger(grok.mcp_server_count)
      ? t('agents.mcpCount', { n: grok.mcp_server_count }) : '';
  }
  const warning = $('#grok-config-error');
  if (warning) {
    const message = error === null ? '' : [t('agents.grokConfigError'), error].filter(Boolean).join('\n');
    if (warning.textContent !== message) warning.textContent = message;
    warning.hidden = error === null;
  }
  $$('[data-grok-mode]').forEach((btn) => {
    const selected = btn.dataset.grokMode === mode;
    btn.classList.toggle('active', selected);
    btn.setAttribute('aria-pressed', String(selected));
    btn.disabled = !writable;
  });
  const install = $('[data-grok-mcp="install"]');
  const remove = $('[data-grok-mcp="remove"]');
  if (install) {
    install.textContent = t(configured ? 'agents.updateAgMcp' : 'agents.installGrokMcp');
    install.disabled = !writable;
  }
  if (remove) {
    remove.hidden = !configured;
    remove.disabled = !writable || !configured;
  }
}

function renderGrokIntegration(agent) {
  const card = $('#agents-grok-card');
  if (!card) return;
  const { grok, error } = grokMcpState();
  const available = grok.available ?? agent?.available ?? grok.installed;
  const missing = available === false;
  const cli = $('#grok-cli-state');
  if (cli) {
    cli.hidden = typeof available !== 'boolean';
    cli.className = `auth-pill ${available ? 'ok' : 'muted'}`;
    cli.textContent = t(available ? 'sys.yes' : 'agents.grokMissing');
  }
  const auth = state.authFailed ? null : agent?.auth;
  const badge = authBadgeInfo(auth);
  const pill = $('#grok-auth-state');
  if (pill) {
    pill.className = `auth-pill ${missing ? 'muted' : badge.cls}`;
    pill.textContent = missing ? t('agents.grokNoLogin') : t('agents.grokLocalAuth', { state: badge.text });
  }
  const details = [t('agents.grokVersion', { version: grok.cli_version || '—' })];
  if (missing && error === null) details.push(t('agents.grokSetupHint'));
  else if (state.authFailed) details.push(t('agents.authUnavailable'));
  else if (!missing) details.push(auth?.method, auth?.account);
  const detail = $('#grok-cli-detail');
  if (detail) detail.textContent = details.filter(Boolean).join(' · ');

  const login = $('#grok-login-btn');
  if (login) {
    const loginInfo = cliLoginButtonInfo(auth);
    login.className = loginInfo.cls;
    login.textContent = loginInfo.text;
    login.hidden = missing || !agent?.can_login;
    const device = $('#grok-device-btn');
    if (device) device.hidden = login.hidden || !agent?.supports_device;
  }
  renderNativePaths(card, grok);
  renderGrokMcp();
}

async function configureGrokMcp(remove) {
  const { grok, writable } = grokMcpState();
  if (!writable || (remove && !grok.mcp_configured)) return;
  state.grokMcpBusy = true;
  renderGrokMcp();
  try {
    const { mode } = grokMcpState();
    const result = await api('/api/integrations/grok/mcp', {
      method: 'POST',
      body: JSON.stringify({ lite: mode === 'lite', remove }),
    });
    if (typeof result?.status?.mcp_configured !== 'boolean') {
      throw new Error(result?.error || t('agents.mcpUnknown'));
    }
    if (state.auth) state.auth.grok = result.status;
    if (state.doctor) state.doctor.grok = result.status;
    state.grokMcpMode = null;
    if (result.status.config_error != null) {
      toast(t('agents.grokConfigError'), true);
    } else {
      const feedback = {
        unchanged: 'agents.grokMcpCurrent',
        not_present: 'agents.agMcpOff',
      }[result.action] || (remove ? 'agents.grokMcpRemoved' : 'agents.grokMcpSaved');
      toast(t(feedback, { mode: mcpModeLabel(result.status.mcp_mode || result.mode) }));
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    await fetchAuthStatus(true);
    state.grokMcpBusy = false;
    if (state.view === 'agents') renderGrokMcp();
  }
}

function opencodeMcpState() {
  // Doctor polls more often than the cached login status. Either source can flag a broken file.
  const opencode = { ...state.auth?.opencode, ...state.doctor?.opencode };
  const error = opencode.config_error ?? state.auth?.opencode?.config_error ?? null;
  const known = typeof opencode.mcp_configured === 'boolean';
  const writable = known && error === null && !state.opencodeMcpBusy;
  const current = opencode.mcp_configured && opencode.mcp_mode === 'full' ? 'full' : 'lite';
  return { opencode, error, known, writable, mode: state.opencodeMcpMode ?? current };
}

function renderOpencodeMcp() {
  const { opencode, error, known, writable, mode } = opencodeMcpState();
  const configured = opencode.mcp_configured === true;
  const meta = $('#agents-opencode-meta');
  if (!meta) return;
  let status = t('agents.agMcpOff');
  if (state.opencodeMcpBusy) status = t('agents.mcpSaving');
  else if (error !== null) status = t('agents.mcpConfigError');
  else if (!known || (configured && typeof opencode.mcp_enabled !== 'boolean')) {
    status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  } else if (configured) {
    status = t(opencode.mcp_enabled ? 'agents.agMcpOn' : 'agents.mcpDisabled', { mode: mcpModeLabel(opencode.mcp_mode) });
  }
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', !configured || !opencode.mcp_enabled || error !== null || state.opencodeMcpBusy);

  const name = opencode.mcp_name || 'lightworker';
  const nameEl = $('#opencode-mcp-name');
  if (nameEl) nameEl.textContent = `${name === 'lightworker' ? 'LightWorker' : name} MCP`;
  const countEl = $('#opencode-mcp-count');
  if (countEl) {
    countEl.textContent = Number.isInteger(opencode.mcp_server_count)
      ? t('agents.mcpCount', { n: opencode.mcp_server_count }) : '';
  }
  const warning = $('#opencode-config-error');
  if (warning) {
    const message = error === null ? '' : [t('agents.opencodeConfigError'), error].filter(Boolean).join('\n');
    if (warning.textContent !== message) warning.textContent = message;
    warning.hidden = error === null;
  }
  $$('[data-opencode-mode]').forEach((btn) => {
    const selected = btn.dataset.opencodeMode === mode;
    btn.classList.toggle('active', selected);
    btn.setAttribute('aria-pressed', String(selected));
    btn.disabled = !writable;
  });
  const install = $('[data-opencode-mcp="install"]');
  const remove = $('[data-opencode-mcp="remove"]');
  if (install) {
    install.textContent = t(configured ? 'agents.updateAgMcp' : 'agents.installOpencodeMcp');
    install.disabled = !writable;
  }
  if (remove) {
    remove.hidden = !configured;
    remove.disabled = !writable || !configured;
  }
}

function renderOpencodeIntegration(agent) {
  const card = $('#agents-opencode-card');
  if (!card) return;
  const { opencode, error } = opencodeMcpState();
  const available = opencode.available ?? agent?.available ?? opencode.installed;
  const missing = available === false;
  const cli = $('#opencode-cli-state');
  if (cli) {
    cli.hidden = typeof available !== 'boolean';
    cli.className = `auth-pill ${available ? 'ok' : 'muted'}`;
    cli.textContent = t(available ? 'sys.yes' : 'agents.opencodeMissing');
  }
  const auth = state.authFailed ? null : agent?.auth;
  const badge = authBadgeInfo(auth);
  const pill = $('#opencode-auth-state');
  if (pill) {
    pill.className = `auth-pill ${missing ? 'muted' : badge.cls}`;
    pill.textContent = missing ? t('agents.opencodeMissing') : t('agents.grokLocalAuth', { state: badge.text });
  }
  const details = [t('agents.opencodeVersion', { version: opencode.cli_version || '—' })];
  if (missing && error === null) details.push(t('agents.opencodeSetupHint'));
  else if (state.authFailed) details.push(t('agents.authUnavailable'));
  else if (!missing) details.push(auth?.method, auth?.account);
  const detail = $('#opencode-cli-detail');
  if (detail) detail.textContent = details.filter(Boolean).join(' · ');

  const login = $('#opencode-login-btn');
  if (login) {
    const loginInfo = cliLoginButtonInfo(auth);
    login.className = loginInfo.cls;
    login.textContent = loginInfo.text;
    login.hidden = missing || !agent?.can_login;
  }
  renderNativePaths(card, opencode);
  renderOpencodeMcp();
}

async function configureOpencodeMcp(remove) {
  const { opencode, writable, mode } = opencodeMcpState();
  if (!writable || (remove && !opencode.mcp_configured)) return;
  state.opencodeMcpBusy = true;
  renderOpencodeMcp();
  try {
    const result = await api('/api/integrations/opencode/mcp', {
      method: 'POST',
      body: JSON.stringify({ lite: mode === 'lite', remove }),
    });
    if (typeof result?.status?.mcp_configured !== 'boolean') {
      throw new Error(result?.error || t('agents.mcpUnknown'));
    }
    if (state.auth) state.auth.opencode = result.status;
    if (state.doctor) state.doctor.opencode = result.status;
    state.opencodeMcpMode = null;
    if (result.status.config_error != null) {
      toast(t('agents.opencodeConfigError'), true);
    } else {
      const feedback = {
        unchanged: 'agents.opencodeMcpCurrent',
        not_present: 'agents.agMcpOff',
      }[result.action] || (remove ? 'agents.opencodeMcpRemoved' : 'agents.opencodeMcpSaved');
      toast(t(feedback, { mode: mcpModeLabel(result.status.mcp_mode || result.mode) }));
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    await fetchAuthStatus(true);
    state.opencodeMcpBusy = false;
    if (state.view === 'agents') renderOpencodeMcp();
  }
}

function claudeMcpState() {
  // Doctor polls more often than the cached login status. Either source can flag a broken file.
  const claude = { ...state.auth?.claude, ...state.doctor?.claude };
  const error = claude.config_error ?? state.auth?.claude?.config_error ?? null;
  const known = typeof claude.mcp_configured === 'boolean';
  // Registration runs through the Claude Code CLI, so it needs the CLI.
  const writable = known && error === null && claude.available !== false && !state.claudeMcpBusy;
  const current = claude.mcp_configured && claude.mcp_mode === 'full' ? 'full' : 'lite';
  return { claude, error, known, writable, mode: state.claudeMcpMode ?? current };
}

function renderClaudeMcp() {
  const { claude, error, known, writable, mode } = claudeMcpState();
  const configured = claude.mcp_configured === true;
  const issue = configured ? claude.mcp_issue || null : null;
  const meta = $('#agents-claude-meta');
  if (!meta) return;
  let status = t('agents.agMcpOff');
  if (state.claudeMcpBusy) status = t('agents.mcpSaving');
  else if (error !== null) status = t('agents.mcpConfigError');
  else if (!known || (configured && typeof claude.mcp_enabled !== 'boolean')) {
    status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  } else if (issue) {
    status = t('agents.claudeMcpStale', { mode: mcpModeLabel(claude.mcp_mode) });
  } else if (configured) {
    status = t(claude.mcp_enabled ? 'agents.agMcpOn' : 'agents.mcpDisabled', { mode: mcpModeLabel(claude.mcp_mode) });
  }
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', !configured || !claude.mcp_enabled || error !== null || state.claudeMcpBusy);

  const name = claude.mcp_name || 'lightworker';
  const nameEl = $('#claude-mcp-name');
  if (nameEl) nameEl.textContent = `${name === 'lightworker' ? 'LightWorker' : name} MCP`;
  const countEl = $('#claude-mcp-count');
  if (countEl) {
    countEl.textContent = Number.isInteger(claude.mcp_server_count)
      ? t('agents.mcpCount', { n: claude.mcp_server_count }) : '';
  }
  const warning = $('#claude-config-error');
  if (warning) {
    let message = '';
    if (error !== null) message = [t('agents.claudeConfigError'), error].filter(Boolean).join('\n');
    else if (issue) message = `${t('agents.claudeMcpStaleHint')}\n${issue}`;
    if (warning.textContent !== message) warning.textContent = message;
    warning.hidden = !message;
  }
  $$('[data-claude-mode]').forEach((btn) => {
    const selected = btn.dataset.claudeMode === mode;
    btn.classList.toggle('active', selected);
    btn.setAttribute('aria-pressed', String(selected));
    btn.disabled = !writable;
  });
  const install = $('[data-claude-mcp="install"]');
  const remove = $('[data-claude-mcp="remove"]');
  if (install) {
    install.textContent = t(configured ? 'agents.updateAgMcp' : 'agents.installClaudeMcp');
    install.disabled = !writable;
  }
  if (remove) {
    remove.hidden = !configured;
    remove.disabled = !writable || !configured;
  }
}

function renderClaudeIntegration(agent) {
  const card = $('#agents-claude-card');
  if (!card) return;
  const { claude, error } = claudeMcpState();
  const available = claude.available ?? agent?.available ?? claude.installed;
  const missing = available === false;
  const cli = $('#claude-cli-state');
  if (cli) {
    cli.hidden = typeof available !== 'boolean';
    cli.className = `auth-pill ${available ? 'ok' : 'muted'}`;
    cli.textContent = t(available ? 'sys.yes' : 'agents.claudeMissing');
  }
  const auth = state.authFailed ? null : agent?.auth;
  const badge = authBadgeInfo(auth);
  const pill = $('#claude-auth-state');
  if (pill) {
    pill.className = `auth-pill ${missing ? 'muted' : badge.cls}`;
    pill.textContent = missing ? t('agents.claudeMissing') : t('agents.grokLocalAuth', { state: badge.text });
  }
  const details = [t('agents.claudeVersion', { version: claude.cli_version || '—' })];
  if (missing && error === null) details.push(t('agents.claudeSetupHint'));
  else if (state.authFailed) details.push(t('agents.authUnavailable'));
  else if (!missing) details.push(auth?.method, auth?.account);
  const detail = $('#claude-cli-detail');
  if (detail) detail.textContent = details.filter(Boolean).join(' · ');

  const login = $('#claude-login-btn');
  if (login) {
    const loginInfo = cliLoginButtonInfo(auth);
    login.className = loginInfo.cls;
    login.textContent = loginInfo.text;
    login.hidden = missing || !agent?.can_login;
  }
  renderNativePaths(card, claude);
  renderClaudeMcp();
}

async function configureClaudeMcp(remove) {
  const { claude, writable, mode } = claudeMcpState();
  if (!writable || (remove && !claude.mcp_configured)) return;
  state.claudeMcpBusy = true;
  renderClaudeMcp();
  try {
    const result = await api('/api/integrations/claude/mcp', {
      method: 'POST',
      body: JSON.stringify({ lite: mode === 'lite', remove }),
    });
    if (typeof result?.status?.mcp_configured !== 'boolean') {
      throw new Error(result?.error || t('agents.mcpUnknown'));
    }
    if (state.auth) state.auth.claude = result.status;
    if (state.doctor) state.doctor.claude = result.status;
    state.claudeMcpMode = null;
    if (result.status.config_error != null) {
      toast(t('agents.claudeConfigError'), true);
    } else {
      const feedback = {
        unchanged: 'agents.claudeMcpCurrent',
        not_present: 'agents.agMcpOff',
      }[result.action] || (remove ? 'agents.claudeMcpRemoved' : 'agents.claudeMcpSaved');
      toast(t(feedback, { mode: mcpModeLabel(result.status.mcp_mode || result.mode) }));
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    await fetchAuthStatus(true);
    state.claudeMcpBusy = false;
    if (state.view === 'agents') renderClaudeMcp();
  }
}

function workbuddyMcpState() {
  const workbuddy = { ...state.auth?.workbuddy, ...state.doctor?.workbuddy };
  const error = workbuddy.config_error ?? state.auth?.workbuddy?.config_error ?? null;
  const known = typeof workbuddy.mcp_configured === 'boolean';
  const writable = known && error === null && !state.workbuddyMcpBusy;
  const current = workbuddy.mcp_configured && workbuddy.mcp_mode === 'full' ? 'full' : 'lite';
  return { workbuddy, error, known, writable, mode: state.workbuddyMcpMode ?? current };
}

function renderWorkbuddyMcp() {
  const { workbuddy, error, known, writable, mode } = workbuddyMcpState();
  const configured = workbuddy.mcp_configured === true;
  const meta = $('#agents-workbuddy-meta');
  if (!meta) return;
  let status = t('agents.agMcpOff');
  if (state.workbuddyMcpBusy) status = t('agents.mcpSaving');
  else if (error !== null) status = t('agents.mcpConfigError');
  else if (!known || (configured && typeof workbuddy.mcp_enabled !== 'boolean')) {
    status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  } else if (configured) {
    status = t(workbuddy.mcp_enabled ? 'agents.agMcpOn' : 'agents.mcpDisabled', { mode: mcpModeLabel(workbuddy.mcp_mode) });
  }
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', !configured || !workbuddy.mcp_enabled || error !== null || state.workbuddyMcpBusy);

  const name = workbuddy.mcp_name || 'lightworker';
  const nameEl = $('#workbuddy-mcp-name');
  if (nameEl) nameEl.textContent = `${name === 'lightworker' ? 'LightWorker' : name} MCP`;
  const countEl = $('#workbuddy-mcp-count');
  if (countEl) {
    countEl.textContent = Number.isInteger(workbuddy.mcp_server_count)
      ? t('agents.mcpCount', { n: workbuddy.mcp_server_count }) : '';
  }
  const warning = $('#workbuddy-config-error');
  if (warning) {
    const message = error === null ? '' : [t('agents.workbuddyConfigError'), error].filter(Boolean).join('\n');
    if (warning.textContent !== message) warning.textContent = message;
    warning.hidden = error === null;
  }
  $$('[data-workbuddy-mode]').forEach((btn) => {
    const selected = btn.dataset.workbuddyMode === mode;
    btn.classList.toggle('active', selected);
    btn.setAttribute('aria-pressed', String(selected));
    btn.disabled = !writable;
  });
  const install = $('[data-workbuddy-mcp="install"]');
  const remove = $('[data-workbuddy-mcp="remove"]');
  if (install) {
    install.textContent = t(configured ? 'agents.updateAgMcp' : 'agents.installWorkbuddyMcp');
    install.disabled = !writable;
  }
  if (remove) {
    remove.hidden = !configured;
    remove.disabled = !writable || !configured;
  }
}

function renderWorkbuddyIntegration(agent) {
  const card = $('#agents-workbuddy-card');
  if (!card) return;
  const { workbuddy, error } = workbuddyMcpState();
  const available = workbuddy.available ?? agent?.available ?? workbuddy.installed;
  const missing = available === false;
  const cli = $('#workbuddy-cli-state');
  if (cli) {
    cli.hidden = typeof available !== 'boolean';
    cli.className = `auth-pill ${available ? 'ok' : 'muted'}`;
    cli.textContent = t(available ? 'sys.yes' : 'agents.workbuddyMissing');
  }
  const auth = state.authFailed ? null : agent?.auth;
  const badge = authBadgeInfo(auth);
  const pill = $('#workbuddy-auth-state');
  if (pill) {
    pill.className = `auth-pill ${missing ? 'muted' : badge.cls}`;
    pill.textContent = missing ? t('agents.workbuddyNoLogin') : t('agents.workbuddyLocalAuth', { state: badge.text });
  }
  const detail = $('#workbuddy-cli-detail');
  if (detail) {
    const parts = [];
    const version = workbuddy.cli_version || '—';
    const app = workbuddy.app_version || '—';
    parts.push(t('agents.workbuddyVersion', { version, app }));
    if (workbuddy.mcp_configured && !workbuddy.mcp_enabled) parts.push(t('agents.mcpDisabled', { mode: mcpModeLabel(workbuddy.mcp_mode) }));
    if (missing && error === null) parts.push(t('agents.workbuddySetupHint'));
    else if (state.authFailed) parts.push(t('agents.authUnavailable'));
    else if (auth?.account) parts.push(auth.account);
    detail.textContent = parts.filter(Boolean).join(' · ');
  }
  renderNativePaths(card, workbuddy);
  renderWorkbuddyMcp();
}

async function configureWorkbuddyMcp(remove) {
  const { workbuddy, writable } = workbuddyMcpState();
  if (!writable || (remove && !workbuddy.mcp_configured)) return;
  state.workbuddyMcpBusy = true;
  renderWorkbuddyMcp();
  try {
    const { mode } = workbuddyMcpState();
    const result = await api('/api/integrations/workbuddy/mcp', {
      method: 'POST',
      body: JSON.stringify({ lite: mode === 'lite', remove }),
    });
    if (typeof result?.status?.mcp_configured !== 'boolean') {
      throw new Error(result?.error || t('agents.mcpUnknown'));
    }
    if (state.auth) state.auth.workbuddy = result.status;
    if (state.doctor) state.doctor.workbuddy = result.status;
    state.workbuddyMcpMode = null;
    if (result.status.config_error != null) {
      toast(t('agents.workbuddyConfigError'), true);
    } else {
      const feedback = {
        unchanged: 'agents.workbuddyMcpCurrent',
        not_present: 'agents.agMcpOff',
      }[result.action] || (remove ? 'agents.workbuddyMcpRemoved' : 'agents.workbuddyMcpSaved');
      toast(t(feedback, { mode: mcpModeLabel(result.status.mcp_mode || result.mode) }));
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    await fetchAuthStatus(true);
    state.workbuddyMcpBusy = false;
    if (state.view === 'agents') renderWorkbuddyMcp();
  }
}

function dshIntegrationState() {
  // The auth status API is authoritative; doctor may already carry the same block.
  const dsh = { ...(state.doctor?.dsh || {}), ...(state.auth?.dsh || {}) };
  const error = dsh.config_error ?? null;
  const known = typeof dsh.available === 'boolean';
  const writable = known && error === null && !state.dshBusy;
  const current = dsh.mcp_mode === 'full' ? 'full' : 'lite';
  return { dsh, error, known, writable, mode: state.dshMcpMode ?? current };
}

function dshProfileLabel(dsh) {
  const profiles = Array.isArray(dsh.installed_profiles) ? dsh.installed_profiles.filter(Boolean) : [];
  return profiles.length ? profiles.join(', ') : 'DSH';
}

function renderDshMcp() {
  const { dsh, error, known, writable, mode } = dshIntegrationState();
  const bundleReady = dsh.bundle_ready === true;
  const installed = dsh.installed === true;
  const profiles = dshProfileLabel(dsh);

  const meta = $('#agents-dsh-meta');
  let status;
  if (state.dshBusy) status = t('agents.mcpSaving');
  else if (error !== null) status = t('agents.mcpConfigError');
  else if (!known) status = t(state.authLoading ? 'agents.mcpChecking' : 'agents.mcpUnknown');
  else if (installed) status = t('agents.dshInstalled', { profiles });
  else if (bundleReady) status = t('agents.dshBundleReady', { mode: mcpModeLabel(dsh.mcp_mode) });
  else status = t('agents.dshNotInstalled');
  if (meta.textContent !== status) meta.textContent = status;
  meta.classList.toggle('empty-meta', error !== null || state.dshBusy || !(installed || bundleReady));

  const hintBtn = $('#dsh-install-hint');
  const hintText = dsh.install_hint || '';
  const bundlePath = dsh.bundle_path || '';
  hintBtn.hidden = !hintText;
  if (hintBtn.title !== hintText) hintBtn.title = hintText;
  hintBtn.setAttribute('aria-label', hintText || t('agents.dshInstallSteps'));
  const copyValue = bundlePath || hintText;
  if (hintBtn.dataset.copyPath !== copyValue) hintBtn.dataset.copyPath = copyValue;

  const modeNote = $('#dsh-bundle-mode');
  const note = bundleReady && dsh.mcp_mode ? mcpModeLabel(dsh.mcp_mode) : '';
  if (modeNote.textContent !== note) modeNote.textContent = note;

  const warning = $('#dsh-config-error');
  const message = error === null ? '' : String(error);
  if (warning.textContent !== message) warning.textContent = message;
  warning.hidden = error === null;

  $$('[data-dsh-mode]').forEach((btn) => {
    const selected = btn.dataset.dshMode === mode;
    btn.classList.toggle('active', selected);
    btn.setAttribute('aria-pressed', String(selected));
    btn.disabled = !writable;
  });
  const install = $('[data-dsh-mcp="install"]');
  const remove = $('[data-dsh-mcp="remove"]');
  install.textContent = t(bundleReady ? 'agents.updateDshBundle' : 'agents.installDshBundle');
  install.disabled = !writable;
  remove.hidden = !bundleReady;
  remove.disabled = !writable || !bundleReady;
}

function renderDshIntegration() {
  const { dsh, known } = dshIntegrationState();
  const available = known ? dsh.available : null;
  const installed = dsh.installed === true;
  const profiles = dshProfileLabel(dsh);

  const cli = $('#dsh-cli-state');
  cli.hidden = available === null;
  cli.className = `auth-pill ${available ? 'ok' : 'muted'}`;
  cli.textContent = t(available ? 'agents.dshReady' : 'agents.dshMissing');

  const installPill = $('#dsh-install-state');
  installPill.hidden = typeof dsh.installed !== 'boolean';
  installPill.className = `auth-pill ${installed ? 'ok' : 'muted'}`;
  installPill.textContent = t(installed ? 'agents.dshInstalled' : 'agents.dshNotInstalled', { profiles });

  const details = [];
  if (dsh.cli_version) details.push(t('agents.codexVersion', { version: dsh.cli_version }));
  if (installed) details.push(t('agents.dshInstalled', { profiles }));
  else if (dsh.bundle_ready === true) details.push(t('agents.dshBundleReady', { mode: mcpModeLabel(dsh.mcp_mode) }));
  else if (known) details.push(t('agents.dshBundleNotPresent'));
  $('#dsh-cli-detail').textContent = details.filter(Boolean).join(' · ');

  renderNativePaths($('#agents-dsh-card'), dsh);
  renderDshMcp();
}

async function configureDshBundle(remove) {
  const { dsh, writable, mode } = dshIntegrationState();
  if (!writable || (remove && dsh.bundle_ready !== true)) return;
  state.dshBusy = true;
  renderDshMcp();
  try {
    const result = await api('/api/integrations/dsh/bundle', {
      method: 'POST',
      body: JSON.stringify({ lite: mode === 'lite', remove }),
    });
    const status = result?.status && typeof result.status === 'object' ? result.status : null;
    if (!status) throw new Error(result?.error || t('agents.mcpUnknown'));
    if (state.auth) state.auth.dsh = status;
    if (state.doctor) state.doctor.dsh = status;
    state.dshMcpMode = null;
    if (result.action === 'blocked') {
      toast(t('agents.dshBlocked'), true);
    } else if (status.config_error != null) {
      toast(t('agents.mcpConfigError'), true);
    } else {
      const feedback = {
        unchanged: 'agents.dshBundleCurrent',
        not_present: 'agents.dshBundleNotPresent',
      }[result.action] || (remove ? 'agents.dshBundleRemoved' : 'agents.dshBundleSaved');
      toast(t(feedback, { mode: mcpModeLabel(status.mcp_mode || result.mode) }));
    }
  } catch (error) {
    toast(error.message, true);
  } finally {
    await fetchAuthStatus(true);
    state.dshBusy = false;
    if (state.view === 'agents') renderDshMcp();
  }
}

function renderAgents() {
  const hero = $('#agents-hero-stats');
  const cliPanel = $('#agents-cli-panel');
  const cliSummary = $('#agents-cli-summary');
  const ocxGroup = $('#agents-ocx-group');
  const ocxPanel = $('#agents-ocx-panel');
  const ocxSummary = $('#agents-ocx-summary');

  const data = state.auth;
  const cliAgents = Array.isArray(data?.cli_agents) ? data.cli_agents.filter(Boolean) : [];
  renderAntigravityIntegration(cliAgents.find((item) => item.name === 'antigravity'));
  renderClaudeIntegration(cliAgents.find((item) => item.name === 'claude'));
  renderCodexIntegration(cliAgents.find((item) => item.name === 'codex'));
  renderDshIntegration();
  renderGrokIntegration(cliAgents.find((item) => item.name === 'cursor') || cliAgents.find((item) => item.name === 'grok'));
  renderOpencodeIntegration(cliAgents.find((item) => item.name === 'opencode'));
  renderWorkbuddyIntegration(cliAgents.find((item) => item.name === 'workbuddy'));
  if (!data) {
    const message = escapeHtml(t(state.authFailed ? 'agents.authUnavailable' : 'agents.loading'));
    if (hero) hero.innerHTML = `<span class="hero-stat-pill${state.authFailed ? ' warn' : ''}"><i></i>${message}</span>`;
    if (cliPanel) cliPanel.innerHTML = `<p class="pempty">${message}</p>`;
    if (ocxPanel) ocxPanel.innerHTML = '';
    return;
  }

  const s = data.summary || {};
  if (hero) {
    const pills = [
      `<span class="hero-stat-pill"><i></i>${escapeHtml(t('agents.statCli', { ready: s.cli_ready ?? 0, total: s.cli_total ?? 0 }))}</span>`,
      `<span class="hero-stat-pill"><i></i>${escapeHtml(t('agents.statCliAuth', { n: s.cli_logged_in ?? 0 }))}</span>`,
    ];
    if (data.opencodex?.reachable) {
      pills.push(`<span class="hero-stat-pill"><i></i>${escapeHtml(t('agents.statOcx', { n: s.ocx_oauth_healthy ?? 0 }))}</span>`);
    }
    if ((s.ocx_reauth_needed || 0) > 0) {
      pills.push(`<span class="hero-stat-pill warn"><i></i>${escapeHtml(t('agents.statReauth', { n: s.ocx_reauth_needed }))}</span>`);
    }
    hero.innerHTML = pills.join('');
  }

  // Local Agent CLI harnesses with OAuth status and login triggers
  const allClis = cliAgents.filter((item) => item.enabled !== false);
  const readyClis = allClis.filter((item) => item.available);
  const missingClis = allClis.filter((item) => !item.available);
  if (cliSummary) {
    cliSummary.textContent = t('sys.agentsSummary', { ready: readyClis.length, total: allClis.length });
  }
  if (cliPanel) {
    const readyHtml = readyClis.length
      ? `<div class="cli-auth-grid">${readyClis.map((row) => {
        const badge = authBadgeInfo(row.auth);
        const acctText = row.auth?.account
          ? `${row.auth.method ? `${row.auth.method} · ` : ''}${row.auth.account}`
          : (row.auth?.method || row.command || '');
        const login = cliLoginButtonInfo(row.auth);
        const setupHint = row.name === 'dsh' && row.auth && row.auth.logged_in === false
          ? t('agents.dshSetupHint') : '';
        return `<div class="cli-auth-card ${row.is_default ? 'is-default' : ''}">
          <div class="cli-card-top">
            <div class="cli-card-id">
              <span class="agent-dot" aria-hidden="true"></span>
              <div class="cli-card-name-wrap">
                <div class="cli-card-title">
                  <strong>${escapeHtml(row.name)}</strong>
                  ${row.is_default ? `<span class="agent-badge primary">${escapeHtml(t('sys.defaultTag'))}</span>` : ''}
                  ${row.readonly_enforced ? `<span class="agent-badge">${escapeHtml(t('sys.readonlyEnforced'))}</span>` : ''}
                </div>
                <span class="cli-card-desc" title="${escapeHtml(row.description || '')}">${escapeHtml(row.description || row.command || '')}</span>
                ${setupHint ? `<span class="cli-card-hint" title="${escapeHtml(setupHint)}">${escapeHtml(setupHint)}</span>` : ''}
              </div>
            </div>
            <span class="auth-pill ${badge.cls}">${escapeHtml(badge.text)}</span>
          </div>
          <div class="cli-card-foot">
            <span class="cli-card-acct" title="${escapeHtml(acctText)}">${escapeHtml(acctText || '—')}</span>
            <div class="cli-card-actions">
              ${row.can_login ? `<button type="button" class="${login.cls}" data-auth-login="${escapeHtml(row.name)}" data-auth-source="cli">${escapeHtml(login.text)}</button>` : ''}
              ${row.can_login && row.supports_device ? `<button type="button" class="btn subtle xs" data-auth-login="${escapeHtml(row.name)}" data-auth-source="cli" data-auth-device="1">${escapeHtml(t('agents.deviceBtn'))}</button>` : ''}
              ${row.login_command ? `<button type="button" class="btn subtle xs" data-copy-cmd="${escapeHtml(row.login_command)}" title="${escapeHtml(row.login_command)}">${escapeHtml(t('agents.copyCmd'))}</button>` : ''}
            </div>
          </div>
        </div>`;
      }).join('')}</div>`
      : `<p class="pempty">${escapeHtml(t('sys.agentsNoneReady'))}</p>`;

    const missingHtml = missingClis.length
      ? `<details class="agents-missing-disclosure">
          <summary>${escapeHtml(t('sys.agentsMissing', { n: missingClis.length }))}</summary>
          <div class="agents-missing-pills">${missingClis.map((row) => `<span class="agent-missing-pill" title="${escapeHtml(row.description || row.command || '')}"><i></i>${escapeHtml(row.name)}</span>`).join('')}</div>
        </details>`
      : '';
    cliPanel.innerHTML = readyHtml + missingHtml;
  }

  // 3. OpenCodex OAuth Account Pool
  const ocx = data.opencodex || {};
  if (ocxGroup) ocxGroup.hidden = false;
  if (ocxSummary) {
    ocxSummary.textContent = ocx.reachable
      ? t('agents.ocxSummary', { healthy: s.ocx_oauth_healthy ?? 0, reauth: s.ocx_reauth_needed ?? 0 })
      : '';
  }
  if (ocxPanel) {
    if (!ocx.installed || !ocx.reachable) {
      ocxPanel.innerHTML = `<p class="pempty">${escapeHtml(t('agents.ocxNotRunning'))}</p>`;
      return;
    }
    const oauthList = ocx.oauth_accounts || [];
    const rowsHtml = oauthList.map((acc) => {
      const dotCls = acc.needs_reauth ? 'warn' : (acc.paused ? 'muted' : '');
      const displayLabel = acc.email || acc.label || acc.id;
      const metaParts = [acc.plan, acc.slot_kind, acc.health].filter(Boolean);
      return `<div class="ocx-row">
        <div class="ocx-row-main">
          <span class="ocx-dot ${dotCls}" aria-hidden="true"></span>
          <div class="ocx-info">
            <div class="ocx-title">
              <strong>${escapeHtml(acc.provider)}</strong>
              <span class="mono-cell">${escapeHtml(displayLabel)}</span>
              ${acc.active ? `<span class="default-chip">${escapeHtml(t('agents.activeTag'))}</span>` : ''}
              ${acc.needs_reauth ? `<span class="auth-pill warn">${escapeHtml(t('agents.authReauth'))}</span>` : ''}
            </div>
            <div class="ocx-sub">${escapeHtml(metaParts.join(' · ') || acc.type)}</div>
          </div>
        </div>
        <div class="ocx-actions">
          ${acc.needs_reauth
            ? `<button type="button" class="btn warn-soft xs" data-auth-login="${escapeHtml(acc.provider)}" data-auth-source="ocx" data-auth-reauth="1" data-auth-id="${escapeHtml(acc.id)}">${escapeHtml(t('agents.reauthBtn'))}</button>`
            : (!acc.active && acc.provider === 'openai'
              ? `<button type="button" class="btn subtle xs" data-auth-use="${escapeHtml(acc.provider)}" data-auth-id="${escapeHtml(acc.id)}">${escapeHtml(t('agents.useBtn'))}</button>`
              : '')}
        </div>
      </div>`;
    }).join('');

    const providers = ocx.oauth_providers || [];
    const moreProvidersHtml = providers.length
      ? `<details class="ocx-disclosure">
          <summary>${escapeHtml(t('agents.ocxMoreProviders'))}</summary>
          <div class="ocx-provider-grid">${providers.map((p) => `
            <button type="button" class="ocx-prov-btn" data-auth-login="${escapeHtml(p.id)}" data-auth-source="ocx">
              <span>+ ${escapeHtml(p.label)}</span>
              ${p.logged_in_count > 0 ? `<span class="tag">${p.logged_in_count}</span>` : ''}
            </button>`).join('')}</div>
        </details>`
      : '';

    const apiKeys = ocx.api_key_accounts || [];
    const apiKeysHtml = apiKeys.length
      ? `<details class="ocx-disclosure">
          <summary>${escapeHtml(t('agents.ocxApiKeys', { n: apiKeys.length }))}</summary>
          <div class="agents-missing-pills">${apiKeys.map((k) => `<span class="agent-missing-pill"><i></i>${escapeHtml(k.provider)} · ${escapeHtml(k.label)}</span>`).join('')}</div>
        </details>`
      : '';

    ocxPanel.innerHTML = `<div class="settings-list">${rowsHtml || `<p class="pempty">—</p>`}</div>${moreProvidersHtml}${apiKeysHtml}`;
  }
}

/* ================= cache diagnostics (multi-model inside system) ================= */
async function fetchCacheMetrics() {
  const params = new URLSearchParams();
  if (state.cacheModel) params.set('model', state.cacheModel);
  if (state.cacheWindow) params.set('window_seconds', String(state.cacheWindow));
  const qs = params.toString();
  state.cache = await api(`/api/cache-metrics${qs ? `?${qs}` : ''}`);
  if (state.view === 'system' && state.sysTab === 'cache') renderCacheLab();
}

function populateCacheModelFilter() {
  const select = $('#cache-model-filter');
  if (!select) return;
  const observed = state.cache?.available_models || [];
  const allowed = effectiveModelsList();
  const prev = state.cacheModel;
  const parts = [`<option value="">${escapeHtml(t('cache.allModels'))}</option>`];
  if (observed.length) {
    const label = state.lang === 'zh' ? '有缓存记录的模型' : 'Models with Telemetry';
    parts.push(`<optgroup label="${escapeHtml(label)}">${observed.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join('')}</optgroup>`);
  }
  const observedSet = new Set(observed);
  const rest = allowed.filter((m) => !observedSet.has(m));
  for (const [group, items] of groupModels(rest)) {
    parts.push(`<optgroup label="${escapeHtml(group)}">${items.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join('')}</optgroup>`);
  }
  select.innerHTML = parts.join('');
  select.value = prev;
}

function renderCacheLab() {
  populateCacheModelFilter();
  $$('.cache-win-btn').forEach((btn) => {
    btn.classList.toggle('active', Number(btn.dataset.cacheWin) === Number(state.cacheWindow));
  });

  const cache = state.cache;
  const target = cache?.target;
  const rate = target?.verified_warm_hit_rate;
  const targetRate = target?.hit_rate;
  const statusLabels = {
    achieved: t('cache.achieved', { r: targetRate == null ? '' : `${Math.round(targetRate * 100)}% ` }),
    below_target: t('cache.below'),
    insufficient_samples: t('cache.insufficient'),
    unverified_route: t('cache.unverified'),
  };
  const status = target?.status || 'insufficient_samples';
  const lab = state.doctor?.cache_lab || {};
  const pct = rate == null ? 0 : Math.min(100, rate * 100);
  const targetPct = targetRate == null ? null : Math.min(100, targetRate * 100);
  const scopeLabel = state.cacheModel || t('cache.allModels');

  const card = $('#cache-target-card');
  if (card) {
    card.innerHTML = `<div class="card-body">
      <div class="target-banner">
        <h2>${escapeHtml(t('cache.targetTitle'))}</h2>
        <span class="chip">${escapeHtml(scopeLabel)}</span>
        <span class="target-badge ${escapeHtml(status)}">${escapeHtml(statusLabels[status] || status)}</span>
      </div>
      <div class="target-banner">
        <span class="big">${rate == null ? '—' : `${(rate * 100).toFixed(1)}%`}</span>
        <small>${escapeHtml(t('cache.ofTarget', { r: targetRate == null ? '—' : `${Math.round(targetRate * 100)}%`, n: lab.min_warm_samples ?? '—' }))}</small>
      </div>
      <div class="hit-row">
        <div class="hitbar-wrap">
          <div class="hitbar"><i data-bar-pct="${pct}"></i></div>
          ${targetPct == null ? '' : `<span class="target-tick" data-tick-pct="${targetPct}"></span>`}
        </div>
        <small>${targetRate == null ? '' : `${Math.round(targetRate * 100)}%`}</small>
      </div>
    </div>`;
    applyMeters(card);
  }

  const byModel = cache?.by_model || [];
  const metaEl = $('#cache-by-model-meta');
  if (metaEl) metaEl.textContent = byModel.length ? t('cache.byModelMeta', { n: byModel.length }) : '';
  const modelBody = $('#cache-by-model-body');
  if (modelBody) {
    modelBody.innerHTML = byModel.map((row) => {
      const hitRate = row.verified_warm_hit_rate ?? row.warm_cache_hit_rate ?? row.cache_hit_rate;
      const barPct = hitRate == null ? 0 : Math.min(100, hitRate * 100);
      const isActive = state.cacheModel === row.model;
      return `<tr class="cache-model-row ${isActive ? 'active' : ''}" data-pick-cache-model="${escapeHtml(row.model)}">
        <td class="mono-cell"><strong>${escapeHtml(row.model)}</strong></td>
        <td>${escapeHtml(row.cold_samples)} / <b>${escapeHtml(row.warm_samples)}</b></td>
        <td>${escapeHtml(row.verified_samples)} / ${escapeHtml(row.samples)}</td>
        <td class="mono-cell">${escapeHtml(fmtTokenNum(row.cached_input_tokens))} / ${escapeHtml(fmtTokenNum(row.input_tokens))}</td>
        <td class="progress-cell"><div class="hit-row"><div class="hitbar"><i data-bar-pct="${barPct}"></i></div><small>${hitRate == null ? '—' : `${(hitRate * 100).toFixed(1)}%`}</small></div></td>
      </tr>`;
    }).join('') || `<tr><td colspan="5" class="pempty">${escapeHtml(t('cache.noModelSamples'))}</td></tr>`;
    applyMeters(modelBody);
  }

  const cohorts = cache?.cohorts || [];
  const tbody = $('#cache-cohort-body');
  if (tbody) {
    tbody.innerHTML = cohorts.map((item) => {
      const itemPct = item.verified_cache_hit_rate == null ? 0 : Math.min(100, item.verified_cache_hit_rate * 100);
      return `<tr>
        <td class="task-name"><strong title="${escapeHtml(item.cache_cohort || '')}">${escapeHtml(t('cache.cohortOf', { c: (item.cache_cohort || 'unknown').slice(-12) }))}</strong><small>${escapeHtml((item.cache_cohort_sha256 || '').slice(0, 12))}</small></td>
        <td class="model-cell"><span>${escapeHtml(item.gateway || 'unknown')}</span><small>${escapeHtml(item.model || 'unknown')}</small></td>
        <td><span class="status ${item.cohort_class === 'warm' ? 'completed' : 'queued'}">${escapeHtml(item.cohort_class === 'warm' ? t('cache.warm') : t('cache.cold'))}</span></td>
        <td>${escapeHtml(item.samples)} · ${escapeHtml(item.verified_samples)} ${t('cache.verified')}</td>
        <td class="progress-cell"><div class="hit-row"><div class="hitbar"><i data-bar-pct="${itemPct}"></i></div><small>${item.verified_cache_hit_rate == null ? t('cache.unverifiedMark') : `${(item.verified_cache_hit_rate * 100).toFixed(1)}%`}</small></div></td>
      </tr>`;
    }).join('') || `<tr><td colspan="5" class="pempty">${t('cache.noSamples')}</td></tr>`;
    applyMeters(tbody);
  }
}

/* ================= system (macOS Settings layout) ================= */
function srow(label, valueHtml) {
  return `<div class="srow"><dt>${escapeHtml(label)}</dt><dd>${valueHtml}</dd></div>`;
}
function pathButton(pathText, fallbackText = '—') {
  if (!pathText) return `<span class="mono-cell">${escapeHtml(fallbackText)}</span>`;
  return `<button type="button" class="srow-path" data-copy-path="${escapeHtml(pathText)}" title="${escapeHtml(pathText)}">${escapeHtml(pathText)}</button>`;
}
function boolSpan(value, yesText, noText) {
  return `<span class="${value ? 'bool-ok' : 'bool-bad'}">${value ? escapeHtml(yesText) : escapeHtml(noText)}</span>`;
}

function renderSystem() {
  const d = state.doctor;
  if (!d) return;

  // 1. Clean shortcut row linking to the dedicated #/agents OAuth & CLI hub.
  const allHarnesses = (d.harnesses || []).filter((row) => row.enabled !== false);
  const readyList = allHarnesses.filter((row) => row.available);
  const summaryEl = $('#sys-agents-summary');
  if (summaryEl) {
    summaryEl.textContent = t('sys.agentsSummary', { ready: readyList.length, total: allHarnesses.length });
    summaryEl.classList.toggle('empty-meta', readyList.length === 0);
  }
  const agentsPanel = $('#sys-agents-panel');
  if (agentsPanel) {
    const namesPreview = readyList.slice(0, 6).map((r) => r.name).join(' · ') + (readyList.length > 6 ? ` +${readyList.length - 6}` : '');
    agentsPanel.innerHTML = `<a class="sys-link-row" href="#/agents">
      <div class="sys-link-copy">
        <strong>${escapeHtml(namesPreview || t('sys.agentsNoneReady'))}</strong>
        <span>${escapeHtml(t('sys.agentsLinkDesc', { ready: readyList.length, total: allHarnesses.length }))}</span>
      </div>
      <span class="sys-link-cta">${escapeHtml(t('sys.agentsManageLink'))}</span>
    </a>`;
  }

  // Update Antigravity MCP one-click button state inside MCP card.
  const ag = d.antigravity || {};
  const agMcpBtn = $('#sys-ag-mcp-btn');
  if (agMcpBtn) {
    agMcpBtn.textContent = ag.mcp_configured
      ? `${t('agents.agMcpOn', { mode: ag.mcp_mode || 'lite' })} · ${t('agents.updateAgMcp')}`
      : t('agents.installAgMcp');
    agMcpBtn.classList.toggle('primary', !ag.mcp_configured);
    agMcpBtn.classList.toggle('subtle', Boolean(ag.mcp_configured));
  }

  // 2. Runtime Environment (balanced macOS inset grouped list — zero nested boxes).
  const codexVal = d.codex_path
    ? pathButton(d.codex_path)
    : `<span class="bool-bad">${escapeHtml(t('sys.no'))}</span>`;
  const agVal = ag.cli_path
    ? `${pathButton(ag.cli_path)}<span class="tag">${escapeHtml(ag.cli_kind || 'native')}</span>`
    : (ag.app_path ? pathButton(ag.app_path) : `<span class="bool-bad">${escapeHtml(t('sys.no'))}</span>`);
  const zcodeVal = d.zcode_available
    ? pathButton(d.zcode_path || t('sys.yes'))
    : `<span class="bool-bad">${escapeHtml(t('sys.no'))}</span>`;
  $('#sys-runtime').innerHTML =
    srow(t('sys.scheduler'), `<span class="${d.scheduler_role === 'active' ? 'bool-ok' : ''}">${escapeHtml(d.scheduler_role || '—')}</span>`) +
    srow(t('sys.defaultHarness'), `<span class="mono-cell">${escapeHtml(d.worker_harness || '—')}</span>`) +
    srow(t('sys.colGateway'), `<span class="mono-cell">${escapeHtml(d.default_gateway || '—')}</span>`) +
    srow(t('sys.antigravity'), agVal) +
    srow(t('sys.codex'), codexVal) +
    srow(t('sys.grokBuild'), (d.grok && d.grok.cli_path) ? pathButton(d.grok.cli_path) : `<span class="bool-bad">${escapeHtml(t('sys.no'))}</span>`) +
    srow(t('sys.zcode'), zcodeVal) +
    srow(t('sys.home'), pathButton(d.home)) +
    srow(t('sys.database'), pathButton(d.database));

  // 3. Concurrency & Cache Parameters (matching 8-row balanced inset grouped list).
  const b = d.root_budget_defaults || {};
  const lab = d.cache_lab || {};
  $('#sys-budget').innerHTML =
    srow(t('sys.concurrency'), `<b>${escapeHtml(d.max_concurrency ?? '—')}</b>`) +
    srow(t('sys.maxSub'), `${escapeHtml(b.max_concurrency ?? '—')}`) +
    srow(t('sys.maxAttempts'), `${escapeHtml(b.max_attempts ?? '—')}`) +
    srow(t('sys.maxRetries'), `${escapeHtml(b.max_retries ?? '—')} · ${escapeHtml(t('sys.maxEscalations'))} ${escapeHtml(b.max_escalations ?? '—')}`) +
    srow(t('sys.cacheAffinity'), boolSpan(lab.affinity_enabled, 'on', 'off')) +
    srow(t('sys.cacheWindow'), `${escapeHtml(lab.affinity_window_seconds ?? '—')} s`) +
    srow(t('sys.cacheWarm'), `${escapeHtml(lab.warm_window_seconds ?? '—')} s`) +
    srow(t('sys.cacheTarget'), lab.target_hit_rate != null ? `${Math.round(lab.target_hit_rate * 100)}% (≥ ${lab.min_warm_samples ?? '—'})` : '—');

  // 4. Gateways — clean Apple grouped rows.
  const catalogLabel = (g) => {
    const c = g.catalog || {};
    if (!c.available) return '';
    const parts = [`${c.model_count ?? '—'} models`];
    if (c.live_merged) parts.push(t('sys.liveMerged'));
    return parts.join(' · ');
  };
  $('#sys-gateways').innerHTML = (d.gateways || []).map((g) => {
    const ok = gwOk(g);
    const catText = catalogLabel(g);
    return `<div class="gw-row">
      <div class="gw-row-main">
        <span class="gw-status-dot ${ok ? 'ok' : 'bad'}" aria-hidden="true"></span>
        <div class="gw-row-info">
          <div class="gw-row-title">
            <strong>${escapeHtml(g.name)}</strong>
            ${g.default ? '<span class="default-chip">default</span>' : ''}
            ${g.enabled ? '' : '<span class="tag">disabled</span>'}
          </div>
          <div class="gw-row-sub">
            <span>${escapeHtml(g.response_mode === 'native' ? t('protocol.native') : t('protocol.translated'))}</span>
            ${catText ? `<span>· ${escapeHtml(catText)}</span>` : ''}
            ${(g.capabilities || []).map((c) => `<span class="cap-chip">${escapeHtml(c)}</span>`).join('')}
          </div>
        </div>
      </div>
      <div class="gw-row-right">
        <span class="reach-pill ${g.credential_configured ? 'yes' : 'no'}">${escapeHtml(g.credential_configured ? t('sys.yes') : t('sys.no'))}</span>
        <span class="reach-pill ${g.tcp_reachable ? 'yes' : 'no'}">TCP</span>
        <span class="reach-pill ${g.api_reachable ? 'yes' : 'no'}">API</span>
      </div>
    </div>`;
  }).join('') || `<p class="pempty">${t('overview.noGateway')}</p>`;

  const baseModels = d.allowed_models || [];
  const syncedModels = d.synced_models || [];
  const effectiveModels = effectiveModelsList(d);
  const syncedOnlySet = new Set(syncedModels.filter((m) => !baseModels.includes(m)));

  const funnel = $('#models-funnel');
  if (funnel) {
    const catalogCounts = (d.gateways || []).map((g) => (g.catalog && g.catalog.available && g.catalog.model_count) || 0);
    const upstream = Math.max(0, ...catalogCounts, syncedModels.length);
    funnel.innerHTML = [
      `<span class="chip" title="${escapeHtml(t('sys.funnelHint'))}">${escapeHtml(t('sys.allowCount', { n: effectiveModels.length }))}</span>`,
      upstream ? `<span class="chip">${escapeHtml(t('sys.catalogCount', { n: upstream }))}</span>` : '',
      `<span class="chip">${escapeHtml(t('sys.routeCount', { n: (d.model_routes || []).length }))}</span>`,
    ].join('');
  }

  const syncCard = $('#sys-model-sync-card');
  if (syncCard) {
    const metaParts = [
      t('sys.modelSyncMeta', { eff: effectiveModels.length, base: baseModels.length, synced: syncedModels.length }),
    ];
    if (d.synced_models_updated_at) metaParts.push(t('sys.modelSyncAt', { t: relTime(d.synced_models_updated_at) }));
    if ((d.synced_models_sources || []).length) metaParts.push(t('sys.modelSyncSources', { s: d.synced_models_sources.join(', ') }));
    const groups = groupModels(effectiveModels);
    const catalogHtml = `<details class="model-catalog-disclosure">
      <summary>${escapeHtml(t('sys.modelSyncBrowse', { n: effectiveModels.length }))}</summary>
      <div class="model-groups-grid">${groups.map(([grp, list]) => `
        <div class="model-group-block">
          <h4>${escapeHtml(grp)}<span>${list.length}</span></h4>
          <div class="model-chips">${list.map((m) => `<span class="model-chip ${syncedOnlySet.has(m) ? 'synced' : ''}">${escapeHtml(m)}</span>`).join('')}</div>
        </div>`).join('')}</div>
    </details>`;
    syncCard.innerHTML = `
      <div class="model-sync-head">
        <div class="model-sync-copy">
          <p>${escapeHtml(t('sys.modelSyncDesc'))}</p>
          <small>${escapeHtml(metaParts.join(' · '))}</small>
        </div>
        <div class="model-sync-actions">
          <button type="button" class="btn primary pill" id="sync-models-btn" data-sync-models="sync">${escapeHtml(t('sys.syncModelsBtn'))}</button>
          ${syncedModels.length ? `<button type="button" class="btn subtle pill" id="clear-synced-models-btn" data-sync-models="clear">${escapeHtml(t('sys.clearSyncedBtn'))}</button>` : ''}
        </div>
      </div>
      ${catalogHtml}
    `;
  }
  $('#sys-models').innerHTML = (d.model_routes || []).map((r) => `<tr>
    <td class="mono-cell">${escapeHtml(r.model)}</td>
    <td>${escapeHtml(r.provider || '—')}</td>
    <td>${escapeHtml(r.billing_class || '—')}</td>
    <td class="mono-cell">${escapeHtml(r.primary || '—')}</td>
    <td>${(r.fallback || []).length ? r.fallback.map(escapeHtml).join(', ') : '<small>—</small>'}</td>
    <td><div class="cap-chips">${(r.required_capabilities || []).length ? r.required_capabilities.map((c) => `<span class="cap-chip">${escapeHtml(c)}</span>`).join('') : '<span class="cap-chip none">—</span>'}</div></td>
    <td><span class="${r.routable ? 'routable-yes' : 'routable-no'}">${r.routable ? '✓' : '✗'}</span></td>
  </tr>`).join('') || `<tr><td colspan="7" class="pempty">—</td></tr>`;

  $('#sys-profiles').innerHTML = (d.worker_profiles || []).map((p) => `<tr>
    <td><b>${escapeHtml(p.name)}</b></td>
    <td><small>${escapeHtml(p.description || '—')}</small></td>
    <td class="model-cell"><small>${escapeHtml(p.model || '—')}</small></td>
    <td>${escapeHtml(p.reasoning_effort || '—')}</td>
    <td>${escapeHtml(p.gateway || 'auto')}</td>
    <td><div class="cap-chips">${(p.allowed_kinds || []).map((k) => `<span class="cap-chip">${escapeHtml(k)}</span>`).join('')}</div></td>
  </tr>`).join('');
}

/* ================= selects ================= */
function populateSelects() {
  const d = state.doctor;
  const models = effectiveModelsList(d);
  const routes = Object.fromEntries((d?.model_routes || []).map((item) => [item.model, item]));
  const grouped = groupModels(models);
  const optionsHtml = `<option value="">${t('opt.autoRoute')}</option>` + grouped.map(([group, list]) => {
    const inner = list.map((model) => {
      const r = routes[model];
      const suffix = r ? ` · ${r.provider || r.primary}${r.billing_class ? ` · ${r.billing_class}` : ''}${r.routable === false ? t('opt.notRoutable') : ''}` : '';
      return `<option value="${escapeHtml(model)}">${escapeHtml(model + suffix)}</option>`;
    }).join('');
    return `<optgroup label="${escapeHtml(group)}">${inner}</optgroup>`;
  }).join('');
  for (const id of ['quick-model', 'orchestrate-model', 'single-model', 'template-model', 'pattern-model']) {
    const select = $(`#${id}`);
    if (!select) continue;
    const previous = select.value;
    select.innerHTML = optionsHtml;
    select.value = models.includes(previous) || previous === '' ? previous : '';
  }

  const profiles = d?.worker_profiles || [];
  for (const id of ['orchestrate-profile', 'single-profile']) {
    const select = $(`#${id}`);
    if (!select) continue;
    const previous = select.value;
    select.innerHTML = `<option value="">${t('opt.noProfile')}</option>` + profiles.map((p) => `<option value="${escapeHtml(p.name)}">${escapeHtml(p.name)} · ${escapeHtml(p.model)} · ${escapeHtml(p.reasoning_effort)}</option>`).join('');
    select.value = profiles.some((p) => p.name === previous) ? previous : '';
  }

  const gateways = (d?.gateways || []).filter((g) => g.enabled);
  for (const id of ['quick-gateway', 'orchestrate-gateway', 'single-gateway', 'template-gateway', 'pattern-gateway']) {
    const select = $(`#${id}`);
    if (!select) continue;
    const previous = select.value;
    select.innerHTML = `<option value="">${t('opt.autoGateway')}</option>` + gateways.map((g) => {
      const protocol = g.response_mode === 'native' ? t('protocol.native') : t('protocol.translated');
      return `<option value="${escapeHtml(g.name)}">${escapeHtml(g.name)} · ${protocol}</option>`;
    }).join('');
    select.value = gateways.some((g) => g.name === previous) ? previous : '';
  }

  const rows = (d?.harnesses || []).filter((row) => row.enabled !== false);
  const harnessOptions = rows.length
    ? rows
    : [
        { name: 'codex', description: 'Codex', available: codexOk() },
        { name: 'zcode', description: 'ZCode', available: zcodeOk() },
      ];

  const singleHarness = $('#single-harness');
  if (singleHarness) {
    const previous = singleHarness.value || preferredAvailableHarness();
    singleHarness.innerHTML = harnessOptions.map((row) => {
      const mark = row.available ? '' : ' · unavailable';
      const label = row.description ? `${row.name} · ${row.description}${mark}` : `${row.name}${mark}`;
      return `<option value="${escapeHtml(row.name)}">${escapeHtml(label)}</option>`;
    }).join('');
    singleHarness.value = harnessOptions.some((row) => row.name === previous)
      ? previous
      : (harnessOptions[0]?.name || 'codex');
  }

  for (const id of ['quick-harness', 'template-harness', 'pattern-harness']) {
    const select = $(`#${id}`);
    if (!select) continue;
    const previous = select.value;
    select.innerHTML = `<option value="">${t('opt.autoRoute')}</option>` + harnessOptions.map((row) => {
      const mark = row.available ? '' : ' · unavailable';
      const label = row.description ? `${row.name} · ${row.description}${mark}` : `${row.name}${mark}`;
      return `<option value="${escapeHtml(row.name)}">${escapeHtml(label)}</option>`;
    }).join('');
    select.value = harnessOptions.some((row) => row.name === previous) || previous === '' ? previous : '';
  }
  syncHarnessFields();
  populateTemplates();
}

async function populateTemplates() {
  await ensureTemplates();
  if (!templateById(state.selectedTemplateId) && state.templates[0]) {
    state.selectedTemplateId = state.templates[0].id;
  }
  renderDlgTemplatePicker();
  if (state.view === 'patterns') renderPatterns();
}

function renderDlgTemplatePicker() {
  renderPatternFilters($('#dlg-pattern-filters'), state.dlgTemplateCategory, (cat) => {
    state.dlgTemplateCategory = cat;
    renderDlgTemplatePicker();
  });
  renderPatternCards($('#dlg-pattern-gallery'), state.selectedTemplateId, state.dlgTemplateCategory);
  $('#dlg-pattern-gallery')?.querySelectorAll('[data-template-id]').forEach((btn) => {
    btn.addEventListener('click', () => syncTemplateSelection(btn.dataset.templateId));
  });
  syncTemplateSelection(state.selectedTemplateId, { persist: false });
}

/* ================= drawer (human-first result viewer) ================= */
function renderReadableSummary(task) {
  const sections = [];
  if (task.error) {
    sections.push(`<div><h3>${escapeHtml(t('detail.errorHead'))}</h3><div class="summary-callout error">${escapeHtml(task.error)}</div></div>`);
  }
  const res = task.result;
  if (res && typeof res === 'object') {
    if (res.summary) {
      sections.push(`<div><h3>${escapeHtml(t('detail.summaryHead'))}</h3><div class="summary-callout">${escapeHtml(res.summary)}</div></div>`);
    }
    if (Array.isArray(res.changed_files) && res.changed_files.length) {
      sections.push(`<div><h3>${escapeHtml(t('detail.filesHead'))}</h3><div class="file-pills">${res.changed_files.map((f) => `<span class="file-pill">${escapeHtml(f)}</span>`).join('')}</div></div>`);
    }
    if (Array.isArray(res.evidence) && res.evidence.length) {
      sections.push(`<div><h3>${escapeHtml(t('detail.evidenceHead'))}</h3><ul class="evidence-list">${res.evidence.map((ev) => `
        <li class="evidence-item">
          <span class="evidence-loc">${escapeHtml(ev.file || '')}${ev.line != null ? `:${escapeHtml(ev.line)}` : ''}</span>
          <p>${escapeHtml(ev.finding || '')}</p>
        </li>
      `).join('')}</ul></div>`);
    }
    if (Array.isArray(res.tests) && res.tests.length) {
      sections.push(`<div><h3>${escapeHtml(t('detail.testsHead'))}</h3><ul class="evidence-list">${res.tests.map((item) => `
        <li class="evidence-item">
          <span class="evidence-loc">${escapeHtml(item.command || '')} · ${escapeHtml(item.status || '')}</span>
          <p>${escapeHtml(item.summary || '')}</p>
        </li>
      `).join('')}</ul></div>`);
    }
    if (Array.isArray(res.risks) && res.risks.length) {
      sections.push(`<div><h3>${escapeHtml(t('detail.risksHead'))}</h3><ul class="plain-list">${res.risks.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ul></div>`);
    }
    if (Array.isArray(res.followups) && res.followups.length) {
      sections.push(`<div><h3>${escapeHtml(t('detail.followupsHead'))}</h3><ul class="plain-list">${res.followups.map((f) => `<li>${escapeHtml(f)}</li>`).join('')}</ul></div>`);
    }
    if (!sections.length) {
      sections.push(`<div><h3>${escapeHtml(t('detail.summaryHead'))}</h3><pre class="code">${prettyJson(res)}</pre></div>`);
    }
  } else if (typeof res === 'string' && res.trim()) {
    sections.push(`<div><h3>${escapeHtml(t('detail.summaryHead'))}</h3><div class="summary-callout">${escapeHtml(res)}</div></div>`);
  } else if (!task.error) {
    sections.push(`<div class="summary-callout waiting">${escapeHtml(t('detail.waitingWorker'))}</div>`);
  }
  return `<div class="summary-stack">${sections.join('')}</div>`;
}

async function loadTask(taskId, silent = false) {
  try {
    const [task, events] = await Promise.all([
      api(`/api/tasks/${encodeURIComponent(taskId)}`),
      api(`/api/tasks/${encodeURIComponent(taskId)}/events?limit=120`),
    ]);
    state.selected = taskId;
    $('#task-drawer').classList.add('open');
    $('#task-drawer').setAttribute('aria-hidden', 'false');
    $('#drawer-backdrop').hidden = false;
    $('#detail-kind').textContent = task.profile || roleLabel(task.kind);
    $('#detail-title').textContent = task.name || task.id;
    $('#detail-objective').textContent = task.objective;

    const protocol = task.response_mode === 'native' ? t('protocol.native') : (task.response_mode === 'translated' ? t('protocol.translated') : null);
    $('#detail-meta').innerHTML = [
      statusLabel(task.status),
      task.harness && `${t('meta.harness')} ${task.harness}`,
      task.profile && `${t('meta.profile')} ${task.profile}`,
      `${t('meta.model')} ${task.model}`,
      task.gateway && `${t('meta.gateway')} ${task.gateway}`,
      protocol,
      task.sandbox,
      fmtAbs(task.created_at),
      task.worktree_path,
      task.backend_session_id && `${t('meta.session')} ${task.backend_session_id}`,
      task.pid && `PID ${task.pid}`,
    ].filter(Boolean).map((v) => `<span>${escapeHtml(v)}</span>`).join('');

    const actions = [];
    if (task.status === 'awaiting_approval') {
      actions.push(`<button type="button" class="btn approve pill" data-approve="${escapeHtml(task.id)}" data-approval-id="${escapeHtml(task.approval_id || '')}" data-scope-digest="${escapeHtml(task.approval_scope_digest || '')}">${t('action.approve')}</button>`);
    }
    if (!['completed', 'failed', 'cancelled', 'blocked', 'orphaned'].includes(task.status)) {
      actions.push(`<button type="button" class="btn danger pill" data-cancel="${escapeHtml(task.id)}">${t('action.cancel')}</button>`);
    }
    if (['failed', 'blocked'].includes(task.status) && task.fallback_gateway && ['plan', 'explore', 'review'].includes(task.kind)) {
      actions.push(`<button type="button" class="btn pill" data-fallback="${escapeHtml(task.id)}">${escapeHtml(t('action.fallback', { gw: task.fallback_gateway }))}</button>`);
    }
    if ((['failed', 'blocked'].includes(task.status) || task.schema?.valid === false) && ['explore', 'review'].includes(task.kind)) {
      actions.push(`<button type="button" class="btn pill" data-escalate="${escapeHtml(task.id)}">${t('action.escalate')}</button>`);
    }
    $('#detail-actions').innerHTML = actions.join('');
    $('#detail-summary-view').innerHTML = renderReadableSummary(task);
    $('#detail-route').innerHTML = prettyJson(task.route_audit, t('detail.noRoute'));
    $('#detail-result').innerHTML = prettyJson(task.result, task.error || t('detail.waitingWorker'));
    $('#detail-governance').innerHTML = prettyJson({
      approval: task.approval_scope || null,
      approval_scope_digest: task.approval_scope_digest || null,
      budget: task.budget || null,
      schema: task.schema || null,
      cache: task.cache_audit || null,
    });
    $('#detail-events').innerHTML = events.events.slice().reverse().map((ev) => `<div class="event ${escapeHtml(ev.event_type)}">
      <strong>${escapeHtml(ev.event_type)}</strong><small>${escapeHtml(fmtAbs(ev.created_at))} · ${escapeHtml(relTime(ev.created_at))}</small>
    </div>`).join('') || `<p class="pempty">${t('detail.noEvents')}</p>`;
  } catch (error) {
    if (!silent) toast(error.message, true);
  }
}

function closeDrawer() {
  state.selected = null;
  $('#task-drawer').classList.remove('open');
  $('#task-drawer').setAttribute('aria-hidden', 'true');
  $('#drawer-backdrop').hidden = true;
}

/* ================= Spotlight command palette ================= */
function paletteActions() {
  const actions = [
    { group: 'palette.actions', icon: '+', label: t('palette.newTask'), hint: '', run: () => openTaskDialog() },
    { group: 'palette.actions', icon: '◐', label: t('palette.toggleTheme'), hint: state.theme === 'dark' ? 'Light' : 'Dark', run: () => applyTheme(state.theme === 'dark' ? 'light' : 'dark', { notify: true }) },
    { group: 'palette.actions', icon: '⟳', label: t('top.refresh'), hint: '', run: () => refresh() },
  ];
  for (const v of Object.keys(VIEWS)) {
    actions.push({ group: 'palette.actions', icon: '→', label: t('palette.goto', { view: t(VIEWS[v].title) }), hint: `#/${v}`, run: () => { location.hash = `#/${v}`; } });
  }
  actions.push({
    group: 'palette.actions',
    icon: '◎',
    label: t('palette.gotoCache'),
    hint: '#/cachelab',
    run: () => { state.sysTab = 'cache'; location.hash = '#/cachelab'; },
  });
  return actions;
}

function openPalette() {
  $('#palette').showModal();
  $('#palette-search').value = '';
  renderPalette('');
  $('#palette-search').focus();
}

function renderPalette(query) {
  const q = query.trim().toLowerCase();
  const actions = paletteActions().filter((a) => !q || a.label.toLowerCase().includes(q));
  const tasks = state.tasks
    .filter((task) => q && `${task.id} ${task.objective} ${task.profile || ''} ${task.model}`.toLowerCase().includes(q))
    .slice(0, 8)
    .map((task) => ({
      group: 'palette.tasks',
      icon: (task.profile || roleLabel(task.kind)).slice(0, 1).toUpperCase(),
      label: task.objective,
      hint: shortId(task.id),
      run: () => loadTask(task.id),
    }));
  const items = [...actions, ...tasks];
  state.paletteItems = items;
  state.paletteIndex = Math.min(state.paletteIndex, Math.max(0, items.length - 1));
  const list = $('#palette-list');
  if (!items.length) {
    list.innerHTML = `<div class="pempty">${t('palette.noResult')}</div>`;
    return;
  }
  let lastGroup = null;
  list.innerHTML = items.map((item, i) => {
    const header = item.group !== lastGroup ? `<div class="pgroup">${t(item.group)}</div>` : '';
    lastGroup = item.group;
    return `${header}<button type="button" class="pitem ${i === state.paletteIndex ? 'sel' : ''}" data-pi="${i}">
      <span class="pico">${escapeHtml(item.icon)}</span><span class="plabel">${escapeHtml(item.label)}</span><span class="phint">${escapeHtml(item.hint)}</span>
    </button>`;
  }).join('');
}

/* ================= data refresh ================= */
async function refresh(silent = false) {
  try {
    const cacheQs = new URLSearchParams();
    if (state.cacheModel) cacheQs.set('model', state.cacheModel);
    if (state.cacheWindow) cacheQs.set('window_seconds', String(state.cacheWindow));
    const cacheUrl = `/api/cache-metrics${cacheQs.toString() ? `?${cacheQs.toString()}` : ''}`;
    const [doctor, tasks, cache, runsPayload] = await Promise.all([
      api('/api/doctor'),
      api('/api/tasks?limit=500'),
      api(cacheUrl),
      api('/api/runs?limit=12').catch(() => ({ runs: [] })),
    ]);
    state.doctor = doctor;
    state.tasks = tasks.tasks || [];
    state.cache = cache;
    state.runs = runsPayload.runs || [];
    if (state.runs.length && state.view === 'overview') {
      const details = await Promise.all(
        state.runs.slice(0, 4).map((r) => api(`/api/runs/${encodeURIComponent(r.run_id)}`).catch(() => null)),
      );
      details.forEach((d) => { if (d && d.run_id) state.runDetails[d.run_id] = d; });
    }
    if (!silent && state.view === 'agents') {
      await fetchAuthStatus(true);
    }
    state.lastSync = Date.now();
    seedWorkspacesFromTasks();
    updateMetrics();
    renderCurrentView();
    updateHealth();
    populateSelects();
    if (state.selected) await loadTask(state.selected, true);
    if (!silent) toast(t('toast.refreshed'));
  } catch (error) {
    updateHealth();
    if (!silent) toast(error.message, true);
  }
}

/* ================= form submissions ================= */
async function submitQuickDispatch() {
  const objective = $('#quick-objective').value.trim();
  const workspace = $('#quick-workspace').value.trim();
  if (!objective || !workspace) return toast(t('toast.needObjective'), true);
  if (!anyHarnessOk()) return toast(t('gw.needHarness'), true);

  rememberWorkspace(workspace);
  const mode = $('#quick-mode').value || 'auto_readonly';
  const chosenHarness = $('#quick-harness').value || '';
  const model = $('#quick-model').value || '';
  const gateway = $('#quick-gateway').value || null;
  const preset = state.quickPreset;

  try {
    if (preset === 'explore') {
      const harness = chosenHarness || preferredAvailableHarness();
      const info = harnessInfo(harness);
      const gatewayless = harness === 'zcode' || Boolean(info?.gatewayless);
      const payload = {
        objective,
        workspace,
        kind: 'explore',
        harness,
        model,
        gateway: gatewayless ? null : gateway,
        execution_channel: 'lightworker_worker',
        mode,
      };
      const result = await api('/api/tasks', { method: 'POST', body: JSON.stringify(payload) });
      $('#quick-objective').value = '';
      toast(t('toast.workerQueued', { id: result.task_id }));
      await refresh(true);
      await loadTask(result.task_id);
      return;
    }
    if (preset === 'orchestrate') {
      const payload = { objective, workspace, mode, model, gateway, max_tasks: 6 };
      const result = await api('/api/orchestrate', { method: 'POST', body: JSON.stringify(payload) });
      $('#quick-objective').value = '';
      toast(t('toast.orchQueued', { id: result.root_task_id }));
      await refresh(true);
      await loadTask(result.root_task_id);
      return;
    }
    const templateId = preset === 'maker_checker' ? 'generate_review' : 'google_adk_graph';
    const result = await api('/api/templates/run', {
      method: 'POST',
      body: JSON.stringify({
        template_id: templateId,
        objective,
        workspace,
        mode,
        harness: chosenHarness || null,
        model: model || null,
        gateway,
      }),
    });
    $('#quick-objective').value = '';
    const follow = result.root_task_id || result.root_id || (result.tasks && result.tasks[0] && result.tasks[0].task_id);
    toast(t('toast.templateQueued', { id: follow || templateId }));
    await refresh(true);
    if (follow) await loadTask(follow);
  } catch (error) {
    toast(error.message, true);
  }
}

async function submitOrchestration() {
  const payload = {
    objective: $('#orchestrate-objective').value.trim(),
    workspace: $('#orchestrate-workspace').value.trim(),
    mode: $('#orchestrate-mode').value,
    model: $('#orchestrate-model').value,
    profile: $('#orchestrate-profile').value || null,
    max_tasks: Number($('#orchestrate-max').value),
    gateway: $('#orchestrate-gateway').value || null,
    context_pack: $('#orchestrate-context-pack').value || null,
  };
  if (!payload.objective || !payload.workspace) return toast(t('toast.needObjective'), true);
  rememberWorkspace(payload.workspace);
  try {
    const result = await api('/api/orchestrate', { method: 'POST', body: JSON.stringify(payload) });
    $('#task-dialog').close();
    toast(t('toast.orchQueued', { id: result.root_task_id }));
    await refresh(true);
    await loadTask(result.root_task_id);
  } catch (error) {
    toast(error.message, true);
  }
}

async function runTemplatePayload(payload, { closeDialog = false } = {}) {
  if (!payload.template_id) return toast(t('patterns.needTemplate'), true);
  if (!payload.objective || !payload.workspace) return toast(t('toast.needObjective'), true);
  rememberWorkspace(payload.workspace);
  try {
    const result = await api('/api/templates/run', { method: 'POST', body: JSON.stringify(payload) });
    if (closeDialog) $('#task-dialog').close();
    const follow = result.root_task_id || result.root_id || (result.tasks && result.tasks[0] && result.tasks[0].task_id);
    toast(t('toast.templateQueued', { id: follow || payload.template_id }));
    await refresh(true);
    if (follow) await loadTask(follow);
  } catch (error) {
    toast(error.message, true);
  }
}

async function submitTemplate() {
  await runTemplatePayload({
    template_id: $('#template-id').value || state.selectedTemplateId,
    objective: $('#template-objective').value.trim(),
    workspace: $('#template-workspace').value.trim(),
    mode: $('#template-mode').value,
    harness: $('#template-harness').value || null,
    model: $('#template-model').value || null,
    gateway: $('#template-gateway').value || null,
    max_tasks: Number($('#template-max').value) || null,
  }, { closeDialog: true });
}

async function submitPattern() {
  await runTemplatePayload({
    template_id: state.selectedTemplateId,
    objective: $('#pattern-objective').value.trim(),
    workspace: $('#pattern-workspace').value.trim(),
    mode: $('#pattern-mode').value,
    harness: $('#pattern-harness').value || null,
    model: $('#pattern-model').value || null,
    gateway: $('#pattern-gateway').value || null,
    max_tasks: Number($('#pattern-max').value) || null,
  });
}

async function submitSingle() {
  const success = $('#single-success').value.trim();
  const payload = {
    objective: $('#single-objective').value.trim(),
    workspace: $('#single-workspace').value.trim(),
    kind: $('#single-kind').value,
    harness: $('#single-harness').value,
    profile: $('#single-profile').value || null,
    model: $('#single-model').value,
    gateway: $('#single-gateway').value || null,
    execution_channel: $('#single-channel').value,
    required_capabilities: $('#single-capabilities').value.split(',').map((v) => v.trim()).filter(Boolean),
    reasoning_effort: $('#single-effort').value || null,
    mode: $('#single-mode').value,
    timeout_seconds: Number($('#single-timeout').value),
    success_criteria: success ? [success] : [],
    context_pack: $('#single-context-pack').value || null,
  };
  if (!payload.objective || !payload.workspace) return toast(t('toast.needObjective'), true);
  rememberWorkspace(payload.workspace);
  const info = harnessInfo(payload.harness);
  const gatewayless = payload.harness === 'zcode' || Boolean(info?.gatewayless);
  if (gatewayless && payload.gateway) payload.gateway = null;
  if (!harnessAvailable(payload.harness)) {
    return toast(
      payload.harness === 'zcode' ? t('gw.needZcode')
        : payload.harness === 'codex' ? t('gw.needCodexForTask')
          : t('gw.needAgent'),
      true,
    );
  }
  try {
    const result = await api('/api/tasks', { method: 'POST', body: JSON.stringify(payload) });
    $('#task-dialog').close();
    toast(t('toast.workerQueued', { id: result.task_id }));
    await refresh(true);
    await loadTask(result.task_id);
  } catch (error) {
    toast(error.message, true);
  }
}

/* ================= delegated actions ================= */
document.addEventListener('click', async (event) => {
  const wsChip = event.target.closest('[data-pick-ws]');
  if (wsChip) {
    applyWorkspaceValue(wsChip.dataset.pickWs);
    return;
  }
  const copyPathBtn = event.target.closest('[data-copy-path]');
  if (copyPathBtn) {
    const val = copyPathBtn.dataset.copyPath;
    try {
      await navigator.clipboard.writeText(val);
      toast(t('sys.pathCopied'));
    } catch (_err) {
      toast(val);
    }
    return;
  }
  const copyMcpBtn = event.target.closest('[data-copy-mcp-lite]');
  if (copyMcpBtn) {
    const cmd = `python -m lightworker mcp-config --lite --format ${state.mcpFormat || 'antigravity'}`;
    try {
      await navigator.clipboard.writeText(cmd);
      toast(t('sys.mcpCmdCopied'));
    } catch (_err) {
      toast(cmd);
    }
    return;
  }
  const copyCmdBtn = event.target.closest('[data-copy-cmd]');
  if (copyCmdBtn) {
    const cmd = copyCmdBtn.dataset.copyCmd || '';
    try {
      await navigator.clipboard.writeText(cmd);
      toast(t('sys.cmdCopied'));
    } catch (_err) {
      toast(cmd);
    }
    return;
  }
  const agMcpBtn = event.target.closest('[data-ag-mcp]');
  if (agMcpBtn) {
    if (state.agMcpBusy) return;
    const remove = agMcpBtn.dataset.agMcp === 'remove';
    state.agMcpBusy = true;
    agMcpBtn.disabled = true;
    if (state.view === 'agents') renderAgents();
    try {
      await api('/api/integrations/antigravity/mcp', {
        method: 'POST',
        body: JSON.stringify({ lite: true, remove }),
      });
      toast(t(remove ? 'agents.agMcpRemoved' : 'agents.agMcpInstalled'));
      await Promise.all([refresh(true), fetchAuthStatus(true)]);
    } catch (error) {
      toast(error.message, true);
    } finally {
      state.agMcpBusy = false;
      agMcpBtn.disabled = false;
      if (state.view === 'agents') renderAgents();
    }
    return;
  }
  const authLoginBtn = event.target.closest('[data-auth-login]');
  if (authLoginBtn) {
    const target = authLoginBtn.dataset.authLogin;
    const source = authLoginBtn.dataset.authSource || 'cli';
    const reauth = authLoginBtn.dataset.authReauth === '1';
    const device = authLoginBtn.dataset.authDevice === '1';
    const account_id = authLoginBtn.dataset.authId || null;
    authLoginBtn.disabled = true;
    try {
      const res = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ target, source, reauth, device, account_id }),
      });
      toast(t('agents.loginLaunched', { cmd: res.command || target }));
    } catch (error) {
      toast(error.message, true);
    } finally {
      authLoginBtn.disabled = false;
    }
    return;
  }
  const authUseBtn = event.target.closest('[data-auth-use]');
  if (authUseBtn) {
    const provider = authUseBtn.dataset.authUse;
    const account_id = authUseBtn.dataset.authId;
    authUseBtn.disabled = true;
    try {
      await api('/api/auth/use', {
        method: 'POST',
        body: JSON.stringify({ provider, account_id }),
      });
      toast(t('agents.accountSwitched', { provider, id: account_id }));
      await fetchAuthStatus(true);
    } catch (error) {
      toast(error.message, true);
    } finally {
      authUseBtn.disabled = false;
    }
    return;
  }
  const syncModelsBtn = event.target.closest('[data-sync-models]');
  if (syncModelsBtn) {
    const action = syncModelsBtn.dataset.syncModels || 'sync';
    syncModelsBtn.disabled = true;
    if (action === 'sync') syncModelsBtn.textContent = t('sys.syncingModels');
    try {
      const res = await api('/api/models/sync', {
        method: 'POST',
        body: JSON.stringify({ action }),
      });
      toast(action === 'clear'
        ? t('sys.modelClearedBadge')
        : t('sys.modelSyncedBadge', { total: res.synced_count ?? 0, eff: res.effective_count ?? 0 }));
      await refresh(true);
    } catch (error) {
      toast(error.message, true);
    } finally {
      syncModelsBtn.disabled = false;
    }
    return;
  }
  const cacheModelRow = event.target.closest('[data-pick-cache-model]');
  if (cacheModelRow) {
    const picked = cacheModelRow.dataset.pickCacheModel || '';
    state.cacheModel = state.cacheModel === picked ? '' : picked;
    fetchCacheMetrics().catch((err) => toast(err.message, true));
    return;
  }
  const sendNoteBtn = event.target.closest('[data-send-run-note]');
  if (sendNoteBtn) {
    const runId = sendNoteBtn.dataset.sendRunNote;
    const input = document.querySelector(`[data-run-note-input="${CSS.escape(runId)}"]`);
    const body = input ? input.value.trim() : '';
    if (!body) return;
    try {
      await api(`/api/runs/${encodeURIComponent(runId)}/notes`, { method: 'POST', body: JSON.stringify({ body }) });
      if (input) input.value = '';
      toast(t('overview.runNoteSent'));
      await refresh(true);
    } catch (error) {
      toast(error.message, true);
    }
    return;
  }
  const copyBtn = event.target.closest('[data-copy-init]');
  if (copyBtn) {
    const cmd = 'python -m lightworker init && python -m lightworker doctor';
    try {
      await navigator.clipboard.writeText(cmd);
      toast(t('ready.copied'));
    } catch (_err) {
      toast(cmd);
    }
    return;
  }
  const statusChip = event.target.closest('.fchip[data-status]');
  if (statusChip) {
    state.status = statusChip.dataset.status;
    renderTasks();
    return;
  }
  const open = event.target.closest('[data-open-task]');
  if (open) return loadTask(open.dataset.openTask);
  if (event.target.closest('[data-open-new]')) return openTaskDialog();

  const approve = event.target.closest('[data-approve]');
  if (approve) {
    const body = { approval_id: approve.dataset.approvalId || null, scope_digest: approve.dataset.scopeDigest || null };
    try {
      await api(`/api/tasks/${encodeURIComponent(approve.dataset.approve)}/approve`, { method: 'POST', body: JSON.stringify(body) });
      toast(t('toast.approved'));
      await refresh(true);
    } catch (error) {
      toast(error.message, true);
    }
    return;
  }
  const cancel = event.target.closest('[data-cancel]');
  if (cancel && confirm(t('confirm.cancel'))) {
    try {
      await api(`/api/tasks/${encodeURIComponent(cancel.dataset.cancel)}/cancel`, { method: 'POST', body: '{}' });
      toast(t('toast.cancelSent'));
      await refresh(true);
    } catch (error) {
      toast(error.message, true);
    }
    return;
  }
  const fallback = event.target.closest('[data-fallback]');
  if (fallback && confirm(t('confirm.fallback'))) {
    try {
      const result = await api(`/api/tasks/${encodeURIComponent(fallback.dataset.fallback)}/retry-fallback`, { method: 'POST', body: '{}' });
      toast(t('toast.fallbackQueued', { id: result.task_id }));
      await refresh(true);
      await loadTask(result.task_id);
    } catch (error) {
      toast(error.message, true);
    }
    return;
  }
  const escalate = event.target.closest('[data-escalate]');
  if (escalate && confirm(t('confirm.escalate'))) {
    try {
      const result = await api(`/api/tasks/${encodeURIComponent(escalate.dataset.escalate)}/escalate`, { method: 'POST', body: '{}' });
      toast(t('toast.escalateQueued', { id: result.task_id }));
      await refresh(true);
      await loadTask(result.task_id);
    } catch (error) {
      toast(error.message, true);
    }
  }
});

document.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && event.target.closest('.kcard, .recent-item')) {
    event.target.closest('.kcard, .recent-item').click();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    if ($('#palette').open) $('#palette').close();
    else openPalette();
    return;
  }
  if (event.key === 'Escape') closeDrawer();
});

/* ================= wiring ================= */
$$('.nav-link').forEach((a) => a.addEventListener('click', (event) => {
  event.preventDefault();
  location.hash = a.getAttribute('href');
}));

$$('.theme-btn').forEach((btn) => btn.addEventListener('click', () => {
  applyTheme(btn.dataset.themeChoice, { notify: true });
}));

$$('.lang-btn').forEach((button) => button.addEventListener('click', () => {
  state.lang = button.dataset.lang;
  localStorage.setItem('lw-lang', state.lang);
  applyI18n();
  updateMetrics();
  renderCurrentView();
  updateHealth();
  populateSelects();
  renderRecentWorkspaceChips();
  if (state.selected) loadTask(state.selected, true);
  toast(t(state.lang === 'zh' ? 'toast.langZh' : 'toast.langEn'));
}));

$$('.preset-pill').forEach((btn) => btn.addEventListener('click', () => {
  state.quickPreset = btn.dataset.preset;
  localStorage.setItem('lw-preset', state.quickPreset);
  $$('.preset-pill').forEach((item) => item.classList.toggle('active', item === btn));
}));

$$('.sys-tab').forEach((btn) => btn.addEventListener('click', () => {
  applySysTab(btn.dataset.systab);
}));

$$('.mcp-fmt-btn').forEach((btn) => btn.addEventListener('click', () => {
  const fmt = btn.dataset.mcpFmt;
  state.mcpFormat = ['antigravity', 'json', 'toml', 'opencode'].includes(fmt) ? fmt : 'antigravity';
  $$('.mcp-fmt-btn').forEach((b) => b.classList.toggle('active', b === btn));
  const code = $('#mcp-lite-cmd');
  if (code) code.textContent = `python -m lightworker mcp-config --lite --format ${state.mcpFormat}`;
}));

authRefreshButtons.forEach((btn) => btn.addEventListener('click', () => fetchAuthStatus(true, { notify: true })));
$$('[data-codex-mode]').forEach((btn) => btn.addEventListener('click', () => {
  if (!codexMcpState().writable) return;
  state.codexMcpMode = btn.dataset.codexMode;
  renderCodexMcp();
}));
$$('[data-codex-mcp]').forEach((btn) => btn.addEventListener('click', () => configureCodexMcp(btn.dataset.codexMcp === 'remove')));
$$('[data-grok-mode]').forEach((btn) => btn.addEventListener('click', () => {
  if (!grokMcpState().writable) return;
  state.grokMcpMode = btn.dataset.grokMode;
  renderGrokMcp();
}));
$$('[data-grok-mcp]').forEach((btn) => btn.addEventListener('click', () => configureGrokMcp(btn.dataset.grokMcp === 'remove')));
$$('[data-opencode-mode]').forEach((btn) => btn.addEventListener('click', () => {
  if (!opencodeMcpState().writable) return;
  state.opencodeMcpMode = btn.dataset.opencodeMode;
  renderOpencodeMcp();
}));
$$('[data-opencode-mcp]').forEach((btn) => btn.addEventListener('click', () => configureOpencodeMcp(btn.dataset.opencodeMcp === 'remove')));
$$('[data-claude-mode]').forEach((btn) => btn.addEventListener('click', () => {
  if (!claudeMcpState().writable) return;
  state.claudeMcpMode = btn.dataset.claudeMode;
  renderClaudeMcp();
}));
$$('[data-claude-mcp]').forEach((btn) => btn.addEventListener('click', () => configureClaudeMcp(btn.dataset.claudeMcp === 'remove')));
$$('[data-workbuddy-mode]').forEach((btn) => btn.addEventListener('click', () => {
  state.workbuddyMcpMode = btn.dataset.workbuddyMode;
  renderWorkbuddyMcp();
}));
$$('[data-workbuddy-mcp]').forEach((btn) => btn.addEventListener('click', () => configureWorkbuddyMcp(btn.dataset.workbuddyMcp === 'remove')));
$$('[data-dsh-mode]').forEach((btn) => btn.addEventListener('click', () => {
  if (!dshIntegrationState().writable) return;
  state.dshMcpMode = btn.dataset.dshMode;
  renderDshMcp();
}));
$$('[data-dsh-mcp]').forEach((btn) => btn.addEventListener('click', () => configureDshBundle(btn.dataset.dshMcp === 'remove')));
$('#cache-model-filter')?.addEventListener('change', (event) => {
  state.cacheModel = event.target.value || '';
  fetchCacheMetrics().catch((err) => toast(err.message, true));
});
$$('.cache-win-btn').forEach((btn) => btn.addEventListener('click', () => {
  state.cacheWindow = Number(btn.dataset.cacheWin) || 3600;
  fetchCacheMetrics().catch((err) => toast(err.message, true));
}));

$$('.view-btn').forEach((button) => button.addEventListener('click', () => {
  state.boardList = button.dataset.view;
  localStorage.setItem('lw-view', state.boardList);
  $$('.view-btn').forEach((b) => b.classList.toggle('active', b === button));
  renderTasks();
}));

$$('#task-form-shell .tab').forEach((button) => button.addEventListener('click', () => {
  $$('#task-form-shell .tab').forEach((item) => item.classList.toggle('active', item === button));
  $$('#task-form-shell .tab-pane').forEach((pane) => { pane.hidden = pane.id !== `pane-${button.dataset.tab}`; });
  syncDialogWidth();
  if (button.dataset.tab === 'template') populateTemplates();
}));

$$('.dtab').forEach((button) => button.addEventListener('click', () => {
  $$('.dtab').forEach((item) => item.classList.toggle('active', item === button));
  $$('.dpane').forEach((pane) => { pane.hidden = pane.dataset.dpane !== button.dataset.dtab; });
}));

$('#quick-objective')?.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
    event.preventDefault();
    submitQuickDispatch();
  }
});
$('#quick-workspace')?.addEventListener('input', renderRecentWorkspaceChips);
$('#quick-submit')?.addEventListener('click', submitQuickDispatch);
$('#search-input')?.addEventListener('input', (event) => { state.search = event.target.value; renderTasks(); });

function syncHarnessFields() {
  const harness = $('#single-harness')?.value || 'codex';
  const info = harnessInfo(harness);
  const gatewayless = harness === 'zcode' || Boolean(info?.gatewayless);
  const nativeOption = $('#single-channel')?.querySelector('option[value="native_subagent"]');
  if (gatewayless) {
    $('#single-channel').value = 'lightworker_worker';
    if (nativeOption) nativeOption.disabled = true;
  } else if (nativeOption) {
    nativeOption.disabled = false;
  }
  $('#single-gateway').disabled = gatewayless;
  const submit = $('#submit-single');
  if (submit) {
    const ok = harnessAvailable(harness);
    submit.title = ok ? '' : (
      harness === 'zcode' ? t('gw.needZcode')
        : harness === 'codex' ? t('gw.needCodexForTask')
          : t('gw.needAgent')
    );
  }
}

$('#single-harness')?.addEventListener('change', syncHarnessFields);
$('#single-channel')?.addEventListener('change', () => {
  if ($('#single-channel').value === 'native_subagent') $('#single-harness').value = 'codex';
  syncHarnessFields();
});

function syncDialogWidth() {
  const active = $('#task-form-shell .tab.active')?.dataset.tab;
  $('#task-dialog')?.classList.toggle('modal-wide', active === 'template');
}

function openTaskDialog(tab = null) {
  if (tab) {
    $$('#task-form-shell .tab').forEach((item) => item.classList.toggle('active', item.dataset.tab === tab));
    $$('#task-form-shell .tab-pane').forEach((pane) => { pane.hidden = pane.id !== `pane-${tab}`; });
  }
  syncWorkspaceSuggestions();
  $('#task-dialog').showModal();
  syncDialogWidth();
  if (($('#task-form-shell .tab.active')?.dataset.tab) === 'template') populateTemplates();
}

$('#new-task-button')?.addEventListener('click', () => openTaskDialog());
$('#refresh-button')?.addEventListener('click', () => refresh());
$('#purge-button')?.addEventListener('click', async () => {
  if (!confirm(t('confirm.purge'))) return;
  try {
    const result = await api('/api/tasks/purge', { method: 'POST', body: '{}' });
    toast(t('toast.purged', { n: result.deleted }));
    if (state.selected) closeDrawer();
    await refresh(true);
  } catch (error) {
    toast(error.message, true);
  }
});

$('#submit-orchestrate')?.addEventListener('click', submitOrchestration);
$('#submit-template')?.addEventListener('click', submitTemplate);
$('#submit-pattern')?.addEventListener('click', submitPattern);
$('#submit-single')?.addEventListener('click', submitSingle);
$('#close-task-dialog')?.addEventListener('click', () => $('#task-dialog').close());
$('#close-drawer')?.addEventListener('click', closeDrawer);
$('#drawer-backdrop')?.addEventListener('click', closeDrawer);
$('#palette-button')?.addEventListener('click', openPalette);
$('#palette-search')?.addEventListener('input', (event) => { state.paletteIndex = 0; renderPalette(event.target.value); });
$('#palette-list')?.addEventListener('click', (event) => {
  const item = event.target.closest('[data-pi]');
  if (!item) return;
  const entry = state.paletteItems[Number(item.dataset.pi)];
  $('#palette').close();
  if (entry) entry.run();
});
$('#palette-search')?.addEventListener('keydown', (event) => {
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    state.paletteIndex = Math.min(state.paletteIndex + 1, state.paletteItems.length - 1);
    renderPalette($('#palette-search').value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    state.paletteIndex = Math.max(state.paletteIndex - 1, 0);
    renderPalette($('#palette-search').value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    const entry = state.paletteItems[state.paletteIndex];
    $('#palette').close();
    if (entry) entry.run();
  }
});
window.addEventListener('hashchange', applyRoute);

setInterval(() => {
  if (document.hidden) return;
  $('#scheduler-sync').textContent = state.lastSync ? `${t('top.refresh')} · ${relTime(state.lastSync)}` : t('top.waiting');
}, 10000);

/* ================= boot ================= */
applyTheme(state.theme, { persist: false });
applyI18n();
$$('.preset-pill').forEach((item) => item.classList.toggle('active', item.dataset.preset === state.quickPreset));
$$('.view-btn').forEach((b) => b.classList.toggle('active', b.dataset.view === state.boardList));
$$('#task-form-shell .tab-pane').forEach((pane) => { pane.hidden = !pane.classList.contains('active'); });
$$('.dpane').forEach((pane) => { pane.hidden = pane.dataset.dpane !== 'summary'; });
syncWorkspaceSuggestions();
applyRoute();
refresh(true);
fetchAuthStatus(false);
setInterval(() => { if (!document.hidden) refresh(true); }, 3000);
