/** @type {import('tailwindcss').Config} */
const alpha = (varName) => `rgb(var(${varName}) / <alpha-value>)`

export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    fontSize: {
      xs: ['calc(12.5px * var(--ui-font-scale, 1))', { lineHeight: '1.5' }],
      sm: ['calc(14px * var(--ui-font-scale, 1))', { lineHeight: '1.6' }],
      base: ['calc(15px * var(--ui-font-scale, 1))', { lineHeight: '1.65' }],
      lg: ['calc(17px * var(--ui-font-scale, 1))', { lineHeight: '1.55' }],
      xl: ['calc(19px * var(--ui-font-scale, 1))', { lineHeight: '1.45' }],
      '2xl': ['calc(22px * var(--ui-font-scale, 1))', { lineHeight: '1.35' }],
      '3xl': ['calc(26px * var(--ui-font-scale, 1))', { lineHeight: '1.3' }],
      '4xl': ['calc(32px * var(--ui-font-scale, 1))', { lineHeight: '1.2' }],
    },
    extend: {
      colors: {
        // 语义化多主题色板（支持透明度修饰符如 bg-surface/90）
        canvas: alpha('--rgb-bg-canvas'),
        recessed: alpha('--rgb-bg-recessed'),
        surface: alpha('--rgb-bg-surface'),
        elevated: alpha('--rgb-bg-elevated'),
        hover: alpha('--rgb-bg-hover'),
        line: {
          subtle: alpha('--rgb-border-subtle'),
          DEFAULT: alpha('--rgb-border-default'),
          strong: alpha('--rgb-border-strong'),
        },
        ink: {
          DEFAULT: alpha('--rgb-text-primary'),
          2: alpha('--rgb-text-secondary'),
          3: alpha('--rgb-text-muted'),
        },
        accent: {
          DEFAULT: alpha('--rgb-accent'),
          strong: alpha('--rgb-accent-strong'),
          link: alpha('--rgb-accent-link'),
        },
        'on-accent': alpha('--rgb-on-accent'),
        up: alpha('--rgb-up'),
        down: alpha('--rgb-down'),
        warn: alpha('--rgb-warn'),
        chart: {
          1: alpha('--rgb-chart-1'),
          2: alpha('--rgb-chart-2'),
          3: alpha('--rgb-chart-3'),
          4: alpha('--rgb-chart-4'),
          5: alpha('--rgb-chart-5'),
          6: alpha('--rgb-chart-6'),
        },

        // 兼容旧语义名
        success: alpha('--rgb-down'),
        warning: alpha('--rgb-warn'),
        error: alpha('--rgb-up'),
        neutral: alpha('--rgb-text-muted'),
        bg: {
          primary: alpha('--rgb-bg-canvas'),
          secondary: alpha('--rgb-bg-surface'),
          tertiary: alpha('--rgb-bg-elevated'),
          border: alpha('--rgb-border-default'),
        },
        text: {
          primary: alpha('--rgb-text-primary'),
          secondary: alpha('--rgb-text-secondary'),
          muted: alpha('--rgb-text-muted'),
        },
        factor: alpha('--rgb-accent'),
      },
      fontFamily: {
        sans: ['-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', '"PingFang SC"', '"Hiragino Sans GB"', '"Microsoft YaHei"', 'sans-serif'],
      },
      spacing: {
        '18': '4.5rem',
        '88': '22rem',
      },
      animation: {
        'fade-in': 'fadeIn 0.5s ease-in-out',
        'slide-up': 'slideUp 0.3s ease-out',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(10px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
      },
      backdropBlur: {
        xs: '2px',
      },
    },
  },
  plugins: [
    require('@tailwindcss/forms'),
  ],
}
