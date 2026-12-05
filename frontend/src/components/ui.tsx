import * as LegacyUi from './LegacyUi'
import {getThemePreference, subscribeTheme, usesLegacyLayout} from '../app/theme'
import {useSyncExternalStore} from 'react'
/**
 * @fileoverview 通用 UI 基础原子组件（按钮、弹窗、加载状态、错误框等）。
 */

import { useRef, type ReactNode } from 'react'
import { AlertCircle, LoaderCircle } from 'lucide-react'
import type { Status } from '../api/types'
import { useApp } from '../app/context'
import { Alert, AlertDescription } from './ui/alert'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from './ui/dialog'
import { Empty as EmptyState, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from './ui/empty'

function useLegacyUi() {
  return usesLegacyLayout(useSyncExternalStore(subscribeTheme, getThemePreference, getThemePreference).theme)
}
export { Panel, PanelBody, PanelHeading } from './ui/page'

/*
 * 样式索引（混合分层 L2：本文件类名几乎全为 Tailwind 工具类与 shadcn 组件，唯一全局类是 page-title-heading）。
 * - styles/layout-modern.css  modern-shell 段：.app-shell.modern-shell .page-title-heading（现代外壳下视觉隐藏，全局唯一定义）
 */

const STATUS_VARIANTS = {
  running: 'default',
  stopped: 'secondary',
  error: 'destructive',
  updating: 'outline',
} as const

/** 实例状态徽章：按 Status 映射颜色与 i18n 文案。 */
function ModernStatusBadge({status}: {status: Status; simulate?: boolean}) {
  const {ui} = useApp()
  return <Badge variant={STATUS_VARIANTS[status]}>{{running: ui('status.running'), stopped: ui('status.stopped'), error: ui('status.error'), updating: ui('status.updating')}[status]}</Badge>
}

/** 空态占位：图标 + 标题 + 可选描述，统一排版。 */
function ModernEmpty({icon, title, children}: {icon?: ReactNode; title: string; children?: ReactNode}) {
  return <EmptyState>
    <EmptyHeader>
      {icon && <EmptyMedia variant="icon">{icon}</EmptyMedia>}
      <EmptyTitle>{title}</EmptyTitle>
      {children && <EmptyDescription>{children}</EmptyDescription>}
    </EmptyHeader>
  </EmptyState>
}

/** 区域级加载占位：旋转图标 + 「加载中」文案，带 role=status 供读屏识别。 */
function ModernLoading({compact = false, message, className = ''}: {compact?: boolean; message?: string; className?: string} = {}) {
  const {ui} = useApp()
  return <div data-slot="loading" role="status" className={"flex items-center justify-center gap-2.5 text-muted-foreground " + (compact ? "min-h-8" : "min-h-[230px]") + " " + className}>
    <LoaderCircle className="animate-spin" size={compact ? 16 : 22} aria-hidden="true"/>{message ?? ui('common.loading')}
  </div>
}

/** 错误提示框：destructive Alert，可带重试按钮。 */
function ModernErrorBox({message, retry}: {message: string; retry?: () => void}) {
  const {ui} = useApp()
  return <Alert variant="destructive">
    <AlertCircle/>
    <AlertDescription>
      <span>{message}</span>
      {retry && <Button variant="outline" size="sm" className="mt-2" onClick={retry}>{ui('common.retry')}</Button>}
    </AlertDescription>
  </Alert>
}

/** 简易弹窗：挂载即打开，点遮罩或 Esc 触发 onClose，关闭由调用方卸载完成。 */
function ModernModal({title, children, onClose, className = ''}: {title: string; children: ReactNode; onClose: () => void; className?: string}) {
  // Capture before mounting: an autoFocus input can take focus before Radix's open callback.
  const opener = useRef<HTMLElement | null>(
    typeof document !== 'undefined' && document.activeElement instanceof HTMLElement ? document.activeElement : null,
  )
  return <Dialog open onOpenChange={open => {if (!open) onClose()}}>
    <DialogContent className={className} onCloseAutoFocus={event => {
      if (opener.current?.isConnected) {
        event.preventDefault()
        opener.current.focus({preventScroll: true})
      }
    }}>
      <DialogHeader><DialogTitle>{title}</DialogTitle></DialogHeader>
      {children}
    </DialogContent>
  </Dialog>
}

/** 页面动作组：控件外面包一层容器，挂载位置由调用方决定。 */
function ModernActionGroup({children, className = ''}: {children: ReactNode; className?: string}) {
  return <div className={`flex flex-wrap items-center gap-2.5 ${className}`.trim()}>{children}</div>
}

/** 页头：左侧标题、右侧动作区。 */
function ModernPageTitle({title, actions, className = '', placement = 'auto', id}: {title: string; actions?: ReactNode; className?: string; placement?: 'auto' | 'content' | 'screen-reader'; id?: string}) {
  const headingClass = placement === 'auto' ? 'page-title-heading' : placement === 'screen-reader' ? 'sr-only' : ''
  const heading = <h1 id={id} className={headingClass + ' text-3xl font-bold tracking-tight'}>{title}</h1>
  if (placement !== 'auto' && !actions && !className) return heading
  return <div className={`flex items-center justify-between gap-4.5 ${className}`.trim()}>
    {heading}
    {actions && <ActionGroup>{actions}</ActionGroup>}
  </div>
}

export function StatusBadge(props: Parameters<typeof ModernStatusBadge>[0]) {
  return useLegacyUi() ? <LegacyUi.StatusBadge {...props}/> : <ModernStatusBadge {...props}/>
}

export function Empty(props: Parameters<typeof ModernEmpty>[0]) {
  return useLegacyUi() ? <LegacyUi.Empty {...props}/> : <ModernEmpty {...props}/>
}

export function Loading(props: Parameters<typeof ModernLoading>[0] = {}) {
  return useLegacyUi() ? <LegacyUi.Loading/> : <ModernLoading {...props}/>
}

export function ErrorBox(props: Parameters<typeof ModernErrorBox>[0]) {
  return useLegacyUi() ? <LegacyUi.ErrorBox {...props}/> : <ModernErrorBox {...props}/>
}

export function Modal(props: Parameters<typeof ModernModal>[0]) {
  return useLegacyUi() ? <LegacyUi.Modal {...props}/> : <ModernModal {...props}/>
}

export function ActionGroup(props: Parameters<typeof ModernActionGroup>[0]) {
  return useLegacyUi() ? <LegacyUi.ActionGroup {...props}/> : <ModernActionGroup {...props}/>
}

export function PageTitle(props: Parameters<typeof ModernPageTitle>[0]) {
  return useLegacyUi() ? <LegacyUi.PageTitle {...props}/> : <ModernPageTitle {...props}/>
}
