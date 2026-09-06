/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
  	container: {
  		center: true,
  		padding: '2rem',
  		screens: {
  			'2xl': '1400px'
  		}
  	},
  	extend: {
  		// Aug 2026 redesign — the type lever: redefining the two smallest
  		// named steps lifts every text-sm/text-xs call site (670 of them) to
  		// the approved body scale in one change. sm is the reading size (15px),
  		// xs is metadata (13px). The .t-* utilities in index.css carry the
  		// heading tiers.
  		fontSize: {
  			xs: ['0.8125rem', { lineHeight: '1.5' }],
  			sm: ['0.9375rem', { lineHeight: '1.55' }]
  		},
  		colors: {
  			brand: {
  				'50':  '#f1f5f2',
  				'100': '#dde7e0',
  				'200': '#bfd0c5',
  				'300': '#9db5a6',
  				'400': '#7c9a86',
  				'500': '#5c8770',
  				'600': '#4a6e5a',
  				'700': '#3b5848',
  				'800': '#314838',
  				'900': '#283a2d',
  				'950': '#16221a'
  			},
  			border: 'hsl(var(--border))',
  			input: 'hsl(var(--input))',
  			ring: 'hsl(var(--ring))',
  			background: 'hsl(var(--background))',
  			foreground: 'hsl(var(--foreground))',
  			hairline: 'hsl(var(--hairline))',
  			'border-strong': 'hsl(var(--border-strong))',
  			surface: {
  				'1': 'hsl(var(--surface-1))',
  				'2': 'hsl(var(--surface-2))'
  			},
  			marketing: {
  				dark: 'hsl(var(--marketing-dark) / <alpha-value>)',
  				'dark-2': 'hsl(var(--marketing-dark-2) / <alpha-value>)',
  				cream: 'hsl(var(--marketing-cream) / <alpha-value>)',
  				mint: 'hsl(var(--marketing-mint) / <alpha-value>)'
  			},
  			primary: {
  				DEFAULT: 'hsl(var(--primary))',
  				foreground: 'hsl(var(--primary-foreground))'
  			},
  			secondary: {
  				DEFAULT: 'hsl(var(--secondary))',
  				foreground: 'hsl(var(--secondary-foreground))'
  			},
  			destructive: {
  				DEFAULT: 'hsl(var(--destructive))',
  				foreground: 'hsl(var(--destructive-foreground))'
  			},
  			muted: {
  				DEFAULT: 'hsl(var(--muted))',
  				foreground: 'hsl(var(--muted-foreground))'
  			},
  			accent: {
  				DEFAULT: 'hsl(var(--accent))',
  				foreground: 'hsl(var(--accent-foreground))'
  			},
  			popover: {
  				DEFAULT: 'hsl(var(--popover))',
  				foreground: 'hsl(var(--popover-foreground))'
  			},
  			card: {
  				DEFAULT: 'hsl(var(--card))',
  				foreground: 'hsl(var(--card-foreground))'
  			},
  			attention: {
  				DEFAULT: 'hsl(var(--attention))',
  				foreground: 'hsl(var(--attention-foreground))',
  				tint: 'hsl(var(--attention-tint))'
  			},
  			// Status vocabulary (Aug 2026): ok = progress/done. Tints are
  			// chip/fill surfaces; text always the DEFAULT shade on a tint.
  			ok: {
  				DEFAULT: 'hsl(var(--ok))',
  				foreground: 'hsl(var(--ok-foreground))',
  				tint: 'hsl(var(--ok-tint))'
  			},
  			'destructive-tint': 'hsl(var(--destructive-tint))',
  			// Captions/timestamps only — the one sanctioned sub-AA text tier.
  			faint: 'hsl(var(--faint))',
  			sidebar: {
  				DEFAULT: 'hsl(var(--sidebar-background))',
  				foreground: 'hsl(var(--sidebar-foreground))',
  				primary: 'hsl(var(--sidebar-primary))',
  				'primary-foreground': 'hsl(var(--sidebar-primary-foreground))',
  				accent: 'hsl(var(--sidebar-accent))',
  				'accent-foreground': 'hsl(var(--sidebar-accent-foreground))',
  				border: 'hsl(var(--sidebar-border))',
  				ring: 'hsl(var(--sidebar-ring))'
  			}
  		},
  		borderRadius: {
  			lg: 'var(--radius)',
  			md: 'calc(var(--radius) - 2px)',
  			sm: 'calc(var(--radius) - 4px)'
  		},
  		letterSpacing: {
  			tighter: '-0.022em',
  			display: '-0.03em'
  		},
  		boxShadow: {
  			xs: 'var(--shadow-xs)',
  			sm: 'var(--shadow-sm)',
  			md: 'var(--shadow-md)',
  			lg: 'var(--shadow-lg)',
  			hairline: 'inset 0 0 0 1px hsl(var(--hairline))'
  		},
  		backgroundImage: {
  			'grid-faint': 'linear-gradient(to right, hsl(var(--hairline)) 1px, transparent 1px), linear-gradient(to bottom, hsl(var(--hairline)) 1px, transparent 1px)'
  		},
  		keyframes: {
  			'accordion-down': {
  				from: { height: '0' },
  				to: { height: 'var(--radix-accordion-content-height)' }
  			},
  			'accordion-up': {
  				from: { height: 'var(--radix-accordion-content-height)' },
  				to: { height: '0' }
  			},
  			'fade-in-up': {
  				from: { opacity: '0', transform: 'translateY(12px)' },
  				to: { opacity: '1', transform: 'translateY(0)' }
  			},
  			'calm-pulse': {
  				'0%, 100%': { opacity: '1' },
  				'50%': { opacity: '0.55' }
  			}
  		},
  		animation: {
  			'accordion-down': 'accordion-down 0.2s ease-out',
  			'accordion-up': 'accordion-up 0.2s ease-out',
  			'fade-in-up': 'fade-in-up 0.4s cubic-bezier(0.16, 1, 0.3, 1)',
  			'calm-pulse': 'calm-pulse 2.2s cubic-bezier(.32,.72,.36,1) infinite'
  		}
  	}
  },
  plugins: [require('@tailwindcss/typography'), require('tailwindcss-animate')],
}
