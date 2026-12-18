"""运行状态、日志和截图适配层，浏览器断开不会停止任务。"""
import io
import re
import threading
import time
from datetime import datetime, timedelta

from rich.console import Console

from module.api.protocol import ApiError
from module.config.server import to_server
from module.persistence.database import configured_database, get_database
from module.logger import logger
from module.runtime.process_manager import ProcessManager
from module.runtime.single_task import is_run_once_allowed, is_single_task, single_task_state

STATES = {1: 'running', 2: 'stopped', 3: 'error', 4: 'updating'}


def monthly_statistics_resources(instance: str) -> list[dict]:
    """获取大世界总览本月累计统计资源（海里数与行动力资产）。

    Args:
        instance: 配置实例名称。

    Returns:
        list[dict]: 格式化后的资源字典列表。
    """
    from module.config.time_source import now as current_time
    from module.statistics.cl1_database import db as cl1_db

    today = current_time()
    latest = cl1_db.get_latest_ap_resources(instance, today.strftime('%Y-%m'))
    if not latest:
        return []
    distance = latest['distance']
    asset = latest['asset']
    return [
        {'name': 'Distance', 'label': '海里数', 'value': distance.get('distance'),
         'limit': None, 'total': None, 'record': str(distance.get('ts', '')).replace('T', ' ')[:19]},
        {'name': 'ActionAsset', 'label': '行动力资产', 'value': asset.get('asset'),
         'limit': None, 'total': None, 'record': str(asset.get('ts', '')).replace('T', ' ')[:19]},
    ]


class RuntimeService:
    """运行时管理服务。

    提供多实例进程状态查询、启动停止控制、日志流缓存以及运行截图适配。

    Attributes:
        configs: 配置管理服务实例。
        logs_cache: 各实例日志游标及历史项缓存。
        lock: 日志缓存访问的可重入互斥锁。
    """

    def __init__(self, configs):
        """初始化运行时管理服务。

        Args:
            configs: 配置服务实例。
        """
        self.configs = configs
        self.logs_cache = {}
        self.lock = threading.RLock()
        self.database = get_database(getattr(configs, 'directory', None))
        # 入口迁移完成后才回填；首次采集同样会检查版本标记。
        if hasattr(configs, 'names') and self.database.path.is_file():
            from module.statistics.cl1_database import Cl1Database
            cl1_db = Cl1Database(store=self.database)
            for name in configs.names():
                try:
                    with cl1_db._stats_transaction() as conn:
                        cl1_db.ensure_coins_history(name, conn)
                        cl1_db.ensure_coins_cleanup(name, conn)
                except Exception as exc:
                    # 回填属于辅助操作；单个实例损坏或锁超时不能阻断整个 WebUI。
                    logger.warning(f'实例 {name} 物资历史回填失败，已跳过：{exc}')

    def _record_running_now(self) -> None:
        """把当前的运行集合立刻落盘。

        启停即写，不再只在退出时写一次：这样即使之后进程被直接杀掉，记忆里也已经
        是杀掉之前的状态，不会退回更早的一次记录。

        """
        try:
            running = ProcessManager.running_instances()
        except Exception:
            logger.exception('无法枚举运行实例，运行状态未记录')
            return
        try:
            from module.runtime.startup_memory import record_running
            record_running(instance.config_name for instance in running if not is_single_task(instance))
        except Exception:
            logger.exception('记录运行状态失败，记忆运行可能不准确')
    def manager(self, instance: str) -> ProcessManager:
        """获取指定实例的进程管理器。

        Args:
            instance: 实例名称。

        Returns:
            ProcessManager: 进程管理器实例。
        """
        self.configs.path(instance)
        return ProcessManager.get_manager(instance)

    @staticmethod
    def _display_snapshot(name, manager):
        """启停占锁时复用整份快照，避免读取半套按钮状态或等待进程队列。"""
        if manager is None:
            return 2, None, None, False, None
        lock = ProcessManager._get_lifecycle_lock(name)
        if not lock.acquire(blocking=False):
            return vars(manager).get('_last_display_snapshot', (
                getattr(manager, '_last_display_state', 2), None, None, False, None))
        try:
            state = manager.display_state() if isinstance(manager, ProcessManager) else manager.state
            running = getattr(manager, 'current_task', None) if state == 1 else None
            single = single_task_state(manager, alive=state == 1)
            snapshot = (state, running, single, bool(getattr(manager, 'stopping', False)),
                        getattr(manager, 'started_func', None))
            manager._last_display_snapshot = snapshot
            return snapshot
        finally:
            lock.release()

    def instances(self) -> list[dict]:
        """获取所有配置实例的状态列表。

        Returns:
            list[dict]: 包含实例名、运行状态、当前任务、模拟器序列号、服务器检测配置及游戏地区的列表。
        """
        result = []
        for name in self.configs.names():
            data, _ = self.configs.read(name)
            emulator = data.get('Alas', {}).get('Emulator', {})
            package = emulator.get('PackageName', 'auto')
            # ServerName 仅用于开服检测；自动包名的地区要等设备检测后才能确定。
            region = to_server(package) if package and package != 'auto' else None
            manager = ProcessManager._processes.get(name)
            state, current_task, *_ = self._display_snapshot(name, manager)
            result.append({'name': name, 'status': STATES.get(state, 'stopped'),
                           'currentTask': current_task,
                           'serial': emulator.get('Serial', 'auto'), 'server': emulator.get('ServerName', 'cn'),
                           'region': region})
        return result

    @configured_database
    def overview(self, instance: str) -> dict:
        """获取指定实例的总览信息。

        汇总实例的运行状态、任务队列计划、看板统计资源及模拟器配置。

        Args:
            instance: 实例名称。

        Returns:
            dict: 实例总览数据字典。
        """
        data, revision = self.configs.read(instance)
        manager = ProcessManager._processes.get(instance)
        tasks = []
        from module.config.time_source import now as current_time
        from module.submodule.utils import get_available_mod
        now = current_time().isoformat(sep=' ')
        state, running, single_task, stopping, started_func = self._display_snapshot(instance, manager)
        if single_task:
            running = single_task['name']
        from module.island.seasonal_scheduler import effective_task_enabled
        for task, groups in data.items():
            # 根节点也包含实例身份等内部元数据，只有参数组字典才属于任务。
            if not isinstance(groups, dict):
                continue
            scheduler = groups.get('Scheduler', {})
            if effective_task_enabled(data, task, instance) or task == running:
                next_run = str(scheduler.get('NextRun', ''))
                tasks.append({'name': task, 'nextRun': next_run, 'pending': next_run.replace('T', ' ') <= now,
                              'runOnceAllowed': is_run_once_allowed(data, getattr(self.configs, 'template', {}), task),
                              'state': 'running' if task == running else 'pending' if next_run.replace('T', ' ') <= now else 'waiting'})
        from module.config.task_priority import parse_task_priority
        priority = parse_task_priority(data.get('General', {}).get('YukikazeTaskManager', {}).get('TaskPriorityAdjustment'))
        order = {task: index for index, task in enumerate(priority)}
        tasks.sort(key=lambda item: (-1, 0) if item['state'] == 'running' else
                   (0, order.get(item['name'], len(order))) if item['pending'] else (1, item['nextRun']))
        resources = [{'name': name, 'label': self.configs.translate(f'{name}._info.name'),
                      'value': values.get('Value'), 'limit': values.get('Limit'), 'total': values.get('Total'),
                      'record': values.get('Record')}
                     for name, values in data.get('Dashboard', {}).items() if 'Value' in values]
        resources.extend(monthly_statistics_resources(instance))
        from module.maintenance import get_maintenance_snapshot, server_for_config
        maintenance = get_maintenance_snapshot(
            server_for_config(data), directory=getattr(self.configs, 'directory', None)
        )
        # stopping：用户点了停止、正在等当前任务在安全点退出（温柔停止）。
        # 前端据此把启停按钮显示成「停止中…」，再点一次即强制停止。
        return {'instance': instance, 'revision': revision,
                'status': STATES.get(state, 'stopped'),
                'stopping': stopping,
                'singleTask': single_task,
                'schedulerRunning': state == 1 and started_func in {'alas', *get_available_mod()},
                'tasks': tasks, 'resources': resources,
                'maintenance': maintenance,
                'emulator': data.get('Alas', {}).get('Emulator', {})}

    def start(self, instance: str, task: str = None) -> dict:
        """启动实例的调度器或指定独立任务。

        Args:
            instance: 实例名称。
            task: 可选的任务名称；若为 None 则启动主调度器。

        Returns:
            dict: 启动后的最新实例总览数据。

        Raises:
            ApiError: 实例已在运行 (INSTANCE_RUNNING)、任务不支持单独运行 (INVALID_PARAMS)
                或进程启动失败 (START_FAILED)。
        """
        with ProcessManager._get_lifecycle_lock(instance):
            manager = self.manager(instance)
            if manager.alive:
                raise ApiError('INSTANCE_RUNNING', '实例已在运行，请先停止当前任务')
            if task:
                from module.submodule.utils import get_available_func
                if task not in get_available_func():
                    raise ApiError('INVALID_PARAMS', '该任务不支持单独运行')
            from module.runtime.updater import updater
            manager.start(task or 'alas', ev=updater.event)
            if not manager.alive:
                raise ApiError('START_FAILED', '任务未启动，请检查服务是否正在重启')
        self._record_running_now()
        return self.overview(instance)

    def run_once(self, instance: str, task: str) -> dict:
        """单次执行启用的普通任务，不启动主调度器。"""
        from module.runtime.single_task import run_once
        run_once(instance, task, configs=self.configs)
        self._record_running_now()
        return self.overview(instance)

    def stop_once(self, instance: str, task: str, run_id: str) -> dict:
        """立即停止指定轮次的单次任务，不运行停止后的收尾动作。"""
        from module.runtime.single_task import stop_once
        stop_once(instance, task, run_id, configs=self.configs)
        self._record_running_now()
        return self.overview(instance)

    def emulator_status(self, instance: str) -> dict:
        """按最近检测结果和当前配置计算重启预计时间，只读取缓存与配置。"""
        data, _ = self.configs.read(instance)
        alas = data.get('Alas', {})
        settings = alas.get('EmulatorManagement', {})
        manager = ProcessManager._processes.get(instance)
        state, _, _, _, started_func = self._display_snapshot(instance, manager)
        running = state == 1 and started_func == 'alas'
        sample = manager.emulator_uptime_snapshot() if manager else {}
        if sample.get('serial') != str(alas.get('Emulator', {}).get('Serial', '')):
            sample = {}
        scheduled = bool(settings.get('ScheduledEmulatorRestart', False))
        try:
            interval = int(settings.get('RestartIntervalHours', 4))
        except (ValueError, TypeError):
            interval = 4
        if not 1 <= interval <= 24:
            interval = 4
        available = bool(sample.get('available', False))
        next_restart = None
        if scheduled and available:
            next_restart = sample['checkedAt'] + interval * 3600 - sample['uptimeSeconds']
        return {
            'instance': instance,
            'uptimeSeconds': sample.get('uptimeSeconds'),
            'checkedAt': sample.get('checkedAt'),
            'lastAttemptAt': sample.get('lastAttemptAt'),
            'available': available,
            'scheduled': scheduled,
            'force': bool(settings.get('ForceScheduledRestart', False)),
            'intervalHours': interval,
            'nextRestartAt': next_restart,
            'serverTime': time.time(),
            'schedulerRunning': running,
        }

    def stop(self, instance: str, *, soft: bool = True) -> dict:
        """停止实例的运行。

        Args:
            instance: 实例名称。
            soft: 是否温柔停止（界面停止按钮用）。True 时先通知 worker，让当前任务
                在安全点退出（最长 5 分钟），等待期间再次调用即强制终止；MCP 等
                非界面入口传 False，保持立即终止。

        Returns:
            dict: 停止后的最新实例总览数据。

        Raises:
            ApiError: 进程未能全部正常终止时抛出 STOP_FAILED。
        """
        with ProcessManager._get_lifecycle_lock(instance):
            manager = self.manager(instance)
            stopped = manager.stop() if is_single_task(manager) else manager.stop_by_user(soft=soft)
            if not stopped:
                raise ApiError('STOP_FAILED', '尚未确认全部工作进程停止，请检查日志后重试')
        self._record_running_now()
        return self.overview(instance)

    def logs(self, instance: str, after: int = 0) -> dict:
        """获取指定实例增量日志记录。

        Args:
            instance: 实例名称。
            after: 客户端当前的日志序列号游标。

        Returns:
            dict: 包含最新游标、是否重置标志及日志条目列表的字典。
        """
        self.configs.path(instance)
        with self.lock:
            manager = ProcessManager._processes.get(instance)
            renderables = list(manager.renderables) if manager else []
            # 用对象身份匹配重叠区，旧管理器裁剪日志后仍保持单调递增游标。
            cache = self.logs_cache.setdefault(instance, {'last': None, 'sequence': 0, 'entries': []})
            start = 0
            if cache['last'] is not None:
                for index in range(len(renderables) - 1, -1, -1):
                    if renderables[index] is cache['last']:
                        start = index + 1
                        break
            console = Console(file=io.StringIO(), width=160, color_system=None)
            for renderable in renderables[start:]:
                with console.capture() as capture:
                    console.print(renderable)
                content = capture.get().rstrip('\r\n')
                cache['sequence'] += 1
                match = re.search(r'\b(DEBUG|INFO|WARNING|ERROR|CRITICAL)\b', content)
                cache['entries'].append({'id': cache['sequence'], 'level': match[1] if match else 'INFO',
                                         'text': content[:12000]})
            if renderables:
                cache['last'] = renderables[-1]
            cache['entries'] = cache['entries'][-400:]
            entries = cache['entries']
            reset = after > cache['sequence'] or (entries and after < entries[0]['id'] - 1)
            return {'instance': instance, 'cursor': cache['sequence'], 'reset': bool(reset),
                    'entries': [entry for entry in entries if reset or entry['id'] > after]}

    def capture(self, instance: str) -> dict:
        """获取运行器已产生的最新一帧预览截图。

        兼容旧方法名，只返回已有帧，绝不主动触发设备截图。

        Args:
            instance: 实例名称。

        Returns:
            dict: 包含截图 Base64 数据或状态信息的字典。
        """
        self.configs.path(instance)
        from module.runtime.preview import hub
        return hub.get(instance)

    @configured_database
    def statistics(self, instance: str, days: int, resource: str) -> dict:
        """获取指定时间范围内的资源趋势历史数据。

        Args:
            instance: 实例名称。
            days: 查询最近的天数。
            resource: 资源键名。

        Returns:
            dict: 包含资源名称、历史数据点及截断标识的统计字典。
        """
        self.configs.path(instance)
        from module.statistics.resource_stats import get_resource_timeline, RESOURCE_COLUMNS
        key = RESOURCE_COLUMNS[resource]
        cutoff = (datetime.now() - timedelta(days=days)).isoformat(sep=' ')
        # 只有大世界货币需要解密密文列，其余资源跳过。
        rows = get_resource_timeline(instance=instance, limit=5000,
                                     include_opsi=resource in ('ActionPoint', 'YellowCoin', 'PurpleCoin'))
        points = [{'time': row['ts'], 'value': row.get(key)} for row in rows
                  if str(row['ts']).replace('T', ' ') >= cutoff and row.get(key) is not None]
        return {'instance': instance, 'resource': resource, 'points': points,
                'limit': 5000, 'truncated': len(rows) == 5000}
