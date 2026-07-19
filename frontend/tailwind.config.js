/** @type {import('tailwindcss').Config} */

// Design system — Singapore Red Cross Society HRIS.
//
// Direction: institutional precision. The Red Cross is a 70-year-old humanitarian
// organisation, so the interface reads as a trustworthy instrument rather than a
// consumer product: a warm off-white canvas, hairline borders instead of drop shadows,
// and crimson used sparingly as an accent (active state, primary action, the mark) so it
// keeps its meaning instead of becoming decoration.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Singapore Red Cross crimson.
        brand: {
          50: '#FFF1F2',
          100: '#FFE4E6',
          200: '#FECDD3',
          300: '#FDA4AF',
          400: '#F87171',
          500: '#ED1B2E',
          600: '#D31424',
          700: '#B01019',
          800: '#8F1218',
          900: '#77151A',
        },
        // Warm neutral ramp — stone, not slate. Slate reads cold and corporate; stone
        // keeps the humanitarian warmth while staying strictly neutral behind data.
        canvas: '#FAFAF9',
        surface: '#FFFFFF',
        sunken: '#F5F5F4',
      },
      fontFamily: {
        sans: [
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          'Segoe UI',
          'Roboto',
          'Helvetica Neue',
          'Arial',
          'sans-serif',
        ],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      fontSize: {
        // Tight, information-dense scale. Headings carry negative tracking so they read
        // as typeset rather than default-browser.
        'display': ['1.75rem', { lineHeight: '2.125rem', letterSpacing: '-0.02em', fontWeight: '650' }],
        'title': ['1.1875rem', { lineHeight: '1.5rem', letterSpacing: '-0.015em', fontWeight: '620' }],
        'heading': ['0.9375rem', { lineHeight: '1.25rem', letterSpacing: '-0.01em', fontWeight: '600' }],
        'body': ['0.875rem', { lineHeight: '1.375rem' }],
        'meta': ['0.8125rem', { lineHeight: '1.125rem' }],
        'micro': ['0.6875rem', { lineHeight: '1rem', letterSpacing: '0.04em' }],
      },
      boxShadow: {
        // Deliberately restrained. Depth comes from borders and spacing, not glow.
        card: '0 1px 2px 0 rgb(28 25 23 / 0.04)',
        raised: '0 4px 12px -2px rgb(28 25 23 / 0.10), 0 2px 4px -2px rgb(28 25 23 / 0.06)',
        overlay: '0 24px 48px -12px rgb(28 25 23 / 0.24)',
      },
      borderRadius: {
        card: '0.625rem',
      },
      maxWidth: {
        content: '96rem',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(2px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 160ms ease-out',
        shimmer: 'shimmer 1.6s infinite',
      },
    },
  },
  plugins: [],
}
