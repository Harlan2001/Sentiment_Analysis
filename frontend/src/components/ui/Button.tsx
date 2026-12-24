import React from 'react'

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'outline' | 'ghost'
  size?: 'sm' | 'md' | 'lg'
  loading?: boolean
  icon?: React.ReactNode
  children: React.ReactNode
}

const Button: React.FC<ButtonProps> = ({
  variant = 'primary',
  size = 'md',
  loading = false,
  icon,
  children,
  className = '',
  disabled,
  ...props
}) => {
  const baseClasses =
    'inline-flex items-center justify-center font-medium rounded-lg transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-[#0f131c]'

  const variantClasses = {
    primary:
      'bg-[#60a5fa] text-[#071326] font-semibold hover:bg-[#93c5fd] hover:transform hover:translate-y-[-1px] hover:shadow-lg hover:shadow-[#3b82f6]/30 focus:ring-[#60a5fa]',
    secondary: 'bg-[#1f283b] border border-[#32415d] text-[#dbe7fa] hover:bg-[#273249] hover:border-[#43577a] focus:ring-[#60a5fa]',
    outline: 'border border-[#60a5fa]/60 text-[#dbe7fa] hover:bg-[#60a5fa]/15 hover:border-[#60a5fa] hover:text-white focus:ring-[#60a5fa]',
    ghost: 'text-[#a4b3cb] hover:text-[#f5f8ff] hover:bg-[#1f283b]/70 focus:ring-[#60a5fa]',
  }

  const sizeClasses = {
    sm: 'px-3 py-1.5 text-sm',
    md: 'px-5 py-2.5 text-sm',
    lg: 'px-6 py-3 text-base',
  }

  const classes = `
    ${baseClasses}
    ${variantClasses[variant]}
    ${sizeClasses[size]}
    ${loading || disabled ? 'opacity-50 cursor-not-allowed' : ''}
    ${className}
  `

  return (
    <button className={classes} disabled={loading || disabled} {...props}>
      {loading && (
        <svg className="animate-spin -ml-1 mr-2 h-4 w-4" fill="none" viewBox="0 0 24 24">
          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
          <path
            className="opacity-75"
            fill="currentColor"
            d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
          />
        </svg>
      )}
      {!loading && icon && <span className="mr-2">{icon}</span>}
      {children}
    </button>
  )
}

export default Button
