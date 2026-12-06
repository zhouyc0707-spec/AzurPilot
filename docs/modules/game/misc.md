# 其他游戏功能模块

> 无法各自成篇的中小型游戏功能任务合集：演习、建造、每日任务、困难模式、SOS、作战档案、突袭、活动四件套、宿舍计划、船坞、免费福利、小游戏、觉醒、作战委托、META 奖励与装备管理。

## 1. 模块概述

除科研、委托、商店、大世界、岛屿等已有独立文档的玩法外，`module/` 下还有一批中小型游戏功能模块。它们各自实现一个独立玩法的自动化任务，规模不足以单独成篇，但共享同一套骨架：

- **入口统一**：调度器按任务名调用 `alas.py` 上的同名方法，方法延迟导入对应模块并执行 `run()`；
- **组合即能力**：每个任务类按需继承 `UI` / `Combat` / `CampaignRun` / `Equipment` / `Dock` 等基础层，复用导航、战斗、弹窗与装备能力；
- **任务收尾**：日常类任务可用 `task_delay(server_update=True)` 延迟到服务器刷新；需要禁用当前任务时，设置 `Scheduler_Enable=False` 并调用 `task_stop()`。后者抛出 `TaskEnd`，由运行器作为当前任务正常结束处理，调度器仍可继续执行其他任务。

本篇按模块逐一小节说明定位、入口与特殊机制，不展开函数细节；通用战斗、地图与导航逻辑见「相关模块」列出的文档。

## 2. 模块职责

### 负责

- 上述各玩法任务的完整流程：进入页面 → 识别状态 → 执行操作 → 记录进度 → 调度下次运行
- 活动期玩法（突袭、联动、医院、活动关卡与剧情）的活动期自动化
- 装备管理基础能力（`module/equipment`），被演习、困难、宝石收割、自动装备等模块复用

### 不负责

- 通用战役/地图执行框架（`CampaignRun`、`module/map`，见[战役执行](../campaign.md)）
- 商店通用购买框架（`module/shop`，见商店系统；宿舍计划商店仅复用其 clerk）
- 退役/强化、大世界、科研、委托、商店等已有独立文档的玩法
- 截图/点击（设备层）与弹窗处理（处理器层）

## 3. 模块位置

```
module/
├── exercise/         # 演习 PvP：exercise.py 主任务，combat/opponent 战斗与对手选择，hp_daemon 血量监控
├── gacha/            # 建造：gacha_reward.py 主任务，ui.py 建造页导航
├── daily/            # 每日任务：daily.py 单文件（含关卡/舰队映射与执行）
├── limit_challenge/  # 限界挑战：月度顺序挑战与出击去重
├── hard/             # 困难模式：hard.py 主任务，equipment.py 困难专属装备装卸
├── sos/              # SOS 信号：sos.py 单文件（含各服务器 UI 适配）
├── war_archives/     # 作战档案：war_archives.py 主任务，dictionary.py 活动→模板映射
├── raid/             # 突袭共斗：raid.py 资源映射，run.py 主循环，daily.py 每日难度，scuttle.py 弃船，combat.py 战斗
├── event/            # 活动日常：base.py 基类，campaign_abcd.py（EventA~D），campaign_sp.py，maritime_escort.py
├── eventstory/       # 活动剧情：eventstory.py 单文件
├── event_hospital/   # 医院活动：hospital.py 线索调查，hospital_event.py 突袭战斗，clue.py 线索识别，combat/ui.py
├── coalition/        # 联动活动：coalition.py 主循环，coalition_scuttle.py 沉船，coalition_sp.py，combat/ui.py
├── private_quarters/ # 宿舍计划：private_quarters.py 主任务，interact/shop/clerk/status/ui.py
├── shipyard/         # 船坞蓝图：shipyard_reward.py 主任务，ui.py 船坞界面，ui_globals.py 系列定义
├── freebies/         # 免费福利：freebies.py 总调度 + battle_pass/data_key/mail_white/supply_pack 四个子模块
├── minigame/         # 小游戏：minigame.py 代币与循环，new_year_challenge.py 具体游戏
├── awaken/           # 觉醒：awaken.py 单文件
├── handover/         # 作战委托：handover.py 单文件（约 1200 行，含维护时间与一键消耗状态机）
├── meta_reward/      # META 奖励：meta_reward.py（信标/档案/同步三类收取）
└── equipment/        # 装备管理基础库：equipment.py 装备页操作，equipment_change.py 换装，fleet_equipment.py 舰队级，equipment_code.py 配装码
```

每个目录另有 `assets.py`（按钮识别资源，由 `dev_tools.button_extract` 生成，勿手改）。

## 4. 核心入口

调度器通过 `alas.py` 的同名方法进入（均为延迟导入后调用 `run()`）：

| 任务（task.yaml 分组） | alas.py 方法 | 主类 | 主要配置分组 |
| --- | --- | --- | --- |
| Exercise（DailyMission） | `exercise()` | `module.exercise.exercise.Exercise` | `Exercise.*` |
| Gacha（DailyMission） | `gacha()` | `module.gacha.gacha_reward.RewardGacha` | `Gacha.*` |
| Daily（DailyMission） | `daily()` | `module.daily.daily.Daily` | `Daily.*` |
| LimitChallenge（DailyMission） | `limit_challenge()` | `module.limit_challenge.limit_challenge.LimitChallenge` | `LimitChallenge.*` |
| Hard（DailyMission） | `hard()` | `module.hard.hard.CampaignHard` | `Hard.*` |
| Shipyard（DailyMission） | `shipyard()` | `module.shipyard.shipyard_reward.RewardShipyard` | `Shipyard.*` / `ShipyardDr.*` |
| Freebies（DailyMission） | `freebies()` | `module.freebies.freebies.Freebies` | `BattlePass.*` / `DataKey.*` / `Mail.*` / `SupplyPack.*` |
| Minigame（DailyMission） | `minigame()` | `module.minigame.minigame.Minigame` | 仅 Scheduler |
| PrivateQuarters（DailyMission） | `private_quarters()` | `module.private_quarters.private_quarters.PrivateQuarters` | `PrivateQuarters.*` |
| Awaken（Reward） | `awaken()` | `module.awaken.awaken.Awaken` | `Awaken.*` |
| WarArchives（Event） | `war_archives()` | `module.war_archives.war_archives.CampaignWarArchives` | `WarArchives.*` |
| Raid / RaidScuttle（Event）、RaidDaily（EventDaily） | `raid()` / `raid_scuttle()` / `raid_daily()` | `module.raid.run.RaidRun` / `raid.scuttle.RaidScuttleRun` / `raid.daily.RaidDaily` | `Raid.*` / `RaidDaily.*` |
| Hospital / HospitalEvent（Event） | `hospital()` / `hospital_event()` | `module.event_hospital.hospital.Hospital` / `hospital_event.HospitalEvent` | `Hospital.*` / `HospitalEvent.*` |
| Coalition / CoalitionScuttle（Event）、CoalitionSp（EventDaily） | `coalition()` 等 | `module.coalition.coalition.Coalition` 等 | `Coalition.*` |
| EventA~D（EventDaily） | `event_a()`~`event_d()` | `module.event.campaign_abcd.CampaignABCD` | `EventDaily.*` + `Campaign.*` |
| EventSp（EventDaily） | `event_sp()` | `module.event.campaign_sp.CampaignSP` | `Campaign.*` |
| MaritimeEscort（Event） | `maritime_escort()` | `module.event.maritime_escort.MaritimeEscort` | 仅 Scheduler |
| EventStory（Tool） | `event_story()` | `module.eventstory.eventstory.EventStory` | `EventStory.*`（活动名经 `Event.Campaign.Event` 交叉读取） |
| Sos | `sos()` | `module.sos.sos.CampaignSos` | `Sos.Chapter` |
| OperationHandover（Tool） | `operation_handover()` | `module.handover.handover.OperationHandover` | `OperationHandover.*` + `Campaign.*` |
| （无独立任务，被信标/协助任务内嵌调用） | — | `module.meta_reward.meta_reward.MetaReward` | `OpsiAshBeacon_AutoCollectShip` 等读取方配置 |
| （无独立任务） | — | `module.equipment.*`（基础库，被 Hard/Exercise/GemsFarming/AutoEquip 组合） | — |

## 6. 工作流程（逐模块说明）

以下每节覆盖一个模块的定位、入口与特殊机制；流程均为「导航 → 状态循环 → 收尾调度」的变体，只写差异点。

### 演习（module/exercise）

`Exercise(ExerciseCombat)` 组合对手选择（`OpponentChoose`）、血量监控（`HpDaemon`）与 `Combat`，复用其 `EquipmentConfigHandler` 执行 `Equipment.Config` 战前／战后装备方案。方案默认关闭；启用并填写非空 `before` 后，仅首次出击前换装，连续尝试沿用同一方案，任务收尾时重新选择对手进入准备页应用 `after`，再返回演习页。`after` 为空表示战后卸装，不是自动还原旧装备；预检及中断恢复限制见[退役与装备](retire-equipment.md)。OCR 识别剩余次数与赛季倒计时（`DatedDuration` 专修 `10d 01:30:30` 格式）。对手刷新每日最多 5 次，计数经 `Exercise_OpponentRefreshValue/Record` 跨任务持久化，并按服务器午夜跨天重置。手动刷新未登记时，脚本记录可能与游戏剩余刷新额度不同。

对手选择及刷新规则：

- `leftmost`：不预检等级或战力，先挑战屏幕最左侧对手。每个对手最多尝试 `Exercise_OpponentTrial` 次；最左对手耗尽尝试且当天还有刷新额度时，立即刷新整组，再尝试新一组的最左对手，不先尝试旧组其余三人。当天刷新已用满 5 次后，才在最后一组依次尝试左二、左三、左四；全部耗尽尝试则结束本轮任务。后续一场重新从当前最左对手开始，刷新计数沿用当天记录。
- `max_exp`：按六个船位的等级总和排序；`easiest`：按等级与每艘平均战力的综合分数排序。两者均依次尝试当前组四名对手，全部耗尽尝试后才刷新整组，原有规则保持不变。
- `easiest_else_exp`：仅尝试当前组综合分数最简单的对手，耗尽尝试后刷新；刷新额度用尽后改选等级总和最高的对手，并临时将低血量撤退阈值设为 0，接受自然败局，原有规则保持不变。

尝试次数统一继承 `Exercise_OpponentTrial`，不是固定次数。设实际每敌尝试上限为 `N`，本轮开始时还可刷新 `R` 次，则 `leftmost` 在所有战斗均主动撤退的情况下，最多尝试 `(R + 4) × N` 次：刷新前的 `R` 组各只尝试左一，最后一组尝试四人；当天尚未刷新时上限为 `9 × N`。这统计的是撤退重试次数，不是演习次数消耗量。当前战斗返回值把自然 S、D 结算都视为一场已完成，任一种结算都会结束该场选敌流程；只有主动撤退返回失败，才会重试同敌、换敌或刷新。自然败局不会触发本场重试；若剩余次数允许，下一场重新按选择规则选敌。

低血量检测读取顶部己方血条，条件为 `0.01 < 己方血量 <= Exercise_LowHpThreshold`；敌方血量低于 1% 时重置确认计时。当前实现固定使用 `Timer(1.5, count=2)`，即低血量持续超过 1.5 秒且至少三次检查后才请求暂停撤退，截图和退出交互还会增加实际耗时。`Exercise_LowHpConfirmWait` 虽有配置项，当前战斗流程尚未读取该值。

消耗策略中，`aggressive` 不保留次数，其余策略每次 `run()` 开始时重新设为保留 5 次，并在赛季剩余时间落入将军试炼区间（`ADMIRAL_TRIAL_HOUR_INTERVAL`）或不足 6 小时时取消保留并强制运行。区间按赛季倒计时判断，不是到达某个星期的时刻后持续清空：例如 `fri18` 当前范围为 `[56, 48]`，实际条件是 `48 <= floor(赛季剩余小时) < 56`；后续新一轮任务在剩余 6 至 48 小时期间恢复保留 5 次。同一次任务仅在开始判断区间，不在战斗循环中反复更新保留数。普通运行还受 `Exercise_DelayUntilHoursBeforeNextUpdate` 限制，只在下一次服务器补次数前指定小时数内执行；强制运行不受该延迟限制。

「维护前提前演习」（`Exercise_MaintenanceAdvance`，默认开启）读取当前区服每日维护公告。保留五次策略在维护开始前一小时执行对应补次数周期，其他周期使用原延迟设置。提前时刻可落在下午或前一个自然日，按区服时间和实际补次数边界匹配。执行门禁与未到时间时的收尾共用 `_get_exercise_start_time()`，已完成轮次继续前进到下一补次数点。未发布公告时采用普通排程，查询失败时沿用仍有效的公告缓存，无有效缓存时采用普通排程。激进策略及赛季强制清空继续按其次数策略执行。

保存提前开关后，配置服务在同次保存中让已启用的演习任务重新检查门禁，同批显式设置的 `Exercise.Scheduler.NextRun` 优先。公告变化由共享维护服务记录查询前排程基线，发布后在短事务中比较并唤醒对应任务，查询期间的人工排程优先。同一公告的每日核对及服务重启复用缓存状态。困难图按同一公告的区服日期判断18点门禁，两个功能各自按开关生效。运行时刻仍受当前任务与账号可用状态影响。针对性回归位于 `tests/test_exercise_schedule.py`、`tests/test_exercise_config_schedule.py` 和 `frontend/e2e/exercise-maintenance-options.spec.ts`。

### 建造（module/gacha）

建造订单在数量面板核对、提交成功后向资源账本写入实际支付的物资、魔方或建造券，准备或提交失败不预扣；计算阶段的预计库存仍标为未观测，不作为收支。规则见 [资源管理](../webui/resource-management.md)。

`RewardGacha(GachaUI, Retirement, CampaignStatus)` 执行建造完整流程：清空已有队列收菜 → OCR 金币/魔方 → 选择卡池及支付资源 → 核对数量并提交订单。`Gacha_Amount` 是每日最低建造次数；开启 `Gacha_UseTicket` 后先前往活动池检查单次建造券，通常使用 `Gacha_TicketAmount` 张，券不足时使用全部余券，该数量可以超过最低建造次数。用券后不足最低次数时，在 `Gacha_Pool` 补足，按实际卡池和资源上限计算可建次数（light 每次 600 物资 +1 魔方，heavy/special/event/wishing_well 每次 1500 物资 +2 魔方）。指定活动池且还有余券时，补足最低次数也优先用券，并按券记账。关闭用券优先功能时直接使用设定卡池；零数量批次不访问活动池或打开数量面板。

开启 `Gacha_ClearTicket`（默认开启）且已启用用券后，在服务器时区的活动结束当天，达到 `Gacha_ClearTicketTime`（“清完建造券时间”，默认 `09:30`，格式为 `HH:MM`）后分批用完全部余券。若已确认需要清券但尚未到指定时间，将本次建造任务推迟到当天该时间，并通过 `task_stop()` 结束本轮，不提交普通每日建造，也不让 `run()` 的每日刷新调度覆盖清券时间；写入调度器前将服务器时间转换为本地无时区时间。每批最多 10 张，超过 10 张时强制使用快速完成工具收取中间批次以释放队列，最后一批遵循 `Gacha_UseDrill`。清券后仍补足每日最低次数，并按每日刷新时间安排下次任务。没有余券、未开启相关开关时不延迟。目前只有国服日期区域与中文起止格式经过核实；其他服务器或日期无法识别时按普通每日建造处理。日期使用校准时间源，以完整起止日期推断跨年范围并验证合法性，不把已过期活动自动视作下一年。`gacha_run_once()` 成功提交后才扣减券计数和记录实际支付资源，未使用快速完成工具时确认返回建造页；准备失败不继续普通后续批次，清券准备失败抛出 `GameStuckError` 交给上层恢复。收菜时新船走快速跳过并交给退役流程，资源计数写入 `LogRes` 统计。

### 每日任务（module/daily）

`Daily(Combat)` 按页签轮询每日出击（`daily_current` 1~7）：检测活跃状态与剩余次数（`OCR_REMAIN`），按 `Daily_*` 配置选择关卡与舰队后进入 `combat()`。限时出现「紧急模块开发」入口时（`ENTRANCE_EMERGENCY_MODULE_DEVELOPMENT`），切换到另一套关卡/舰队映射表。每打完一关就退出重进战役菜单重置页签顺序（顺序会乱，因此任务不能停留在 `page_daily`）；破交作战需 `Daily_UseDailySkip`，否则跳过。

### 限界挑战（module/limit_challenge）

任务位于每日任务菜单，默认关闭、目标为窥探。先在游戏内配置专用限界挑战舰队，随后从出击菜单进入限界挑战，点击「开始挑战」与专用编队页的「出击」。`LimitChallenge.TargetLevel` 表示最高目标：窥探为本月通关 1 关，审视为依次通关 2 关，洞察为依次通关 3 关。S/A/B 通关并领奖后，游戏自动选择下一难度，任务继续点击开始；C/D 立即停止剩余难度。

共用选中菱形用于确认难度和恢复已解锁进度。左侧难度未识别或出现多行匹配时，保留本月已通关数，在确认挑战页与「开始挑战」按钮、且待挑战行未命中锁定文字后，直接开始游戏当前关卡，不因缺失难度识别而卡住，也不据此增加通关数。只有已明确选中其他难度时才切换行。国服窥探、审视、洞察与获得道具原图均已离线验证；其他服务器在导航前请求人工处理。

`Month`、`CompletedLevel`、`AttemptedLevel`、`Failed` 是隐藏的月度进度。真正点击出击前，将尝试等级与下次运行时间一并保存，保存失败不点击。已完成的等级本月不重复出击；战败或出击后结果未确认都等到下月。重新运行时，选中更高已解锁等级可确认前级已通关领奖；挑战记录时间可能来自往期，不能作为本月通关证据。游戏解锁依据为前一级奖励已领取，因此结算与领奖完成后才进入下一等级。

每月按服务器时间 1 日零点重置，复用 `get_os_next_reset_after()` 计算本地调度时刻，不用固定 30 天间隔。出击前、战斗后均检查月份，跨月结果不记入新月份；到达目标、战败与未知结果均仅预约下月，不同时传入更短的成功间隔。战斗显式 `emotion_reduce=False`、关闭血量平衡并复用普通执行／结算与潜艇呼叫，不读取或修改心情账本，不受石油停止线限制；原调度清油控制直接放行本任务，保留状态给下一项业务。

机制依据为本地 Lua 的 `LimitChallengeProxy.isLevelUnlock()`、`LimitChallengeConst.GetNextMonthTS()`、`BattleGateLimitChallenge.Exit()` 和 `battle_cost_template[14]`（石油、入场心情与沉船心情均为 0）。原始 1280×720 截图位于 `tests/fixtures/limit_challenge/`，素材来源及裁剪范围见 [限界挑战识别素材](limit-challenge-assets.md)。回归入口 `uv run python -m unittest tests.test_limit_challenge tests.test_oil_control`，覆盖三档原图、自动切换、获得道具弹窗、左侧识别缺失、持久化去重、失败与跨月调度；道具弹窗复用普通战斗处理，关闭后继续截图，由无遮挡挑战页确认退出。截图回放不作为完整实机验收证据。

### 困难模式（module/hard）

`CampaignHard(CampaignRun)` 复用普通模式地图：从 `campaign.campaign_main` 导入同名 `MAP`，以 `folder='campaign_hard'` 加载困难战役壳；强制舰队锁定、自动搜索，`Fleet_FleetOrder` 由 `Hard_HardFleet` 推导（另一支舰队待命）。OCR 读取每日剩余次数（0~3）后循环出击；心情按「不计算也不忽略」处理。结束调用 `task_call('Reward')`。困难专属装备装卸由 `HardEquipment` 在编队准备阶段完成。

### SOS 信号（module/sos）

`CampaignSos(CampaignRun, CampaignBase)` 仅 TW 服可用：CN/EN/JP 的 `run()` 首行即禁用调度器（游戏已无 SOS 地图）。该任务已从 WebUI 菜单移除（`task.yaml` 无 Sos 条目），但 `alas.py` 的 `sos()` 入口与 `Sos.Chapter` 配置仍保留，对历史配置中已启用的该任务仍然生效。服务器 UI 差异（章节 OCR 裁剪区、滚动条颜色、EN 无滚动条改拖拽）全部通过 `@Config.when(SERVER=...)` 分支定义。按 `Sos.Chapter`（3~10）定位信号并执行 `campaign_{chapter}_5`，每信号一次，耗尽后延迟到次日。

### 作战档案（module/war_archives）

`CampaignWarArchives(CampaignRun, CampaignBase)` 强制 `USE_DATA_KEY=True`（进档案必须消耗数据密钥），维护每日出击额度（`WarArchives_DailyRunCount/Remain`，跨天重置、配置变更实时折算）。入口靠 `dictionary.py` 的活动名→模板映射在档案列表中滚动查找（`campaign/campaign_war_archives/campaign_base.py` 消费该映射）。自动开荒（`WarArchives_AutoClear`）忽略手填关卡，按进度持久化逐关推进，100% 模式下中间关全清一次即达标、仅末关打满星；`WarArchives_AutoSelectEvent` 再从上到下遍历档案，全部完成后自动关闭任务。`dev_tools/war_archives_update.py` 负责把最新 CN 活动复制为 `war_archives_*` 地图并同步更新 `dictionary.py` 与 `campaign/Readme.md`。

### 突袭共斗（module/raid）

`raid.py` 是资源映射层：`raid_name_shorten()` 把 `raid_YYYYMMDD` 映射到资源前缀（ESSEX…BIGSHOT），`raid_entrance()/raid_ocr()` 按活动+难度取按钮与 OCR 实例（各活动字体颜色不同，部分需 `RaidCounter` 预处理或 `RaidCounterPostMixin` 修正）。`RaidRun.run()` 主循环：检查总次数/油/币/PT 停止条件，无油图标的活动先到战役菜单检查，EX 模式门票为 0 即停，RPG 型活动走 `page_rpg_stage`。`RaidDaily` 用 `RaidDaily_StageFilter` 依次刷 easy/normal/hard，EX 最后执行且先领通关奖励，RPG 型无每日直接禁用。`RaidScuttleRun`（弃船）整关只扣一次基础心情、红脸弹窗直接确认，通过 `combat_shipwreck_emotion=False` 豁免额外 10 点；仍记录 C/D 战败，但不执行主线自律寻敌的撤退策略。

### 活动日常与 SP（module/event）

`EventBase(CampaignRun)` 统一加载活动地图并强制关闭一次性关卡标记，`convert_stages()` 兼容字符串/列表/Filter 三种输入。`CampaignABCD`（EventA~D 四个任务共用）：扫描 `campaign/{活动}/` 下 `.py` 文件生成关卡列表 → `EventDaily_StageFilter` 过滤排序 → 从 `EventDaily_LastStage` 断点续刷（记录过期则重置）→ 每关 `total=1`，逐关推进，全部完成延迟到次日；关卡名错误时提示应改用 Event 任务解锁。`CampaignSP` 检查 `sp.py` 存在后执行 1 次，成功与否都延迟到次日。`MaritimeEscort`（海上护卫）进图即撤退，以低消耗拿约 70% 奖励，OCR 剩余次数为 0 则延迟到次日。

`EventA`～`EventD` 的 `EventDaily.LastStage`（上一个完成的关卡）按文本编辑，可保存 `a3`、`D3` 等关卡名；输入 `0` 重置进度。参数默认值使用字符串 `'0'`，并声明 `mode: text`，避免 WebUI 按数字校验，也兼容旧配置及跨天重置产生的数字 `0`。运行器继续按关卡名恢复进度，跨天自动重置。

### 活动剧情（module/eventstory）

`EventStory(CampaignUI, Combat, LoginHandler)` 循环推进活动剧情：导航至剧情入口（个别活动在 `page_sp` 或有专属弹窗按钮），按首段/末段/中段/战斗中段按钮推进；遇到剧情内战斗时直接重启游戏跳过（比打完快）。完成后回主界面再进入一次以清掉残留奖励弹窗。个别活动经特判跳过（如剧情入口在小游戏内的活动）。

入口页面按 `Event.Campaign.Event` 选择：`event_20251023_cn`、`event_20261022_cn` 使用 `page_sp`，其余常规活动使用 `page_event`；到达对应活动页后，通过左下角的 20241219 模式开关切换至剧情模式。SP 活动页的左上角标识为 `S.P.`，不能将其作为 `page_event` 导航，否则会反复返回主线页再点击活动入口。

### 医院活动（module/event_hospital）

`Hospital(HospitalClue, HospitalCombat)`：先领每日奖励（红点检测），再进入线索系统在「地点/角色」两个标签页遍历旁白（`HospitalClue` 用颜色过滤+轮廓检测把线索列表转成按钮），每个旁白执行调查战斗；`OilExhausted` 时退出线索并延迟 2~4 小时。`HospitalEvent(Hospital, RaidRun)` 复用突袭运行框架执行活动战斗关：固定 `raid_name='raid_20250327'`，难度开关 easy/normal/hard，关闭推荐编队，停止条件与 RaidRun 一致。

### 联动活动（module/coalition）

`Coalition(CoalitionCombat, CampaignEvent)` 主循环：`Coalition_Mode`（含 tc1/tc2/tc3 与 easy/normal/hard 的双向兼容转换）与 `Coalition_Fleet` 决定目标，`coalition_ensure_mode()` 切换 story/battle，按 PT 与金币停止条件刷战斗；无油图标的活动先到战役菜单检查停止条件。`CoalitionSP` 只跑一次 SP 后延迟到次日。正常多队整关扣一次基础心情，单队每轮扣基础心情，各内部战斗独立记录非 S 额外消耗。`CoalitionScuttleRun`（沉船）整关只扣一次基础心情并豁免额外消耗，通过确认按钮集合处理 `SCUTTLE_CONFIRM`，复用公共战斗循环；SP 只有明确 S 且没有战败才按成功收尾。

「真理学院的转校生」的联合作战和剧情共用 `CampaignEvent.ui_goto_veritas()`。国服使用游戏首页的专用活动入口，台服从出击菜单进入。导航确认真理学院页面后才继续；进入入口尝试阶段后 12 秒仍无法确认时抛出 `GameStuckError`，交由调度器恢复。回归覆盖国服两种首页、台服入口和误入普通活动页后的超时。 [真理学院导航测试](../../../tests/test_veritas_navigation.py)

联合出击在战斗执行阶段识别「合计获得奖励」或沉船专用确认。结算循环先记录已识别的战斗结果，再按原点击间隔确认弹窗，随后根据新截图确认进入下一战或回到活动页。

### 宿舍计划（module/private_quarters）

`PrivateQuarters(PQInteract, PQShop)`：进入宿舍菜单 → 宿舍计划；先读取每日互动剩余次数，再按配置购买每周玫瑰（金币）与蛋糕（钻石，商店复用 `module/shop` 的 `ShopClerk` 框架），进入目标舰娘房间执行对话与触摸互动。精力徽章必须为有效的 `0—3/3`；只有连续两次有效 `0/3` 才跳过互动，无法确认时继续交由互动流程的超时保护处理。可选舰娘及所在场景以 `PQInteract.available_targets` 为准；服务器差异以 `PrivateQuarters.not_supported_filter` 为准，TW 服无商店。

入房及对话处理成功后，`PQInteract._pq_target_appear()` 用三种既有气泡资源之一正向确认舰娘就绪。加载或未知画面只获取新截图；房间已确认但气泡尚未出现时，最多每 1.5 秒在安全区域小幅上拖约 30 像素纠正视角。独立 8 秒总等待窗口不因镜头动作重置；仍未就绪返回 `False`，由 `pq_goto_room(retry=3)` 执行有限的退房重试，不无条件进入互动。识别资源与既有互动按钮、动作、退出等待参数继续复用。离线回归见 [房间就绪检测](../../../tests/test_private_quarters_room_ready.py) 与 [每日精力次数保护](../../../tests/test_private_quarters_daily_count.py)。
确认就绪后最多执行三次互动；精力耗尽导致互动按钮不出现时按 `RunParams.UiWait` 的既有阶段超时退出。JP 支持全部已注册舰娘，TW 新增大凤与纳希莫夫，仅怨仇暂未开放。通用交互图像由 CN 资源共用，场景名及商店确认等本地化图像保留服务器独立资源。离线回归补充见 [完整互动与失败退出](../../../tests/test_private_quarters_interact.py)。

### 船坞蓝图（module/shipyard）

`RewardShipyard(ShipyardUI)` 在主界面 OCR 金币后进入船坞，按价格阶梯（PR 最高 1500/张、DR 最高 6000/张，前两张免费）计算可购数量，购买并使用 PR/DR 目标舰船的蓝图；多余蓝图直接使用。每日防重复执行基于服务器刷新时间；配置分 `Shipyard.*`（PR）与 `ShipyardDr.*`（DR），舰船定位依赖 `ui_globals.py` 的系列/舰船表。

### 免费福利（module/freebies）

`Freebies(ModuleBase)` 总调度按序执行四个子模块，各自检查开关后收尾统一延迟到服务器刷新：

- **BattlePass**：`page_reward` 红点进入，循环领取（含 META 舰船锁定确认弹窗）。
- **DataKey**：由 `Freebies.DataKey.Collect` 开启，在作战档案页收集数据钥匙。「领取／已领」在入口、点击和收尾三处均通过模板与颜色共同确认，避免非原生 720p 截图放宽相似度后把金色领取按钮误判成灰色已领。奖励弹窗可见时优先处理，点击冷却期间继续获取截图；确认返回档案页且为已领状态才完成。OCR 的 `remain` 为 `total-current`，表示剩余存储空间；背包满时除非 `DataKey_ForceCollect` 否则跳过，容量上限由当前画面读取，不写死旧值。离线回归见 [密钥领取状态与按钮识别](../../../tests/test_freebies_data_key.py)。
- **MailWhite**：从受支持的主页进入白色邮件界面，按 `Mail_ClaimMerit/ClaimMaintenance/ClaimTradeLicense` 领取并按 `Mail_DeleteCollected` 清理。进入流程以批量领取面板作为成功条件；邮件页标识与返回主页图标同时确认后，才检测并点击管理按钮。保留各服原模板，国服额外兼容当前字体的局部模板，搜索限制在原按钮附近，按实际识别位置点击；模板与启用颜色共同确认，避免点击灰色按钮。两种模板共享 3 秒冷却，冷却期间继续截图。返回主页图标不表示空邮箱；国服直接读取完整数量文本，只接受 `0/有效容量`，不使用语言不符的旧空态素材，也不把 OCR 失败转成零；其他服保留原空态模板。空状态必须在确认的邮件页连续超过 0.6 秒且至少 3 帧、期间没有可点击管理按钮，才返回。每次领取或删除前重新进入管理面板，确认已空则停止后续筛选。持续无法确认时保存到 `mail_unknown` 并抛 `GamePageUnknownError`，由现有调度恢复检查服务器并可能重启游戏，不伪报领取成功或空邮箱；截图保存失败也保留该识别异常。离线回归见[邮件进入与按钮识别](../../../tests/test_freebies_mail_white.py)。
- **SupplyPack**：石油低于 21000 时按 `SupplyPack_DayOfWeek` 在指定服务器日购买免费周补给包。

### 小游戏（module/minigame）

`Minigame(MinigameUI)` 导航学院 → 游戏室，OCR 代币（上限 40，≤30 触发收集），代币 >0 时游玩（单次任务最多 10 局）。`MinigameRun(MinigameUI)` 是模板方法基类：子类实现 `choose_game/use_coin/play_game/exit_game/deal_specific_popup`。当前唯一实现 `NewYearChallenge` 用颜色匹配点按钮、OCR 读取得分与代币消耗。JP 服代币字体颜色不同（模块级按服务器分支定义）。

`MinigameUI.minigame_list_appear()` 用滚动条颜色检测与左右任一列的卡片标记共同确认游戏列表；卡片标记允许纵向偏移 500px。列表可能残留 `GOTO_CHOOSE_GAME` 开始按钮，不能以该按钮消失作为列表就绪条件。进入游戏、回游戏室主页和收集代币共用此判断；选择新年挑战时先找目标卡片，再在确认列表后滚动，最后才处理主页的开始按钮。退出游戏时检测到列表即可结束，`minigame_run()` 的结束页面可以是游戏室主页或列表。

`MinigameScroll` 只替换小游戏的滚动控件。位置通过 `MINIGAME_SCROLL_KNOB` 模板匹配获取，不用白色像素的平均位置，避免残留开始按钮边框干扰。轨道纵向范围为 95～655px，参考滑块中心为 164px，推算滑块长度 138px，位置按 `(当前中心 y - 164) / 422` 归一化并截断到 0～1。滑块遮挡时返回 `None`；非底部目标先在卡片区向下滑动恢复滑块，再拖到目标位置。目标在底部附近时向上滑动卡片，比较 `(300, 110, 600, 500)` 区域，相邻观察的平均绝对像素差小于 1、连续成立两次后按到底处理。这是卡片停止移动的启发式判断，不是客户端提供的底部标志。操作间隔为 1 秒，持续截图确认；最多 8 次滑动或 20 秒仍未确认时抛出 `RequestHumanTakeover`，由现有 `alas.py` 调度器保存现场并按重启敏感配置决定停止或尝试重启模拟器恢复。设备卡死、连击等异常继续向上层传播。

新列表标记和滑块资源位于 `assets/cn/minigame/`，EN/JP/TW 通过生成器回退到国服资源，其他按钮保留各服务器原有资源。离线回归 `uv run python -m unittest discover -s tests -p test_minigame.py` 覆盖原生资源匹配、按钮残留下的页面导航、白色边框误定位、遮挡恢复、底部静止确认和失败上限；模拟测试不连接账号，也不代表实机验收。

### 作战委托（module/handover）

`OperationHandover(CampaignRun)` 在主线、当前活动或作战档案关卡页启动作战委托。基础委托提供大讲堂熟练度，开启投入委托书后额外消耗委托书及石油并获得对应掉落。委托期间主线、活动与作战档案受出击限制，完成后先领奖，再交接下一项任务。相关规则与上游验证记录见 [作战委托验证](operation_handover_validation.md)。

- **选择地图**：`Campaign.Name` 填 `12-4` 等主线关卡时直接进入主线；填活动关卡（如 `D3`、`T6`、`SP3`）时使用 `Campaign.Event` 所选活动，活动列表按实例服务器更新。复用战役的关卡别名规则与活动导航；C/D 等共用入口的关卡先确认准备页难度，再检查委托入口并准备舰队。关卡是否允许委托仍以游戏内入口状态为准。
- **维护感知**：`MaintainOverride` 开启时读取按区服每日获取的共享维护公告。维护当天从0点起采用维护模式，忽略次数与一键消耗，默认排到维护前10分钟用「次数拉满」执行最后一次。失败时使用仍有效的公告缓存，无公告或有效缓存时采用普通排程。
- **低频等待**：次数为 0 时尽量不进游戏——上次委托未结束就按剩余时间推迟；已完成才进游戏领奖；没有委托就按一键消耗定时或维护检查排期；两者都没开则 `Scheduler_Enable=False` 关闭任务。
- 普通委托的 `Count` 表示每批关卡数，`DailyRunCount` 限制每日新开批次，默认1批，0表示不限。确认成功启动后计数，服务器零点重置。开新批次前为最近的已启用出击任务预留窗口，已有委托继续领奖，维护计划及每周消耗独立执行。
- 入口未解锁时尝试一次完整连续作战，返回关卡后重新确认委托入口。投入委托书前核验实际可投入数量、追加油耗和可用时长，按需要补充时间。普通连续作战通过 `Campaign.MultipleSortiesCount` 开启，默认0，保留本地战役续接与正常结束出口。
- **一键消耗的放弃语义**：委托书不足、石油不够这类当天等不来的原因直接放弃本周并记录（`handover_week_key` 周记录），界面操作失败才间隔重试。相关状态测试见 `tests/test_handover_*`。

### META 奖励（module/meta_reward）

`MetaReward(BeaconReward, DossierReward)` 收取 META 系统三类奖励，**没有独立调度任务**，由 [大世界辅助模块](../os/auxiliary.md)的统一任务 `OpsiAshBeacon.run` 在支援与所选信标/档案阶段结束后内嵌调用；同类奖励只领取一次，等待求援时也保留此前的支援奖励收尾：

- **BeaconReward**（继承 `Combat, UI`）：META 页收取同步奖励（点数满 100% 获取 META 舰船，含新舰锁定确认）与信标奖励红点。
- **DossierReward**（继承 `Combat, UI`）：经 `DOSSIER_LIST` 进入旧档案页，收取已完成档案的遗留奖励。
- `run(category="beacon"/"dossier")` 统一入口。TW 不支持（与档案玩法同源的服务器边界）。

### 觉醒（module/awaken）

`Awaken(Dock)` 遍历船坞可觉醒舰船（`ShipLevel` OCR 只接受 100~125），进入详情后先判资源：金币/芯片/阵列按钮下方有无红字，且 `COST_ARRAY` 缺位时另两按钮右移 54px，需两侧验证一致才认为结果有效。`level125` 先用心智阵列（觉醒+）再用芯片，`level120` 只用芯片；单舰循环觉醒至上限或资源不足，全部耗尽后结束。结束重置收藏与筛选器，延迟到次日。

### 装备管理（module/equipment，基础库）

无独立调度任务，是被组合的能力层：

- `Equipment(EquipmentCodeHandler)`：装备页导航、舰船视图滑动、装备中过滤器、按预设记录穿/卸装备（记录以 `'9'` 分隔各舰索引）。
- `EquipmentChange`：经强化页记录舰船当前装备图标，再逐槽换装；`HardEquipment(Equipment)` 适配困难模式预设入口，演习与 META 则通过 `EquipmentConfigHandler` 应用站位装备码。
- `FleetEquipment`：在编队页按舰队批量穿/卸，被 `FleetSelectionMixin`（主线、宝石收割等）使用。
- `EquipmentCodeHandler`：读取/应用游戏内 Base64 配装码，经模拟器剪贴板交换，仅支持 uiautomator2 系控制方式；可导出到配置，宝石收割（`GemsEquipmentHandler`）据此在换装舰娘时保住原装备。

另有独立 Tool 任务 `AutoEquip`（`module/auto_equip`），基于 `Dock` 在船坞界面通过快速换装为全舰船批量装配仓库中的装备，实现不依赖本库换装流程的另一条链路。

### 指挥喵评分与已有猫建议锁定（工具 MeowfficerScore）

入口为「工具 → 指挥喵评分」，由 `run_meowfficer_score()` 调用 `MeowfficerScore.run()`；来源为本地截图、设备跟拍或自动扫描。`Source=scan` 时可通过「扫描起点」选择默认的「猫窝首只」或仅 CN 支持的「当前天赋页」，报告输出 Markdown、HTML 与 JSON。每只评分完成后立即更新累计报告，启用建议锁定时在锁状态核验后发布；扫描中断保留已发布前缀，不重复评分。自动扫描开始先发布本次零进度，`scannedCount` 包含跳过评分的蓝猫，评分卡仍只包含实际评分结果。三份产物均原子替换，JSON 最后发布，读取不会遇到半写文件；逐只发布不重复记录导出路径日志，写入失败告警后继续游戏流程。新旧主题共用面板在页面可见时约每秒串行读取最新报告，保留展开选择及已有内容；独立 HTML 文件同步生成，已打开的静态 HTML 页面通过刷新获取最新内容。训练领取新猫的锁定规则独立维护在[日常维护模块](daily-maintenance.md#指挥喵)，不由本工具开关替代。

`MeowfficerScore.MeowfficerScore.LockByAdvice` 默认关闭，只在 `Source=scan` 时改变已有猫的锁定状态。扫描器在每只猫当前天赋页内完成识别、评分与锁状态处理：金、紫猫完整识别后按最终培养建议操作，`feed` 解锁，`pending`／`reroll`／`keep` 锁定；正向确认蓝猫后不评分，设置未锁定，包括解除已有锁。天赋不完整或猫种未知时，仅在当前猫、页面和锁状态确认后保护锁定；无法确认这些前置条件时不操作，不能用不完整结果解锁。点击后继续截图确认锁状态，操作结果及跳过原因写入报告。

`score_lock.py` 的普通建议改锁阶段最多点击一次锁切换。点击前页面或当前猫身份未知时，返回 `skipped`，不操作；原猫已符合目标锁状态时返回 `unchanged`，无需点击。点击后出现临时页面或身份不匹配时，先持续截图等待，不在其他猫上点击、不返回猫窝；原位等待阶段不补手势，也不再次切换锁。只有原天赋页、原身份与目标锁状态连续两帧确认后，才返回 `changed`，允许继续后续步骤；任何页面／身份失配、锁状态未知或相反状态都重置连帧计数。

锁状态等待沿用 `Timer(8, count=12)`，实际点击后仅重置一次，后续过渡不延长计时。该计时器须同时达到时间与检查访问次数条件才触发，不是 8 秒或 12 帧的单独硬上限。达限仍未确认原猫目标状态时保持 `unconfirmed`；仅仍在天赋页却显示不同身份、且拥有 CN 连续扫描本轮恢复上下文时，才允许一次已读序列恢复。原猫锁状态未知或相反时不导航，其他情况及恢复失败由上层停止扫描，保存部分报告与已有错误现场；设备异常仍直接上抛。

`lock_recovery.py` 只在建议锁定回调期间启用。正常扫描保存本轮捕获结果和精简的身份、三项属性裁剪，零额外 OCR；恢复时完整读取当前猫，要求姓名、明确等级与品质、全部天赋、精确三项属性及身份裁剪唯一对应本轮一个旧记录。先预核验该锚点到原目标之间的全部记录完整且唯一，再逐次仅在立绘上左滑，并完整复核每一只对应已读序列的下一项。恢复手势使用 `reset_history=False`，只有完整接受预期下一项后才清理操作历史。资料未知或重复、跳跃、手势未切换、任一复核不符均停止，最多按锚点到目标的已读距离滑动，每个目标仅尝试一次。途中不重新评分、不改锁、不增加已读数量；普通扫描前四次相同仍可继续的策略不用于恢复定位。从当前天赋页开始时，缓存只覆盖本次起点及之后已读的猫；若回跳到起点之前未读取的位置，无法唯一定位就停止，不盲滑寻找，也不返回猫窝。

回到原目标后，进行两次有限的完整目标读取：每次都须确认姓名、明确等级与品质、全部天赋、精确三项属性及原身份裁剪，再从同一已核验新帧读取目标锁状态。两次全部成立才将结果改为 `changed`，不能仅凭同名同级的小身份区域确认。任一资料未知、身份不符、锁状态未知或相反均立即失败，不另起等待计时、不再次导航或点击锁；失败保持 `unconfirmed` 并走原停止保护。恢复状态、起止序号、滑动次数与原因写入锁操作的 `recovery` 元信息，页面复用普通原因字段；不改 API，全程不回猫窝。

针对用户已核实的当前客户端连续切猫记录行为，`lock_refresh.py` 在开启 `LockByAdvice` 的自动扫描中每记录 12 只做一次预防刷新；`ScanStart=current` 另在本次第 1 只完成建议处理后追加一次起点刷新。检查点为第 1、12、24、36……只，首只刷新不改变周期序号。蓝猫计入，普通改锁不重置批次，末猫恰在检查点也执行；默认 `cattery` 没有额外首只刷新。关闭建议锁定的扫描保持只读，不执行双切。检查点的普通建议操作须已确认 `changed` 或 `unchanged`，否则直接记录未确认并停止，不能跳过检查点继续扫描。

周期双切复用本只已读的身份截图，开始前只取新截图确认天赋页、原猫身份、当前锁状态及至少一个完整可见行框。完整行须满足 `top > 152`、`bottom < 588`、高度 78～94；无可确认行框时零点击停止。缓存行框几何、三项属性数字与完整可见标题的静态像素，原锁状态取普通建议操作完成后的实际状态。随后执行一次锁按钮点击，间隔 0.5 秒再点击同一按钮；两次点击之间不 OCR、不截图、不读取或滚动天赋，也不回猫窝。该间隔仅控制两次操作的间距，不用于猜测页面就绪。

结束后新帧须具有相同完整行框几何，静态属性数字与可见标题统一执行严格字形比对：原裁剪副本与当前裁剪均做 3×3 高斯模糊，再要求均差不超过 3、通道差超过 20 的像素占比不超过 2%；以亮度小于 180 的像素至少 32 个判定有墨字，前后墨字存在状态须一致，有墨字时归一化相关相似度至少 0.97，避免浅背景稀释单字或小数字变化。身份、静态资料或锁状态短时失配只继续截图并重置连帧计数，恢复后连续两次可见静态资料与原锁状态成立才成功；有限等待到限仍未确认才停止，不补第三次点击。核验仅覆盖当前可见静态区域，不能区分可见资料完全相同的不同猫。普通建议改锁的既有异常恢复保持独立，周期双切不调用完整资料重读或补滑；正向完成后才清理已完成按钮历史，失败保留保护记录。

刷新审计在当前锁操作的 `periodicRefresh` 中记录序号、`trigger`、`before`、`after`、`status`、`reason` 与各阶段 `steps`；`trigger=current_start` 表示当前起点首只刷新，`periodic` 表示每 12 只的检查点，报告原因分别标注。步骤的 `sent` 只表示点击指令已发送，不把未经截图核验的单次操作记为 `changed`；总状态 `verified` 表示原可见静态资料及原锁状态已连续核验。记录提前挂入共享条目，异常时保留已执行进度；开始前中断的 `pending` 收尾为 `unconfirmed`，已进入阶段保留原阶段原因，原异常继续传播。报告普通原因字段汇总刷新结果，不增加 API 契约；刷新未确认时保存部分报告并停止，报告终态不遗留 `pending`。

完整性由 `scan_capture.py` 与 `scan_coverage.py` 共同确认。先由现有 `_stable_frame()` 持续截图核验本只画面；仅当 CN 新稳定帧同时确认天赋页、原猫身份与 `scan_scroll.py` 中已校准的五槽顶部布局时，直接读取行，不发送回顶手势。未满足条件时沿用原有有界回顶：向顶部滑动一次后的稳定画面匹配校准布局即确认到顶，未知布局、非 CN 或手势未到位时继续原核验与按需补滑；手势长度保持原值。从第 1 行到首个完整「未习得」栏连续读全后，即可确认全部已学天赋，直接评分并继续下一只，不再为后续空槽滑到底部。未习得栏须有完整行框，两路 OCR 均精确读出「未习得」且置信度在 0.9～1 之间，并同时确认浅青空图标与空白正文，不参与评分。若已学天赋需要滚动读取，在核验实际位移、连续补全前面各行并确认首个完整空栏后，也可提前结束。终点之后的正常边缘半行不必再滑动补全；空栏前缺行或未知、已有永久矛盾，或已观察到空栏后还有已学天赋时，不采用这一完成条件。

当前客户端切猫会继承前一只的列表位置。前一只未下滚时，下一只通常保持顶部，新帧满足上述正向条件即可零回顶读取；前一只下滚后，下一只通常需回顶一次，实际未到位仍按有界流程补滑。首只或当前天赋页起点已经在顶部时也免回顶。蓝猫不读取或移动天赋列表，下一只金、紫猫仍凭自身新帧判断；锁操作与恢复可能改变位置，也重新依据当前画面，不缓存跨猫的顶部标记。此优化不新增 OCR 或固定等待，不改变未习得栏、天赋全集完整性与错误保护条件。

当前 CN 客户端的[天赋槽数常量](https://github.com/AzurLaneTools/AzurLaneLuaScripts/blob/main/CN/model/const/commanderconst.lua)为 `MAX_TELENT_COUNT = 5`，[天赋页 `UpdateTalents`](https://github.com/AzurLaneTools/AzurLaneLuaScripts/blob/main/CN/view/commander/view/pages/commandercattalentpage.lua)按该常数调用 `uilist:align`，固定显示五个槽位。因此，已确认校准顶部后，将真实滚动位移映射到第 1～5 槽，五槽连续完整且无矛盾、未观察到第 6 槽、末槽之后没有未对应行框的可见内容时，可直接结束读取，省去到达底部后的两次重复确认手势。该完成条件证明全部槽位已读全，不依赖末框完整或白色尾部推断物理底部；仅适用于已校准的 CN 布局，其他布局和服务器保留原流程。

没有可靠空栏终点，也不满足已知五槽全部覆盖时，继续核验物理底部与首行到末行的完整连续覆盖，边缘半行须在相邻画面中完整读取；不能按 OCR 名字数量或「没有新天赋」推断到底。每次滚动位移由真实图像重叠测量；效果说明横向滚动、图标闪光影响整区域匹配时，以独立行框和至少两个非空完整标题补证唯一位移。所有重叠完整标题须满足原像素差阈值和严格字形相似度，空标题不提供位移证据；同一静态证据也用于确认页面稳定和列表到顶、到底，不把正文动画误当作纵向移动。漏行、未知位移、重复天赋线、同一行跨帧题名或等级矛盾、底部未对应行框的内容仍保护锁定；同一位置的暂时识别失败可由后续完整帧补全，明确矛盾不能被补读覆盖。

各完成路径均保留结束时的当前猫身份复核。金紫猫的 `ScanCapture.talents_complete` 单独表示已学天赋全集已确认，允许原始猫种未知的自定义姓名参与切换比对；自动解锁仍需包含猫种确认的 `complete`，不因此放宽评分与锁状态保护。

设备截图保持 RGB，进入现有 OCR 预处理时显式转为 BGR，几何与位移比较仍使用原截图。品质需精确、高置信度确认；原始或增强读数之一偏低时，只有另一个已精确确认且两次颜色字形分割补读也一致才接受，不降低置信度门槛、不按猫种推断品质。天赋名按已知名称精确读取；国服「飓风之眼」可由完整四字的严格图像模板补充确认，限制位置、唯一命中及无额外文字，不将「风之眼」等错字映射为已知天赋。

完整行内的标题被 OCR 分成两个横向连续、垂直范围相近的未知碎片时，`scan_title.py` 可从原始完整标题像素提取两种深色字形，再独立识别整个名称。两个新结果都须是置信度至少 0.9 的精确已知标题，并与原变体已可靠确认的标题一致；碎片不拼接、不参与名称或置信度合并。无效坐标、缺失置信度、模型失败、两个完整已知标题或已知名称矛盾不能通过该补读放行。原分框结果与新增读数一并保留在行诊断证据中。

原图已经以高置信度精确读出已知标题，而增强图以高置信度读出未知误字时，`padded_title_variants()` 也可补证：原始完整标题区域的深色笔画必须不碰四边，再补 8 像素白边，分别按 160、185 阈值提取两份完整字形。两次新增 OCR 都须精确命中原图的同一已知标题，置信度均在 0.9～1 之间；原始误字和补读证据一并保留，不设别名、不降低阈值。已知标题冲突、非法读数、模型失败或原字形碰边仍拒绝接受。可靠补全的行按原有连续覆盖规则参与首个完整「未习得」栏之前的已学前缀确认，不因一次增强误字重复滑动；其他未完整行、空栏核验与身份复核仍按原要求处理。

`scan_retry.py` 仅对完整行框内尚未可靠读出的标题补取最多两次稳定新帧。补读前确认同一只猫、天赋页、原列表位置及静态标题未变化，每次仍要求原有的两路高置信精确识别；旧的已知矛盾永久保留。完整帧与正常边缘半行不触发补读，不增加滑动或返回猫窝。顶部已确认时，以实际首框定位第 1 行；首框缺损仍保护，不把后续行改编号为首行。

正常读取结束仍不完整时，`scan_diagnostics.py` 在 `log/meowfficer_diagnostics/<时间_UUID>/` 保存本次顶部与最后读取帧的天赋面板、行框标注图和 `evidence.json`。图片只包含 500×436 天赋列表，JSON 记录各次初读、滚动与补读的行框、已读标题、实际 OCR 原文和置信度、完整标记、偏移和保护原因，并指明图片对应的帧。无法核验位移的失败画面也单独保存，偏移为 `null`，不加入覆盖或评分；不保存整屏或账号区域，不重新操作游戏。JSON 最后原子发布，普通保存失败仅告警，原保护结果与控制异常处理不变。

猫种按显示名与已知原名精确匹配推定，允许明确的「限定＋原名」前缀，不使用模糊匹配，也没有独立立绘或技能鉴定；无法确定原始猫种的自定义名保护锁定。切换前先记录待核验操作；原位等待及符合条件的一次恢复后仍无法确认锁状态时，请求人工检查，设备异常继续上抛，两种情况都先保存已有部分报告，避免再次盲目切换。

国服扫描由 `scan_continuous.py` 与 `scan_roster.py` 组织。默认 `MeowfficerScore.MeowfficerScore.ScanStart=cattery` 沿用原入口：先在猫窝确认列表顶部、拥有数与容量，选中首猫并核验选择环及稳定身份后进入天赋页。启用建议锁定时，该入口必须正向确认「等级」排序；该排序下锁状态改变不重排的行为已经核实。拥有数、页面、所需身份或排序无法确认时停止保护，不通过返回猫窝恢复继续扫描。

`ScanStart=current` 仅适用于已校准 CN 中文客户端。用户须预先在猫窝按等级排序并关闭按锁状态筛选，手动打开起始猫的天赋页后启动。入口只正向确认当前天赋页、猫名与等级，直接读取本只；不导航猫窝、不读取拥有数、起始位置或排序，也不重选首猫。排序和筛选无法从天赋页核验，由用户准备；服务器不支持或页面、身份未能确认时明确提示并停止。两种起点后续均直接在左侧立绘向左滑动，持续截图确认当前页面与实际猫身份后读取，不预读每屏 12 格，也不在同名、锁状态改变或跨屏时返回猫窝。

`scan_next.py` 每次只发送一次立绘左滑。观察画面稳定且同一候选姓名、等级连续两次读取一致后，姓名不同或双方明确等级不同可尽快确认下一只，并清理已完成的操作历史；同名候选保留至少 12 帧观察，满足条件即可交回，不强制等待 8 秒。短时页面或列表不稳定时继续截图，等待自该手势开始计时且不重置；至少观察 12 帧后达到 8 秒，或达到 40 帧上限时仍不能确认，则停止。稳定性独立比较姓名与等级小框，并复用 `_same_panel()` 的行框、完整静态标题规则；宽资料区底纹和旁边按钮动画不参与身份证据，原差异阈值与真实内容变化保护保留。

`defer_same_name=True` 仅在 CN 连续扫描启用。同名候选稳定双读后，等级一端未知时可将实际候选交回完整天赋读取，不填上一只的等级；这不代表已经证明切换，不清理本次手势历史。只有后续完整捕获满足既有差异证据要求，才接受下一只；完整天赋相同且等级未知时仍停止保护，连续五次完全相同规则不变。其他卡片遍历保持默认关闭此延后裁决。观察最终失败时，日志记录 `frames`、`pageUnknown`、`viewUnstable`、`nameUnknown`、`stable`、`confirmed`、`lastRead` 与 `reason`，错误现场仍由现有停止机制保存。

`ScanLimit` 限制本次接受记录的数量，包括起始猫及跳过评分的蓝猫，不按原猫窝位置计数。默认 `cattery` 的 CN 扫描达到实际拥有数或该上限后结束，`ScanLimit=0` 按实际拥有数扫描；拥有数为零时留在猫窝，入口核验失败也不继续进入。`current` 不知道列表总数、起始位置或剩余数量，正上限到达即结束，`ScanLimit=0` 则沿用下述五次完全相同的停止规则，不能据此宣称已读完全部剩余猫。进入天赋页后完成或停止均保留当前页。`ScanPasses` 不限制 CN 数量；EN／JP／TW 仅支持原猫窝卡片遍历与翻屏上限，不能从当前天赋页开始。

当前猫姓名只从左下角姓名框 OCR，等级独立从经验条 OCR；同一行的所属舰队名和下方属性数值不进入候选。宽资料区域仅用于画面稳定性比较，不用文本长度从中推断猫名。姓名不同，或双方等级均明确且不同，即可确认切换。其余同名猫先要求双方全部天赋完整；完整天赋签名不同也可确认切换，不依赖等级或额外属性 OCR。完整天赋相同后，双方等级必须都明确，再核验品质；品质不同也可确认切换，等级、天赋及品质均相同时才独立核验后勤、指挥、战术三项静态属性。不完整天赋子集和未知品质不能作为切换证据；等级未知不能累计为连续相同猫。蓝猫按既定策略跳过天赋读取与评分，同名且空天赋相同时仍需明确等级、品质，再比较三项属性。所需证据无法确认时停止，不用缺失字段推断切换成功或手势未生效。

`_read_current_cat()` 先沿用 `parse_level()` 的原有等级解析兼容；已解析到等级时直接返回，不增加 OCR，也不另加新补读的置信度门槛。仅普通解析为未知且原 OCR 未发生模型异常时，才调用 `scan_level.py` 的严格补证。新补证只允许原检测为空或单框合法等级，并要求显式 `LV`／`LW`／`IV`／`WV` 前缀、1～60 数值和有效置信度；低分合法原数字仍用于冲突核验。在 CN 1280×720 页面原等级条内部 `(365, 600, 438, 623)` 区域，按 235、245 阈值提取完整白字，笔画须不碰区域四边，再补白边放大。两路均须以 0.9～1 的置信度精确读取同一等级，且不能与原数字冲突。非法文本、多框、缺失或无效置信度、越界数值、裁切均不能通过补读旁路；原模型异常保持失败，不伪装为空检测。空结果或字母 `I` 不默认填为 1，不继承前猫等级；流程异常继续传播，其他服务器或未校准画面不启用白字补读。

静态属性正常双路读清时不增加 OCR。原始两路至少一路高置信度确认纯数字，另一路为空或同值但偏低时，可从完整数字区域提取两种灰色字形；两次新增读数均须高置信度且与原数字一致。原始数值冲突、无效置信度、多框、模型失败、非数字、彩色文字或裁边不能由补证覆盖；失败日志记录具体属性字段、数字置信度和拒绝原因，结果仍为未知并触发原停止保护。

按用户确认的重复策略，左滑后姓名、等级、完整天赋、品质和三项静态属性均与上一只相同，连续第 1～4 次仍作为下一只记录并执行当前猫回调；第 5 次相同则停止，不记录该次结果、不执行该次回调，并保存已有报告、保留天赋页。任一核验字段明确变化后重置连续重复计数。真正连续资料完全相同的猫可能被该规则提前截断；若手势未生效或已经停在真实末猫，前四次可能重复记录同一只。因此当前起点模式没有完整遍历证明，也不对全局记录去重。这是用户选择的遍历边界，不将第五次相同直接判为已到最后一只。

评分工具请求人工接管时，日志记录具体原因；设备已有有效缓存截图时，同时保存到 `log/error/meowfficer_score/<时间及唯一后缀>/screen.png` 和 `reason.txt`。现场目录用普通创建模式继承父目录权限，避免 Windows 上临时目录的仅所有者权限导致保存后无法读取；同一时间的现场以 UUID 区分，目录重名只换新名字，不能覆盖原件。保存使用停止时已有的画面，不重新截图或操作游戏；保存失败单独告警，不覆盖原失败原因，也不吞掉其他设备异常。

同名猫逐条记录，不按姓名或天赋内容去重。国服默认猫窝起点以确认的拥有数和扫描上限控制结束，当前天赋页起点以本次上限和五次完全相同规则控制结束；异常时先保存已有部分报告，不能仅由左滑身份未变推断已到末尾。锁操作仍只依据当前页面刚读取的天赋，不能用报告中的名字回查另一只猫。显示名也可修改为另一种猫的原名，名称匹配不能代替真实猫种鉴定，这类改名应人工核对评分口径。

WebUI 评分面板同时显示逐猫锁定记录：当前猫、原状态、截图确认后的状态、处理结果和原因，同名猫逐条保留。报告只有蓝猫或识别失败项、没有评分时，仍显示处理记录及完整报告入口。`meowfficer.scoreReport` 仅在新报告具有 `lockActions` 时返回该字段，并按查询数量限制最新有效条目；老报告响应不增加字段，接口读取不会改写报告。

新版和旧版界面的评分报告默认收起猫评分卡与锁定记录，标题、数量、生成时间、刷新、查看完整报告和清空报告仍可使用，避免长报告把下方日志与运行入口推远。点击“展开报告”查看详情，再次收起不会重置卡片中其他评分口径的展开状态；当前页面的手动刷新与自动轮询保留报告的收起／展开选择，重新进入页面时默认收起。

扫描在正向确认当前猫的天赋页与身份后开始新的读取阶段，按已接受的切换结果清理已完成阶段的 `MEOWFFICER_NEXT` 与 `SWIPE` 记录；识别未知或达到连续重复停止条件时不清理保护。进入下一只的读取阶段时处理此前的滑动历史，避免合法的跨猫滑动累积触发重复操作保护；同一只猫的读取期间不清理滑动记录，保留有限滑动次数、页面与身份校验及设备异常上抛，其他按钮记录与全局保护阈值保持原有规则。

本地截图与设备跟拍保持只读，不受此开关影响。扫描锁定当前只适配经截图校准的国服中文客户端，EN／JP／TW 缺少对应锁状态资源，跳过锁定操作并说明原因。该功能不自动喂猫、补点或洗点，解锁后是否被既有强化流程用作材料仍由训练任务及其材料条件决定。

## 16. 修改注意事项

- **assets.py 一律生成**：各目录 `assets.py` 由 `uv run -m dev_tools.button_extract` 从截图提取，手改会被覆盖；新活动按钮先补对应服务器的截图资源。
- **服务器差异有两套写法**：`@Config.when(SERVER=...)`（SOS、装备更换等按服务器生成属性）与 `module.config.server` 的模块级 if 分支（minigame、private_quarters.status、daily 的 OCR 颜色）。新增适配时沿用所在模块的既有写法，避免混用。
- **活动映射是手工维护点**：`raid.raid_name_shorten`、`war_archives.dictionary.dic_archives_template`、`eventstory` 的特判活动列表、`raid_ocr` 的各活动 OCR 参数。新活动要同时补 assets、映射与（必要时）campaign 地图；作战档案优先用 `dev_tools.war_archives_update` 生成而不是手写。
- **沉船链路通过政策复用结算**：`RaidScuttleRun`、`CoalitionScuttleRun` 豁免额外心情，联盟沉船再指定整关基础消耗及专用确认按钮；红脸继续确认。修改公共结算时同时回归正常/沉船的共斗和联盟，详见 [战败与结果记账](../defeat-handling.md)。
- **收尾语义不要混用**：日常类任务用 `task_delay(server_update=True)`；一次性/耗尽类用 `Scheduler_Enable=False`（必要时配合 `task_stop()`）；进度型状态（`EventDaily_LastStage`、`WarArchives_DailyRunCountRemain`、演习刷新计数）依赖配置持久化，不要在循环中无保护地直写。
- **每日任务顺序依赖退出重进**：`Daily` 与 `EventStory` 等模块对「打完一关后界面顺序会乱」做了退出重进处理，改动导航逻辑时保持该行为。
- **OCR 修正绑定当前字体**：`DatedDuration`、`RaidCounterPostMixin`、`OcrDataKey` 等后处理针对当前游戏 UI 字体，游戏改版后先拿旧截图离线验证。
- **作战委托是优先级末位的排他任务**：委托期间主线/活动出击必然失败。给它改时间预算（委托时长、兑换）时，确认 `handover_idle_time` 的维护分支仍把维护日整段让路。
- **META 奖励没有独立任务入口**：改它的页面流程要回归统一 `OpsiAshBeacon` 任务内的支援和信标/档案阶段（收尾 `ui_goto_main` 的约束见大世界辅助模块）。
- **装备码依赖剪贴板**：需 uiautomator2 系控制方式（`equipment_code_supported()`），换控制方式前确认该能力是否被下游（宝石收割）依赖。

## 20. 相关模块

- [日常维护模块合集](daily-maintenance.md) —— 委托、科研、宿舍等同类的日常收菜任务
- [退役与装备](retire-equipment.md) —— 退役/强化流程，建造收菜与演习装备依赖它
- [岛屿系统](island.md) —— 同期的另一组游戏功能任务
- [战役执行](../campaign.md) —— `CampaignRun` 与活动地图加载，活动/档案/困难模块的共同底座
- [战斗系统](../combat.md) —— 演习、每日、突袭、联动战斗循环的公共实现
- [大世界辅助模块](../os/auxiliary.md) —— META 奖励的调用方（信标攻击/协助任务）
- [处理器层](../handler.md) —— 各模块依赖的弹窗、登录与信息栏处理
