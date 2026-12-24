# 前端

远程页的 `src/remote/PairingPanel.tsx` 展示服务器生成的配对码与标准二维码（`src/remote/PairingQr.tsx`）。
`PairingQr` 将 128 位单次配对密钥编码为 `azurpilot://pair?secret=<secret>` 协议二维码并支持一键复制六码与链接；AFA 在原生网关完成配对与认证，见 [远程访问](remote-access.md)。

二维码使用相连的圆角模块与圆角定位框，保留四模块静区、32px 纯白内边距及深色码点；主题色只少量混入深色基底。等待配对时，`PairingScanGuide` 在操作区旁展示手机对准二维码、扫描与识别反馈的六秒循环示意。示意图使用二维码图标，不接收配对密钥，其识别反馈不表示实际配对成功；真实二维码保持静止。窄屏时示意移至下方，离开视口或切到后台时暂停；系统开启减少动态效果时保留静态取景画面。示意图只保留辅助阅读标签，不展示说明文字。

> React 控制台（frontend/）：React + TypeScript + Vite 实现的 WebUI，业务通信统一走 `/api/v1/ws`。详细界面设计与协议见 frontend/README.md 与 frontend/API.md。

## 2026-11-09 两族界面融合

经用户确认，`App` 根据主题选择独立 `LegacyApp` / `ModernApp`。本地 `legacy-light` / `legacy-dark` 存储语义保持不变；上游同名现代主题在本地映射为 `modern-light` / `modern-dark`，简约仍为 `minimal`。历史 `light` / `dark` 偏好迁移至对应现代明暗；已退役紧凑主题迁移至现代主题，历史偏好键保留。顶栏的新旧切换恢复上次新版主题，包括简约。旧版浅色和深色主题的实例侧栏在「运行总览」下方提供「资源统计」，点击打开当前实例的独立统计页。独立统计页与新版共用分类、报表和布局偏好，旧版总览保留原有五个统计板块。

旧版的 `Home`、`InstanceSwitcher`、`TaskNavFlyout`、`OverviewLegacy`、`StatisticsLegacy` 只服务旧版外壳。`legacy-{layout,components,forms,theme-primitives}.css` 是合并前共用样式的旧版专用快照，仅由旧版皮肤按需加载，以免上游公用样式重构改变原排版。现代主题加载上游新版样式并映射主题选择器；简约加载相同基础加上游简约覆盖。原玻璃壳、紧凑壳及其闲置 RightRail / CompactScrollbars 随上游退役。

新版保留上游首次设置、默认实例入口、树形导航、实例标签／侧栏／调度栏拖拽及调度栏左右位置。共用本地换装收藏入口、总览与股票注册页 Activity 缓存、重启确认、实例运行状态和本地业务表单；任务优先级使用上游 CodeMirror 编辑器，同时保留本地中文注释的展示与还原。API 契约继续由后端生成。

共享任务配置页 `TaskConfig` 的隐藏标题按主题选用 `legacy-sr-title` 或 `modern-sr-title`，避免主题专用样式缺失后标题占据栅格。951至1319像素的目录／调度器折叠按钮只在新版版式启用，旧版沿用自己的双列与窄屏单列布局。布局回归见 `frontend/e2e/task-layout/mock.spec.ts`。

## 1. 模块概述

换装收藏页由 `pages/SkinCollection.tsx` 在 iframe 完成加载、数据通道就绪后调用 `skinCollection.updates`，通过 `syncAnnouncementCollection()` 增量合并到当前浏览器。Activity 隐藏时停止轮询，返回时立即检查，停留时每五分钟检查，后端正在刷新则每五秒读取快照。公告读取在独立后台线程进行，跨浏览器共享服务端缓存，原有维护排程服务继续提供运行任务所需的维护时间。

角色规范名采用图鉴 `名称` 字段中的原名。先查询 MediaWiki 词条及重定向。没有对应图鉴页时，每轮按需读取一次 BWIKI 和谐名索引，仅接受名称、稀有度齐全且唯一的匹配。按原名补充本地语言别名，兼容 U-556 与 U556 这两种编号写法。世界巡游奖励按换装归档，剔除“领取包含”中的说明文字。前端用这些别名精确匹配已有原名记录，新换装沿用原 ID，新增角色使用原名。II、META 等独立角色后缀继续保留。

角色档案的「最近更新」取角色更新时间与名下换装创建时间的较晚值，同一时间按角色名排列。角色档案先按当前筛选和排序计算行序，再将收集数量（含共享）达标且换装记录非空、全部拥有的角色排到末尾。数量编辑保留分组前的排序依据，取消拥有、降低数量或新增未拥有换装后重新判断分组。公告同步与页面恢复同时发生时，先恢复坐标再重排，列表顶端展示新条目，向下浏览时按可见行保持位置。

`module/api/skin_collection_service.py` 归档自 2026 年 11 月 12 日起的国服完整维护公告，识别新增角色、换装和返场。换装商店段内的「◆全新上架◆」和「◆重返上架◆」分别记为钻石购买和限时返场。仅延长售期、体验礼包、家具和兵装均跳过。最近十四天重叠检查正文修订，网络失败时保留已聚合条目，缺少稀有度等资料的角色进入待补齐名单。浏览器合并使用同源锁和既有回滚事务，保留手工记录、撤销快照及当前查看位置。每次同步替换换装数组后都将角色换装索引标记为待重建，使换装格点击、复选框切换与详情重绘使用同一批记录。数据内容变化时才触发保留位置的重绘。公告处理标记只属于该浏览器，显式导入备份后重置，撤销追加保留标记。

「换装收藏统计」位于实例侧栏「茗喵证券交易所」下方，路径 `/i/:instance/skin-collection`。`pages/SkinCollection.tsx` 使用同源 iframe 加载 `public/skin-collection/index.html`，由 `InstancePageActivities` 懒加载并保留挂载，独立隔离原网页样式与脚本。页面只使用浏览器存储，各实例共享同一份收藏；不调用游戏或统计 API，不向服务端同步。旧文件页面需通过已有 JSON 导出、导入迁移。宿主隐藏或销毁 iframe 前派发 `azurpilot:collection-save`，同步提交原页防抖保存及查看状态，防止导航时丢失刚提交的记录。完整操作说明见 `frontend/README.md` 的「换装收藏统计」。

收藏页为公告同步状态预留一行高度，避免 iframe 重建时先按临时视口高度截断底部位置。Activity 恢复显示时由宿主派发 `azurpilot:collection-restore`，复用 `workspace.js` 的滚动恢复逻辑，等待文档、字体和布局就绪后回写各区域坐标。隐藏及恢复期间不采样滚动位置，旧恢复回调在再次隐藏或用户交互时取消，防止零坐标覆盖和迟到回跳；恢复不重新执行整页 `restoreWorkspace()`，因此保留当前筛选、详情和未提交输入。`frontend/e2e/skin-collection/mock.spec.ts` 用虚构长列表验证导航往返、回主页重建与实际像素位置。

[资源管理](resource-management.md) 在所有主题均位于「资源统计」内的「资源趋势」旁边，路径为 `/i/:instance/statistics?view=management`；旧 `/resources` 链接统一自动跳转，不再保留一级资源管理入口。各主题的独立页通过分类标签或窄屏下拉框进入资源管理。旧版总览的内嵌统计始终显示本地定制板块。切换主题后保留当前资源管理视图。由 `pages/ResourceManagement.tsx` 与 `resources/` 提供 ECharts 桑基图、库存与收支明细。图节点支持资源与任务筛选，明细支持分页和完整区间 CSV 导出；原调度的石油自动控制使用现有配置事务接口保存。五种语言、窄屏和空数据状态均沿用控制台组件与主题。本地保留 `zh-MIAO` 的已保存偏好、原有字典与配置翻译；新增通用文案先继承简体中文，日期格式仍使用 `zh-CN`。

「舰队管理」下并列放置「智能换船」与「舰船数据」。`pages/FleetSwitch.tsx` 在 `/i/:instance/task/FleetSwitch` 整合「舰队信息」「换船配置」「换船调度」「换船装备」四个页签，使用与舰船数据相同的分段按钮样式；查询参数 `tab=info|rotation|training|equipment` 记录当前页签，刷新后保持选择。原 `FleetInfo`、`FleetRotation`、`FleetTraining`、`FleetEquipment` 及等级/好感调度链接自动跳转到对应页签。侧栏树、悬浮菜单及顶栏任务跳转共用 `components/taskNavItems.ts`，只保留一个智能换船入口，不注册新的游戏任务，各页签继续使用原有配置路径与保存接口。原「自动换装备」页面显示名称改为「换船装备」，默认开关和装备码规则不变。

整合前的[四个菜单入口](images/fleet-switch-before.png)来自用户提供的界面截图；整合后的[桌面](images/fleet-switch-desktop.png)与[手机](images/fleet-switch-mobile.png)截图来自隔离模拟服务，仅验证界面展示和交互，不代表实际游戏验证。

「舰队信息」页签仍由 `pages/FleetInfoPage.tsx` 提供舰队卡片和扫描开关，调用 `tasks.run(FleetScan)`，只在该扫描运行时调用 `scheduler.stop`；其他任务运行、更新或连接不可用时禁用。启动前等待配置队列保存，再以最新修订保存 `FleetInfo.FleetInfo.UpdateEmotion`（扫描时更新心情）选项；关闭时保留已有舰位心情参考，不进行被动学习。扫描运行期间及结束后重读舰队信息，显示扫描确认的舰位，不为历史记录推断舰位。浏览页面不启动游戏，也不修改实例自启设置；手动指定舰位互换尚未提供独立按钮，智能换船使用下述策略页签。

舰队信息的[桌面截图](images/fleet-management-desktop.png)与[手机截图](images/fleet-management-mobile.png)
来自隔离服务及合成记录，只验证舰位、未知心情和扫描选项展示，不代表实际账号操作。

「智能换船」的 `/i/:instance/task/FleetSwitch?tab=rotation` 页签名为「换船配置」，继续独立保存配置，
不注册游戏任务，也不显示调度状态或启动任务按钮。六支水面
舰队的36个舰位默认均为“不变”，可逐位改为“换船”，并为每支目标队多选候补队。
此页只保存共享的 `FleetInfo.FleetRotation.Rules`，不修改三个调度的开关和心情计算选项，
不调用 `tasks.run`。页面显示已保存
的上次来源与本轮进度，任务运行时只刷新进度，不覆盖尚未保存的规则编辑。
清空轮换记录按钮仅在任务停止时可用，不清空培养完成记录。实际刷图触发由战役出击前策略负责。

「舰船数据」在 `/i/:instance/task/FleetAnalysis` 提供舰队科技、养成计算、扫描更新与我的舰船四个页签，隐藏任务右栏。旧 `/mind-calculator`、`/task/MindCalculator` 与 `/task/FleetTechnology` 链接分别跳转到新养成或科技页签，所有主题共用新流程。2026-10-28 用户明确接受上游新流程：旧记录保留备查，不保留原排除与导出行为；原有喵语和旧主题定制继续保留。扫描安全与记录迁移规则见[养成计算与船坞识别](mind-calculator.md)、[舰船数据](fleet-analysis.md)。

`TaskConfig` 把 `Task.<task>.help` 展示为参数列首卡，并在舰队信息中显示心情；旧数据缺少心情时显示未知。商店使用上游的任务参数和过滤器界面，活动商店的 `物品:数量上限` 兼容文本由配置翻译说明并原样提交。旧版统计整页、实例 `Activity` 缓存、顶栏重启与主题切换、模拟器运行状态、岛屿任务总开关及实时指挥喵报告继续沿用本地实现。

旧版总览的日志／统计标题右侧只读显示「下次维护时间」（`components/MaintenanceTime.tsx`），数据来自 `Overview.maintenance` 及既有总览推送。日期时分按公告携带的区服时区显示，悬停提供完整时间与最近查询信息。查询中、未发布和查询失败分别展示，失败且有有效缓存时显示缓存日期和提示。当天已开始的公告使用「本次维护」标签。演习与困难图读取同一共享公告快照。组件样式位于 `legacy.css`，采用连续浅底工具栏，布局回归见 `frontend/e2e/overview-maintenance-time.spec.ts`。

同页的`/i/:instance/task/FleetSwitch?tab=training`「换船调度」集中展示心情、等级和好感三个独立开关，
默认均关闭，共享上述舰位及候补。原等级/好感页面链接自动跳转到此页。等级与好感分别保存目标；
页面上方只保留一个`FleetInfo.FleetTraining.CheckIntervalHours`共用小时实读间隔，三个卡片内不再重复。
支持小数、不设上限、默认0.5小时；旧独立间隔优先按启用项目的最短值迁移，都关闭时取已有最短值，
分钟先等值换成小时，已有共用值优先，页面读取不写盘。0仍表示每次结算检查，实际读取时机仍为当前地图完成后。
任一模式开启都在开始、换船后和共用间隔到期时实读舰名与心情，再核对已启用培养条件。
“仅计算更换舰船心情”放在此页，三种调度共用；不开启心情调度时，低心情只延时，不临时换船。
记录区按“培养舰船”“完成舰船”“旧记录舰船”分成三个独立大框，显示舰队、舰位、实际舰名、
最近记录心情、等级、经验、好感及核对时间。培养舰船取共享配置中勾选舰位的在队船，完成状态优先归入完成框；
其余未完成记录归旧记录。每框按实际舰队、舰位1–6向下排列；完成和旧记录各选最近6条展示，
完整持久记录不裁剪，也不影响已完成舰船的排除。当前编队快照提供最近确认的位置和心情，
快照中不在队的记录回退到保存的位置及心情；同名多艘不能归并培养进度，缺失值不猜测。
同名舰船可以展示`State.readings`中同舰队、同舰位且舰名一致的实读值，不能借用其他同名舰船的记录，
这些舰位读数不进入完成分类，也不作为自动完成或换船依据。
旧空字符串编队快照按尚未扫描处理，已有历史仍可展示，不要求额外启动扫描。
各项保留最近记录值、不表示即时值，未知经验及旧记录缺项显示“未读取”，真实0心情/经验正常显示。
窄屏仅在表格内部横向滚动，分类标题保持可见。
当前[统一调度与三类记录截图](images/fleet-scheduling-and-records-desktop.png)使用隔离模拟服务和合成数据。
运行时只刷新记录和编队快照，不覆盖未保存输入。页面不显示任务运行侧栏，不调用`tasks.run`，
不改写心智计算器状态。浏览器验证使用隔离模拟服务，真实模拟器未在本轮验收。

frontend/ 是 AzurPilot 的 React 浏览器控制台，覆盖主页与实例导航、任务配置表单、总览日志与截图预览、统计图表、系统设置、远程访问与更新器；本地保留的 PyWebIO 是另一个运行入口。前端不包含任何游戏逻辑，所有业务操作都通过 WebSocket API 交给 [API 服务](api.md)执行。

frontend/README.md 与 frontend/API.md 已经是本前端的详细文档：前者覆盖界面行为、主题材质、启动开发与迁移边界，后者定义消息协议。本文不重复其内容，只作为模块文档体系的索引篇，说明目录分工、构建测试入口与生成产物红线。

公告加载不作为首屏就绪条件：`app/announcement.ts` 让外壳、主页和公告页共享一次在途查询和一个两分钟轮询；最后一个已连接使用者离开时清理轮询，重连恢复查询。手动刷新与正在进行的查询合并，已有正文和已读状态保留。后端只让 `announcement.get` 独立等待外网结果，避免公告超时阻塞实例、配置架构和总览；响应仍使用原请求 ID，其他操作顺序不变。回归入口为 `src/app/announcement.test.ts`、`tests/test_announcement_service.py` 和 `tests/test_announcement_socket.py`。

注意：项目中的 **1280×720 是游戏截图识别的约束，不适用于 WebUI 布局**。前端按普通响应式网页开发，支持移动端折叠菜单，e2e 视口为 1440×1100。

旧版任务侧栏由 `TaskNav` 按设备布局分流：宽度大于 950px 且支持悬停时，分类的二级任务使用 `TaskNavFlyout` 在主侧栏右侧展开，选中任务、点击外部或按 Escape 收起；窄屏和触屏使用 `TaskNavTree` 内嵌折叠。旧版保留自身配色、圆角与选中样式，树状高度动画仅作用于 `.task-group` 内，避免右侧浮层内容被隐藏。

按2026-11-13用户决定，旧版调度器整列采用当前新版样式，控制卡片、数字摘要、统一任务列表和状态动画共用 `styles/scheduler.css`。总览及任务配置页都使用相同装配。旧版日志／统计切换与下次维护时间使用连续浅底工具栏，标题与日期融入整行背景，悬停与键盘聚焦提供操作反馈。

任务队列在旧版左列、新版右栏及配置页共用 `TaskQueue`：已启用的待运行和等待中任务提供「执行一次」，单次运行的任务提供「停止」。旧版任务卡片右侧直接显示播放／停止图标按钮，右键菜单同时提供配置导航、立刻运行与独立执行／停止；新版通过右键菜单操作。启动前等待当前实例的配置保存完成，断线或请求处理中禁用操作，同实例运行时禁用其他任务的启动。调度器卡片按 `singleTask` 区分单次执行，单次任务结束后不连带启动调度器。

旧版移动端在 950px 及以下使用导航抽屉。新版使用上游的移动导航及总览调度栏布局。新版主题的调度栏必须使用固定定位，桌面 L 形容器中的相对定位仅限 951px 及以上，隐藏抽屉不得占用正文高度；看图模式把手也仅在桌面显示。旧版首页在窄屏按公告、实例列表顺序单列排列，由首页内容区整体滚动。新版无首页，有实例时进入总览，没有实例时进入首次设置。480px 及以下，新版总览的日志工具栏独占一行，避免覆盖日志与截图切换入口；统计表格搜索也另起一行，保留标题和导出操作的可读宽度。新版分类统计在 950px 及以下统一使用下拉菜单，完整列出分类名称，不裁切横排标签；编辑模式的合并页面开关保留在下拉旁边。桌面仍使用分段分类栏，紧凑主题按可用宽度改用下拉。相关回归位于 `frontend/e2e/mobile/mock.spec.ts`，使用触摸移动视口检查正文可见性、滚动可达性、抽屉与桌面断点切换，运行 `npm run test:e2e:mock --prefix frontend -- e2e/mobile/mock.spec.ts`。

统计页各分类均保留历史展示与筛选，并提供导出入口：页面可导出本类数据，表格有各自的导出明细按钮，图表支持保存为图片。

旧版统计的「大世界数据收集」与「本月／历史耄耋相接收获」按对应月份隐藏无记录的侵蚀等级，已有记录的零收益行仍显示。「查看历史月份」弹窗的累计行由独立 `cumulativeRows` 提供，本月未运行的等级仍可查看以前的累计数据；旧响应缺少该字段时兼容原有累计列。

各主题的独立分类统计只有在图表或原始记录卡至少一张可见时才请求时间序列；两者都隐藏时，汇总指标与其他表格继续读取。旧版总览的内嵌统计仍走 `statistics.legacy`，不应用新版卡片隐藏规则。背景关闭时保留之前的地址和图库选择，重新启用相应来源即可恢复；侧栏把手仅在实际使用壁纸时显示。

React 旧版总览的内嵌统计在首次显示、手动刷新、60 秒轮询及 `statistics` 事件时重取报表；统计事件按实例筛选并合并 300 毫秒内的通知，同一查询最多一个在途请求，期间通知合并为下一次刷新。`overview` 推送更新总览的资源卡，内嵌统计复用外层资源。页面或浏览器标签隐藏时暂停刷新，恢复后先显示已有内容再静默更新；月份切换保留内容与滚动，切实例才清空，旧查询响应不能覆盖当前结果。原 PyWebIO 每 15 秒检查总库版本并提示刷新，仍单独维护。

## 2. 模块职责

### 负责

- 渲染单页应用（hash 路由）：主页、实例总览、任务配置、统计、系统设置、更新器等页面
- WebSocket 请求与订阅分流由 `src/api/client.ts` 负责。两条连接的认证、心跳、超时、重连与分片重组由 `src/api/socket.ts` 处理。发送 `system.restart` 后的 60 秒内，连接层按 600–1,000 毫秒间隔重连；明确拒绝、发送失败、认证成功、需要登录或主动断开时结束窗口，窗口到期恢复普通退避。
- 配置表单展示与保存：字段保存队列、草稿恢复、重试与数值校验（`src/config/EditQueue.ts`）
- 通用设置的任务优先级由 `FieldInput` 的 `task_priority` 专用文本框显示，每行保留英文任务标识，并以 `# 本地化任务名` 附加已有翻译；`src/config/taskPriorityText.ts` 的纯函数负责显示转换与提交清理，保存到 `General.YukikazeTaskManager.TaskPriorityAdjustment` 时仅提交英文标识，使用 `\n> ` 分隔，翻译注释不写入配置（兼容注释行与全角箭头）
- 主题、语言、背景等浏览器侧偏好的保存与应用（localStorage / IndexedDB）
- 日志面板在数据进入 React state 前只保留最近 1000 条，作为后端环形缓冲之外的独立防线；切到截图页后仅接收有界缓冲，返回日志时一次合并，隐藏期间不持续更新日志 DOM。卡片聚合按重叠窗口复用未变中段，只重算被截断的首部和可能续行的尾部；筛选、排序或内容变化时重新核验。高度缓存随窗口淘汰，保留未变卡片的测量值。延迟历史响应不得覆盖较新的实时推送，游标回退与实时重置分别处理，防止跨进程混入旧日志
- 独立 mock 服务（`mock/`），不连接 ADB 或模拟器；普通页面只需 Node.js，舰船数据和调度器算法用例另需项目 Python 环境

### 不负责

- API 协议、认证会话与业务适配：在 `module/api`，见 [API 服务](api.md)
- 进程、OCR、更新与认证等运行时服务：在 `module/runtime`，见 [WebUI 总览](index.md)
- 游戏配置定义与翻译生成：在 `module/config/`，见 [配置系统](../config.md)
- 真实运行与完整业务校验：mock 服务只验证前端交互，安全策略以 Python API 测试为准

## 3. 模块位置

```text
frontend/
├── src/main.tsx              # 应用入口：hash 路由表、错误兜底、先加载主题再挂载
├── src/api/                  # client.ts 分流，socket.ts 连接；generated.ts 与 contract.json 为生成产物
├── src/app/                  # 布局、主题系统（theme.ts 按需加载）、连接上下文、任务优先级解析（taskPriority.ts）、各类偏好
├── src/pages/                # 页面：Home / Overview / TaskConfig / Statistics / Settings / Updater 等
├── src/components/StockExchangeBoundary.tsx # 股票接入页面的加载和错误兜底
├── src/components/           # 可复用组件：FormControls、FieldInput（含任务优先级文本框）、LogPanel、StatisticsChart、实例切换等
├── src/config/               # EditQueue 跨页面字段保存队列、草稿恢复、输入校验、taskPriorityText 任务优先级显示与提交清理
├── src/styles/               # 设计变量与界面样式（apple / forms / compact / minimal 等 css）
├── src/i18n.ts               # 控制台固定文案（五种语言），独立于游戏翻译 module/config/i18n
├── e2e/                      # Playwright 浏览器测试
├── mock/                     # 内存模拟服务（server.mjs、state.mjs）及其测试
├── playwright.config.ts      # e2e 主配置：连接 tests/serve_frontend.py 临时后端
├── playwright.mock.config.ts # e2e mock 配置：连接独立 mock server 与 Vite mock 模式
└── vite.config.ts            # 开发代理与相对构建（base: './'）
```

更细的文件级职责表见 frontend/README.md「目录职责」。

## 4. 核心入口

追代码从 `src/main.tsx` 开始：hash 路由表、顶层 ErrorBoundary 与主题加载流程都在这里。

茗交所入口为 `src/pages/StockExchange.tsx`，侧栏导航位于「资源统计」下方，沿用 AzurPilot 主题与布局。页面只负责实例股票告知确认、用户名注册、群内绑定命令、删除状态及本地恢复计划；注册并绑定后在新标签页打开 `https://stock.azurpilot.com`，浏览器拦截时提供直接按钮。交易、教程、行情与登录改由独立站点提供，旧 `src/stock/` 与交易代理按用户确认退役，原实现保留在 Git 历史。`src/components/StockExchangeBoundary.tsx` 提供加载及渲染错误兜底。Mock 完全本地，不依赖外部交易所或验证码。详情见 [前端 README](../../../frontend/README.md#茗喵证券交易所)。

`src/app/InstancePageActivities.tsx` 按实例保留总览和本地股票接入页，两个独立 main 位于同一普通外壳内，分别使用 `main-content` 和 `stock-main-content` 保留滚动。`App` 在总览及股票路由下保持同一总览节点，股票路由的 `Outlet` 留空；接入代码首次访问才加载。隐藏分支使用 React Activity 保留 DOM 与状态并清理副作用，返回时先显示已有内容再恢复订阅和静默刷新。日志、旧版统计和股票接入页的初始化需区分实例变化和同实例恢复，后者不清空已有内容及注册输入。切实例、刷新或进入登录页后缓存销毁，不持久缓存账号数据。旧内嵌行情的搜索、周期与缩放缓存已按用户决定随终端退役，不能承诺外站继承。回归见 `e2e/stock-overview-navigation.spec.ts`。

旧版总览内部的日志／统计也按首次访问创建独立 `Activity`，往返保留搜索、筛选、时间范围、图表缩放及各自滚动位置。隐藏时销毁 ECharts 实例并保存缩放，恢复后按现有选择重建；切实例清空这组面板状态。相关浏览器回归见 `e2e/frontend-smoothness.spec.ts`，刷新合并与旧响应隔离见 `src/pages/legacyStatisticsRefresh.test.ts`。

| 入口 | 用途 |
| --- | --- |
| `npm run dev --prefix frontend` | 开发服务器（5173），代理到真实后端 |
| `npm run dev:mock --prefix frontend` | 同时启动 Vite 与 mock server（默认 22392），纯前端开发 |
| `npm run build --prefix frontend` | `tsc -b` 类型检查 + Vite 生产构建，产物在 `dist/` |
| `npm run typecheck --prefix frontend` | 仅 `tsc -b` 类型检查 |
| `npm test --prefix frontend` | vitest 单元测试（client、组件与纯函数） |
| `npm run test:e2e --prefix frontend` | Playwright e2e，主配置 |
| `npm run test:e2e:mock --prefix frontend` | Playwright e2e，mock 配置 |
| `npx playwright test --config playwright.mind.config.ts`（在 `frontend/` 内执行） | 心智单元计算器专用 mock 用例 |

Node.js >= 22.12（推荐 24），首次准备用 `npm ci --prefix frontend`。

主 e2e 配置在仓库根目录以 `uv run python -m tests.serve_frontend` 起服务，使用临时配置目录并拒绝执行真实游戏任务。主配置排除通用 mock、交易所、心智单元计算器和 PyWebIO 单次任务专用用例；它们分别由对应配置提供测试服务。通用 mock 配置拉起 mock server（22492）与 Vite mock 模式（5174），心智单元配置复用该服务并在离线文件处理时调用 Python，不连接模拟器。

## 6. 工作流程

- 开发联调：`uv run python gui.py` 起后端（默认端口见 config/deploy.yaml 的 `WebuiPort`），另开 `npm run dev`，Vite 将 `/api`（含 WebSocket）与 `/healthz` 代理到后端，`AZURPILOT_BACKEND` 可换目标；代理保留 Host，浏览器来源校验仍然有效。
- 纯前端开发：`npm run dev:mock`，模拟服务只读公开的 args.json、menu.json、翻译与 template.json，所有数据在内存，重启即重置。
- 构建部署：`npm run build` 产出 `dist/`。gui.py 启动时检查前端源码摘要，缺产物或源码变化时自动执行 `npm ci` 与构建。
- 构建使用相对 base（`base: './'`）：远程访问经 `/<peer_id>/` 前缀式反代加载，绝对路径会 404。

## 16. 修改注意事项

- **生成产物红线**：`src/api/generated.ts` 与 `src/api/contract.json` 由 `uv run python -m dev_tools.export_api_schema` 生成，禁止手改；CI 会重新生成并用 `git diff --exit-code` 校验。新增 API 方法的顺序：先定义后端参数模型与路由，再运行生成器，然后更新 `src/api/types.ts` 响应类型与对应测试；不得通过方法名反射任意 Python 属性。
- **`base: './'` 不能改回绝对路径**：这是远程访问反代的硬性要求，且配套要求 deploy.yaml 的 `RemoteAccessMode` 为 ssh。
- **不要在 React 中重复登记游戏配置**：配置表单直接读取后端生成的 args.json、menu.json 与翻译文件；新增任务或参数只需改 `module/config/` 并重新生成。
- 新增选择器使用 `FormControls.tsx` 的 `Select`，配置字段使用 `FieldInput`，不要在各页面单独绘制箭头、勾选等图标。
- 控制台固定文案在 `src/i18n.ts`（五种语言）；游戏任务配置的名称与说明翻译在 `module/config/i18n/`，二者独立，别改错位置。
- 主题与背景偏好只存浏览器（localStorage / IndexedDB），不写入服务端部署配置；上传背景保存在 IndexedDB（最大 200 MB）。
- 旧版仪表盘资源卡外层统一使用 `1px solid var(--border)` 细边框，独立卡与合并卡共用，不给内层或合并子项重复加框。旧版浅色由 `styles/legacy.css` 单独设为纯白，覆盖外层和 `.resource-card-body` 内层；深色及玻璃材质沿用原底色。
- 调度器整列共用 `scheduler.css` 的单面板设计，顶部计数、操作和统一任务列表同处一个面板，按运行中、待运行、等待中排序。任务列表内部滚动，总览与任务配置页使用相同卡片和右键菜单。
- 旧版总览统计区的五个栏目统一使用 `.legacy-stats-card` 外层容器；体力变化的标题、时间范围、图例和画布收在同一卡片中，画布取消重复的内层圆角边框。
- 在旧版总览中，按住板块右上角的六点把手直接上下拖动，靠近滚动区域边缘时自动滚动，松手保存到当前浏览器。拖动时按 Esc 可取消，键盘聚焦把手后也可用上下方向键微调。
- 旧版体力变化顶部的海里数使用原生悬停提示显示上次更新时间，精确到秒。时间取当前范围内最后一条海里数记录，与显示的数值对应；当前范围无记录时省略提示。
- 旧版体力变化不显示「重置图表」按钮；时间范围、图例筛选、按住 Ctrl 滚轮缩放和拖拽平移仍可用，双击仅恢复完整缩放范围。
- 旧版总览的体力变化标题右侧通过 `AkashiShopRecords` 提供「本月猫王／历史猫王」。点击才通过只读 `statistics.akashiRecord` 加载当前实例服务器的纪录与完整商店图，不增加统计首屏请求；弹窗显示行动力、箱数和带服务器时区的时间，平纪录取最新。无纪录、图片缺失及错误均明确显示，关闭或切实例后忽略迟到响应；窄屏换行、深色沿用旧版主题。历史从功能启用后记录，不按旧购买统计回填；新版主题不增加入口。
- 旧版耄耋相接收获的月度表只显示所选月份的 9 列和有记录的侵蚀等级，已运行但高价值收益为零仍显示；「查看历史月份」弹窗同时列出月份和历月累计收获，按侵蚀等级分行展示有效轮数总和及四项每轮均值。按用户约定，海域未确认的掉落默认累加到侵蚀 5，不增加「未识别」行。此规则仅影响月度物品收获；出击轮次和累计均值沿用原有口径。累计通过 `AzurStats.load_meowofficer_farming()` 读取当前配置目录总库 `azurpilot.db` 的全局 `farming_aggregates`；旧 CSV 仅供迁移和显式导出定位，运行时不再读写。累计均值保留 6 位小数，缺失值沿用占位符；无历史月份仍可查看累计信息。后端 `statistics.legacy` 的 14 列契约保留，React 将月度与累计列分开展示，`cumulativeRows` 独立提供累计行，不受月度空行隐藏影响；原 PyWebIO 表格保持原布局并使用相同等级行。
- 月度收获六个高价值物品表头右侧提供文件夹按钮，调用 `statistics.meowScreenshotFolder.open`，月份以已显示的报表为准，切换历史月份后同步切换目标目录。请求期间禁用六个按钮以防重复打开，完成或失败均恢复；正常打开所选月份目录时不弹提示，缺失、回退到分类目录或打开失败时通过全局提示说明，不替换统计表或触发统计重载。悬停说明在脚本所在电脑打开；没有月归档时提示并打开已有分类目录，没有分类目录时只提示路径。旧版总览的浅色和深色主题共用此入口，累计表不添加按钮。
- Windows 打开目录后，后端先临时关联窗口输入线程再激活，核验对应资源管理器窗口切到前台后取消该窗口的任务栏闪烁提示；无法确认时，通过现有错误提示告知目录已打开、可从任务栏查看，按钮恢复可重试。
- 岛屿自动生产规划保留简短「规划状态」，在其下以专用只读详情卡展示目标组成、最近实读现货与缺口、最近确认下单、理论每日配方和经营菜单。三个详情区默认折叠，窄屏表格在卡内横向滚动；未读到与已失效观测分别显示待巡检／待复核，下单预计产出不抵扣现货缺口。可见页面每十五秒局部读取 `config.get`，只刷新报告和摘要，不覆盖编辑草稿；离开页面、断连或切换实例后停止或忽略旧请求。该卡仅挂本地自定义 `IslandProductionPlanner` 组，不修改通用 `state` 控件及上游主题布局。

## 19. 调试方法

- 界面交互问题先用 mock 模式复现（不连接模拟器，舰船数据和调度器算法使用项目 Python 环境）；`AZURPILOT_MOCK_SCENARIO=empty` 从零实例测首次创建，`AZURPILOT_MOCK_PASSWORD` 可测登录与重连。
- 模拟统计报告的逐点序列同真实接口使用 `{t, v, s?}`，时间为微秒整数；通过前端 `normalizeReport` 还原后再渲染，避免旧 `{time, value}` 夹具导致日期与指标显示 NaN。
- e2e 失败先看截图输出在被 git 忽略的 `frontend/test-results/`；先确认跑的是哪套配置（主配置连临时 Python 后端，mock 配置连内存模拟服务）。
- 类型报错疑似与后端契约不一致时，先重跑 `dev_tools.export_api_schema`，再排查是否有人手改了生成产物。

## 20. 相关模块

- [舰队科技列表](fleet-technology.md) —— Lua 目录、累计扫描证据、人工校正和阵营加成。

- [WebUI 总览](index.md)
- [API 服务](api.md) —— 协议、认证与路由，前端所有业务通信的对端
- [配置系统](../config.md) —— args.json、menu.json 与翻译文件的来源
- [外部桥接与开发工具](../infra/submodule-tools.md) —— dev_tools.export_api_schema 所在的开发工具层

2026-11-12前端融合继续使用独立两族外壳。新版接入上游控件库、全量调色板、搜索、目录与调度器独立列及右键队列菜单；旧版保留原下拉框、复选框、密码框、开关、分组队列与目录／调度切换。新版队列右键菜单继续提供本地独立执行／停止能力，停止按原runId校验。两族共用业务接口，统计本地刷新合并和历史缓存继续有效。
