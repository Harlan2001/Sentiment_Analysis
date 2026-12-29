import React from 'react'

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string
  error?: string
  helperText?: string
  icon?: React.ReactNode
}

const Input: React.FC<InputProps> = ({ label, error, helperText, icon, className = '', ...props }) => {
  const inputClasses = `
    w-full px-3.5 py-2.5 border rounded-lg text-sm bg-recessed text-ink outline-none transition-all duration-200
    ${error ? 'border-up focus:border-up focus:ring-up/15' : 'border-line-strong focus:border-accent focus:ring-accent/15'}
    ${icon ? 'pl-10' : ''}
    ${className}
  `

  return (
    <div className="space-y-1">
      {label && <label className="block text-sm font-medium text-ink">{label}</label>}

      <div className="relative">
        {icon && (
          <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
            <span className="text-ink-2">{icon}</span>
          </div>
        )}

        <input className={inputClasses} {...props} />
      </div>

      {error && <p className="text-sm text-up">{error}</p>}

      {helperText && !error && <p className="text-sm text-ink-2">{helperText}</p>}
    </div>
  )
}

export { Input }