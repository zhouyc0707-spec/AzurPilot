"""岛屿制造工坊模块。

继承 IslandShopBase，实现制造工坊的产品配置与岗位管理。
按各产线的手工产品顺序安排生产，保留原角色选择、荠菜按钮、岗位及时间记录。
共享轮复用产地库存，并在派遣成功后按真实数量扣除材料。
"""
from module.island.island import *
from module.island_manufacture.assets import *
from module.island.island_shop_base import IslandShopBase
from module.island.assets import *
from module.ui.page import *
import re
from datetime import timedelta

from module.config.time_source import now as current_time
from module.logger import logger
from module.base.button import Button


# 固定位置按钮 — 在产品选择界面不滑动时，荠菜的固定位置
FIXED_SELECT_SHEPHERD_PURSE = Button(
    area=(), color=(), button=(224, 151, 274, 209),
    file={'cn': '', 'en': '', 'jp': '', 'tw': ''}
)


# 季节限定手工产品配置（按 SEASONAL_ITEMS['handmade'] 的键引用）
# 仅列出手工执行已支持的季节产品；其他季节定义不自动扩展生产目录。
SEASONAL_HANDMADE_ITEMS = {
    'shepherd_purse': {
        'name': 'shepherd_purse', 'template': TEMPLATE_SHEPHERD_PURSE,
        'var_name': 'shepherd_purse', 'selection': FIXED_SELECT_SHEPHERD_PURSE,
        'selection_check': FIXED_SELECT_SHEPHERD_PURSE, 'post_action': POST_SHEPHERD_PURSE,
    },
    'summer_bouquet': {
        'name': 'summer_bouquet', 'template': TEMPLATE_SUMMER_BOUQUET,
        'var_name': 'summer_bouquet', 'selection': SELECT_SUMMER_BOUQUET,
        'selection_check': SELECT_SUMMER_BOUQUET_CHECK, 'post_action': POST_SUMMER_BOUQUET,
    },
    'plum_blossom_sachet': {
        'name': 'plum_blossom_sachet', 'template': TEMPLATE_PLUM_BLOSSOM_SACHET,
        'var_name': 'plum_blossom_sachet', 'selection': SELECT_PLUM_BLOSSOM_SACHET,
        'selection_check': SELECT_PLUM_BLOSSOM_SACHET_CHECK, 'post_action': POST_PLUM_BLOSSOM_SACHET,
    },
    'winter_bouquet': {
        'name': 'winter_bouquet', 'template': TEMPLATE_WINTER_BOUQUET,
        'var_name': 'winter_bouquet', 'selection': SELECT_WINTER_BOUQUET,
        'selection_check': SELECT_WINTER_BOUQUET_CHECK, 'post_action': POST_WINTER_BOUQUET,
    },
}


def _product(name, selection, selection_check):
    """可在产品列表中选择、但没有仓库模板和岗位「生产中」图的制造产品。

    选品图复用上游国际服截图（图标不含文字）。
    库存由共享轮按产地读取，不依赖单品仓库模板；没有岗位图时，在制品保持未知，
    收获前保守暂停该产线追加任务。
    显式开启直产时使用游戏派遣页确认材料，成品库存不参与排产。
    """
    return {'name': name, 'template': None, 'var_name': name, 'selection': selection,
            'selection_check': selection_check, 'post_action': None}


# 各产线可选产品：产线配置项 -> 制造类别。产品顺序由 <产线>.Products 配置（岛屿生产规划器会写入）。
PRODUCT_LINES = {
    'WoodProcessing': 'wood_processing',
    'ElectronicProcessing': 'electronic_processing',
    'Industrial': 'industrial_production',
    'Handmade': 'handmade',
}


def parse_product_order(text):
    """解析产线产品顺序配置，如 ``paper > notebook``，也接受逗号和换行分隔。

    Returns:
        list[str]: 去重后的产品名，保持配置顺序。
    """
    names = [name.strip().lower() for name in re.split(r'[>,\n]', str(text or ''))]
    return list(dict.fromkeys(name for name in names if name))


class IslandManufacture(IslandShopBase):
    """岛屿制造工坊自动化管理器。

    继承 IslandShopBase，管理木料加工、电子加工、工业生产和手工制作四大区域的自动化排产。

    Attributes:
        shop_type (str): 店铺类型标识。
        time_prefix (str): 岗位完成时间前缀。
        post_manage_swipe_count (int): 岗位管理界面滑动次数。
        filter_asset (str): 仓库筛选分类。
        manufacture (dict): 制造业各分类的产品配置。
        post_buttons (dict): 岗位按钮映射。
        shop_items (list): 展平的所有产品配置列表。
        unavailable_products (set): 当前批次已确认材料不足的产品集合。
    """
    POST_PRODUCE_LIMIT = 12

    def __init__(self, *args, **kwargs):
        # 先初始化基类
        IslandShopBase.__init__(self, *args, **kwargs)

        # 设置店铺类型
        self.shop_type = "manufacture"
        self.time_prefix = "time_manufacture"

        # 保留旧区域参数，实际岗位由 post_open 按当前画面定位
        self.post_manage_swipe_count = 2

        # === 初始化全局季节配置 ===
        self._init_season_config()

        # 设置筛选资产
        self.filter_asset = 'factory'

        # 制造业产品配置
        self.manufacture = {
            'wood_processing': {
                'items': [
                    {'name': 'file_cabinet', 'template': TEMPLATE_FILE_CABINET,
                     'var_name': 'file_cabinet', 'selection': SELECT_FILE_CABINET,
                     'selection_check': SELECT_FILE_CABINET_CHECK, 'post_action': POST_FILE_CABINET},
                    _product('paper', SELECT_PAPER, SELECT_PAPER_CHECK),
                    _product('notebook', SELECT_NOTEBOOK, SELECT_NOTEBOOK_CHECK),
                    _product('chair_desk', SELECT_CHAIR_DESK, SELECT_CHAIR_DESK_CHECK),
                    _product('choice_wooden_barrel', SELECT_CHOICE_WOODEN_BARREL, SELECT_CHOICE_WOODEN_BARREL_CHECK),
                    _product('ornamental_painting', SELECT_ORNAMENTAL_PAINTING, SELECT_ORNAMENTAL_PAINTING_CHECK),
                ]
            },
            #TEMPLATE_FILTER_ELEMENT 未添加
            'electronic_processing': {
                'items': [
                    {'name': 'filter_element', 'template': TEMPLATE_FILE_CABINET,
                     'var_name': 'filter_element', 'selection': SELECT_FILTER_ELEMENT,
                     'selection_check': SELECT_FILTER_ELEMENT_CHECK, 'post_action': POST_FILTER_ELEMENT},
                    _product('ink_cartridge', SELECT_INK_CARTRIDGE, SELECT_INK_CARTRIDGE_CHECK),
                    _product('clock', SELECT_CLOCK, SELECT_CLOCK_CHECK),
                    _product('battery', SELECT_BATTERY, SELECT_BATTERY_CHECK),
                ]
            },
            'industrial_production': {
                'items': [
                    {'name': 'iron_nail', 'template': TEMPLATE_IRON_NAIL,
                     'var_name': 'iron_nail', 'selection': SELECT_IRON_NAIL,
                     'selection_check': SELECT_IRON_NAIL_CHECK, 'post_action': POST_IRON_NAIL},
                    {'name': 'cutlery', 'template': TEMPLATE_CUTLERY,
                     'var_name': 'cutlery', 'selection': SELECT_CUTLERY,
                     'selection_check': SELECT_CUTLERY_CHECK, 'post_action': POST_CUTLERY},
                    _product('charcoal_brush', SELECT_CHARCOAL_BRUSH, SELECT_CHARCOAL_BRUSH_CHECK),
                    _product('cable', SELECT_CABLE, SELECT_CABLE_CHECK),
                    _product('chemicals', SELECT_CHEMICALS, SELECT_CHEMICALS_CHECK),
                    _product('gunpowder', SELECT_GUNPOWDER, SELECT_GUNPOWDER_CHECK),
                ]
            },
            'handmade': {
                'items': [
                    {'name': 'leather', 'template': TEMPLATE_LEATHER,
                     'var_name': 'leather', 'selection': SELECT_LEATHER,
                     'selection_check': SELECT_LEATHER_CHECK, 'post_action': POST_LEATHER},
                    {'name': 'boot', 'template': TEMPLATE_BOOT,
                     'var_name': 'boot', 'selection': SELECT_BOOT,
                     'selection_check': SELECT_BOOT_CHECK, 'post_action': POST_BOOT},
                    {'name': 'peanut_oil', 'template': TEMPLATE_PEANUT_OIL,
                     'var_name': 'peanut_oil', 'selection': SELECT_PEANUT_OIL,
                     'selection_check': SELECT_PEANUT_OIL_CHECK, 'post_action': POST_PEANUT_OIL},
                    _product('cloth', SELECT_CLOTH, SELECT_CLOTH_CHECK),
                    _product('rope', SELECT_ROPE, SELECT_ROPE_CHECK),
                    _product('gloves', SELECT_GLOVES, SELECT_GLOVES_CHECK),
                    _product('aroma_sachet', SELECT_AROMA_SACHET, SELECT_AROMA_SACHET_CHECK),
                ]
            }
        }
        # 季节限定：手工类产品（荠菜干、秋季花束等，按当前季节配置）
        if hasattr(self, 'season_config') and self.season_config.is_seasonal_enabled:
            for item_name in (self.season_config.get_seasonal_items('handmade') or []):
                item_config = SEASONAL_HANDMADE_ITEMS.get(item_name)
                if not item_config:
                    continue
                if any(it['name'] == item_name for it in self.manufacture['handmade']['items']):
                    # 花生油等基础产品已常驻，无需重复添加
                    continue
                self.manufacture['handmade']['items'].append(item_config.copy())
                logger.info(f"[岛屿-制造业] 季节限定：{self._item_cn(item_name)} 已添加到手工产品列表")

        # 追加目标及其工坊原料都要能盘点；缺图时只走官方完整名称选品。
        from module.island.manufacture_catalog import get_catalog
        catalog = get_catalog(self.current_season)
        by_id = {item['item_id']: item for entries in catalog.values() for item in entries}
        required = set(self.seasonal_stock_targets())
        pending = [item for item in by_id.values() if item['name'] in required]
        while pending:
            item = pending.pop()
            for material in item['ingredients']:
                dependency = by_id.get(material)
                if dependency is not None and dependency['name'] not in required:
                    required.add(dependency['name'])
                    pending.append(dependency)
        for category, entries in catalog.items():
            registered = {item['name'] for item in self.manufacture[category]['items']}
            for item in entries:
                if item['name'] in required and item['name'] not in registered:
                    self.manufacture[category]['items'].append(dict(item, generic_recipe=True))

        # 根据配置初始化岗位按钮
        self.post_buttons = self._init_post_buttons()

        # 将所有产品展平到一个列表中，供基类使用
        self.shop_items = []
        for category in self.manufacture.values():
            self.shop_items.extend(category['items'])

        # 初始化需求列表（制造业不需要外部配置的需求）
        self.post_products = []

        # 设置配置（使用4个参数，删除任务相关配置）
        self.setup_config(
            config_meal_prefix="IslandManufacture_Meal",
            config_number_prefix="IslandManufacture_MealNumber",
            config_away_cook="IslandManufactureNextTask_AwayCook",
            config_post_number="IslandManufacture_PostNumber"
        )

        # 初始化店铺
        self.initialize_shop()

        # 本批生产已确认材料不足的物品（同一批内后续岗位直接跳过）
        self.unavailable_products = set()
        # 滤芯没有独立仓库模板，不能冒用文件柜图标；共享轮按产地文字盘点。
        for item in self.manufacture['electronic_processing']['items']:
            if item['name'] == 'filter_element':
                item['template'] = None
        self._unknown_working_categories = set()

    @staticmethod
    def _post_category(post_id):
        if 'WOOD_PROCESSING' in post_id:
            return 'wood_processing'
        if 'ELECTRONIC_PROCESSING' in post_id:
            return 'electronic_processing'
        if 'INDUSTRIAL' in post_id:
            return 'industrial_production'
        return 'handmade'


    def post_product_check(self):
        """没有工作详情模板的产品保持未知，不能冒用其他产物或把在制品当零。"""
        self._last_manufacture_product = None
        for item in self.shop_items:
            if item.get('post_action') is not None and self.appear(item['post_action']):
                self._last_manufacture_product = item['name']
                return item['name']
        return None

    def post_check(self, post_id, time_var_name):
        self._last_manufacture_product = None
        super().post_check(post_id, time_var_name)
        self._refresh_unknown_working_categories()

    def refresh_post_occupation(self, post_id, time_var_name=None):
        state = super().refresh_post_occupation(post_id, time_var_name)
        self._refresh_unknown_working_categories()
        return state

    def _refresh_unknown_working_categories(self):
        """复核一个岗位不能抹去同类别其他岗位仍未知的在制品。"""
        self._unknown_working_categories = {
            self._post_category(post_id) for post_id, post in self.posts.items()
            if (post.get('status') == 'unknown'
                or (post.get('status') == 'working' and post.get('crop') is None))
        }
        for category in self._unknown_working_categories:
            logger.info(f'[岛屿-制造业] {category} 存在未知在制品，收取前暂停该类别追加派遣')

    def get_warehouse_counts(self):
        """单任务按已有模板读取，缺图保持未知；共享轮仅复用产地库存。"""
        if getattr(self, 'island_round', None) is not None:
            return self._load_round_stock()
        if self.seasonal_stock_targets():
            return super().get_warehouse_counts()
        self.warehouse_filter(self.filter_asset)
        image = self.device.screenshot()
        templates = {item['name']: item['template'] for item in self.shop_items if item.get('template') is not None}
        self.warehouse_counts = self.ocr_item_quantities(image, templates) if templates else {}
        return self.warehouse_counts

    def seasonal_stock_targets(self, category=None):
        if category is not None:
            return super().seasonal_stock_targets(category)
        targets = {}
        for line_category in PRODUCT_LINES.values():
            targets.update(super().seasonal_stock_targets(line_category))
        return targets

    def _prepare_recipe_page(self, post_id):
        """选择岗位和原有角色，正向确认选品页后交给独立识别阶段。"""
        from module.island.production_recipe import ProductionRecipeMixin
        return ProductionRecipeMixin._open_product_page(self, post_id)

    def _dispatch_stage(self):
        from module.island.production_recipe import ProductionRecipeMixin
        return ProductionRecipeMixin._dispatch_stage(self)


    def _init_post_buttons(self):
        """根据配置初始化启用的制造业岗位按钮。

        Returns:
            dict[str, Button]: 岗位标识到按钮资源的映射字典。
        """
        post_buttons = {}
        if self.config.WoodProcessing_Positions >= 1:
            post_buttons['ISLAND_WOOD_PROCESSING_POST1'] = ISLAND_WOOD_PROCESSING_POST1
        if self.config.WoodProcessing_Positions >= 2:
            post_buttons['ISLAND_WOOD_PROCESSING_POST2'] = ISLAND_WOOD_PROCESSING_POST2

        if self.config.ElectronicProcessing_Positions >= 1:
            post_buttons['ISLAND_ELECTRONIC_PROCESSING_POST1'] = ISLAND_ELECTRONIC_PROCESSING_POST1
        if self.config.ElectronicProcessing_Positions >= 2:
            post_buttons['ISLAND_ELECTRONIC_PROCESSING_POST2'] = ISLAND_ELECTRONIC_PROCESSING_POST2

        if self.config.Industrial_Positions >= 1:
            post_buttons['ISLAND_INDUSTRIAL_POST1'] = ISLAND_INDUSTRIAL_POST1
        if self.config.Industrial_Positions >= 2:
            post_buttons['ISLAND_INDUSTRIAL_POST2'] = ISLAND_INDUSTRIAL_POST2

        if self.config.Handmade_Positions >= 1:
            post_buttons['ISLAND_HANDMADE_POST1'] = ISLAND_HANDMADE_POST1
        if self.config.Handmade_Positions >= 2:
            post_buttons['ISLAND_HANDMADE_POST2'] = ISLAND_HANDMADE_POST2

        return post_buttons

    def prepare_round_start(self):
        """收取四类全部岗位；停用岗位保留在制时间，但不重新派遣。"""
        self._round_prepared = False
        self._round_collect_all = True
        self._round_recipe_post = None
        self.post_check_meal.clear()
        self._post_check_contributions = {}
        self._unknown_working_categories.clear()
        self._post_time_vars = {}
        enabled = set(self.post_buttons)
        all_buttons = {
            'ISLAND_WOOD_PROCESSING_POST1': ISLAND_WOOD_PROCESSING_POST1,
            'ISLAND_WOOD_PROCESSING_POST2': ISLAND_WOOD_PROCESSING_POST2,
            'ISLAND_ELECTRONIC_PROCESSING_POST1': ISLAND_ELECTRONIC_PROCESSING_POST1,
            'ISLAND_ELECTRONIC_PROCESSING_POST2': ISLAND_ELECTRONIC_PROCESSING_POST2,
            'ISLAND_INDUSTRIAL_POST1': ISLAND_INDUSTRIAL_POST1,
            'ISLAND_INDUSTRIAL_POST2': ISLAND_INDUSTRIAL_POST2,
            'ISLAND_HANDMADE_POST1': ISLAND_HANDMADE_POST1,
            'ISLAND_HANDMADE_POST2': ISLAND_HANDMADE_POST2,
        }
        for index, (post_id, button) in enumerate(all_buttons.items(), 1):
            self.posts.setdefault(post_id, {'status': 'none', 'button': button})
            time_var = f'{self.time_prefix}{index}'
            self._post_time_vars[post_id] = time_var
            setattr(self, time_var, None)
            self.posts[post_id]['round_enabled'] = post_id in enabled
        return list(all_buttons)

    def get_idle_posts_by_category(self, category):
        """获取指定制造类别的空闲岗位 ID 列表。

        Args:
            category (str): 制造类别（'wood_processing'、'electronic_processing'、'industrial_production'、'handmade'）。

        Returns:
            list[str]: 属于该类别的空闲岗位 ID 列表。
        """
        category_posts = []
        if category == 'wood_processing':
            category_posts = ['ISLAND_WOOD_PROCESSING_POST1', 'ISLAND_WOOD_PROCESSING_POST2']
        elif category == 'electronic_processing':
            category_posts = ['ISLAND_ELECTRONIC_PROCESSING_POST1', 'ISLAND_ELECTRONIC_PROCESSING_POST2']
        elif category == 'industrial_production':
            category_posts = ['ISLAND_INDUSTRIAL_POST1', 'ISLAND_INDUSTRIAL_POST2']
        elif category == 'handmade':
            category_posts = ['ISLAND_HANDMADE_POST1', 'ISLAND_HANDMADE_POST2']

        # 只返回实际存在的空闲岗位
        return [post_id for post_id in category_posts
                if post_id in self.posts and self.posts[post_id]['status'] == 'idle'
                and self.posts[post_id].get('round_enabled', True)]

    def select_product(self, product_selection, product_selection_check):
        """选择制造产品。

        荠菜使用固定坐标点击；其他产品调用父类模板匹配与滑动搜索逻辑。

        Args:
            product_selection (Button): 产品选择按钮或坐标。
            product_selection_check (Button): 产品选择确认检测按钮。

        Returns:
            bool: 是否成功选中目标产品。
        """
        # 荠菜 → 直接点击固定位置
        if product_selection == FIXED_SELECT_SHEPHERD_PURSE:
            self.device.click(FIXED_SELECT_SHEPHERD_PURSE)
            self.device.sleep(0.5)
            return True

        # 其他产品使用父类逻辑（模板匹配 + 向下滑动查找）
        return super().select_product(product_selection, product_selection_check)

    def _select_round_product(self, product):
        """保留制造业已有的固定位置产品，其他品种沿用模板选择。"""
        info = self.name_to_config[product]
        if info.get('selection') == FIXED_SELECT_SHEPHERD_PURSE:
            return self.select_product(info['selection'], info['selection_check']), True
        return super()._select_round_product(product)

    def select_product_with_material_check(self, post_id, product_list):
        """选择产品并检查材料是否充足。

        按候选列表顺序尝试进入岗位选择；若材料不足则记忆并退出重置滑动，尝试下一个产品。

        Args:
            post_id (str): 目标岗位标识。
            product_list (list[dict]): 待尝试的产品配置列表。

        Returns:
            dict | None: 成功安排生产的产品配置，全部失败则返回 None。
        """
        self._dispatch_post_busy = False
        if getattr(self, 'island_round', None) is not None:
            return self._select_round_manufacture(post_id, product_list)
        post_button = self.posts[post_id]['button']

        for product_info in product_list:
            product_name = product_info['name']
            selection = product_info['selection']
            selection_check = product_info['selection_check']

            # 同一批内前面岗位已确认材料不足的物品，直接跳过
            if product_name in self.unavailable_products:
                logger.info(f"[岛屿-制造业] {self._item_cn(product_name)} 本批已确认材料不足，直接跳过")
                continue

            if product_info.get('generic_recipe'):
                if self._dispatch_seasonal_manufacture(
                        post_id, product_name, self.get_product_production_limit(product_name)):
                    return product_info
                if getattr(self, '_dispatch_post_busy', False):
                    return None
                continue

            # 每个产品：进入岗位搜索并选择；找不到则退出岗位重进重试
            retry_limit = 1 if self.direct_production else self.PRODUCT_SELECT_RETRY_LIMIT
            for attempt in range(retry_limit):
                # 打开岗位（首次或重进）
                self.post_close()
                if not self.post_open(post_button):
                    return None
                if self.direct_production:
                    self.device.screenshot()
                    if not self.direct_post_is_idle():
                        self.post_close()
                        return None

                for _ in self.loop(timeout=45, skip_first=False):
                    if self.appear(ERROR1, offset=30):
                        self.island_error = True
                        self.raise_if_island_error()
                    if self.appear(ISLAND_GET, offset=(30, 30)):
                        self.handle_island_reward_popup()
                        continue
                    if self.appear(ISLAND_WORKING) or self.appear(POST_ADD, offset=1):
                        self._dispatch_post_busy = True
                        self.refresh_post_occupation(post_id)
                        if not self.post_close():
                            raise GameStuckError(f'{post_id} 占用复核后未能关闭岗位')
                        return None
                    if self.appear_then_click(ISLAND_POST_SELECT, offset=1, interval=2):
                        continue
                    if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                        if self.select_character():
                            if not self.confirm_selected_character(f"{post_id}制造派遣"):
                                self.back_to_postmanage_from_dispatch()
                                return None
                        else:
                            logger.warning(f"[岛屿-制造业] {post_id}制造派遣无可用角色")
                            self.back_to_postmanage_from_dispatch()
                            return None
                        continue
                    if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                        logger.info(f"[岛屿-制造业] 尝试选择产品: {self._item_cn(product_name)}")
                        selected = self.select_product(selection, selection_check)
                        break
                else:
                    logger.warning(f"[岛屿-制造业] {post_id} 进入产物选择页超时")
                    self.recover_production_dispatch(post_id)
                    return None

                if not selected:
                    # 搜索失败：退出岗位重新进入（重置列表滚动进度），重试同一产品
                    logger.warning(
                        f"[岛屿-制造业] 未能识别到产品选择项: {self._item_cn(product_name)}，"
                        f"退出岗位 ({attempt + 1}/{retry_limit})"
                    )
                    self._return_to_manufacture_posts(product_name)
                    if attempt + 1 >= retry_limit:
                        # 产品列表里始终找不到，多为岛屿科技尚未解锁（如未解锁的刀叉餐具、鞋靴）。
                        # 记入本批不可用，后续岗位不再重复尝试，改试下一个候选产品
                        self.unavailable_products.add(product_name)
                        logger.warning(f"[岛屿-制造业] 多次未找到 {self._item_cn(product_name)}，可能尚未解锁，本批跳过")
                    continue  # 下一轮重进重试同一产品

                # 检查确认按钮状态
                image = self.device.screenshot()
                color = get_color(image, (493, 597, 621, 643))

                # 如果确认按钮是灰色（153, 156, 156），表示材料不足
                if color_similar(color, (153, 156, 156), 80):
                    # 记忆本批材料不足的物品，后续岗位不再重复尝试
                    self.unavailable_products.add(product_name)
                    logger.info(f"[岛屿-制造业] 材料不足，跳过产品: {self._item_cn(product_name)}")
                    # 退出岗位，下一个产品重新进入时列表滚动进度已重置
                    self._return_to_manufacture_posts(product_name)
                    break  # 跳出重试循环 -> 下一个产品

                # 材料充足，派遣生产
                self.appear_then_click(POST_MAX)
                if self.direct_production:
                    if not self.confirm_production_dispatch(product_name):
                        self.unavailable_products.add(product_name)
                        self._return_to_manufacture_posts(product_name)
                        break
                    self.post_close()
                else:
                    self.device.click(POST_ADD_ORDER)
                    self.wait_until_appear(ISLAND_POSTMANAGE_CHECK)
                    self.device.sleep(0.5)
                    self.post_close()

                # 获取生产时间和数量
                if self.direct_production:
                    self.open_confirmed_working_post(post_button, product_name)
                    image = self.device.image
                else:
                    self.post_open(post_button)
                    image = self.device.screenshot()
                ocr_post_number = Digit(OCR_POST_NUMBER, letter=(57, 58, 60), threshold=100,
                                        alphabet='0123456789')
                actual_number = ocr_post_number.ocr(image)
                time_work = Duration(ISLAND_WORKING_TIME)
                time_value = time_work.ocr(self.device.image)
                finish_time = current_time() + time_value

                # 设置时间变量
                post_num = list(self.posts).index(post_id) + 1
                setattr(self, f'{self.time_prefix}{post_num}', finish_time)

                self.posts[post_id]['status'] = 'working'
                logger.info(f"[岛屿-制造业] 已安排生产：{self._item_cn(product_name)} x{actual_number}")
                self.post_close()
                return product_info

        # 所有产品都无法选择或材料不足
        logger.info("[岛屿-制造业] 所有产品都无法选择或材料不足")
        return None

    def _return_to_manufacture_posts(self, product):
        if self.direct_production:
            self.recover_production_dispatch(product)
        else:
            self.device.click(SELECT_UI_BACK)
            self.device.sleep(0.3)
            self.wait_until_appear(ISLAND_POSTMANAGE_CHECK)
            self.device.sleep(0.5)
            self.post_close()
        for _ in range(self.post_manage_swipe_count):
            self.post_manage_up_swipe(450)

    def configured_product_list(self, category):
        """按 <产线>.Products 配置的顺序返回该产线的产品列表。

        Args:
            category (str): 制造类别，见 PRODUCT_LINES。

        Returns:
            list[dict] | None: 配置了顺序时按顺序返回已知产品（未知名称记录警告后忽略）；
                未配置时返回 None，调用方沿用固定规则。
        """
        line = next(key for key, value in PRODUCT_LINES.items() if value == category)
        order = parse_product_order(getattr(self.config, f'{line}_Products', ''))
        if not order:
            return None
        items = {item['name']: item for item in self.manufacture[category]['items']}
        unknown = [name for name in order if name not in items]
        if unknown:
            logger.warning(f"[岛屿-制造业] {line}.Products 中的未知产品已忽略: {unknown}")
        return [items[name] for name in order if name in items]

    def schedule_manufacture(self, *, seasonal_only=False):
        """安排四条产线；关闭常规制造时仅补当季有限目标。"""
        if seasonal_only:
            logger.info('[岛屿-制造业] 常规制造已关闭，本轮只补季节目标，不安排常驻或默认产品')
            for category in PRODUCT_LINES.values():
                self._schedule_seasonal_production(category)
            return
        self.schedule_wood_processing()

        self.schedule_electronic_processing()

        self.schedule_industrial_production()

        self.schedule_handmade()

    def _schedule_line(self, category, product_list):
        """复用本轮按产地库存后，按配置产品顺序安排空岗。"""
        idle_posts = self.get_idle_posts_by_category(category)
        if not idle_posts:
            return
        self._observe_round_category(category, idle_posts[0])
        for post_id in idle_posts:
            self.select_product_with_material_check(post_id, product_list)

    def schedule_wood_processing(self):
        """安排木料加工生产：按 WoodProcessing.Products 的顺序，未配置时只生产文件柜。"""
        self._schedule_seasonal_production('wood_processing')
        product_list = self.configured_product_list('wood_processing')
        if product_list is None:
            product_list = [item for item in self.manufacture['wood_processing']['items']
                            if item['name'] == 'file_cabinet']
        self._schedule_line('wood_processing', product_list)

    def schedule_electronic_processing(self):
        """安排电子加工生产：按 ElectronicProcessing.Products 的顺序，未配置时只生产净水滤芯。"""
        self._schedule_seasonal_production('electronic_processing')
        product_list = self.configured_product_list('electronic_processing')
        if product_list is None:
            product_list = [item for item in self.manufacture['electronic_processing']['items']
                            if item['name'] == 'filter_element']
        self._schedule_line('electronic_processing', product_list)

    def schedule_industrial_production(self):
        """安排工业生产：按 Industrial.Products 的顺序，未配置时根据铁钉库存切换铁钉或餐具。"""
        self._schedule_seasonal_production('industrial_production')
        product_list = self.configured_product_list('industrial_production')
        if product_list is not None:
            self._schedule_line('industrial_production', product_list)
            return
        idle_posts = self.get_idle_posts_by_category('industrial_production')
        if not idle_posts:
            return
        self._observe_round_category('industrial_production', idle_posts[0])
        # 检查库存iron_nail
        iron_nail_stock = self.warehouse_counts.get('iron_nail', 0)
        # 根据规则选择产品：铁钉足够时优先餐具；餐具未解锁或材料不足时继续生产铁钉，岗位不空闲
        if self.direct_production or iron_nail_stock >= 20:
            items = {item['name']: item for item in self.manufacture['industrial_production']['items']}
            product_list = [items['cutlery'], items['iron_nail']]
        else:
            product_list = [item for item in self.manufacture['industrial_production']['items']
                            if item['name'] == 'iron_nail']

        for post_id in idle_posts:
            self.select_product_with_material_check(post_id, product_list)

    def schedule_handmade(self):
        """安排手工制品生产：按 Handmade.Products 的顺序，未配置时优先季节限定品、皮靴与皮革。"""
        self._schedule_seasonal_production('handmade')
        product_list = self.configured_product_list('handmade')
        if product_list is not None:
            self._schedule_line('handmade', product_list)
            return
        idle_posts = self.get_idle_posts_by_category('handmade')
        if not idle_posts:
            return
        self._observe_round_category('handmade', idle_posts[0])
        # 检查库存leather
        leather_stock = self.warehouse_counts.get('leather', 0)
        # 构建产品选择列表（按优先级）
        product_list = []
        # 优先生产当前季节的限定手工品（荠菜干、夏季花束等）
        seasonal_names = []
        if hasattr(self, 'season_config') and self.season_config.is_seasonal_enabled:
            seasonal_names = self.season_config.get_seasonal_items('handmade') or []
        for item in self.manufacture['handmade']['items']:
            if item['name'] in seasonal_names and item['name'] not in self.seasonal_stock_targets():
                product_list.append(item)

        # 如果leather库存>=10，则生产boot
        if self.direct_production or leather_stock >= 10:
            boot_item = [item for item in self.manufacture['handmade']['items']
                         if item['name'] == 'boot'][0]
            product_list.append(boot_item)

        # 最后生产leather
        leather_item = [item for item in self.manufacture['handmade']['items']
                        if item['name'] == 'leather'][0]
        product_list.append(leather_item)

        for post_id in idle_posts:
            self.select_product_with_material_check(post_id, product_list)

    def _schedule_seasonal_production(self, category='handmade'):
        """工坊没有常规有限目标；当季有限缺口排在原无限候选之前。"""
        targets = self.seasonal_stock_targets(category)
        if not targets or category in self._unknown_working_categories:
            return
        from module.island.item_ids import LOCAL_TO_ITEM_ID
        from module.island.data import DIC_ISLAND_RECIPE
        from module.island.production_recipe import recipe_for_local_name
        produced = {}
        ledger = getattr(self, 'island_round', None)
        for post_id in self.get_idle_posts_by_category(category):
            if category in self._unknown_working_categories:
                break
            for name, target in targets.items():
                if name not in self.name_to_config or name in self.unavailable_products:
                    continue
                stock = ledger.get(name) if ledger is not None else self.warehouse_counts.get(name)
                if stock is None:
                    logger.info(f'[岛屿-制造业] 季节目标 {self._item_cn(name)} 现货未确认，本轮跳过')
                    continue
                in_production = (ledger.in_production.get(LOCAL_TO_ITEM_ID[name], 0)
                                 if ledger is not None else produced.get(name, 0))
                deficit = target - stock - self.post_check_meal.get(name, 0) - in_production
                if deficit <= 0:
                    continue
                logger.info(f'[岛屿-制造业] 季节目标 {self._item_cn(name)}：目标 {target}，'
                            f'现货及在制 {target - deficit}，待补 {deficit}')
                recipe = DIC_ISLAND_RECIPE[recipe_for_local_name(name)]
                output = recipe['commission_product'][LOCAL_TO_ITEM_ID[name]]
                batches = min((deficit + output - 1) // output, recipe['production_limit'])
                actual = self._dispatch_seasonal_manufacture(post_id, name, batches)
                if getattr(self, '_dispatch_post_busy', False):
                    break
                if actual:
                    produced[name] = produced.get(name, 0) + actual * output
                    break

    def _dispatch_seasonal_manufacture(self, post_id, name, batches):
        """有限工坊目标沿用选人、选品、按钮检查和真实派遣回执。"""
        self._dispatch_post_busy = False
        ledger = getattr(self, 'island_round', None)
        if ledger is not None:
            batches = self._limit_round_food_batch(name, batches, respect_deficit=False)
        if batches <= 0:
            return 0
        if not self._open_round_recipe_page(post_id):
            if not getattr(self, '_dispatch_post_busy', False):
                self.unavailable_products.add(name)
            return 0
        selected, fast = self._select_round_product(name)
        if not selected or self.produce_check():
            self.unavailable_products.add(name)
            if ledger is not None:
                ledger.block(name)
            self._close_round_recipe_page()
            return 0
        self._set_round_product_quantity(name, batches, fast)
        preview, confirmed_at = self.confirm_food_dispatch(batches, f'{self._item_cn(name)}季节制造派遣')
        self._round_recipe_post = None
        return self.finish_food_dispatch(post_id, name, self._post_time_vars[post_id],
                                         batches, preview, confirmed_at)

    def _open_round_recipe_page(self, post_id, product=None):
        """制造品共用原有选人规则，打开实际派遣的选品页。"""
        if getattr(self, '_round_recipe_post', None) == post_id:
            return True
        self._close_round_recipe_page()
        if not self._prepare_recipe_page(post_id):
            return False
        self._round_recipe_post = post_id
        return True

    def _observe_round_category(self, category, post_id):
        """各类制造仅复用本轮仓库账，不打开生产页盘点。"""
        if getattr(self, 'island_round', None) is None:
            return
        return self._load_round_stock()

    def _select_round_manufacture(self, post_id, product_list):
        """按原手工候选顺序，以共享现货确定批次并确认扣料。"""
        self._dispatch_post_busy = False
        if self._post_category(post_id) in self._unknown_working_categories:
            return None
        for item in product_list:
            name = item['name']
            batches = self._limit_round_food_batch(
                name, self.get_product_production_limit(name), respect_deficit=False)
            # 显式产品顺序只按真实配方耗材限制；铁钉/皮革切换线属于未配置时的旧规则。
            category = self._post_category(post_id)
            threshold = None
            if self.configured_product_list(category) is None:
                threshold = {'cutlery': ('iron_nail', 20), 'boot': ('leather', 10)}.get(name)
            if threshold:
                stock = self.island_round.get(threshold[0])
                if stock is None or stock < threshold[1]:
                    batches = 0
            if batches <= 0:
                self.island_round.block(name)
                continue
            if not self._open_round_recipe_page(post_id):
                return None
            selected, fast = self._select_round_product(name)
            if not selected:
                self.island_round.block(name)
                self._close_round_recipe_page()
                continue
            if batches <= 0 or self.produce_check():
                self.island_round.block(name)
                self._close_round_recipe_page()
                continue
            self._set_round_product_quantity(name, batches, fast)
            preview, confirmed_at = self.confirm_food_dispatch(batches, f'{self._item_cn(name)}制造派遣')
            self._round_recipe_post = None
            self.finish_food_dispatch(
                post_id, name, self._post_time_vars[post_id], batches, preview, confirmed_at)
            return item
        return None

    def run(self):
        """运行制造业工坊自动化主流程。

        巡检各岗位状态、收取成品、读取原料库存并为各类别空闲岗位分配生产，
        最后计算并推迟调度时间。

        Raises:
            GameBugError: 遇到游戏内部错误需要重启时抛出。
        """
        self.island_error = False
        prepared = (getattr(self, 'island_round', None) is not None
                    and getattr(self, '_round_prepared', False))
        if not prepared:
            self._unknown_working_categories.clear()
            self.post_check_meal.clear()
            self._post_check_contributions = {}
            self._post_time_vars = {}
        # 每批生产开始时清空“材料不足”记忆，避免跨批沿用旧库存状态
        self.unavailable_products = set()
        self._round_recipe_post = None

        # 第一步：检查岗位状态
        self.goto_postmanage()
        self.post_manage_mode(POST_MANAGE_PRODUCTION)
        self.post_close()

        # 检查岗位状态
        time_vars = list(self._post_time_vars.values()) if prepared else []
        post_index = 1

        # 按顺序检查所有岗位
        for post_id in (() if prepared else self.post_buttons.keys()):
            time_var_name = f'{self.time_prefix}{post_index}'
            time_vars.append(time_var_name)
            setattr(self, time_var_name, None)
            self._post_time_vars[post_id] = time_var_name
            self.post_check(post_id, time_var_name)
            post_index += 1


        # 判断是否有需要安排的任务
        idle_posts = self.get_idle_posts()
        if idle_posts:
            if self.direct_production:
                logger.info("[岛屿-制造业] 直产模式：跳过仓库扫描，在派遣页检查材料")
            elif getattr(self, 'island_round', None) is not None:
                self._load_round_stock()
            else:
                self.get_warehouse_counts()
                self.goto_postmanage()
                self.post_manage_mode(POST_MANAGE_PRODUCTION)
                self.post_close()
            # 如果有空闲岗位，重新进入岗位管理界面安排生产
            logger.info(f"[岛屿-制造业] 有 {len(idle_posts)} 个空闲岗位，开始安排生产")

            # 安排生产
            # 调度器可临时放行季节补产，但保存的常规开关仍决定是否允许无限候选。
            seasonal_only = self.config.cross_get('IslandManufacture.Scheduler.Enable', default=True) is False
            self.schedule_manufacture(seasonal_only=seasonal_only)
        else:
            logger.info("[岛屿-制造业] 没有空闲岗位，跳过生产安排")

        self._close_round_recipe_page()

        # 设置任务延迟
        finish_times = []
        for var in time_vars:
            time_value = getattr(self, var)
            if time_value is not None:
                finish_times.append(time_value)
        # 统一收获包含未启用岗位，按实际检查的岗位映射保留复查时间。
        if any(self.posts[post_id]['status'] in ('working', 'unknown')
               and getattr(self, var) is None
               for post_id, var in self._post_time_vars.items()):
            finish_times.append(current_time() + timedelta(minutes=5))
        hours_later = current_time() + timedelta(hours=6)
        finish_times.append(hours_later)
        finish_times.sort()
        self.config.task_delay(target=finish_times)

        if self.island_error:
            from module.exception import GameBugError
            raise GameBugError("检测到岛屿ERROR1，需要重启")

    # 以下方法重写以适配基类
    def process_meal_requirements(self, source_products):
        """处理套餐需求。

        制造业无需拆解套餐，直接透传输入需求。

        Args:
            source_products (dict[str, int]): 输入需求。

        Returns:
            dict[str, int]: 原始需求。
        """
        return source_products

    def schedule_production(self):
        """安排生产排期，调用制造业专属调度方法。"""
        self.schedule_manufacture()

    def process_away_cook(self):
        """处理常驻餐品模式，制造业无需常驻配置。"""
        # 制造业有自己的生产规则，不依赖常驻餐品
        self.to_post_products = {}
        logger.info("[岛屿-制造业] 制造业使用内置生产规则，不设置常驻餐品")

    def get_max_producible(self, product, requested_quantity, skip_zero_materials=False):
        """获取产品最大可生产数量。

        制造业生产数量由派遣界面材料检测决定。

        Args:
            product (str): 产品名称。
            requested_quantity (int): 请求数量。
            skip_zero_materials (bool, optional): 是否跳过零材料检查。

        Returns:
            int: 允许生产的数量。
        """
        return requested_quantity

    def check_special_materials(self, product, batch_size):
        """检查特殊材料限制，制造业无特殊材料直接返回原批次数。

        Args:
            product (str): 产品名称。
            batch_size (int): 计划批次数。

        Returns:
            int: 允许生产的批次数。
        """
        return batch_size

    def apply_special_material_constraints(self, requirements):
        """应用特殊材料约束，制造业无特殊限制直接返回。

        Args:
            requirements (dict[str, int]): 原始需求映射。

        Returns:
            dict[str, int]: 调整后需求映射。
        """
        return requirements

    def test(self):
        """测试制造业配置状态。"""
        if self.config.Industrial_Positions > 1:
            logger.info(2)


if __name__ == "__main__":
    az = IslandManufacture('alas', task='Alas')
    az.device.screenshot()
    az.run()
