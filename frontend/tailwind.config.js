/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        headline: ['"Archivo Black"', 'sans-serif'],
        body: ['"Work Sans"', 'sans-serif'],
        mono: ['"Space Mono"', 'monospace'],
      },
      colors: {
        black: '#000000',
        white: '#FFFFFF',
        link: '#0000FF',
        success: '#008000',
        warning: '#FFA500',
        error: '#FF0000',
        surface: '#F0F0F0',
      },
      borderRadius: { none: '0px', DEFAULT: '0px' },
      borderWidth: { thin: '1px', thick: '3px', heavy: '5px' },
      boxShadow: { none: 'none', DEFAULT: 'none' },
    },
  },
  plugins: [],
}
