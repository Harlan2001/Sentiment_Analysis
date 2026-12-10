import React, { useEffect, useRef, useState } from 'react'
import {
  DEFAULT_AGREEMENT_VERSION,
  LEGAL_DOCUMENTS,
  LEGAL_DOC_MAP,
  type LegalDocKey,
} from './legalDocuments'
import '@/styles/compliance.css'

interface AgreementViewerModalProps {
  open: boolean
  initialDoc?: LegalDocKey
  version?: string
  onClose: () => void
}

/**
 * 原生 <dialog> 协议全文查阅弹窗：
 * - 使用 showModal() 托管顶层图层、inert 与焦点归还；
 * - 设置 closedby="any" 支持原生态轻触遮罩 / Esc 关闭。
 */
export const AgreementViewerModal: React.FC<AgreementViewerModalProps> = ({
  open,
  initialDoc = 'service',
  version = DEFAULT_AGREEMENT_VERSION,
  onClose,
}) => {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [activeDoc, setActiveDoc] = useState<LegalDocKey>(initialDoc)

  useEffect(() => {
    if (open) setActiveDoc(initialDoc)
  }, [open, initialDoc])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    dialog.setAttribute('closedby', 'any')
    if (open) {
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
  }, [open])

  const doc = LEGAL_DOC_MAP[activeDoc] ?? LEGAL_DOCUMENTS[0]

  return (
    <dialog
      ref={dialogRef}
      className="compliance-dialog"
      aria-labelledby="agreement-viewer-title"
      onClose={onClose}
    >
      <header className="compliance-dialog-head">
        <div>
          <h2 id="agreement-viewer-title" className="compliance-dialog-title">
            {doc.title}
          </h2>
          <p className="compliance-dialog-meta">
            协议版本：{version} · 生效日期：{doc.effectiveDate}
          </p>
        </div>
        <button
          type="button"
          className="compliance-dialog-close"
          aria-label="关闭协议弹窗"
          onClick={onClose}
        >
          ×
        </button>
      </header>

      <div className="compliance-dialog-tabs" role="tablist" aria-label="协议列表">
        {LEGAL_DOCUMENTS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={item.key === activeDoc}
            className={`compliance-dialog-tab${item.key === activeDoc ? ' is-active' : ''}`}
            onClick={() => setActiveDoc(item.key)}
          >
            {item.shortTitle}
          </button>
        ))}
      </div>

      <div className="compliance-dialog-body">
        <p className="compliance-doc-summary">{doc.summary}</p>
        {doc.sections.map((section) => (
          <section key={section.heading} className="compliance-doc-section">
            <h3>{section.heading}</h3>
            {section.paragraphs.map((paragraph, idx) => (
              <p key={idx}>{paragraph}</p>
            ))}
          </section>
        ))}
      </div>

      <footer className="compliance-dialog-foot">
        <span className="compliance-dialog-meta">BondSense 固收投研工作台合规文本</span>
        <div className="compliance-dialog-actions">
          <button type="button" className="compliance-btn-primary" onClick={onClose}>
            我已阅读
          </button>
        </div>
      </footer>
    </dialog>
  )
}

export default AgreementViewerModal
