"""岛屿系统基类模块。

提供岛屿自动化操作的核心基础功能，包括岛屿导航、岗位管理、产品选择与派遣。
继承自 InfoHandler 和 LoginHandler，组合仓库 OCR 与角色选择能力。
定义岛屿地图确认等待时间、产品选择安全区域及材料数量 OCR 区域等公共常量。
"""
from module.island.assets import *
from module.island.assets import ISLAND_MILL_CHECK as ISLAND_MILL_PROCESS_CHECK
from module.island_exchange.assets import ALAS_EXCHANGE_GOTO_SHOP, ALAS_EXCHANGE_SHOP_CHECK
from module.ui.page import *
import cv2
import numpy as np

from module.base.timer import Timer
from module.base.utils import area_offset, crop
from module.handler.info_handler import InfoHandler
from module.ocr.ocr import *
from datetime import datetime
from module.island.island_select_character import *
from module.island.warehouse import *
from module.handler.login import LoginHandler
from module.ui.ui import *
from module.exception import GameBugError, GameStuckError, ScriptError
from module.logger import logger
from module.base.runtime_params import (
    ISLAND_CHARACTER_CONFIRM_RETRY_WAIT,
    ISLAND_ENTRY_RETRY_WAIT,
    ISLAND_MAP_CONFIRM_RETRY_WAIT,
    ISLAND_MAP_CONFIRM_WAIT,
    ISLAND_MAP_DESTINATION_WAIT,
)
from module.config.utils import read_run_param
from module.island.post_list import (
    is_empty_post_slot, is_post_title_confirmed, match_post_title, post_scroll_direction,
)
from module.island.island_walk import (
    ISLAND_WALK_ACTIONS,
    ISLAND_WALK_MAX_HOLD,
    ISLAND_WALK_MIN_HOLD,
    ISLAND_WALK_ROUTES,
    format_walk_rule,
    parse_walk_rule,
)
import re

# 等待/重试参数走 WebUI「运行参数」页（RunParams.UiWait），兜底默认值与
# 帧数类内部常量集中在 module/base/runtime_params.py（界面等待域）。
# 角色确认最多补点次数。次数用尽后不再点击，只观察页面是否切换，避免死循环点击。
ISLAND_CHARACTER_CONFIRM_MAX_CLICKS = 8
# 岗位列表定位滑动：单步距离、回顶部滑动距离与补滑上限。
# 模拟器/云手机上一次滑动实际滚动的距离会明显小于期望值（滑动距离不够），
# 固定 2 次 450 经常停在中途，因此定位改为“滑动→检测锚点→继续补滑”的闭环。
# 低端机帧率低，快滑会被压缩进一两帧、单次实际滚动进一步缩水（惯性被停止点击
# 掐掉后每步只剩 450 拖拽），补滑上限必须能覆盖整份列表。
ISLAND_POST_SWIPE_STEP = 450
ISLAND_POST_SWIPE_DISTANCE = 550
ISLAND_POST_SWIPE_TO_TOP_MAX = 5
ISLAND_POST_SWIPE_SEARCH_MAX = 8
# 完整岗位卡的保守可见下沿，贴边补滑时再留少量回弹余量。
POST_LIST_VISIBLE_BOTTOM = 640
POST_EDGE_NUDGE_MARGIN = 40
POST_EDGE_NUDGE_LIMIT = 3

# `switch` 的总等待上限包含云机加载餐厅场景的时间。
ISLAND_SWITCH_TIMEOUT = 12

# 种子/鱼苗商店只列出账号已解锁的商品，未解锁的商品不占格子，后面的商品会整体前移，
# 各账号、各服务器的格子顺序都可能不同（如国际服未解锁洋葱时，草莓格子上是棉花）。
# 因此商品按图标在整页范围内模板搜索定位，而不是在国服坐标上做颜色检测；
# 种子包外观相同、只有中间图案不同，相似度需提高到 0.93 才不会误认成其他商品。
# 横向偏移要覆盖整排格子（约 x=225~1190）：解锁新商品后商品会换行，例如国际服解锁洋葱后
# 薰衣草从第一行最右移到第二行最左，700 的偏移从任一端都够不到另一端。
ISLAND_SHOP_ITEM_SEARCH_OFFSET = (950, 300)
ISLAND_SHOP_ITEM_SIMILARITY = 0.93
# 模板匹配只比形状：同形不同色的商品（如国服鲈鱼苗与国际服鲫鱼苗）会互相误认。
# 匹配后再逐像素比较颜色（5x5 模糊后各像素 RGB 最大差的 95 分位数），
# 实测正确商品不超过 6，鲈鱼苗误认鲫鱼苗约 40
ISLAND_SHOP_ITEM_COLOR_THRESHOLD = 20


def is_daily_supply_reward(image):
    """在固定区域同时确认补给奖励标题与关闭提示，供领取和导航共用。"""
    if not isinstance(image, np.ndarray) or image.shape[:2] != (720, 1280):
        return False
    # 关闭提示叠在动态场景上，实拍可降至 0.899；只校准此项，不降低标题或全局阈值。
    return (
        TEMPLATE_AIR_DROP_REWARD_TITLE.match(
            image[160:240, 490:795], similarity=0.9, direct_match=True)
        and TEMPLATE_AIR_DROP_REWARD_CLOSE.match(
            image[545:595, 550:730], similarity=0.88, direct_match=True)
    )


def shop_item_color_matches(button, image, threshold=ISLAND_SHOP_ITEM_COLOR_THRESHOLD):
    """在 `button.match()` 成功后检查匹配位置的颜色是否与模板一致。

    Args:
        button (Button): 刚匹配成功的商品图标按钮（已按匹配位置偏移）。
        image (np.ndarray): 匹配时使用的截图。
        threshold (int): 允许的颜色差。

    Returns:
        bool: 颜色一致返回 True。
    """
    diff = np.subtract(button.button, button._button)[:2]
    region = crop(image, area_offset(button.area, diff))
    template = button.image
    if region.shape != template.shape:
        return False
    delta = np.abs(cv2.blur(region, (5, 5)).astype(int) - cv2.blur(template, (5, 5)).astype(int)).max(axis=2)
    return float(np.percentile(delta, 95)) <= threshold

# 岛屿走位路线与规则解析集中在 module/island/island_walk.py；可以用岛屿计划的
# 全局配置 `IslandPlan.IslandWalk.<路线名>` 覆盖整条规则（所有控制方式都生效，
# 桥接 swipe 的位移随负载漂移，按机器各配一套规则最稳）。

# 岗位产品选择滑动惯性消除安全区域
SELECT_PRODUCT_INERTIA_STOP = Button(
    area=(), color=(),
    button=(468, 400, 476, 500),
    file={'cn': '', 'en': '', 'jp': '', 'tw': ''}
)

# 角色页确认按钮的安全点击段（按钮右侧区域）。角色页确认按钮 SELECT_UI_CONFIRM
# (944, 585, 1236, 632) 与选餐页确认按钮 POST_ADD_ORDER (491, 595, 1090, 647) 坐标重叠，
# 云手机转场较慢时补点确认会落到已经切换过去的选餐页上，把列表里默认的第一个餐品
# 直接下单。该安全段在角色页仍完整落在确认按钮内，在选餐页则是空白，误点无副作用。
SELECT_UI_CONFIRM_SAFE = Button(
    area=(), color=(),
    button=(
        SELECT_UI_CONFIRM.button[0] + (SELECT_UI_CONFIRM.button[2] - SELECT_UI_CONFIRM.button[0]) * 3 // 5,
        SELECT_UI_CONFIRM.button[1] + 8,
        SELECT_UI_CONFIRM.button[2] - 8,
        SELECT_UI_CONFIRM.button[3] - 4,
    ),
    file={'cn': '', 'en': '', 'jp': '', 'tw': ''},
    name='SELECT_UI_CONFIRM_SAFE',
)

# 商店购买弹窗右上角的 ✕ 关闭按钮。各服务器位置相同，没有单独的模板图片，
# 只在 ISLAND_SHOPPING_CHECK 确认弹窗打开时按固定坐标点击。
ISLAND_SHOPPING_CLOSE = Button(
    area=(970, 117, 1003, 150), color=(),
    button=(970, 117, 1003, 150),
    file={'cn': '', 'en': '', 'jp': '', 'tw': ''},
    name='ISLAND_SHOPPING_CLOSE',
)

# ensure_select_product_material 的返回结果
# READY：材料足够（或补货失败但已够本次派遣），可直接确认派遣
# RESTOCKED：离开过产品选择页（补货成功或失败后返回），调用方需要重新选品
# INSUFFICIENT：补货失败且材料不够一次派遣，调用方应跳过该岗位
MATERIAL_READY = 'ready'
MATERIAL_RESTOCKED = 'restocked'
MATERIAL_INSUFFICIENT = 'insufficient'

# select_product 中滑动操作的点击记录名称，提取为常量避免硬编码多处不一致
SELECTION_UP_SWIPE_NAME = "SelectionUpSwipe"
# select_product 最大滑动尝试次数，覆盖列表底部产品（海参等位于列表末尾）
_SELECT_PRODUCT_MAX_SWIPES = 8
_SELECT_PRODUCT_CONFIRM_WAIT = 2
_SELECT_PRODUCT_MAX_CLICKS = 3
_SELECT_PRODUCT_TIMEOUT = 30

# 岛屿物品英文 key -> 中文名映射，仅用于日志输出本地化。
# 名称来源：module/config/i18n/zh-CN.json 的餐品选项、各模块配置中的 cn_name 与既有中文注释。
ISLAND_ITEM_CN_NAMES = {
    # 农田作物
    'wheat': '小麦', 'corn': '玉米', 'rice': '水稻', 'chinese_cabbage': '白菜',
    'potato': '土豆', 'soybean': '大豆', 'pasture': '牧草', 'coffee_bean': '咖啡豆',
    'apple': '苹果', 'citrus': '柑橘', 'banana': '香蕉', 'mango': '芒果',
    'lemon': '柠檬', 'avocado': '牛油果', 'rubber': '橡胶', 'pear': '秋月梨',
    'persimmon': '柿子', 'carrot': '胡萝卜', 'onion': '洋葱', 'flax': '亚麻',
    'strawberry': '草莓', 'cotton': '棉花', 'tea': '茶叶', 'lavender': '薰衣草',
    'pineapple': '菠萝', 'asparagus': '芦笋',
    # 渔场
    'bass': '鲈鱼', 'yellowfin_tuna': '黄鳍金枪鱼', 'shell': '贝壳', 'shrimp': '小河虾',
    'crayfish': '小龙虾', 'crab': '螃蟹', 'squid': '鱿鱼', 'sea_cucumber': '海参', 'koi_carp': '鲤鱼', 'mackerel': '马鲛鱼',
    'catfish': '鲶鱼', 'common_carp': '鲫鱼', 'tuna': '金枪鱼', 'salmon': '三文鱼', 'red_sea_bream': '红鲷鱼', 'black_porgy': '黑鲷鱼',
    # 矿山/林场
    'Copper': '铜矿', 'Aluminium': '铝矿', 'Iron': '铁矿', 'Sulphur': '硫磺',
    'Silver': '银矿', 'Coal': '煤炭', 'Elegant': '典雅之木', 'Practical': '实用之木', 'Selected': '精选之木', 'Raw': '自然之木',
    # 牧场/磨坊
    'chicken_feed': '鸡饲料', 'pig_feed': '猪饲料', 'cattle_feed': '牛饲料',
    'sheep_feed': '羊饲料', 'wheat_flour': '面粉', 'chicken': '鸡肉', 'pork': '猪肉',
    # 原材料
    'milk': '牛奶', 'cheese': '芝士', 'tofu': '豆腐', 'fresh_honey': '蜂蜜',
    # 烧烤店
    'roasted_skewer': '碳烤肉串', 'chicken_potato': '禽肉土豆拼盘',
    'carrot_omelette': '胡萝卜厚蛋烧', 'stir_fried_chicken': '爆炒禽肉',
    'steak_bowl': '汉堡肉饭', 'crayfish_stir_fry': '爆炒小龙虾',
    'carnival': '烤肉狂欢', 'double_energy': '能量双拼套餐',
    # 有鱼餐馆（常规菜品 + 季节菜品）
    'omurice': '蛋包饭', 'cabbage_tofu': '白菜豆腐汤', 'salad': '蔬菜沙拉',
    'tofu_meat': '肉末烧豆腐', 'tofu_combo': '经典豆腐套餐', 'hearty_meal': '绵玉定食',
    'fish_chip': '炸鱼薯条', 'fo_tiao': '佛跳墙', 'onion_fish': '洋葱蒸鱼',
    'double_bamboo_shoots': '凉拌双笋', 'asparagus_shrimp': '芦笋炒虾仁',
    'amaranth_rice_ball': '苋菜饭团', 'tomato_egg': '番茄炒蛋',
    'matsutake_chicken_soup': '松茸鸡汤', 'persimmon_cake': '柿子饼',
    # 白熊饮品（季节饮品 + 常规饮品）
    'spring_flower_tea': '迎春花茶', 'carrot_pear_juice': '胡萝卜秋梨汁',
    'chrysanthemum_tea': '菊花茶', 'watermelon_juice': '西瓜汁',
    'cucumber_juice': '黄瓜汁', 'pineapple_juice': '鲜榨菠萝汁',
    'apple_juice': '苹果汁', 'banana_mango': '香蕉芒果汁', 'honey_lemon': '蜂蜜柠檬水',
    'strawberry_lemon': '草莓蜜沁', 'strawberry_honey': '草莓蜂蜜冰沙',
    'floral_fruity': '花香果韵', 'fruit_paradise': '缤纷果乐园',
    'lavender_tea': '薰衣草茶', 'sunny_honey': '阳光蜜水',
    # 啾咖啡
    'iced_coffee': '冰咖啡', 'omelette': '欧姆蛋', 'latte': '拿铁',
    'citrus_coffee': '柑橘咖啡', 'strawberry_milkshake': '草莓奶绿',
    'morning_light': '晨光活力组合', 'wake_up_call': '醒神套餐',
    'fruity_fruitier': '果香双杯乐',
    # 啾啾简餐
    'apple_pie': '苹果派', 'corn_cup': '玉米杯', 'orange_pie': '香橙派',
    'banana_crepe': '香蕉可丽饼', 'orchard_duo': '果园二重奏',
    'rice_mango': '芒果糯米饭', 'succulently_sweet': '香甜组合',
    'berry_orange': '莓果香橙甜点组', 'strawberry_charlotte': '草莓夏洛特',
    'seafood_rice': '海鲜饭',
    # 制造业（工坊）
    'file_cabinet': '文件柜', 'filter_element': '净水滤芯', 'iron_nail': '铁钉',
    'cutlery': '刀叉餐具', 'leather': '皮革', 'boot': '靴子', 'peanut_oil': '花生油',
    'paper': '纸张', 'notebook': '记事本', 'chair_desk': '桌椅', 'ink_cartridge': '墨盒',
    'charcoal_brush': '炭笔', 'cable': '电缆', 'cloth': '布料', 'rope': '绳索',
    'battery': '蓄电池',
    'shepherd_purse': '荠菜干', 'spring_bouquet': '春季花束', 'summer_bouquet': '夏季花束',
    'autumn_bouquet': '秋季花束', 'jasmine_oil': '茉莉精油',
    'plum_blossom_sachet': '梅花香包', 'winter_bouquet': '冬季花束',
    'choice_wooden_barrel': '精选木桶', 'clock': '钟表', 'chemicals': '硫酸', 'gloves': '手套',
    'aroma_sachet': '香囊', 'gunpowder': '火药', 'ornamental_painting': '装饰画',
}

class Island(SelectCharacter):
    @property
    def direct_production(self):
        config = getattr(self, 'config', None)
        return getattr(self, 'island_round', None) is None and getattr(config, 'IslandDirectProduction_Enable', False) is True

    def direct_product_order(self, group, products, slots):
        """Rotate configured products across task runs, advancing past planned attempts."""
        products = list(dict.fromkeys(products))
        if len(products) < 2 or not slots:
            return products
        cursors = getattr(self.config, 'IslandDirectProduction_Cursors', {})
        if not isinstance(cursors, dict):
            cursors = {}
        last = cursors.get(group)
        start = (products.index(last) + 1) % len(products) if last in products else 0
        ordered = products[start:] + products[:start]
        self.config.IslandDirectProduction_Cursors = {**cursors, group: ordered[min(slots, len(ordered)) - 1]}
        return ordered

    def direct_slot_plan(self, group, products, slots, default, default_count):
        """Plan one job per enabled product, then fill spare slots with the configured default."""
        planned = self.direct_product_order(group, products, slots)[:slots]
        spare = slots - len(planned)
        return planned + [default] * min(spare, max(0, default_count - planned.count(default)))

    def direct_post_is_idle(self):
        return (
            self.appear(ISLAND_POST_SELECT, offset=1)
            and not self.appear(ISLAND_WORKING)
            and not self.appear(ISLAND_WORK_COMPLETE, offset=1)
        )

    def recover_production_dispatch(self, context):
        """Return to the job list before a caller tries a different product or post."""
        self.raise_if_island_error()
        if not self.back_to_postmanage_from_dispatch():
            raise GameStuckError(f"{context}: 无法返回岗位管理页")

    def raise_if_island_error(self):
        if self.island_error:
            raise GameBugError("检测到岛屿ERROR1，需要重启")

    def confirm_production_dispatch(self, context):
        """Submit the selected quantity once, then confirm the transition to the job list."""
        clicked = False
        for _ in self.loop(timeout=10, skip_first=False):
            if self.appear(ERROR1, offset=30):
                self.island_error = True
                self.raise_if_island_error()
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                if not clicked and self.appear(POST_ADD_ORDER):
                    self.device.click(POST_ADD_ORDER)
                    clicked = True
                continue
            if clicked and self.ui_page_appear(page_island_postmanage):
                return True
        if clicked:
            raise GameStuckError(f"{context}: 生产确认后未返回岗位管理页")
        logger.warning(f"[岛屿] {context}: 生产确认按钮不可用，跳过")
        return False

    def open_confirmed_working_post(self, post, context):
        """Reopen the same post and verify actual production before recording it."""
        if not self.post_close():
            self.recover_production_dispatch(context)
        if self.post_open(post):
            for _ in self.loop(timeout=6, skip_first=False):
                if self.appear(ISLAND_WORKING):
                    return
                if self.appear(ERROR1, offset=30):
                    self.island_error = True
                    self.raise_if_island_error()
        self.post_close()
        raise GameStuckError(f"{context}: 未识别到已派遣岗位的生产状态")

    def __init__(self, *args, **kwargs):
        # 调用两个父类的初始化
        UI.__init__(self, *args, **kwargs)
        SelectCharacter.__init__(self, *args, **kwargs)
        self.island_error = False
        self.warehouse_filter_kind = ButtonGrid(
            origin=(261, 260),
            delta=(155, 56),
            button_shape=(137, 42),
            grid_shape=(5, 1),
            name="WAREHOUSE_FILTER_KIND"
        )
        self.warehouse_filter_from = ButtonGrid(
            origin=(261, 355),
            delta=(155, 56),
            button_shape=(137, 42),
            grid_shape=(5, 3),
            name="WAREHOUSE_FILTER_FROM"
        )
        self.warehouse_area_relative = (116, 4, 133, 39)
        self.post_open_retry_swipe = False
        # 低端机上单轮补滑可能仍差一步，放宽到两轮；完整重试同样多给一次机会。
        self.post_open_retry_swipe_limit = 2
        self.post_open_full_retry_limit = 2

    def _item_cn(self, name):
        """返回岛屿物品英文 key 对应的中文名；无映射时原样返回。"""
        if not isinstance(name, str):
            return name
        if name in ISLAND_ITEM_CN_NAMES:
            return ISLAND_ITEM_CN_NAMES[name]
        config = getattr(self, 'name_to_config', {}).get(name)
        if config and config.get('cn_name'):
            return config['cn_name']
        return name

    def _inv_cn(self, mapping):
        """将库存字典的键翻译为中文，仅用于日志输出，不修改原字典。"""
        return {self._item_cn(key): value for key, value in mapping.items()}

    def _products_cn(self, products):
        """将 (名称, 数量) 配置列表翻译为中文，仅用于日志输出，不修改原列表。"""
        return [(self._item_cn(name), number) for name, number in products]

    def post_add_one(self, count, interval=0):
        """按 A/B/C 轮转点击生产数量 +1 按钮。

        Args:
            count (int): 点击次数。
            interval (float): 点击间隔时间（秒）。
        """
        buttons = (POST_ADD_ONE_A, POST_ADD_ONE_B, POST_ADD_ONE_C)
        for index in range(max(0, count)):
            self.device.click(buttons[index % len(buttons)])
            if interval:
                self.device.sleep(interval)

    def warehouse_absolute_area(self, button, relative_area):
        """将相对坐标转换为绝对坐标。

        Args:
            button (Button): 基准按钮。
            relative_area (tuple): 相对区域坐标 (x1, y1, x2, y2)。

        Returns:
            tuple: 绝对区域坐标 (x1, y1, x2, y2)。
        """
        x1 = button.area[0] + relative_area[0]
        y1 = button.area[1] + relative_area[1]
        x2 = button.area[0] + relative_area[2]
        y2 = button.area[1] + relative_area[3]
        return (x1, y1, x2, y2)

    def warehouse_filter_button_selected(self, button):
        """检查仓库筛选按钮是否处于选中状态。

        Args:
            button (Button): 待检测的筛选按钮。

        Returns:
            bool: 按钮是否已被选中。
        """
        warehouse_area = self.warehouse_absolute_area(button, self.warehouse_area_relative)
        warehouse_color = get_color(self.device.image, warehouse_area)
        return color_similar(warehouse_color, (60, 61, 63), 80)

    def warehouse_filter(self, button1, button2=None):
        """设置仓库的分类和来源筛选器。

        Args:
            button1 (str): 第一个筛选分类名称（如 'basic', 'product' 等）。
            button2 (str, optional): 第二个筛选来源名称（如 'farm', 'ranch' 等）。

        Raises:
            ValueError: 传入未知的筛选按钮名称。
            GameStuckError: 筛选器重置、按钮选择或返回仓库列表超时。

        Pages:
            in: 任意可导航页面。
            out: page_island_warehouse，筛选已确认关闭。
        """
        self.ui_goto(page_island_warehouse_filter, get_ship=False)
        # 定义按钮名称到网格坐标的映射
        kind_map = {
            'all_kind': (0, 0),
            'basic': (1, 0),
            'processed': (2, 0),
            'product': (3, 0),
            'other_kind': (4, 0)
        }
        from_map = {
            'all_from': (0, 0),
            'farm': (1, 0),
            'ranch': (2, 0),
            'mine': (3, 0),
            'forest': (4, 0),
            'orchard': (0, 1),
            'nursery': (1, 1),
            'fishery': (2, 1),
            'juu_coffee': (3, 1),
            'restaurant': (4, 1),
            'teahouse': (0, 2),
            'juu_eatery': (1, 2),
            'grill': (2, 2),
            'factory': (3, 2),
            'other_from': (4, 2)
        }
        all_kind_button = self.warehouse_filter_kind[kind_map['all_kind']]
        all_from_button = self.warehouse_filter_from[from_map['all_from']]
        # 等待并重置筛选器，直到两个全选按钮都被选中
        for _ in self.loop(timeout=8, skip_first=False):
            all_kind_selected = self.warehouse_filter_button_selected(all_kind_button)
            all_from_selected = self.warehouse_filter_button_selected(all_from_button)

            if all_kind_selected and all_from_selected:
                break
            if self.appear_then_click(FILTER_RESET, interval=1):
                continue
        else:
            raise GameStuckError("仓库筛选器重置超时")

        # 处理第一个按钮
        # 确定按钮属于哪个网格并获取按钮对象
        if button1 in kind_map:
            button_obj = self.warehouse_filter_kind[kind_map[button1]]
        elif button1 in from_map:
            button_obj = self.warehouse_filter_from[from_map[button1]]
        else:
            raise ValueError(f"未知的按钮名称: {button1}")

        click_timer = Timer(1)
        for _ in self.loop(timeout=8, skip_first=False):
            button_selected = self.warehouse_filter_button_selected(button_obj)

            if button_selected:
                break
            if click_timer.reached():
                self.device.click(button_obj)
                click_timer.reset()
                continue
        else:
            raise GameStuckError(f"仓库筛选按钮选择超时: {button1}")

        # 处理第二个按钮（如果有）
        if button2:
            # 确定按钮属于哪个网格并获取按钮对象
            if button2 in kind_map:
                button2_obj = self.warehouse_filter_kind[kind_map[button2]]
            elif button2 in from_map:
                button2_obj = self.warehouse_filter_from[from_map[button2]]
            else:
                raise ValueError(f"未知的按钮名称: {button2}")

            click_timer = Timer(1)
            for _ in self.loop(timeout=8, skip_first=False):
                button2_selected = self.warehouse_filter_button_selected(button2_obj)

                if button2_selected:
                    break
                if click_timer.reached():
                    self.device.click(button2_obj)
                    click_timer.reset()
                    continue
            else:
                raise GameStuckError(f"仓库筛选按钮选择超时: {button2}")
        self.warehouse_filter_confirm()

    def warehouse_filter_confirm(self):
        """确认筛选并等待无遮挡的仓库列表，点击未生效时有限重试。

        Pages:
            in: page_island_warehouse_filter，目标筛选项已选中。
            out: page_island_warehouse。

        Raises:
            GameStuckError: 筛选弹窗未关闭或仓库列表未就绪。
        """
        filter_visible = False
        for _ in self.loop(skip_first=False, timeout=12):
            filter_visible = self.appear(page_island_warehouse_filter.check_button, offset=(30, 30))
            # 弹窗优先于背景仓库，防止把蒙层下的仓库标题当作已返回列表。
            if filter_visible:
                self.appear_then_click(FILTER_CONFIRM, interval=1)
                continue
            if self.match_template_color(ISLAND_WAREHOUSE_CHECK, offset=(30, 30),
                                         similarity=0.85, threshold=30):
                logger.info('[岛屿仓库] 已确认筛选弹窗关闭，仓库列表就绪')
                return
        if filter_visible:
            raise GameStuckError('仓库筛选确认超时，筛选弹窗未关闭')
        raise GameStuckError('仓库筛选确认超时，仓库列表未就绪')

    def handle_island_info_popup(self):
        """关闭已识别的岛屿信息提示，只有实际点击才返回 True。"""
        if self.appear(ISLAND_INFO_EXIT, offset=(30, 30), interval=3):
            self.device.click(ISLAND_INFO_EXIT)
            return True
        return False

    def ui_additional(self, get_ship=True):
        """岛屿导航先关闭残留补给奖励和信息提示，再处理通用弹窗。"""
        if is_daily_supply_reward(self.device.image):
            timer = self.get_interval_timer(ISLAND_CLICK_SAFE_AREA, interval=2, renew=True)
            if not timer.reached():
                return False
            self.device.click(ISLAND_CLICK_SAFE_AREA)
            timer.reset()
            return True
        if self.appear(ISLAND_INFO_EXIT, offset=(30, 30)):
            return self.handle_island_info_popup()
        return super().ui_additional(get_ship=get_ship)

    def goto_postmanage(self):
        """导航进入岗位管理页面。"""
        page = self.ui_get_current_page()
        valid_pages = ['page_island_management', 'page_island_postmanage', 'page_island', 'page_island_warehouse', 'page_island_visit', 'page_island_season']
        if page.name in valid_pages:
            self.ui_goto(page_island_postmanage, get_ship=False)
        else:
            self.goto_management()
            self.ui_goto(page_island_postmanage, get_ship=False)

    def goto_management(self):
        """导航进入岛屿管理页面。

        Pages:
            in: 任意可导航页面，允许岛屿信息提示或奖励遮挡。
            out: page_island_management。

        Raises:
            GameStuckError: 进入岛屿管理页面超时。
        """
        page = self.ui_get_current_page()
        valid_pages = ['page_island_management', 'page_island_postmanage', 'page_island', 'page_island_warehouse',
                       'page_island_visit', 'page_island_season']
        if page.name in valid_pages:
            self.ui_goto(page_island_management, get_ship=False)
        else:
            self.ui_goto(page_island, get_ship=False)
            # 入口按钮点击后岛屿场景需要转场，这里限制两次点击的间隔，
            # 避免云机上因为画面还没切走而反复点击同一个入口按钮
            entry_timer = Timer(read_run_param(
                self.config, 'UiWait_IslandEntryRetryWait', ISLAND_ENTRY_RETRY_WAIT, 1, 60)).clear()
            entry_confirm = Timer(1, count=2)
            for _ in self.loop(timeout=20, skip_first=False):
                # 模态弹窗仍可见时，即使关闭按钮在冷却也不能使用背景入口。
                if self.appear(ISLAND_INFO_EXIT, offset=(30, 30)):
                    self.handle_island_info_popup()
                    entry_confirm.clear()
                    continue
                if self.appear(ISLAND_GET, offset=30):
                    self.handle_island_reward_popup()
                    entry_confirm.clear()
                    continue
                if self.appear(ISLAND_MANAGEMENT_CHECK, offset=1):
                    break
                if self.ui_additional(get_ship=False):
                    entry_confirm.clear()
                    continue
                in_island = self.ui_island_management_entry_ready(entry_confirm)
                in_season = self.appear(ISLAND_SEASON_CHECK, offset=1)
                if (in_island or in_season) and entry_timer.reached():
                    if in_island:
                        logger.info('[岛屿] 管理入口已稳定，点击进入管理页')
                    self.device.click(
                        ISLAND_GOTO_MANAGEMENT if in_island else ISLAND_SEASON_GOTO_ISLAND
                    )
                    entry_timer.reset()
                    entry_confirm.clear()
                    continue
            else:
                raise GameStuckError("进入岛屿管理页面超时")
            if self.appear(ISLAND_SEASON_CHECK, offset=1):
                self.ui_goto(page_island_management, get_ship=False)

    def is_in_friend_island(self):
        """检测当前是否处于好友岛屿场景中。

        Returns:
            bool: 是否在好友岛屿。
        """
        leave = self.appear(AIR_DROP_RUN_AWAY, offset=(20, 20))
        access_map = self.appear(ISLAND_ACCESS_MAP, offset=(20, 20))
        return leave and access_map

    def check_visit_friend_island(self, visit_button):
        """点击好友拜访按钮并等待进入好友岛屿。

        检测逻辑分为两个阶段：
        1. 等待 ISLAND_ACCESS_MAP（右上角地图入口）出现，表示已开始加载好友岛。
        2. 等待 AIR_DROP_RUN_AWAY（顶部"离开"按钮）也出现，确认场景完全加载完毕。
        只有两者同时出现（is_in_friend_island() 为 True），才视为成功进入好友岛屿。

        Args:
            visit_button (Button): 好友拜访按钮。

        Returns:
            bool: 是否成功进入好友岛屿。
        """
        click_timer = Timer(3).start()
        self.device.click(visit_button)
        self.device.sleep(3)
        for _ in self.loop(timeout=30, skip_first=False):
            if self.is_in_friend_island():
                logger.info("[岛屿] 二次检测拜访状态......")
                # 在等待的过程中, 先后会出现黑底黄鸡loading、UI(一闪而过)、白底沙漏loading
                # 因此等待1s后进行二次确认, 避免中间UI一闪而过时出现误判
                self.device.sleep(1)
                self.device.screenshot()
                if self.is_in_friend_island():
                    self._island_expect_friend = True
                    logger.info("[岛屿] 成功进入好友岛屿")
                    return True
            if self.appear(CANT_ACCESS, offset=(20, 20)):
                logger.info("[岛屿] 好友不可访问")
                return False
            if click_timer.reached():
                self.device.click(visit_button)
                click_timer.reset()
            if self.ui_additional():
                continue
        logger.warning("[岛屿] 拜访好友超时")
        return False

    def exit_friend_island(self):
        """退出好友岛屿。

        Returns:
            bool: 退出成功返回 True，超时返回 False。
        """
        logger.info("[岛屿] 退出好友岛屿")
        self._island_expect_friend = False
        for _ in self.loop(timeout=30):
            if self.appear_then_click(AIR_DROP_RUN_AWAY, offset=(20, 20), interval=2):
                continue
            if self.appear(ISLAND_GOTO_MAP):
                logger.info("[岛屿] 成功退出好友岛屿")
                return True
            if self.ui_additional():
                continue
        logger.warning("[岛屿] 退出好友岛屿超时")
        return False

    def _island_map_entry_status(self):
        """用当前页和入口图案确认地图路径，浅色背景不能充当按钮。"""
        in_map = self.match_template_color(ISLAND_MAP_CHECK, offset=(20, 20))
        leave = self.appear(AIR_DROP_RUN_AWAY, offset=(20, 20))
        access_map = self.match_template_color(ISLAND_ACCESS_MAP, offset=(20, 20))
        home_map = (self.ui_page_appear(page_island)
                    and self.match_template_color(ISLAND_GOTO_MAP, offset=(20, 20)))
        postmanage_candidate = (
            self.ui_page_appear(page_island_postmanage)
            or (self.match_template_color(POST_MANAGE_PRODUCTION, offset=(20, 20))
                and self.match_template_color(
                    page_island_postmanage.links[page_island_management], offset=(20, 20))))
        # 详情旧检测包含颜色判断，只用于已确认具有岗位页特征的画面。
        post_detail = postmanage_candidate and self.is_post_detail_visible()
        postmanage = postmanage_candidate and not post_detail
        return {
            "in_map": in_map,
            "in_friend": leave and access_map,
            "home_map": home_map,
            "access_map": access_map,
            "leave": leave,
            "postmanage": postmanage,
            "post_detail": post_detail,
        }

    def _island_map_popup_pending(self):
        """优先关闭导航遮挡；弹窗点击冷却期间仍阻止背景导航。"""
        if self.is_business_event_popup():
            self.handle_business_event_popup()
            return True
        if self.appear(ISLAND_GET, offset=(30, 30)):
            self.handle_island_reward_popup()
            return True
        if (is_daily_supply_reward(self.device.image)
                or self.appear(ISLAND_INFO_EXIT, offset=(30, 30))
                or self.game_tips_appear() is not None):
            self.ui_additional(get_ship=False)
            return True
        return self.ui_additional(get_ship=False)

    def _wait_island_map_entry(self, timeout=3):
        """等待并检测岛屿地图入口相关按钮的状态。

        Args:
            timeout (int): 等待超时时间（秒）。

        Returns:
            dict: 包含各入口按钮出现状态的字典。
        """
        last_status = None
        for _ in self.loop(timeout=timeout, skip_first=False):
            if self._island_map_popup_pending():
                continue
            last_status = self._island_map_entry_status()
            if any(last_status[key] for key in (
                    'in_map', 'in_friend', 'home_map', 'access_map', 'postmanage', 'post_detail')):
                return last_status
            # 这些页面已明确需要沿导航图返回本岛，无需空等地图入口出现。
            if any(self.ui_page_appear(page) for page in (
                    page_island_management, page_island_warehouse)):
                return last_status
        return last_status or {
            "in_map": False,
            "in_friend": False,
            "home_map": False,
            "access_map": False,
            "leave": False,
            "postmanage": False,
            "post_detail": False,
        }

    def goto_island_map(self):
        """导航进入岛屿地图页面。

        Returns:
            bool: 进入成功返回 True，超时返回 False。

        Pages:
            in: 本岛场景、已关闭详情的岗位管理页、岛屿管理页或好友岛场景
            out: page_island_map
        """
        logger.hr("岛屿-前往地图", level=2)
        expect_friend = bool(getattr(self, "_island_expect_friend", False))
        status = self._wait_island_map_entry(timeout=10 if expect_friend else 3)
        in_map = status["in_map"]
        in_friend = status["in_friend"]
        home_map = status["home_map"]
        access_map = status["access_map"]
        navigate_home = not (in_map or in_friend or home_map or access_map) and not expect_friend
        if expect_friend and not (in_map or in_friend or home_map or access_map):
            logger.warning("[岛屿] 预期已进入好友岛，但暂未识别到地图入口，继续等待好友岛入口")

        retry = Timer(3)
        returning_management = False
        for _ in self.loop(timeout=30 if expect_friend else 20, skip_first=False):
            if self._island_map_popup_pending():
                continue
            status = self._island_map_entry_status()
            if status['post_detail']:
                # 调用方须先关闭详情；遮挡未解除时不能点击后方导航。
                continue
            if status["in_map"]:
                logger.info("[岛屿] 已进入岛屿地图")
                return True
            if status['postmanage']:
                if expect_friend:
                    continue
                navigate_home = True
                returning_management = True
                if retry.reached():
                    self.device.click(page_island_postmanage.links[page_island_management])
                    retry.reset()
                    logger.info('[岛屿] 从岗位管理返回管理页，再前往本岛地图')
                continue
            if navigate_home:
                if (returning_management
                        and not self.ui_page_appear(page_island_management)
                        and not (status['home_map'] or status['access_map'] or status['in_friend'])):
                    continue
                navigate_home = False
                if not (status["home_map"] or status["access_map"] or status["in_friend"]):
                    logger.info("[岛屿] 当前不在岛屿地图或好友岛，先导航到本岛")
                    self.ui_goto(page_island, get_ship=False)
                    continue
            if not retry.reached():
                continue
            if status["home_map"]:
                self.device.click(ISLAND_GOTO_MAP)
                retry.reset()
                logger.info("[岛屿] 点击本岛地图入口")
                continue
            if status["access_map"]:
                self.device.click(ISLAND_ACCESS_MAP)
                retry.reset()
                logger.info("[岛屿] 点击好友岛右上角地图入口")
                continue
        else:
            logger.warning("[岛屿] 进入岛屿地图超时")
            return False

    def island_map_goto(self, destination):
        """在岛屿地图中点击目的地并确认前往。

        Args:
            destination (str): 目的地名称（如 'farm', 'port', 'mine_forest' 等）。

        Returns:
            bool: 是否成功到达目的地。

        Raises:
            ValueError: 传入未知的目的地名称。
        """
        def get_destination_buttons(name):
            if name == 'mine_forest':
                return (ISLAND_MAP_MINE_FOREST,), ISLAND_MAP_MINE_FOREST_CHECK
            if name == 'farm':
                return (ISLAND_MAP_FARM,), ISLAND_MAP_FARM_CHECK
            if name == 'nursery':
                return (ISLAND_MAP_NURSERY,), ISLAND_MAP_NURSERY_CHECK
            if name == 'assembly':
                return (ISLAND_MAP_ASSEMBLY,), ISLAND_MAP_ASSEMBLY_CHECK
            if name == 'port':
                return (
                    ISLAND_MAP_PORT,
                    ISLAND_MAP_PORT_ALT,
                ), ISLAND_MAP_PORT_CHECK
            if name == 'port_business':
                return (ISLAND_MAP_PORT_BUSINESS,), ISLAND_MAP_PORT_BUSINESS_CHECK
            raise ValueError(f"未知的岛屿地图目的地: {name}")

        def get_friend_destination_check_button(name):
            if name == 'assembly':
                return ISLAND_MAP_ASSEMBLY_FRIEND_CHECK
            if name == 'port':
                return ISLAND_MAP_PORT_FRIEND_CHECK
            raise ValueError(f"好友岛地图不支持目的地: {name}")

        destination_buttons, check_button = get_destination_buttons(destination)
        in_friend = bool(getattr(self, "_island_expect_friend", False))
        if in_friend:
            check_button = get_friend_destination_check_button(destination)

        def click_destination(interval=1):
            for button in destination_buttons:
                if self.appear_then_click(button, interval=interval):
                    return True
            return False

        if not self.goto_island_map():
            return False
        destination_clicked = False
        confirmed = False
        # 目的地图标在"有任务可提交"时会变成问号，图标匹配必然失败；
        # 因此图标连续几秒匹配不到时，退化为直接点击该地点的固定坐标区域。
        icon_miss = Timer(3).start()
        fixed_click = False
        destination_wait = read_run_param(
            self.config, 'UiWait_IslandMapDestinationWait',
            ISLAND_MAP_DESTINATION_WAIT, 10, 600)
        # 岛屿地图是静态插画，等待期间容易被“截图未变化”误判卡死并重启游戏。
        # 默认仍放宽到 180 秒；用户增加加载等待时，同步覆盖两个循环的预算。
        with self.device.stuck_timeout_override(image_stuck=max(180, destination_wait + 30)):
            for _ in self.loop(timeout=20, skip_first=False):
                if not destination_clicked:
                    if click_destination():
                        logger.info(f"[岛屿] 点击岛屿地图目的地: {destination}")
                        destination_clicked = True
                        continue
                    if not fixed_click and icon_miss.reached():
                        fixed_click = True
                        logger.info(
                            f"[岛屿] 目的地图标未匹配（有任务可提交时会变成问号），"
                            f"改为点击固定坐标: {destination}"
                        )
                        self.device.click(destination_buttons[0])
                        destination_clicked = True
                    continue

                if self.appear(check_button, offset=(20, 20)):
                    logger.info(
                        f"[岛屿] 岛屿地图目的地详情已识别: {destination} "
                        f"({check_button.name})"
                    )
                    self.device.click(ISLAND_MAP_CONFIRM)
                    confirmed = True
                    break
                if click_destination():
                    continue

            if not confirmed:
                logger.warning(f"[岛屿] 岛屿地图目的地选择超时: {destination}")
                return False

            confirm_wait = Timer(read_run_param(
                self.config, 'UiWait_IslandMapConfirmWait', ISLAND_MAP_CONFIRM_WAIT, 1, 60)).start()
            confirm_retry = Timer(read_run_param(
                self.config, 'UiWait_IslandMapConfirmRetryWait',
                ISLAND_MAP_CONFIRM_RETRY_WAIT, 1, 60)).start()
            for _ in self.loop(timeout=destination_wait, skip_first=False):
                if self.ui_additional(get_ship=False):
                    continue

                # 确认按钮通常会在场景加载开始后消失；若仍可见则在配置窗口内补点，
                # 超时窗口后不再点击，避免确认弹窗卡住时触发单按钮点击过多保护。
                if not confirm_retry.reached() and self.appear_then_click(
                        ISLAND_MAP_CONFIRM, interval=2):
                    confirm_wait.reset()
                    continue

                if self.ui_page_appear(page_island_map):
                    continue

                if confirm_wait.reached() and (
                        self.appear(ISLAND_CHECK, offset=(20, 20))
                        or (in_friend and self.is_in_friend_island())
                ):
                    self.device.sleep(1)
                    logger.info(f"[岛屿] 岛屿地图进入成功: {destination}")
                    return True

            logger.warning(f"[岛屿] 岛屿地图进入目的地超时: {destination}")
            return False

    def is_business_event_popup(self):
        """正向识别经营事件的提示页或详情页，不受点击冷却影响。"""
        return (self.appear(ISLAND_BUSINESS_EVENT_POPUP, offset=(50, 50))
                or self.appear(ISLAND_BUSINESS_EVENT_POPUP_CANCEL, offset=(20, 20)))

    def handle_business_event_popup(self):
        """展开已识别事件，或关闭其详情；仅实际操作后返回 True。"""
        if self.appear(ISLAND_BUSINESS_EVENT_POPUP, offset=(50, 50), interval=2):
            logger.info('[岛屿-经营] 展开经营事件提示')
            self.device.click(ISLAND_BUSINESS_EVENT_SAFE_AREA)
            return True
        if self.appear_then_click(ISLAND_BUSINESS_EVENT_POPUP_CANCEL, offset=(20, 20), interval=2):
            logger.info('[岛屿-经营] 关闭经营事件详情')
            return True
        return False

    def post_manage_mode(self, post_manage_mode):
        """切换岗位管理的模式页签（生产/经营）。

        Args:
            post_manage_mode (Button): 目标模式的标识按钮（如 POST_MANAGE_PRODUCTION 或 POST_MANAGE_BUSINESS）。

        Returns:
            bool: 切换成功返回 True。

        Raises:
            GameStuckError: 切换岗位管理页签超时。

        Pages:
            in: 岗位管理页，允许领取奖励或经营事件尚未关闭。
            out: 已确认的目标岗位页签。
        """
        post_manage_button = POST_MANAGE_BUSINESS if post_manage_mode == POST_MANAGE_PRODUCTION else POST_MANAGE_PRODUCTION
        direct_click_timer = Timer(1)
        for _ in self.loop(timeout=15, skip_first=False):
            if self.is_business_event_popup():
                self.handle_business_event_popup()
                continue
            if self.appear(ISLAND_GET, offset=30):
                self.handle_island_reward_popup()
                continue
            if self.match_template_color(post_manage_button, offset=(20, 20), interval=1):
                self.device.click(post_manage_button)
                continue
            elif self.match_template_color(post_manage_mode, offset=(20, 20)):
                return True
            elif self.match_template_color(ISLAND_GATHER_COLLECT_CHECK, offset=(20, 30)):
                # 当前在采集页签，appear_then_click 无法匹配到生产和经营页签
                # 直接点击目标页签按钮（Button.button 返回点击坐标 tuple）
                if direct_click_timer.reached():
                    self.device.click(post_manage_button)
                    direct_click_timer.reset()
                    continue
        raise GameStuckError(f"切换岗位管理页签超时: {post_manage_mode}")

    def post_manage_mode_collection(self):
        """切换到采集页签（管理页面左侧第三个页签）。

        如果已经在采集页签则跳过，否则从当前页签切换过去。

        Returns:
            bool: 切换成功返回 True。

        Raises:
            GameStuckError: 切换采集页签超时。
        """
        for _ in self.loop(timeout=15, skip_first=False):
            if self.is_business_event_popup():
                self.handle_business_event_popup()
                continue
            if self.appear(ISLAND_GET, offset=30):
                self.handle_island_reward_popup()
                continue
            if self.match_template_color(ISLAND_GATHER_COLLECT_CHECK, offset=(20, 20)):
                return True
            if self.match_template_color(ISLAND_GATHER_COLLECT, offset=(20, 20), interval=1):
                self.device.click(ISLAND_GATHER_COLLECT)
                continue
        raise GameStuckError("切换采集页签超时")

    def select_product(self, product_selection, product_selection_check):
        """在产品选择列表中寻找并选择指定产品。

        Args:
            product_selection (Button): 待点击的产品选择按钮模板。
            product_selection_check (Button): 选中状态确认按钮模板。

        Returns:
            bool: 是否成功选中目标产品。

        Pages:
            in: 产品选择页，允许正在切换产品或列表滑动。
            out: 已确认选中目标；失败时保留当前页，由调用方恢复。
        """
        # 清理之前可能残留的滑动记录，避免多次调用累积触发单按钮死循环检测
        # （click_record maxlen=15，两次调用各 _SELECT_PRODUCT_MAX_SWIPES 条 >12 阈值）
        self.device.click_record_remove(SELECTION_UP_SWIPE_NAME)

        swipes = 0
        clicks = 0
        confirm_wait = Timer(_SELECT_PRODUCT_CONFIRM_WAIT)
        swipe_pending = False
        swipe_stop_wait = Timer(0.3)
        swipe_settle_wait = Timer(0.2)
        for _ in self.loop(timeout=Timer(_SELECT_PRODUCT_TIMEOUT), skip_first=False):
            if swipe_pending:
                # 滑动后仍先确认当前页面，再消除惯性；过渡帧不点旧坐标。
                if (self.match_template_color(ISLAND_SELECT_PRODUCT_CHECK, offset=(20, 20))
                        and swipe_stop_wait.reached()):
                    # 安全区不计入连击记录，避免与滑动交替触发双按钮保护。
                    self.device.click(SELECT_PRODUCT_INERTIA_STOP, control_check=False)
                    swipe_pending = False
                    swipe_settle_wait.reset()
                continue
            if not swipe_settle_wait.reached():
                continue

            # 使用形状+颜色双重验证来识别 product_selection_check
            if self.match_template_color(product_selection_check, offset=20, similarity=0.85, threshold=10):
                return True

            if clicks:
                # 点击后右侧选中图尚未刷新时只等待，不能把暂时缺图当成需要翻页。
                if not confirm_wait.reached():
                    continue
                if clicks >= _SELECT_PRODUCT_MAX_CLICKS:
                    logger.warning(f"[岛屿] 产品点击后未能确认选中: {product_selection_check}")
                    return False

            if not self.match_template_color(ISLAND_SELECT_PRODUCT_CHECK, offset=(20, 20)):
                continue

            # 使用形状+颜色双重验证来识别 product_selection 并点击
            if self.match_template_color(product_selection, offset=300, similarity=0.85, threshold=10):
                self.device.click(product_selection)
                clicks += 1
                confirm_wait.reset()
                continue

            # 已点击的目标必须由新帧重新定位才允许补点，确认失败不再盲目滑动。
            if clicks:
                continue
            if swipes >= _SELECT_PRODUCT_MAX_SWIPES:
                logger.warning(f"[岛屿] 产品列表滑动 {_SELECT_PRODUCT_MAX_SWIPES} 次后仍未找到: {product_selection}")
                return False

            self.device.swipe_vector(vector=(0, -200), box=(333, 142, 431, 602), name=SELECTION_UP_SWIPE_NAME)
            swipes += 1
            swipe_pending = True
            swipe_stop_wait.reset()

        logger.warning(f"[岛屿] 产品选择页或选中状态确认超时: {product_selection_check}")
        return False

    def _handle_select_product_failure(self, product):
        """处理选择产品失败的后续操作：记录警告、关闭岗位面板、返回 False。

        Args:
            product (str): 产品标识。

        Returns:
            bool: 始终返回 False。
        """
        logger.warning(f"[岛屿] select_product 失败：未能找到产物 {self._item_cn(product)} 的选择项")
        # 此时停在产品选择页，岗位详情的关闭按钮不在画面上；
        # 直接点 POST_CLOSE 会无效并导致后续岗位打开卡死，改为逐层退回岗位管理页
        self.back_to_postmanage_from_dispatch()
        return False

    def post_close(self):
        """关闭岗位详情弹窗，回到岗位管理主界面。

        Returns:
            bool: 关闭成功返回 True，超时返回 False。
        """
        for _ in self.loop(timeout=15, skip_first=False):
            if self.appear(ISLAND_GET, offset=(30, 30)):
                self.handle_island_reward_popup()
                continue
            if self.ui_page_appear(page_island_postmanage) and not self.is_post_detail_visible():
                return True
            if self.is_character_filter_visible():
                # 角色筛选弹窗盖住整屏，下面这些模板全都认不出它；不收拾就会空转
                # 到超时，画面不变还会升级成设备级卡死并重启游戏。
                self.close_character_filter()
                continue
            if self.is_post_detail_visible():
                self.device.click(POST_CLOSE)
                continue
        logger.warning("[岛屿] 关闭岗位详情超时")
        return False

    def is_post_detail_visible(self):
        """判断岗位详情弹窗是否仍覆盖在岗位管理页上。

        Returns:
            bool: 岗位详情相关按钮是否可见。
        """
        return (
                self.appear(ISLAND_POST_CHECK, offset=1)
                or self.appear(ISLAND_POST_VACANT_CHECK, offset=1)
                or self.appear(ISLAND_POST_SELECT, offset=1)
                or self.appear(ISLAND_WORKING, offset=1)
                or self.appear(POST_ADD)
                or self.appear(POST_GET, offset=(50, 0))
        )

    def post_get_and_close(self):
        """收取当前岗位产物并关闭岗位详情弹窗。

        Returns:
            bool: 收取并关闭成功返回 True，超时返回 False。
        """
        return self._collect_post(close=True)

    def handle_island_reward_popup(self, click_button=ISLAND_POST_SAFE_AREA,
                                   button=ISLAND_GET, offset=(30, 30), interval=2):
        """奖励仍可见且关闭冷却结束时，点击一次安全区域。

        调用方先用不带冷却的检测阻止奖励遮挡时穿透到背景页；此方法只在
        实际点击后返回 True。不同奖励模板共用安全区冷却，避免交替补点。
        """
        if not self.appear(button, offset=offset):
            return False
        timer = self.get_interval_timer(click_button, interval=interval, renew=True)
        if not timer.reached():
            return False
        self.device.click(click_button)
        timer.reset()
        return True

    def _post_collection_ready(self):
        """岗位图案和正常颜色同时恢复后，才确认可以继续操作。

        连续奖励之间的暗色或蓝白动画仍能匹配背景按钮的形状，不能累计为就绪帧。
        """
        return (
            self.match_template_color(ISLAND_POST_VACANT_CHECK, offset=1)
            or self.match_template_color(ISLAND_POST_SELECT, offset=1)
            or self.match_template_color(POST_ADD, offset=1)
            or self.match_template_color(ISLAND_WORKING, offset=1)
            or (self.ui_page_appear(page_island_postmanage)
                and self.match_template_color(ISLAND_POSTMANAGE_CHECK, offset=(30, 30))
                and not self.is_post_detail_visible())
        )

    def _collect_post(self, close):
        """用新截图收取岗位产物，按已恢复的岗位状态关闭或停留。

        Pages:
            in: 岗位详情或岗位管理页
            out: 岗位管理页（close）或已收取的岗位详情
        """
        ready = Timer(0.5, count=2)
        collection_requested = False
        awaiting_reward = False
        for _ in self.loop(timeout=20, skip_first=False):
            if self.appear(ISLAND_GET, offset=(30, 30)):
                self.handle_island_reward_popup()
                awaiting_reward = False
                ready.clear()
                continue
            if self.is_character_filter_visible():
                # 同 post_close：先收拾掉筛选弹窗，别让循环空转到设备级卡死。
                self.close_character_filter()
                ready.clear()
                continue
            if self.appear(ERROR1, offset=30):
                self.device.click(POST_CLOSE)
                self.island_error = True
                ready.clear()
                continue
            if self.appear(POST_GET, offset=(50, 0)):
                if self.appear_then_click(POST_GET, offset=(50, 0), interval=2):
                    if not collection_requested:
                        self.interval_clear(ISLAND_POST_SAFE_AREA)
                    collection_requested = True
                    awaiting_reward = True
                ready.clear()
                continue
            # 领取动画会短暂露出空岗/列表；先确认奖励实际出现，再等新帧恢复岗位。
            if awaiting_reward:
                ready.clear()
                continue
            in_list = self.ui_page_appear(page_island_postmanage) and not self.is_post_detail_visible()
            if self._post_collection_ready():
                ready.start()
                if not ready.reached():
                    continue
                if in_list or not close:
                    return True
                self.appear_then_click(POST_CLOSE, interval=2)
                continue
            ready.clear()
        logger.warning("[岛屿] 收取岗位产物后确认状态超时")
        return False

    def post_get_stay(self):
        """收取当前岗位产物并停留在岗位详情界面，供后续直接复检状态。

        Returns:
            bool: 收取成功返回 True，超时返回 False。
        """
        return self._collect_post(close=False)

    def post_get_and_add(self, product_selection, product_selection_check):
        """收取产物并追加派遣生产。

        Args:
            product_selection (Button): 目标产品的选择按钮。
            product_selection_check (Button): 目标产品的选中确认标识。

        Returns:
            bool: 成功追加派遣返回 True，失败或超时返回 False。
        """
        collection_pending = False
        collection_requested = False
        ready = Timer(0.5, count=2)
        for _ in self.loop(timeout=30, skip_first=False):
            if self.appear(ERROR1,offset=30):
                self.device.click(POST_CLOSE)
                self.island_error = True
                return False
            if self.appear(ISLAND_GET, offset=(30, 30)):
                self.handle_island_reward_popup()
                collection_pending = True
                ready.clear()
                continue
            if self.appear(POST_GET, offset=(50, 0)):
                if self.appear_then_click(POST_GET, offset=(50, 0), interval=2):
                    if not collection_requested:
                        self.interval_clear(ISLAND_POST_SAFE_AREA)
                    collection_requested = True
                    collection_pending = True
                ready.clear()
                continue
            if collection_pending:
                if not self._post_collection_ready():
                    ready.clear()
                    continue
                ready.start()
                if not ready.reached():
                    continue
                collection_pending = False
            if self.appear_then_click(POST_ADD, offset=1, interval=2):
                continue
            if self.appear_then_click(ISLAND_POST_SELECT,offset=1):
                self.device.sleep(0.5)
                continue
            if self.appear(ISLAND_SELECT_CHARACTER_CHECK,offset=1):
                if self.select_character():
                    if not self.confirm_selected_character("岗位追加派遣"):
                        self.back_to_postmanage_from_dispatch()
                        return False
                else:
                    logger.warning("[岛屿] 岗位追加委派无可用角色")
                    self.back_to_postmanage_from_dispatch()
                    return False
                continue
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK,offset=1):
                if self.select_product(product_selection,product_selection_check):
                    self.device.sleep(0.3)
                    if not self.confirm_post_add_order("岗位派遣"):
                        self.back_to_postmanage_from_dispatch()
                        return False
                else:
                    self.device.click(POST_CLOSE)
                    return False
                continue
            if (
                    (self.appear(ISLAND_POST_CHECK, offset=30) or self.appear(ISLAND_POST_VACANT_CHECK, offset=30))
                    and not self.appear(POST_GET, offset=(50, 0))
                    and not self.appear(POST_ADD)
                    and not self.appear(ISLAND_POST_SELECT, offset=30)
            ):
                self.appear_then_click(POST_CLOSE, interval=2)
                continue
            if (
                    self.ui_page_appear(page_island_postmanage)
                    and not self.is_post_detail_visible()
            ):
                return True
        logger.warning("[岛屿] 收取并追加岗位委派超时")
        return False

    def back_to_postmanage_from_dispatch(self):
        """从角色选择或产品选择流程退回岗位管理页。

        Returns:
            bool: 是否成功退回岗位管理页。
        """
        self.interval_clear([SELECT_UI_BACK, POST_CLOSE])
        for _ in self.loop(timeout=15, skip_first=False):
            if (
                    self.ui_page_appear(page_island_postmanage)
                    and not self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1)
                    and not self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1)
                    and not self.is_post_detail_visible()
            ):
                return True
            if self.is_character_filter_visible():
                # 筛选弹窗（低帧率下「确定」可能没点掉）不属于下面任何一类，
                # 原先只会空转到超时，进而触发设备级卡死。先把它关掉再继续。
                self.close_character_filter()
                continue
            if self.appear(ISLAND_GET, offset=30):
                self.handle_island_reward_popup()
                continue
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                self.device.click(SELECT_UI_BACK)
                continue
            if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                self.device.click(SELECT_UI_BACK)
                continue
            if self.is_post_detail_visible():
                self.device.click(POST_CLOSE)
                continue

        logger.warning("[岛屿] 从委派流程返回岗位管理页超时")
        return False

    def confirm_post_add_order(self, context="岗位派遣", preserve_quantity=False, max_batches=None,
                               retry_product_check=None):
        """材料确认足够后确认派遣，默认选最大数量。

        Args:
            context (str): 操作上下文描述（用于日志记录）。
            preserve_quantity (bool): 保留调用方已设置的次数，不再次点击最大数量。
            max_batches (int | None): 共享轮下单次数上限，实际次数超限时不提交。
            retry_product_check (Button | None): 渔场原选中产品，允许材料不变时补点一次。

        Returns:
            bool: 确认派遣是否成功。
        """
        if getattr(self, 'island_round', None) is not None:
            return self._confirm_round_post_add_order(
                context, preserve_quantity=preserve_quantity, max_batches=max_batches,
                retry_product_check=retry_product_check)
        clicked = False
        max_clicked = preserve_quantity
        button_seen = False
        left_product_timer = Timer(0.8, count=2).start()
        retry_confirm_timer = Timer(2, count=4).start()
        unavailable_timer = Timer(3, count=6).start()

        for _ in self.loop(timeout=10, skip_first=False):
            if self.appear(ERROR1, offset=30):
                self.device.click(POST_CLOSE)
                self.island_error = True
                return False

            in_select_product = self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1)
            if not in_select_product:
                if left_product_timer.reached():
                    return True
                continue
            left_product_timer.reset()

            if not clicked and not max_clicked and self.appear(POST_MAX):
                self.device.click(POST_MAX)
                max_clicked = True
                unavailable_timer.reset()
                self.device.sleep(0.3)
                continue

            if self.appear(POST_ADD_ORDER):
                button_seen = True
                unavailable_timer.reset()
                if not clicked or retry_confirm_timer.reached():
                    if clicked:
                        logger.info(f"[岛屿] {context}确认后仍停留在产物选择页，重试确认")
                    self.device.click(POST_ADD_ORDER)
                    clicked = True
                    retry_confirm_timer.reset()
                continue

            if not clicked and unavailable_timer.reached():
                current, required = self.ocr_select_product_material_counter()
                if required and current < required:
                    logger.warning(f"[岛屿] {context}材料不足，确认按钮不可用: {current}/{required}")
                else:
                    logger.warning(f"[岛屿] {context}材料已确认足够，但确认按钮不可用，可能角色体力不足")
                return False

        if clicked or button_seen:
            logger.warning(f"[岛屿] {context}确认后仍停留在产物选择页")
            return False

        current, required = self.ocr_select_product_material_counter()
        if current is None or required <= 0:
            logger.warning(f"[岛屿] {context}材料数量未确认，确认按钮不可用")
        elif current < required:
            logger.warning(f"[岛屿] {context}材料不足，确认按钮不可用: {current}/{required}")
        else:
            logger.warning(f"[岛屿] {context}材料已确认足够，但确认按钮不可用，可能角色体力不足")
        return False

    def _read_round_dispatch_amounts(self):
        """读取当前选品页实际次数及总耗料，补货目标不参与扣账。"""
        from module.island.island_shop_base import DISPATCH_PRODUCT_NUMBER
        number_ocr = Digit(DISPATCH_PRODUCT_NUMBER, lang='cnocr', letter=(80, 80, 80),
                           threshold=160, alphabet='0123456789')
        batches = number_ocr.ocr(self.device.image)
        if not number_ocr.last_valid or batches <= 0:
            return None
        receipt = getattr(self, '_round_material_receipt', None)
        if receipt is None:
            return int(batches), None, None
        stock, counter = self.ocr_select_product_material_detail()
        parsed = self.parse_select_product_material_counter(counter)
        if parsed is None or stock != parsed[0]:
            return None
        return int(batches), stock, parsed[1]

    def _round_dispatch_retry_ready(self, product_check):
        """原选品页和产品均明确、开始按钮正常且无奖励遮挡，才可复核补点。"""
        return (
            self.match_template_color(ISLAND_SELECT_PRODUCT_CHECK, offset=(20, 20))
            and self.match_template_color(product_check, offset=20, similarity=0.85, threshold=10)
            # 开始按钮包含动态预计时间，沿用严格蓝色判断，不能套整块文字模板。
            and self.appear(POST_ADD_ORDER, threshold=10)
            and not self.appear(ISLAND_GET, offset=(30, 30))
            and not self.appear(GET_ITEMS_ISLAND, offset=(30, 30))
            and not self.appear(ISLAND_WORKING)
        )

    def _confirm_round_post_add_order(self, context, preserve_quantity=False, max_batches=None,
                                     retry_product_check=None):
        """正向确认后提交耗料；渔场仅在原页面与材料持续不变时补点一次。"""
        from module.exception import GameBugError

        self._round_dispatch_batches = None
        self._round_dispatch_materials = {}
        clicked = False
        maximum_selected = preserve_quantity
        previous = None
        amounts = None
        receipt = getattr(self, '_round_material_receipt', None)
        retry_allowed = receipt is not None and retry_product_check is not None
        retry_previous = None
        retry_timer = Timer(2)
        for _ in self.loop(timeout=15, skip_first=False):
            if self.appear(ERROR1, offset=30):
                raise GameBugError(f'{context}出现岛屿错误')
            if clicked and not self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1) and (
                            (self.appear(ISLAND_POSTMANAGE_CHECK, offset=1)
                             and not self.is_post_detail_visible()) or self.appear(ISLAND_WORKING)):
                batches, stock, required = amounts
                if receipt is not None:
                    item = receipt['item_id']
                    self.island_round.observe(item, stock)
                    self.island_round.consume({item: required})
                    self._round_dispatch_materials = {item: required}
                self._round_dispatch_batches = batches
                self._round_material_receipt = None
                return True
            if clicked:
                if retry_allowed:
                    if not self._round_dispatch_retry_ready(retry_product_check):
                        retry_allowed = False
                        continue
                    candidate = self._read_round_dispatch_amounts()
                    if candidate != amounts:
                        # 一旦可能已经受理或状态未知，本次不再恢复补点资格。
                        retry_allowed = False
                        continue
                    if candidate == retry_previous and retry_timer.reached():
                        logger.info(f'[岛屿单轮] {context}原产品、次数和材料未变化，补点确认一次')
                        self.device.click(POST_ADD_ORDER)
                        retry_allowed = False
                    retry_previous = candidate
                continue
            if not self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                previous = None
                continue
            if not maximum_selected:
                if self.appear_then_click(POST_MAX, interval=2):
                    maximum_selected = True
                continue
            if not self.appear(POST_ADD_ORDER):
                previous = None
                continue
            candidate = self._read_round_dispatch_amounts()
            if (max_batches is not None and candidate is not None
                    and not 0 < candidate[0] <= max_batches):
                logger.warning(f'[岛屿单轮] {context}实际次数 {candidate[0]} 不在允许范围 1~{max_batches}，不提交')
                return False
            if candidate is None or candidate != previous:
                previous = candidate
                continue
            batches, stock, required = candidate
            if receipt is not None and stock < required:
                logger.warning(f'[岛屿单轮] {context}材料不足：{stock}/{required}')
                return False
            amounts = candidate
            if retry_allowed:
                retry_allowed = self._round_dispatch_retry_ready(retry_product_check)
            self.device.click(POST_ADD_ORDER)
            clicked = True
            retry_timer.reset()
        if clicked:
            raise GameStuckError(f'{context}派遣结果未确认，丢弃本轮库存后恢复')
        logger.warning(f'[岛屿单轮] {context}次数或耗料未确认，保留材料并跳过')
        return False

    def is_character_page_visible(self):
        """重新截取一帧，判断角色选择页是否仍然可见。

        确认按钮补点前调用：云手机的截图与点击都有明显延迟，用上一帧的识别结果
        点击时，点击可能在页面已经切换之后才送达，从而打到下一页同位置的按钮上
        （选餐页确认按钮与角色页确认按钮坐标重叠）。因此每次补点前都基于最新
        截图复核一次。

        Returns:
            bool: 最新截图上角色选择页标题或确认按钮是否可见。
        """
        self.device.screenshot()
        if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
            return True
        return self.appear(SELECT_UI_CONFIRM)

    def confirm_selected_character(self, context="岗位派遣"):
        """确认角色选择，并等待角色选择页切换到下一步。

        采用“点击→复检→重试”的状态循环：只有在本帧确实识别到角色选择页
        （页面标题或确认按钮）时才补点确认，点击前还会重新截取一帧复核，
        避免云手机转场较慢时把确认按钮点到下一页同位置的按钮上（选餐页确认
        按钮坐标重叠，误点会把默认餐品直接下单）。角色页迟迟没有关闭时按
        ISLAND_CHARACTER_CONFIRM_RETRY_WAIT 秒间隔重试，最多点击
        ISLAND_CHARACTER_CONFIRM_MAX_CLICKS 次；次数用尽后只观察页面是否切换，
        仍无进展则记录次数并返回 False，交由调用方回退岗位管理页，避免卡死。

        Args:
            context (str): 操作上下文描述（用于日志记录）。

        Returns:
            bool: 是否成功进入下一步。
        """
        self.interval_clear([SELECT_UI_CONFIRM])
        # 首次确认立即点击，之后每次补点至少间隔 ISLAND_CHARACTER_CONFIRM_RETRY_WAIT 秒
        retry_timer = Timer(read_run_param(
            self.config, 'UiWait_IslandCharacterConfirmRetryWait',
            ISLAND_CHARACTER_CONFIRM_RETRY_WAIT, 1, 60)).clear()
        confirm_clicks = 0
        skipped_clicks = 0
        role_seen = False
        for _ in self.loop(timeout=25, skip_first=False):
            in_role_page = self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1)
            confirm_visible = self.appear(SELECT_UI_CONFIRM)
            role_seen = role_seen or in_role_page or confirm_visible

            # 已进入已知的下一步：产品选择页
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                return True
            # 角色页已关闭，且岗位详情/空缺卡已出现
            if (
                    (self.appear(ISLAND_POST_CHECK, offset=1)
                     or self.appear(ISLAND_POST_VACANT_CHECK, offset=1))
                    and not in_role_page
            ):
                return True
            # 整个确认流程中从未识别到角色选择页，说明无需确认或已离开
            if (
                    not role_seen
                    and self.ui_page_appear(page_island_postmanage)
                    and not self.is_post_detail_visible()
            ):
                return True

            # 未进入任何已知下一步：只有本帧仍识别到角色页时才允许补点确认。
            # 识别不到角色页（页面正在转场或已经切页）时不点击，避免把确认按钮
            # 点到下一页同位置的按钮上。
            if not in_role_page and not confirm_visible:
                continue
            if confirm_clicks >= ISLAND_CHARACTER_CONFIRM_MAX_CLICKS:
                continue
            if not retry_timer.reached():
                continue
            retry_timer.reset()
            # 点击前基于最新截图复核，把“用旧画面点击”的时间差压到最小
            if not self.is_character_page_visible():
                if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                    return True
                skipped_clicks += 1
                continue
            self.device.click(SELECT_UI_CONFIRM_SAFE)
            confirm_clicks += 1

        logger.warning(
            f"[岛屿] {context}确认后未进入下一步"
            f"（已重试点击 {confirm_clicks} 次，跳过误点 {skipped_clicks} 次）"
        )
        return False

    def confirm_selected_character_closed(self, context="角色选择", timeout=8):
        """确认角色选择，并等待角色选择页关闭。

        补点规则与 confirm_selected_character 保持一致：只有本帧仍识别到角色页时
        才补点，点击前重新截图复核，且两次点击间隔不小于
        ISLAND_CHARACTER_CONFIRM_RETRY_WAIT（需大于云手机的页面转场时间），
        避免上一次点击已经生效、页面正在切换时把确认按钮点到下一页同位置的按钮上。

        Args:
            context (str): 操作上下文描述。
            timeout (int): 等待超时时间（秒）。

        Returns:
            bool: 角色选择页是否成功关闭。
        """
        if not self.click_selected_character_confirm(context=context):
            return False

        retry_timer = Timer(read_run_param(
            self.config, 'UiWait_IslandCharacterConfirmRetryWait',
            ISLAND_CHARACTER_CONFIRM_RETRY_WAIT, 1, 60)).start()
        for _ in self.loop(timeout=timeout, skip_first=False):
            if not self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                return True
            if not retry_timer.reached():
                continue
            retry_timer.reset()
            # 点击前基于最新截图复核，避免用旧画面点击已经切换过去的页面
            if not self.is_character_page_visible():
                if not self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                    return True
                continue
            self.device.click(SELECT_UI_CONFIRM_SAFE)

        logger.warning(f"[岛屿] {context}确认后仍停留在角色选择页")
        return False

    def click_selected_character_confirm(self, context="角色选择", timeout=5):
        """等待角色确认按钮出现并点击安全段。

        点击前重新截取一帧复核，并只点击确认按钮右侧安全段（与选餐页确认按钮等
        其它页面按钮不重叠），避免云手机转场较慢时误点到下一页同位置的按钮。

        Args:
            context (str): 操作上下文描述。
            timeout (int): 等待超时时间（秒）。

        Returns:
            bool: 是否成功点击确认。
        """
        self.interval_clear([SELECT_UI_CONFIRM])
        for _ in self.loop(timeout=timeout, skip_first=False):
            if not self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                return True
            # threshold 与原 appear_then_click(threshold=30) 保持一致，
            # 避免把“按钮可见但颜色有偏差”的机型挡在门外
            if not self.appear(SELECT_UI_CONFIRM, threshold=30):
                continue
            if not self.is_character_page_visible():
                if not self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
                    return True
                continue
            self.device.click(SELECT_UI_CONFIRM_SAFE)
            return True

        if self.appear(ISLAND_SELECT_CHARACTER_CHECK, offset=1):
            logger.warning(f"[岛屿] {context}确认按钮未出现")
            return False
        return True

    def post_list_is_empty(self, post):
        """在巡检前用连续两帧列表画面确认目标空岗。

        调用方须先关闭详情，当前帧应为关闭操作取得的最新列表截图。
        滑动后的首次预检最多检查四帧，等待回弹稳定；其余预检只复核空岗候选。
        只省略领取巡检，后续空岗排产仍使用正常的 ``post_open``。

        Args:
            post (Button): 目标岗位，类别标题用于本帧滚动定位。

        Returns:
            bool: 两帧均确认同一位置的完整空岗。

        Pages:
            in: page_island_postmanage
            out: page_island_postmanage
        """
        if not isinstance(post, Button):
            return False
        if (not getattr(self, '_post_list_recently_scrolled', False)
                and (not self.ui_page_appear(page_island_postmanage) or self.is_post_detail_visible())):
            return False
        if not self.post_locate(post):
            return False
        recently_scrolled = getattr(self, '_post_list_recently_scrolled', False)
        self._post_list_recently_scrolled = False

        def locate_empty():
            if not self.ui_page_appear(page_island_postmanage) or self.is_post_detail_visible():
                return None
            # match 会修改 button 的偏移，仅使用本次标题匹配成功后的坐标。
            if not match_post_title(self.device.image, post):
                return None
            if not is_post_title_confirmed(self.device.image, post):
                return None
            position = tuple(post.button)
            if is_empty_post_slot(self.device.image, position):
                return position
            return None

        previous = None
        for frame in range(4 if recently_scrolled else 2):
            if frame:
                self.device.screenshot()
            position = locate_empty()
            if position is not None and previous is not None:
                if all(abs(a - b) <= 2 for a, b in zip(previous, position)):
                    suffix = f"（滑动后第 {frame + 1} 帧）" if recently_scrolled else ""
                    logger.info(f"[岛屿] {post}: 列表确认空岗，跳过领取巡检{suffix}")
                    return True
            if position is None and not recently_scrolled:
                return False
            # 不合格帧打断连续确认；回弹后的新位置成为下一帧的比较基准。
            previous = position
        if recently_scrolled:
            logger.info(f"[岛屿] {post}: 滑动后四帧未确认稳定空岗，继续详情巡检")
        return False

    def post_locate(self, post):
        """从当前画面定位完整岗位；仅滑动列表，不打开或收取岗位。

        Pages:
            in: page_island_postmanage，已关闭岗位详情。
            out: page_island_postmanage，目标岗位完整可见。
        """
        return self._locate_post(post, open_post=False)

    def post_open(self, post):
        """按当前帧定位并打开岗位；锁定返回 False，定位失败交上层恢复。"""
        return self._locate_post(post, open_post=True)

    def _locate_post(self, post, *, open_post):
        """可见目标优先，按当帧标题补滑；方向未知或搜索失败才归顶重找。"""
        phase, steps, retries, nudges = 'nearby', 0, 0, 0
        previous = None
        clicked = False
        move_timer = Timer(0.4)
        click_timer = Timer(2)
        for image in self.loop(timeout=90, skip_first=not open_post):
            # 上次收取的奖励弹窗可能迟到，关闭后重新确认列表和岗位位置。
            if self.appear(ISLAND_GET, offset=1):
                if self.appear(ISLAND_GET, offset=1, interval=1):
                    self.device.click(ISLAND_POST_SAFE_AREA)
                previous = None
                move_timer.reset()
                continue
            if self.is_post_detail_visible():
                if open_post and clicked:
                    return True
                if open_post:
                    # 旧详情不能证明本次目标已打开，先关闭再定位指定岗位。
                    self.post_close()
                previous = None
                continue
            if not self.ui_page_appear(page_island_postmanage):
                previous = None
                continue
            # 滑动停止后仍可能回弹；短暂观察窗口中持续截图，不拿旧位置操作。
            if not move_timer.reached():
                continue
            # 导航候选只负责打开详情；能否直接跳过空岗仍由预检严格确认。
            if match_post_title(image, post, strict=False):
                position = tuple(post.button)
                cx = (position[0] + position[2]) / 2
                cy = (position[1] + position[3]) / 2
                if (190 <= cx - 45 and cx + 45 <= 1225
                        and 115 <= cy - 45 and cy + 45 <= POST_LIST_VISIBLE_BOTTOM):
                    if getattr(self, '_post_list_recently_scrolled', False):
                        stable = previous is not None and all(abs(a - b) <= 2 for a, b in zip(previous, position))
                        previous = position
                        if not stable:
                            continue
                    if not open_post:
                        return True
                    if TEMPLATE_POST_LOCK.match(crop(image, position), similarity=0.85):
                        return False
                    if click_timer.reached():
                        self.device.click(post)
                        clicked = True
                        click_timer.reset()
                    continue
                previous = None
                if nudges < POST_EDGE_NUDGE_LIMIT:
                    # 只按当前完整标题给出的卡片位置纠偏，不使用匹配失败留下的偏移。
                    if cy + 45 > POST_LIST_VISIBLE_BOTTOM:
                        self.post_manage_up_swipe(min(ISLAND_POST_SWIPE_STEP, int(
                            cy + 45 - POST_LIST_VISIBLE_BOTTOM + POST_EDGE_NUDGE_MARGIN)))
                    elif cy - 45 < 115:
                        self.post_manage_down_swipe(min(ISLAND_POST_SWIPE_STEP, int(
                            115 - (cy - 45) + POST_EDGE_NUDGE_MARGIN)))
                    else:
                        raise GameStuckError(f'岗位位置超出列表横向范围: {post}')
                    nudges += 1
                    move_timer.reset()
                    continue
                raise GameStuckError(f'岗位边缘补滑后仍不可完整点击: {post}')
            previous = None
            if phase == 'nearby':
                direction = post_scroll_direction(image, post, server=self.config.SERVER)
                if direction and steps < ISLAND_POST_SWIPE_SEARCH_MAX:
                    if direction > 0:
                        self.post_manage_up_swipe(ISLAND_POST_SWIPE_STEP)
                    else:
                        self.post_manage_down_swipe(ISLAND_POST_SWIPE_STEP)
                    steps += 1
                    move_timer.reset()
                    continue
                logger.info(f'[岛屿] {post} 当前区域未定位，回顶部有界搜索')
                phase, steps = 'top', 0
            if phase == 'top':
                if match_post_title(image, ISLAND_FARM_POST1, strict=False):
                    phase, steps = 'search', 0
                    continue
                if steps < ISLAND_POST_SWIPE_TO_TOP_MAX:
                    self.post_manage_down_swipe(ISLAND_POST_SWIPE_DISTANCE)
                    steps += 1
                    move_timer.reset()
                    continue
            elif phase == 'search' and steps < ISLAND_POST_SWIPE_SEARCH_MAX:
                self.post_manage_up_swipe(ISLAND_POST_SWIPE_STEP)
                steps += 1
                move_timer.reset()
                continue
            # 保留原有有限的整页恢复；正常可见/相邻岗位不会走到这里。
            if retries >= getattr(self, 'post_open_full_retry_limit', 2):
                raise GameStuckError(f'岗位按钮 {post} 完整重试后仍未识别')
            retries += 1
            logger.warning(f'[岛屿] {post} 定位失败，重新进入岗位管理页 ({retries})')
            self.post_close()
            self.goto_postmanage()
            self.post_manage_mode(POST_MANAGE_PRODUCTION)
            phase, steps, nudges = 'nearby', 0, 0
            clicked = False
        raise GameStuckError(f'岗位定位或打开详情超时: {post}')

    def post_manage_up_swipe(self, distance):
        """在岗位列表中向上滑动指定距离。

        滑动放慢到 0.4-0.6 秒：默认 0.1-0.2 秒的快滑在低端机低帧率下会被压缩进
        一两帧，游戏侧实际滚动缩水，多滑也停在原地（老机型滑不到列表底部）。

        Args:
            distance (int): 滑动距离像素。
        """
        self.device.swipe_vector(
            vector=(0, -distance), box=(688, 69, 725, 656), name="PostUpSwipe", duration=(0.4, 0.6))
        self.device.click(POST_MANAGE_SWIPE_STOP, control_check=False)
        self._post_list_recently_scrolled = True

    def post_manage_down_swipe(self, distance):
        """在岗位列表中向下滑动指定距离。

        滑动节奏与 [post_manage_up_swipe](up) 保持一致，原因同上。

        Args:
            distance (int): 滑动距离像素。
        """
        self.device.swipe_vector(
            vector=(0, distance), box=(688, 69, 725, 656), name="PostDownSwipe", duration=(0.4, 0.6))
        self.device.click(POST_MANAGE_SWIPE_STOP, control_check=False)
        self._post_list_recently_scrolled = True

    def post_manage_swipe_to_top(self, max_swipes=None):
        """向下补滑，直到岗位列表回到顶部（农田/牧场岗位所在的第一行可见）。

        岗位列表的定位不能只靠固定次数：模拟器/云手机上一次滑动实际滚动的距离
        会明显小于期望值，固定 2 次 450 常常停在中途，后续 post_open 就找不到
        岗位按钮（例如牧场磨坊流程）。这里改为“滑动→检测列表首行→继续补滑”的
        闭环，向下滑动会被列表顶部截断，因此不会滑过头。

        Args:
            max_swipes (int, optional): 最大补滑次数，默认 ISLAND_POST_SWIPE_TO_TOP_MAX。

        Returns:
            bool: 列表是否已回到顶部。
        """
        max_swipes = max_swipes or ISLAND_POST_SWIPE_TO_TOP_MAX
        for i in range(max_swipes + 1):
            # 每轮重新截图：滑动后必须用最新画面判断是否已到顶部，
            # 否则会拿滑动前的旧帧判断，导致多滑或漏判
            self.device.screenshot()
            if self.appear(ISLAND_FARM_POST1, offset=100):
                return True
            # 岗位管理页会停留在上次使用的页签。经营任务结束后再进入时停在经营页签，
            # 列表里没有农田行，怎么滑都到不了“顶部”；先切回生产页签再判断
            if i == 0 and (self.appear(POST_MANAGE_BUSINESS)
                           or self.appear(ISLAND_GATHER_COLLECT_CHECK, offset=30)):
                logger.info("[岛屿] 岗位管理页不在生产页签，先切回生产页签")
                self.post_manage_mode(POST_MANAGE_PRODUCTION)
                self.device.screenshot()
                if self.appear(ISLAND_FARM_POST1, offset=100):
                    return True
            if i == max_swipes:
                break
            self.post_manage_down_swipe(ISLAND_POST_SWIPE_DISTANCE)
            self.device.sleep(0.3)
        logger.warning(f"[岛屿] 岗位列表回顶部失败（已补滑 {max_swipes} 次），岗位定位可能不准")
        return False

    def post_manage_swipe(self, count):
        """按指定步数在岗位列表中执行定位滑动。

        Args:
            count (int): 滑动步数。
        """
        if count >= 2:
            # 先回到列表顶部再按固定步数下滑，避免从上一次遗留的滚动位置出发
            # 导致滑动距离不够或过头
            self.post_manage_swipe_to_top()
            for _ in range(count):
                self.post_manage_up_swipe(ISLAND_POST_SWIPE_STEP)
        elif count == 1:
            if self.appear(ISLAND_FARM_POST1, offset=100):
                for _ in range(count):
                    self.post_manage_up_swipe(ISLAND_POST_SWIPE_STEP)
            else:
                self.post_manage_swipe_to_top()
                for _ in range(count):
                    self.post_manage_up_swipe(ISLAND_POST_SWIPE_STEP)
        elif count == 0:
            self.post_manage_swipe_to_top()

    def post_manage_swipe_until_appear(self, post, min_swipes=1, max_swipes=None, offset=300):
        """向下补滑，直到目标岗位按钮出现。

        先按原有调参滑动 min_swipes 次，之后每次滑动都检测目标岗位；模拟器/云手机
        上一次滑动实际滚动的距离不够时，会自动继续补滑，避免岗位按钮停在画面外。

        Args:
            post (Button): 目标岗位按钮。
            min_swipes (int): 至少滑动的次数，保留原有调参位置。
            max_swipes (int): 最大滑动次数，默认 ISLAND_POST_SWIPE_SEARCH_MAX。
            offset (int): 岗位按钮模板匹配的搜索偏移。

        Returns:
            bool: 补滑后是否识别到目标岗位按钮。
        """
        max_swipes = max(max_swipes or ISLAND_POST_SWIPE_SEARCH_MAX, min_swipes)
        for i in range(max_swipes + 1):
            # 同上：滑动后用最新截图判断目标岗位是否出现
            self.device.screenshot()
            if i >= min_swipes and self.appear(post, offset=offset):
                return True
            if i == max_swipes:
                break
            self.post_manage_up_swipe(ISLAND_POST_SWIPE_STEP)
            self.device.sleep(0.3)
        return False

    def island_up(self, hold_time):
        """在岛屿场景中按住向上移动摇杆。

        Args:
            hold_time (int): 按住移动的时间（毫秒）。
        """
        p1 = (218, 507)
        p2 = (218, 441)
        self.device.island_swipe_hold(p1, p2, hold_time)

    def island_down(self, hold_time):
        """在岛屿场景中按住向下移动摇杆。

        Args:
            hold_time (int): 按住移动的时间（毫秒）。
        """
        p1 = (218, 507)
        p2 = (218, 572)
        self.device.island_swipe_hold(p1, p2, hold_time)

    def island_right(self, hold_time):
        """在岛屿场景中按住向右移动摇杆。

        Args:
            hold_time (int): 按住移动的时间（毫秒）。
        """
        p1 = (218, 507)
        p2 = (282, 507)
        self.device.island_swipe_hold(p1, p2, hold_time)

    def island_left(self, hold_time):
        """在岛屿场景中按住向左移动摇杆。

        Args:
            hold_time (int): 按住移动的时间（毫秒）。
        """
        p1 = (218, 507)
        p2 = (152, 507)
        self.device.island_swipe_hold(p1, p2, hold_time)

    def island_move(self, direction, hold_time):
        """按方向按住岛屿移动摇杆。

        Args:
            direction (str): 'up' / 'down' / 'left' / 'right'。
            hold_time (int): 按住移动的时间（毫秒）。
        """
        actions = {
            'up': self.island_up,
            'down': self.island_down,
            'left': self.island_left,
            'right': self.island_right,
        }
        actions[direction](hold_time)

    def island_walk_rule(self, route):
        """读取某条路线的规则（岛屿计划全局配置，跨任务生效）。

        Args:
            route (str): 路线名，对应 `IslandPlan.IslandWalk.<路线名>`。

        Returns:
            str: 用户在岛屿计划里填写的规则字符串；未配置时返回空串。
        """
        return self.config.cross_get(f'IslandPlan.IslandWalk.{route}', default='') or ''

    def island_walk_enabled(self, route):
        """该路线是否勾选了走位校验。

        Args:
            route (str): 路线名。

        Returns:
            bool: 勾选了 `IslandPlan.IslandWalk.<路线名>Enable` 时返回 True。
        """
        return bool(self.config.cross_get(f'IslandPlan.IslandWalk.{route}Enable', default=False))

    def island_walk_steps(self, route):
        """返回本次实际执行的走位步骤。

        优先使用岛屿计划全局配置里的规则字符串（所有控制方式都生效）；
        未填写或解析失败时回退到代码默认值。

        Args:
            route (str): 路线名，见 `module/island/island_walk.py`。

        Returns:
            tuple: `((方向, 毫秒), ...)`。
        """
        steps = ISLAND_WALK_ROUTES[route]
        raw = str(self.island_walk_rule(route)).strip()
        if not raw:
            return steps
        parsed = parse_walk_rule(raw)
        if parsed is None:
            logger.warning(f'[岛屿-走位] 规则 {route}={raw!r} 解析失败，本次使用代码默认值')
            return steps
        logger.attr('岛屿走位', f'{route}: {format_walk_rule(parsed)}')
        return parsed

    def island_walk_durations(self, route):
        """返回该路线所有走位步骤的时长（毫秒，跳过固定动作）。

        Args:
            route (str): 路线名。

        Returns:
            list[int]: 按执行顺序排列的毫秒时长。
        """
        return [hold for direction, hold in self.island_walk_steps(route)
                if direction not in ISLAND_WALK_ACTIONS]

    def island_walk_switch_restaurant(self):
        """规则里 `switch` 步骤：点击按钮切换到啾咖啡餐厅并等待切换完成。

        切换前后都可能出现 `ISLAND_CHECK`，不能把门外当作完成。
        同时确认门图标、完整文字与原色，排除下方“前往基地”；真实点击入店后，
        入口仍可见时限频补点，使用店内「前往港口」持续确认到达。

        Pages:
            page_island
        """
        stable = Timer(1, count=2)
        retry = Timer(3)
        for button in (ISLAND_JUU_CAFE_ENTER, ISLAND_ENTER_JUU_COFFEE):
            self.interval_clear(button)
        for _ in self.loop(timeout=ISLAND_SWITCH_TIMEOUT, skip_first=False):
            if self.match_template_color(ISLAND_JUU_COFFEE_GOTO_PORT, offset=(20, 20), similarity=0.9):
                stable.start()
                if stable.reached():
                    return
                continue
            stable.clear()
            if not retry.reached():
                continue
            for button in (ISLAND_JUU_CAFE_ENTER, ISLAND_ENTER_JUU_COFFEE):
                if self.match_template_color(button, offset=(20, 20), similarity=0.9):
                    if self.appear_then_click(button, offset=(20, 20), similarity=0.9):
                        retry.reset()
                        break
        raise GameStuckError('切换啾咖啡餐厅超时，停止后续岛屿走位')

    def island_walk_action(self, action):
        """执行规则里的固定动作步骤。

        Args:
            action (str): `jump`（点跳跃按钮）或 `switch`（切换啾咖啡餐厅）。

        Raises:
            ScriptError: 未知动作。
        """
        if action == 'jump':
            self.device.click(ISLAND_JUMP)
        elif action == 'switch':
            self.island_walk_switch_restaurant()
        else:
            raise ScriptError(f'未知的走位动作: {action}')

    def island_walk_route(self, route):
        """按路线依次走位；`jump` / `switch` 等动作步骤不占时长。

        Args:
            route (str): 路线名，见 `module/island/island_walk.py`。

        Pages:
            page_island
        """
        for direction, hold_time in self.island_walk_steps(route):
            if direction in ISLAND_WALK_ACTIONS:
                self.island_walk_action(direction)
                continue
            self.island_move(direction, hold_time)

    def island_walk_composite_durations(self, route, count):
        """复合路线（中间夹着拾取检测等固定操作）按位置取时长。

        这类路线的方向和中间操作都由代码固定，配置只提供每一步的时长；
        个数对不上时回退代码默认值并告警，避免取到不存在的下标。

        Args:
            route (str): 路线名。
            count (int): 代码需要的走位步数。

        Returns:
            list[int]: 长度等于 count 的毫秒时长列表。
        """
        configured = [(direction, hold) for direction, hold in self.island_walk_steps(route)
                      if direction not in ISLAND_WALK_ACTIONS]
        default = [(direction, hold) for direction, hold in ISLAND_WALK_ROUTES[route]
                   if direction not in ISLAND_WALK_ACTIONS]
        if len(configured) != count or [direction for direction, _ in configured] != [
                direction for direction, _ in default]:
            logger.warning(
                f'[岛屿-走位] {route} 的步数或方向与固定补滑路线不一致，'
                '本次使用代码默认值'
            )
            return [hold for _, hold in default]
        return [hold for _, hold in configured]

    def set_buy_number(self, target):
        """设置购买弹窗中的目标购买数量。

        Args:
            target (int): 目标购买数量。
        """
        increment = target - 1
        add_ten_clicks = increment // 10
        add_one_clicks = increment % 10
        add_ten_buttons = (ADD_TEN_A, ADD_TEN_B, ADD_TEN_C)
        for index in range(add_ten_clicks):
            self.device.click(add_ten_buttons[index % len(add_ten_buttons)])

        add_one_buttons = (ADD_ONE_A, ADD_ONE_B, ADD_ONE_C)
        for index in range(add_one_clicks):
            self.device.click(add_one_buttons[index % len(add_one_buttons)])

    def switch_shop_tab(self, tab_check, tab_button, shop_check=None):
        """切换岛屿商店内的页签。

        Args:
            tab_check (Button): 目标页签激活状态的判定按钮。
            tab_button (Button): 目标页签的点击按钮。
            shop_check (Button, optional): 商店就绪标识。

        Returns:
            bool: 切换成功返回 True，超时返回 False。
        """
        click_count = 0
        ready = Timer(0.3, count=2)
        self.interval_clear([tab_button])
        for _ in self.loop(timeout=8, skip_first=False):
            if self.appear(tab_check, offset=1, threshold=30):
                if click_count:
                    logger.info(f"[岛屿] 商店页签检测成功: {tab_check}，点击 {click_count} 次")
                return True
            # 转场时页签可能先画出来，再挂上点击事件；连续确认商店及入口后才操作。
            if ((shop_check is None or self.appear(shop_check, offset=1))
                    and self.appear(tab_button, threshold=30)):
                ready.start()
                if not ready.reached():
                    continue
                if not self.appear_then_click(tab_button, interval=2, threshold=30):
                    continue
                click_count += 1
                logger.info(f"[岛屿] 商店页签检测失败，点击页签: {tab_button} -> {tab_check}，第 {click_count} 次")
                continue
            ready.clear()

        logger.warning(f"[岛屿] 切换商店页签超时: tab={tab_button}, check={tab_check}, clicked={click_count}")
        return False

    def buy_shop_item(self, item_button, quantity, shop_check, item_name=None,
                      tab_check=None, tab_button=None):
        """购买岛屿商店商品，适用于种子、鱼苗等同构购买弹窗。

        Args:
            item_button (Button): 商品图标按钮。
            quantity (int): 购买数量。
            shop_check (Button): 商店界面判定按钮。
            item_name (str, optional): 商品名称。默认为 None。
            tab_check (Button, optional): 所属页签激活判定按钮。默认为 None。
            tab_button (Button, optional): 所属页签点击按钮。默认为 None。

        Returns:
            bool: 购买成功返回 True，失败或超时返回 False。
                岛币不足等原因导致点击购买后弹窗仍不关闭时，会先关闭弹窗再返回 False。
        """
        quantity = max(1, int(quantity))
        if tab_check is not None and tab_button is not None:
            if not self.switch_shop_tab(tab_check, tab_button, shop_check=shop_check):
                return False

        if item_name:
            logger.info(f"[岛屿] 购买 {self._item_cn(item_name)} x{quantity}")

        name_timer = Timer(1.2)
        for _ in self.loop(timeout=10, skip_first=False):
            # 使用模板检测（offset=(1,1)）判断购买弹窗是否打开，
            # 不能退化为颜色检测，避免商店 3D 背景像素恰好匹配导致误判
            if self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
                break
            # 尚无旧图标的季节种子按官方商品全名定位；不借用其他种子的坐标。
            if isinstance(item_button, int):
                from module.island.data import DIC_ISLAND_SHOP_ITEM_TO_RECIPE
                from module.island.shop_selector import _find_shop_card
                recipe_id = DIC_ISLAND_SHOP_ITEM_TO_RECIPE.get(item_button)
                if recipe_id is None:
                    return False
                if self.appear(shop_check, offset=(1, 1)) and name_timer.reached():
                    card = _find_shop_card(self, recipe_id)
                    if card is not None:
                        self.device.click(card)
                        name_timer.reset()
                continue
            # 按图标搜索整页定位商品；商品未解锁或不在列表时不会误点其他格子，超时后放弃购买
            if self.appear(
                    item_button,
                    offset=ISLAND_SHOP_ITEM_SEARCH_OFFSET,
                    similarity=ISLAND_SHOP_ITEM_SIMILARITY,
                    interval=1.2,
            ) and shop_item_color_matches(item_button, self.device.image):
                self.device.click(item_button)
                continue
        else:
            logger.warning(f"[岛屿] 打开购买弹窗超时（商店中未找到该商品，可能未解锁）: {item_name or item_button}")
            return False

        if self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
            self.set_buy_number(quantity)

        return self.confirm_island_shop_purchase(
            shop_check, item_name or item_button, cancel_unaffordable=True)

    def handle_island_shop_reward_popup(self):
        """本帧购买成功弹窗仍可见时，按共享冷却关闭一次。"""
        if self.appear(ISLAND_SHOP_GET, offset=(1, 1), interval=2):
            self.device.click(ISLAND_SHOP_CONFIRM)
            return True
        return False

    def confirm_island_shop_purchase(self, shop_check, context, cancel_unaffordable=False):
        """确认付款、关闭成功弹窗，并正向确认已返回商店。

        Args:
            shop_check: 对应商店或磨坊的页面特征。
            context: 用于日志的商品说明。
            cancel_unaffordable: 种子和鱼苗补货只确认付款一次，三秒仍停在数量页则关闭；
                磨坊加工保持原有受冷却保护的补点流程。

        Pages:
            in: 岛屿商店购买或磨坊加工数量弹窗
            out: 对应商店/磨坊页
        """
        success_seen = False
        payment_clicked = False
        purchase_failed = False
        confirm_timer = Timer(3, count=6)
        close_timer = Timer(1)
        returned = Timer(0.5, count=2)
        for _ in self.loop(timeout=15, skip_first=False):
            # 成功弹窗优先于背景商店和共用确认按钮；冷却期间也必须继续截图。
            if self.appear(ISLAND_SHOP_GET, offset=(1, 1)):
                success_seen = True
                self.handle_island_shop_reward_popup()
                returned.clear()
                continue
            if self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
                # 种苗补货失败时数量会被游戏重置，不能再次确认而误买另一份数量。
                if (cancel_unaffordable and not success_seen and payment_clicked
                        and not purchase_failed and confirm_timer.reached()):
                    purchase_failed = True
                    logger.warning(f"[岛屿] 点击购买后弹窗仍未关闭，可能开发资金不足，放弃购买: {context}")
                if purchase_failed:
                    if close_timer.reached():
                        self.device.click(ISLAND_SHOPPING_CLOSE)
                        close_timer.reset()
                # 已正向看到成功框后，数量页即使暂时重绘也不能再次付款。
                elif (not success_seen and (not cancel_unaffordable or not payment_clicked)
                        and self.appear_then_click(ISLAND_SHOP_CONFIRM, interval=2)):
                    if not payment_clicked:
                        self.interval_clear(ISLAND_SHOP_GET)
                        confirm_timer.start()
                    payment_clicked = True
                returned.clear()
                continue
            # 截图通道可能没有采到短暂的成功框；已实际确认付款后，仍以连续
            # 新帧的商店状态确认恢复，不能把按钮或弹窗消失单独当作成功。
            if (success_seen or payment_clicked) and self.appear(shop_check, offset=1):
                returned.start()
                if returned.reached():
                    return not purchase_failed
                continue
            returned.clear()
        logger.warning(f"[岛屿] 确认购买并返回商店超时: {context}")
        return False

    def goto_shop_from_select_product(self, shop_check, tab_check=None, tab_button=None):
        """从岗位产品选择页跳转到补充材料的商店页签。

        Args:
            shop_check (Button): 商店界面判定按钮。
            tab_check (Button, optional): 目标页签激活判定按钮。默认为 None。
            tab_button (Button, optional): 目标页签点击按钮。默认为 None。

        Returns:
            bool: 跳转成功返回 True，超时返回 False。
        """
        self.interval_clear([ISLAND_SELECT_GOTO_BUY_SEED, ISLAND_SELECT_SEED])
        if tab_button is not None:
            self.interval_clear(tab_button)
        tab_click_count = 0
        shop_ready = Timer(0.3, count=2)
        for _ in self.loop(timeout=20, skip_first=False):
            in_select_product = self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1)
            in_shop = self.appear(shop_check)
            in_tab = tab_check is not None and self.appear(tab_check, threshold=30)
            goto_buy = self.appear(ISLAND_SELECT_GOTO_BUY_SEED)

            if not in_select_product and in_shop and tab_check is not None and in_tab:
                if tab_click_count:
                    logger.info(f"[岛屿] 补货商店页签检测成功: {tab_check}，点击 {tab_click_count} 次")
                return True
            if not in_select_product and tab_button is not None and in_shop:
                shop_ready.start()
                if not shop_ready.reached():
                    continue
                if not self.appear_then_click(tab_button, threshold=30, interval=2):
                    continue
                tab_click_count += 1
                logger.info(
                    f"[岛屿] 补货商店页签检测失败，点击页签: {tab_button} -> {tab_check}，第 {tab_click_count} 次"
                )
                continue
            if not in_select_product and tab_check is None and in_shop:
                return True
            shop_ready.clear()

            if goto_buy:
                self.appear_then_click(ISLAND_SELECT_GOTO_BUY_SEED, interval=2)
                continue

            if in_select_product:
                # 材料卡片随选品变化，不能拿某一种种子图标判断所有种苗；岗位
                # 选品页已确认时才按固定卡片位置打开提示，下一帧检测真正购买入口。
                seed_timer = self.get_interval_timer(ISLAND_SELECT_SEED, interval=2, renew=True)
                if seed_timer.reached():
                    self.device.click(ISLAND_SELECT_SEED)
                    seed_timer.reset()
                continue

        logger.warning("[岛屿] 从岗位产物选择页进入补货商店超时")
        return False

    @staticmethod
    def normalize_select_product_material_text(result):
        """规范化岗位产品选择页材料 OCR 文本，修复易混淆字符。

        Args:
            result (str | list): OCR 识别结果文本。

        Returns:
            str: 规范化后的字符串。
        """
        return str(result).replace('I', '1').replace('D', '0').replace('S', '5').replace('B', '8')

    @staticmethod
    def parse_select_product_material_required(counter_text):
        """解析材料计数文本中斜杠右侧的当前派遣总需求数。

        Args:
            counter_text (str): 规范化后的材料文本（如 "35/9" 或 "110/(2+6)"）。

        Returns:
            int: 需求数之和；没有斜杠或没有数字时返回 0，表示未知。
        """
        if '/' not in counter_text:
            return 0
        required_text = counter_text.split('/', 1)[1]
        return sum(int(number) for number in re.findall(r'\d+', required_text))

    @staticmethod
    def parse_select_product_material_counter(counter_text):
        """严格读取完整的库存/需求；括号及加项仅允许出现在需求侧。

        Returns:
            tuple[int, int] | None: 明确的库存与总需求；缺分隔符、残缺表达式
                或需求不为正数时返回 None，不能从连在一起的数字猜测库存。
        """
        text = Island.normalize_select_product_material_text(counter_text)
        matched = re.fullmatch(
            r'\s*([0-9]+)\s*/\s*(?:([0-9]+(?:\s*\+\s*[0-9]+)*)'
            r'|\(\s*([0-9]+(?:\s*\+\s*[0-9]+)*)\s*\))\s*', text)
        if matched is None:
            return None
        required = sum(int(number) for number in re.findall(r'[0-9]+', matched[2] or matched[3]))
        return (int(matched[1]), required) if required > 0 else None

    @staticmethod
    def plan_select_product_material(current, target, page_required, failed_quantity=None):
        """根据库存、目标库存和此前购买失败的数量，决定材料是否补货。

        补到 target 只是尽力而为：一旦这个数量买不起，库存已够页面显示的单次派遣
        需求（page_required）时直接派遣；不够时只补差到单次需求，比失败数量还少才尝试。

        Args:
            current (int): 当前库存。
            target (int): 目标库存（如种子的 seed_number）。
            page_required (int): 页面显示的单次派遣需求，0 表示未识别。
            failed_quantity (int, optional): 本次任务中已购买失败的最小数量。默认为 None。

        Returns:
            tuple[str, int]: (MATERIAL_READY | 'buy' | MATERIAL_INSUFFICIENT, 购买数量)。
        """
        if current >= target:
            return MATERIAL_READY, 0
        if failed_quantity is None or target - current < failed_quantity:
            return 'buy', target - current
        if page_required <= 0:
            # 需求数没识别到：有库存就交给确认派遣按钮判断，没有库存只能跳过
            return (MATERIAL_READY, 0) if current > 0 else (MATERIAL_INSUFFICIENT, 0)
        if current >= page_required:
            return MATERIAL_READY, 0
        if page_required - current < failed_quantity:
            return 'buy', page_required - current
        return MATERIAL_INSUFFICIENT, 0

    def ocr_select_product_material_detail(self, expected_quantity=None):
        """从完整材料标签读取库存及总需求；不明确时返回未知。

        Args:
            expected_quantity (int, optional): 保留补货调用接口；目标数量不作为
                OCR 数字拆分或补全的依据，现有库存也可以高于补货目标。

        Returns:
            tuple[int | None, str]: 当前库存和完整计数文本；未知库存为 None。
        """
        from module.island.material_counter import read_material_counter_text

        counter = self.normalize_select_product_material_text(
            read_material_counter_text(self.device.image))
        parsed = self.parse_select_product_material_counter(counter)
        if parsed is None:
            logger.warning(f'[岛屿] 材料计数不完整，保留未知: {counter!r}')
            return None, counter
        return parsed[0], counter

    def ocr_select_product_material(self, expected_quantity=None):
        """读取岗位产品选择页中当前种子、鱼苗或饲料数量。

        Args:
            expected_quantity (int, optional): 期望数量，用于辅助校验。默认为 None。

        Returns:
            int | None: 当前材料库存数量，未明确识别时为 None。
        """
        current, _ = self.ocr_select_product_material_detail(expected_quantity=expected_quantity)
        return current

    def ocr_select_product_material_counter(self):
        """读取岗位产品选择页材料数量，返回当前库存和页面显示需求。

        Returns:
            tuple[int | None, int]: (当前库存数量, 总需求数量)。
        """
        current, result = self.ocr_select_product_material_detail()
        parsed = self.parse_select_product_material_counter(result)
        if parsed is None or current != parsed[0]:
            logger.warning(f"[岛屿] 岗位委派页材料数量识别失败: {result}")
            return None, 0
        return current, parsed[1]

    def back_to_select_product_after_shop(self, back_button=ISLAND_BACK):
        """从补货商店返回岗位产品选择页。

        Args:
            back_button (Button, optional): 返回按钮。默认为 ISLAND_BACK。

        Returns:
            bool: 返回成功为 True，超时为 False。
        """
        self.interval_clear([back_button])
        close_timer = Timer(1)
        for _ in self.loop(timeout=15, skip_first=False):
            if self.appear(ISLAND_SHOP_GET, offset=(1, 1)):
                self.handle_island_shop_reward_popup()
                continue
            if self.appear(ISLAND_SHOPPING_CHECK, offset=(1, 1)):
                if close_timer.reached():
                    self.device.click(ISLAND_SHOPPING_CLOSE)
                    close_timer.reset()
                continue
            if self.appear(ISLAND_SELECT_PRODUCT_CHECK, offset=1):
                return True
            if self.appear(ISLAND_POST_CHECK, offset=1) or self.appear(ISLAND_POST_VACANT_CHECK, offset=1):
                return True
            if self.appear_then_click(back_button, offset=(20, 20), interval=1):
                continue

        logger.warning("[岛屿] 从补货商店返回岗位产物选择页超时")
        return False

    def ensure_select_product_material(self, item_button, required_quantity, shop_check,
                                       item_name=None, tab_check=None, tab_button=None, material_id=None):
        """在岗位产品选择页读取当前材料数量，不足时进入对应商店补买。

        Args:
            item_button (Button): 商店中商品图标按钮。
            required_quantity (int): 所需材料数量。
            shop_check (Button): 商店界面判定按钮。
            item_name (str, optional): 商品名称。默认为 None。
            tab_check (Button, optional): 商店页签判定按钮。默认为 None。
            tab_button (Button, optional): 商店页签点击按钮。默认为 None。

        Returns:
            str: MATERIAL_READY 表示可直接确认派遣；MATERIAL_RESTOCKED 表示离开过产品选择页，
                调用方需要重新选择产品；MATERIAL_INSUFFICIENT 表示数量未确认或补货仍不足。
                _round_material_unconfirmed 标记识别失败，供调用方在原循环内有限复读。
        """
        self._round_material_unconfirmed = False
        required_quantity = max(1, int(required_quantity))
        current_quantity, counter_text = self.ocr_select_product_material_detail(expected_quantity=required_quantity)
        ledger = getattr(self, 'island_round', None)
        parsed = self.parse_select_product_material_counter(counter_text)
        if parsed is None or current_quantity != parsed[0]:
            self._round_material_unconfirmed = True
            if ledger is not None:
                if material_id is None:
                    raise ValueError('本轮种苗补充必须指定材料编号')
                ledger.observe(material_id, None)
            logger.warning(f'[岛屿] 种苗数量未明确识别：{counter_text!r} '
                           f'(库存候选 {current_quantity})，跳过补货和派遣')
            return MATERIAL_INSUFFICIENT
        page_required = parsed[1]
        if ledger is not None:
            if material_id is None:
                raise ValueError('本轮种苗补充必须指定材料编号')
            ledger.observe(material_id, current_quantity)
            self._round_material_receipt = {'item_id': material_id}
        display_name = item_name or getattr(item_button, 'name', '材料')
        cn_name = self._item_cn(display_name)
        logger.info(f"[岛屿] {cn_name}页面材料: {counter_text}，当前库存: {current_quantity}，目标库存: {required_quantity}")

        # 本次任务中每种材料买不起的最小数量；Island.__init__ 在测试中可能被替换，按需创建
        failed_quantities = getattr(self, '_material_buy_failed', None)
        if failed_quantities is None:
            failed_quantities = self._material_buy_failed = {}
        failed_quantity = failed_quantities.get(display_name)

        action, buy_quantity = self.plan_select_product_material(
            current_quantity, required_quantity, page_required, failed_quantity)
        if action == MATERIAL_READY:
            if current_quantity < required_quantity:
                logger.info(f"[岛屿] {cn_name}补货失败，现有库存够本次派遣（需要 {page_required}），直接派遣")
            return MATERIAL_READY
        if action == MATERIAL_INSUFFICIENT:
            logger.warning(f"[岛屿] {cn_name}补货失败且库存不够本次派遣（{counter_text}），跳过该岗位")
            return MATERIAL_INSUFFICIENT

        logger.info(f"[岛屿] {cn_name}数量不足，进入商店补买 {buy_quantity} 个")
        if ledger is not None:
            # 商店按实际余额处理购买；未取得付款后的精确岛币余额时保留未知。
            ledger.observe(1, None)
        if self.goto_shop_from_select_product(
            shop_check=shop_check,
            tab_check=tab_check,
            tab_button=tab_button,
        ) and self.buy_shop_item(
            item_button=item_button,
            quantity=buy_quantity,
            shop_check=shop_check,
            item_name=display_name,
            tab_check=tab_check,
            tab_button=tab_button,
        ):
            self.back_to_select_product_after_shop()
            return MATERIAL_RESTOCKED

        failed_quantities[display_name] = min(buy_quantity, failed_quantity or buy_quantity)
        logger.warning(f"[岛屿] {cn_name}补买 {buy_quantity} 个失败，返回产物选择页按现有库存处理")
        self.back_to_select_product_after_shop()
        return MATERIAL_RESTOCKED

    def _mill_shop_ready(self):
        """标题与加工页签同时恢复，避免商店切换时残留的旧标题。"""
        return (self.match_template_color(ISLAND_MILL_CHECK, offset=(20, 20))
                and self.match_template_color(ISLAND_MILL_PROCESS_CHECK, offset=(20, 20)))

    def _click_mill_shop_tab(self):
        """定位侧栏完整名称；展开的子菜单会改变磨坊的位置。"""
        from module.island.data import DIC_ISLAND_SHOP
        language = self.config.SERVER
        ocr = Ocr([], lang=language if language in ('jp', 'tw') else 'cnocr', name='ISLAND_MILL_TAB')
        detections = ocr.cnocr.det(crop(self.device.image, (0, 70, 168, 695)))
        # 官方主标题优先，英文副标题只作后备；不按固定行号点击。
        for label in (DIC_ISLAND_SHOP[10019]['name'][language], 'Mill'):
            matches = [box for text, box, score in detections
                       if score >= 0.90 and re.sub(r'\s+', '', text).casefold()
                       == re.sub(r'\s+', '', label).casefold()]
            if not matches:
                continue
            if len(matches) != 1:
                return False
            box = matches[0]
            area = (min(x for x, _ in box), min(y for _, y in box) + 70,
                    max(x for x, _ in box), max(y for _, y in box) + 70)
            self.device.click(Button(area=area, color=(), button=area, name='ISLAND_MILL_TAB'))
            return True
        return False

    def goto_mill(self):
        """通过本岛商店进入磨坊，不移动角色或进入生产选人。

        Returns:
            bool: 磨坊标题和加工页稳定就绪才返回 True。

        Pages:
            in: 本岛、已关闭详情的岗位管理、管理、仓库或岛屿商店页
            out: page_island_mill
        """
        logger.hr('岛屿-通过商店进入磨坊', level=2)
        retry = Timer(2)
        ready = Timer(0.5, count=2)
        navigated = False
        for _ in self.loop(timeout=30, skip_first=False):
            if self._island_map_popup_pending():
                ready.clear()
                continue
            if self.appear(ISLAND_SHOPPING_CHECK, offset=(20, 20)):
                ready.clear()
                continue
            if self._mill_shop_ready():
                ready.start()
                if ready.reached():
                    logger.info('[岛屿] 商店磨坊加工页已就绪')
                    return True
                continue
            ready.clear()
            if self.ui_page_appear(page_island):
                if (retry.reached()
                        and self.match_template_color(ALAS_EXCHANGE_GOTO_SHOP, offset=(20, 20))):
                    self.device.click(ALAS_EXCHANGE_GOTO_SHOP)
                    retry.reset()
                continue
            if self.match_template_color(ALAS_EXCHANGE_SHOP_CHECK, offset=(20, 20)):
                if retry.reached() and self._click_mill_shop_tab():
                    retry.reset()
                continue
            status = self._island_map_entry_status()
            if status['post_detail']:
                continue
            if status['postmanage']:
                if retry.reached():
                    self.device.click(page_island_postmanage.links[page_island_management])
                    retry.reset()
                continue
            if not navigated and any(self.ui_page_appear(page) for page in (
                    page_island_management, page_island_warehouse)):
                navigated = True
                self.ui_goto(page_island, get_ship=False)
                continue
        logger.warning('[岛屿] 通过商店进入磨坊超时，未进行加工')
        return False
