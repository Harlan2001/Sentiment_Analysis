import React, { useEffect, useRef, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import { AgreementViewerModal } from './AgreementViewerModal'
import type { LegalDocKey } from './legalDocuments'
import '@/styles/compliance.css'

/**
 * 协议版本升级后的一次性重签确认框：
 * - 仅在 AUTH_ENABLED=true 且用户已登录但未签署最新协议版本时触发；
 * - 使用原生 <dialog> + closedby="none" 防止误点外部绕过。
 */
export const AgreementReacceptModal: React.FC = () => {
  const {
    authEnabled,
    isAuthenticated,
    agreementRequired,
    latestAgreementVersion,
    acceptedAgreementVersion,
    acceptAgreement,
    logout,
  } = useAuth()

  const shouldOpen = authEnabled && isAuthenticated && agreementRequired
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [checked, setChecked] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [viewerDoc, setViewerDoc] = useState<LegalDocKey | null>(null)

  useEffect(() => {
    if (shouldOpen) {
      setChecked(false)
      setError('')
    }
  }, [shouldOpen])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    dialog.setAttribute('closedby', 'none')
    if (shouldOpen) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') {
          dialog.showModal()
        } else {
          dialog.setAttribute('open', '')
        }
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close()
      } else {
        dialog.removeAttribute('open')
      }
    }
  }, [shouldOpen])

  if (!shouldOpen) return null

  const handleConfirm = async () => {
    if (!checked) {
      setError('请先勾选同意最新协议与免责声明后再继续使用')
      return
    }
    setSubmitting(true)
    setError('')
    const res = await acceptAgreement()
    setSubmitting(false)
    if (!res.success) {
      setError(res.message || '提交失败，请重试')
    }
  }

  return (
    <>
      <dialog
        ref={dialogRef}
        className="compliance-dialog"
        aria-labelledby="agreement-reaccept-title"
        onCancel={(event) => event.preventDefault()}
      >
        <header className="compliance-dialog-head">
          <div>
            <h2 id="agreement-reaccept-title" className="compliance-dialog-title">
              合规协议更新确认（{latestAgreementVersion}）
            </h2>
            <p className="compliance-dialog-meta">
              {acceptedAgreementVersion
                ? `您此前已签署版本 ${acceptedAgreementVersion}，请确认最新版本后继续使用工作台`
                : '请阅读并确认以下平台合规协议与 AI 投研免责声明后继续使用'}
            </p>
          </div>
        </header>

        <div className="compliance-dialog-body">
          <p className="compliance-doc-summary">
            为保障机构数据合规与清晰界定 AI 辅助投研边界，我们在版本 {latestAgreementVersion} 中明确了服务使用规范、隐私保护口径及非投资建议免责条款。确认后本次登录及后续访问无需重复弹窗。
          </p>

          <label className="compliance-consent-row">
            <input
              type="checkbox"
              className="compliance-consent-checkbox"
              checked={checked}
              onChange={(event) => {
                setChecked(event.target.checked)
                if (event.target.checked) setError('')
              }}
            />
            <span>
              我已充分阅读并同意最新版本的
              <button type="button" className="compliance-doc-link" onClick={() => setViewerDoc('service')}>
                《用户服务协议》
              </button>
              、
              <button type="button" className="compliance-doc-link" onClick={() => setViewerDoc('privacy')}>
                《隐私保护政策》
              </button>
              及
              <button type="button" className="compliance-doc-link" onClick={() => setViewerDoc('ai_disclaimer')}>
                《AI 投研免责声明》
              </button>
            </span>
          </label>

          {error && (
            <p className="mt-3 text-xs text-red-400" role="alert">
              {error}
            </p>
          )}
        </div>

        <footer className="compliance-dialog-foot">
          <button type="button" className="compliance-btn-secondary" onClick={logout} disabled={submitting}>
            退出登录
          </button>
          <div className="compliance-dialog-actions">
            <button
              type="button"
              className="compliance-btn-primary"
              onClick={() => void handleConfirm()}
              disabled={submitting || !checked}
            >
              {submitting ? '提交中...' : '同意并继续使用'}
            </button>
          </div>
        </footer>
      </dialog>

      <AgreementViewerModal
        open={viewerDoc !== null}
        initialDoc={viewerDoc ?? 'service'}
        version={latestAgreementVersion}
        onClose={() => setViewerDoc(null)}
      />
    </>
  )
}

export default AgreementReacceptModal
