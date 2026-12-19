import type { Config } from 'tailwindcss'

/**
 * Design tokens sampled from the mockup (docs/09-ui-design-system.md).
 * Values marked "approx" could not be sampled reliably and are to be calibrated in phase 4
 * by side-by-side comparison with the mockup.
 */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    // Breakpoints: mobile < 768, tablet 768–1199, desktop >= 1200.
    screens: { sm: '640px', md: '768px', lg: '1024px', xl: '1200px', '2xl': '1536px' },
    extend: {
      colors: {
        primary: {
          50: '#EBFBF6',
          100: '#E1F7F1',
          400: '#29C68B',
          500: '#07A06A',
          600: '#017E5A',
          700: '#02664A',
          900: '#034433',
        },
        expense: { 50: '#FFF0F2', 500: '#FB223D' },
        debt: { 50: '#F0F2FE', 500: '#5B5FE0' }, // 500: approx
        receivable: { 50: '#FEF7EE', 500: '#F08A1C' }, // 500: approx
        surface: { bg: '#F2F8FB', sidebar: '#F4F9FC', card: '#FFFFFF', line: '#E1EAF1' },
        ink: { 900: '#0B1B33', 800: '#1A2F4D', 700: '#28446C', 500: '#5B6F8A', 400: '#8596AD' },
      },
      fontFamily: {
        sans: ['"Vazirmatn Variable"', 'Vazirmatn', 'Tahoma', 'system-ui', 'sans-serif'],
      },
      borderRadius: { card: '1rem', control: '0.75rem' }, // approx (12–16px in the mockup)
      boxShadow: {
        card: '0 1px 2px rgb(11 27 51 / 0.04), 0 6px 20px rgb(11 27 51 / 0.05)',
        float: '0 8px 24px rgb(1 126 90 / 0.28)',
      },
    },
  },
  plugins: [],
} satisfies Config
