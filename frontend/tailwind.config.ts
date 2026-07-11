/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        bg: {
          primary: 'var(--bg-primary)',
          secondary: 'var(--bg-secondary)',
          tertiary: 'var(--bg-tertiary)',
          elevated: 'var(--bg-elevated)',
        },
        text: {
          primary: 'var(--text-primary)',
          secondary: 'var(--text-secondary)',
          tertiary: 'var(--text-tertiary)',
        },
        accent: {
          DEFAULT: 'var(--accent)',
          hover: 'var(--accent-hover)',
          green: 'var(--accent-green)',
          orange: 'var(--accent-orange)',
          red: 'var(--accent-red)',
          purple: 'var(--accent-purple)',
          yellow: 'var(--accent-yellow)',
        },
        // Per-media semantic aliases — page code reads in domain terms
        // (book / audio / author) instead of raw accent hues. In the functional
        // theme, book + author both resolve to the single blue accent (restraint);
        // audio carries the violet media tint.
        book: 'var(--accent)',
        audio: 'var(--accent-purple)',
        author: 'var(--accent)',
        border: {
          DEFAULT: 'var(--border)',
          strong: 'var(--border-strong)',
        },
        sidebar: 'var(--sidebar-bg)',
      },
      boxShadow: {
        'apple': 'var(--shadow)',
      },
      fontSize: {
        // Semantic type roles per DESIGN.md (size + line-height only; pair with a
        // font-weight utility so weight stays overridable). One clear hierarchy:
        //   page-title     → page H1   20px / 600
        //   section-header → section H2 15px / 600
        //   card-title     → card / row heading 14px / 500
        //   micro          → 11px uppercase labels, badges, metadata
        'page-title': ['1.25rem', { lineHeight: '1.75rem' }],
        'section-header': ['0.9375rem', { lineHeight: '1.375rem' }],
        'card-title': ['0.875rem', { lineHeight: '1.25rem' }],
        'micro': ['0.6875rem', { lineHeight: '1rem', letterSpacing: '0.04em' }],
      },
      fontFamily: {
        sans: ['-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Inter', 'Roboto', 'Helvetica', 'Arial', 'sans-serif'],
        mono: ['JetBrains Mono', 'Menlo', 'Monaco', 'Courier New', 'monospace'],
      },
      transitionDuration: {
        DEFAULT: '150ms',
      },
    },
  },
  plugins: [],
}
