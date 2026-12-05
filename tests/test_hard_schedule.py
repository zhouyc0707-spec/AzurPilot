"""困难图每日调度的时间边界、旧配置兼容性与任务奖励补领。"""

import copy
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from module.config.config import AzurLaneConfig, TaskEnd, name_to_function
from module.config.utils import read_file, write_file
from module.hard.hard import CampaignHard
from module.hard.schedule import hard_run_time


WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


class HardRunTimeTests(unittest.TestCase):
    def test_every_weekday_only_moves_the_selected_day_to_evening(self):
        monday = date(2026, 10, 19)
        for selected, weekday in enumerate(WEEKDAYS):
            for offset in range(7):
                with self.subTest(weekday=weekday, day=offset):
                    day = monday + timedelta(days=offset)
                    target = hard_run_time(day, True, monday + timedelta(days=selected))
                    self.assertEqual(target, datetime(2026, 10, 19 + offset,
                                                      18 if selected == offset else 0))
                    self.assertIsNone(target.tzinfo)

    def test_disabled_option_always_uses_midnight(self):
        for weekday in WEEKDAYS:
            for day in (date(2026, 10, 22), date(2026, 12, 31), date(2027, 1, 1)):
                with self.subTest(weekday=weekday, day=day):
                    self.assertEqual(hard_run_time(day, False, date(2026, 10, 22)),
                                     datetime.combine(day, datetime.min.time()))

    def test_datetime_input_discards_clock_and_microseconds(self):
        self.assertEqual(hard_run_time(datetime(2026, 10, 22, 23, 59, 59, 123456), True, date(2026, 10, 22)),
                         datetime(2026, 10, 22, 18))
        self.assertEqual(hard_run_time(datetime(2026, 10, 23, 23, 59, 59, 123456), True, date(2026, 10, 22)),
                         datetime(2026, 10, 23))


class HardScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 22, 12)
        self.offset = timedelta()
        for target, value in (
            ('module.hard.hard.current_time', lambda: self.now),
            ('module.config.config.current_time', lambda: self.now),
            ('module.config.utils.current_time', lambda: self.now),
            ('module.hard.hard.server_time_offset', lambda: self.offset),
            ('module.config.utils.server_time_offset', lambda: self.offset),
        ):
            self.enterContext(patch(target, side_effect=value))
        self.enterContext(patch('module.hard.hard.logger'))
        self.ocr = self.enterContext(patch('module.hard.hard.OCR_HARD_REMAIN'))
        self.ocr.ocr.return_value = 3
        self.refresh = self.enterContext(patch('module.hard.hard.get_maintenance_snapshot', return_value={}))
        self.plan = self.enterContext(patch('module.hard.hard.get_maintenance_start'))
        self.plan.return_value = datetime(2026, 10, 22, 10, tzinfo=timezone(timedelta(hours=8)))

        self.reward = self.enterContext(patch('module.hard.hard.Reward'))

    def runner(self, *, maintenance_day=date(2026, 10, 22), maintenance_advance=True,
               exercise_enabled=True, **hard):
        # 每次 runner() 都换一份 Reward 实例记录，避免同一个 Mock 跨多次调用累积。
        self.reward.reset_mock()
        self.reward.return_value = Mock()
        config = AzurLaneConfig('template')
        config.data = config.config_update({
            'Hard': {'Hard': hard},
            'Exercise': {
                'Exercise': {'MaintenanceAdvance': maintenance_advance},
                'Scheduler': {'Enable': exercise_enabled},
            },
        })
        self.plan.return_value = ((datetime.combine(maintenance_day, datetime.min.time()).replace(hour=10) + self.offset).astimezone() if maintenance_day else None)
        config.bind('Hard')
        config.task = name_to_function('Hard')
        config.task_call = Mock()
        # 运行入口和收尾会重载配置；普通时间用例仅从隔离的内存快照重载。
        config.read_file = Mock(side_effect=lambda *args, **kwargs: copy.deepcopy(config.data))
        runner = object.__new__(CampaignHard)
        runner.config = config
        runner.device = Mock()
        runner.campaign = Mock()
        runner.load_campaign = Mock()
        runner.ui_goto_main = Mock()
        runner.reward_mock = self.reward.return_value
        # 模拟每次出击用时，仍走真实 task_delay 的时区计算与配置写入。
        runner.campaign.run.side_effect = lambda: setattr(self, 'now', self.now + timedelta(seconds=1))
        return runner

    def assert_skipped_until(self, runner, target):
        with self.assertRaises(TaskEnd):
            runner.run()
        self.assertEqual(runner.config.modified['Hard.Scheduler.NextRun'], target)
        runner.load_campaign.assert_not_called()
        self.assertEqual(runner.device.mock_calls, [])
        self.assertEqual(runner.campaign.mock_calls, [])
        self.ocr.ocr.assert_not_called()
        runner.config.task_call.assert_not_called()

    def assert_runs_until(self, runner, target, *, attempts=3):
        self.ocr.ocr.return_value = attempts
        runner.run()
        self.assertEqual(runner.campaign.run.call_count, attempts)
        runner.campaign.ensure_auto_search_exit.assert_called_once_with()
        self.assertEqual(runner.config.modified['Hard.Scheduler.NextRun'], target)
        runner.config.task_call.assert_called_once_with('Reward', force_call=False)

    def test_daily_plan_is_checked_before_schedule_transaction_or_game_access(self):
        runner = self.runner()
        runner._schedule = Mock(side_effect=RuntimeError('已到达排程入口'))
        calls = Mock()
        calls.attach_mock(self.refresh, 'refresh')
        calls.attach_mock(runner._schedule, 'schedule')
        with self.assertRaisesRegex(RuntimeError, '已到达排程入口'):
            runner.run()
        self.assertEqual([item[0] for item in calls.mock_calls], ['refresh', 'schedule'])
        self.assertTrue(self.refresh.call_args.kwargs['refresh'])
        runner.device.screenshot.assert_not_called()

    def test_config_default_and_saved_choice(self):
        runner = self.runner()
        self.assertFalse(runner.config.Hard_RunAt18)
        definition = read_file('module/config/argument/args.json')['Hard']['Hard']['RunAt18']
        self.assertEqual(definition, {'type': 'checkbox', 'value': False})
        self.assertFalse(read_file('config/template.json')['Hard']['Hard']['RunAt18'])
        runner = self.runner(RunAt18=True, maintenance_day=date(2026, 10, 23))
        runner.config.data = runner.config.config_update(runner.config.data)
        runner.config.bind('Hard')
        self.assertTrue(runner.config.Hard_RunAt18)
        for lang in ('zh-CN', 'zh-MIAO', 'en-US', 'ja-JP', 'zh-TW'):
            translation = read_file(f'module/config/i18n/{lang}.json')['Hard']['RunAt18']
            self.assertTrue(all(value and not value.startswith('Hard.RunAt18.') for value in translation.values()))

    def test_maintenance_day_before_18_defers_without_game_access(self):
        for server_now in (datetime(2026, 10, 22), datetime(2026, 10, 22, 17, 59, 59)):
            for hours in (0, -1, 16):
                with self.subTest(server_now=server_now, offset=hours):
                    self.offset = timedelta(hours=hours)
                    self.now = server_now + self.offset
                    runner = self.runner(RunAt18=True)
                    self.assert_skipped_until(runner, datetime(2026, 10, 22, 18) + self.offset)
                    runner.config.task_call.assert_not_called()
                    runner.ui_goto_main.assert_not_called()
                    self.reward.assert_not_called()

    def test_each_announced_maintenance_date_blocks_its_morning(self):
        for selected, weekday in enumerate(WEEKDAYS):
            with self.subTest(weekday=weekday):
                self.now = datetime(2026, 10, 19 + selected, 8)
                runner = self.runner(RunAt18=True, maintenance_day=date(2026, 10, 19 + WEEKDAYS.index(weekday)))
                self.assert_skipped_until(runner, self.now.replace(hour=18))

    def test_non_maintenance_mornings_run_without_waiting_until_18(self):
        for day in (19, 20, 21, 23, 24, 25):
            for hours in (0, -1, 16):
                with self.subTest(day=day, offset=hours):
                    self.offset = timedelta(hours=hours)
                    self.now = datetime(2026, 10, day, 8) + self.offset
                    # 周三运行完毕后，周四是维护日，应直接排到周四18点。
                    target = datetime(2026, 10, day + 1, 18 if day == 21 else 0) + self.offset
                    self.assert_runs_until(self.runner(RunAt18=True), target)

    def test_at_or_after_18_runs_and_schedules_next_midnight(self):
        for server_now in (datetime(2026, 10, 22, 18), datetime(2026, 10, 22, 23, 59, 50)):
            for hours in (0, -1, 16):
                with self.subTest(server_now=server_now, offset=hours):
                    self.offset = timedelta(hours=hours)
                    self.now = server_now + self.offset
                    self.assert_runs_until(self.runner(RunAt18=True), datetime(2026, 10, 23) + self.offset)

    def test_default_still_runs_on_maintenance_morning_and_schedules_midnight(self):
        for weekday in WEEKDAYS:
            with self.subTest(weekday=weekday):
                self.now = datetime(2026, 10, 22, 8)
                self.assert_runs_until(self.runner(maintenance_day=date(2026, 10, 19 + WEEKDAYS.index(weekday))), datetime(2026, 10, 23))

    def test_disabled_option_does_not_delay_next_maintenance_day(self):
        self.now = datetime(2026, 10, 21, 8)
        self.assert_runs_until(self.runner(RunAt18=False), datetime(2026, 10, 22))

    def test_announced_date_does_not_depend_on_exercise_enable_or_advance_switch(self):
        for advance, enabled in ((False, True), (True, False), (False, False)):
            with self.subTest(maintenance_advance=advance, exercise_enabled=enabled):
                self.now = datetime(2026, 10, 23, 8)
                runner = self.runner(RunAt18=True, maintenance_day=date(2026, 10, 23),
                                     maintenance_advance=advance, exercise_enabled=enabled)
                self.assert_skipped_until(runner, datetime(2026, 10, 23, 18))

    def test_announced_friday_does_not_delay_thursday(self):
        self.now = datetime(2026, 10, 22, 8)
        self.assert_runs_until(self.runner(RunAt18=True, maintenance_day=date(2026, 10, 23)), datetime(2026, 10, 23, 18))

    def test_no_announcement_uses_midnight_even_when_evening_option_is_on(self):
        self.now = datetime(2026, 10, 22, 8)
        self.assert_runs_until(self.runner(RunAt18=True, maintenance_day=None), datetime(2026, 10, 23))

    def test_japan_package_uses_japan_day_and_evening_while_global_server_is_china(self):
        with patch('module.config.server.server', 'cn'):
            for now in (datetime(2026, 10, 21, 23, 30), datetime(2026, 10, 22, 16)):
                with self.subTest(now=now):
                    self.now = now
                    runner = self.runner(RunAt18=True)
                    runner.config.data['Alas']['Emulator']['PackageName'] = 'com.YoStarJP.AzurLane'
                    self.plan.return_value = datetime(2026, 10, 22, 10, tzinfo=timezone(timedelta(hours=9)))
                    self.assert_skipped_until(runner, datetime(2026, 10, 22, 17))
                    self.assertEqual(self.refresh.call_args.args[0], 'jp')
                    self.assertEqual(self.plan.call_args.args[0], 'jp')
            self.now = datetime(2026, 10, 22, 17, 1)
            runner = self.runner(RunAt18=True)
            runner.config.data['Alas']['Emulator']['PackageName'] = 'com.YoStarJP.AzurLane'
            self.plan.return_value = datetime(2026, 10, 22, 10, tzinfo=timezone(timedelta(hours=9)))
            self.assert_runs_until(runner, datetime(2026, 10, 22, 23))

    def test_day_before_maintenance_keeps_legal_42_hour_schedule_after_save_reload(self):
        self.now = datetime(2026, 10, 21)
        runner = self.runner(RunAt18=True)
        runner.campaign.run.side_effect = None
        target = datetime(2026, 10, 22, 18)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'hard_schedule.json')
            runner.config.config_name = 'hard_schedule'
            runner.config._loaded_data = copy.deepcopy(runner.config.data)
            write_file(path, runner.config.data)
            # 此用例恢复真实读写，确认保存、配置迁移及重载不会夹掉合法长排程。
            runner.config.read_file = AzurLaneConfig.read_file.__get__(runner.config)
            with patch('module.config.config.filepath_config', return_value=path), patch(
                    'module.config.config_updater.filepath_config', return_value=path), patch(
                    'module.hard.hard.filepath_config', return_value=path):
                self.assert_runs_until(runner, target)
                self.assertEqual(target - self.now, timedelta(hours=42))
                runner.config.save()
                runner.config.load()
                runner.config.bind('Hard')
            self.assertEqual(runner.config.Scheduler_NextRun, target)
            self.assertTrue(runner.config.Hard_RunAt18)
            self.assertEqual(runner.config.modified, {})

    def test_cross_month_and_year_schedule_uses_next_server_date(self):
        cases = (
            (datetime(2026, 10, 31, 23, 59, 50), date(2026, 11, 1), datetime(2026, 11, 1, 18)),
            (datetime(2026, 11, 30, 23, 59, 50), date(2026, 12, 1), datetime(2026, 12, 1, 18)),
            (datetime(2026, 12, 31, 23, 59, 50), date(2027, 1, 1), datetime(2027, 1, 1, 18)),
            (datetime(2026, 12, 31, 18), date(2026, 12, 31), datetime(2027, 1, 1)),
        )
        for now, maintenance_day, target in cases:
            for hours in (0, -1, 16):
                with self.subTest(now=now, maintenance_day=maintenance_day, offset=hours):
                    self.offset = timedelta(hours=hours)
                    self.now = now + self.offset
                    self.assert_runs_until(self.runner(RunAt18=True, maintenance_day=maintenance_day), target + self.offset)

    def test_completion_crossing_midnight_schedules_from_completion_day(self):
        self.now = datetime(2026, 10, 22, 23, 59, 59)
        self.assert_runs_until(self.runner(RunAt18=True), datetime(2026, 10, 24))

    def test_local_weekday_never_overrides_server_maintenance_weekday(self):
        # 本机周三16点，对应服务器周四8点，仍需推迟到服务器周四18点。
        self.offset = timedelta(hours=-16)
        self.now = datetime(2026, 10, 21, 16)
        self.assert_skipped_until(self.runner(RunAt18=True), datetime(2026, 10, 22, 2))
        # 本机周四8点，对应服务器周三16点，不应把本机星期当作维护日。
        self.offset = timedelta(hours=16)
        self.now = datetime(2026, 10, 22, 8)
        self.assert_runs_until(self.runner(RunAt18=True), datetime(2026, 10, 23, 10))

    def test_no_remaining_attempts_still_schedules_next_midnight(self):
        self.now = datetime(2026, 10, 22, 18, 1)
        self.assert_runs_until(self.runner(RunAt18=True), datetime(2026, 10, 23), attempts=0)

    def test_claim_mission_reward_happens_after_battles(self):
        self.now = datetime(2026, 10, 22, 18, 30)
        self.ocr.ocr.return_value = 1
        runner = self.runner(RunAt18=True)
        order = []
        runner.campaign.ensure_auto_search_exit.side_effect = lambda: order.append('exit_auto_search')
        runner.ui_goto_main.side_effect = lambda: order.append('claim_mission')
        runner.run()
        self.assertEqual(order, ['exit_auto_search', 'claim_mission'])
        runner.reward_mock.reward_mission.assert_called_once_with(daily=True, weekly=False)

    def test_claim_mission_reward_follows_reward_options(self):
        self.now = datetime(2026, 10, 22, 18, 30)
        self.ocr.ocr.return_value = 1
        runner = self.runner(RunAt18=True)
        # 任务 Reward 的 Reward 组：data[<Task>][<Group>][<Argument>]
        runner.config.data['Reward']['Reward']['CollectMission'] = False
        runner.config.data['Reward']['Reward']['CollectWeeklyMission'] = True
        runner.run()
        runner.reward_mock.reward_mission.assert_called_once_with(daily=False, weekly=True)

    def test_claim_mission_reward_skipped_when_reward_options_disabled(self):
        self.now = datetime(2026, 10, 22, 18, 30)
        self.ocr.ocr.return_value = 1
        runner = self.runner(RunAt18=True)
        runner.config.data['Reward']['Reward']['CollectMission'] = False
        runner.config.data['Reward']['Reward']['CollectWeeklyMission'] = False
        runner.run()
        runner.ui_goto_main.assert_not_called()
        self.reward.assert_not_called()

    def test_default_still_runs_before_18_and_schedules_midnight(self):
        self.ocr.ocr.return_value = 3
        runner = self.runner()
        runner.run()
        self.assertEqual(runner.campaign.run.call_count, 3)
        self.assertEqual(runner.config.modified['Hard.Scheduler.NextRun'], datetime(2026, 10, 23))
        runner.config.task_call.assert_called_once_with('Reward', force_call=False)
        # 零点调度沿用原有行为：由 Reward 任务领取，困难图自己不再额外领取
        runner.ui_goto_main.assert_not_called()
        self.reward.assert_not_called()



if __name__ == '__main__':
    unittest.main()
