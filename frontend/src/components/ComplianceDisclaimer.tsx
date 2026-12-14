import React, { useState } from 'react'
import { AI_DISCLAIMER_SHORT, DEFAULT_AGREEMENT_VERSION } from '@/features/auth/legalDocuments'
import { AgreementViewerModal } from '@/features/auth/AgreementViewerModal'
import '@/styles/compliance.css'

interface ComplianceDisclaimerProps {
  text?: string
  compact?: boolean
  className?: string
}

/**
 * 全站统一的低干扰 AI 与金融投研免责声明（极简纯灰单行，不干扰主内容区）。
 */
export const ComplianceDisclaimer: React.FC<ComplianceDisclaimerProps> = ({
  text = AI_DISCLAIMER_SHORT,
  compact = false,
  className = '',
}) => {
  const [viewerOpen, setViewerOpen] = useState(false)

  return (
    <>
      <aside
        className={`compliance-disclaimer${compact ? ' is-compact' : ''}${className ? ` ${className}` : ''}`}
        aria-label="合规与风险提示"
      >
        <span>{text}</span>
        <button
          type="button"
          className="compliance-doc-link"
          onClick={() => setViewerOpen(true)}
        >
          查看完整免责声明
        </button>
      </aside>
      <AgreementViewerModal
        open={viewerOpen}
        initialDoc="ai_disclaimer"
        version={DEFAULT_AGREEMENT_VERSION}
        onClose={() => setViewerOpen(false)}
      />
    </>
  )
}

export default ComplianceDisclaimer
