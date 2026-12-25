/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        obsidian: '#060913',
        slatecard: '#0d1424',
        slateborder: '#1c2742',
      },
    },
  },
  plugins: [],
}
