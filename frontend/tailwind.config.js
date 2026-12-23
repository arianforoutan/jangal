/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Vazirmatn', 'Tahoma', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      colors: {
        forest: {
          50: '#f3f7f4',
          100: '#e2ece4',
          200: '#c5dac9',
          300: '#9bc0a3',
          400: '#6c9f78',
          500: '#498257',
          600: '#376743',
          700: '#2d5337',
          800: '#26432e',
          900: '#1f3726',
          950: '#101e14',
        },
        earth: {
          50: '#f9f8f6',
          100: '#f1efe9',
          200: '#e2ddd2',
          300: '#cdc4b3',
          400: '#b5a790',
          500: '#9f8d73',
          600: '#8a775e',
          700: '#72614e',
          800: '#5e5143',
          900: '#4e4439',
        },
      },
    },
  },
  plugins: [],
};
