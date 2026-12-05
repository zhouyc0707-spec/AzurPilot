/**
 * @fileoverview TaskNavTree 侧栏导航树的渲染契约：分组归属、常驻子菜单与现代主题行为；
 * 末尾附 isDesktopDevice 的设备判定测试。
 */
import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { AppContext, type AppContextValue } from '../app/context'
import { TaskNav } from './TaskNav'
import { isDesktopDevice } from './TaskNavFlyout'
import type { Theme } from '../app/theme'
import type { Schema } from '../api/types'
import { translateUi } from '../i18n'

const mockSchema: Schema = {
  menu: {
    Alas: {
      menu: 'collapse',
      page: 'setting',
      tasks: ['Alas', 'General', 'Restart'],
    },
    Farm: {
      menu: 'collapse',
      page: 'setting',
      tasks: ['Main', 'Main2', 'ThreeOilLowCost'],
    },
    FleetManagement: {menu: 'collapse', page: 'setting', tasks: ['FleetInfo']},
  },
  args: {},
  translations: {},
}

const mockTranslations: Record<string, string> = {
  'Menu.Alas.name': '系统',
  'Menu.Farm.name': '出击',
  'Menu.FleetManagement.name': '舰队',
  'Task.FleetInfo.name': '舰队信息',
  'Task.Alas.name': '系统设置',
  'Task.General.name': '通用设置',
  'Task.Restart.name': '游戏重启',
  'Task.Main.name': '主线常规出击',
  'Task.Main2.name': '主线常规出击2',
  'Task.ThreeOilLowCost.name': '3油低耗出击',
}

function contextWith(theme: Theme): AppContextValue {
  return {
    instancesLoaded: true,
    instances: [{ name: 'default', status: 'stopped', serial: '127.0.0.1:5555', server: 'cn' }],
    schema: mockSchema,
    refresh: async () => {},
    t: (key: string) => mockTranslations[key] ?? key,
    ui: (key, params) => translateUi('zh-CN', key, params),
    notify: () => {},
    devMode: false,
    setDevMode: () => {},
    previewEnabled: false,
    setPreviewEnabled: () => {},

    theme,
    setTheme: () => {},
    material: 'glass',
    setMaterial: () => {},
    colorMode: 'auto', resolvedMode: 'light', setColorMode: () => {},
    customPalettes: [], saveCustomPalette: () => {}, deleteCustomPalette: () => {},
    compactRailSide: 'right', setCompactRailSide: () => {}, compactRailWidth: 244, setCompactRailWidth: () => {},
    palette: 'ocean',
    setPalette: () => {},
    language: 'zh-CN',
    setLanguage: () => {},
  }
}

function render(path: string, props: {defaultOpenKey?: string; isDesktop?: boolean} = {}, theme: Theme = 'legacy-light') {
  return renderToStaticMarkup(
    <AppContext.Provider value={contextWith(theme)}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/i/:instance/*" element={<TaskNav {...props} />} />
        </Routes>
      </MemoryRouter>
    </AppContext.Provider>
  )
}

describe('TaskNav 导航组件', () => {
  it.each((['legacy-light', 'legacy-dark'] as Theme[]).flatMap(theme =>
    ['FleetAnalysis', 'FleetSwitch'].map(task => [theme, task] as const)))('在 %s 主题的 %s 页面保留舰队管理入口及分组高亮', (theme, task) => {
    const html = render(`/i/default/task/${task}`, {defaultOpenKey: 'FleetManagement'}, theme)
    expect(html).toContain('舰队管理')
    expect(html).toContain('task-group-button expanded active')
    expect(html).toContain('href="/i/default/task/FleetSwitch"')
    expect(html).toContain('智能换船')
    expect(html).not.toContain('href="/i/default/task/FleetInfo"')
    expect(html).toContain('href="/i/default/task/FleetAnalysis"')
    expect(html).not.toContain('href="/i/default/task/FleetRotation"')
    expect(html).not.toContain('href="/i/default/task/FleetTraining"')
    expect(html).not.toContain('href="/i/default/task/FleetEquipment"')
    expect(html).not.toContain('href="/i/default/task/MindCalculator"')
    expect(html).not.toContain('href="/i/default/task/FleetTechnology"')
    expect(html).toContain('舰船数据')
    expect(html).not.toContain('Task.MindCalculator.name')
    expect(html).not.toContain('Task.FleetTechnology.name')
  })

  it.each(['modern-light', 'modern-dark'] as Theme[])('在 %s 主题中将舰队功能从任务树移至统一页面', theme => {
    const html = render('/i/default/fleet', {}, theme)
    expect(html).not.toContain('task-group-FleetManagement')
    expect(html).not.toContain('href="/i/default/task/FleetSwitch"')
    expect(html).not.toContain('href="/i/default/task/FleetAnalysis"')
    expect(html).toContain('task-search')
  })

  it('渲染一级分组按钮，未展开时不下发具体任务', () => {
    const html = render('/i/default/overview')

    expect(html).toContain('task-nav-container')
    // 旧版任务浮层保留搜索展开按钮，初始不展开搜索框。
    expect(html).toContain('task-search')
    expect(html).toContain('展开任务搜索')
    expect(html).not.toContain('搜索任务…')

    expect(html).toContain('task-group-button')
    expect(html).toContain('aria-expanded="false"')
    expect(html).toContain('aria-haspopup="menu"')
    expect(html).toContain('系统')
    expect(html).toContain('出击')
    expect(html).not.toContain('task-group-FleetManagement')

    // 桌面子菜单仅在展开时渲染，不把任务塞入一级分类列表。
    expect(html).not.toContain('task-submenu-list')
    expect(html).not.toContain('task-submenu-flyout')
    // 一级菜单不展示任务数量，避免与展开箭头争夺视觉焦点
    expect(html).not.toContain('task-group-badge')
  })

  it.each(['legacy-light', 'legacy-dark', 'light', 'dark'] as Theme[])('%s 桌面分组在右侧浮层展示任务', theme => {
    const html = render('/i/default/overview', {defaultOpenKey: 'Alas', isDesktop: true}, theme)

    expect(html).toContain('task-group-button expanded')
    expect(html).toContain('aria-expanded="true"')

    expect(html).toContain('task-submenu-list')
    expect(html).toContain('task-submenu-item')
    expect(html).toContain('系统设置')
    expect(html).toContain('通用设置')
    expect(html).toContain('游戏重启')
    expect(html).toContain('href="/i/default/task/Alas"')
    expect(html).toContain('href="/i/default/task/General"')
    expect(html).toContain('href="/i/default/task/Restart"')

    expect(html).toContain('task-submenu-flyout')
    expect(html).toContain('aria-haspopup="menu"')
    expect(html).not.toContain('aria-controls="task-group-')
  })

  it('旧版主题处于某任务页时，所属分组高亮，浮层保持收起', () => {
    const html = render('/i/default/task/Main')

    // Main 任务属于 Farm 分组（出击）
    expect(html).toContain('task-group-button active')
    expect(html).toContain('出击')
    expect(html).not.toContain('task-submenu-flyout')
  })

  it('其余主题继续用向右浮出的二级菜单', () => {
    const html = render('/i/default/overview', {defaultOpenKey: 'Alas'}, 'light')

    expect(html).toContain('aria-haspopup="menu"')
    expect(html).toContain('task-submenu-flyout')
    expect(html).toContain('href="/i/default/task/Alas"')
    // 浮出层不挂在侧栏的分组里，分组按钮也就不带 aria-controls
    expect(html).not.toContain('aria-controls="task-group-')
  })

  it.each(['legacy-light', 'legacy-dark', 'light', 'dark'] as Theme[])('%s 移动端/窄屏保留树状折叠菜单', theme => {
    const html = render('/i/default/overview', {defaultOpenKey: 'Alas', isDesktop: false}, theme)

    expect(html).toContain('task-group-button')
    expect(html).toContain('task-submenu-list')
    expect(html).toContain('aria-controls="task-group-Alas"')
    expect(html).toContain('系统设置')
    expect(html).not.toContain('task-submenu-flyout')
    expect(html).not.toContain('aria-haspopup="menu"')
  })
})

describe('isDesktopDevice', () => {
  it('正确区分电脑端与移动端环境', () => {
    // node/SSR 环境下无 window，应安全回退为 false。
    expect(isDesktopDevice()).toBe(false)

    const originalWindow = globalThis.window

    try {
      const mockWindow = {
        innerWidth: 1280,
        matchMedia: (query: string) => ({
          matches: query.includes('(hover: none)') ? false : true,
        }),
      }
      globalThis.window = mockWindow as unknown as Window & typeof globalThis

      // 电脑端：宽度 > 950 且支持 hover。
      expect(isDesktopDevice()).toBe(true)

      // 移动端：宽度 <= 950。
      mockWindow.innerWidth = 768
      expect(isDesktopDevice()).toBe(false)

      // 移动端触屏：宽度 > 950 但为 touch-only (hover: none)。
      mockWindow.innerWidth = 1024
      mockWindow.matchMedia = (query: string) => ({
        matches: query.includes('(hover: none)') ? true : false,
      })
      expect(isDesktopDevice()).toBe(false)
    } finally {
      if (originalWindow === undefined) {
        delete (globalThis as { window?: unknown }).window
      } else {
        globalThis.window = originalWindow
      }
    }
  })
})
