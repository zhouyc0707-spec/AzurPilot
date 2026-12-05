"""岛屿牧场模块。

管理岛屿牧场的自动化运营，包括农场作物（小麦、玉米、牧场）、磨坊加工与畜牧养殖。
通过仓库 OCR 检测库存数量，根据阈值配置自动补充鸡肉和猪肉等畜牧产品。
"""
from module.island_farm.assets import *
from module.island_rancher.assets import *
from module.island.island import *
from datetime import timedelta

from module.config.time_source import now as current_time
from module.handler.login import LoginHandler
from module.island.warehouse import *
from module.logger import logger


class IslandRancher(Island, WarehouseOCR, LoginHandler):
    """岛屿牧场与磨坊自动化管理器。

    继承 Island、WarehouseOCR 和 LoginHandler，管理饲料加工、鸡猪牛羊养殖及任务调度。

    Attributes:
        ranch_chicken_threshold (int): 鸡肉最低库存阈值。
        ranch_pork_threshold (int): 猪肉最低库存阈值。
        INVENTORY_CONFIG (dict): 农场、磨坊和牧场物品的 OCR 识别配置。
        posts_ranch (dict): 牧场岗位按钮映射。
        ranch_feed_map (dict): 牧场岗位对应的饲料类型映射。
        inventory_counts (dict): 各区域仓库库存数量字典。
        ranch_last_finish_time (datetime | None): 最近一次读取到的岗位完成时间。
    """
    def __init__(self, *args, **kwargs):
        Island.__init__(self, *args, **kwargs)
        WarehouseOCR.__init__(self)
        self.ranch_chicken_threshold = self.config.IslandRancher_MinChicken
        self.ranch_pork_threshold = self.config.IslandRancher_MinPork
        self.INVENTORY_CONFIG = {
            'farm': {
                'filter': 'farm',
                'items': [
                    {'name': 'wheat', 'template': TEMPLATE_WHEAT, 'var_name': 'wheat',
                     'category': 'farm'},
                    {'name': 'corn', 'template': TEMPLATE_CORN, 'var_name': 'corn',
                     'category': 'farm'},
                    {'name': 'pasture', 'template': TEMPLATE_PASTURE, 'var_name': 'pasture',
                     'category': 'farm'},
                ]
            },
            'mill': {
                'filter': 'other_from',
                'items': [
                    {'name': 'chicken_feed', 'template': TEMPLATE_CHICKEN_FEED, 'var_name': 'chicken_feed',
                     'category': 'mill', 'number': 11, 'mill': MILL_CHICKEN_FEED, 'required_material': 'wheat'},
                    {'name': 'pig_feed', 'template': TEMPLATE_PIG_FEED, 'var_name': 'pig_feed',
                     'category': 'mill', 'number': 11, 'mill': MILL_PIG_FEED, 'required_material': 'corn'},
                    {'name': 'cattle_feed', 'template': TEMPLATE_CATTLE_FEED, 'var_name': 'cattle_feed',
                     'category': 'mill', 'number': 11, 'mill': MILL_CATTLE_FEED, 'required_material': 'pasture'},
                    {'name': 'sheep_feed', 'template': TEMPLATE_SHEEP_FEED, 'var_name': 'sheep_feed',
                     'category': 'mill', 'number': 11, 'mill': MILL_SHEEP_FEED, 'required_material': 'pasture'},
                    {'name': 'wheat_flour', 'template': TEMPLATE_WHEAT_FLOUR, 'var_name': 'wheat_flour',
                     'category': 'mill', 'number': 55, 'mill': MILL_WHEAT_FLOUR, 'required_material': 'wheat'},
                ]
            },
            'ranch': {
                'filter': 'ranch',
                'items': [
                    {'name': 'chicken', 'template': TEMPLATE_CHICKEN, 'var_name': 'chicken',
                     'category': 'ranch', 'threshold': self.config.IslandRancher_MinChicken},
                    {'name': 'pork', 'template': TEMPLATE_PORK, 'var_name': 'pork',
                     'category': 'ranch', 'threshold': self.config.IslandRancher_MinPork},
                ]
            }
        }

        self.posts_ranch = {
            'ISLAND_RANCH_POST1': ISLAND_RANCH_POST1,
            'ISLAND_RANCH_POST2': ISLAND_RANCH_POST2,
            'ISLAND_RANCH_POST3': ISLAND_RANCH_POST3,
            'ISLAND_RANCH_POST4': ISLAND_RANCH_POST4,
        }

        self.ranch_feed_map = {
            'ISLAND_RANCH_POST1': 'chicken_feed',
            'ISLAND_RANCH_POST2': 'pig_feed',
            'ISLAND_RANCH_POST3': 'cattle_feed',
            'ISLAND_RANCH_POST4': 'sheep_feed',
        }

        self.name_to_config = {}
        for category in self.INVENTORY_CONFIG.values():
            for item in category.get('items', []):
                self.name_to_config[item['name']] = item
        self.inventory_counts = {
            'mill': {},
            'ranch': {},
            'farm': {}
        }
        self.ranch_last_finish_time = None

    def process_mill_item(self, mill_item, quantity=None):
        """在磨坊界面加工指定物品。

        Args:
            mill_item (str): 磨坊加工品名称（如 'chicken_feed'、'wheat_flour'）。
            quantity (int, optional): 加工数量，默认为 None 使用配置数量。

        Returns:
            bool: 是否加工成功。
        """
        mill_config = self.name_to_config[mill_item]
        mill_button = mill_config['mill']
        target = mill_config['number'] if quantity is None else max(1, int(quantity))

        logger.info(f"[岛屿-牧场] 加工 {self._item_cn(mill_item)} x{target}")
        for _ in self.loop(timeout=10, skip_first=False):
            if self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
                break
            # 上一项加工确认后，"获得物品"弹窗会比磨坊界面晚一点弹出，
            # 上一项已按磨坊界面判定完成退出，弹窗留到这里盖住加工按钮，需先关掉
            if self.appear(ISLAND_SHOP_GET, offset=(1, 1)):
                self.handle_island_shop_reward_popup()
                continue
            if self.appear_then_click(mill_button, interval=0.3):
                continue
        else:
            logger.warning(f"[岛屿-牧场] 打开磨坊加工弹窗超时: {self._item_cn(mill_item)}")
            return False

        if self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
            self.set_buy_number(target)
        ledger = getattr(self, 'island_round', None)
        if ledger is not None:
            from module.island_material_shop.assets import ALAS_SHOP_BUY_AMOUNT
            previous = None
            for _ in self.loop(timeout=8, skip_first=False):
                if not self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
                    previous = None
                    continue
                text = Ocr(ALAS_SHOP_BUY_AMOUNT, lang='cnocr', letter=(57, 58, 60),
                           threshold=160, alphabet='0123456789').ocr(self.device.image)
                number = int(text) if re.fullmatch(r'[0-9]+', str(text).strip()) else None
                if number is not None and 0 < number <= target and number == previous:
                    self._round_mill_batches = number
                    break
                previous = number
            else:
                raise GameStuckError('磨坊加工次数未确认，未付款并结束本轮')
        return self.confirm_island_shop_purchase(ISLAND_MILL_CHECK, self._item_cn(mill_item))

    def check_feed_needs(self, target_quantity=50):
        """检查牧场饲料库存缺口。

        Args:
            target_quantity (int): 目标安全饲料库存，默认为 50。

        Returns:
            list[tuple[str, str]]: 需补充饲料的岗位与饲料名称元组列表。
        """
        feed_needs = []
        for post_id, feed_item in self.ranch_feed_map.items():
            current_quantity = self.inventory_counts['mill'].get(feed_item, 0)
            if current_quantity < target_quantity:
                logger.info(f"[岛屿-牧场] {self._item_cn(feed_item)}库存不足: {current_quantity}/{target_quantity}")
                feed_needs.append((post_id, feed_item))
        return feed_needs

    @staticmethod
    def mill_material_needed(mill_item, quantity):
        """计算磨坊加工指定数量所需的前置农作物原料数量。

        Args:
            mill_item (str): 加工品内部名称。
            quantity (int): 加工批次或数量。

        Returns:
            int: 消耗的原材料数量。
        """
        if mill_item == 'wheat_flour':
            return quantity * 6
        return quantity * 30

    @staticmethod
    def mill_output_quantity(mill_item, quantity):
        """计算磨坊加工实际产出数量。

        Args:
            mill_item (str): 加工品内部名称。
            quantity (int): 加工批次数。

        Returns:
            int: 实际产出成品数量。
        """
        if mill_item == 'wheat_flour':
            return quantity
        return quantity * 10

    def check_mill_supplement_needs(self, feed_target_quantity=50):
        """检查磨坊需要补充加工的所有项目（面粉及各类饲料）。

        Args:
            feed_target_quantity (int): 饲料安全库存阈值，默认为 50。

        Returns:
            list[tuple[str, int]]: 待加工的项目名称与目标加工数量元组列表。
        """
        mill_needs = []

        ledger = getattr(self, 'island_round', None)
        wheat_flour_count = (ledger.get('wheat_flour') if ledger is not None else
                             self.inventory_counts['mill'].get('wheat_flour', 0))
        flour_threshold = 150
        flour_target = 200
        wheat_feed_unknown = False

        for post_id, feed_item in self.ranch_feed_map.items():
            # 岗位已在配置中关闭时不再为其补充饲料，避免浪费牧场原料
            if (not self.is_ranch_post_enabled(post_id)
                    or (post_id == 'ISLAND_RANCH_POST1' and self.ranch_chicken_threshold <= 0)
                    or (post_id == 'ISLAND_RANCH_POST2' and self.ranch_pork_threshold <= 0)):
                logger.info(f"[岛屿-牧场] {self._item_cn(feed_item)}对应岗位已关闭，跳过饲料补充")
                continue
            current_quantity = (ledger.get(feed_item) if ledger is not None else
                                self.inventory_counts['mill'].get(feed_item, 0))
            if current_quantity is None:
                if self.name_to_config[feed_item]['required_material'] == 'wheat':
                    wheat_feed_unknown = True
                continue
            item_target = feed_target_quantity
            if current_quantity < item_target:
                minimum = self.name_to_config[feed_item]['number']
                target = max(minimum, (item_target - current_quantity + 9) // 10)
                mill_needs.append((feed_item, target))
                logger.info(f"[岛屿-牧场] {self._item_cn(feed_item)}库存不足: {current_quantity}/{feed_target_quantity}，固定加工 {target} 组")

        if wheat_flour_count is not None and wheat_flour_count < flour_threshold:
            wheat = (ledger.get('wheat') if ledger is not None else
                     self.inventory_counts['farm'].get('wheat'))
            if wheat is None or wheat_feed_unknown:
                logger.warning('[岛屿-牧场] 小麦或启用牧场的饲料库存未知，暂不分配小麦加工面粉')
                return mill_needs

            # 仅预留现货能够加工的完整饲料批次；面粉仍按原顺序执行。
            available = max(wheat, 0)
            reserved = 0
            for feed_item, quantity in mill_needs:
                if self.name_to_config[feed_item]['required_material'] != 'wheat':
                    continue
                unit_cost = self.mill_material_needed(feed_item, 1)
                batches = min(quantity, (available - reserved) // unit_cost)
                reserved += self.mill_material_needed(feed_item, batches)
            target = min(flour_target - wheat_flour_count,
                         (available - reserved) // self.mill_material_needed('wheat_flour', 1))
            logger.info(f'[岛屿-牧场] 小麦现货 {available}，为饲料预留 {reserved}，剩余可加工面粉 {target} 个')
            if target > 0:
                mill_needs.insert(0, ('wheat_flour', target))

        return mill_needs

    def process_mill_supplements(self, feed_target_quantity=50):
        """执行磨坊饲料和面粉加工补充流程。

        Args:
            feed_target_quantity (int): 饲料安全库存阈值，默认为 50。

        Returns:
            list[str]: 实际成功加工的项目名称列表。
        """
        mill_needs = self.check_mill_supplement_needs(feed_target_quantity=feed_target_quantity)
        if not mill_needs:
            logger.info("[岛屿-牧场] 本轮没有已确认需要加工的饲料或面粉")
            return []

        if self.direct_production:
            self._scan_ranch_stock('farm', 'farm')
        logger.info(f"[岛屿-牧场] 需要补充的磨坊项目: {[(self._item_cn(name), target) for name, target in mill_needs]}")
        self.goto_postmanage()
        self.post_manage_mode(POST_MANAGE_PRODUCTION)
        self.post_close()

        if not self.goto_mill_from_any_ranch_post():
            self.raise_if_island_error()
            if not self.back_to_postmanage_after_mill_purchase():
                raise GameStuckError("磨坊快捷入口失败后未能返回岗位管理")
            logger.info('[岛屿-牧场] 岗位快捷入口均不可用，改从本岛商店进入磨坊')
            if not self.goto_mill():
                logger.warning('[岛屿-牧场] 商店磨坊入口未确认，返回岗位管理并跳过本轮补充')
                self.goto_postmanage()
                return []

        processed_items = []
        for mill_item, quantity in mill_needs:
            fallback = self.feed_groups_to_target(mill_item, quantity, feed_target_quantity)
            if self.process_mill_item_with_inventory(mill_item, quantity, fallback_quantity=fallback):
                processed_items.append(mill_item)
                continue
            logger.warning(f"[岛屿-牧场] {self._item_cn(mill_item)}补充失败，跳过")

        if not self.back_to_postmanage_after_mill_purchase():
            logger.warning("[岛屿-牧场] 磨坊补充后返回岗位管理页失败")

        return processed_items

    def feed_groups_to_target(self, mill_item, quantity, feed_target_quantity):
        """原料不够加工整批饲料时，补到派遣门槛所需的最少组数。

        牧场岗位要求饲料库存达到门槛（默认 50）才派遣。原料不够固定组数但
        足以补齐门槛时，只补齐门槛，给其他饲料保留共用原料。
        面粉不使用这个门槛；其可用小麦仍先扣除本地饲料预留量。
        不足最低饲料门槛时，执行端继续沿用本地已知现货的整批缩量。

        Args:
            mill_item (str): 加工品内部名称。
            quantity (int): 原计划加工组数。
            feed_target_quantity (int): 饲料派遣门槛。

        Returns:
            int | None: 补到门槛所需组数；不适用或无需减少时返回 None。
        """
        if mill_item not in self.ranch_feed_map.values():
            return None
        ledger = getattr(self, 'island_round', None)
        current = ledger.get(mill_item) if ledger is not None else self.inventory_counts['mill'].get(mill_item)
        if current is None:
            return None
        per_group = self.mill_output_quantity(mill_item, 1)
        groups = -(-(feed_target_quantity - current) // per_group)
        if 0 < groups < quantity:
            return groups
        return None

    def process_mill_item_with_inventory(self, mill_item, quantity, fallback_quantity=None):
        """结合当前原料库存检查并执行磨坊加工。

        Args:
            mill_item (str): 加工品内部名称。
            quantity (int): 加工数量。
            fallback_quantity (int, optional): 原料不足整批但足够补至饲料门槛时的组数；
                仍不够时保留本地按已知现货整批缩量的规则。

        Returns:
            bool: 是否成功完成加工并更新库存。
        """
        mill_config = self.name_to_config[mill_item]
        required_material = mill_config['required_material']
        ledger = getattr(self, 'island_round', None)
        if ledger is not None:
            for name, category in ((required_material, 'farm'), (mill_item, 'mill')):
                value = ledger.get(name)
                if value is None:
                    logger.warning(f'[岛屿-统一生产] {self._item_cn(name)} 库存未知，暂不加工')
                    return False
                self.inventory_counts[category][name] = value
        current_material = self.inventory_counts['farm'].get(required_material)
        if current_material is None:
            logger.warning(f'[岛屿-牧场] {required_material} 现货未观测，暂不加工 {mill_item}')
            return False
        unit_cost = self.mill_material_needed(mill_item, 1)
        available_batches = max(current_material, 0) // unit_cost
        if available_batches < quantity and fallback_quantity and available_batches >= fallback_quantity:
            # 原料有限时先让更多牧场跨过门槛，不让第一种饲料耗尽共用原料。
            logger.info(f'[岛屿-牧场] {self._item_cn(mill_item)} 改为 {fallback_quantity} 组补至派遣门槛')
            quantity = fallback_quantity
        else:
            quantity = min(quantity, available_batches)
        if quantity <= 0:
            return False
        material_needed = self.mill_material_needed(mill_item, quantity)

        self._round_mill_batches = None
        if not self.process_mill_item(mill_item, quantity=quantity):
            if ledger is not None:
                raise GameStuckError('磨坊补料结果未确认，结束共享库存轮次')
            return False
        if ledger is not None:
            actual = self._round_mill_batches
            if not isinstance(actual, int) or actual <= 0:
                raise GameStuckError('磨坊加工结果缺少实际批次，结束本轮')
            quantity = actual
            material_needed = self.mill_material_needed(mill_item, actual)
            ledger.consume({required_material: material_needed})
            ledger.add({mill_item: self.mill_output_quantity(mill_item, actual)})
        if required_material in self.inventory_counts['farm']:
            self.inventory_counts['farm'][required_material] = max(
                0,
                self.inventory_counts['farm'][required_material] - material_needed,
            )
            logger.info(f"[岛屿-牧场] 扣除原材料{self._item_cn(required_material)} {material_needed}单位")

        self.inventory_counts['mill'][mill_item] = (
            self.inventory_counts['mill'].get(mill_item, 0) + self.mill_output_quantity(mill_item, quantity)
        )
        logger.info(f"[岛屿-牧场] 加工完成：{self._item_cn(mill_item)} +{self.mill_output_quantity(mill_item, quantity)}")
        return True

    def back_to_postmanage_after_mill_purchase(self):
        """从派遣详情页进入磨坊加工后，逐层返回岗位管理页。

        Returns:
            bool: 是否成功返回岗位管理主界面。
        """
        self.interval_clear([ISLAND_MILL_BACK, SELECT_UI_BACK, POST_CLOSE])
        for _ in self.loop(timeout=20, skip_first=False):
            if self.appear(ISLAND_SHOP_GET, offset=(1, 1)):
                self.handle_island_shop_reward_popup()
                continue
            if self.appear(ISLAND_GET, offset=30):
                self.handle_island_reward_popup()
                continue
            if (
                    self.ui_page_appear(page_island_postmanage)
                    and not self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1)
                    and not self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1)
                    and not self.is_post_detail_visible()
            ):
                return True
            if self.appear(ISLAND_MILL_CHECK, offset=1):
                self.device.click(ISLAND_MILL_BACK)
                continue
            if self.appear(ISLAND_CHECK, offset=(20, 20)) or self.appear(ISLAND_MANAGEMENT_CHECK, offset=1):
                self.goto_postmanage()
                continue
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                self.device.click(SELECT_UI_BACK)
                continue
            if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                self.device.click(SELECT_UI_BACK)
                continue
            if self.appear(ISLAND_POST_CHECK, offset=1) or self.appear(ISLAND_POST_VACANT_CHECK, offset=1):
                self.device.click(POST_CLOSE)
                continue

        logger.warning("[岛屿-牧场] 磨坊加工后返回岗位管理页超时")
        return False

    def back_to_postmanage_after_feed_purchase(self):
        """购买饲料后返回岗位管理页面。

        Returns:
            bool: 是否成功返回岗位管理主界面。
        """
        return self.back_to_postmanage_after_mill_purchase()

    def goto_mill_from_any_ranch_post(self):
        """优先当前可见空岗，共享轮不重复尝试已确认工作中或锁定的岗位。

        Returns:
            bool: 是否成功进入磨坊。
        """
        states = (getattr(self, '_round_ranch_states', {})
                  if getattr(self, 'island_round', None) is not None else {})
        candidates = [post_id for post_id in self.posts_ranch
                      if states.get(post_id) not in ('working', 'locked')]
        visible = set()
        if (states and candidates and self.ui_page_appear(page_island_postmanage)
                and not self.is_post_detail_visible()):
            from module.island.post_list import match_post_title
            for post_id in candidates:
                if states.get(post_id) != 'idle':
                    continue
                button = self.posts_ranch[post_id]
                if not match_post_title(self.device.image, button, strict=False):
                    continue
                x1, y1, x2, y2 = button.button
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                if (190 <= cx - 45 and cx + 45 <= 1225
                        and 115 <= cy - 45 and cy + 45 <= POST_LIST_VISIBLE_BOTTOM):
                    visible.add(post_id)
        # 未知状态仍交原有界详情流程确认，不能因没有记录就跳过。
        candidates.sort(key=lambda post_id: (post_id not in visible, states.get(post_id) != 'idle'))
        for post_id in candidates:
            logger.info(f"[岛屿-牧场] 尝试通过牧场岗位{post_id}进入磨坊")
            if self.goto_mill_from_ranch_post(post_id):
                logger.info(f"[岛屿-牧场] 已通过牧场岗位{post_id}进入磨坊")
                return True
            self.back_to_postmanage_after_mill_purchase()
        return False

    def goto_mill_from_ranch_post(self, post_id):
        """通过指定牧场岗位的材料快捷入口进入磨坊界面。

        Args:
            post_id (str): 牧场岗位标识。

        Returns:
            bool: 是否成功进入磨坊。
        """
        post_button = self.posts_ranch.get(post_id)
        if post_button is None:
            logger.warning(f"[岛屿-牧场] 未知的牧场岗位: {post_id}")
            return False

        self.post_close()
        if not self.post_open(post_button):
            logger.info(f"[岛屿-牧场] 牧场岗位{post_id}未开放，无法通过派遣详情进入磨坊")
            return False
        add_opened = False
        collection_pending = False
        collection_requested = False
        collection_ready = Timer(0.5, count=2)
        for _ in self.loop(timeout=30, skip_first=False):
            if self.appear(ERROR1, offset=30):
                self.device.click(POST_CLOSE)
                self.island_error = True
                return False
            if self.appear(ISLAND_GET, offset=1):
                self.handle_island_reward_popup(offset=1)
                collection_pending = True
                collection_ready.clear()
                continue
            if self.appear(POST_GET, offset=(50, 0)):
                if getattr(self, 'island_round', None) is not None:
                    self.post_close()
                    return False
                if self.appear_then_click(POST_GET, offset=(50, 0), interval=2):
                    if not collection_requested:
                        self.interval_clear(ISLAND_POST_SAFE_AREA)
                    collection_requested = True
                    collection_pending = True
                collection_ready.clear()
                continue
            if collection_pending:
                if not self._post_collection_ready():
                    collection_ready.clear()
                    continue
                collection_ready.start()
                if not collection_ready.reached():
                    continue
                collection_pending = False
            if self.appear(ISLAND_WORKING):
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}正在工作，无法通过派遣详情进入磨坊")
                self.device.click(POST_CLOSE)
                return False
            if self.appear_then_click(POST_ADD, interval=2):
                add_opened = True
                continue
            in_vacant_post = self.appear(ISLAND_POST_VACANT_CHECK, offset=1)
            if self.appear_then_click(ISLAND_POST_SELECT, offset=1):
                add_opened = True
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}进入派遣选择")
                self.device.sleep(0.5)
                continue
            if (
                    self.appear(ISLAND_POST_CHECK, offset=1)
                    and not self.appear(POST_GET, offset=(50, 0))
                    and not self.appear(POST_ADD)
                    and not add_opened
            ):
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}没有可追加位置，无法通过派遣详情进入磨坊")
                self.device.click(POST_CLOSE)
                return False
            if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                if not self.select_character('WorkerJuu'):
                    logger.warning(f"[岛屿-牧场] 牧场岗位{post_id}无法选择补饲料用角色")
                    self.device.click(SELECT_UI_BACK)
                    return False
                if not self.confirm_selected_character(f"牧场岗位{post_id}补饲料派遣"):
                    self.back_to_postmanage_from_dispatch()
                    return False
                continue
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                return self.goto_shop_from_select_product(shop_check=ISLAND_MILL_CHECK)
        logger.warning(f"[岛屿-牧场] 通过牧场岗位{post_id}进入磨坊超时")
        return False

    def ranch_post_get_and_add(self, post_id, character='WorkerJuu'):
        """在牧场岗位中收取产物并追加派遣角色。

        Args:
            post_id (str): 岗位标识。
            character (str): 派遣角色名称或筛选，默认为 'WorkerJuu'。

        Returns:
            bool: 操作是否成功。
        """
        add_opened = False
        collection_pending = False
        collection_requested = False
        collection_ready = Timer(0.5, count=2)
        material_read_failures = 0
        self.ranch_dispatch_confirmed = False
        self.ranch_last_finish_time = None
        for _ in self.loop(timeout=40, skip_first=False):
            if self.appear(ERROR1, offset=30):
                self.device.click(POST_CLOSE)
                self.island_error = True
                return False
            if self.appear(ISLAND_GET, offset=1):
                self.handle_island_reward_popup(offset=1)
                collection_pending = True
                collection_ready.clear()
                continue
            if self.appear(POST_GET, offset=(50, 0)):
                if getattr(self, 'island_round', None) is not None:
                    self.post_close()
                    return False
                if self.appear_then_click(POST_GET, offset=(50, 0), interval=2):
                    if not collection_requested:
                        self.interval_clear(ISLAND_POST_SAFE_AREA)
                    collection_requested = True
                    collection_pending = True
                collection_ready.clear()
                continue
            if collection_pending:
                if not self._post_collection_ready():
                    collection_ready.clear()
                    continue
                collection_ready.start()
                if not collection_ready.reached():
                    continue
                collection_pending = False
            can_add = not self.direct_production or self.appear(ISLAND_WORK_COMPLETE, offset=1)
            if can_add and self.appear_then_click(POST_ADD, interval=2):
                add_opened = True
                continue
            in_vacant_post = self.appear(ISLAND_POST_VACANT_CHECK, offset=1)
            can_select_post = add_opened or in_vacant_post or not self.appear(ISLAND_WORKING)
            if self.direct_production:
                can_select_post = add_opened or self.direct_post_is_idle()
            if can_select_post and self.appear_then_click(ISLAND_POST_SELECT, offset=1):
                if in_vacant_post and not add_opened:
                    logger.info(f"[岛屿-牧场] 牧场岗位{post_id}为空闲岗位，直接进入派遣")
                elif not add_opened:
                    logger.info(f"[岛屿-牧场] 牧场岗位{post_id}通过再次委派进入派遣")
                add_opened = True
                self.device.sleep(0.5)
                continue
            if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                if self.select_character(character):
                    if not self.confirm_selected_character(f"牧场岗位{post_id}派遣"):
                        self.back_to_postmanage_from_dispatch()
                        return False
                else:
                    logger.warning(f"[岛屿-牧场] 牧场岗位{post_id}派遣无可用角色: {character}")
                    self.back_to_postmanage_from_dispatch()
                    return False
                continue
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                feed_item = self.ranch_feed_map.get(post_id)
                ledger = getattr(self, 'island_round', None)
                if ledger is not None and feed_item:
                    from module.island.item_ids import LOCAL_TO_ITEM_ID
                    stock, counter = self.ocr_select_product_material_detail()
                    parsed = self.parse_select_product_material_counter(counter)
                    if parsed is None or stock != parsed[0]:
                        material_read_failures += 1
                        logger.warning(f'[岛屿-牧场] 牧场岗位{post_id}材料计数未确认'
                                       f'（{material_read_failures}/3）: {counter!r}，库存读数={stock}')
                        if material_read_failures < 3:
                            continue
                        ledger.block(feed_item)
                        self.back_to_postmanage_from_dispatch()
                        return False
                    _, required = parsed
                    ledger.observe(feed_item, stock)
                    self.inventory_counts['mill'][feed_item] = stock
                    self._round_material_receipt = {'item_id': LOCAL_TO_ITEM_ID[feed_item],
                                                    'stock': stock, 'required': required}
                if feed_item and self.inventory_counts['mill'].get(feed_item, 0) < 50:
                    logger.info(f"[岛屿-牧场] {self._item_cn(feed_item)}仓库库存仍不足 50，跳过牧场岗位{post_id}")
                    if self.direct_production:
                        self.recover_production_dispatch(post_id)
                        return False
                    self.back_to_postmanage_after_feed_purchase()
                    return False
                if self.direct_production:
                    self.appear_then_click(POST_MAX)
                    self.ranch_dispatch_confirmed = self.confirm_production_dispatch(post_id)
                    if not self.ranch_dispatch_confirmed:
                        self.recover_production_dispatch(post_id)
                    return self.ranch_dispatch_confirmed
                self.device.sleep(0.3)
                if not self.confirm_post_add_order(f"牧场岗位{post_id}派遣"):
                    self.back_to_postmanage_from_dispatch()
                    return False
                if ledger is not None:
                    from module.island.data import DIC_ISLAND_RECIPE
                    recipe_id = {'ISLAND_RANCH_POST1': 101013, 'ISLAND_RANCH_POST2': 101015,
                                 'ISLAND_RANCH_POST3': 101016, 'ISLAND_RANCH_POST4': 101018}[post_id]
                    recipe = DIC_ISLAND_RECIPE[recipe_id]
                    batches = getattr(self, '_round_dispatch_batches', None)
                    if not isinstance(batches, int) or batches <= 0:
                        raise GameStuckError('牧场实际派遣次数未确认，结束本轮')
                    for item, output in recipe['commission_product'].items():
                        ledger.production_started(item, batches * output)
                    self._round_ranch_states[post_id] = 'working'
                    self.inventory_counts['mill'][feed_item] = ledger.get(feed_item)
                continue
            if (
                    self.appear(ISLAND_POST_CHECK, offset=1)
                    and not self.appear(POST_GET, offset=(50, 0))
                    and not self.appear(POST_ADD)
                    and not self.appear(ISLAND_POST_SELECT, offset=1)
            ):
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}没有可追加位置，按已满岗位处理")
                self.ranch_last_finish_time = self.ranch_ocr_finish_time(post_id)
                self.appear_then_click(POST_CLOSE, interval=2)
                continue
            if (
                    self.appear(ISLAND_POST_CHECK, offset=1)
                    and not self.appear(POST_GET, offset=(50, 0))
                    and not self.appear(POST_ADD)
                    and self.appear(ISLAND_POST_SELECT, offset=1)
                    and not add_opened
            ):
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}没有可追加位置，跳过现有岗位槽位")
                self.ranch_last_finish_time = self.ranch_ocr_finish_time(post_id)
                self.appear_then_click(POST_CLOSE, interval=2)
                continue
            if (
                    self.appear(ISLAND_POSTMANAGE_CHECK, offset=1)
                    and not self.is_post_detail_visible()
            ):
                return True
        logger.warning(f"[岛屿-牧场] 牧场岗位{post_id}收取并追加派遣超时")
        return False

    def ranch_ocr_finish_time(self, post_id):
        """读取当前牧场岗位详情页的剩余时间并换算为完成时间。

        Args:
            post_id (str): 岗位标识。

        Returns:
            datetime | None: 换算出的完成时间，未在工作或识别失败返回 None。
        """
        if (
                self.appear(ISLAND_POST_VACANT_CHECK, offset=1)
                or self.appear(ISLAND_WORK_COMPLETE, offset=1)
                or self.appear(POST_GET, offset=(50, 0))
        ):
            logger.info(f"[岛屿-牧场] 牧场岗位{post_id}当前为空闲或可收取状态，不记录完成时间")
            return None

        if not self.appear(ISLAND_WORKING):
            logger.info(f"[岛屿-牧场] 牧场岗位{post_id}当前未确认处于工作状态，不记录完成时间")
            return None

        time_work = Duration(ISLAND_WORKING_TIME)
        for retry in range(2):
            if retry:
                self.device.screenshot()
            if (
                    self.appear(ISLAND_POST_VACANT_CHECK, offset=1)
                    or self.appear(ISLAND_WORK_COMPLETE, offset=1)
                    or self.appear(POST_GET, offset=(50, 0))
            ):
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}复检为空闲或可收取状态，不记录完成时间")
                return None
            if not self.appear(ISLAND_WORKING):
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}复检后未处于工作状态，不记录完成时间")
                return None
            time_value = time_work.ocr(self.device.image)
            if time_value.total_seconds() > 0:
                finish_time = current_time() + time_value
                logger.info(f"[岛屿-牧场] 牧场岗位{post_id}当前队列最早剩余时间: {time_value}")
                return finish_time

        logger.warning(f"[岛屿-牧场] 牧场岗位{post_id}疑似工作中，但未识别到有效剩余时间")
        return None

    def post_mode_check(self, post_id):
        """检查岗位是否使用特定角色配置。

        Args:
            post_id (str): 岗位标识。

        Returns:
            bool: 配置是否使用了非 WorkerJuu 的指定角色。
        """
        if post_id == 'ISLAND_RANCH_POST1':
            config_str = self.config.IslandRancher_ChickenFilter
        elif post_id == 'ISLAND_RANCH_POST2':
            config_str = self.config.IslandRancher_PigFilter
        elif post_id == 'ISLAND_RANCH_POST3':
            config_str = self.config.IslandRancher_RancherFilter
        elif post_id == 'ISLAND_RANCH_POST4':
            config_str = self.config.IslandRancher_WoolWorkerFilter
        else:
            return False
        return not config_str.strip() == 'WorkerJuu'

    def ranch_post(self, post_id, time_var_name):
        """执行牧场岗位任务。

        Args:
            post_id (str): 岗位标识。
            time_var_name (str): 存储完成时间的实例属性名。

        Returns:
            bool: 执行是否成功。
        """
        if post_id not in self.posts_ranch:
            logger.error(f"[岛屿-牧场] 未知的岗位ID: {post_id}")
            return

        post_button = self.posts_ranch[post_id]
        if getattr(self, 'island_round', None) is not None:
            state = self._round_ranch_states.get(post_id)
            if state != 'idle':
                return state == 'working'

        if post_id == 'ISLAND_RANCH_POST1':
            config_str = self.config.IslandRancher_ChickenFilter
        elif post_id == 'ISLAND_RANCH_POST2':
            config_str = self.config.IslandRancher_PigFilter
        elif post_id == 'ISLAND_RANCH_POST3':
            config_str = self.config.IslandRancher_RancherFilter
        elif post_id == 'ISLAND_RANCH_POST4':
            config_str = self.config.IslandRancher_WoolWorkerFilter
        else:
            config_str = 'WorkerJuu'

        self.post_close()
        if not self.post_open(post_button):
            return False
        self.device.sleep(0.5)
        self.device.screenshot()
        if self.appear(ISLAND_WORKING) and (self.direct_production or self.post_mode_check(post_id)):
            finish_time = self.ranch_ocr_finish_time(post_id)
            if finish_time is not None:
                setattr(self, time_var_name, finish_time)
                self.post_close()
                return True

            if self.direct_production:
                self.post_close()
                return False
            logger.warning(f"[岛屿-牧场] 牧场岗位{post_id}工作状态疑似误判，继续尝试收取或追加派遣")

        self.ranch_last_finish_time = None
        if not self.ranch_post_get_and_add(post_id, config_str):
            if self.direct_production:
                self.recover_production_dispatch(post_id)
            else:
                self.post_close()
            return False
        if self.ranch_last_finish_time is not None:
            setattr(self, time_var_name, self.ranch_last_finish_time)
            return True

        if self.direct_production:
            if not self.ranch_dispatch_confirmed:
                return False
            self.open_confirmed_working_post(post_button, post_id)
        else:
            self.post_open(post_button)
            self.device.sleep(0.5)
            self.device.screenshot()
        finish_time = self.ranch_ocr_finish_time(post_id)
        if finish_time is None:
            self.post_close()
            logger.warning(f"[岛屿-牧场] 牧场岗位{post_id}未取得有效完成时间，本次不写入岗位计时器")
            return False
        setattr(self, time_var_name, finish_time)
        self.post_close()
        return True

    def _load_round_inventory(self):
        """同步本轮仓库已确认现货，缺项保持未知。"""
        for category, group in self.INVENTORY_CONFIG.items():
            self.inventory_counts[category] = {
                item['name']: self.island_round.get(item['name']) for item in group['items']
                if self.island_round.get(item['name']) is not None
            }

    def warehouse_mill_ranch(self):
        """通过仓库 OCR 识别农场、磨坊和牧场的所有相关物品库存。"""
        if getattr(self, 'island_round', None) is not None:
            self._load_round_inventory()
            return
        self._scan_ranch_stock('mill', self.INVENTORY_CONFIG['mill']['filter'])
        self._scan_ranch_stock('ranch', 'ranch')
        self._scan_ranch_stock('farm', 'farm')

    def _scan_ranch_stock(self, category, warehouse_filter):
        self.warehouse_filter(warehouse_filter)
        image = self.device.screenshot()
        self.inventory_counts[category] = {}
        for item_config in self.INVENTORY_CONFIG[category]['items']:
            count = self.ocr_item_quantity(image, item_config['template'])
            self.inventory_counts[category][item_config['name']] = count
            logger.info(f"{self._item_cn(item_config['name'])}: {count}")

    def check_ranch_needs(self):
        """根据库存阈值与岗位开关确定需要执行的牧场岗位。

        养鸡（POST1）/养猪（POST2）按库存阈值触发；养牛（POST3）/养羊（POST4）
        分别由 IslandRancher_Milk / IslandRancher_Wool 开关控制，关闭时不排产。

        Returns:
            list[str]: 需要执行的牧场岗位 ID 列表。
        """
        from module.island.seasonal_targets import seasonal_targets
        additional = seasonal_targets(self.config, 'ranch')
        if additional.get('milk', 0) > 0:
            if self.is_ranch_post_enabled('ISLAND_RANCH_POST3'):
                logger.info('[岛屿-牧场] 导入牛奶目标由已启用的养牛岗位继续供应，不改写养牛开关')
            else:
                logger.warning('[岛屿-牧场] 已导入牛奶库存目标，但养牛开关关闭，无法自动生产；请按需启用养牛')
        ranch_needs = []
        ledger = getattr(self, 'island_round', None)
        chicken_count = (ledger.get('chicken') if ledger is not None else
                         self.inventory_counts['ranch'].get('chicken', 0))
        if chicken_count is not None and chicken_count < self.ranch_chicken_threshold:
            ranch_needs.append('ISLAND_RANCH_POST1')
            logger.info("[岛屿-牧场] 需要执行养鸡任务")

        pork_count = (ledger.get('pork') if ledger is not None else
                      self.inventory_counts['ranch'].get('pork', 0))
        if pork_count is not None and pork_count < self.ranch_pork_threshold:
            ranch_needs.append('ISLAND_RANCH_POST2')
            logger.info("[岛屿-牧场] 需要执行养猪任务")

        if self.is_ranch_post_enabled('ISLAND_RANCH_POST3'):
            ranch_needs.append('ISLAND_RANCH_POST3')
            logger.info("[岛屿-牧场] 需要执行养牛任务")
        else:
            logger.info("[岛屿-牧场] 养牛已在配置中关闭，跳过")

        if self.is_ranch_post_enabled('ISLAND_RANCH_POST4'):
            ranch_needs.append('ISLAND_RANCH_POST4')
            logger.info("[岛屿-牧场] 需要执行养羊任务")
        else:
            logger.info("[岛屿-牧场] 养羊已在配置中关闭，跳过")
        return ranch_needs


    def is_ranch_post_enabled(self, post_id):
        """判断牧场岗位是否在配置中启用。

        养鸡/养猪由库存阈值控制，始终参与检查；养牛/养羊分别对应
        IslandRancher_Milk / IslandRancher_Wool 手工开关，关闭后不排产或补饲料。

        Args:
            post_id (str): 牧场岗位标识。

        Returns:
            bool: 岗位是否启用。
        """
        if post_id == 'ISLAND_RANCH_POST3':
            return bool(self.config.IslandRancher_Milk)
        if post_id == 'ISLAND_RANCH_POST4':
            return bool(self.config.IslandRancher_Wool)
        if self.direct_production:
            if post_id == 'ISLAND_RANCH_POST1':
                return self.ranch_chicken_threshold > 0
            if post_id == 'ISLAND_RANCH_POST2':
                return self.ranch_pork_threshold > 0
        return True

    def prepare_round(self):
        """本轮先收取全部牧场及渔场岗位，独立入口保留原顺序。"""
        posts = self.prepare_round_start()
        self.goto_postmanage()
        self.post_manage_mode(POST_MANAGE_PRODUCTION)
        self.post_close()
        for post_id in posts:
            self.prepare_round_post(post_id)
        self.prepare_round_finish()

    def prepare_round_start(self):
        """初始化牧场及内置渔场，国服统一按列表行序巡检。"""
        self.island_error = False
        self._round_ranch_states = {}
        for index in range(1, len(self.posts_ranch) + 1):
            setattr(self, f'time_ranch{index}', None)
        from module.island.island_fishery import IslandFishery
        self._round_fishery = IslandFishery(config=self.config, device=self.device)
        fishery_posts = self._round_fishery.prepare_round_start()
        return list(self.posts_ranch) + fishery_posts

    def prepare_round_post(self, post_id):
        """收取单岗并复核剩余工作状态，不把部分收获当成空岗。"""
        if post_id.startswith('ISLAND_FISHERY_POST'):
            self._round_fishery.prepare_round_post(post_id)
            return
        index = int(post_id.rsplit('_POST', 1)[1])
        button = self.posts_ranch[post_id]
        self.post_close()
        if self.post_list_is_empty(button):
            self._round_ranch_states[post_id] = 'idle'
            return
        if not self.post_open(button):
            self._round_ranch_states[post_id] = 'locked'
            return
        if not self.post_get_stay():
            raise GameStuckError(f'{post_id} 收获状态未确认，未建立共享库存')
        self.device.screenshot()
        if self.appear(ISLAND_WORKING):
            finish = self.ranch_ocr_finish_time(post_id)
            if finish is None:
                raise GameStuckError(f'{post_id} 收获后剩余时间未确认')
            setattr(self, f'time_ranch{index}', finish)
            self._round_ranch_states[post_id] = 'working'
        elif self.appear(ISLAND_POST_VACANT_CHECK, offset=1) or self.appear(ISLAND_POST_SELECT, offset=1):
            self._round_ranch_states[post_id] = 'idle'
        else:
            raise GameStuckError(f'{post_id} 收获后岗位状态未知')
        self.post_close()

    def prepare_round_finish(self):
        """全部巡检结束后汇总内置渔场。"""
        self._round_fishery.prepare_round_finish()

    def round_stock_items(self):
        """牧场与磨坊需求合并其内置渔场，鱼苗不要求提前入库。"""
        names = {item['name'] for group in self.INVENTORY_CONFIG.values() for item in group['items']}
        names.update(('egg', 'milk', 'wool'))
        return names | self._round_fishery.round_stock_items()

    def run(self):
        """运行牧场与磨坊自动化管理主流程。

        巡检库存、补充饲料与面粉、排产牧场岗位，并将完成时间转交渔场模块合并调度。

        Raises:
            GameBugError: 遇到游戏内部错误需要重启时抛出。
        """
        self.island_error = False
        self._round_dispatch_retry = False
        time_vars = ['time_ranch1', 'time_ranch2', 'time_ranch3', 'time_ranch4']
        all_configs = [
            ('ISLAND_RANCH_POST1', 'time_ranch1'),
            ('ISLAND_RANCH_POST2', 'time_ranch2'),
            ('ISLAND_RANCH_POST3', 'time_ranch3'),
            ('ISLAND_RANCH_POST4', 'time_ranch4'),
        ]
        if getattr(self, 'island_round', None) is not None:
            self._load_round_inventory()
        else:
            self.ui_ensure(page_island)
            for var in time_vars:
                setattr(self, var, None)
            if self.direct_production:
                logger.info("[岛屿-牧场] 直产模式：跳过牧场成品库存扫描，按需检查饲料与磨坊原料")
                self._scan_ranch_stock('mill', self.INVENTORY_CONFIG['mill']['filter'])
            else:
                self.warehouse_mill_ranch()
                logger.info(f"[岛屿-牧场] 农场库存: {self._inv_cn(self.inventory_counts['farm'])}")
                logger.info(f"[岛屿-牧场] 磨坊库存: {self._inv_cn(self.inventory_counts['mill'])}")
                logger.info(f"[岛屿-牧场] 牧场库存: {self._inv_cn(self.inventory_counts['ranch'])}")

        logger.info("[岛屿-牧场] \n[3/5] 检查并补充牧场饲料和面粉...")
        processed_mill_items = self.process_mill_supplements(feed_target_quantity=50)
        self.raise_if_island_error()
        if processed_mill_items:
            logger.info(f"[岛屿-牧场] 本次运行补充了 {len(processed_mill_items)} 个磨坊项目: {[self._item_cn(item) for item in processed_mill_items]}")
        else:
            logger.info("[岛屿-牧场] 本次运行未补充磨坊项目")

        if self.direct_production:
            ranch_needs = [post_id for post_id, _ in all_configs if self.is_ranch_post_enabled(post_id)]
        else:
            ranch_needs = self.check_ranch_needs()
        self.goto_postmanage()
        self.post_manage_mode(POST_MANAGE_PRODUCTION)
        self.post_close()

        all_needs = []

        # 添加牧场需求
        for post_id in ranch_needs:
            if post_id not in all_needs:
                all_needs.append(post_id)

        # 执行牧场岗位
        if all_needs:
            logger.info(f"[岛屿-牧场] 需要执行的牧场岗位: {all_needs}")
            for post_id in all_needs:
                # 找到对应的时间变量名
                time_var_name = None
                for config_post, var_name in all_configs:
                    if config_post == post_id:
                        time_var_name = var_name
                        break

                if time_var_name:
                    planned_idle = (getattr(self, 'island_round', None) is not None
                                    and getattr(self, '_round_ranch_states', {}).get(post_id) == 'idle')
                    success = self.ranch_post(post_id, time_var_name)
                    self.raise_if_island_error()
                    if not success:
                        logger.warning(f"[岛屿-牧场] 牧场岗位 {post_id} 执行失败，跳过")
                        if planned_idle and self._round_ranch_states.get(post_id) != 'working':
                            self._round_dispatch_retry = True
                else:
                    logger.warning(f"[岛屿-牧场] 未找到岗位 {post_id} 对应的时间变量名")
        else:
            logger.info("[岛屿-牧场] 没有需要执行的牧场岗位")

        finish_times = [getattr(self, var) for var in time_vars if getattr(self, var) is not None]
        six_hours_later = current_time() + timedelta(hours=6)
        finish_times.append(six_hours_later)
        if self._round_dispatch_retry:
            # 局部空岗失败尽早复查；交由渔场合并后统一沿用岛屿整点对齐。
            retry_time = current_time() + timedelta(minutes=5)
            finish_times.append(retry_time)
            logger.info(f'[岛屿-牧场] 计划中的空岗未完成派遣，加入失败重试时间: {retry_time}')
        finish_times.sort()
        logger.info(f'[岛屿-牧场] 牧场任务完成，暂存 {len(finish_times)} 个计时器，最早结束时间: {finish_times[0]}')
        # 不立即写入 task_delay，而是将牧场结束时间传给渔场，
        # 等渔场任务执行完后合并比较，写入最早的时间

        # 牧场任务执行完毕，继续执行渔场任务
        from module.island.island_fishery import IslandFishery
        try:
            if getattr(self, 'island_round', None) is not None:
                fishery = self._round_fishery
                fishery.config = self.config
                fishery.device = self.device
                fishery.island_round = self.island_round
            else:
                fishery = IslandFishery(config=self.config, device=self.device)
            fishery.run(ranch_finish_times=finish_times)
        except Exception as e:
            logger.error(f"[岛屿-牧场] 渔场任务执行失败: {e}")
            raise

        self.raise_if_island_error()

if __name__ == "__main__":
    az = IslandRancher('alas', task='Alas')
    az.device.screenshot()
    az.run()
