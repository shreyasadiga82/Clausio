import {
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from 'framer-motion'
import { useRef, type MouseEvent, type ReactNode } from 'react'

/**
 * Pointer-reactive 3D perspective tilt card with specular sheen overlay.
 * Preserves full layout clarity while lifting interactive cards cleanly in 3D space.
 */
export function Tilt3DCard({
  children,
  className = '',
  maxTilt = 4.2,
  liftOnHover = true,
  onClick,
}: {
  children: ReactNode
  className?: string
  maxTilt?: number
  liftOnHover?: boolean
  onClick?: () => void
}) {
  const ref = useRef<HTMLDivElement | null>(null)
  const reduced = useReducedMotion()
  const mx = useMotionValue(0)
  const my = useMotionValue(0)

  const rotateX = useSpring(useTransform(my, [-0.5, 0.5], [maxTilt, -maxTilt]), {
    stiffness: 260,
    damping: 22,
  })
  const rotateY = useSpring(useTransform(mx, [-0.5, 0.5], [-maxTilt, maxTilt]), {
    stiffness: 260,
    damping: 22,
  })

  const handleMove = (e: MouseEvent<HTMLDivElement>) => {
    if (reduced || !ref.current) return
    const rect = ref.current.getBoundingClientRect()
    const px = (e.clientX - rect.left) / Math.max(1, rect.width)
    const py = (e.clientY - rect.top) / Math.max(1, rect.height)
    mx.set(px - 0.5)
    my.set(py - 0.5)
    ref.current.style.setProperty('--mx', `${Math.round(px * 100)}%`)
    ref.current.style.setProperty('--my', `${Math.round(py * 100)}%`)
  }

  const handleLeave = () => {
    mx.set(0)
    my.set(0)
  }

  return (
    <div className="perspective-stage">
      <motion.div
        ref={ref}
        onMouseMove={handleMove}
        onMouseLeave={handleLeave}
        onClick={onClick}
        style={
          reduced
            ? undefined
            : {
                rotateX,
                rotateY,
              }
        }
        whileHover={reduced || !liftOnHover ? undefined : { y: -3, scale: 1.008 }}
        transition={{ type: 'spring', stiffness: 340, damping: 26 }}
        className={`surface-card-3d ${className}`}
      >
        {children}
      </motion.div>
    </div>
  )
}

/**
 * Multi-plane interactive 3D architectural isometric sculpture rendered in pure SVG/CSS layers.
 * Strictly follows Clausio's dark monochrome palette with single teal (#5EEAD4) accent highlights.
 */
export function HeroScene3D() {
  const stageRef = useRef<HTMLDivElement | null>(null)
  const reduced = useReducedMotion()
  const mx = useMotionValue(0)
  const my = useMotionValue(0)

  const backX = useSpring(useTransform(mx, [-0.5, 0.5], [-10, 10]), { stiffness: 160, damping: 24 })
  const backY = useSpring(useTransform(my, [-0.5, 0.5], [-7, 7]), { stiffness: 160, damping: 24 })
  const midX = useSpring(useTransform(mx, [-0.5, 0.5], [14, -14]), { stiffness: 190, damping: 22 })
  const midY = useSpring(useTransform(my, [-0.5, 0.5], [10, -10]), { stiffness: 190, damping: 22 })
  const frontX = useSpring(useTransform(mx, [-0.5, 0.5], [22, -22]), { stiffness: 220, damping: 20 })
  const frontY = useSpring(useTransform(my, [-0.5, 0.5], [16, -16]), { stiffness: 220, damping: 20 })

  const handleMove = (e: MouseEvent<HTMLDivElement>) => {
    if (reduced || !stageRef.current) return
    const rect = stageRef.current.getBoundingClientRect()
    mx.set((e.clientX - rect.left) / Math.max(1, rect.width) - 0.5)
    my.set((e.clientY - rect.top) / Math.max(1, rect.height) - 0.5)
  }

  return (
    <div
      ref={stageRef}
      onMouseMove={handleMove}
      onMouseLeave={() => {
        mx.set(0)
        my.set(0)
      }}
      aria-hidden="true"
      className="pointer-events-auto absolute right-0 top-0 h-full w-[62%] select-none overflow-hidden"
    >
      {/* Back Z-plane: soft accent ambient light cone & isometric grid */}
      <motion.div
        style={reduced ? undefined : { x: backX, y: backY }}
        className="pointer-events-none absolute inset-0"
      >
        <svg viewBox="0 0 640 420" className="h-full w-full object-cover opacity-85" fill="none">
          <defs>
            <radialGradient id="c3dGlow" cx="74%" cy="32%" r="48%">
              <stop offset="0%" stopColor="#5EEAD4" stopOpacity="0.22" />
              <stop offset="55%" stopColor="#5EEAD4" stopOpacity="0.05" />
              <stop offset="100%" stopColor="#5EEAD4" stopOpacity="0" />
            </radialGradient>
          </defs>
          <rect width="640" height="420" fill="url(#c3dGlow)" />
          <line x1="210" y1="65" x2="635" y2="290" stroke="rgba(255,255,255,0.06)" strokeWidth="1" />
          <line x1="150" y1="145" x2="585" y2="375" stroke="rgba(255,255,255,0.045)" strokeWidth="1" />
          <line x1="340" y1="30" x2="120" y2="340" stroke="rgba(255,255,255,0.04)" strokeWidth="1" />
        </svg>
      </motion.div>

      {/* Mid Z-plane: heavy monolithic architectural columns */}
      <motion.div
        style={reduced ? undefined : { x: midX, y: midY }}
        className="pointer-events-none absolute inset-0 animate-float-slow"
      >
        <svg viewBox="0 0 640 420" className="h-full w-full object-cover" fill="none">
          <defs>
            <linearGradient id="blkTop" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#52525B" stopOpacity="0.58" />
              <stop offset="100%" stopColor="#27272A" stopOpacity="0.92" />
            </linearGradient>
            <linearGradient id="blkLeft" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#27272A" stopOpacity="0.96" />
              <stop offset="100%" stopColor="#09090B" stopOpacity="0.98" />
            </linearGradient>
            <linearGradient id="blkRight" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#18181C" stopOpacity="0.96" />
              <stop offset="100%" stopColor="#0A0A0C" stopOpacity="0.98" />
            </linearGradient>
          </defs>

          {/* Tall primary monolith */}
          <polygon points="345,105 475,35 605,105 475,175" fill="url(#blkTop)" stroke="rgba(255,255,255,0.18)" />
          <polygon points="345,105 475,175 475,375 345,305" fill="url(#blkLeft)" stroke="rgba(255,255,255,0.11)" />
          <polygon points="475,175 605,105 605,305 475,375" fill="url(#blkRight)" stroke="rgba(255,255,255,0.08)" />

          {/* Secondary stepped terrace */}
          <polygon points="225,182 330,126 435,182 330,238" fill="url(#blkTop)" stroke="rgba(255,255,255,0.16)" />
          <polygon points="225,182 330,238 330,395 225,339" fill="url(#blkLeft)" stroke="rgba(255,255,255,0.1)" />
          <polygon points="330,238 435,182 435,339 330,395" fill="url(#blkRight)" stroke="rgba(255,255,255,0.07)" />
        </svg>
      </motion.div>

      {/* Front Z-plane: precision teal inference prism bridge & flowing vector beam */}
      <motion.div
        style={reduced ? undefined : { x: frontX, y: frontY }}
        className="pointer-events-none absolute inset-0"
      >
        <svg viewBox="0 0 640 420" className="h-full w-full object-cover" fill="none">
          <defs>
            <linearGradient id="tealPrism" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#5EEAD4" stopOpacity="0.28" />
              <stop offset="100%" stopColor="#18181C" stopOpacity="0.92" />
            </linearGradient>
          </defs>

          {/* Elevated foreground glass bridge */}
          <polygon
            points="125,244 265,168 308,191 168,267"
            fill="url(#tealPrism)"
            stroke="rgba(94,234,212,0.42)"
            strokeWidth="1.1"
          />
          <polygon
            points="125,244 168,267 168,395 125,372"
            fill="rgba(24,24,28,0.95)"
            stroke="rgba(255,255,255,0.12)"
          />
          <polygon
            points="168,267 308,191 308,319 168,395"
            fill="rgba(17,17,20,0.95)"
            stroke="rgba(255,255,255,0.08)"
          />

          {/* Floating logic prism nodes & glowing inference path */}
          <path
            d="M 196 226 L 330 155 L 475 78"
            stroke="rgba(94,234,212,0.68)"
            strokeWidth="1.6"
            className="animate-beam-flow"
          />
          <circle cx="196" cy="226" r="4" fill="#5EEAD4" />
          <circle cx="330" cy="155" r="4.5" fill="#5EEAD4" />
          <circle cx="475" cy="78" r="5" fill="#5EEAD4" />
          <circle cx="475" cy="78" r="11" stroke="rgba(94,234,212,0.45)" strokeWidth="1.2" />
        </svg>
      </motion.div>
    </div>
  )
}

/** Staggered entrance container for dense grids & rows */
export function StaggerGroup({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  const reduced = useReducedMotion()
  return (
    <motion.div
      initial={reduced ? false : 'hidden'}
      animate="visible"
      variants={{
        hidden: {},
        visible: {
          transition: {
            staggerChildren: 0.055,
          },
        },
      }}
      className={className}
    >
      {children}
    </motion.div>
  )
}

export function StaggerItem({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  const reduced = useReducedMotion()
  return (
    <motion.div
      variants={{
        hidden: reduced ? { opacity: 1 } : { opacity: 0, y: 12, scale: 0.985 },
        visible: {
          opacity: 1,
          y: 0,
          scale: 1,
          transition: { type: 'spring', stiffness: 320, damping: 26 },
        },
      }}
      className={className}
    >
      {children}
    </motion.div>
  )
}
