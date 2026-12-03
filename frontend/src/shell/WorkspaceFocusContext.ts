import { createContext, useContext } from 'react'

/** 专注模式下，侧栏与页面底部对话输入区统一收起。 */
export const WorkspaceFocusContext = createContext(false)

export function useWorkspaceFocusMode() {
  return useContext(WorkspaceFocusContext)
}
